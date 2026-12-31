"""V5.3 research only. No paper ledger, worker, provider or broker access."""
from math import floor
import numpy as np
import pandas as pd
from desk.v52 import FundCosts

CAPITAL=100000.
STATIC=(.65,.35)
STRATEGIES=('Equity','Static','Rotation','Recovery')


class GoldCosts(FundCosts):
    def bill(self,gross,sell=False):
        out=super().bill(gross,sell)
        out['stt']=0.
        return out


def signals(close):
    """Weights are set after the signal close, then applied on the next bar."""
    if len(close)<253 or close.shape[1]!=2 or not close.index.is_monotonic_increasing or close.index.has_duplicates:
        raise ValueError('Expected two ordered histories with at least 253 closes.')
    c=close.to_numpy(float)
    if not np.isfinite(c).all() or (c<=0).any():
        raise ValueError('Invalid closes.')
    fast=close.rolling(50).mean().to_numpy()
    slow=close.rolling(200).mean().to_numpy()
    high=close.rolling(63).max().to_numpy()
    strength=(close.pct_change(126)+close.pct_change(252)).to_numpy()/2
    months=close.index.to_period('M')
    reduced=[False,False]
    target=np.full_like(c,np.nan)
    protected=target.copy()
    for i in range(252,len(c)):
        if i==252 or months[i]!=months[i-1]:
            spread=strength[i,0]-strength[i,1]
            eq=.85 if spread>.05 else .45 if spread<-.05 else .65
            weights=[eq,1-eq]
            for j in range(2):
                if c[i,j]<.97*slow[i,j]:
                    weights[j]*=.5
        for j in range(2):
            if reduced[j]:
                if c[i,j]>fast[i,j] and c[i,j]>c[i-21,j]:
                    reduced[j]=False
            elif c[i,j]<=.90*high[i,j] and c[i,j]<fast[i,j]:
                reduced[j]=True
            target[i,j]=weights[j]
            protected[i,j]=weights[j]*(.25 if reduced[j] else 1.)
    return {'Equity':np.tile([1.,0.],(len(c),1)),'Static':np.tile(STATIC,(len(c),1)),
            'Rotation':target,'Recovery':protected}


def execute(cash,qty,prices,target,fees,scale):
    # The target weights were fixed on the previous bar. Whole units use
    # the execution price, with sales first and no borrowing.
    value=cash+sum(q*p for q,p in zip(qty,prices))
    if min(target)<0 or sum(target)>1.0000001:
        raise ValueError('Invalid target.')
    delta=[floor(w*value/p)-q for w,p,q in zip(target,prices,qty)]
    trades=[]
    for j in sorted(range(2),key=delta.__getitem__):
        p=float(prices[j])
        q=delta[j]
        if q>0:
            q=min(q,max(0,floor(cash/(p+scale*fees[j].cost(p)))))
        if q:
            cost=scale*fees[j].cost(abs(q)*p,q<0)
            cash-=p*q+cost
            qty[j]+=q
            trades.append((j,q,p,cost))
    if cash<-.000001 or min(qty)<0:
        raise ValueError('Unfunded trade.')
    return cash,trades


class Study:
    def __init__(self,close,opening):
        if not close.index.equals(opening.index) or not close.columns.equals(opening.columns):
            raise ValueError('Mismatched execution history.')
        self.targets=signals(close)
        self.c=close.to_numpy(float)
        self.o=opening.to_numpy(float)
        if not np.isfinite(self.o).all() or (self.o<=0).any():
            raise ValueError('Invalid opening price.')
        self.dates=close.index.strftime('%Y-%m-%d').tolist()
        self.names=list(close.columns)

    def run(self,name,a,b,scale=1,execution='close',details=False):
        if not 253<=a<b-1<len(self.c) or scale not in (1,2) or execution not in ('open','close'):
            raise ValueError('Invalid run settings.')
        fees=[FundCosts(),GoldCosts()]
        monthly=name in ('Rotation','Recovery')
        targets=self.targets[name]
        cash,qty=CAPITAL,[0,0]
        curve,orders=[],[]
        peak=CAPITAL
        worst=total_fees=exposure=0.
        for i in range(a,b):
            t=i-1
            target=targets[t]
            final=i==b-1
            changed=i==a
            if monthly and i>a:
                changed=bool((target!=targets[t-1]).any())
                if not changed and self.dates[t][:7]!=self.dates[t-1][:7]:
                    values=self.c[t]*qty
                    changed=bool((np.abs(values/(cash+sum(values))-target)>.05).any())
            if changed or final:
                price=self.c[i] if final or execution=='close' else self.o[i]
                cash,trades=execute(cash,qty,price,(0.,0.) if final else target,fees,scale)
                for j,q,p,cost in trades:
                    total_fees+=cost
                    orders.append(dict(signal=self.dates[t],date=self.dates[i],symbol=self.names[j],
                                       units=q,price=p,fee=cost,reason='Final sale' if final else name))
            invested=float(self.c[i]@qty)
            equity=cash+invested
            peak=max(peak,equity)
            dd=100*(1-equity/peak)
            worst=max(worst,dd)
            exposure+=invested/equity
            if details:
                curve.append([self.dates[i],equity,dd])
        result=dict(start=self.dates[a],end=self.dates[b-1],net=100*(cash/CAPITAL-1),dd=worst,
                    annual=100*((cash/CAPITAL)**(252/(b-a))-1),costs=total_fees,trades=len(orders),
                    invested=100*exposure/(b-a))
        if details:
            result.update(curve=curve,orders=orders)
        return result


def evaluate(study,years,scale=1,execution='close'):
    b=len(study.c)
    a=b-252*years
    long={k:study.run(k,a,b,scale,execution,scale==1 and execution=='close') for k in STRATEGIES}
    blocks=[{k:study.run(k,start,start+252,scale,execution) for k in STRATEGIES} for start in range(a,b,252)]
    wins={k:sum(row['Recovery']['net']>row[k]['net'] for row in blocks) for k in STRATEGIES[:-1]}
    r=long['Recovery']
    passed=(r['net']>max(0,long['Equity']['net'],long['Static']['net'])
            and r['dd']<long['Equity']['dd'] and min(wins['Equity'],wins['Static'])>=.6*years)
    return dict(long=long,blocks=blocks,wins=wins,passed=passed,scale=scale,execution=execution)
