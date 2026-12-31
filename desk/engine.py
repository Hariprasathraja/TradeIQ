"""The simulator, next-open queue and paper ledger share this execution path."""
from dataclasses import dataclass, asdict
from math import floor,isfinite
import numpy as np
from risk.charges import Delivery
from desk.model import HORIZON, WARMUP

@dataclass(frozen=True)
class Limits:
    capital: float = 100000.
    risk: float = .005
    weight: float = .15
    halt: float = .10
    impact: float = 5.
    brokerage: float = 0.
    dp: float = 15.34

    def __post_init__(self):
        if not all(map(isfinite,vars(self).values())) or not (10000<=self.capital<=1e8 and
                .001<=self.risk<=.01 and .05<=self.weight<=.2 and .02<=self.halt<=.3
                and 0<=self.impact<=100 and 0<=self.brokerage<=100 and 0<=self.dp<=100):
            raise ValueError('Invalid portfolio limits.')

    def costs(self,multiple=1):
        return Delivery(self.impact,self.brokerage,self.dp,multiple)


def new(cfg):
    return dict(limits=asdict(cfg),cash=cfg.capital,peak=cfg.capital,halted=False,holdings={},pending=[],
                fills=[],events=[],curve=[],bench={},reserve=cfg.capital,last=None,mark={},exit_all=False)


def net_sale(price,qty,cost):
    gross = price*qty
    return gross-cost.cost(gross,True)


def levels(row,equity,cash,remaining,regime,cfg,cost):
    price,atr = row['price'],row['atr']
    if atr<=0 or price<=0:
        return None
    low,high = round(price-.25*atr,2),round(price+.25*atr,2)
    stop = round(price-2*atr,2)
    target = round(high+2.5*(high-stop),2)
    if not 0<stop<low<=high<target:
        return None
    # Worst admitted entry, including the per-symbol fixed debit on exit.
    unit = high+cost.cost(high)
    fixed = cost.dp*cost.multiple
    risk = unit-net_sale(stop,1,cost)-fixed
    budget = min(remaining,equity*cfg.risk*(.5 if regime=='Defensive' else 1))
    qty = floor(min(cash/unit,cfg.weight*equity/unit,(budget-fixed)/risk))
    if qty<1:
        return None
    basis = unit*qty
    loss = basis-net_sale(stop,qty,cost)
    profit = net_sale(target,qty,cost)-basis
    friction = (basis-net_sale(high,qty,cost))/(qty*high)
    return dict(symbol=row['symbol'],sector=row['sector'],low=low,high=high,stop=stop,target=target,friction=friction,
                qty=qty,basis=basis,loss=loss,profit=profit,rr=profit/loss,
                gap=basis-net_sale(.95*stop,qty,cost))


def valuation(p,i,s,cost):
    gross = risk = 0.
    for name,h in s['holdings'].items():
        mark = float(p.c[i,p.names.index(name)])
        gross += mark*h['qty']
        risk += max(0.,mark*h['qty']-net_sale(h['stop'],h['qty'],cost))
    return s['cash']+gross,gross,risk


def decide(p,i,s,cost,commit=False,filter_cost=True):
    cfg = Limits(**s['limits'])
    eq,gross,open_risk = valuation(p,i,s,cost)
    regime = p.regime(i)
    cap = {'Trend':.75,'Defensive':.40,'Risk off':0.}[regime]
    free = min(s['cash'],eq*cap-gross)
    left = eq*.02-open_risk
    used = list(s['holdings'])
    sectors = {h['sector'] for h in s['holdings'].values()}
    picks,rows = [],p.scan(i)
    corr = np.corrcoef(p.daily[i-62:i+1].T) if used or any(r['status']=='Eligible' for r in rows) else None
    for r in rows:
        name = r['symbol']
        r['plan'] = None
        r['scenario'] = levels(r,eq,max(0,eq),eq*.02,regime,cfg,cost)
        if r['status']!='Eligible':
            failures = [f for f,passed in r['checks'].items() if not passed]
            r['reason'] = 'Failed checks · '+' / '.join(failures)
        if name in s['holdings']:
            r.update(status='Held',reason='Existing paper holding. No averaging up or down.')
            continue
        if s['halted']:
            r.update(status='Paused',reason='Portfolio drawdown halt is latched.')
            continue
        if r['status']!='Eligible':
            continue
        plan = levels(r,eq,free,left,regime,cfg,cost)
        if len(used)>=5:
            block = 'Five slots reserved.'
        elif r['sector'] in sectors:
            block = 'Sector already represented.'
        elif any(not (corr[p.names.index(name),p.names.index(other)]<.80) for other in used):
            block = 'High or unavailable 63-session correlation.'
        elif not plan:
            block = 'Insufficient cash, exposure allowance or risk budget.'
        elif plan['rr']<1.8:
            block = 'Net reward / risk below 1.8 after modeled costs.'
        elif filter_cost and r['forecast']<=plan['friction']:
            block = f"Estimated relative return {r['forecast']:.2%} does not cover {plan['friction']:.2%} modeled round-trip cost."
        else:
            block = None
        if block:
            r.update(status='Wait',reason=block)
            continue
        plan['signal'] = str(p.dates[i].date())
        r.update(status='Paper setup',plan=plan,reason='All model and portfolio checks passed. Only the next open inside the band qualifies.')
        picks.append(plan)
        used.append(name)
        sectors.add(r['sector'])
        free -= plan['basis']
        left -= plan['loss']
    if commit:
        s['pending'] = picks
        s['exit_all'] = s['halted'] or regime=='Risk off'
    return rows


def process(p,i,s,cost,final=False):
    date = str(p.dates[i].date())
    if s['last'] and date<=s['last']:
        raise ValueError('Repeated or out-of-order session.')
    cfg = Limits(**s['limits'])
    prices = dict(zip(p.names,map(float,p.o[i])))
    if not s['bench']:
        for name,op in prices.items():
            n = floor(cfg.capital/len(p.names)/(op+cost.cost(op)))
            s['bench'][name] = n
            if n:
                s['reserve'] -= n*op+cost.cost(n*op)
    def sell(name,price,why):
        h = s['holdings'].pop(name)
        qty = h['qty']
        gross = qty*float(price)
        charge = cost.cost(gross,True)
        s['cash'] += gross-charge
        s['fills'].append(dict(date=date,symbol=name,action='Sell',qty=qty,price=float(price),
                               costs=charge,pnl=gross-charge-h['basis'],reason=why))
    for name in list(s['holdings']):
        h,op = s['holdings'][name],prices[name]
        if s['exit_all'] or s['halted']:
            sell(name,op,'Drawdown halt' if s['halted'] else 'Risk off')
        elif op<=h['stop'] or op>=h['target']:
            sell(name,op,'Opening gap')
    # Reservations are frozen at signal time. Never size up on a favorable gap.
    marked = sum(prices[n]*h['qty'] for n,h in s['holdings'].items())
    eq = s['cash']+marked
    if eq<=s['peak']*(1-cfg.halt):
        s['halted'] = True
    risk_used = sum(max(0.,prices[n]*h['qty']-net_sale(h['stop'],h['qty'],cost)) for n,h in s['holdings'].items())
    for order in s['pending']:
        n = order['symbol']
        op = prices[n]
        qty = order['qty']
        gross = op*qty
        fee = cost.cost(gross)
        defensive = p.regime(i-1)=='Defensive'
        limit = .4 if defensive else .75
        reason = None
        if s['halted'] or s['exit_all'] or p.regime(i-1)=='Risk off':
            reason = 'Risk halt'
        elif (order['signal']!=str(p.dates[i-1].date()) or
              (p.dates[i]-p.dates[i-1]).days>5 or p.v[i,p.names.index(n)]<=0):
            reason = 'Unverified session'
        elif not order['low']<=op<=order['high']:
            reason = 'Open outside band'
        elif (gross+fee>s['cash'] or marked+gross>limit*eq or gross>eq*cfg.weight or
              risk_used+order['loss']>eq*.02 or order['loss']>cfg.risk*eq*(.5 if defensive else 1)):
            reason = 'Opening risk or cash limit'
        if reason:
            s['events'].append(dict(date=date,symbol=n,reason=reason))
            continue
        s['cash'] -= gross+fee
        risk_used += order['loss']
        marked += gross
        s['holdings'][n] = dict(order,basis=gross+fee,entry=op,age=0)
        s['fills'].append(dict(date=date,symbol=n,action='Buy',qty=qty,price=op,costs=fee,pnl=None,reason=order['signal']))
    s['pending'] = []
    for n in list(s['holdings']):
        j = p.names.index(n)
        h = s['holdings'][n]
        h['age'] += 1
        if p.l[i,j]<=h['stop']:
            sell(n,h['stop'],'Stop')
        elif p.h[i,j]>=h['target']:
            sell(n,h['target'],'Target')
        elif final or h['age']>=HORIZON:
            sell(n,p.c[i,j],'Final close' if final else 'Time exit')
    eq,gross,risk = valuation(p,i,s,cost)
    if s['cash']<-.00001:
        raise ValueError('Cash control failed.')
    bench = s['reserve']+sum((net_sale(float(p.c[i,p.names.index(n)]),q,cost) if final else q*float(p.c[i,p.names.index(n)]))
                              for n,q in s['bench'].items() if q)
    s['peak'] = max(eq,s['peak'])
    dd = 1-eq/s['peak']
    if dd>=cfg.halt:
        s['halted'] = True
    s['exit_all'] = s['halted'] or p.regime(i)=='Risk off'
    s['last'] = date
    s['curve'].append(dict(date=date,equity=eq,passive=bench,drawdown=dd,exposure=gross/eq if eq else 0.,risk=risk))


def replay(p,cfg,count=504,multiple=1,filter_cost=True):
    first = len(p.dates)-count
    if first<=WARMUP:
        raise ValueError('Need more training history.')
    s,cost = new(cfg),cfg.costs(multiple)
    for i in range(first,len(p.dates)):
        if not s['halted'] and i<len(p.dates)-1:
            decide(p,i-1,s,cost,True,filter_cost=filter_cost)
        process(p,i,s,cost,i==len(p.dates)-1)
    return s


def summary(s):
    curve = s['curve']
    capital = s['limits']['capital']
    last = curve[-1] if curve else dict(equity=capital,passive=capital)
    exits = [t['pnl'] for t in s['fills'] if t['pnl'] is not None]
    return dict(net=100*(last['equity']/capital-1),passive=100*(last['passive']/capital-1),
                excess=100*(last['equity']-last['passive'])/capital,
                drawdown=100*max((q['drawdown'] for q in curve),default=0.),
                costs=sum(f['costs'] for f in s['fills']),closed=len(exits),realized=sum(exits),
                win_pct=100*sum(x>0 for x in exits)/len(exits) if exits else None,halted=s['halted'])
