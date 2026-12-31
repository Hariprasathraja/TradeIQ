"""Matched-budget attribution on frozen historical rosters. No ledger writes."""
import json
import sys
from itertools import combinations
import numpy as np
from desk import v67_study as broad, v69_study as earlier, v70_study as study, v70_extra as more
from desk.v70_plan import ROOT, digest, exclusive, ist_now, SETTINGS
from desk.v70 import LOOKBACK, CAPITAL, weights, sleeve, score, hold, compare
from desk.v69 import selection
from desk.v71_history import DIR, recover

PLAN, OUT, SEAL = [ROOT/'reports'/('v71-'+x+'.json') for x in ('plan','results','receipt')]
GROUPS = {'V7.0':12,'V6.9':10,'V6.7':24}
CONTROLS = ('Matched','Equal','ETF','GoldMix')
PERIODS = ((127,631),(127,379),(379,631))


def protocol():
    study.read()
    more.verified()
    earlier.read()
    broad.read()
    files = [ROOT/'desk'/f'{s}.py' for s in ('v71','v71_history','v67_plan','v66_plan','v65','v70_extra')]
    files += [study.SEAL,more.PIN,earlier.SEAL,broad.SEAL,broad.MANIFEST,
              *DIR.glob('*.parquet'),*DIR.glob('*.zip')]
    return dict(inputs={str(p.relative_to(ROOT)):digest(p) for p in sorted(files)},
        groups=GROUPS,settings=[list(s) for s in SETTINGS],
        method='Frozen V7.0 ranking and weights. Last 504 aligned sessions with 127 prior, plus two separate annual restarts. No substitutions. Keep earlier rosters separate. No automatic promotion.',
        question='Does a 20% stock allocation improve 70/30 equity and gold after modeled costs? Compare all ten and the ranked five with unchanged gold. Enumerate every five-stock combination in the baseline full replay.',
        criteria='For each cost scenario require all 12 V7.0 baskets, feasible and positive full returns, at least 60% higher net and 50% joint wins against 70/30 and all ten on both horizons. Also report NIFTYBEES and 80/20. Historical diagnostics only.')


def locked():
    if json.loads(PLAN.read_text())['protocol']!=protocol():
        raise ValueError('V7.1 inputs or study design changed')


def bookset(t,i,j,setting):
    values,audit = selection(t,{},i)
    w = weights(values['Price'])
    core = sleeve(t.pair,i,j,setting,.80,np.array([5/8,3/8]),True)
    stock = sleeve(t.m,i,j,setting,.20,w)
    books = dict(V70=[core,stock],Equal=[core,sleeve(t.m,i,j,setting,.20,np.full(10,.10))],
        Matched=[hold(t.m,i,j,setting,.70),hold(t.gold,i,j,setting,.30)],
        GoldMix=[hold(t.m,i,j,setting,.80),hold(t.gold,i,j,setting,.20)],
        ETF=[hold(t.m,i,j,setting,1.)])
    full = {}
    for label,parts in books.items():
        value,_ = score(parts)
        full[label] = value
    picks = {s:int(q) for s,q,v in zip(t.symbols,stock.reviews[0]['shares'],w,strict=True) if v}
    return dict(full=full,signal=audit['signal'],entry=audit['entry'],end=t.m.dates[j-1],picks=picks),core


def distribution(t,core,result):
    # Each portfolio faces exactly the same core, entry order, cash, fees and exit.
    nets,risks = [],[]
    for subset in combinations(range(10),5):
        w = np.zeros(10)
        w[list(subset)] = .2
        b = sleeve(t.m,LOOKBACK,631,SETTINGS[0],.2,w)
        v,_ = score([core,b])
        if set(t.symbols[j] for j in subset)==set(result['picks']) and v!=result['full']['V70']:
            raise ValueError('Ranked subset did not reproduce')
        if v['feasible']:
            nets.append(v['net'])
            risks.append(v['dd'])
    result5 = result['full']['V70']
    stats = dict(valid=len(nets),total=252)
    if nets and result5['feasible']:
        stats.update(median=float(np.median(nets)),risk=float(np.median(risks)),
                     beaten=int(np.count_nonzero(np.array(nets)<result5['net'])),
                     safer=int(np.count_nonzero(np.array(risks)>result5['dd'])))
    return stats


def panel(t,year,prior=None):
    if len(t.m.dates)!=631 or t.m.dates[126]<=year+'-06-30':
        raise ValueError('Invalid lookback or formation date')
    scenarios = []
    for c,setting in enumerate(SETTINGS):
        runs = []
        for h,(i,j) in enumerate(PERIODS):
            result,core = bookset(t,i,j,setting)
            if prior:
                prev = prior['runs'][c]
                expected = (prev if h==0 else prev['annual'][h-1])['full']
                if any(v!=expected[a][k] for a,row in result['full'].items() for k,v in row.items()):
                    raise ValueError('Previous comparison differs')
            if c==h==0:
                dist = distribution(t,core,result)
            runs.append(result)
        scenarios.append(runs)
    return dict(scenarios=scenarios,distribution=dist)


def attribution(full):
    a,b,c = [full[k] for k in ('V70','Equal','Matched')]
    gap = lambda x,y: x['net']-y['net'] if x['feasible'] and y['feasible'] else None
    valid = a['feasible'] and c['feasible']
    return dict(picking=gap(a,b),basket=gap(b,c),total=gap(a,c),
        dd_saved=c['dd']-a['dd'] if valid else None,
        extra_cost=a['fees']-c['fees'] if valid else None)


def summarize(panels,scenario,annual=False):
    selected = slice(1,None) if annual else slice(0,1)
    rows = [run['full'] for p in panels.values() if p['complete']
            for run in p['scenarios'][scenario][selected]]
    counts = {k:compare(rows,'V70',k) for k in CONTROLS}
    changes = [attribution(row) for row in rows]
    def median(k):
        vals = [x[k] for x in changes if x[k] is not None]
        return float(np.median(vals)) if vals else None
    return dict(counts=counts,positive=sum(r['V70']['feasible'] and r['V70']['net']>0 for r in rows),
        median={k:median(k) for k in ('total','picking','basket','dd_saved','extra_cost')})


def qualifies(panels):
    if len(panels)!=12 or any(not p['complete'] for p in panels.values()):
        return False
    for i in range(len(SETTINGS)):
        for annual in (False,True):
            s = summarize(panels,i,annual)
            if (not annual and s['positive']!=12) or not all(s['counts'][k]['passed'] for k in ('Matched','Equal')):
                return False
    return True


def compute():
    locked()
    main = study.read()['panels']
    extra = more.verified()['panels']
    groups = {k:{} for k in GROUPS}
    def record(source,k,data,m,end,log=None):
        t,p = study.align(data,m,end)
        prior = None
        if source=='V7.0':
            prior = main[k] if main[k]['complete'] else extra.get(k)
            p['source'] = 'Original' if main[k]['complete'] else 'V7.0 correction' if k in extra else 'V7.1 archive'
            p['archive'] = log
            if prior and (not t or t.m.dates[127:]!=prior['dates']):
                raise ValueError('Previous sessions differ')
        if t:
            p.update(panel(t,k[:4],prior))
        groups[source][k] = p
        print(source,k,'complete' if t else 'blocked',flush=True)
    for k,d,m,end,_ in study.cohorts():
        data,log = recover(k,d,m,end)
        record('V7.0',k,data,m,end,log)
    for k,d,m,end,_ in earlier.cohorts():
        record('V6.9',k,d,m,end)
    for k,d,m in broad.inputs():
        record('V6.7',k,d,m,broad.ENDS[k[:4]])
    if {k:len(g) for k,g in groups.items()}!=GROUPS:
        raise ValueError('Unexpected roster count')
    return dict(groups=groups,met=qualifies(groups['V7.0']),paper_only=True)


def receipt():
    return {p.name:digest(p) for p in (PLAN,OUT)}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('V7.1 results or plan changed')
    locked()
    return json.loads(OUT.read_text())


if __name__=='__main__':
    mode = sys.argv[1]
    if mode=='freeze':
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
    elif mode in ('run','verify'):
        study.save(compute(),OUT,SEAL,receipt,read,mode)
