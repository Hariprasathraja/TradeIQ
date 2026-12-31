"""V7.4 research only. No access to paper accounts."""
import json
import sys
import numpy as np
from desk import v73, v73_extra as archive, v72 as ref
from desk.v74_plan import (SETTINGS, INPUTS, PLAN, OUT, PIN, ROOT, digest, locked,
                           prices, hashes, calendar, funds)
from desk.v67_study import INDEX, GOLD, save, load
from desk.v70 import CAPITAL, score, hold, sleeve, compare

LABELS = {'Filter':'V7.4','Trend':'V7.3','Matched':'70/30 ETFs','ETF':'NIFTYBEES'}


def downside(history,picks):
    names = [INDEX,*picks]
    if len(set(names))!=len(names) or any(
        not history[s].index.equals(history[INDEX].index) for s in names):
        raise ValueError('Inconsistent signal calendar')
    p = np.column_stack([history[s].Close for s in names])
    if len(p)!=127 or not np.isfinite(p).all() or np.min(p)<=0:
        raise ValueError('Need 127 positive closes')
    r = p[1:]/p[:-1]-1
    down = r[:,0]<0
    n = int(down.sum())
    diff = (r[down,1:]-r[down,:1]).mean(axis=0) if n else [None]*len(picks)
    audit = [dict(symbol=s,edge=float(d) if n else None,keep=bool(n>=20 and d>0))
             for s,d in zip(picks,diff)]
    return n,audit


def risk(path):
    p = np.r_[1.,1+np.asarray(path,float)]
    if len(p)<2 or not np.isfinite(p).all() or p.min()<=0:
        raise ValueError('Invalid return path')
    r = p[1:]/p[:-1]-1
    downside = float(np.sqrt(np.mean(np.minimum(r,0)**2)*252))
    return dict(downside=downside,sortino=float(252*r.mean()/downside) if downside else None)


def attribution(parts,matched,n):
    """Gross P&L by filled leg, including cash, plus incremental execution drag."""
    def gross(book,budget):
        return float(book.nav[-1]-budget+book.fees)
    stock = gross(parts[2],.04*n*CAPITAL) if n else 0.
    index = gross(parts[0],(70-4*n)*CAPITAL/100)-gross(matched[0],.70*CAPITAL)
    costs = float(sum(b.fees for b in matched)-sum(b.fees for b in parts))
    delta = float(sum(b.nav[-1] for b in parts)-sum(b.nav[-1] for b in matched))
    if parts[1] is not matched[1] or abs(stock+index+costs-delta)>1e-6:
        raise ValueError('Return attribution does not reconcile')
    return dict(stock=stock,index=index,costs=costs,delta=delta)


def replay(etfs,markets,selected,errors,setting):
    index,gold = etfs
    def core(size):
        return hold(index,131,383,setting,size)
    metal = hold(gold,131,383,setting,.30)
    matched = [core(.70),metal]
    books = dict(Matched=matched,ETF=[core(1.)])
    full,curves = {},{}
    for k in ('Trend','Filter'):
        if k in errors:
            full[k] = ref.invalid(errors[k])
            continue
        n = len(selected[k])
        if not n:
            books[k] = matched
        else:
            b = sleeve(markets[k],127,379,setting,.04*n,np.full(n,1/n))
            books[k] = [core((70-4*n)/100),metal,b]
    for k,parts in books.items():
        r,nav = score(parts)
        full[k] = r
        if not r['feasible']:
            continue
        path = nav/CAPITAL-1
        curves[k] = path.round(9).tolist()
        r.update(risk(path))
        if k in selected:
            n = len(selected[k])
            r['filled'] = int(np.count_nonzero(parts[2].reviews[0]['shares'])) if n else 0
            if full['Matched']['feasible']:
                r['attribution'] = attribution(parts,matched,n)
    return dict(full=full,curves=curves)


def window(data,names,prior,days):
    if len(days)!=252 or prior[-1]>=days[0] or not days.is_monotonic_increasing or days.has_duplicates:
        raise ValueError('Unexpected evaluation calendar')
    dates = prior.append(days)
    etfs = [ref.market([data[s].loc[dates]],dates) for s in (INDEX,GOLD)]
    h,issues = ref.signal_data(data,names,prior)
    errors,markets,selected = {},{},{}
    audit,n = [],None
    if issues:
        errors = dict(Trend='Signal unavailable',Filter='Signal unavailable')
    else:
        picks = ref.decide(h,names,{})['selected']['Trend']
        n,audit = downside(h,picks)
        selected = dict(Trend=picks,Filter=[r['symbol'] for r in audit if r['keep']])
        for k,names74 in selected.items():
            if names74:
                try:
                    markets[k] = ref.stock_market(data,h,names74,days)
                except ValueError as exc:
                    errors[k] = str(exc)
    return dict(signal=str(prior[-1].date()),dates=days.strftime('%Y-%m-%d').tolist(),
        issues=issues,errors=errors,down_days=n,audit=audit,selected=selected,
        runs=[replay(etfs,markets,selected,errors,s) for s in SETTINGS])


def retrospective():
    old = v73.read()['panels']
    fixed = archive.read()['windows']
    for k,source,members,periods in v73.inputs():
        data = dict(source)
        ids = {m['symbol'][:-3]:m['isin'] for m in members}
        prior,days = periods['First']
        if k in archive.BRIDGES:
            s,units = archive.BRIDGES[k]
            data[s+'.NS'] = archive.bridge(data[s+'.NS'],s,ids[s],units)
        for s in archive.MISSING.get(k,[]):
            data[s+'.NS'] = archive.restore(s,ids[s],prior,days)
        x = window(data,old[k]['names'],prior,days)
        prev = fixed.get(k,old[k]['windows']['First'])
        if x['selected']['Trend']!=prev['selected']['Trend'] or x['dates']!=prev['dates']:
            raise ValueError('Changed V7.3 selection')
        for a,b in zip(x['runs'],prev['runs'],strict=True):
            for label in ('Matched','ETF','Trend'):
                if a['curves'].get(label)!=b['curves'].get(label):
                    raise ValueError('Changed V7.3 replay')
        yield k,x


def summary(windows,i=0,bench='Matched',model='Filter'):
    rows = [x['runs'][i]['full'] for x in windows.values()]
    pairs = [(r[model],r[bench]) for r in rows if r[model]['feasible'] and r[bench]['feasible']]
    sortino = [a['sortino']-b['sortino'] for a,b in pairs if None not in (a['sortino'],b['sortino'])]
    def median(x):
        return float(np.median(x)) if x else None
    return dict(**compare(rows,model,bench),positive=sum(a['net']>0 for a,b in pairs),
        ties=sum(a['net']==b['net'] and a['dd']==b['dd'] for a,b in pairs),
        gap=median([a['net']-b['net'] for a,b in pairs]),
        saved=median([b['dd']-a['dd'] for a,b in pairs]),
        ratio=median(sortino),ratios=len(sortino),better=sum(s>0 for s in sortino))


def qualifies(windows):
    return len(windows)==8 and all(c['positive']==8 and c['passed']
        for i in range(len(SETTINGS)) for b in ('Matched','ETF') for c in [summary(windows,i,b)])


def compute():
    if hashes()!=json.loads(INPUTS.read_text())['files']:
        raise ValueError('V7.4 input change')
    _,recent = funds()
    fresh = {}
    for y,c in locked().items():
        data = load(prices(y))
        for s,n in c['aliases'].items():
            if s not in data and n in data:
                data[s] = data[n]
        data.update({s:recent[s] for s in (INDEX,GOLD)})
        for letter in 'AB':
            names = [m['symbol'] for m in c['members'] if m['basket']==letter]
            k = y+' '+letter
            x = window(data,names,*calendar(data,y)['First'])
            fresh[k] = x
            print(k,ascii(x['issues'] or x['errors'] or x['selected']),flush=True)
    old = dict(retrospective())
    return dict(New=fresh,Prior={k:v for k,v in old.items() if not k.startswith('2019')},
        Crash={k:v for k,v in old.items() if k.startswith('2019')},passed=qualifies(fresh),research_only=True)


def receipt():
    return {p.name:digest(p) for p in (PLAN,INPUTS,OUT,ROOT/'desk/v74.py',ROOT/'desk/v74_plan.py')}


def read():
    if receipt()!=json.loads(PIN.read_text()) or hashes()!=json.loads(INPUTS.read_text())['files']:
        raise ValueError('Changed V7.4 evidence')
    locked()
    return json.loads(OUT.read_text())


if __name__=='__main__':
    save(compute(),OUT,PIN,receipt,read,sys.argv[1])
