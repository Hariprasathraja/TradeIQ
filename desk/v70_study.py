"""Offline V7.0 evaluation. Missing histories stay in the denominator."""
import json
import sys
from desk.v69_study import align
from desk.v70_plan import (ROOT,PLAN,INPUTS,REPORT,SEAL,SETTINGS,prices,facts,locked,
                           hashes,digest,universe)
from desk.v67_study import funds,save,load,INDEX,GOLD
from desk.v70 import LOOKBACK,evaluate,qualify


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
        raise ValueError('V7.0 sealed data changed.')
    locked()
    return json.loads(REPORT.read_text())


if __name__=='__main__':
    save(compute(),REPORT,SEAL,receipt,read,sys.argv[1])
