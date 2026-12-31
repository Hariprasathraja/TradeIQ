"""Fully invested adaptive research strategy. No writes to any paper account."""
from math import floor
import numpy as np
from desk.core_stock import CAPITAL, CORE, fee, select, exit_price, target_mode


def defense(close, mean, peak, previous):
    if close < .97*mean and close <= .90*peak:
        return True
    if close >= mean or close >= .95*peak:
        return False
    return bool(previous)


def affordable(n,cash,op,scale):
    return max(0,floor(cash/(op+fee(n,op,False,scale))))


def simulate(m,a,b,scale=1,legacy_switch=False):
    p=m.p
    if scale not in (1,2) or not 511<=a<=b<len(m.close) or m.gaps[a-1]:
        raise ValueError('Invalid execution range.')
    idx={n:j for j,n in enumerate(p.names)}
    held,stops,cooldown={},{},{}
    cash=CAPITAL
    fees=0.
    trades,marks=[],[]
    prior=None
    for i in range(a,b+1):
        t=i-1
        signal,day=map(lambda x:str(x.date()),p.dates[t:i+1])
        valid=not m.gaps[t] and (p.dates[i]-p.dates[t]).days<=5
        close,ma=m.close[t],m.ma[t]
        reduced=(target_mode(close,ma,prior) if legacy_switch else
                 defense(close,ma,max(m.close[t-125:t+1]),prior)) if valid else bool(prior)
        review=valid and (prior is None or reduced!=prior or p.dates[t].month!=p.dates[t-1].month)
        stock_names=[n for n in held if n!=CORE]
        prev=cash+held.get(CORE,0)*close+sum(held[n]*p.c[t,idx[n]] for n in stock_names)
        if review:
            selected=[] if reduced else select(m,t,held,cooldown,scale)
            orders={n:floor(min(.06*prev/p.c[t,idx[n]],.0075*prev/(3*p.atr[t,idx[n]])))
                    for n in selected if n not in held}
        else:
            selected=stock_names
            orders={}
        # Selection and requested stock sizes use only prior closes. Opening prices
        # determine actual fills, how many ETF units to release, and spare cash.
        op=float(m.op[i])
        def trade(n,q,px,why):
            nonlocal cash,fees
            if not q:
                return
            cost=fee(n,abs(q)*px,q<0,scale)
            cash-=q*px+cost
            fees+=cost
            held[n]=held.get(n,0)+q
            if held[n]<0 or cash<-.000001:
                raise ValueError('Overdrawn account.')
            if not held[n]:
                del held[n]
                stops.pop(n,None)
                if n!=CORE:
                    cooldown[n]=i+20
            trades.append(dict(day=day,signal=signal,name=n,qty=q,price=px,fees=cost,reason=why))

        for n in stock_names:
            if n not in selected:
                trade(n,-held[n],float(p.o[i,idx[n]]),'Defense' if reduced else 'Selection')
        budget=max(0.,.3*prev-sum(q*p.o[i,idx[n]] for n,q in held.items() if n!=CORE))
        admitted={}
        for n,q in orders.items():
            j=idx[n]
            px=float(p.o[i,j])
            if abs(px-p.c[t,j])>p.atr[t,j]:
                continue
            q=min(q,affordable(n,budget,px,scale),floor(.01*p.liquidity[t,j]/p.c[t,j]))
            if q:
                admitted[n]=(q,px)
                budget-=px*q+fee(n,px*q,False,scale)

        units=held.get(CORE,0)
        cap=floor(.01*m.liq[t]) if valid else 0
        if reduced and valid:
            # Restore 40% only outside a five-point band.
            value=cash+units*op
            target=floor(.40*value/op)
            if abs(units*op/value-.40)>=.05:
                delta=target-units
                trade(CORE,min(delta,cap,affordable(CORE,cash,op,scale)),op,'Defense')
        elif valid:
            need=sum(q*px+fee(n,q*px,False,scale) for n,(q,px) in admitted.items())
            if need>cash and units:
                lo,hi=0,units
                while lo<hi:
                    mid=(lo+hi)//2
                    if cash+op*mid-fee(CORE,op*mid,True,scale)>=need:
                        hi=mid
                    else:
                        lo=mid+1
                trade(CORE,-lo,op,'Fund stock entries')
            for n,(q,px) in admitted.items():
                q=min(q,affordable(n,cash,px,scale))
                if q:
                    trade(n,q,px,'Entry')
                    stops[n]=px-3*float(p.atr[t,idx[n]])
            # Never reinvest an intraday stop at the same day's earlier open.
            trade(CORE,min(cap,affordable(CORE,cash,op,scale)),op,'Invest available cash')
        if valid:
            prior=reduced
        for n,stop in list(stops.items()):
            j=idx[n]
            price=exit_price(float(p.o[i,j]),p.l[i,j],stop)
            if price is not None:
                trade(n,-held[n],price,'Trailing stop')
            else:
                stops[n]=max(stop,float(p.c[i,j]-3*p.atr[i,j]))
        if i==b:
            for n,q in list(held.items()):
                trade(n,-q,float(m.close[i] if n==CORE else p.c[i,idx[n]]),'Final sale')
        core=held.get(CORE,0)*float(m.close[i])
        stocks=sum(q*float(p.c[i,idx[n]]) for n,q in held.items() if n!=CORE)
        marks.append(dict(day=day,value=cash+core+stocks,core=core,stocks=stocks,cash=cash,
                          defense=bool(reduced),fees=fees))
    values=np.array([CAPITAL]+[x['value'] for x in marks])
    if held or abs(cash-CAPITAL+sum(x['qty']*x['price']+x['fees'] for x in trades))>.0001:
        raise ValueError('Trade reconciliation failed.')
    normal=[x for x in marks[:-1] if not x['defense']]
    summary=dict(net=cash/CAPITAL-1,drawdown=float(max(1-values/np.maximum.accumulate(values))),
                 trades=len(trades),fees=fees,buys=sum(r['reason']=='Entry' for r in trades),
                 defensive_days=sum(x['defense'] for x in marks),
                 normal_cash=float(np.mean([x['cash']/x['value'] for x in normal])) if normal else None,
                 core=float(np.mean([x['core']/x['value'] for x in marks])),
                 stocks=float(np.mean([x['stocks']/x['value'] for x in marks])))
    return summary,trades,marks
