"""Reproducible, paper-only V5.1 study. Lock before receiving third-basket bars."""
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
import json
import sys

import numpy as np
import pandas as pd

from config import ROOT, EXPANDED
from data.market import historical_many, ist_now
from desk.service import CACHE,load
from desk.model import Panel, UNIVERSE, rules_id
from desk.holdout import NAMES,INPUT,REPORT
from desk.evaluation import RESULT
from desk.engine import Limits,summary
from desk.v51 import Signals,VARIANTS,BASE,FULL,simulate

GROUPS = {
    "Finance": "CHOLAFIN M&MFIN MANAPPURAM RECLTD",
    "Energy": "PETRONET GAIL OIL HINDPETRO",
    "Health": "IPCALAB AJANTPHARM GRANULES SYNGENE",
    "Consumer": "RADICO UBL VBL JUBLFOOD",
    "Industrial": "KIRLOSBROS SKFINDIA SCHAEFFLER TIMKEN",
    "Textiles": "TRIDENT WELSPUNLIV KPRMILL ARVIND",
    "Tyres": "APOLLOTYRE CEATLTD JKTYRE BALKRISIND",
    "Chemicals": "AARTIIND NAVINFLUOR PIIND TATACHEM"
}
THIRD = {s+'.NS':group for group,names in GROUPS.items() for s in names.split()}
PLAN = ROOT/'reports/v51-protocol.json'
ARCHIVE = CACHE/'v51-third.csv.gz'
OUTPUT = ROOT/'reports/v51-study.json'
CFG = Limits()


def protocol():
    if len(THIRD)!=32 or set(THIRD).intersection(set(EXPANDED)|set(NAMES)|set(UNIVERSE)):
        raise ValueError('Third basket must contain 32 distinct additional symbols.')
    return dict(symbols=THIRD,end='2026-12-15',history='10y',capital_and_costs=asdict(CFG),
                variants=[asdict(x) for x in VARIANTS],
                hashes={n:sha256((ROOT/n).read_bytes()).hexdigest()
                        for n in ('desk/v51.py','desk/v51_study.py','data/market.py')},
                rules=[rules_id(names) for names in (UNIVERSE,NAMES,THIRD)],
                test='Compare the five variants over 1260 sessions. Evaluate V5 and V5.1 at 252, 756 and 1260 sessions at base and doubled costs. Reset each of five consecutive 252-session blocks at base costs.',
                gate='V5.1 positive, ahead of passive with 20+ exits and no halt in each nested window at both cost levels. Beat passive in at least 3 of 5 base-cost reset blocks per basket. No live deployment.',
                scope='Third basket tests stock transfer. All baskets consist of selected survivors and overlap in time.')


def download():
    if ARCHIVE.exists() or OUTPUT.exists():
        raise ValueError('Saved experiment already exists.')
    spec = protocol()
    data,errors = historical_many(list(THIRD),spec['history'])
    if errors:
        raise ValueError('Missing required names '+str(list(errors)))
    data = {s:f.loc[:spec['end']] for s,f in data.items()}
    p = Panel(data,THIRD)
    if str(p.dates[-1].date())!=spec['end']:
        raise ValueError('Last common session unavailable.')
    CACHE.mkdir(parents=True,exist_ok=True)
    pd.concat(data,names=['Symbol','Date']).to_csv(ARCHIVE,mode='x',compression='gzip')


def read(file,names):
    raw = pd.read_csv(file,parse_dates=['Date']).set_index('Date')
    return Panel({n:g.drop(columns='Symbol') for n,g in raw.groupby('Symbol')},names)


def metrics(s):
    m = summary(s)
    curve = s['curve']
    if s['holdings'] or s['pending'] or abs(m['realized']+CFG.capital-s['cash'])>.0001:
        raise ValueError('Trial did not reconcile.')
    bench = np.array([CFG.capital]+[q['passive'] for q in curve])
    m.update(exposure=100*float(np.mean([q['exposure'] for q in curve])),
             passive_dd=100*float((1-bench/np.maximum.accumulate(bench)).max()),
             turnover=sum(f['qty']*f['price'] for f in s['fills'])/CFG.capital,
             expectancy=m['realized']/m['closed'] if m['closed'] else None,
             gross=m['realized']+m['costs'])
    return m


def evaluate(p,reference=None):
    model = Signals(p)
    end = len(p.dates)
    if reference and (reference['data_id']!=p.data_id or reference['rules_id']!=p.rules_id):
        raise ValueError('Original V5 study changed.')
    if str(p.dates[-1].date())!=protocol()['end']:
        raise ValueError('Invalid end date.')
    runs = {}
    def run(a,b,variant,multiple=1):
        key = a,b,variant.name,multiple
        if key not in runs:
            book = simulate(model,a,b,variant,CFG,multiple)
            runs[key] = metrics(book)
            if variant==FULL and multiple==1 and b-a==1260:
                detail.update(curve=book['curve'],fills=book['fills'],events=book['events'])
        return runs[key]

    detail = {}
    variants = {v.name:run(end-1260,end,v) for v in VARIANTS}
    if any(x['passive']!=variants[BASE.name]['passive'] for x in variants.values()):
        raise ValueError('Unequal benchmarks.')
    def comparison(a,b,multiple):
        base = run(a,b,BASE,multiple)
        trial = run(a,b,FULL,multiple)
        if trial['passive']!=base['passive']:
            raise ValueError('Unequal passive results.')
        return dict(start=str(p.dates[a].date()),end=str(p.dates[b-1].date()),sessions=b-a,
                    multiple=multiple,base=base,trial=trial)
    windows=[]
    for n in (252,756,1260):
        for multiple in (1,2):
            result = comparison(end-n,end,multiple)
            if reference:
                original = next(x for x in reference['runs'] if x['sessions']==n)
                if any(result['base'][k]!=v for k,v in original['normal' if multiple==1 else 'stress'].items()):
                    raise ValueError('Frozen V5 replay changed.')
            windows.append(result)
    blocks=[comparison(end-i*252,end-(i-1)*252,1) for i in range(5,0,-1)]
    wins = sum(x['trial']['excess']>0 for x in blocks)
    passed = wins>=3 and all(m['excess']>0 and m['net']>0 and m['closed']>=20 and not m['halted']
                             for m in (r['trial'] for r in windows))
    return dict(variants=variants,windows=windows,blocks=blocks,detail=detail,wins=wins,passed=passed,
                data_id=p.data_id,rules_id=p.rules_id,aligned=end,skipped=p.skipped)


def main(action):
    spec = protocol()
    if action=='freeze':
        with PLAN.open('x',encoding='utf8') as f:
            json.dump(dict(created=ist_now().isoformat(),protocol=spec),f,indent=2)
        return
    plan = json.loads(PLAN.read_text(encoding='utf8'))
    if plan['protocol']!=spec:
        raise ValueError('Experiment changed since lock.')
    if action=='fetch':
        download()
        return
    if action not in ('study','verify'):
        raise ValueError('Choose freeze, fetch, study or verify.')
    groups = {}
    for label,p,ref in [('Original',load(CACHE/'initial.csv.gz'),RESULT),
                        ('Second',read(INPUT,NAMES),REPORT),('Third',read(ARCHIVE,THIRD),None)]:
        g = evaluate(p,json.loads(ref.read_text(encoding='utf8')) if ref else None)
        groups[label] = g
        print(label, 'wins',g['wins'],'passed',g['passed'],
              [(n,round(m['net'],2),m['closed']) for n,m in g['variants'].items()],flush=True)
    result = dict(plan=plan,groups=groups,passed=all(g['passed'] for g in groups.values()))
    if action=='verify':
        if json.loads(OUTPUT.read_text(encoding='utf8'))!=result:
            raise ValueError('Reproduction failed.')
    else:
        body = json.dumps(result,allow_nan=False)
        with OUTPUT.open('x',encoding='utf8') as f:
            f.write(body)


if __name__=='__main__':
    main(sys.argv[1])
