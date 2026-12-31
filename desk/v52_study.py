"""Lock V5.2 once, then test and reproduce using archived price panels."""
from dataclasses import asdict
from hashlib import sha256
import json
import sys
import pandas as pd

from config import ROOT,EXPANDED
from data.market import historical_many,ist_now
from desk.model import UNIVERSE,Panel,rules_id
from desk.service import CACHE,load
from desk.v51_study import THIRD,NAMES,INPUT,ARCHIVE,read
from desk.v52 import Market,ETF,simulate,metrics,Limits

GROUPS={
    "Metals": "JINDALSTEL SAIL NATIONALUM HINDZINC",
    "Logistics": "CONCOR BLUEDART GESHIP AEGISLOG",
    "Banks": "BANKINDIA UNIONBANK IOB MAHABANK",
    "Technology": "CYIENT ZENSARTECH OFSS BSOFT",
    "Building products": "ASTRAL SUPREMEIND CERA KAJARIACER",
    "Health": "PFIZER GLAXO SANOFI ABBOTINDIA",
    "Vehicles and components": "ENDURANCE ESCORTS UNOMINDA SUNDRMFAST",
    "Sugar": "BALRAMCHIN EIDPARRY TRIVENI DALMIASUG"
}
FOURTH={s+'.NS':g for g,stocks in GROUPS.items() for s in stocks.split()}
PLAN=ROOT/'reports/v52-plan.json'
REPORT=ROOT/'reports/v52-results.json'
PRICES=CACHE/'v52-fourth.csv.gz'
END='2026-12-15'


def protocol():
    if len(FOURTH)!=32 or set(FOURTH).intersection(set(UNIVERSE)|set(NAMES)|set(THIRD)|set(EXPANDED)):
        raise ValueError('Invalid fourth stock list.')
    return dict(assets=FOURTH,core=ETF,cutoff=END,defaults=asdict(Limits()),
                hashes={name:sha256((ROOT/name).read_bytes()).hexdigest()
                        for name in ['desk/v52.py','desk/v52_study.py','desk/v51.py','data/market.py']},
                panels=[rules_id(g) for g in [UNIVERSE,NAMES,THIRD,FOURTH]],
                rules='80% ETF, 20% V5.1, no cash transfers. ETF half below 97% of MA200 and full above 103%. Block new stock entries while reduced. Combined drawdown halt at 10%.',
                test='252, 756 and 1260 sessions under base and double costs. Five non-overlapping 252-session blocks per group.',
                pass_rule='Positive return, no halt and ahead of passive ETF, passive stock basket and matched core with cash in all nested runs. Beat both passive references in 3 of 5 reset blocks in every group.',
                limits='Only the fourth basket and ETF are new inputs. Dates overlap. Selected survivors. Historical simulation only.')


def archive():
    data,errors=historical_many([ETF,*FOURTH],'10y')
    if errors:
        raise ValueError('Missing required histories '+str(list(errors)))
    trimmed={s:f.loc[:END] for s,f in data.items()}
    if any(str(f.index[-1].date())!=END for f in trimmed.values()):
        raise ValueError('Incomplete final session.')
    CACHE.mkdir(exist_ok=True,parents=True)
    pd.concat(trimmed,names=['Symbol','Date']).to_csv(PRICES,compression='gzip',mode='x')


def extra():
    raw=pd.read_csv(PRICES,parse_dates=['Date']).set_index('Date')
    frames={s:f.drop(columns='Symbol') for s,f in raw.groupby('Symbol')}
    fund=frames.pop(ETF)
    return fund,Panel(frames,FOURTH)


def compare(m):
    end=len(m.close)
    runs={}
    detail={}
    def trial(a,b,multiple):
        key=a,b,multiple
        if key not in runs:
            s=simulate(m,a,b,multiple=multiple)
            runs[key]=dict(start=str(m.p.dates[a].date()),end=str(m.p.dates[b-1].date()),
                            days=b-a,multiple=multiple,**metrics(s))
            if b-a==1260 and multiple==1:
                detail.update(curve=s['curve'],fund=s['core']['fills'],stocks=s['sat']['fills'],skips=s['sat']['events'])
        return runs[key]
    windows=[trial(end-n,end,k) for n in [252,756,1260] for k in (1,2)]
    blocks=[trial(end-n*252,end-(n-1)*252,1) for n in range(5,0,-1)]
    wins=sum(x['total']>max(x['passive'],x['basket']) for x in blocks)
    passed=wins>=3 and all(not x['halted'] and x['total']>max(0,x['passive'],x['basket'],x['core_cash']) for x in windows)
    return dict(windows=windows,blocks=blocks,wins=wins,passed=passed,data=m.data_id,rules=m.rules_id,
                detail=detail,excluded=m.p.skipped)


def main(action):
    spec=protocol()
    if action=='freeze':
        with PLAN.open('x',encoding='utf8') as f:
            json.dump(dict(created=ist_now().isoformat(),protocol=spec),f,indent=2)
        return
    plan=json.loads(PLAN.read_text(encoding='utf8'))
    if plan['protocol']!=spec:
        raise ValueError('Protocol changed.')
    if action=='fetch':
        archive()
        return
    if action not in ('study','verify'):
        raise ValueError('Use freeze, fetch, study or verify.')
    etf,fourth=extra()
    groups={}
    for label,p in [('Original',load(CACHE/'initial.csv.gz')),('Second',read(INPUT,NAMES)),
                    ('Third',read(ARCHIVE,THIRD)),('Fourth',fourth)]:
        if str(p.dates[-1].date())!=END:
            raise ValueError('Panel end changed.')
        g=compare(Market(p,etf))
        groups[label]=g
        print(label,g['wins'],g['passed'],g['windows'][4],flush=True)
    result=dict(plan=plan,groups=groups,passed=all(g['passed'] for g in groups.values()))
    if action=='verify':
        if json.loads(REPORT.read_text(encoding='utf8'))!=result:
            raise ValueError('Reproduction failed.')
    else:
        body=json.dumps(result,allow_nan=False)
        with REPORT.open('x',encoding='utf8') as f:
            f.write(body)


if __name__=='__main__':
    main(sys.argv[1])
