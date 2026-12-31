"""One prospective year of V5.9, with independent paper cash and fixed rules."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import numpy as np
import pandas as pd

from data.market import cutoff, COLUMNS
from desk.v56 import Market
from desk.v59 import Trial, Book, CAPITAL, CORE, SETTINGS, capacity, fee

PANELS = ('India G', 'India H')
ETF = 'NIFTYBEES.NS'
CHECKS = (21, 63, 126, 252)
GROUPS = {'V5.9': ('Core', 'Selected'), 'Buy and hold': ('ETF',),
          'Passive 70/30': ('Core', 'Equal')}
SETTING = SETTINGS[0]


def checksum(obj):
    return sha256(json.dumps(obj, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()).hexdigest()


def version():
    from desk.v59_study import SEAL, ROOT
    paths = [Path(__file__), Path(__file__).with_name('v60_feed.py'), SEAL,
             ROOT/'data/market.py', ROOT/'risk/charges.py']
    return checksum([sha256(p.read_bytes()).hexdigest() for p in paths])


def verify(state):
    if state['receipt'] != checksum({k:v for k,v in state.items() if k!='receipt'}):
        raise ValueError('Shadow receipt mismatch. Review stopped.')
    if state['version'] != version():
        raise ValueError('Shadow rules changed. Keep this trial frozen.')


def aligned(data, names, expected, old):
    if set(data)!=set(names):
        raise ValueError('Missing a required symbol. No update.')
    common = None
    for name in names:
        f = data[name]
        if (f.empty or f.index.has_duplicates or not f.index.is_monotonic_increasing
                or f.index[-1]!=expected):
            raise ValueError(f'{name} needs a complete history ending {expected.date()}.')
        days = f.index[f.Volume>0]
        common = days if common is None else common.intersection(days)
    if (len(common)<253 or common[-1]!=expected or
            (common[-1]-common[-253]).days>410):
        raise ValueError('Insufficient aligned trading history.')
    anchor = pd.Timestamp(old['last']) if old else common[-1]
    if anchor not in common or common.get_loc(anchor)<20:
        raise ValueError('Previous mark or trailing volume history missing.')
    recent = common[common.get_loc(anchor)-20:]
    if recent.to_series().diff().max()>pd.Timedelta(days=7):
        raise ValueError('Large gap in market history.')
    for name,f in data.items():
        if not f.loc[recent[0]:].index.equals(recent):
            raise ValueError(f'{name} or a peer is missing a recent bar. No update.')
        g = f.loc[common[-253:].union(recent), COLUMNS]
        if (not np.isfinite(g.to_numpy()).all() or (g<=0).any().any() or
                (g.Low>g[['Open','Close']].min(axis=1)).any() or
                (g.High<g[['Open','Close']].max(axis=1)).any()):
            raise ValueError(f'Invalid OHLCV for {name}.')
    return common[-253:] if not old else recent


def initialize(m, symbols, facts):
    # Give Trial a submission slot. There is no execution price at signal time.
    signal = m.dates[-1]
    m.dates.append(None)
    for k,a in m.price.items():
        pad = a[-1:] if k=='Close' else np.full_like(a[-1:], np.nan)
        m.price[k] = np.vstack([a,pad])
    m.med = np.vstack([m.med, np.median(m.price['Volume'][-21:-1], axis=0)])
    trial = Trial(m,symbols,facts)
    audit = trial.audit[0]
    del audit['execution']
    if audit['signal']!=signal or audit['covered']<.75*len(symbols):
        raise ValueError('Insufficient dated financial coverage for V5.9.')
    budget = CAPITAL*(1-CORE)
    specs = [('Core', CAPITAL*CORE, np.ones(1)), ('ETF', CAPITAL, np.ones(1)),
             ('Selected', budget, trial.choose(253,budget,SETTING[2])),
             ('Equal', budget, np.full(len(symbols),1/len(symbols)))]
    books = {}
    for label,cash,weights in specs:
        etf = label in ('Core','ETF')
        b = Book(m,SETTING,cash,253,254,etf)
        b.submit(253,weights,False)
        if not b.pending.any():
            raise ValueError(f'No eligible whole shares for {label}.')
        books[label] = dict(symbols=[ETF] if etf else symbols, target=weights.tolist(),
                            requested=b.pending.tolist(), pending=b.pending.tolist(),
                            qty=b.q.tolist(), cash=cash, fees=0., buys=0, expired=0)
    return dict(audit=audit, books=books, fills=[], curve=[], checkpoints=[])


def process(panel, m, i, n, ratios, late):
    day = m.dates[i]
    marks = {}
    for label,x in panel['books'].items():
        etf = label in ('Core','ETF')
        b = Book(m,SETTING,x['cash'],i,i+1,etf)
        b.q[:] = x['qty']
        b.pending[:] = x['pending']
        for j,symbol in enumerate(x['symbols']):
            ratio = ratios.get(symbol,1.)
            if ratio!=1.:
                # Cash in lieu at the revised previous mark preserves old marked wealth.
                units = b.q[j]*ratio
                b.q[j] = int(units)
                b.cash += float((units-b.q[j])*b.close[i-1,j])
                if abs(ratio-1)>.01:
                    x['expired'] += int(b.pending[j])
                    b.pending[j] = 0
        closing = n>CHECKS[-1]-5
        if n<=5 or closing:
            for j in np.argsort(b.pending,kind='stable'):
                room = capacity(b.med[i,j],b.limit)
                change = (-max(0,int(b.q[j])-(CHECKS[-1]-n)*room)
                          if closing else int(b.pending[j]))
                if not change:
                    continue
                before = b.fees
                filled = b.fill(i,j,change,closing)
                if filled:
                    if not closing:
                        b.pending[j] -= filled
                    panel['fills'].append(dict(day=day,book=label,symbol=x['symbols'][j],
                        shares=int(filled),price=float((b.close if closing else b.price)[i,j]),
                        fees=float(b.fees-before),limit=room,late=late))
        if n==5:
            x['expired'] += int(b.pending.sum())
            b.pending[:] = 0
        x.update(cash=float(b.cash),fees=float(x['fees']+b.fees),qty=b.q.tolist(),
                 pending=b.pending.tolist(),buys=x['buys']+b.buys)
        exit_cost = sum(fee(int(q),b.close[i,j],b.med[i,j],True,b.scale,'IN',etf)
                        for j,q in enumerate(b.q))
        fits = all(q<=capacity(b.med[i,j],b.limit) for j,q in enumerate(b.q))
        marks[label] = dict(gross=float(b.cash+b.q@b.close[i]),exit=float(exit_cost),
            fees=x['fees'],valid=bool(x['buys'] and fits and (n<CHECKS[-1] or not b.q.any())))
    row = dict(day=day,session=n,late=late,values={})
    for label,parts in GROUPS.items():
        totals = {k:sum(marks[p][k] for p in parts) for k in ('gross','exit','fees')}
        net = totals['gross']-totals['exit']
        prev = panel['curve'][-1]['values'][label] if panel['curve'] else {}
        peak = max(prev.get('peak',CAPITAL),net)
        row['values'][label] = dict(**totals,net=net,ret=net/CAPITAL-1,peak=peak,
            dd=max(1-net/peak,prev.get('dd',0.)),
            valid=prev.get('valid',True) and all(marks[p]['valid'] for p in parts))
    panel['curve'].append(row)
    if n in CHECKS:
        active,*passive = [row['values'][k] for k in GROUPS]
        valid = all(x['valid'] for x in row['values'].values())
        ahead = active['ret']>0 and all(active['ret']>x['ret'] and active['dd']<x['dd'] for x in passive)
        panel['checkpoints'].append(dict(session=n,day=day,values=deepcopy(row['values']),
            verdict=('Inconclusive' if not valid else 'Ahead on both measures' if ahead else 'Criteria missed')))


def advance(data, meta, facts, stamp, old=None, source='Yahoo adjusted daily'):
    stamp = pd.Timestamp(stamp).tz_convert('Asia/Kolkata')
    expected = cutoff(stamp)-pd.offsets.BDay(1)
    if stamp.weekday()<5 and stamp.hour<17:
        raise ValueError('Review after 17:00 IST.')
    if old:
        verify(old)
        if old['sessions']>=CHECKS[-1] or old['last']==str(expected.date()):
            return old
        if (expected<=pd.Timestamp(old['last']) or pd.Timestamp(old['observed'])>=stamp):
            raise ValueError('Out-of-order review.')
    names = [ETF]+[s for p in PANELS for s in meta[p]]
    if len(set(names))!=25 or any(len(meta[p])!=12 for p in PANELS):
        raise ValueError('Expected two disjoint 12-stock panels.')
    if old and any(old['panels'][p]['books']['Selected']['symbols']!=meta[p] for p in PANELS):
        raise ValueError('Stock lists changed after launch.')
    dates = aligned(data,names,expected,old)
    if old:
        state = deepcopy(old)
        start = 21
        if dates[start].date()<=pd.Timestamp(state['opened']).date():
            raise ValueError('Cannot simulate a fill before order submission.')
    else:
        start = len(dates)
        state = dict(opened=stamp.isoformat(),signal=str(expected.date()),version=version(),
                     source=source,panels={},sessions=0,late=0,observations=[],adjustments=[],
                     reference={s:data[s].loc[expected,COLUMNS].astype(float).to_dict() for s in names},
                     history=checksum({s:data[s].loc[dates,COLUMNS].to_json(date_format='iso') for s in names}))
    stop = min(len(dates),start+CHECKS[-1]-state['sessions'])
    ratios = {}
    if old:
        for s in names:
            ratio = old['marks'][s]/float(data[s].loc[dates[start-1],'Close'])
            if abs(ratio-1)>.15:
                raise ValueError(f'Material prior-price revision for {s}. Review required.')
            if abs(ratio-1)>=1e-6:
                ratios[s] = ratio
                state['adjustments'].append(dict(asof=old['last'],symbol=s,factor=ratio))
    for key in PANELS:
        symbols = meta[key]
        frame = {s:data[s].loc[dates] for s in [ETF,*symbols]}
        if not old:
            state['panels'][key] = initialize(Market(frame,'IN'),symbols,facts)
            continue
        # Only the open, close and preceding 20 sessions of volume enter standing orders.
        m = SimpleNamespace()
        m.region = 'IN'
        m.dates = dates.strftime('%Y-%m-%d').tolist()
        m.price = {k:np.column_stack([f[k].to_numpy(float) for f in frame.values()])
                   for k in ('Open','Close')}
        m.med = np.column_stack([f.Volume.rolling(20).median().shift().to_numpy() for f in frame.values()])
        for i in range(start,stop):
            process(state['panels'][key],m,i,state['sessions']+i-start+1,
                    ratios if i==start else {},dates[i].date()!=stamp.date())
    state['sessions'] += stop-start
    state['late'] += sum(d.date()!=stamp.date() for d in dates[start:stop])
    state['last'] = str(dates[stop-1].date())
    state['observed'] = stamp.isoformat()
    state['marks'] = {s:float(data[s].loc[dates[stop-1],'Close']) for s in names}
    state['observations'].append(dict(timestamp=state['observed'],through=state['last'],
        processed=stop-start,source=source,
        prices={str(d.date()):{s:data[s].loc[d,COLUMNS].astype(float).to_dict() for s in names}
                for d in dates[start:stop]}))
    state.pop('receipt',None)
    state['receipt'] = checksum(state)
    return state
