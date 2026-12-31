"""V5.4 allocation research. Uses only the input panel, never a paper ledger."""
from math import floor
import numpy as np
import pandas as pd
from desk.v53 import FundCosts, GoldCosts, signals, CAPITAL

NAMES=('Equity','Static','Rotation','Adaptive')


def adaptive(close):
    """First completed bar of each month. No use of future month ends."""
    if (len(close)<253 or close.shape[1]!=2 or close.index.has_duplicates or
            not close.index.is_monotonic_increasing or not np.isfinite(close.values).all() or
            (close.values<=0).any()):
        raise ValueError('Invalid signal panel.')
    px=close.to_numpy(float)
    slow=close.rolling(200).mean().to_numpy()
    momentum=(close.pct_change(126)+close.pct_change(252)).to_numpy()/2
    months=close.index.to_period('M')
    w=np.full_like(px,np.nan)
    for i in range(252,len(px)):
        if i==252 or months[i]!=months[i-1]:
            trend=px[i,0]/slow[i,0]
            gold_leads=momentum[i,1]-momentum[i,0]>.05
            eq=.40 if gold_leads else 1. if trend>=.97 else .65
            current=(eq,1-eq)
        w[i]=current
    return w


def charge(gross,sell,j,scale,region):
    if region=='US':
        # All-in USD stress proxy, no Indian debit charges.
        return scale*(.001*gross+1.)
    if region!='IN':
        raise ValueError('Unknown region.')
    return scale*(FundCosts if j==0 else GoldCosts)(slippage=10).cost(gross,sell)


def trade(cash,units,px,target,scale,region):
    """Fill prior weights at the reference print. Sales fund purchases."""
    if (not np.isfinite([*target,*px,cash]).all() or min(px)<=0 or min(target)<0 or
            sum(target)>1.00000001 or min(units)<0 or cash<-.000001):
        raise ValueError('Invalid inputs or leverage.')
    value=cash+sum(q*p for q,p in zip(units,px))
    changes=[floor(value*w/p)-q for w,p,q in zip(target,px,units)]
    trades=[]
    for j in sorted(range(2),key=changes.__getitem__):
        price=float(px[j])
        q=changes[j]
        if q>0:
            fixed=scale if region=='US' else 0.
            unit_cost=charge(price,False,j,scale,region)-fixed
            q=min(q,max(0,floor((cash-fixed)/(price+unit_cost))))
        if not q:
            continue
        fee=charge(abs(q)*price,q<0,j,scale,region)
        cash-=q*price+fee
        units[j]+=q
        trades.append((j,q,price,fee))
    if cash<-.000001 or min(units)<0:
        raise ValueError('Unfunded allocation.')
    return cash,trades


class Panel:
    def __init__(self,close,opening,region='IN'):
        if (not close.index.equals(opening.index) or not close.columns.equals(opening.columns)
                or not np.isfinite(opening.values).all() or (opening.values<=0).any()):
            raise ValueError('Opening prices do not align.')
        self.targets={k:w for k,w in signals(close).items() if k in NAMES}
        self.targets['Adaptive']=adaptive(close)
        self.region=region
        self.c=close.to_numpy(float)
        self.o=opening.to_numpy(float)
        self.dates=close.index.strftime('%Y-%m-%d').tolist()
        self.symbols=close.columns.tolist()
        self.review=np.r_[False,close.index.to_period('M')[1:]!=close.index.to_period('M')[:-1]]

    def run(self,key,a,b,scale=1,execution='open',detail=False):
        if not 253<=a<b-1<len(self.c) or scale not in (1,2) or execution not in ('open','close'):
            raise ValueError('Invalid test window.')
        targets=self.targets[key]
        units=[0,0]
        cash=peak=CAPITAL
        total_fees=turnover=dd=exposure=0.
        count=0
        curve=[]
        fills=[]
        for i in range(a,b):
            t=i-1
            w=targets[t]
            final=i==b-1
            due=i==a or final
            if not due and self.review[t] and key in ('Rotation','Adaptive'):
                amounts=self.c[t]*units
                drift=float(np.max(np.abs(amounts/(cash+sum(amounts))-w)))
                # Reproduce V5.3 turnover rules. V5.4 tolerates small deviations.
                due=(drift>.05 or bool((w!=targets[t-1]).any())) if key=='Rotation' else drift>=.08
            if due:
                px=self.c[i] if final or execution=='close' else self.o[i]
                cash,orders=trade(cash,units,px,(0.,0.) if final else w,scale,self.region)
                for j,q,p,fee in orders:
                    total_fees+=fee
                    turnover+=abs(q)*p
                    count+=1
                    if detail:
                        fills.append(dict(signal=self.dates[t],date=self.dates[i],symbol=self.symbols[j],
                                          quantity=q,price=p,charge=fee,final=final))
            equity=float(units[0]*self.c[i,0])
            value=equity+cash+float(units[1]*self.c[i,1])
            peak=max(peak,value)
            depth=100*(1-value/peak)
            dd=max(dd,depth)
            exposure+=equity/value
            if detail:
                curve.append([self.dates[i],value,depth])
        res=dict(start=self.dates[a],end=self.dates[b-1],net=100*(cash/CAPITAL-1),
                 annual=100*((cash/CAPITAL)**(252/(b-a))-1),dd=dd,fees=total_fees,trades=count,
                 equity_pct=100*exposure/(b-a),gross_traded=turnover)
        if detail:
            res.update(curve=curve,fills=fills)
        return res


def assess(panel,years,scale=1,execution='open'):
    stop=len(panel.c)
    start=stop-252*years
    def group(a,b,detail=False):
        return {name:panel.run(name,a,b,scale,execution,detail) for name in NAMES}
    full=group(start,stop,scale==1 and execution=='open')
    blocks=[group(a,a+252) for a in range(start,stop,252)]
    tests={}
    for ref in NAMES[:-1]:
        win=lambda b: b['Adaptive']['net']>b[ref]['net']
        smaller=lambda b: b['Adaptive']['dd']<b[ref]['dd']
        tests[ref]=dict(wins=sum(map(win,blocks)),lower=sum(map(smaller,blocks)),
                        both=sum(win(x) and smaller(x) for x in blocks),
                        excess=full['Adaptive']['net']-full[ref]['net'],
                        dd_saved=full[ref]['dd']-full['Adaptive']['dd'])
    r=full['Adaptive']
    checks={'Positive net':r['net']>0,'Beat equity':tests['Equity']['excess']>0,
            'Beat static':tests['Static']['excess']>0,'Lower drawdown':tests['Equity']['dd_saved']>0,
            'Consistent vs equity':tests['Equity']['wins']>=.6*years,
            'Consistent vs static':tests['Static']['wins']>=.6*years,
            'Both goals together':tests['Equity']['both']>=.5*years}
    return dict(full=full,blocks=blocks,tests=tests,checks=checks,passed=all(checks.values()),
                scale=scale,execution=execution)
