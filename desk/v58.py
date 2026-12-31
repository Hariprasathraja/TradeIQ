"""V5.8 quality, momentum and downside resilience. No paper ledger access."""
from math import floor
import numpy as np
import pandas as pd
from desk.v56 import CAPITAL, SETTINGS, LENGTHS, fee, compare
from desk.v57 import Trial as Previous

NAMES = ('V58','Basket','Matched','ETF','V57','Price','Unguarded')
BENCHMARKS = ('Basket','Matched','ETF')


def quality_on(rows,day):
    """Only use complete fiscal years available before the signal day."""
    usable = [r for r in rows if r['end']<r['available']<day and r['assets']>0
              and (pd.Timestamp(day)-pd.Timestamp(r['available'])).days <= 550
              and np.isfinite([r['profit'],r['cashflow'],r['assets']]).all()]
    if not usable:
        return None
    return max(usable,key=lambda r:(r['end'],r['available']))


def severe(close,previous):
    """A deep index decline AND sustained weakness are required to sell."""
    etf = pd.Series(close[:,0])
    crash = (etf <= .80*etf.rolling(252,min_periods=252).max()).to_numpy()
    reduced = False
    path = np.ones(len(close))
    for i in range(251,len(close)):
        if previous[i]==1:
            reduced = False
        elif crash[i]:
            reduced = True
        path[i] = .80 if reduced else 1.
    return path


def ranks(values):
    x = pd.Series(values,dtype=float)
    if x.count()<2:
        return np.full(len(x),.5)
    return ((x.rank()-1)/(x.count()-1)).fillna(.5).to_numpy()


def allocate(close,records,use_quality=True):
    """Equal opportunity for each sector with capped risk adjustments."""
    p = close[-253:]
    if (len(p)!=253 or p.shape[1]!=len(records) or len(records)%2 or
            not np.isfinite(p).all() or p.min()<=0):
        raise ValueError('Expected 253 closes for complete sector pairs.')
    changes = p[1:]/p[:-1]-1
    recent = changes[-126:]
    downside = np.maximum(.003,np.sqrt(np.mean(np.minimum(recent,0.)**2,axis=0)))
    drawdown = np.max(1-p/np.maximum.accumulate(p,axis=0),axis=0)
    momentum = .5*(p[-22]/p[0]+p[-22]/p[-127])-1
    resilience = (ranks(-downside)+ranks(-drawdown))/2
    quality = sum(ranks([r[key]/r['assets'] if r else np.nan for r in records])
                  for key in ['profit','cashflow'])/2
    technical = .6*ranks(momentum)+.4*resilience
    score = .6*technical+.4*quality if use_quality else technical
    pair_vol = downside.reshape(-1,2).mean(axis=1)
    budget = np.clip(np.median(pair_vol)/pair_vol,.8,1.2)
    budget /= budget.sum()
    gap = score[::2]-score[1::2]
    tilt = np.clip(.50+.5*gap,.30,.70)
    weights = (np.column_stack([tilt,1-tilt])*budget[:,None]).flatten()
    # Cap concentration at 14% per stock and redistribute within its pair.
    for j in range(0,len(weights),2):
        total = weights[j]+weights[j+1]
        weights[j] = np.clip(weights[j],max(0,total-.14),.14)
        weights[j+1] = total-weights[j]
    if weights.max()>.14000001 or weights.min()<0 or abs(weights.sum()-1)>1e-9:
        raise ValueError('Insufficient sector diversification.')
    active = float((recent @ weights).std(ddof=1))
    passive = float(recent.mean(axis=1).std(ddof=1))
    # Lower the riskier side to the smaller ex-ante volatility. Never lever up.
    scale = min(1.,passive/active) if active>1e-10 and passive>1e-10 else 1.
    match = min(1.,active/passive) if active>1e-10 and passive>1e-10 else 1.
    return weights*scale,match,dict(momentum=momentum,resilience=resilience,
                                    quality=quality,score=score)


class Trial:
    def __init__(self,market,symbols,facts):
        self.m = market
        self.previous = Previous(market)
        close = market.price['Close']
        self.path = severe(close,self.previous.path)
        self.events = np.flatnonzero(np.diff(self.path)!=0)+2
        self.targets = {}
        self.audit = []
        for i in range(252,len(close)-1,63):
            day = market.dates[i]
            records = [quality_on(facts.get(s,{}).get('rows',[]),day) for s in symbols]
            panel = close[:i+1,1:]
            target,match,scores = allocate(panel,records)
            technical,_,_ = allocate(panel,records,False)
            self.targets[i+1] = dict(V58=target,Price=technical,Unguarded=target,
                                     Matched=np.full(len(symbols),match/len(symbols)))
            rows = []
            for j,(s,rec) in enumerate(zip(symbols,records)):
                rows.append(dict(symbol=s,end=rec['end'] if rec else None,
                    available=rec['available'] if rec else None,
                    accession=rec.get('accession') if rec else None,
                    target=float(target[j]*self.path[i]),**{k:float(v[j]) for k,v in scores.items()}))
            self.audit.append(dict(signal=day,execution=market.dates[i+1],annual=(i-252)%252==0,
                matched=float(match*self.path[i]),covered=sum(x is not None for x in records),stocks=rows))

    def run(self,method,start,stop,setting):
        if method not in NAMES or start not in self.targets or not start<stop<=len(self.m.dates):
            raise ValueError('Invalid study window or method.')
        if method in ('Basket','ETF','V57'):
            return self.previous.run(method,start,stop,setting)
        when,scale,cap = setting
        close = self.m.price['Close'][:,1:]
        fill = self.m.price[when][:,1:]
        median = self.m.med[:,1:]
        n = close.shape[1]
        annual = set(range(start,stop,252))
        cuts = set()
        if method in ('V58','Price'):
            cuts = set(self.events[(self.events>start)&(self.events<stop)].tolist())
        if method=='Matched':
            annual = {start}
        events = sorted(annual|cuts)
        cash = CAPITAL
        units = np.zeros(n,dtype=np.int64)
        fees = traded = 0.
        fills = residual = 0
        nav = np.empty(stop-start)
        for day,end in zip(events,events[1:]+[stop]):
            prev = close[day-1]
            value = cash + units @ prev
            if day in annual:
                target = self.targets[day][method]
                anchor = target / prev
                base = float(target.sum())
            # At a pure risk event retain relative drift since the latest annual sizing.
            exposure = base
            if method!='Unguarded':
                exposure *= self.path[day-1]
            wanted = np.floor(value*exposure*anchor/(anchor@prev)).astype(np.int64)
            pending = wanted-units
            if day!=start and day not in cuts:
                if np.max(abs(pending)*prev)<.03*value:
                    pending[:] = 0
                else:
                    pending[abs(pending)*prev<.01*value] = 0
            # On a signal reversal discard any stale residual before sizing fresh orders.
            mark = day
            for t in range(day,min(end,day+5)):
                if not pending.any():
                    break
                for j in np.argsort(pending,kind='stable'):
                    price, adv = float(fill[t,j]), float(median[t,j])
                    q = min(abs(int(pending[j])), floor(cap*adv))
                    sell = pending[j] < 0
                    if not sell:
                        q = min(q, floor(max(cash,0.)/price))
                        while q and q*price+fee(q,price,adv,False,scale,self.m.region)>cash:
                            q -= 1
                    if not q:
                        continue
                    amount = -q if sell else q
                    cost = fee(q,price,adv,sell,scale,self.m.region)
                    cash -= amount*price+cost
                    units[j] += amount
                    pending[j] -= amount
                    fees += cost
                    traded += q*price
                    fills += 1
                if cash < -1e-6 or units.min()<0:
                    raise ArithmeticError('Unfunded trade.')
                nav[t-start] = cash+units@close[t]
                mark = t+1
            residual += int(np.count_nonzero(pending))
            nav[mark-start:end-start] = cash + close[mark:end] @ units
        exit_cost = sum(fee(int(q),float(p),float(v),True,scale,self.m.region)
                        for q,p,v in zip(units,close[stop-1],median[stop-1]))
        nav[-1] -= exit_cost
        peak = np.maximum.accumulate(np.maximum(nav,CAPITAL))
        return dict(net=float(nav[-1]/CAPITAL-1), dd=float((1-nav/peak).max()),
                    fees=float(fees+exit_cost), traded=float(traded/CAPITAL), fills=fills,
                    residual=residual, over_cap=bool((units > cap*median[stop-1]).any())), nav


def judge(full, windows):
    a = full['V58']
    checks = {'Net profit':a['net']>0, 'Funded entries and feasible exits':a['fills']>0 and not a['over_cap']}
    for b in BENCHMARKS:
        checks[b+' full return and drawdown'] = all(compare(a,full[b]))
    for length, w in windows.items():
        rows = w['rows']
        checks[length+' capacity'] = all(r['V58']['fills']>0 and not r['V58']['over_cap'] for r in rows)
        for b in BENCHMARKS:
            c = w['counts'][b]
            checks[length+' vs '+b] = 5*c['wins'] >= 3*len(rows) and 2*c['both'] >= len(rows)
    return checks


def evaluate(trial, setting):
    market = trial.m
    end = len(market.dates)
    if end<=253 or (end-253)%252:
        raise ValueError('Incomplete year.')
    full, curves, windows = {}, {}, {}
    for m in NAMES:
        full[m], nav = trial.run(m,253,end,setting)
        if setting == SETTINGS[0]:
            curves[m] = (nav/CAPITAL-1).round(8).tolist()
    for length in LENGTHS:
        rows = []
        for i in range(253,end,length):
            r = {m:trial.run(m,i,i+length,setting)[0] for m in NAMES}
            rows.append(dict(start=market.dates[i], end=market.dates[i+length-1], **r))
        counts = {}
        for b in NAMES[1:]:
            pairs = [compare(r['V58'],r[b]) for r in rows]
            counts[b] = dict(wins=sum(x for x,y in pairs), lower=sum(y for x,y in pairs),
                             both=sum(x and y for x,y in pairs))
        windows[str(length)] = dict(counts=counts,rows=rows)
    checks = judge(full,windows)
    checks['Financial coverage'] = min(a['covered']/len(a['stocks']) for a in trial.audit)>=.75
    return dict(setting=list(setting),full=full,windows=windows,curves=curves,
                checks=checks,passed=all(checks.values()))
