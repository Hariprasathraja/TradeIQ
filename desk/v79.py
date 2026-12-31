"""V7.9 research only. Causal ETF/cash model with matched execution for every book."""
from math import floor,ceil,sqrt
import numpy as np
import pandas as pd
from desk.v55 import bill,fill

MODES = {'Base':('Open',1,.01),'Double costs':('Open',2,.01),
         'Next close':('Close',1,.01),'Close and double':('Close',2,.01),
         'Tight volume':('Open',1,.0025)}
BOOKS = ('Adaptive','Buy and hold','70% ETF + cash','Without cost filter')
SAMPLES = {'SPY':('SPY','US',1993,1995,2004),'DIA':('DIA','US',1998,1999,2004),
           'QQQ':('QQQ','US',1999,2001,2004),
           'Nifty early':('NIFTYBEES.NS','IN',2002,2003,2004),
           'Nifty recent':('NIFTYBEES.NS','IN',2014,2016,2025)}


def signals(close):
    if (not close.index.is_monotonic_increasing or close.index.has_duplicates or
        not np.isfinite(close).all() or (close<=0).any()):
        raise ValueError('Invalid signal sequence.')
    fast = close.rolling(50).mean()
    slow = close.rolling(200).mean()
    draw = 1-close/close.rolling(63).max()
    momentum = close.pct_change(63)
    down = close.pct_change().clip(upper=0).pow(2).rolling(21).mean().pow(.5)
    risk = down*np.sqrt(252)
    stress = (draw>=.10)&(close<fast)
    weak = (close<slow)&(momentum<0)
    strong = (close>=slow)&(fast>=slow)&(momentum>0)
    # Hysteresis on moves out of protection. Hold until a rebound clears both checks.
    defensive = False
    result = []
    for i in range(len(close)):
        if i<199:
            result.append((None,0.,0.))
            continue
        if stress.iloc[i] or weak.iloc[i]:
            defensive = True
        elif close.iloc[i]>fast.iloc[i] and close.iloc[i]>close.iloc[i-21]:
            defensive = False
        state,ceiling = ('Defensive',.30) if defensive else (
            ('Uptrend',1.) if strong.iloc[i] else ('Mixed',.75))
        w = min(ceiling,max(.20,.12/max(float(risk.iloc[i]),.001)))
        result.append((state,w,float(down.iloc[i]*sqrt(21))))
    return result


def worth(q,price,med,scale,region,nav,risk):
    # A risk budget, not a prediction of alpha. Require room for two round trips.
    qty = abs(q)
    gross = qty*price
    if not qty or gross<.08*nav:
        return False
    cost = sum(bill(qty,price,med,sell,scale,region,0) for sell in (False,True))
    return gross*risk>2*cost


class Market:
    def __init__(self,f,region):
        if (region not in ('US','IN') or not isinstance(f.index,pd.DatetimeIndex)
            or f.index.has_duplicates or not f.index.is_monotonic_increasing
            or f.empty or f.index.hasnans or not f.index.normalize().equals(f.index)):
            raise ValueError('Invalid market dates.')
        raw = f[['Open','Close','Adj Close','Volume']].to_numpy(float)
        if not np.isfinite(raw).all() or (raw<=0).any() or (raw[:,3]%1!=0).any():
            raise ValueError('Missing or invalid price or volume.')
        ratio = f['Adj Close']/f.Close
        if not np.isfinite(ratio).all() or (ratio<=0).any():
            raise ValueError('Invalid adjustment.')
        self.close = f['Adj Close'].to_numpy(float)
        self.open = (f.Open*ratio).to_numpy(float)
        # Keep traded value unchanged when expressing volume in adjusted units.
        self.med = (f.Volume/ratio).rolling(20).median().to_numpy(float)
        self.dates = f.index.strftime('%Y-%m-%d').tolist()
        self.signal = signals(f['Adj Close'])
        self.region = region
        self.capital = 10000. if region=='US' else 100000.
        self.index = f.index

    def bounds(self,first,last):
        start,end = self.index.searchsorted([pd.Timestamp(first,1,1),pd.Timestamp(last+1,1,1)])
        if start<200 or end-start<220*(last-first+1):
            raise ValueError('Insufficient warmup or test dates.')
        dates = self.index[start-200:end]
        if (dates.diff().days[1:]>12).any() or dates[-1].month!=12 or self.index[start].month!=1:
            raise ValueError('Incomplete date coverage.')
        for y in range(first,last+1):
            if not 220<=sum(dates.year==y)<=260:
                raise ValueError('Incomplete calendar year.')
        return int(start),int(end)

    def run(self,name,first,last,mode='Base',detail=False):
        if name not in BOOKS:
            raise ValueError('Unknown strategy.')
        when,scale,limit = MODES[mode]
        start,end = self.bounds(first,last)
        cash = peak = value = self.capital
        held = pending = expiry = trades = skipped = caps = 0
        costs = worst = exposure = turnover = 0.
        fills,curve = [],[]
        valid = True
        for i in range(start,end):
            t = i-1
            state,w,risk = self.signal[t]
            price = float(self.close[t])
            med = float(self.med[t])
            liquidation = i>=end-5
            if liquidation:
                pending = -ceil(held/(end-i))
                origin = t
            else:
                adaptive = name in (BOOKS[0],BOOKS[3])
                changed = state!=self.signal[t-1][0]
                review = (i==start or (adaptive and (changed or (i-start)%5==0)))
                if review:
                    target = w if adaptive else (1. if name==BOOKS[1] else .70)
                    nav = cash+held*price
                    request = floor(nav*target/price)-held
                    pending = 0
                    if (i!=start and name==BOOKS[0] and request and
                        not worth(request,price,med,scale,self.region,nav,risk)):
                        skipped += 1
                    else:
                        pending = request
                        expiry,origin = i+4,t
                if i>expiry:
                    pending = 0
            if pending:
                px = float(self.open[i] if when=='Open' else self.close[i])
                q,fee,limited = fill(cash,held,pending,px,med,scale,self.region,0,limit)
                caps += int(limited)
                if q:
                    cash -= q*px+fee
                    held += q
                    trades += 1
                    costs += fee
                    turnover += abs(q)*px
                    if detail:
                        fills.append(dict(signal=self.dates[origin],day=self.dates[i],
                            units=q,price=px,fees=fee,held=held,cash=cash,median=med,
                            action='Exit' if liquidation else 'Allocation'))
                pending = pending-q if limited else 0
            if cash<-.00001 or held<0:
                raise ValueError('Unfunded trade.')
            if i==start+4 and not held:
                valid = False
            close = float(self.close[i])
            gross = cash+held*close
            value = gross-bill(held,close,med,True,scale,self.region,0)
            peak = max(value,peak)
            worst = max(worst,1-value/peak)
            exposure += held*close/gross
            if detail:
                curve.append([self.dates[i],value,1-value/peak,state,w])
        return dict(first=self.dates[start],last=self.dates[end-1],sessions=end-start,
            valid=bool(valid and held==0),residual=held,net=value/self.capital-1,dd=worst,
            fees=costs,trades=trades,turnover=turnover/self.capital,skipped=skipped,caps=caps,
            exposure=exposure/(end-start),curve=curve,fills=fills)


def compare(run,other=BOOKS[1]):
    a,b = run[BOOKS[0]],run[other]
    valid = a['valid'] and b['valid']
    ahead = valid and a['net']>b['net']
    safer = valid and a['dd']<b['dd']
    return dict(valid=valid,ahead=ahead,safer=safer,both=ahead and safer,
                passed=ahead and safer and a['net']>0)


def evaluate(f,region,first,last):
    m = Market(f,region)
    scenarios = {}
    for mode in MODES:
        full = {k:m.run(k,first,last,mode,mode=='Base') for k in BOOKS}
        windows = {str(a):{k:m.run(k,a,a+1,mode) for k in BOOKS} for a in range(first,last,2)}
        tests = [compare(row) for row in [full,*windows.values()]]
        scenarios[mode] = dict(full=full,windows=windows,passed=all(t['passed'] for t in tests))
    return dict(scenarios=scenarios,passed=all(s['passed'] for s in scenarios.values()))
