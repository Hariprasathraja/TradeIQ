"""V5.1 research and forward simulation. Never modifies the frozen V5 modules."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from desk.engine import Limits, decide, new, process, valuation, net_sale
from desk.model import WARMUP, zscore

HORIZON = 42
MAX_AGE = 63
COOLDOWN = 10


@dataclass(frozen=True)
class Variant:
    name: str
    selection: bool = False
    trailing: bool = False
    weekly: bool = False


BASE = Variant('V5')
EXIT = Variant('Dynamic exits', trailing=True)
RANK = Variant('Selection', selection=True)
PACE = Variant('Weekly entries', weekly=True)
FULL = Variant('V5.1', True, True, True)
VARIANTS = (BASE, EXIT, RANK, PACE, FULL)


def fingerprint(p):
    return sha256(Path(__file__).read_bytes()+p.rules_id.encode()).hexdigest()


def initial(cfg):
    return dict(new(cfg),cooldown={})


class Signals:
    """Precompute backward-looking features and completed weekly closes."""
    def __init__(self,p):
        self.p = p
        close = pd.DataFrame(p.c,index=p.dates)
        self.ma50 = close.rolling(50).mean().to_numpy()
        self.ret63 = close.pct_change(63,fill_method=None).to_numpy()
        weeks = p.dates.to_period('W-FRI')
        weekly = close.groupby(weeks).last()
        self.weekly_ok = ((weekly.rolling(10).mean()>weekly.rolling(30).mean())
                          .shift(1,fill_value=False).reindex(weeks).to_numpy())
        self.entry_day = np.r_[False, weeks[1:]!=weeks[:-1]]
        sectors = np.array([p.sectors[s] for s in p.names])
        self.sector = np.column_stack([self.ret63[:,sectors==s].mean(1) for s in sectors])
        self.features = np.concatenate((p.x,zscore(self.ret63)[:,:,None],
                                        zscore(self.sector)[:,:,None]),axis=2)
        self.cache = {}

    def forecast(self,i):
        if not WARMUP<=i<len(self.p.dates):
            raise ValueError('Insufficient V5.1 training data.')
        if i in self.cache:
            return self.cache[i]
        # Each label starts at a subsequent open, ends strictly before signal i,
        # and never overlaps another training label. Standardize per date only.
        t = np.arange(i-HORIZON-1,max(199,i-1260),-HORIZON)
        x = self.features[t].reshape(-1,self.features.shape[-1])
        y = np.clip(self.p.c[t+HORIZON]/self.p.o[t+1]-1,-.35,.35).ravel()
        w = np.ones(len(y))
        for _ in range(3):
            x0 = np.average(x,axis=0,weights=w)
            y0 = np.average(y,weights=w)
            a = x-x0
            xt = a.T*w
            beta = np.linalg.solve(xt@a+.25*w.sum()*np.eye(a.shape[1]),xt@(y-y0))
            error = np.abs(y-y0-a@beta)
            w = np.minimum(1.,max(.01,2*np.median(error))/np.maximum(error,1e-9))
        relative = (self.features[i]-x0)@beta
        absolute = y0+relative
        relative = absolute-absolute.mean()
        f = self.features[i]
        momentum = .5*(f[:,0]+f[:,8])
        resilience = -.7*f[:,3]-.3*f[:,4]
        strength = .45*momentum+.25*f[:,9]+.30*zscore(relative[None,:])[0]
        weight = .75 if self.p.regime(i)=='Trend' else .45
        ranks = weight*strength+(1-weight)*resilience
        if not np.isfinite([relative,absolute,ranks]).all():
            raise ValueError('Incomplete V5.1 features.')
        self.cache[i] = (absolute,relative,ranks,int(t[0]+HORIZON),len(t))
        return self.cache[i]

    def scan(self,i):
        p = self.p
        absolute,relative,score,last,cohorts = self.forecast(i)
        rows = []
        for rank,j in enumerate(np.argsort(-score,kind='stable'),1):
            price,atr = float(p.c[i,j]),float(p.atr[i,j])
            name = p.names[j]
            liquid = p.liquidity[i,j]>=1e7 and p.v[i,j]>0
            above = price>p.ma[i,j]
            checks = {
                'Market permits entries':p.regime(i)!='Risk off',
                'Above 200-day average':above,
                '10-week above 30-week average':self.weekly_ok[i,j],
                'Positive 63-session stock return':self.ret63[i,j]>0,
                'Positive 63-session sector return':self.sector[i,j]>0,
                'Positive forecast vs basket':relative[j]>0,
                'Top eight by score':rank<=8,
                'Liquid with positive volume':liquid,
                'ATR between 0.4% and 5%':.004<=atr/price<=.05,
                'Within two ATR of EMA 20':abs(price-p.ema[i,j])<=2*atr,
            }
            status = 'Eligible' if all(checks.values()) else 'Wait'
            if not above or not liquid or p.regime(i)=='Risk off':
                status = 'Avoid'
            rows.append(dict(symbol=name,sector=p.sectors[name],price=price,atr=atr,
                             forecast=float(absolute[j]),relative=float(relative[j]),score=float(score[j]),
                             strength=float(self.ret63[i,j]),sector_return=float(self.sector[i,j]),
                             through=str(p.dates[last].date()),periods=cohorts,rank=rank,status=status,
                             checks={k:bool(v) for k,v in checks.items()}))
        return rows


class EntryView:
    """Use V5's identical sizing, diversification and allocation checks."""
    def __init__(self,model,variant,state):
        self.model,self.variant,self.state = model,variant,state

    def __getattr__(self,name):
        return getattr(self.model.p,name)

    def scan(self,i):
        rows = self.model.scan(i) if self.variant.selection else self.model.p.scan(i)
        if self.variant.weekly:
            for r in rows:
                r['checks']['First close of the week'] = bool(self.model.entry_day[i])
                r['checks']['Re-entry wait complete'] = not self.state['cooldown'].get(r['symbol'],0)
                if r['status']=='Eligible' and not all(r['checks'].values()):
                    r['status']='Wait'
        return rows


def reserve(model,i,s,cost,variant=FULL,commit=True):
    view = EntryView(model,variant,s)
    rows = decide(view,i,s,cost,commit=commit)
    for r in rows:
        if variant.selection:
            r['reason']=r['reason'].replace('Estimated relative return','Estimated absolute return')
        if variant.trailing and r['plan']:
            plan=r['plan']
            # RR is a feasibility check at a reference price, never an exit order.
            plan['reference'] = plan.pop('target')
            plan['initial_stop'] = plan['stop']
    return rows


def dynamic_session(model,i,s,cost,final=False):
    """Apply yesterday's orders, then today's OHLC. New stops first apply tomorrow."""
    p = model.p
    date = str(p.dates[i].date())
    if i<=0 or (s['last'] and date<=s['last']):
        raise ValueError('Repeated or out-of-order V5.1 session.')
    cfg = Limits(**s['limits'])
    op = dict(zip(p.names,map(float,p.o[i])))
    if not s['bench']:
        for n,price in op.items():
            qty = int((cfg.capital/len(op))//(price+cost.cost(price)))
            s['bench'][n] = qty
            if qty:
                s['reserve'] -= price*qty+cost.cost(price*qty)

    def sell(n,price,why):
        h = s['holdings'].pop(n)
        value = float(price)*h['qty']
        fee = cost.cost(value,True)
        s['cash'] += value-fee
        s['fills'].append(dict(action='Sell',date=date,symbol=n,price=float(price),qty=h['qty'],
                               costs=fee,pnl=value-fee-h['basis'],reason=why,age=h['age']))

    for n,h in list(s['holdings'].items()):
        if s['halted'] or s['exit_all']:
            sell(n,op[n],'Drawdown halt' if s['halted'] else 'Risk off')
        elif h.get('exit_next'):
            sell(n,op[n],'Trend break')
        elif op[n]<=h['stop']:
            sell(n,op[n],'Opening gap')
    marked = sum(op[n]*h['qty'] for n,h in s['holdings'].items())
    equity = s['cash']+marked
    if equity<=s['peak']*(1-cfg.halt):
        s['halted'] = True
    at_risk = sum(max(0.,op[n]*h['qty']-net_sale(h['stop'],h['qty'],cost))
                  for n,h in s['holdings'].items())
    regime = p.regime(i-1)
    defensive = regime=='Defensive'
    cap = (.40 if defensive else .75)*equity
    for q in s['pending']:
        n,qty = q['symbol'],q['qty']
        value = op[n]*qty
        fee = cost.cost(value)
        reason = None
        if s['halted'] or s['exit_all'] or regime=='Risk off':
            reason='Risk halt'
        elif (q['signal']!=str(p.dates[i-1].date()) or (p.dates[i]-p.dates[i-1]).days>5
              or p.v[i,p.names.index(n)]<=0):
            reason='Unverified session'
        elif not q['low']<=op[n]<=q['high']:
            reason='Open outside band'
        elif (value+fee>s['cash'] or marked+value>cap or value>cfg.weight*equity
              or at_risk+q['loss']>.02*equity or q['loss']>cfg.risk*equity*(.5 if defensive else 1)):
            reason='Opening risk or cash limit'
        if reason:
            s['events'].append(dict(date=date,symbol=n,reason=reason))
            continue
        s['cash'] -= value+fee
        marked += value
        at_risk += q['loss']
        s['holdings'][n] = dict(q,entry=op[n],basis=value+fee,age=0,high_close=0.)
        s['fills'].append(dict(action='Buy',date=date,symbol=n,price=op[n],qty=qty,
                               costs=fee,pnl=None,reason=q['signal']))
    s['pending'] = []
    for n,h in list(s['holdings'].items()):
        j = p.names.index(n)
        h['age'] += 1
        close = float(p.c[i,j])
        if p.l[i,j]<=h['stop']:
            sell(n,h['stop'],'Trailing stop' if h['stop']>h['initial_stop'] else 'Initial stop')
        elif final or h['age']>=MAX_AGE:
            sell(n,close,'Final close' if final else 'Maximum age')
        else:
            h['high_close'] = max(h['high_close'],close)
            trail = round(h['high_close']-3*float(p.atr[i,j]),2)
            # A shrinking ATR can put the new level above the current close.
            # Do not invent a fill at an already crossed stop.
            h['exit_next'] = bool(trail>=close or (h['age']>=10 and close<model.ma50[i,j]))
            if trail<close:
                h['stop'] = max(h['stop'],trail)
    eq,gross,risk = valuation(p,i,s,cost)
    if s['cash']<-.00001:
        raise ValueError('Cash control failed.')
    bench = s['reserve']+sum((net_sale(float(p.c[i,j]),qty,cost) if final else float(p.c[i,j])*qty)
                              for j,n in enumerate(p.names) if (qty:=s['bench'][n]))
    s['peak'] = max(eq,s['peak'])
    dd = 1-eq/s['peak']
    s['halted'] = s['halted'] or dd>=cfg.halt
    s['exit_all'] = s['halted'] or p.regime(i)=='Risk off'
    s['last'] = date
    s['curve'].append(dict(date=date,equity=eq,passive=bench,drawdown=dd,exposure=gross/eq if eq else 0.,risk=risk))


def step(model,i,s,cost,variant=FULL,final=False):
    before = len(s['fills'])
    if variant.trailing:
        dynamic_session(model,i,s,cost,final)
    else:
        process(model.p,i,s,cost,final)
    if variant.weekly:
        s['cooldown'] = {n:k-1 for n,k in s['cooldown'].items() if k>1}
        for trade in s['fills'][before:]:
            if trade['action']=='Sell':
                s['cooldown'][trade['symbol']]=COOLDOWN


def simulate(model,start,end,variant=FULL,cfg=Limits(),multiple=1):
    if not WARMUP<start<end-1<len(model.p.dates):
        raise ValueError('Invalid study interval.')
    s = initial(cfg)
    cost = cfg.costs(multiple)
    for i in range(start,end):
        final = i==end-1
        if not final and not s['halted'] and (not variant.weekly or model.entry_day[i-1]):
            reserve(model,i-1,s,cost,variant)
        step(model,i,s,cost,variant,final)
    return s
