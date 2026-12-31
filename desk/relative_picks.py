"""ETF-relative selection and independent, equal-budget trade comparisons."""
from math import floor
import numpy as np
from desk.index_core import CAPITAL,CORE,fee,exit_price,fund_order,affordable,POSITION,SLEEVE,MAX_NAMES,STOP

HORIZON=42
INTERVAL=21


def forecasts(m,t):
    """Train directly on stock minus ETF returns with labels ending before t."""
    p=m.p
    dates=np.arange(t-HORIZON-1,max(199,t-1260),-HORIZON)
    if t<510 or len(dates)<7:
        raise ValueError('Insufficient completed training windows.')
    x=m.model.features[dates].reshape(-1,m.model.features.shape[-1])
    fund=m.close[dates+HORIZON]/m.op[dates+1]
    prices=m.p.c[dates+HORIZON]/m.p.o[dates+1]
    y=np.clip(prices-fund[:,None],-.30,.30).ravel()
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError('Invalid training prices.')
    center=x.mean(0)
    x=x-center
    beta=np.linalg.solve(x.T@x+.25*len(x)*np.eye(x.shape[1]),x.T@(y-y.mean()))
    return y.mean()+(m.model.features[t]-center)@beta


def initial():
    return dict(cash=CAPITAL,units=0,hold={},cool={},pending=[],count=0,fees=0.)


def plan(m,t,state,scale):
    p=m.p
    fc=forecasts(m,t)
    nav=state['cash']+state['units']*float(m.close[t])
    nav+=sum(h['qty']*float(p.c[t,p.names.index(n)]) for n,h in state['hold'].items())
    sectors={p.sectors[n] for n in state['hold']}
    ideas=[]
    for j,n in enumerate(p.names):
        if n in state['hold'] or state['cool'].get(n,0)>state['count']:
            continue
        px,atr=map(float,(p.c[t,j],p.atr[t,j]))
        q=floor(min(POSITION*nav/px,.005*nav/(STOP*atr),.01*p.liquidity[t,j]/px)) if atr>0 else 0
        if q*px<.02*nav or not .004<=atr/px<=.05 or p.liquidity[t,j]<1e7 or p.v[t,j]<=0:
            continue
        if px<=p.ma[t,j] or not m.model.weekly_ok[t,j] or px<=p.c[t-63,j]:
            continue
        excess=[px/p.c[t-d,j]-m.close[t]/m.close[t-d] for d in (63,126)]
        if min(excess)<=0:
            continue
        hurdle=sum(fee(a,q*px,s,scale) for a in (CORE,n) for s in (True,False))/(q*px)
        if not np.isfinite(fc[j]) or fc[j]<=hurdle:
            continue
        score=(fc[j]-hurdle)/max(.01,atr/px)
        ideas.append(dict(name=n,qty=q,price=px,atr=atr,score=float(score),
                          forecast=float(fc[j]),hurdle=float(hurdle),signal=str(p.dates[t].date())))
    selected=[]
    for idea in sorted(ideas,key=lambda r:(-r['score'],r['name'])):
        if len(selected)+len(state['hold'])>=MAX_NAMES:
            break
        sector=p.sectors[idea['name']]
        if sector not in sectors:
            selected.append(idea)
            sectors.add(sector)
    return selected


def matched(name,qty,entry,exit_px,etf_entry,etf_exit,scale):
    """Invest the stock's initial debit in whole ETF units, keep leftover cash."""
    gross=entry*qty
    budget=gross+fee(name,gross,False,scale)
    units=affordable(CORE,budget,etf_entry,scale)
    paid=units*etf_entry
    idle=budget-paid-fee(CORE,paid,False,scale)
    if idle<-.00001 or not units:
        raise ValueError('ETF match not affordable.')
    stock=qty*exit_px-fee(name,qty*exit_px,True,scale)-budget
    fund=idle+units*etf_exit-fee(CORE,units*etf_exit,True,scale)-budget
    return dict(budget=budget,stock=stock,etf=fund,edge=stock-fund,etf_units=units,idle=idle)


def comparison(h,day,px,reason,etf_open,etf_close,scale,at_open):
    proxy=reason=='Trailing stop' and not at_open
    etf=etf_open if at_open else etf_close
    args=(h['name'],h['qty'],h['entry'],px,h['etf_entry'])
    r=matched(*args,etf,scale)
    alternate=matched(*args,etf_open,scale)['edge'] if proxy else r['edge']
    return dict(r,name=h['name'],signal=h['signal'],opened=h['opened'],sold=day,qty=h['qty'],
                entry=h['entry'],exit=px,reason=reason,proxy=proxy,open_edge=alternate,
                etf_entry=h['etf_entry'],etf_exit=etf)


def step(m,i,state,scale=1,final=False):
    """Execute only previously committed orders, then update the closing state."""
    p=m.p
    day=str(p.dates[i].date())
    op,close=float(m.op[i]),float(m.close[i])
    holdings=state['hold']
    matches,orders=[],[]
    valid=not m.gaps[i-1] and (p.dates[i]-p.dates[i-1]).days<=5
    jmap={n:j for j,n in enumerate(p.names)}
    def fill(n,q,px,reason):
        if not q:
            return
        cost=fee(n,abs(q)*px,q<0,scale)
        state['fees']+=cost
        state['cash']-=q*px+cost
        if state['cash']<-.000001:
            raise ValueError('Unfunded order.')
        if n==CORE:
            state['units']+=q
            if state['units']<0:
                raise ValueError('Negative ETF units.')
        orders.append(dict(day=day,name=n,qty=q,price=px,fees=cost,reason=reason))

    def sell(n,px,why,at_open):
        h=holdings.pop(n)
        fill(n,-h['qty'],px,why)
        matches.append(comparison(h,day,px,why,op,close,scale,at_open))
        state['cool'][n]=state['count']+42

    nav=state['cash']+state['units']*op
    stocks=sum(h['qty']*float(p.o[i,jmap[n]]) for n,h in holdings.items())
    nav+=stocks
    budget=max(0.,SLEEVE*nav-stocks)
    admitted=[]
    reserve=0.
    if valid:
        for r in state['pending']:
            n=r['name']
            if r['signal']!=str(p.dates[i-1].date()) or n in holdings:
                raise ValueError('Incorrect entry date or duplicate.')
            px=float(p.o[i,jmap[n]])
            if abs(px-r['price'])>r['atr']:
                continue
            q=min(r['qty'],floor(POSITION*nav/px),affordable(n,budget,px,scale))
            if q*px<.02*nav:
                continue
            debit=q*px+fee(n,q*px,False,scale)
            reserve+=debit
            budget-=debit
            admitted.append(dict(r,qty=q,entry=px,opened=day,etf_entry=op,age=0,stop=px-STOP*r['atr']))
        cap=floor(.01*m.liq[i-1])
        change=fund_order(state['cash'],state['units'],op,reserve,cap,scale)
        fill(CORE,change,op,'Core funding')
        for h in admitted:
            fill(h['name'],h['qty'],h['entry'],'Entry')
            holdings[h['name']]=h
    state['pending']=[]
    for n,h in list(holdings.items()):
        j=jmap[n]
        opening=float(p.o[i,j])
        stop=exit_price(opening,p.l[i,j],h['stop'])
        h['age']+=1
        if stop is not None:
            sell(n,stop,'Trailing stop',opening<=h['stop'])
        elif h['age']>=HORIZON or final:
            sell(n,float(p.c[i,j]),'Horizon' if h['age']>=HORIZON else 'Final sale',False)
        else:
            h['stop']=max(h['stop'],float(p.c[i,j]-STOP*p.atr[i,j]))
    if final:
        fill(CORE,-state['units'],close,'Final sale')
    state['count']+=1
    core=state['units']*close
    stocks=sum(h['qty']*float(p.c[i,jmap[n]]) for n,h in holdings.items())
    mark=dict(day=day,cash=state['cash'],core=core,stocks=stocks,value=state['cash']+core+stocks,fees=state['fees'])
    return mark,orders,matches


def simulate(m,a,b,scale=1):
    if not 511<=a<=b<len(m.close) or scale not in (1,2) or m.gaps[a-1]:
        raise ValueError('Invalid test.')
    state=initial()
    trades,marks,pairs=[],[],[]
    for i in range(a,b+1):
        if state['count']%INTERVAL==0 and i<b:
            state['pending']=plan(m,i-1,state,scale)
        mark,orders,closed=step(m,i,state,scale,i==b)
        trades.extend(orders)
        marks.append(mark)
        pairs.extend(closed)
    values=np.array([CAPITAL]+[d['value'] for d in marks])
    cash=state['cash']
    if state['hold'] or state['units'] or abs(cash-CAPITAL+sum(x['qty']*x['price']+x['fees'] for x in trades))>.0001:
        raise ValueError('Account reconciliation failed.')
    summary=dict(net=cash/CAPITAL-1,drawdown=float(max(1-values/np.maximum.accumulate(values))),
                 trades=len(trades),fees=state['fees'],buys=len(pairs),wins=sum(x['edge']>0 for x in pairs),
                 matched=sum(x['edge'] for x in pairs),alternate=sum(x['open_edge'] for x in pairs))
    return summary,trades,marks,pairs
