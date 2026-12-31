"""Dated recovery exercise. No writes to a paper ledger, no new signals."""
import json
from copy import deepcopy
import numpy as np
import pandas as pd
from desk.v67_reviews import primary,shadow,reference
from desk.v67_feed import DIR,ETF,reconcile,checksum,ist_now,latest
from desk.v64_study import load,ROOT,digest,exclusive
from desk.v60 import aligned,process
from desk.v64 import market

OUT = ROOT/'reports/v67-reconciliation.json'
SEAL = ROOT/'reports/v67-reconciliation-receipt.json'


def preview_core(data,old):
    primary.forward_evidence.verify(old)
    state = deepcopy(old)
    m = primary.paired(data)
    if primary.version(m)!=old['version']:
        raise ValueError('Primary version changed.')
    i = m.p.dates.get_loc(pd.Timestamp(old['last']))
    if not np.allclose(state['sat']['mark'],m.p.c[i],rtol=1e-6) or not np.isclose(
            state['fund_mark'],m.close[i],rtol=1e-6):
        raise ValueError('Revised anchor. Defer to normal review.')
    for day in range(i+1,len(m.p.dates)):
        primary.process_day(m,day,state)
    net = primary.liquid_values(m,state)
    return dict(days=[x['date'] for x in state['curve'][len(old['curve']):]],
                net={k:float(net[k]) for k in ('total','passive','basket')})


def preview_shadow(data,old,through):
    shadow.verify(old)
    state = deepcopy(old)
    dates = aligned(data,list(old['marks']),through,old)
    if any(not np.isclose(data[s].loc[dates[20],'Close'],v,rtol=1e-6) for s,v in old['marks'].items()):
        raise ValueError('Revised reference.')
    if dates[21].date()<=pd.Timestamp(old['opened']).date():
        raise ValueError('Cannot fill before submission.')
    result = {}
    for key,panel in state['panels'].items():
        names = [ETF,*panel['books']['Selected']['symbols']]
        m = market([data[s].loc[dates] for s in names],dates)
        for i in range(21,len(dates)):
            process(panel,m,i,state['sessions']+i-20,{},True)
        result[key] = dict(values=panel['curve'][-1]['values'],fills=len(panel['fills']))
    return result


def compute():
    stamp = ist_now()
    end = latest(stamp)
    if str(end.date())!='2026-12-24':
        raise ValueError('Use only for the original December gap.')
    _,core = primary.storage().read(primary.KEY)
    _,other = shadow.storage().read(shadow.KEY)
    if core['last']!=other['last'] or core['last']!='2026-12-18':
        raise ValueError('Ledger already moved past this check.')
    records = {}
    for account,state,period in [('primary',core,'10y'),('shadow',other,'2y')]:
        path = DIR/f'yahoo-20261226-{period}.csv.gz'
        data = load(path)
        fixed,audit = reconcile(data,state['last'],end,reference(account,state))
        if account=='primary':
            result = preview_core(fixed,state)
            receipt = primary.forward_evidence.verify(state)
        else:
            result = preview_shadow(fixed,state,end)
            receipt = state['receipt']
        records[account] = dict(audit=audit,receipt=receipt,result=result,
            batch=digest(path),symbols=len(data))
    if records['primary']['audit']['events']!=records['shadow']['audit']['events']:
        raise ValueError('Paper feeds did not reconcile identically.')
    return dict(observed=stamp.isoformat(),through=str(end.date()),accounts=records,posted=False)


def read():
    body = json.loads(OUT.read_text())
    if checksum(body)!=json.loads(SEAL.read_text())['checksum']:
        raise ValueError('Audit changed.')
    return body


if __name__=='__main__':
    data = compute()
    if not OUT.exists():
        exclusive(OUT,data)
        exclusive(SEAL,dict(checksum=checksum(data)))
    old = read()
    if old['accounts']!=data['accounts']:
        raise ValueError('Replay differs.')
    print(data['accounts']['primary']['result'])
    for k,p in data['accounts']['shadow']['result'].items():
        print(k,p['fills'],[(a,x['net']) for a,x in p['values'].items()])
