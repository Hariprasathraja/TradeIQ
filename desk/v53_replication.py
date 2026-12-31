"""Input addendum after SETFNIF50 and SETFGOLD returned only 91 and 1 rows."""
import json
import sys
import numpy as np
import pandas as pd
from desk.v53_study import (ROOT,PLAN,RESULT,END,CACHE,FIELDS,PAIRS,checksum,protocol,
                            history,restart,frames,Study,evaluate,ist_now)

ADD=ROOT/'reports/v53-addendum.json'
PAIRS2={'Junior':['JUNIORBEES.NS','GOLD1.NS'],'HDFC':['HDFCNIFTY.NS','HDFCGOLD.NS']}
ALT=CACHE/'v53-replication.csv.gz'
YEARS={'Primary':11,'Junior':4,'HDFC':2}


def spec():
    return dict(source=checksum(PLAN),code=checksum(ROOT/'desk/v53_replication.py'),
                reason='SETFNIF50 and SETFGOLD returned 91 and 1 rows. The planned replication is unavailable. Original test therefore cannot pass.',
                status='Primary results already observed. Alternative instruments screened on length, volume and discontinuities only. Economic exposures and dates overlap.',
                focus='Secondary screen for Rotation, selected after primary results. Same return, drawdown, block and cost requirements as Recovery. Also report Recovery. No promotion.',
                pairs=PAIRS2,years=YEARS)


def download():
    import yfinance as yf
    names=sum(PAIRS2.values(),[])
    raw=yf.download(names,start='2021-01-01',end='2026-12-16',auto_adjust=True,progress=False,
                    group_by='ticker',threads=2)
    data={n:raw[n][FIELDS].dropna(how='all') for n in names}
    if any(len(data[n])<253+YEARS[key]*252 for key,pair in PAIRS2.items() for n in pair):
        raise ValueError('Insufficient bars for alternative pairs.')
    pd.concat(data,names=['Symbol','Date']).to_csv(ALT,compression='gzip',mode='x')


def inputs(label):
    if label=='Primary':
        return history(label)
    data=frames(ALT)
    names=PAIRS2[label]
    panel={n:data[n].loc[:END,FIELDS] for n in names}
    first=max(f.index.min() for f in panel.values())
    ix=panel[names[0]].index.union(panel[names[1]].index)
    ix=ix[ix>=first]
    dates=ix
    for f in panel.values():
        if f.index.has_duplicates or not f.index.is_monotonic_increasing or str(f.index[-1].date())!=END:
            raise ValueError('Invalid calendar.')
        dates=dates.intersection(f.index[f.Volume>0])
    if len(dates)<.98*len(ix) or dates.to_series().diff().max().days>7 or dates[-1]!=ix[-1]:
        raise ValueError('Insufficient coverage.')
    for n,f in panel.items():
        f=f.loc[dates]
        if (not np.isfinite(f.values).all() or (f.Low<=0).any() or
                (f.Low>f[['Open','Close']].min(axis=1)).any() or (f.High<f[['Open','Close']].max(axis=1)).any()
                or (f.Close.pct_change().abs()>.25).any() or ((f.Open/f.Close.shift()-1).abs()>.35).any()):
            raise ValueError(n+' inconsistent prices or unit change.')
    def mat(field):
        return pd.DataFrame({n:panel[n].loc[dates,field] for n in names})
    return Study(mat('Close'),mat('Open')),dict(archive=checksum(ALT),included=len(dates),edits=[],
                                            excluded=ix.difference(dates).strftime('%Y-%m-%d').tolist())


def secondary(run):
    value=run['long']['Rotation']
    refs=['Equity','Static']
    blocks=run['blocks']
    counts={k:sum(b['Rotation']['net']>b[k]['net'] for b in blocks) for k in refs}
    passes=(value['net']>max(0.,*(run['long'][k]['net'] for k in refs)) and
            value['dd']<run['long']['Equity']['dd'] and min(counts.values())>=.6*len(blocks))
    return dict(wins=counts,passed=passes)


def main(action):
    plan=json.loads(PLAN.read_text(encoding='utf8'))
    if plan['protocol']!=protocol():
        raise ValueError('Original rules changed.')
    if action=='freeze':
        if ALT.exists():
            raise ValueError('Archive already exists.')
        with ADD.open('x',encoding='utf8') as f:
            json.dump(dict(created=ist_now().isoformat(),protocol=spec()),f,indent=2)
        return
    add=json.loads(ADD.read_text(encoding='utf8'))
    if add['protocol']!=spec():
        raise ValueError('Input addendum changed.')
    if action=='fetch':
        download()
        return
    if action not in ('study','verify'):
        raise ValueError('Use freeze, fetch, study or verify.')
    result=dict(plan=plan,addendum=add,groups={},passed=False,restart=restart())
    for label,years in YEARS.items():
        study,qa=inputs(label)
        runs=[evaluate(study,years,k,mode) for mode in ('close','open') for k in (1,2)]
        for row in runs:
            row['rotation']=secondary(row)
            print(label,row['execution'],row['scale'],[(round(v['net'],2),round(v['dd'],2)) for v in row['long'].values()],row['rotation'])
        result['groups'][label]=dict(qa=qa,runs=runs,symbols=study.names)
    result['secondary_passed']=all(row['rotation']['passed'] for g in result['groups'].values() for row in g['runs'])
    if action=='verify':
        if result!=json.loads(RESULT.read_text(encoding='utf8')):
            raise ValueError('Research archive differs.')
    else:
        body=json.dumps(result,allow_nan=False)
        with RESULT.open('x',encoding='utf8') as f:
            f.write(body)


if __name__=='__main__':
    main(sys.argv[1])
