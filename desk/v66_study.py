"""Five dated screens and a separately reported V6.5 replication."""
import json
import sys
import numpy as np
import pandas as pd
from desk import v65_study as prior
from desk.v66_plan import (audit,ROOT,PLAN,LISTS,MANIFEST,OUT,SEAL,DATES,LETTERS,INDEX,GOLD,
    CYCLES,EXCHANGE,SETTINGS,check,stocks,hashes,exclusive,digest)
from desk.v64_study import clean,load,corrected,Trial,prepare
from desk.v66 import evaluate,REQUIRED


def align(data,members,end):
    needed = 504+20
    ref = data[INDEX].loc[:end].dropna().loc[lambda x:x.Volume>0].tail(int(np.ceil(needed/.97))).index
    names = [r['symbol'] for r in members]
    if len(names)!=10 or len(set(names))!=10:
        raise ValueError('Duplicate or missing member.')
    issues,frames = {},{}
    dates = ref
    for s in [INDEX,GOLD,*names]:
        try:
            if s not in data:
                raise ValueError('No original price history')
            frames[s] = clean(data[s],end,ref)
            dates = dates.intersection(frames[s].index)
        except ValueError as e:
            issues[s] = str(e)
    if len(dates)<max(needed,.97*len(ref)):
        issues['Calendar'] = 'Too few common sessions'
    meta = dict(symbols=names,issues=issues,skipped=len(ref)-len(dates),complete=False)
    if issues:
        return None,meta
    trimmed = {}
    for s,f in frames.items():
        try:
            trimmed[s] = clean(f.loc[dates[-needed:]],end)
        except ValueError as e:
            issues[s] = str(e)
    if issues:
        return None,meta
    t = Trial(trimmed,INDEX,GOLD,names)
    meta.update(complete=True)
    return t,meta


def replay(trial,start,prior_run=None):
    runs = [evaluate(trial,setting,start) for setting in SETTINGS]
    for i,r in enumerate(runs):
        if any(x['Passive']!=x['Quarterly'] or x['rebalance_fills'] for x in r['windows']['63']['rows']):
            raise ValueError('Entry parity check failed.')
        if prior_run:
            old = prior_run['runs'][i]['full']
            for new,b in [('Quarterly','Equal'),('Separate','Matched'),('ETF','ETF'),('GoldMix','GoldMix')]:
                if r['full'][new]!={k:v for k,v in old[b].items() if k!='initial_stock_count'}:
                    raise ValueError('Previous control mismatch.')
    return dict(runs=runs,dates=trial.m.dates[start:],passed={k:all(x['passed'][k] for x in runs) for k in REQUIRED})


def cohort(y,data,members,end):
    panels = {}
    for letter in LETTERS:
        group = [m for m in members if m['basket']==letter]
        t,p = align(data,group,end)
        if t:
            if t.m.dates[19]<=y+'-06-30':
                raise ValueError('Trade before screen completed.')
            p.update(replay(t,20))
        panels[y+' '+letter] = p
    return panels


def compute():
    if hashes()!=json.loads(MANIFEST.read_text())['hashes']:
        raise ValueError('Market data changed.')
    panels = {}
    funds,_ = corrected(load(CYCLES['2016'][2]),pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date']))
    recent = load(CYCLES['2021'][2])
    for y,c in check().items():
        data = load(stocks(y))
        for s,new in c['aliases'].items():
            if s not in data and new in data:
                data[s] = data[new]
        source = funds if y<='2019' else recent
        data.update({s:source[s] for s in (INDEX,GOLD)})
        panels.update(cohort(y,data,c['members'],DATES[y][1]))
    old = prior.read()
    replication = {}
    for key,data,members,_ in prior.inputs():
        if old['panels'][key]['complete']:
            t,_ = prepare(data,members,key[:4])
            replication[key] = dict(symbols=t.symbols,**replay(t,253,old['panels'][key]))
    if len(replication)!=4:
        raise ValueError('Prior coverage changed.')
    passed = {a:len(panels)==len(DATES)*len(LETTERS) and all(
        p['complete'] and p['passed'][a] for p in panels.values()) for a in REQUIRED}
    return dict(panels=panels,replication=replication,passed=passed)


def receipt():
    return {p.name:digest(p) for p in (PLAN,LISTS,MANIFEST,OUT,prior.SEAL,ROOT/'desk/v66_study.py',
        ROOT/'desk/v66_plan.py',ROOT/'desk/v66.py')}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('V6.6 evidence changed.')
    return json.loads(OUT.read_text())


def save(result,output,seal,sources,reader,action):
    body = json.dumps(result,allow_nan=False,default=audit.encode)
    if action=='run':
        with output.open('x',encoding='utf8') as f:
            f.write(body)
        exclusive(seal,sources())
    if reader()!=json.loads(body):
        raise ValueError('Offline replay differs.')
    for k,p in result['panels'].items():
        print(k,p.get('passed',list(p['issues'])))
    print('Offline replay verified.')


if __name__=='__main__':
    save(compute(),OUT,SEAL,receipt,read,sys.argv[1])
