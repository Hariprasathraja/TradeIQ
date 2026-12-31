"""Replay V6.5 without touching the paper accounts."""
import json
import sys
import numpy as np
import pandas as pd
from desk.v65_plan import audit,check,prices,PLAN,INPUTS,REPORT,SEAL,digest,ROOT,CYCLES,SETTINGS,exclusive
from desk.v64_study import INDEX,GOLD,load,corrected,EXCHANGE,prepare
from desk import v64_stress as stress
from desk.v65 import Experiment,REQUIRED,Trial


def inputs():
    cohorts = check()
    manifest = json.loads(INPUTS.read_text())
    if manifest['plan']!=digest(PLAN) or manifest['prices']!={y:digest(prices(y)) for y in CYCLES}:
        raise ValueError('Extension sources changed.')
    prior = audit.read_results()
    if (audit.raw.hashes()!=json.loads(audit.raw.MANIFEST.read_text())['hashes']
            or digest(audit.EXTRA)!=json.loads(audit.MANIFEST.read_text())['prices']):
        raise ValueError('Prior histories changed.')
    extra = load(audit.EXTRA)
    for y,c in cohorts.items():
        start,end,source = CYCLES[y]
        orig = load(audit.raw.path(y))
        ext = load(prices(y))
        funds = load(source)
        if y=='2016':
            funds,_ = corrected(funds,pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date']))
        for data,mapping,source in [(orig,prior['audit'][y]['aliases'],extra),(ext,c['aliases'],ext)]:
            data.update({s:funds[s] for s in (INDEX,GOLD)})
            for s,new in mapping.items():
                if s not in data and new in source:
                    data[s] = source[new].loc[start:end]
        for s in prior['audit'][y]['rejected']:
            orig.pop(s,None)
        for letter in 'ABCDEFGH':
            key = y+' '+letter
            if letter in 'ABCD':
                yield key,orig,prior['panels'][key]['members'],prior['panels'][key]
            else:
                yield key,ext,[r for r in c['members'] if r['basket']==letter],None


def replay(t,reference=None):
    study = Experiment(t)
    runs = [study.evaluate(s) for s in SETTINGS]
    if reference:
        if t.m.dates!=reference['dates']:
            raise ValueError('Calendar changed.')
        for new,old in zip(runs,reference['runs'],strict=True):
            if any(new['full'][k]!=old['full'][k] for k in new['full'] if k!='Ridge'):
                raise ValueError('Control did not reproduce.')
    return dict(dates=t.m.dates,runs=runs,passed={k:all(r['passed'][k] for r in runs) for k in REQUIRED})


def compute():
    panels = {}
    diagnostics = {}
    for key,data,members,ref in inputs():
        t,p = prepare(data,members,key[:4])
        if ref:
            if p['symbols']!=ref['symbols']:
                raise ValueError('Prior exclusion mismatch.')
            p['missing'] = ref['missing']
        p.update(complete=bool(t and len(p['symbols'])==10),members=members)
        if p['complete']:
            p.update(replay(t,ref))
        if key==stress.KEY:
            old = stress.read()
            dates = pd.to_datetime(old['dates'])
            log = {}
            frames = {s:stress.check_prices(data[s],s,old['dates'][-1],dates,log)
                      for s in (INDEX,GOLD,*old['symbols'])}
            if not all(e in old['events'] for e in log.values()) or len(log)!=len(old['events']):
                raise ValueError('Exchange checks differ.')
            tr = Trial(frames,INDEX,GOLD,old['symbols'])
            diagnostics[key+' stress'] = dict(symbols=old['symbols'],**replay(tr,old))
        panels[key] = p
        print(key,p.get('passed'),p['missing'],p.get('error',''),flush=True)
    return dict(panels=panels,diagnostics=diagnostics,
                passed={k:len(panels)==16 and all(p['complete'] and p['passed'][k] for p in panels.values()) for k in REQUIRED})


def receipt():
    return {p.name:digest(p) for p in (PLAN,INPUTS,REPORT,ROOT/'desk/v65.py',ROOT/'desk/v65_plan.py',ROOT/'desk/v65_study.py')}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('V6.5 evidence changed.')
    return json.loads(REPORT.read_text())


if __name__=='__main__':
    body = json.dumps(compute(),allow_nan=False,default=audit.encode)
    if sys.argv[1]=='run':
        with REPORT.open('x',encoding='utf8') as f:
            f.write(body)
        exclusive(SEAL,receipt())
    if read()!=json.loads(body):
        raise ValueError('Offline replay differs.')
    print('V6.5 verified.')
