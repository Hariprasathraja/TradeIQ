"""Addendum with the original plan and results kept intact."""
import json
import sys
import numpy as np
import pandas as pd
from desk.v54_study import (FOLDER,ROOT,PLAN,REPORT,MANIFEST,FILES,Panel,assess,eligible,load,
                             protocol,digest,exclusive,ist_now,COLUMNS,CUTOFF)

SOURCE=FOLDER/'v54-exchange.csv'
ADD=ROOT/'reports/v54-extension-plan.json'
OUT=ROOT/'reports/v54-extension.json'
REPAIRS={'BANKBEES.NS':['2019-12-19','2019-12-20'],'QGOLDHALF.NS':['2021-12-16','2021-12-17']}
FUNDS=['BANKBEES.NS','CPSEETF.NS']


def spec():
    return dict(hashes={p.name:digest(p) for p in [PLAN,REPORT,MANIFEST,SOURCE,ROOT/'desk/v54_extension.py']},
                repairs=REPAIRS,us='Expand only invalid high or low bounds by up to 1e-10 to contain the close or open. No change to any execution price or signal.',
                windows='Eight earlier 252-session resets ending 13 November 2023 in India and 31 December 2014 in the US. The two recent Indian pairs are reused as diagnostics. No results on the earlier slices have been inspected.',
                risk='Supplemental variant chosen after recent results. At each monthly decision scale the original weights by min(1,15% / annualized trailing 63-session standard deviation of returns at current target weights). Hold residual in idle cash. Same drift tolerance, timing, costs and tests.',
                limits='No effect on original decision. Historical periods in India overlap older development dates. No live order authority.')


def corrected():
    data=load('India')
    official=pd.read_csv(SOURCE,parse_dates=['Date']).set_index(['Symbol','Date'])
    edits=[]
    for n,dates in REPAIRS.items():
        for date in dates:
            stamp=pd.Timestamp(date)
            row=official.loc[(n[:-3],stamp),:]
            f=data[n]
            factor=row.Close/f.loc[stamp,'Close']
            if not np.isclose(factor,10 if n=='BANKBEES.NS' else 50,rtol=.0001):
                raise ValueError('Unexpected split scale.')
            edits.append(dict(symbol=n,date=date,original=float(f.loc[stamp,'Close']),exchange=float(row.Close),source=row.url))
            f.loc[stamp,COLUMNS]=row[COLUMNS].astype(float)
    return data,edits


def bounds(f):
    # Only reconcile floating-point representation differences in H/L.
    top=f[['Open','Close']].max(axis=1)
    bottom=f[['Open','Close']].min(axis=1)
    err=np.maximum(top-f.High,f.Low-bottom)
    if err.max()>1e-10:
        raise ValueError('Material OHLC error.')
    result=f.copy()
    result['High']=np.maximum(f.High,top)
    result['Low']=np.minimum(f.Low,bottom)
    return result,err[err>0].index.strftime('%Y-%m-%d').tolist()


def risk_weights(panel):
    target=panel.targets['Adaptive'].copy()
    returns=panel.c[1:]/panel.c[:-1]-1
    for i in range(252,len(panel.c)):
        if i==252 or panel.review[i]:
            vol=float((returns[i-63:i]@target[i]).std(ddof=1)*np.sqrt(252))
            scale=min(1.,.15/max(vol,1e-9))
        target[i]*=scale
    return target


def group(data,pair,years,end,region,kind):
    dates,omitted=eligible(data,pair,years,end)
    def mat(field):
        return pd.DataFrame({n:data[n].loc[dates,field] for n in pair})
    panel=Panel(mat('Close'),mat('Open'),region)
    limited=risk_weights(panel)
    original=panel.targets['Adaptive']
    notional=(mat('Close')*mat('Volume')).rolling(20).median().shift(1)
    records=[]
    for mode in ('open','close'):
        for scale in (1,2):
            panel.targets['Adaptive']=original
            run=assess(panel,years,scale,mode)
            panel.targets['Adaptive']=limited
            alt=assess(panel,years,scale,mode)
            run['full']['Capped']=alt['full']['Adaptive']
            for a,b in zip(run['blocks'],alt['blocks']):
                a['Capped']=b['Adaptive']
            run['capped']={k:alt[k] for k in ['tests','checks','passed']}
            if mode=='open' and scale==1:
                for stats in run['full'].values():
                    parts=[100*abs(t['quantity'])*t['price']/float(notional.loc[t['date'],t['symbol']]) for t in stats['fills']]
                    stats['max_volume_pct']=max(parts,default=0.)
                    stats['above_1pct']=sum(v>1 for v in parts)
            records.append(run)
    return dict(symbols=pair,kind=kind,years=years,region=region,runs=records,
                omitted=omitted.strftime('%Y-%m-%d').tolist())


def build():
    data,edits=corrected()
    groups={}
    for n in FUNDS:
        pair=[n,'QGOLDHALF.NS']
        old={k:f.loc[:'2023-11-13'] for k,f in data.items()}
        groups['Earlier '+n]=group(old,pair,8,'2023-11-13','IN','Earlier India')
        groups['Recent '+n]=group(data,pair,3,CUTOFF,'IN','Recent India')
    us=load('US')
    errors={}
    for k in us:
        us[k],errors[k]=bounds(us[k])
    groups['US']=group(us,['SPY','GLD'],8,'2014-12-31','US','US stress')
    return dict(addendum=json.loads(ADD.read_text(encoding='utf8')),corrections=edits,roundoff=errors,groups=groups)


def main(action):
    if protocol()!=json.loads(PLAN.read_text(encoding='utf8'))['protocol']:
        raise ValueError('Original rules changed.')
    manifest=json.loads(MANIFEST.read_text(encoding='utf8'))
    if manifest['hashes']!={k:digest(f) for k,f in FILES.items()}:
        raise ValueError('Original prices changed.')
    if action=='freeze':
        exclusive(ADD,dict(created=ist_now().isoformat(),protocol=spec()))
        return
    if spec()!=json.loads(ADD.read_text(encoding='utf8'))['protocol']:
        raise ValueError('Addendum differs.')
    result=build()
    if action=='study':
        exclusive(OUT,result)
    elif action=='verify':
        if result!=json.loads(OUT.read_text(encoding='utf8')):
            raise ValueError('Extension does not reproduce.')
    else:
        raise ValueError('Use freeze, study or verify.')
    for name,g in result['groups'].items():
        x=g['runs'][0]
        print(name,x['full']['Equity']['start'],[(round(v['net'],2),round(v['dd'],2)) for v in x['full'].values()],
              [(r['tests']['Equity']['wins'],r['tests']['Equity']['both'],r['passed']) for r in [x,x['capped']]])


if __name__=='__main__':
    main(sys.argv[1])
