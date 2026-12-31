"""V5.5 offline portfolio model. No broker, journal or network access."""
from math import floor, sqrt
import numpy as np
import pandas as pd
from desk.v54 import adaptive, charge, CAPITAL

METHODS=('Equity','Static','Adaptive','Regime')
LIMIT=.01
LIFE=5


def regimes(close):
    # All classifications describe the just-completed session.
    c=close.to_numpy(float)
    sma=close.rolling(200).mean().to_numpy()
    fast=close.rolling(50).mean().to_numpy()
    q=close.pct_change(63).to_numpy()
    score=(close.pct_change(126)+close.pct_change(252)).to_numpy()/2
    months=close.index.to_period('M')
    bull=(c[:,0]>sma[:,0]) & (fast[:,0]>sma[:,0]) & (q[:,0]>0)
    weak=(c[:,0]<.97*sma[:,0]) & (q[:,0]<0)
    w=np.full_like(c,np.nan)
    states=['Warm-up']*len(c)
    defensive=False
    for i in range(252,len(c)):
        monthly=i==252 or months[i]!=months[i-1]
        if monthly:
            if weak[i]:
                defensive=True
            elif bull[i] or c[i,0]>1.03*sma[i,0]:
                defensive=False
            lead=score[i,1]-score[i,0]>.05
            state='Defensive' if defensive else 'Gold lead' if lead else 'Uptrend' if bull[i] else 'Mixed'
            equity=.50 if lead or defensive else .95
            target=(equity,1-equity)
        states[i]=state
        w[i]=target
    return w,states,bull


def bill(q,price,median,sell,scale,region,j):
    if q==0:
        return 0.
    gross=q*price
    # Hypothetical extra 15 bp at one percent of trailing median volume.
    return charge(gross,sell,j,scale,region)+scale*gross*.0015*sqrt(q/(median*LIMIT))


def fill(cash,held,requested,price,median,scale,region,j,limit=LIMIT):
    """Limit requests using prior data. At the fill only reduce for available cash."""
    if not 0<limit<=LIMIT or median<=0 or price<=0 or held<0 or cash<0:
        raise ValueError('Invalid fill inputs.')
    cap=floor(median*limit)
    q=max(-held,-cap,min(requested,cap))
    restricted=abs(requested)>cap
    def cost(n):
        return bill(abs(n),price,median,n<0,scale,region,j)
    if q>0 and q*price+cost(q)>cash:
        lo,hi=0,q
        while lo<hi:
            mid=(lo+hi+1)//2
            if mid*price+cost(mid)<=cash:
                lo=mid
            else:
                hi=mid-1
        q=lo
    fee=cost(q)
    if cash-q*price-fee<0:
        q=0
        fee=0.
    return q,fee,restricted


class Panel:
    def __init__(self,close,opening,volume,region='IN'):
        for frame in (close,opening,volume):
            if (not frame.index.equals(close.index) or not frame.columns.equals(close.columns)
                    or not np.isfinite(frame.values).all() or (frame.values<=0).any()):
                raise ValueError('Need aligned positive prices and volumes.')
        targets=adaptive(close)
        w,self.states,self.bull=regimes(close)
        self.targets={'Equity':np.tile([1.,0.],(len(close),1)),
                      'Static':np.tile([.65,.35],(len(close),1)),
                      'Adaptive':targets,'Regime':w}
        self.c=close.to_numpy(float)
        self.o=opening.to_numpy(float)
        self.adv=volume.rolling(20).median().to_numpy(float)
        self.dates=close.index.strftime('%Y-%m-%d').tolist()
        self.names=close.columns.tolist()
        self.region=region

    def run(self,name,start,end,scale=1,mode='open',limit=LIMIT,detail=False):
        if not 253<=start<end-1<len(self.c) or scale not in (1,2) or mode not in ('open','close'):
            raise ValueError('Invalid simulation interval.')
        target=self.targets[name]
        cash=peak=value=CAPITAL
        held=[0,0]
        pending=[0,0]
        expire=-1
        fees=worst=exposure=peak_part=0.
        trades=restricted=cancelled=0
        bull_factor=1.
        bull_days=0
        curve=[]
        fills=[]
        for i in range(start,end):
            t=i-1
            final=i==end-1
            desired=target[t]
            if not final:
                due=i==start
                if not due and name in ('Regime','Adaptive'):
                    monthly=self.dates[t][:7]!=self.dates[t-1][:7]
                    change=bool((desired!=target[t-1]).any())
                    if monthly or change:
                        drift=max(abs(held[j]*self.c[t,j]/value-desired[j]) for j in (0,1))
                        due=drift>=.08
                        if change and not due and any(pending):
                            cancelled+=1
                            pending=[0,0]
                if due:
                    cancelled+=int(any(pending))
                    pending=[floor(value*desired[j]/self.c[t,j])-held[j] for j in (0,1)]
                    expire=i+LIFE-1
                    signal=self.dates[t]
                if any(pending):
                    for j in sorted((0,1),key=pending.__getitem__):
                        if not pending[j]:
                            continue
                        price=float((self.o if mode=='open' else self.c)[i,j])
                        vol=float(self.adv[t,j])
                        q,cost,capped=fill(cash,held[j],pending[j],price,vol,scale,self.region,j,limit)
                        restricted+=int(capped)
                        if q:
                            cash-=q*price+cost
                            held[j]+=q
                            pending[j]-=q
                            trades+=1
                            fees+=cost
                            part=100*abs(q)/vol
                            peak_part=max(peak_part,part)
                            if detail:
                                fills.append(dict(signal=signal,day=self.dates[i],symbol=self.names[j],
                                                  quantity=q,price=price,fees=cost,volume_pct=part))
                        # A cash-limited buy is complete unless sales still need to fund it.
                        if not capped and pending[j]>0 and min(pending)>=0:
                            pending[j]=0
                    if i==expire and any(pending):
                        cancelled+=1
                        pending=[0,0]
            prev=value
            value=cash+float(self.c[i]@held)
            if final:
                # End valuation is an estimate. Never insert an unlimited liquidation fill.
                cancelled+=int(any(pending))
                exit_cost=sum(bill(held[j],float(self.c[i,j]),float(self.adv[t,j]),True,scale,self.region,j) for j in (0,1))
                exit_ratio=max(held[j]/float(self.adv[t,j]) for j in (0,1))
                value-=exit_cost
            if min(held)<0 or cash<-.00001 or value<=0:
                raise ValueError('Invalid portfolio balance.')
            peak=max(peak,value)
            dd=100*(1-value/peak)
            worst=max(worst,dd)
            exposure+=held[0]*self.c[i,0]/(value+(exit_cost if final else 0))
            if self.bull[t]:
                bull_factor*=value/prev
                bull_days+=1
            if detail:
                curve.append([self.dates[i],value,dd,self.states[t]])
        result=dict(start=self.dates[start],end=self.dates[end-1],net=100*(value/CAPITAL-1),dd=worst,
                    exposure=100*float(exposure)/(end-start),fees=fees+exit_cost,exit_cost=exit_cost,
                    exit_pct=exit_ratio*100,exit_ok=exit_ratio<=limit,trades=trades,peak_pct=peak_part,
                    restricted=restricted,cancelled=cancelled,bull_days=bull_days,bull_net=100*(bull_factor-1))
        if detail:
            result.update(curve=curve,fills=fills)
        return result


def evaluate(panel,years,scale=1,mode='open',limit=LIMIT):
    b=len(panel.c)
    a=b-years*252
    def group(i,j,detail=False):
        return {k:panel.run(k,i,j,scale,mode,limit,detail) for k in METHODS}
    full=group(a,b,scale==1 and mode=='open' and limit==LIMIT)
    blocks=[group(i,i+252) for i in range(a,b,252)]
    def wins(ref):
        return sum(r['Regime']['net']>r[ref]['net'] for r in blocks)
    both=sum(r['Regime']['net']>r['Equity']['net'] and r['Regime']['dd']<r['Equity']['dd'] for r in blocks)
    r=full['Regime']
    checks={'Return above zero and both passive portfolios':r['net']>max(0,full['Equity']['net'],full['Static']['net']),
            'Lower drawdown than equity':r['dd']<full['Equity']['dd'],
            'Beat each passive comparison in 60% of blocks':min(wins('Equity'),wins('Static'))>=.6*years,
            'Both goals in at least half the blocks':both>=.5*years,
            'Exit within volume limit':all(x[k]['exit_ok'] for x in [full,*blocks] for k in ('Regime','Equity','Static')),
            'Each portfolio received a fill':all(x[k]['trades']>0 for x in [full,*blocks] for k in METHODS)}
    return dict(full=full,blocks=blocks,wins=wins('Equity'),static_wins=wins('Static'),both=both,
                checks=checks,passed=all(checks.values()),scale=scale,mode=mode,limit=limit)
