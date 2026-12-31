"""Frozen research plan. No paper account imports or writes."""
import json
import sys
from hashlib import sha256
import pandas as pd
import numpy as np

from config import ROOT
from data.market import ist_now
from desk.v52_data import CACHE,RAW,frames,common,GROUPS
from desk.v52_study import REPORT as BASE,protocol as previous_protocol
from desk.model import Panel
from desk.v52 import Market,ETF,create,review,process_day,metrics
from desk.v53 import Study,evaluate

PLAN=ROOT/'reports/v53-plan.json'
RESULT=ROOT/'reports/v53-results.json'
MAIN=CACHE/'v53-funds.csv.gz'
EXCHANGE=CACHE/'v53-exchange.csv'
HOLD=CACHE/'v53-check.csv.gz'
PAIRS={'Primary':[ETF,'GOLDBEES.NS'],'Replication':['SETFNIF50.NS','SETFGOLD.NS']}
END='2026-12-15'
FIELDS=['Open','High','Low','Close','Volume']
FIX=['2019-12-19','2019-12-20','2024-11-01','2025-03-18','2025-12-19']


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def protocol():
    return dict(pairs=PAIRS,end=END,capital=100000,corrections=FIX,
                hashes={p.name:checksum(p) for p in [MAIN,EXCHANGE,ROOT/'desk/v53.py',ROOT/'desk/v53_study.py',
                                                     ROOT/'risk/charges.py',ROOT/'desk/v52.py',BASE]},
                primary='Final 11 non-overlapping 252-session years with 253+ earlier bars. History inspected for integrity before lock.',
                replication='Final four 252-session years. Alternative ETF pair downloaded after lock. Same economic exposures and overlapping dates, not independent future evidence.',
                rule='Monthly 65/35 with 20pp tilt toward stronger average 126/252-session return beyond 5pp. Halve below 97% of 200-day SMA. Daily cut to one quarter on 10% drop from 63-session high below SMA50. Restore above SMA50 with positive 21-session return. Rebalance on target changes or monthly drift over 5pp.',
                controls='Equity buy and hold, static 65/35 buy and hold, identical rotation without daily protection. Final sale at close. Non-invested cash earns zero.',
                gates='Both pairs must have positive continuous returns, beat equity and static, lower maximum drawdown than equity and beat each passive control in at least 60% of separate 252-session runs. Require all four combinations of next close or next open and base or 2x all-in modeled costs.',
                restart='Separate diagnostic on four old panels. After the latched account halt allow just the ETF to resume after 21 sessions, above 103% MA200 with positive 21-day return. Reset local risk peak, preserve full drawdown and stock lock.')


def download():
    import yfinance as yf
    names=PAIRS['Replication']
    raw=yf.download(names,start='2021-01-01',end='2026-12-16',auto_adjust=True,progress=False,
                    group_by='ticker',threads=False)
    data={n:raw[n][FIELDS].dropna(how='all') for n in names}
    if any(len(f)<1261 for f in data.values()):
        raise ValueError('Incomplete replication download.')
    pd.concat(data,names=['Symbol','Date']).to_csv(HOLD,compression='gzip',mode='x')


def history(label):
    names=PAIRS[label]
    primary=label=='Primary'
    path=MAIN if primary else HOLD
    data=frames(path)
    if set(data)!=set(names):
        raise ValueError('Unexpected pair.')
    edits=[]
    if primary:
        official=pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date'])
        for day in FIX:
            for name in names:
                f=data[name]
                stamp=pd.Timestamp(day)
                row=official.loc[(name[:-3],stamp),:]
                if stamp.year==2019 or f.loc[stamp,'Volume']==0:
                    edits.append(dict(symbol=name,date=day,source=row.url,old=float(f.loc[stamp,'Close']),new=float(row.Close)))
                    f.loc[stamp,FIELDS]=row[FIELDS].astype(float)
    panel={n:data[n].loc['2014-01-01':END,FIELDS] for n in names}
    for f in panel.values():
        if f.index.has_duplicates or not f.index.is_monotonic_increasing or str(f.index[-1].date())!=END:
            raise ValueError('Duplicate, unsorted or stale prices.')
    ix=panel[names[0]].index.union(panel[names[1]].index)
    dates=ix
    for f in panel.values():
        dates=dates.intersection(f.index[f.Volume>0])
    if len(dates)<.98*len(ix) or dates.to_series().diff().max().days>7 or dates[-1]!=ix[-1]:
        raise ValueError('Insufficient common positive-volume coverage.')
    for n,f in panel.items():
        f=f.loc[dates]
        if (not np.isfinite(f.values).all() or (f.Low<=0).any() or
                (f.Low>f[['Open','Close']].min(axis=1)).any() or (f.High<f[['Open','Close']].max(axis=1)).any()
                or (f.Close.pct_change().abs()>.25).any() or ((f.Open/f.Close.shift()-1).abs()>.35).any()):
            raise ValueError(n+' inconsistent prices or unresolved unit change.')
    def matrix(field):
        return pd.DataFrame({n:panel[n].loc[dates,field] for n in names})
    study=Study(matrix('Close'),matrix('Open'))
    return study,dict(archive=checksum(path),included=len(dates),edits=edits,
                      excluded=ix.difference(dates).strftime('%Y-%m-%d').tolist())


def restart():
    base=json.loads(BASE.read_text(encoding='utf8'))
    if base['plan']['protocol']!=previous_protocol():
        raise ValueError('Baseline changed.')
    data={}
    for file in RAW:
        data.update(frames(file))
    dates,_=common(data)
    results={}
    for label,names in GROUPS.items():
        m=Market(Panel({n:data[n].loc[dates] for n in names},names),data[ETF].loc[dates])
        g=base['groups'][label]
        if m.data_id!=g['data']:
            raise ValueError('Historical panel differs.')
        s=create()
        since=None
        events=[]
        for i in range(len(dates)-1260,len(dates)):
            t=i-1
            final=i==len(dates)-1
            if s['halted'] and since is None:
                since=t
            if (not final and since is not None and t-since>=21 and m.close[t]>1.03*m.ma[t]
                    and m.close[t]>m.close[t-21]):
                s['halted']=False
                s['peak']=s['curve'][-1]['total']
                since=None
                events.append(str(dates[t].date()))
            if not final:
                review(m,t,s)
            process_day(m,i,s,final)
        stats=metrics(s)
        ref=g['windows'][4]
        if abs(stats['passive']-ref['passive'])>1e-8:
            raise ValueError('Benchmark differs.')
        results[label]=dict(original=ref['total'],old_dd=ref['total_dd'],restart=stats['total'],
                            dd=stats['total_dd'],etf=stats['passive'],etf_dd=stats['passive_dd'],signals=events)
    return results


def build(plan):
    result=dict(plan=plan,groups={},restart=restart())
    for label,years in [('Primary',11),('Replication',4)]:
        study,qa=history(label)
        runs=[evaluate(study,years,k,mode) for mode in ('close','open') for k in (1,2)]
        result['groups'][label]=dict(qa=qa,runs=runs)
    result['passed']=all(row['passed'] for group in result['groups'].values() for row in group['runs'])
    return result


def main(action):
    if action=='freeze':
        if HOLD.exists():
            raise ValueError('Replication data already present.')
        with PLAN.open('x',encoding='utf8') as f:
            json.dump(dict(created=ist_now().isoformat(),protocol=protocol()),f,indent=2)
        return
    plan=json.loads(PLAN.read_text(encoding='utf8'))
    if plan['protocol']!=protocol():
        raise ValueError('Changed protocol or input.')
    if action=='fetch':
        download()
        return
    if action not in ('study','verify'):
        raise ValueError('Use freeze, fetch, study or verify.')
    result=build(plan)
    if action=='verify':
        if result!=json.loads(RESULT.read_text(encoding='utf8')):
            raise ValueError('Study does not reproduce.')
    else:
        body=json.dumps(result,allow_nan=False)
        with RESULT.open('x',encoding='utf8') as f:
            f.write(body)
    for label,group in result['groups'].items():
        for row in group['runs']:
            print(label,row['execution'],row['scale'],[(k,round(v['net'],2),round(v['dd'],2)) for k,v in row['long'].items()],row['wins'],row['passed'])
    print('Passed',result['passed'])


if __name__=='__main__':
    main(sys.argv[1])
