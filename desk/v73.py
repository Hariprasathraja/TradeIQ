"""Independent replay of the frozen V7.2 Trend rule. No paper writes."""
import json
import sys
import numpy as np
from desk import v72 as ref
from desk.v73_plan import PLAN, INPUTS, OUT, PIN, ROOT, SETTINGS, prices, hashes, locked, digest
from desk.v67_study import INDEX, GOLD, funds, load, save
from desk.v70 import hold, score, sleeve, CAPITAL

LABELS = {'Trend':'V7.3', 'Matched':'70/30 ETFs', 'ETF':'NIFTYBEES', 'Liquid':'Liquidity only'}


def episode(prices):
    x = np.asarray(prices,float)
    if x.ndim!=1 or len(x)<2 or not np.isfinite(x).all() or min(x)<=0:
        raise ValueError('Invalid index window')
    loss = 1-x/np.maximum.accumulate(x)
    end = int(loss.argmax())
    start = int(x[:end+1].argmax())
    return start,end,float(loss[end])


def risk(nav,start,end):
    x = np.r_[CAPITAL,np.asarray(nav,float)]
    if not 0<=start<=end<len(x) or len(x)<22 or min(x)<=0 or not np.isfinite(x).all():
        raise ValueError('Invalid net path')
    return dict(episode=float(x[end]/x[start]-1),
                worst21=float((x[21:]/x[:-21]-1).min()),worst1=float((x[1:]/x[:-1]-1).min()))


def replay(etfs,stocks,selected,errors,setting,n,a,b):
    index,gold = etfs
    stop = 131+n
    def core(size):
        return hold(index,131,stop,setting,size)
    metal = hold(gold,131,stop,setting,.3)
    books = dict(Matched=[core(.7),metal],ETF=[core(1.)])
    full,curves = {},{}
    for k in ['Trend','Liquid']:
        if k in errors:
            full[k] = ref.invalid(errors[k])
            continue
        count = len(selected[k])
        if count==0:
            books[k] = books['Matched']
            continue
        stock = sleeve(stocks[k],127,127+n,setting,.04*count,np.full(count,1/count))
        books[k] = [core((70-4*count)/100),metal,stock]
    for k,parts in books.items():
        row,nav = score(parts)
        if k in ('Trend','Liquid'):
            row['filled'] = int(np.count_nonzero(parts[-1].reviews[0]['shares'])) if len(parts)==3 else 0
        if row['feasible']:
            row.update(risk(nav,a,b))
            curves[k] = (nav/CAPITAL-1).round(9).tolist()
        full[k] = row
    return dict(full=full,curves=curves)


def window(data,names,prior,days):
    if len(days) not in (252,504) or prior[-1]>=days[0]:
        raise ValueError('Unexpected chronology')
    dates = prior.append(days)
    etfs = [ref.market([data[s].loc[dates]],dates) for s in (INDEX,GOLD)]
    h,issues = ref.signal_data(data,names,prior)
    errors,stocks,selected = {},{},{}
    audit,hurdle = [],None
    if issues:
        errors = dict(Trend='Signal unavailable',Liquid='Signal unavailable')
    else:
        decision = ref.decide(h,names,{})
        hurdle = decision['hurdle']
        for k in ('Trend','Liquid'):
            picks = decision['selected'][k]
            selected[k] = picks
            if picks:
                try:
                    stocks[k] = ref.stock_market(data,h,picks,days)
                except ValueError as exc:
                    errors[k] = str(exc)
        for row in decision['audit']:
            audit.append({k:row[k] for k in ('symbol','score','momentum','turnover')})
    # Stress dates are identified after decisions and never supplied to the signal.
    a,b,decline = episode(data[INDEX].loc[dates[130:],'Close'])
    labels = dates[130:].strftime('%Y-%m-%d').tolist()
    runs = [replay(etfs,stocks,selected,errors,s,len(days),a,b) for s in SETTINGS]
    return dict(signal=labels[0],entry=labels[1],end=labels[-1],dates=labels[1:],
                selected=selected,issues=issues,errors=errors,hurdle=hurdle,audit=audit,
                peak=labels[a],trough=labels[b],decline=decline,stress=decline>=.10,runs=runs)


def inputs():
    if hashes()!=json.loads(INPUTS.read_text())['files']:
        raise ValueError('V7.3 inputs changed')
    early,recent = funds()
    for year,c in locked().items():
        data = load(prices(year))
        for s,n in c['aliases'].items():
            if s not in data and n in data:
                data[s] = data[n]
        data.update({s:(early if year=='2019' else recent)[s] for s in (INDEX,GOLD)})
        periods = ref.calendar(data,year)
        for letter in sorted(set(m['basket'] for m in c['members'])):
            members = [m for m in c['members'] if m['basket']==letter]
            yield year+' '+letter,data,members,periods


def subset(panels,h='First',crash=False):
    return {k:p['windows'][h] for k,p in panels.items()
            if k.startswith('2019')==crash and h in p['windows']}


def summary(windows,i=0,benchmark='Matched'):
    rows = [x['runs'][i]['full'] for x in windows.values()]
    c = ref.compare(rows,'Trend',benchmark)
    pairs = [(r['Trend'],r[benchmark]) for r in rows if r['Trend']['feasible'] and r[benchmark]['feasible']]
    def median(z):
        return float(np.median(z)) if z else None
    tail = [(a,b) for x in windows.values() if x['stress']
            for r in [x['runs'][i]['full']] for a,b in [(r['Trend'],r[benchmark])]
            if a['feasible'] and b['feasible']]
    return dict(**c,positive=sum(a['net']>0 for a,b in pairs),
        tied=sum(a['net']==b['net'] and a['dd']==b['dd'] for a,b in pairs),
        net=median([a['net']-b['net'] for a,b in pairs]),saved=median([b['dd']-a['dd'] for a,b in pairs]),
        stress=len(tail),protected=sum(a['episode']>b['episode'] for a,b in tail),
        stress_gap=median([a['episode']-b['episode'] for a,b in tail]))


def qualifies(panels):
    windows = subset(panels)
    if len(windows)!=15:
        return False
    return all(c['positive']==15 and c['passed'] for i in range(len(SETTINGS))
               for b in ('Matched','ETF') for c in [summary(windows,i,b)])


def compute():
    panels = {}
    for k,data,members,periods in inputs():
        names = [m['symbol'] for m in members]
        windows = {h:window(data,names,*period) for h,period in periods.items()}
        x = windows['First']
        if 'Full' in windows and x['selected']!=windows['Full']['selected']:
            raise ValueError('Decision changed with holding period')
        print(k,ascii(x['issues'] or x['errors'] or 'ready'))
        panels[k] = dict(names=names,windows=windows)
    if len(panels)!=17 or len(set(s for p in panels.values() for s in p['names']))!=170:
        raise ValueError('Roster changed')
    return dict(panels=panels,passed=qualifies(panels),paper_only=True)


def receipt():
    return {p.name:digest(p) for p in [ROOT/'desk/v73.py',PLAN,INPUTS,OUT]}


def read():
    if receipt()!=json.loads(PIN.read_text()) or hashes()!=json.loads(INPUTS.read_text())['files']:
        raise ValueError('Sealed V7.3 evidence changed')
    locked()
    return json.loads(OUT.read_text())


if __name__=='__main__':
    save(compute(),OUT,PIN,receipt,read,sys.argv[1])
