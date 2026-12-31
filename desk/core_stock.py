"""Hybrid research portfolio. Signals at close, execution at next open, paper only."""
from math import floor
import numpy as np
from desk.v52 import FundCosts
from risk.charges import Delivery

CAPITAL = 100000.
MODES = ['Hybrid','Hold ETF','Hold stocks','Hold 70/30']
CORE = 'ETF'


def fee(name, gross, sell, scale):
    if not gross:
        return 0.
    # Double the entire estimated debit in the stress scenario.
    return scale*(FundCosts() if name==CORE else Delivery()).cost(gross,sell)


def target_mode(close, average, reduced):
    if close < .97*average:
        return True
    if close > 1.03*average:
        return False
    return reduced if reduced is not None else close<average


def exit_price(op, low, stop):
    if op<=stop:
        return op
    if low<=stop:
        return stop
    return None


def select(m, i, held, cooldown, scale):
    """Keep high-ranked incumbents and screen for positive net expected returns."""
    rows = m.model.scan(i)
    if any(r['through']>=str(m.p.dates[i].date()) for r in rows):
        raise ValueError('Future label detected.')
    keep = [r['symbol'] for r in rows if r['symbol'] in held and r['rank']<=12
            and r['checks']['Above 200-day average'] and r['strength']>0]
    names = list(keep)
    sectors = {m.p.sectors[n] for n in names}
    for r in rows:
        n = r['symbol']
        if len(names)>=5:
            break
        if n in held or r['sector'] in sectors or cooldown.get(n,0)>i:
            continue
        if (r['rank']>8 or r['relative']<=0 or r['strength']<=0 or r['sector_return']<=0
                or not r['checks']['Above 200-day average'] or not r['checks']['Liquid with positive volume']
                or not .004<=r['atr']/r['price']<=.05):
            continue
        gross = CAPITAL*.06
        friction = (fee(n,gross,False,scale)+fee(n,gross,True,scale))/gross
        if r['forecast']<=friction:
            continue
        names.append(n)
        sectors.add(r['sector'])
    return names


def run(m, a, b, mode, scale):
    p = m.p
    if mode not in MODES or scale not in (1,2) or not 511<=a<=b<len(m.close):
        raise ValueError('Invalid simulation window.')
    hybrid = mode==MODES[0]
    cash = CAPITAL
    held,stops,cooldown = {},{},{}
    trades,curve = [],[]
    fees = 0.
    prior = None
    turnover = 0.
    blocked = 0
    j = {n:k for k,n in enumerate(p.names)}
    for i in range(a,b+1):
        t = i-1
        signal,day = [str(d.date()) for d in p.dates[t:i+1]]
        if i==a and m.gaps[t]:
            raise ValueError('Unverified first open.')
        reduced = target_mode(m.close[t],m.ma[t],prior) if hybrid else False
        review = i==a or (hybrid and (reduced!=prior or p.dates[t].month!=p.dates[t-1].month))
        if hybrid and (m.gaps[t] or (p.dates[i]-p.dates[t]).days>5):
            review = False
        prev = {n:float(p.c[t,k]) for n,k in j.items()}
        prev[CORE] = float(m.close[t])
        equity = cash+sum(q*prev[n] for n,q in held.items())
        target = {}
        if review:
            weight = (.4 if reduced else .7) if hybrid else {'Hold ETF':1.,'Hold stocks':0.,'Hold 70/30':.7}[mode]
            if hybrid:
                names = [] if reduced else select(m,t,held,cooldown,scale)
                if CORE in held and abs(held[CORE]*prev[CORE]/equity-weight)<.05:
                    target[CORE] = held[CORE]
                else:
                    target[CORE] = floor(weight*equity/prev[CORE])
                for n in names:
                    if n in held:
                        target[n] = held[n]
                    else:
                        target[n] = floor(min(.06*equity/prev[n],.0075*equity/(3*p.atr[t,j[n]])))
                prior = reduced
            else:
                # Passive budgets, priced at the first tradable open.
                target = {n:(1-weight)*CAPITAL/len(p.names) for n in p.names}
                target[CORE] = weight*CAPITAL
        opens = {n:float(p.o[i,k]) for n,k in j.items()}
        opens[CORE] = float(m.op[i])
        closes = {n:float(p.c[i,k]) for n,k in j.items()}
        closes[CORE] = float(m.close[i])
        def trade(n,qty,px,why):
            nonlocal cash,fees,turnover
            if not qty:
                return
            bill = fee(n,abs(qty)*px,qty<0,scale)
            fees += bill
            turnover += abs(qty)*px
            cash -= qty*px+bill
            held[n] = held.get(n,0)+qty
            if cash<-.00001 or held[n]<0:
                raise ValueError('Invalid funding.')
            if not held[n]:
                del held[n]
                stops.pop(n,None)
                if n!=CORE:
                    cooldown[n] = i+20
            trades.append(dict(day=day,signal=signal,name=n,qty=qty,price=px,fees=bill,reason=why))
        if review and hybrid:
            for n,q in list(held.items()):
                trade(n,min(0,target.get(n,0)-q),opens[n],'Reduce' if reduced else 'Rebalance')
        if review:
            budget = max(0.,.30*equity-sum(q*opens[n] for n,q in held.items() if n!=CORE))
            for n in [CORE,*[s for s in target if s!=CORE]]:
                op = opens[n]
                unit = op+fee(n,op,False,scale)
                qty = max(0,target[n]-held.get(n,0)) if hybrid else floor(target[n]/unit)
                if not qty:
                    continue
                if hybrid and n!=CORE:
                    if abs(op-prev[n])>p.atr[t,j[n]] or cooldown.get(n,0)>i:
                        blocked += 1
                        continue
                    qty = min(qty,floor(budget/unit))
                median = m.liq[t] if n==CORE else p.liquidity[t,j[n]]/prev[n]
                limit = floor(.01*median)
                if qty>limit:
                    blocked += 1
                qty = min(qty,limit,floor(max(0,cash)/unit))
                trade(n,qty,op,'Entry' if n!=CORE else 'Core')
                if hybrid and n!=CORE and qty:
                    budget -= qty*unit
                    stops[n] = op-3*float(p.atr[t,j[n]])
        if hybrid:
            for n,stop in list(stops.items()):
                price = exit_price(opens[n],p.l[i,j[n]],stop)
                if price is not None:
                    trade(n,-held[n],price,'Trailing stop')
                else:
                    stops[n] = max(stop,closes[n]-3*float(p.atr[i,j[n]]))
        if i==b:
            for n,q in list(held.items()):
                trade(n,-q,closes[n],'Final sale')
        value = cash+sum(q*closes[n] for n,q in held.items())
        curve.append(dict(date=day,value=value,fees=fees,cash=cash,core=held.get(CORE,0)*closes[CORE],
                          stocks=sum(q*closes[n] for n,q in held.items() if n!=CORE)))
    values = np.array([CAPITAL]+[row['value'] for row in curve])
    if abs(cash-CAPITAL+sum(x['qty']*x['price']+x['fees'] for x in trades))>.0001:
        raise ValueError('Unreconciled trades')
    summary = dict(net=cash/CAPITAL-1, drawdown=float(max(1-values/np.maximum.accumulate(values))),
                   trades=len(trades), fees=fees,turnover=turnover/CAPITAL,blocked=blocked,
                   buys=sum(t['qty']>0 and t['name']!=CORE for t in trades),
                   stops=sum(t['reason']=='Trailing stop' for t in trades),
                   core=float(np.mean([r['core']/r['value'] for r in curve])),
                   stocks=float(np.mean([r['stocks']/r['value'] for r in curve])))
    return summary,trades,curve
