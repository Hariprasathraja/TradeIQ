"""Calendar addendum. Keep the locked V5.2 rules and immutable raw files."""
from hashlib import sha256
from pathlib import Path
import json,sys
import pandas as pd
from desk.v52_study import (CACHE,INPUT,ARCHIVE,PRICES,UNIVERSE,NAMES,THIRD,FOURTH,PLAN,REPORT,
                            ETF,Market,Panel,compare,protocol,END)

GROUPS={'Original':UNIVERSE,'Second':NAMES,'Third':THIRD,'Fourth':FOURTH}
RAW=[CACHE/'initial.csv.gz',INPUT,ARCHIVE,PRICES]


def frames(path):
    raw=pd.read_csv(path,parse_dates=['Date']).set_index('Date')
    return {s:f.drop(columns='Symbol') for s,f in raw.groupby('Symbol')}


def common(data):
    for f in data.values():
        if f.index.has_duplicates or not f.index.is_monotonic_increasing:
            raise ValueError('Unsorted or duplicate market data.')
    good=[set(f.index[f.Volume>0]) for f in data.values()]
    dates=pd.DatetimeIndex(sorted(set.intersection(*good)))
    union=sorted(set.union(*(set(f.index) for f in data.values())))
    if len(dates)<512 or len(dates)<len(union)*.97 or dates[-1]!=union[-1]:
        raise ValueError('Missing final session or insufficient aligned positive-volume data.')
    return dates,[str(x.date()) for x in union if x not in dates]


def paired(data,names=UNIVERSE):
    if set(data)!={*names,ETF}:
        raise ValueError('Incomplete stock or ETF panel.')
    dates,_=common(data)
    if any(not f.index[-21:].equals(dates[-21:]) for f in data.values()):
        raise ValueError('Missing recent daily bar. New decisions paused.')
    return Market(Panel({s:data[s].loc[dates] for s in names},names),data[ETF].loc[dates])


def build():
    plan=json.loads(PLAN.read_text(encoding='utf8'))
    if protocol()!=plan['protocol']:
        raise ValueError('Locked model or basket changed.')
    data={}
    for path in RAW:
        data.update(frames(path))
    if set(data)!={ETF,*(s for g in GROUPS.values() for s in g)}:
        raise ValueError('Archive mismatch.')
    dates,omitted=common(data)
    if str(dates[-1].date())!=END:
        raise ValueError('Different last date.')
    groups={}
    for label,names in GROUPS.items():
        p=Panel({s:data[s].loc[dates] for s in names},names)
        g=compare(Market(p,data[ETF].loc[dates]))
        g['excluded']=len(omitted)
        groups[label]=g
        r=g['windows'][4]
        print(label,g['wins'],{k:round(r[k],3) for k in ('total','passive','basket','core_cash','total_dd','exposure')},flush=True)
    return dict(plan=plan,calendar=dict(hash=sha256(Path(__file__).read_bytes()).hexdigest(),
                note='After feed validation failed, intersect all 129 calendars with positive volume. No forward fills or synthetic sessions.',
                omitted=omitted,aligned=len(dates)),groups=groups,passed=all(g['passed'] for g in groups.values()))


if __name__=='__main__':
    study=build()
    if sys.argv[1]=='verify':
        if json.loads(REPORT.read_text(encoding='utf8'))!=study:
            raise ValueError('Study does not reproduce.')
    elif sys.argv[1]=='study':
        body=json.dumps(study,allow_nan=False)
        with REPORT.open('x',encoding='utf8') as f:
            f.write(body)
    else:
        raise ValueError('Use study or verify.')
