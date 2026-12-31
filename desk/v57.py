"""V5.7 research engine. Daily closes produce only future orders."""
from math import floor
import numpy as np
import pandas as pd
from desk.v56 import CAPITAL, SETTINGS, LENGTHS, fee, compare

NAMES = ('V57', 'V56', 'Basket', 'ETF', 'Drift', 'Reserve')
BENCHMARKS = ('Basket', 'ETF')


def guard(close):
    """Require weakness on eight of ten closes. Check for recovery daily."""
    x = pd.DataFrame(close)
    if len(x) < 253 or x.shape[1] < 3 or not np.isfinite(close).all() or x.min().min() <= 0:
        raise ValueError('Incomplete guard history.')
    index = x.iloc[:, 0]
    fast = index.rolling(50).mean()
    slow = index.rolling(200).mean()
    wide = (x.iloc[:,1:] >= x.iloc[:,1:].rolling(200).mean()).mean(axis=1)
    weak = ((index < .96*slow) & (index < fast) & (wide < .40)).to_numpy()
    restore = ((index >= fast) | (wide >= .55)).to_numpy()
    exposure = np.ones(len(x))
    reduced = False
    for i in range(208,len(x)):
        if restore[i]:
            reduced = False
        elif weak[i] and weak[i-9:i+1].sum() >= 8 and not restore[i-9:i].any():
            reduced = True
        exposure[i] = .70 if reduced else 1.
    return exposure


class Trial:
    def __init__(self, market):
        self.m = market
        self.path = guard(market.price['Close'])
        self.events = np.flatnonzero(np.diff(self.path) != 0) + 2

    def run(self, method, start, stop, setting):
        if method not in NAMES or not 253 <= start < stop <= len(self.m.dates):
            raise ValueError('Invalid method or window.')
        if method in ('V56','Basket','ETF'):
            return self.m.run('Protected' if method=='V56' else method, start, stop, setting)
        when, scale, cap = setting
        close = self.m.price['Close'][:,1:]
        fill = self.m.price[when][:,1:]
        median = self.m.med[:,1:]
        n = close.shape[1]
        # Starting 60/40 sector tilt, then retain the initial shares' relative drift.
        weights = (2*self.m.weights['Selection'][start-1]+1/n)/3
        if method == 'Reserve':
            weights = np.full(n, .8/n)
        anchor = weights / close[start-1]
        events = [start]
        if method == 'V57':
            events.extend(self.events[(self.events>start) & (self.events<stop)].tolist())
        cash = CAPITAL
        units = np.zeros(n,dtype=np.int64)
        fees = traded = 0.
        fills = residual = 0
        nav = np.empty(stop-start)
        for day,end in zip(events,events[1:]+[stop]):
            prev = close[day-1]
            exposure = self.path[day-1] if method=='V57' else (.8 if method=='Reserve' else 1.)
            value = cash + units @ prev
            wanted = np.floor(value * exposure * anchor / (anchor @ prev)).astype(np.int64)
            pending = wanted - units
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
    a = full['V57']
    checks = {'Net profit':a['net']>0, 'Funded entries and feasible exits':a['fills']>0 and not a['over_cap']}
    for b in BENCHMARKS:
        checks[b+' full return and drawdown'] = all(compare(a,full[b]))
    for length, w in windows.items():
        rows = w['rows']
        checks[length+' capacity'] = all(r['V57']['fills']>0 and not r['V57']['over_cap'] for r in rows)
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
            pairs = [compare(r['V57'],r[b]) for r in rows]
            counts[b] = dict(wins=sum(x for x,y in pairs), lower=sum(y for x,y in pairs),
                             both=sum(x and y for x,y in pairs))
        windows[str(length)] = dict(counts=counts,rows=rows)
    checks = judge(full,windows)
    return dict(setting=list(setting),full=full,windows=windows,curves=curves,
                checks=checks,passed=all(checks.values()))


def rebounds(trial, curves):
    """First 63 sessions after each restoration. No overlapping or partial intervals."""
    results = []
    next_day = 253
    for t in trial.events:
        t = int(t)
        if t < next_day or trial.path[t-1] < 1 or t+63>len(trial.m.dates):
            continue
        offset = t-253
        gains = {m:(1+v[offset+62])/(1 if not offset else 1+v[offset-1])-1 for m,v in curves.items()}
        results.append(dict(start=trial.m.dates[t],end=trial.m.dates[t+62],**gains))
        next_day = t+63
    return results
