"""Research on index replacement. No broker, paper writes or future prices in selection."""
import json
import sys

import numpy as np
from desk import v74, v72
from desk.v74 import summary
from desk.v75_plan import (ROOT, PLAN, INPUTS, OUT, PIN, SETTINGS, YEARS, prices,
                           digest, locked, hashes, funds, calendar)
from desk.v67_study import INDEX, GOLD, load, save

LABELS = {'Focus':'V7.5','Cap':'First two','Filter':'V7.4','Matched':'70/30 ETFs','ETF':'NIFTYBEES'}


def decide(history,names):
    """Use seven endpoints for six disjoint return intervals, including the latest month."""
    picks = v72.decide(history,names,{})['selected']['Trend']
    _,audit = v74.downside(history,picks)
    base = [r['symbol'] for r in audit if r['keep']]
    prices = np.column_stack([history[s].Close for s in [INDEX,*base]])[::21]
    returns = prices[1:]/prices[:-1]-1
    diffs = returns[:,1:]-returns[:,:1]
    scores = []
    for j,s in enumerate(base):
        wins = int((diffs[:,j]>0).sum())
        scores.append(dict(symbol=s,wins=wins,edge=diffs[:,j].tolist()))
    ranked = sorted(scores,key=lambda row:-row['wins'])
    focus = [r['symbol'] for r in ranked if r['wins']>=4][:2]
    return dict(Filter=base,Cap=base[:2],Focus=focus),scores


def window(data,names,prior,days):
    if (len(days)!=252 or prior[-1]>=days[0] or not days.is_monotonic_increasing
            or days.has_duplicates or not prior.is_monotonic_increasing or prior.has_duplicates):
        raise ValueError('Unexpected calendar')
    previous = v74.window(data,names,prior,days)
    dates = prior.append(days)
    etfs = [v72.market([data[s].loc[dates]],dates) for s in (INDEX,GOLD)]
    h,issues = v72.signal_data(data,names,prior)
    selected,audit = ({},[]) if issues else decide(h,names)
    if selected.get('Filter')!=previous['selected'].get('Filter'):
        raise ValueError('V7.4 signal changed')
    # Use the two existing stock slots of the V7.4 simulator for exact cost parity.
    slots = {'Trend':'Cap','Filter':'Focus'}
    stocks,orders,errors = {},{},{}
    for slot,k in slots.items():
        if issues:
            errors[slot] = 'Signal unavailable'
            continue
        orders[slot] = selected[k]
        if orders[slot]:
            try:
                stocks[slot] = v72.stock_market(data,h,orders[slot],days)
            except ValueError as exc:
                errors[slot] = str(exc)
    runs = []
    for i,setting in enumerate(SETTINGS):
        old = previous['runs'][i]
        new = v74.replay(etfs,stocks,orders,errors,setting)
        run = {}
        for key in ('full','curves'):
            if any(old[key].get(m)!=new[key].get(m) for m in ('Matched','ETF')):
                raise ValueError('Benchmark mismatch')
            run[key] = {m:r for m,r in old[key].items() if m!='Trend'}
            run[key].update({m:new[key][s] for s,m in slots.items() if s in new[key]})
        for k in slots.values():
            if not issues and selected[k]==selected['Filter'] and run['full'][k]!=run['full']['Filter']:
                raise ValueError('Identical targets changed execution')
        runs.append(run)
    return dict(signal=previous['signal'],dates=previous['dates'],issues=issues,
        errors={**{slots[s]:e for s,e in errors.items()},
                **{k:e for k,e in previous['errors'].items() if k=='Filter'}},
        audit=audit,selected=selected,runs=runs)


def qualifies(windows):
    n = sum(YEARS.values())
    return len(windows)==n and all(r['positive']==n and r['passed']
        for i in range(len(SETTINGS)) for b in ('Matched','ETF')
        for r in [summary(windows,i,b,'Focus')])


def compute():
    if hashes()!=json.loads(INPUTS.read_text())['files']:
        raise ValueError('Changed price files')
    _,recent = funds()
    windows = {}
    for y,c in locked().items():
        data = load(prices(y))
        for s,n in c['aliases'].items():
            if s not in data and n in data:
                data[s] = data[n]
        data.update({s:recent[s] for s in (INDEX,GOLD)})
        period = calendar(data,y)['First']
        for letter in 'ABC'[:YEARS[y]]:
            names = [m['symbol'] for m in c['members'] if m['basket']==letter]
            k = y+' '+letter
            x = window(data,names,*period)
            windows[k] = x
            print(k,ascii(x['issues'] or x['errors'] or x['selected']),flush=True)
    return dict(windows=windows,passed=qualifies(windows),research_only=True)


def receipt():
    return {p.name:digest(p) for p in (PLAN,INPUTS,OUT,ROOT/'desk/v75.py',ROOT/'desk/v75_plan.py')}


def read():
    if receipt()!=json.loads(PIN.read_text()) or hashes()!=json.loads(INPUTS.read_text())['files']:
        raise ValueError('V7.5 evidence changed')
    locked()
    return json.loads(OUT.read_text())


if __name__=='__main__':
    save(compute(),OUT,PIN,receipt,read,sys.argv[1])
