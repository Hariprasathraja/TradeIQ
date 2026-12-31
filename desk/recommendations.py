"""Read-only translations of the registered Shock Defense paper requests."""
from math import floor, isfinite
import pandas as pd

from desk import shock_forward as trial
from desk.v55 import fill

IST = 'Asia/Kolkata'
NAMES = ('NIFTYBEES','GOLDBEES')
BASE = trial.e.MODES[0]


def local(value):
    return pd.Timestamp(value).tz_convert(IST)


def date_label(day):
    return pd.Timestamp(day).strftime('%a, %d %b %Y')


def preview(prices,med,cash,held,requests):
    """Model one open using close prices. Actual paper fills belong to the existing engine."""
    if (not isfinite(cash) or cash<0 or any(len(a)!=2 for a in (prices,med,held,requests))
            or any(not isfinite(v) or v<=0 for v in (*prices,*med))
            or any(not isinstance(v,int) or v<0 for v in held)
            or any(not isinstance(v,int) for v in requests)):
        raise ValueError('Cannot size this example.')
    lines = []
    for j in sorted(range(2),key=requests.__getitem__):
        q,fee,cap = fill(cash,held[j],requests[j],prices[j],med[j],1,'IN',j)
        if q and q<0 and -q*prices[j]<=fee:
            raise ValueError('Sale costs exceed proceeds.')
        gross = abs(q)*prices[j]
        cash -= q*prices[j]+fee
        if cash<0:
            raise ValueError('Insufficient cash.')
        lines.append(dict(index=j,symbol=NAMES[j],units=q,held=held[j],price=prices[j],
                          amount=gross,fee=fee,limited=q!=requests[j],cap=cap))
    return dict(lines=lines,cash=cash,fees=sum(x['fee'] for x in lines),
                buys=sum(x['amount'] for x in lines if x['units']>0),
                sales=sum(x['amount'] for x in lines if x['units']<0))


def practice(prices,med,cash,weights):
    if (not 0<cash<=10000000 or len(weights)!=2 or any(not 0<=w<=1 for w in weights)
            or sum(weights)>1):
        raise ValueError('Invalid practice budget.')
    # Each fund pays its own charges from its allocation. No borrowing from a cash reserve.
    units=[]
    for j,(w,px) in enumerate(zip(weights,prices)):
        amount=cash*w
        q,_,_ = fill(amount,0,floor(amount/px),px,med[j],1,'IN',j)
        units.append(q)
    result=preview(prices,med,cash,[0,0],units)
    result['capped']=any(floor(cash*w/px)>floor(.01*vol) for w,px,vol in zip(weights,prices,med))
    return result


def explain(now,observations,comparison,enabled):
    now=local(now)
    today=str(now.date())
    if not observations:
        return dict(status='Wait',reason='No verified closing prices yet.',when='Check after 5 PM IST on the next trading day.')
    last=observations[-1]
    day=last['day']
    rows=comparison['rows']
    dates=trial.DAYS
    if local(last['stamp'])>now or day>today:
        raise ValueError('Review time is in the future.')
    if len(rows)>trial.WINDOW:
        return dict(status='Wait',reason='The 21-session comparison has ended. There is no new paper plan.',
                    when='Review the comparison in Portfolio desk.')
    if day!=(dates[len(rows)-1] if rows else trial.source.DAYS[0]):
        raise ValueError('New data arrived during this review.')
    if rows and (rows[-1]['source']!=last['receipt'] or rows[-1]['day']!=day):
        raise ValueError('Price record mismatch.')
    next_day=dates[len(rows)]
    next_label=date_label(next_day)
    previous=rows[-1]['values'][BASE][trial.NAME] if rows else None
    prices=[bar[4] for bar in last['bars']]
    med=(previous['med'] if rows else last['values'][BASE][trial.e.BOOKS[0]]['med'])
    info=dict(day=day,prices=prices,med=med,weights=previous['weights'] if previous else [.70,.30],
              held=previous['held'] if previous else [0,0],next_day=next_day,
              fills=previous['fills'] if previous else [])
    def wait(reason,when,allow_example=False):
        return dict(status='Wait',reason=reason,when=when,**(info if allow_example else {}))
    if not enabled:
        return wait('Daily price checks are paused or offline.','Resume paper reviews in Portfolio desk before using a plan.')
    if comparison['decision'] in ('Late evidence','Invalid fills') or last['late']:
        return wait('The comparison missed a timing or order check.','Check the review history in Portfolio desk.')
    if today>next_day or (today==next_day and now.hour>=17):
        return wait('The next verified close is still missing.','The dashboard will retry automatically. Wait for all price checks to pass.')
    if not rows:
        return wait('We need the final prices for '+pd.Timestamp(next_day).strftime('%d %B')+' before we can calculate the first paper trade.',
                    'Check again after 5 PM IST on '+next_label+'.',True)
    if now>=pd.Timestamp(next_day+' 09:00',tz=IST):
        return wait('The planning window for this open has passed. Do not repeat the earlier request.',
                    'Check the next verified result after 5 PM IST on '+next_label+'.',True)
    requests=previous['pending']
    orders=preview(prices,med,previous['cash'],previous['held'],requests)
    if any(requests) and not any(x['units'] for x in orders['lines']):
        return wait('The available cash or trading volume is too small for this request.',
                    'Check after the next verified close.',True)
    if not any(requests):
        return dict(status='Hold' if any(previous['held']) else 'Wait',
                    reason='There are no new orders in the paper plan. Leave the simulated positions unchanged.',
                    when='Check after 5 PM IST on '+next_label+'.',**info)
    why=('The model has detected a sharp decline. It is reducing exposure to shares and keeping some cash.'
         if previous['action']=='Protect' else
         'The paper strategy is starting with a mix of shares and gold.' if len(rows)==1 else
         'The paper strategy is moving toward its usual mix of shares and gold.')
    action='Rebalance' if orders['sales'] and orders['buys'] else 'Sell' if orders['sales'] else 'Buy'
    return dict(status=action,orders=orders,reason=why,
                when='Simulated at the next open on '+next_label+'. Review before 9 AM IST.',**info)


def current(enabled):
    # One verified snapshot for the prices, signal, and date. Never post or call a broker.
    data=trial.read()
    observed=trial.source.read()[:trial.WINDOW+2]
    if not data['rows'] and (not observed or data['plan']['anchor']!=observed[0]['receipt']):
        raise ValueError('Unverified starting prices.')
    return explain(trial.source.ist_now(),observed,data,enabled)
