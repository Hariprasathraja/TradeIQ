"""Read-only launch stress tests and attribution for the locked V6.0 trial."""
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd

from config import ROOT
from data.market import COLUMNS, historical_many, ist_now
from desk.v60 import (CAPITAL, ETF, GROUPS, PANELS, Market, Book, aligned, checksum,
                      fee, initialize, verify)
from desk.v60_feed import KEY, inputs, reference, storage

REPORT = ROOT/'reports/v61-launch.json'
CASES = (('Flat',0.,1,.01),('Down 2%',-.02,1,.01),('Up 2%',.02,1,.01),
         ('Double costs',0.,2,.01),('Up 2% + double costs',.02,2,.01),
         ('Lower volume limit',0.,1,.0025))


def identity(state):
    requests = {p:{k:x['requested'] for k,x in panel['books'].items()}
                for p,panel in state['panels'].items()}
    return checksum([state['opened'],state['version'],state['history'],state['reference'],requests])


def simulate(panel, prices, medians, gap, scale, limit):
    """A single hypothetical auction. Never reuse mutable positions, cash or pending orders."""
    names = [ETF,*panel['books']['Selected']['symbols']]
    price = np.array([[prices[s]*(1+gap) for s in names]])
    med = np.array([[medians[s] for s in names]])
    if (not np.isfinite(price).all() or not np.isfinite(med).all()
            or price.min()<=0 or med.min()<=0):
        raise ValueError('Invalid opening price or volume.')
    market = SimpleNamespace(region='IN',price={'Open':price,'Close':price},med=med)
    parts = {}
    for label,x in panel['books'].items():
        is_etf = label in ('Core','ETF')
        b = Book(market,('Open',scale,limit),x['cash'],0,1,is_etf)
        b.pending[:] = x['requested']
        requested = float(b.pending@b.price[0])
        for j in np.argsort(b.pending,kind='stable'):
            if b.pending[j]:
                b.pending[j] -= b.fill(0,j,b.pending[j])
        exit_cost = sum(fee(int(q),b.price[0,j],b.med[0,j],True,scale,'IN',is_etf)
                        for j,q in enumerate(b.q))
        parts[label] = dict(requested=requested,bought=b.gross,entry=b.fees,
            exit=float(exit_cost),cash=b.cash,
            short={s:int(q) for s,q in zip(x['symbols'],b.pending) if q})
    result = {}
    for label,keys in GROUPS.items():
        totals = {k:float(sum(parts[x][k] for x in keys))
                  for k in ('requested','bought','entry','exit','cash')}
        totals['short'] = {s:q for k in keys for s,q in parts[k]['short'].items()}
        totals['filled'] = totals['bought']/totals['requested']
        if not np.isclose(totals['cash']+totals['entry']+totals['bought'],CAPITAL,rtol=1e-12):
            raise ArithmeticError('Auction cash mismatch.')
        result[label] = totals
    return result


def build(state, frames, meta, facts, observed, source):
    verify(state)
    if state['sessions'] or pd.Timestamp(observed).date()!=pd.Timestamp(state['opened']).date():
        raise ValueError('Launch evidence must be collected on the launch date before fills.')
    names = list(state['reference'])
    dates = aligned(frames,names,pd.Timestamp(state['signal']),None)
    prices = {s:state['reference'][s]['Close'] for s in names}
    for s in names:
        if not np.isclose(frames[s].Close.iloc[-1],prices[s],rtol=1e-7,atol=1e-6):
            raise ValueError(f'Launch close changed for {s}.')
    history = checksum({s:frames[s].loc[dates,COLUMNS].to_json(date_format='iso') for s in names})
    volumes = {s:frames[s].loc[dates[-20:],'Volume'].astype(float).tolist() for s in names}
    medians = {s:float(np.median(v)) for s,v in volumes.items()}
    record = dict(trial=identity(state),launch_receipt=state['receipt'],observed=observed.isoformat(),
        source=source,history=history,history_match=history==state['history'],
        volume_dates=dates[-20:].strftime('%Y-%m-%d').tolist(),volumes=volumes,panels={})
    for key in PANELS:
        panel = state['panels'][key]
        market = Market({s:frames[s].loc[dates] for s in [ETF,*meta[key]]},'IN')
        replay = initialize(market,meta[key],facts)
        for label,b in panel['books'].items():
            if (b['symbols']!=replay['books'][label]['symbols'] or
                    b['requested']!=replay['books'][label]['requested']):
                raise ValueError(f'Refreshed orders differ for {key} / {label}.')
        record['panels'][key] = {name:simulate(panel,prices,medians,gap,scale,limit)
                                  for name,gap,scale,limit in CASES}
    record['receipt'] = checksum(record)
    return record


def read(state,path=REPORT):
    with path.open(encoding='utf8') as f:
        data = json.load(f)
    if (data['trial']!=identity(state) or
            data['receipt']!=checksum({k:v for k,v in data.items() if k!='receipt'})):
        raise ValueError('Launch report does not match the trial or its receipt.')
    return data


def attribution(panel):
    """Reconcile net differences exactly. Paid costs already reduce gross NAV."""
    if not panel['curve']:
        return []
    last = panel['curve'][-1]['values']
    active,*benchmarks = GROUPS
    a = last[active]
    rows = []
    for name in benchmarks:
        b = last[name]
        before = (a['gross']+a['fees'])-(b['gross']+b['fees'])
        costs = (b['fees']+b['exit'])-(a['fees']+a['exit'])
        after = a['net']-b['net']
        if not np.isclose(before+costs,after,rtol=0,atol=.00001):
            raise ValueError('Net return attribution does not reconcile.')
        rows.append(dict(benchmark=name,before=before,cost_effect=costs,net=after,
            dd_advantage=b['dd']-a['dd'],valid=a['valid'] and b['valid']))
    return rows


def capture():
    if REPORT.exists():
        raise ValueError('Launch evidence already recorded.')
    db = storage()
    rev,state = db.read(KEY)
    verify(state)
    meta,facts = inputs()
    now = ist_now()
    frames,errors = historical_many(list(state['reference']),'2y',now=now)
    if errors:
        raise ValueError('Missing histories for '+', '.join(errors))
    frames[ETF],source = reference(frames[ETF],now,None)
    data = build(state,frames,meta,facts,ist_now(),source)
    if db.read(KEY)[0]!=rev:
        raise ValueError('Trial changed during the check.')
    with REPORT.open('x',encoding='utf8') as f:
        json.dump(data,f,indent=2,allow_nan=False)
    print('Verified launch receipt',read(state)['receipt'],'history match',data['history_match'])


if __name__=='__main__':
    capture()
