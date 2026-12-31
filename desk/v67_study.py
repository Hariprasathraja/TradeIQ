"""Sealed four-year tests plus separate, previously studied five-year baskets."""
import json
import sys
import numpy as np
import pandas as pd
from desk.v67_plan import (PLAN,MANIFEST,REPORT,SEAL,ROOT,DIR,ENDS,INDEX,GOLD,CYCLES,
    SETTINGS,protocol,hashes,path,digest,exclusive)
from desk.v64_study import Trial,load,clean,corrected,EXCHANGE,prepare
from desk.v64_audit import encode
from desk import v65_study as old
from desk.v67 import evaluate


def funds():
    early,_ = corrected(load(CYCLES['2016'][2]),pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date']))
    return early,load(CYCLES['2021'][2])


def inputs():
    doc = json.loads(PLAN.read_text())['protocol']
    if protocol()!=doc or hashes()!=json.loads(MANIFEST.read_text())['hashes']:
        raise ValueError('The locked plan or price inputs changed.')
    early,recent = funds()
    for y,c in doc['baskets'].items():
        data = load(path(y))
        for s,n in c['aliases'].items():
            if s not in data and n in data:
                data[s] = data[n]
        source = early if y in ('2013','2016') else recent
        data.update({s:source[s] for s in [INDEX,GOLD]})
        for letter in 'ABCDEF':
            yield y+' '+letter,data,[m for m in c['members'] if m['basket']==letter]


def align(data,members,y):
    end = ENDS[y]
    needed = 1008+20
    ref = data[INDEX].loc[:end].dropna().loc[lambda x:x.Volume>0].tail(int(np.ceil(needed/.97))).index
    names = [m['symbol'] for m in members]
    if len(set(names))!=10 or len(names)!=10:
        raise ValueError('Invalid member list.')
    frames,issues = {},{}
    dates = ref
    for s in (INDEX,GOLD,*names):
        try:
            if s not in data:
                raise ValueError('No original history')
            frames[s] = clean(data[s],end,ref)
            dates = dates.intersection(frames[s].index)
        except ValueError as e:
            issues[s] = str(e)
    if len(dates)<max(needed,.97*len(ref)):
        issues['Calendar'] = 'Insufficient common sessions'
    if not issues:
        for s in frames:
            try:
                frames[s] = clean(frames[s].loc[dates[-needed:]],end)
            except ValueError as e:
                issues[s] = str(e)
    t = None if issues else Trial(frames,INDEX,GOLD,names)
    if t and t.m.dates[19]<=y+'-06-30':
        raise ValueError('Formation must precede trading.')
    return t,dict(symbols=names,issues=issues,complete=not issues,skipped=len(ref)-len(dates))


def replay(t,start):
    runs = [evaluate(t,s,start) for s in SETTINGS]
    return dict(dates=t.m.dates,start=start,runs=runs,passed=all(r['passed'] for r in runs))


def compute():
    panels,previous = {},{}
    for key,data,members in inputs():
        t,p = align(data,members,key[:4])
        if t:
            p.update(replay(t,20))
        panels[key] = p
        print(key,p['issues'],flush=True)
    prior = old.read()['panels']
    for key,data,members,_ in old.inputs():
        if not prior[key]['complete']:
            continue
        t,_ = prepare(data,members,key[:4])
        p = dict(symbols=t.symbols,**replay(t,253))
        for r,q in zip(p['runs'],prior[key]['runs'],strict=True):
            for a,b in [('Quarterly','Equal'),('ETF','ETF'),('GoldMix','GoldMix')]:
                if any(r['full'][a][k]!=q['full'][b][k] for k in ['net','dd','fees','fills','traded']):
                    raise ValueError('Prior results differ.')
        previous[key] = p
    return dict(panels=panels,previous=previous,
        passed=len(panels)==24 and all(p['complete'] and p['passed'] for p in panels.values()))


def receipt():
    return {p.name:digest(p) for p in (PLAN,MANIFEST,REPORT,ROOT/'desk/v67.py',ROOT/'desk/v67_plan.py',
        ROOT/'desk/v67_study.py',old.SEAL)}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('V6.7 evidence changed.')
    return json.loads(REPORT.read_text())


def save(data,report,seal,receipt,reader,action):
    body = json.dumps(data,allow_nan=False,default=encode)
    if action=='run':
        with report.open('x',encoding='utf8') as f:
            f.write(body)
        exclusive(seal,receipt())
    if reader()!=json.loads(body):
        raise ValueError('Offline replay differs.')
    print('Offline replay verified.')


if __name__=='__main__':
    save(compute(),REPORT,SEAL,receipt,read,sys.argv[1])
