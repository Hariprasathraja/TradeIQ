"""Reproduce the locked V6.8 study using only local, pinned inputs."""
import json
import sys
from desk.v68_plan import (ROOT,PLAN,INPUTS,REPORT,SEAL,SETTINGS,prices,locked,
                           hashes,digest,select,exclusive)
from desk.v66_study import align,load,INDEX,GOLD
from desk.v67_study import funds,save
from desk.v68 import evaluate,qualify


def cohorts():
    if hashes()!=json.loads(INPUTS.read_text())['hashes']:
        raise ValueError('Holdout price files or plan changed.')
    early,recent = funds()
    for y,c in locked().items():
        data = load(prices(y))
        for s,n in c['aliases'].items():
            if s not in data and n in data:
                data[s] = data[n]
        source = early if y<='2019' else recent
        data.update({s:source[s] for s in (INDEX,GOLD)})
        for letter in 'AB':
            group = [r for r in c['members'] if r['basket']==letter]
            yield y+' '+letter,data,group,c['end']


def replay(t,y):
    if t.m.dates[19]<=y+'-06-30':
        raise ValueError('Trade predates completed roster.')
    runs = [evaluate(t,s) for s in SETTINGS]
    return dict(dates=t.m.dates[20:],runs=runs,passed=all(r['passed'] for r in runs))


def compute():
    doc = json.loads(PLAN.read_text())
    if select()['lists']!=doc['lists']:
        raise ValueError('Historical selection changed.')
    panels = {}
    for key,data,members,end in cohorts():
        t,p = align(data,members,end)
        if t:
            p.update(replay(t,key[:4]))
        panels[key] = p
        print(key,p['issues'] or 'Complete')
    return dict(panels=panels,passed=qualify(panels))


def receipt():
    return {**hashes(),**{p.name:digest(p) for p in (INPUTS,REPORT,ROOT/'desk/v68_study.py') }}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('V6.8 results or inputs changed.')
    locked()
    return json.loads(REPORT.read_text())


if __name__=='__main__':
    save(compute(),REPORT,SEAL,receipt,read,sys.argv[1])
