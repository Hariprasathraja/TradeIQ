"""Separate benchmark audit and uptrend variant. Never rewrites the primary study."""
import json
import sys
import numpy as np
import pandas as pd
from desk.v54 import Panel as Uncapped
from desk.v55 import evaluate
from desk.v55_study import (ROOT,FOLDER,PLAN,REPORT,INPUTS,FILES,COLUMNS,SCENARIOS,
                             digest,save,choose,read,rules,ist_now)

SPEC=ROOT/'reports/v55-challenge-plan.json'
MANIFEST=ROOT/'reports/v55-challenge-inputs.json'
RESULT=ROOT/'reports/v55-challenge.json'
NEW={'IN':['AUTOBEES.NS','CONSUMBEES.NS','MON100.NS'],'US':['DIA','EFA','SGOL']}
ARCHIVE={k:FOLDER/('v55-challenge-'+k+'.csv.gz') for k in NEW}


def spec():
    return dict(hashes={p.name:digest(p) for p in [ROOT/'desk/v55_challenge.py',PLAN,REPORT,INPUTS]},
        instruments=NEW,setup='Supplement after primary test. Compare against immediate, full-size equity hold with base execution costs but no volume or extra impact penalty. Same final close.',
        rule='At a monthly review when equity is in the existing uptrend and its trailing 63-session return exceeds gold, target 100% equity. Otherwise keep V5.5. Eight-point drift tolerance still applies.',
        scope='Original six pairs are diagnostic only. For fresh tests use 3 blocks ending 15 Dec 2026 for each eligible new INR fund with BSLGOLDETF. Use 14 blocks ending 31 Dec 2025 for DIA and EFA with SGOL. Same five scenarios.',
        pass_rule='Require original checks plus better full return, less drawdown, and both goals in half of blocks vs the uncapped equity benchmark in every scenario. Base uptrend returns must beat both V5.4 and V5.5. Require both US and two new Indian equity funds. No replacement for the primary verdict.')


def download():
    import yfinance as yf
    for region,names in NEW.items():
        if ARCHIVE[region].exists():
            continue
        raw=yf.download(names,start='2022-01-01' if region=='IN' else '2009-01-01',
                        end='2026-12-16' if region=='IN' else '2026-01-01',auto_adjust=True,
                        group_by='ticker',threads=3,progress=False)
        data={n:raw[n][COLUMNS].dropna(how='all') for n in names if n in raw.columns.get_level_values(0)}
        if not any(len(f) for f in data.values()):
            raise ValueError('Empty feed.')
        print(region,{n:len(f) for n,f in data.items()})
        pd.concat(data,names=['Symbol','Date']).to_csv(ARCHIVE[region],compression='gzip',mode='x')
    save(MANIFEST,dict(created=ist_now().isoformat(),plan=digest(SPEC),hashes={k:digest(v) for k,v in ARCHIVE.items()}))


def override(p):
    weights=p.targets['Regime'].copy()
    for i in range(252,len(p.c)):
        if i==252 or p.dates[i][:7]!=p.dates[i-1][:7]:
            growth=p.c[i]/p.c[i-63]
            active=p.bull[i] and growth[0]>growth[1]
        if active:
            weights[i]=(1.,0.)
    return weights


def compare(p,years):
    idx=pd.to_datetime(p.dates)
    reference=Uncapped(pd.DataFrame(p.c,index=idx),pd.DataFrame(p.o,index=idx),p.region)
    first=len(idx)-years*252
    original=p.targets['Regime']
    variant=override(p)
    rows=[]
    for mode,scale,limit in SCENARIOS:
        benchmark=reference.run('Equity',first,len(idx),scale,mode)
        blocks=[reference.run('Equity',i,i+252,scale,mode) for i in range(first,len(idx),252)]
        row=dict(mode=mode,scale=scale,limit=limit,benchmark=benchmark,blocks=blocks)
        for method,weights in [('Original',original),('Override',variant)]:
            p.targets['Regime']=weights
            r=evaluate(p,years,scale,mode,limit)
            x=r['full']['Regime']
            both=sum(b['Regime']['net']>e['net'] and b['Regime']['dd']<e['dd'] for b,e in zip(r['blocks'],blocks))
            checks=dict(r['checks'])
            checks['Outperform full-size equity']=x['net']>benchmark['net'] and x['dd']<benchmark['dd']
            checks['Consistent against full-size equity']=both>=.5*years
            row[method]=dict(net=x['net'],dd=x['dd'],bull=x['bull_net'],prior=r['full']['Adaptive']['bull_net'],
                             both=both,passed=all(checks.values()),checks=checks)
        rows.append(row)
    p.targets['Regime']=original
    v=rows[0]['Override']
    return dict(years=years,symbols=p.names,region=p.region,runs=rows,
                passed=all(row['Override']['passed'] for row in rows) and v['bull']>max(v['prior'],rows[0]['Original']['bull']))


def build():
    inputs=json.loads(MANIFEST.read_text())
    if inputs['plan']!=digest(SPEC) or inputs['hashes']!={k:digest(v) for k,v in ARCHIVE.items()}:
        raise ValueError('Changed supplemental data.')
    primary=json.loads(REPORT.read_text())
    report=dict(spec=json.loads(SPEC.read_text()),inputs=inputs,diagnostics={},new={},excluded={})
    for region,names in NEW.items():
        data=read(region)
        end='2026-12-15' if region=='IN' else '2025-12-31'
        for n,g in primary['groups'].items():
            if g['kind']=='Development' or region!=g['region']:
                continue
            p,y,_=choose(data,n,g['symbols'][1:],[g['years']],end,region)
            out=compare(p,y)
            for record,ref in zip(out['runs'],g['runs']):
                if record['Original']['net']!=ref['full']['Regime']['net']:
                    raise ValueError('Primary result differs.')
            report['diagnostics'][n]=out
        raw=pd.read_csv(ARCHIVE[region],parse_dates=['Date']).set_index('Date')
        data.update({n:f[COLUMNS] for n,f in raw.groupby('Symbol')})
        for n in names:
            if n=='SGOL':
                continue
            gold='BSLGOLDETF.NS' if region=='IN' else 'SGOL'
            p,y,qa=choose(data,n,[gold],[3 if region=='IN' else 14],end,region)
            if p is None:
                report['excluded'][n]=qa
            else:
                report['new'][n]=dict(qa=qa,**compare(p,y))
    hold=list(report['new'].values())
    report['passed']=all(sum(g['region']==r for g in hold)>=2 for r in NEW) and all(g['passed'] for g in hold)
    return report


def main(action):
    if json.loads(PLAN.read_text())['rules']!=rules() or json.loads(INPUTS.read_text())['prices']!={k:digest(v) for k,v in FILES.items()}:
        raise ValueError('Primary rules or data changed.')
    if action=='freeze':
        if any(p.exists() for p in ARCHIVE.values()):
            raise ValueError('Supplemental data already present.')
        save(SPEC,dict(created=ist_now().isoformat(),protocol=spec()))
        return
    if spec()!=json.loads(SPEC.read_text())['protocol']:
        raise ValueError('Supplement changed.')
    if action=='fetch':
        download()
        return
    if action not in ('study','verify'):
        raise ValueError(action)
    report=build()
    if action=='study':
        save(RESULT,report)
    elif report!=json.loads(RESULT.read_text()):
        raise ValueError('Supplement does not reproduce.')
    for label in ['diagnostics','new']:
        for n,g in report[label].items():
            r=g['runs'][0]
            print(n,[(round(r[k]['net'],2),round(r[k]['dd'],2)) for k in ('benchmark','Original','Override')],
                  round(r['Override']['bull']-r['Original']['bull'],2),g['passed'])
    print(report['excluded'])


if __name__=='__main__':
    main(sys.argv[1])
