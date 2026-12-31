"""Frozen V8.0 slower recovery. Each close commits the next open's requests."""
from copy import deepcopy
from math import ceil, floor, isfinite
from statistics import median

import pandas as pd

from desk import v80 as strategy
from desk.v55 import bill, fill

CAPITAL = 100000.
ASSETS = ('NIFTYBEES.NS', 'GOLDBEES.NS')
BOOKS = (strategy.SLOW, strategy.HOLD, strategy.MIX, strategy.MATCH)
MODES = ('Base', 'Double costs')
CHECKS = (21, 63, 126, 252)
END = CHECKS[-1]


def initial():
    return dict(cash=CAPITAL, held=[0, 0], net=0., peak=CAPITAL, dd=0., fees=0.,
                reserve=0., valid=True, count=0, pending=[0, 0], expiry=-1)


def plan(b, name, n, close, med, defend, changed, scale, day):
    # n is the number of completed investment sessions. Session zero is signal only.
    dynamic = name == strategy.SLOW
    weights = strategy.allocation(name, dynamic and defend, 2)
    held = b['held']
    b['weights'] = list(weights)
    if n == END:
        b.update(pending=[0, 0], action='Complete')
        b['valid'] &= not any(held)
        return
    if n >= END-5:
        b.update(pending=[-ceil(q/(END-n)) for q in held], signal=day, action='Exit')
        return
    if n == 0 or (dynamic and (changed or n % 63 == 0)):
        gross = b['cash'] + sum(q*p for q,p in zip(held,close))
        drift = max(abs(w-q*p/gross) for w,q,p in zip(weights,held,close))
        req = [floor(gross*w/p)-q for w,q,p in zip(weights,held,close)]
        fees = sum(bill(abs(q),close[j],med[j],q<0,scale,'IN',j) for j,q in enumerate(req))
        if n == 0 or changed or (drift >= .10 and gross*drift*.02 > 2*fees):
            b.update(pending=req, expiry=n+4, signal=day,
                     action='Protect' if dynamic and defend else 'Core')
            if not n:
                b['initial'] = req[:]
        else:
            b['pending'] = [0, 0]
    elif n > b['expiry']:
        b['pending'] = [0, 0]


def execute(b, n, bars, scale, day, stable):
    fills = []
    pending, held, med = b['pending'], b['held'], b['med']
    for j in sorted(range(2),key=pending.__getitem__):
        if not pending[j]:
            continue
        price = bars[j][1]
        q, fee, capped = fill(b['cash'],held[j],pending[j],price,med[j],scale,'IN',j)
        if q:
            b['cash'] -= q*price+fee
            b['fees'] += fee
            held[j] += q
            b['count'] += 1
            fills.append(dict(signal=b['signal'], day=day, symbol=ASSETS[j], units=q,
                              price=price, fees=fee, action=b['action']))
        pending[j] -= q
        if not capped and min(pending) >= 0:
            pending[j] = 0
    if b['cash'] < 0 or min(held) < 0:
        raise ValueError('Unfunded trade.')
    if n == 5:
        b['valid'] = held[0]>0 and all(q>0 for q,r in zip(held,b['initial']) if r>0)
        if stable:
            b['valid'] &= all(q>=.90*r for q,r in zip(held,b['initial']))
    b['reserve'] = sum(bill(q,bars[j][4],med[j],True,scale,'IN',j) for j,q in enumerate(held))
    nav = b['cash'] + sum(q*a[4] for q,a in zip(held,bars)) - b['reserve']
    if not isfinite(nav) or nav <= 0:
        raise ValueError('Invalid portfolio value.')
    b['peak'] = max(nav,b['peak'])
    b['dd'] = max(b['dd'],1-nav/b['peak'])
    b['net'] = nav/CAPITAL-1
    return fills


def step(history, previous, n, day, bars):
    # Each exchange row is previous close, OHLC and volume. Only writes to the new state.
    if not 0 <= n <= END or (previous is None) != (n == 0) or len(history)<200:
        raise ValueError('Unexpected study position.')
    if len(bars)!=2 or any(len(r)!=6 for r in bars):
        raise ValueError('Expected two exchange rows.')
    for j,(prev,o,h,l,c,v) in enumerate(bars):
        if (not all(isfinite(x) and x>0 for x in bars[j]) or prev!=history[-1][j][4]
                or l>min(o,c) or h<max(o,c) or v!=int(v) or abs(c/prev-1)>.30 or abs(o/prev-1)>.40):
            raise ValueError('Broken close chain or unusual exchange bar. Review required.')
    rows = history+[bars]
    flags = strategy.signals(pd.Series([r[0][4] for r in rows]),slow=True)
    med = [median([r[j][5] for r in rows[-20:]]) for j in range(2)]
    close = [a[4] for a in bars]
    result = {}
    for mode in MODES:
        scale = strategy.MODES[mode][1]
        books = {}
        for name in BOOKS:
            b = deepcopy(previous[mode][name]) if n else initial()
            stable = name!=strategy.SLOW or len(set(flags[-6:-1]))==1
            b['fills'] = execute(b,n,bars,scale,day,stable) if n else []
            plan(b,name,n,close,med,flags[-1],flags[-1]!=flags[-2],scale,day)
            b['med'] = med
            books[name] = b
        result[mode] = books
    return result


def decision(rows, n):
    if len(rows)<=n:
        return 'Pending'
    if any(d['late'] for d in rows[:n+1]):
        return 'Late data'
    for books in rows[n]['values'].values():
        if not all(b['valid'] for b in books.values()):
            return 'Invalid fills'
        a = books[strategy.SLOW]
        if a['net']<=0 or any(a['net']<=books[k]['net'] or a['dd']>=books[k]['dd'] for k in BOOKS[1:]):
            return 'Criteria missed'
    return 'Criteria met'
