"""ETF core with a limited, quarterly stock allocation. Research accounts only."""
from math import floor
import numpy as np
from desk.core_stock import CAPITAL, CORE, fee, exit_price
from desk.adaptive_invested import affordable

SLEEVE=.15
POSITION=.05
MAX_NAMES=3
STOP=3.5


def select(m,t,held,cooldown,scale):
    rows=m.model.scan(t)
    if any(r['through']>=str(m.p.dates[t].date()) for r in rows):
        raise ValueError('Training reached signal date.')
    names=[r['symbol'] for r in rows if r['symbol'] in held and r['rank']<=12
           and r['checks']['Above 200-day average'] and r['strength']>0]
    sectors={m.p.sectors[n] for n in names}
    for r in rows:
        n=r['symbol']
        if len(names)>=MAX_NAMES:
            break
        if n in held or r['sector'] in sectors or cooldown.get(n,0)>t+1:
            continue
        if r['rank']>5 or r['status']!='Eligible':
            continue
        # Require enough predicted excess to cover both legs of a switch.
        gross=POSITION*CAPITAL
        hurdle=sum(fee(asset,gross,sell,scale) for asset in (CORE,n) for sell in (False,True))/gross
        if min(r['forecast'],r['relative'])<=hurdle:
            continue
        names.append(n)
        sectors.add(r['sector'])
    return names


def fund_order(cash,units,price,reserve,cap,scale):
    """Submit one net ETF order after allowing for planned stock purchases."""
    if cash>=reserve:
        return min(cap,affordable(CORE,cash-reserve,price,scale))
    sell=min(units,max(1,floor((reserve-cash)/price)))
    while sell<units and cash+sell*price-fee(CORE,sell*price,True,scale)<reserve:
        sell+=1
    return -sell


def simulate(m,a,b,scale=1):
    p=m.p
    if scale not in (1,2) or not 511<=a<=b<len(m.close) or m.gaps[a-1]:
        raise ValueError('Invalid execution range.')
    idx={n:j for j,n in enumerate(p.names)}
    held,stops,cooldown={},{},{}
    cash=CAPITAL
    fees=0.
    trades,marks=[],[]
    reviewed=None
    for i in range(a,b+1):
        t=i-1
        signal,day=map(lambda x:str(x.date()),p.dates[t:i+1])
        valid=not m.gaps[t] and (p.dates[i]-p.dates[t]).days<=5
        quarter=(p.dates[i].year,p.dates[i].quarter)
        review=valid and quarter!=reviewed
        close=m.close[t]
        stock_names=[n for n in held if n!=CORE]
        prev=cash+held.get(CORE,0)*close+sum(held[n]*p.c[t,idx[n]] for n in stock_names)
        if review:
            reviewed=quarter
            selected=select(m,t,held,cooldown,scale)
            orders={n:floor(min(POSITION*prev/p.c[t,idx[n]],.005*prev/(STOP*p.atr[t,idx[n]])))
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
                    cooldown[n]=i+42
            trades.append(dict(day=day,signal=signal,name=n,qty=q,price=px,fees=cost,reason=why))

        for n in stock_names:
            if n not in selected:
                trade(n,-held[n],float(p.o[i,idx[n]]),'Quarterly exit')
        units=held.get(CORE,0)
        stocks=sum(held[n]*float(p.o[i,idx[n]]) for n in held if n!=CORE)
        nav=cash+units*op+stocks
        # Avoid frequent trimming. Only reset substantial drift at a review.
        if review and stocks>.18*nav:
            for n in list(held):
                if n!=CORE:
                    px=float(p.o[i,idx[n]])
                    trade(n,min(0,floor(POSITION*nav/px)-held[n]),px,'Drift trim')
            stocks=sum(held[n]*float(p.o[i,idx[n]]) for n in held if n!=CORE)
            nav=cash+units*op+stocks
        budget=max(0.,SLEEVE*nav-stocks)
        admitted={}
        for n,q in orders.items():
            j=idx[n]
            px=float(p.o[i,j])
            if abs(px-p.c[t,j])>p.atr[t,j]:
                continue
            q=min(q,floor(POSITION*nav/px),affordable(n,budget,px,scale),floor(.01*p.liquidity[t,j]/p.c[t,j]))
            if q*px>=.02*nav:
                admitted[n]=(q,px)
                budget-=px*q+fee(n,px*q,False,scale)

        if valid:
            need=sum(q*px+fee(n,q*px,False,scale) for n,(q,px) in admitted.items())
            delta=fund_order(cash,units,op,need,floor(.01*m.liq[t]),scale)
            trade(CORE,delta,op,'Core funding')
            for n,(q,px) in admitted.items():
                q=min(q,affordable(n,cash,px,scale))
                if q:
                    trade(n,q,px,'Entry')
                    stops[n]=px-STOP*float(p.atr[t,idx[n]])
        for n,stop in list(stops.items()):
            j=idx[n]
            price=exit_price(float(p.o[i,j]),p.l[i,j],stop)
            if price is not None:
                trade(n,-held[n],price,'Trailing stop')
            else:
                stops[n]=max(stop,float(p.c[i,j]-STOP*p.atr[i,j]))
        if i==b:
            for n,q in list(held.items()):
                trade(n,-q,float(m.close[i] if n==CORE else p.c[i,idx[n]]),'Final sale')
        core=held.get(CORE,0)*float(m.close[i])
        stocks=sum(q*float(p.c[i,idx[n]]) for n,q in held.items() if n!=CORE)
        marks.append(dict(day=day,value=cash+core+stocks,core=core,stocks=stocks,cash=cash,
                          fees=fees,review=bool(review)))
    values=np.array([CAPITAL]+[x['value'] for x in marks])
    if held or abs(cash-CAPITAL+sum(x['qty']*x['price']+x['fees'] for x in trades))>.0001:
        raise ValueError('Trade reconciliation failed.')
    summary=dict(net=cash/CAPITAL-1,drawdown=float(max(1-values/np.maximum.accumulate(values))),
                 trades=len(trades),fees=fees,buys=sum(r['reason']=='Entry' for r in trades),
                 core=float(np.mean([x['core']/x['value'] for x in marks])),
                 stocks=float(np.mean([x['stocks']/x['value'] for x in marks])))
    return summary,trades,marks
