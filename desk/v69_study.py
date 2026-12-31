"""Offline V6.9 evaluation. Missing histories stay in the denominator."""
import json
import sys
import numpy as np
from desk.v69_plan import (ROOT,PLAN,INPUTS,REPORT,SEAL,SETTINGS,prices,facts,locked,
                           hashes,digest,universe)
from desk.v67_study import funds,save,clean,load,INDEX,GOLD,Trial
from desk.v69 import LOOKBACK,evaluate,qualify


def align(data,members,end,length=504):
    n = LOOKBACK+length
    ref = data[INDEX].loc[:end].dropna().loc[lambda f:f.Volume>0].tail(int(np.ceil(n/.97))).index
    symbols = [m['symbol'] for m in members]
    if len(symbols)!=10 or len(set(symbols))!=10:
        raise ValueError('Invalid roster.')
    issues,frames = {},{}
    dates = ref
    for s in [INDEX,GOLD,*symbols]:
        try:
            if s not in data:
                raise ValueError('Missing listing history')
            frames[s] = clean(data[s],end,ref)
            dates = dates.intersection(frames[s].index)
        except ValueError as e:
            issues[s] = str(e)
    if len(dates)<max(n,.97*len(ref)):
        issues['Calendar'] = 'Insufficient common dates'
    if not issues:
        for s,f in frames.items():
            try:
                frames[s] = clean(f.loc[dates[-n:]],end)
            except ValueError as e:
                issues[s] = str(e)
    t = None if issues else Trial(frames,INDEX,GOLD,symbols)
    return t,dict(complete=not issues,symbols=symbols,issues=issues,skipped=len(ref)-len(dates))


def replay(t,financials,y):
    if t.m.dates[LOOKBACK-1]<=y+'-06-30':
        raise ValueError('Signal before roster locked.')
    runs = [evaluate(t,financials,setting) for setting in SETTINGS]
    return dict(dates=t.m.dates[LOOKBACK:],runs=runs,passed=all(r['passed'] for r in runs))


def cohorts():
    if hashes()!=json.loads(INPUTS.read_text())['files']:
        raise ValueError('Price or account evidence changed.')
    early,recent = funds()
    doc = json.loads(PLAN.read_text())
    if universe(doc['excluded'])!=locked():
        raise ValueError('Unable to reproduce formation.')
    for y,c in doc['lists'].items():
        data = load(prices(y))
        financials = json.loads(facts(y).read_text())
        for s,n in c['aliases'].items():
            if s not in data and n in data:
                data[s] = data[n]
        source = early if y<='2019' else recent
        data.update({s:source[s] for s in (INDEX,GOLD)})
        for letter in sorted({m['basket'] for m in c['members']}):
            members = [m for m in c['members'] if m['basket']==letter]
            yield y+' '+letter,data,members,c['end'],financials


def compute():
    panels = {}
    for k,d,m,end,financials in cohorts():
        t,p = align(d,m,end)
        if t:
            p.update(replay(t,financials,k[:4]))
        panels[k] = p
        print(k,p['issues'] or p['runs'][0]['coverage'])
    return dict(panels=panels,passed=qualify(panels))


def receipt():
    return {**hashes(),INPUTS.name:digest(INPUTS),REPORT.name:digest(REPORT)}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('V6.9 sealed data changed.')
    locked()
    return json.loads(REPORT.read_text())


if __name__=='__main__':
    save(compute(),REPORT,SEAL,receipt,read,sys.argv[1])
