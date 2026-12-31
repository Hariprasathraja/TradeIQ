"""Whole-unit accounts. Stock orders use prior information and next opening fills."""
from math import floor
import numpy as np
from desk.core_stock import fee,exit_price,CAPITAL,CORE
from desk.v52 import FundCosts
from desk.v90_models import ENSEMBLE,ranking

GOLD='Gold'
PASSIVE='Hold NIFTYBEES'
MIX='Passive 85/10/5'
FLAT='Monthly 85/10/5'
OLD='85/15 selection'
FACTORS='Factors only'


def cost(n,value,sell,scale):
    if n!=GOLD or not value:
        return fee(n,value,sell,scale)
    bill=FundCosts().bill(value,sell)
    return scale*(sum(bill.values())-bill['stt'])


def afford(n,cash,px,scale):
    return max(0,floor(cash/(px+cost(n,px,False,scale))))


def eligible(row,m,t,nav,scale,method):
    j=row['j']
    p=m.p
    price=float(p.c[t,j])
    atr=float(p.atr[t,j])
    if (row['published'][:10]>=str(p.dates[t].date()) or row['idx']!=t):
        raise ValueError('Information was not available at decision time.')
    if not (.004<=atr/price<=.05 and p.liquidity[t,j]>=1e7 and price>p.ma[t,j] and row['ret63']>0):
        return 0,'Trend, volatility or liquidity'
    if (row['roe']<=0 or row['sales_growth']<=0 or row['earnings_growth']<=0 or
        (not row['bank'] and row['cash_yield']<=0) or row['quality']<.4 or row['resilience']<.25):
        return 0,'Financial health or downside risk'
    q=floor(min(.05*nav/price,.005*nav/(3.5*atr),.01*p.liquidity[t,j]/price))
    if q*price<.02*nav:
        return 0,'Position too small'
    hurdle=sum(cost(n,q*price,sell,scale) for n in (CORE,row['name']) for sell in (True,False))/(q*price)
    if method!=FACTORS and row['forecast']<=hurdle:
        return 0,'Forecast below switching cost'
    return q,'Research candidate'


def simulate(m,signals,a,b,method=ENSEMBLE,scale=1):
    if scale not in (1,2) or not 511<=a<=b<len(m.close):
        raise ValueError('Invalid trading interval')
    p=m.p
    idx={n:j for j,n in enumerate(p.names)}
    passive=method in (PASSIVE,MIX)
    stock_weight=0. if passive or method==FLAT else .15 if method==OLD else .20
    target_gold=0. if method in (PASSIVE,OLD) else .10
    target_cash=0. if method in (PASSIVE,OLD) else .05
    model=ENSEMBLE if method==OLD else method
    funded=set()
    cash=CAPITAL
    held={}
    stops={}
    cool={}
    trades=[]
    daily=[]
    fees=0.
    for i in range(a,b+1):
        t=i-1
        day=str(p.dates[i].date())
        signal=str(p.dates[t].date())
        valid=not m.gaps[t] and (p.dates[i]-p.dates[t]).days<=5

        def price(n,opening=False,prev=False):
            k=t if prev else i
            if n==CORE:
                return float(m.op[k] if opening else m.close[k])
            if n==GOLD:
                return float(m.gold_open[k] if opening else m.gold[k])
            return float(p.o[k,idx[n]] if opening else p.c[k,idx[n]])

        def execute(n,q,px,why):
            nonlocal cash,fees
            if q==0:
                return
            debit=cost(n,abs(q)*px,q<0,scale)
            fees+=debit
            cash-=q*px+debit
            held[n]=held.get(n,0)+q
            if held[n]<0 or cash<-.0001 or not np.isfinite(cash):
                raise ValueError('Unfunded position')
            if not held[n]:
                del held[n]
                if n in idx:
                    cool[n]=i+42
                    stops.pop(n,None)
            trades.append(dict(day=day,signal=signal,name=n,qty=q,price=px,cost=debit,why=why))

        prev=cash+sum(q*price(n,prev=True) for n,q in held.items())
        review=valid and t in signals and not passive
        planned=[]
        if review and stock_weight:
            rank=ranking(signals[t],model)
            keep={r['name'] for r in rank[:10] if r['roe']>0 and r['ret63']>0 and r['quality']>=.35}
            for n in list(stops):
                if n not in keep:
                    execute(n,-held[n],price(n,True),'Monthly exit')
            sectors={p.sectors[n] for n in stops}
            budget=stock_weight*prev-sum(held[n]*price(n,prev=True) for n in stops)
            for row in rank[:8]:
                n=row['name']
                if n in stops or cool.get(n,0)>i or row['sector'] in sectors:
                    continue
                if len(sectors)>=round(stock_weight/.05):
                    break
                q,_=eligible(row,m,t,prev,scale,model)
                if not q:
                    continue
                q=min(q,afford(n,budget,price(n,prev=True),scale))
                if q*price(n,prev=True)<.02*prev:
                    continue
                planned.append((n,q))
                sectors.add(row['sector'])
                budget-=q*price(n,prev=True)+cost(n,q*price(n,prev=True),False,scale)
        if valid and (review or passive or cash>prev*(target_cash+.02)):
            total=cash+sum(q*price(n,True) for n,q in held.items())
            reserved=0.
            buys=[]
            owned=sum(held[n]*price(n,True) for n in stops)
            for n,q in planned:
                op=price(n,True)
                if abs(op-price(n,prev=True))>p.atr[t,idx[n]]:
                    continue
                q=min(q,floor(.05*total/op),afford(n,stock_weight*total-owned-reserved,op,scale))
                if q*op>=.02*total:
                    reserved+=q*op+cost(n,q*op,False,scale)
                    buys.append((n,q))
            # Fund one net order per asset. Passive purchases stop once filled.
            changes={}
            for n,w,cap in [(GOLD,target_gold,m.gold_liq[t]),(CORE,1-target_cash-target_gold,m.liq[t])]:
                px=price(n,True)
                if passive:
                    amount=CAPITAL*w-sum(x['qty']*x['price']+x['cost'] for x in trades if x['name']==n)
                    q=0 if n in funded else afford(n,amount,px,scale)
                    if q<=floor(.01*cap):
                        funded.add(n)
                else:
                    target=total*w-(owned+reserved if n==CORE else 0)
                    q=floor(max(0.,target)/px)-held.get(n,0)
                    if abs(q)*px<.02*total and not (q<0 and reserved>cash):
                        q=0
                    if q<0 and not review:
                        q=0
                if q<0:
                    execute(n,q,px,'Rebalance')
                else:
                    changes[n]=min(q,floor(.01*cap))
            for n,q in buys:
                op=price(n,True)
                q=min(q,afford(n,cash,op,scale))
                if q*op>=.02*total:
                    execute(n,q,op,'Stock entry')
                    stops[n]=op-3.5*float(p.atr[t,idx[n]])
            for n,q in changes.items():
                op=price(n,True)
                q=min(q,afford(n,cash-target_cash*(CAPITAL if passive else total),op,scale))
                execute(n,q,op,'Allocation')
        for n in list(stops):
            j=idx[n]
            stop=exit_price(price(n,True),p.l[i,j],stops[n])
            if stop is not None:
                execute(n,-held[n],stop,'Trailing stop')
            else:
                stops[n]=max(stops[n],float(p.c[i,j]-3.5*p.atr[i,j]))
        if i==b:
            for n in list(held):
                execute(n,-held[n],price(n),'Final sale')
        stocks=sum(held[n]*price(n) for n in stops)
        etf=held.get(CORE,0)*price(CORE)
        gold=held.get(GOLD,0)*price(GOLD)
        daily.append(dict(day=day,value=cash+stocks+etf+gold,etf=etf,gold=gold,stocks=stocks,cash=cash,fees=fees))
    if held or abs(cash-CAPITAL+sum(r['qty']*r['price']+r['cost'] for r in trades))>1e-5:
        raise ValueError('Cash did not reconcile')
    values=np.array([CAPITAL]+[d['value'] for d in daily])
    summary=dict(net=cash/CAPITAL-1,dd=float(max(1-values/np.maximum.accumulate(values))),fees=fees,
                 entries=sum(t['why']=='Stock entry' for t in trades),trades=len(trades))
    summary.update({n:float(np.mean([d[n]/d['value'] for d in daily[:-1]])) for n in ['stocks','gold','cash','etf']})
    return summary,trades,daily
