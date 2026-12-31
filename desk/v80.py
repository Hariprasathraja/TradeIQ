"""V8.0 paired ETF research. No connection to account or order services."""
from math import ceil,floor,isfinite
import numpy as np
import pandas as pd
from desk.v55 import bill,fill
from desk.v79 import MODES,Market as Previous

MODEL='V8.0'
HOLD='Buy and hold'
MATCH='85/15 hold'
MIX='70/30 hold'
SLOW='Slower recovery'
OLD='V7.9'
BOOKS=(MODEL,HOLD,MATCH,MIX,SLOW,OLD)
FRESH_IN=('HDFCNIFTY.NS','NIFTYIETF.NS','JUNIORBEES.NS')
FOREIGN=('EWA','EWC','EWG','EWJ','EWU','EEM')
ARCHIVE='NIFTYBEES.NS'
PANELS={**{s:('IN',2022,2025,[s,'HDFCGOLD.NS']) for s in FRESH_IN},
        **{s:('US',2006,2025,[s,'GLD','SHY']) for s in FOREIGN},
        ARCHIVE:('IN',2016,2025,[ARCHIVE,'GOLDBEES.NS'])}


def signals(close,slow=False):
    # Only completed sessions enter this state machine.
    x=close.to_numpy(float)
    peak=close.rolling(126).max().to_numpy()
    trend=close.rolling(200).mean().to_numpy()
    moving=close.rolling(50 if slow else 10).mean().to_numpy()
    lag=21 if slow else 10
    flags=[]
    defend=False
    resume=-100
    for i,p in enumerate(x):
        if i>=199:
            if defend:
                if p>moving[i] and p>x[i-lag]:
                    defend=False
                    resume=i
            elif p<trend[i] and p<=.88*peak[i] and p<x[i-21] and (i-resume>=21 or p<=.78*peak[i]):
                defend=True
        flags.append(defend)
    return flags


def allocation(book,defend,n):
    if book==HOLD:
        w=(1.,0.,0.)
    elif book==MIX:
        w=(.70,.30,0.)
    elif book==MATCH or not defend:
        w=(.85,.15,0.)
    else:
        w=(.40,.40,.20)
    return w[:n]


class Panel:
    def __init__(self,frames,region):
        if len(frames)!=(2 if region=='IN' else 3):
            raise ValueError('Incorrect asset count.')
        self.assets=list(frames)
        self.n=len(frames)
        self.region=region
        self.markets=[Previous(f,region) for f in frames.values()]
        self.eq=self.markets[0]
        self.dates=self.eq.dates
        if any(m.dates!=self.dates for m in self.markets):
            raise ValueError('Different calendars.')
        self.fast=signals(pd.Series(self.eq.close))
        self.slow=signals(pd.Series(self.eq.close),True)
        self.c=np.column_stack([m.close for m in self.markets]).tolist()
        self.o=np.column_stack([m.open for m in self.markets]).tolist()
        self.median=np.column_stack([m.med for m in self.markets]).tolist()

    def run(self,book,first,last,mode='Base',detail=False):
        if book==OLD:
            out=self.eq.run('Adaptive',first,last,mode,detail)
            return out
        if book not in BOOKS:
            raise ValueError('Unknown portfolio.')
        start,end=self.eq.bounds(first,last)
        when,scale,limit=MODES[mode]
        flags=self.slow if book==SLOW else self.fast
        dynamic=book in (MODEL,SLOW)
        nav=peak=cash=self.eq.capital
        fees=dd=exposure=turnover=0.
        trades=caps=skipped=0
        held=[0]*self.n
        pending=[0]*self.n
        valid=True
        fills,curve=[],[]
        initial=None
        expire=-1
        for i in range(start,end):
            t=i-1
            med=self.median[t]
            close=self.c[t]
            defensive=dynamic and flags[t]
            changed=dynamic and flags[t]!=flags[t-1]
            weights=allocation(book,defensive,self.n)
            exiting=i>=end-5
            if exiting:
                pending=[-ceil(q/(end-i)) for q in held]
                signal=t
            elif i==start or changed or (dynamic and (i-start)%63==0):
                capital=cash+sum(q*p for q,p in zip(held,close))
                drift=max(abs(w-q*p/capital) for w,q,p in zip(weights,held,close))
                request=[floor(capital*w/p)-q for w,q,p in zip(weights,held,close)]
                estimate=sum(bill(abs(q),close[j],med[j],q<0,scale,self.region,j)
                             for j,q in enumerate(request))
                # Retain the cost check on discretionary rebalances. Always honor risk changes.
                if i==start or changed or (drift>=.10 and capital*drift*.02>2*estimate):
                    pending=request
                    expire=i+4
                    signal=t
                    if i==start:
                        initial=request[:]
                else:
                    skipped+=1
                    pending=[0]*self.n
            elif i>expire:
                pending=[0]*self.n
            prices=self.o[i] if when=='Open' else self.c[i]
            if any(pending):
                for j in sorted(range(self.n),key=pending.__getitem__):
                    if not pending[j]:
                        continue
                    px=prices[j]
                    q,cost,capped=fill(cash,held[j],pending[j],px,med[j],scale,self.region,j,limit)
                    caps+=int(capped)
                    if q:
                        cash-=q*px+cost
                        held[j]+=q
                        fees+=cost
                        turnover+=abs(q)*px
                        trades+=1
                        if detail:
                            fills.append(dict(signal=self.dates[signal],day=self.dates[i],symbol=self.assets[j],
                                units=q,price=px,fees=cost,cash=cash,held=held[j],median=med[j],
                                action='Exit' if exiting else 'Protect' if defensive else 'Core'))
                    pending[j]-=q
                    if not capped and not any(x<0 for x in pending):
                        pending[j]=0
            if min(held)<0 or cash<-.00001:
                raise ValueError('Unfunded allocation.')
            if i==start+4:
                valid=bool(held[0]>0 and all(held[j]>0 for j,q in enumerate(initial) if q>0))
                if not dynamic or len(set(flags[start-1:start+4]))==1:
                    valid=valid and all(held[j]>=.90*q for j,q in enumerate(initial))
            marks=self.c[i]
            gross=cash+sum(q*p for q,p in zip(held,marks))
            nav=gross-sum(bill(q,marks[j],med[j],True,scale,self.region,j) for j,q in enumerate(held))
            if not isfinite(nav) or nav<=0:
                raise ValueError('Invalid net value.')
            peak=max(peak,nav)
            dd=max(dd,1-nav/peak)
            exposure+=held[0]*marks[0]/gross
            if detail:
                curve.append([self.dates[i],nav,1-nav/peak,'Protect' if defensive else 'Core',weights[0]])
        return dict(first=self.dates[start],last=self.dates[end-1],sessions=end-start,
                    net=nav/self.eq.capital-1,dd=dd,valid=valid and not any(held),residual=sum(held),
                    fees=fees,trades=trades,skipped=skipped,turnover=turnover/self.eq.capital,caps=caps,
                    exposure=exposure/(end-start),curve=curve,fills=fills)


def verdict(run,control=HOLD):
    a,b=run[MODEL],run[control]
    valid=a['valid'] and b['valid']
    profit=valid and a['net']>0
    ahead=valid and a['net']>b['net']
    safer=valid and a['dd']<b['dd']
    return dict(valid=valid,profit=profit,ahead=ahead,safer=safer,both=ahead and safer,
                passed=profit and ahead and safer)


def capture(full,capital):
    # Ratio of summed portfolio gains in months with a positive passive return.
    returns={}
    for name,book in full.items():
        end={}
        for day,value,*_ in book['curve']:
            end[day[:7]]=value
        x=np.array([capital,*end.values()])
        returns[name]=x[1:]/x[:-1]-1
    up=returns[HOLD]>0
    denominator=returns[HOLD][up].sum()
    return {b:float(r[up].sum()/denominator) if denominator>0 else None for b,r in returns.items()}


def evaluate(frames,region,first,last):
    panel=Panel(frames,region)
    scenarios={}
    for mode in MODES:
        full={b:panel.run(b,first,last,mode,mode=='Base') for b in BOOKS}
        windows={str(y):{b:panel.run(b,y,y+1,mode) for b in BOOKS} for y in range(first,last,2)}
        score=all(verdict(group,k)['passed'] for group in [full,*windows.values()]
                  for k in (HOLD,MATCH,MIX))
        scenarios[mode]=dict(full=full,windows=windows,passed=score)
    base=scenarios['Base']['full']
    return dict(scenarios=scenarios,up=capture(base,panel.eq.capital),
                passed=all(r['passed'] for r in scenarios.values()))
