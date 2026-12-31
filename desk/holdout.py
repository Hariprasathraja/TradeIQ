"""Freeze a separate stock universe before fetching its price history."""
from dataclasses import asdict
from hashlib import sha256
import json
import sys
import pandas as pd

from config import ROOT,EXPANDED
from data.market import historical_many,ist_now
from desk.model import Panel,UNIVERSE,rules_id
from desk.engine import Limits
from desk.service import CACHE
from desk.evaluation import study

GROUPS = {
    "Auto parts": "BOSCHLTD EXIDEIND MOTHERSON BHARATFORG",
    "Banks": "KARURVYSYA CUB DCBBANK KTKBANK",
    "Healthcare": "TORNTPHARM ALKEM NATCOPHARM APOLLOHOSP",
    "Cement": "SHREECEM RAMCOCEM JKLAKSHMI JKCEMENT",
    "Chemicals": "PIDILITIND DEEPAKNTR SRF ATUL",
    "Industrials": "ABB CUMMINSIND AIAENG GRINDWELL",
    "Consumer": "TATACONSUM VGUARD WHIRLPOOL PAGEIND",
    "Property": "DLF SOBHA BRIGADE GODREJPROP"
}
NAMES = {s+'.NS':group for group,names in GROUPS.items() for s in names.split()}
PLAN = ROOT/'reports/decision-holdout-plan.json'
REPORT = ROOT/'reports/decision-holdout.json'
INPUT = CACHE/'holdout.csv.gz'


def protocol():
    if len(NAMES)!=32 or set(NAMES).intersection(set(UNIVERSE)|set(EXPANDED)):
        raise ValueError('Basket overlaps the desk or original watchlist.')
    return dict(symbols=NAMES,settings=asdict(Limits()),end='2026-12-15',history='10y',
                windows=[252,756,1260],rules_id=rules_id(NAMES),
                evaluation=sha256((ROOT/'desk/evaluation.py').read_bytes()).hexdigest(),
                experiment=sha256((ROOT/'desk/holdout.py').read_bytes()).hexdigest(),
                criterion='Every window positive net, ahead of passive, 20+ exits and no halt at 1x and 2x costs',
                scope='Stock holdout only. Same dates, current survivors, rolling fits on earlier bars of the new stocks.')


def run(action):
    spec = protocol()
    if action=='freeze':
        with PLAN.open('x',encoding='utf8') as f:
            json.dump(dict(created=ist_now().isoformat(),protocol=spec),f,indent=2)
        return
    plan = json.loads(PLAN.read_text(encoding='utf8'))
    if plan['protocol']!=spec:
        raise ValueError('Frozen rules or universe changed.')
    if action=='fetch':
        if INPUT.exists() or REPORT.exists():
            raise ValueError('Use verify for saved prices.')
        data,errors = historical_many(list(NAMES),spec['history'])
        if errors:
            raise ValueError(list(errors))
        frames = {n:f.loc[:spec['end']] for n,f in data.items()}
        panel = Panel(frames,NAMES)
        if str(panel.dates[-1].date())!=spec['end']:
            raise ValueError('Required end date unavailable.')
        CACHE.mkdir(parents=True,exist_ok=True)
        pd.concat(frames,names=['Symbol','Date']).to_csv(INPUT,compression='gzip',mode='x')
    elif action!='verify':
        raise ValueError('Choose freeze, fetch or verify.')
    raw = pd.read_csv(INPUT,parse_dates=['Date']).set_index('Date')
    p = Panel({s:g.drop(columns='Symbol') for s,g in raw.groupby('Symbol')},NAMES)
    result = study(p,Limits())
    result.update(plan=plan,first=str(p.dates[0].date()),aligned=len(p.dates))
    if [x['sessions'] for x in result['runs']]!=spec['windows']:
        raise ValueError('Insufficient history.')
    if action=='fetch':
        with REPORT.open('x',encoding='utf8') as f:
            json.dump(result,f,allow_nan=False)
    elif json.loads(REPORT.read_text(encoding='utf8'))!=result:
        raise ValueError('Reproduction failed.')
    for x in result['runs']:
        print(x['sessions'], x['normal'],x['stress']['net'],x['stress']['passive'],x['stress']['closed'])
    print('Passed',result['cleared'])


if __name__=='__main__':
    run(sys.argv[1])
