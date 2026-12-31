"""Evaluate the fixed V7.2 screen, independently of any paper account."""
import json
import sys

import numpy as np
import pandas as pd

from desk.v64 import market
from desk import v69_study, v70_study, v71, v71_history
from desk.v72_plan import DIR, ist_now, exclusive
from desk.v67_study import funds, INDEX, GOLD, clean, load, save
from desk.v69 import factors
from desk.v70 import hold, score, sleeve, CAPITAL, compare
from desk.v72_plan import (old, ROOT, PLAN, INPUTS, OUT, PIN, prices, facts, digest,
                           hashes, locked, SETTINGS)

RETRY = DIR/'retried.json'
ADDENDUM = ROOT/'reports/v72-sources.json'
STAGES = {'Rank':'Rank only', 'Liquid':'Liquidity', 'Quality':'Liquidity + accounts',
          'Trend':'Liquidity + momentum hurdle', 'V72':'V7.2'}
BENCH = {'Matched':'70/30 ETFs','ETF':'NIFTYBEES'}
HORIZONS = {'First':'First 252 sessions','Full':'Full 504 sessions','Second':'Second 252 restart'}
OLD_CANDIDATES = {'DAAWAT.NS','JBCHEPHARM.NS','TIDEWATER.NS'}


def accounting(rows,signal):
    year = int(signal[:4])
    pair = []
    for y in (year-2,year-1):
        records = [r for r in rows if r['end']==f'{y}-03-31'
                   and r['available']==f'{y+1}-03-31' and r['available']<signal]
        if len(records)!=1:
            return 'Missing'
        r = records[0]
        if not np.isfinite([r['profit'],r['cashflow'],r['assets']]).all() or r['assets']<=0:
            return 'Missing'
        pair.append(r)
    if not pair[0].get('basis') or pair[0]['basis']!=pair[1].get('basis'):
        return 'Mixed basis'
    return 'Pass' if all(r['profit']>0 and r['cashflow']>0 for r in pair) else 'Failed'


def decide(history,companies,financials):
    idx = history[INDEX]
    if len(companies)!=10 or len(set(companies))!=10 or len(idx)!=127:
        raise ValueError('Ten stocks and 127 completed dates required')
    signal = str(idx.index[-1].date())
    p = np.column_stack([history[s].Close for s in companies])
    values = factors(p,[None]*10)['Price']
    momentum = p[-22]/p[0]-1
    hurdle = max(0.,float(idx.Close.iloc[-22]/idx.Close.iloc[0]-1))
    audit = []
    selected = {k:[] for k in STAGES}
    for j in np.argsort(-values,kind='stable'):
        s = companies[j]
        frame = history[s]
        if not idx.index.equals(frame.index):
            raise ValueError('Unaligned decision date')
        turnover = float((frame.Close*frame.Volume).tail(20).median())
        quality = accounting(financials.get(s,{}).get('rows',[]),signal)
        liquid = turnover>=10_000_000
        momentum_ok = bool(momentum[j]>hurdle)
        masks = dict(Rank=True,Liquid=liquid,Quality=liquid and quality=='Pass',
                     Trend=liquid and momentum_ok,V72=liquid and quality=='Pass' and momentum_ok)
        for k,passed in masks.items():
            if passed and len(selected[k])<5:
                selected[k].append(s)
        reason = ('Low turnover' if not liquid else 'Accounts · '+quality if quality!='Pass'
                  else 'Momentum below hurdle' if not momentum_ok else 'Rank outside five'
                  if s not in selected['V72'] else 'Selected')
        audit.append(dict(symbol=s,score=float(values[j]),momentum=float(momentum[j]),
                          turnover=turnover,accounts=quality,reason=reason))
    return dict(signal=signal,hurdle=hurdle,audit=audit,selected=selected)


def invalid(reason):
    return dict(feasible=False,net=None,dd=None,reason=reason)


def signal_data(data,companies,prior):
    if len(prior)!=131:
        raise ValueError('Insufficient ETF signal window')
    dates = prior
    frames,issues = {},{}
    for s in [INDEX,*companies]:
        if s not in data:
            issues[s] = 'No history'
            continue
        try:
            frames[s] = clean(data[s].loc[:prior[-1]],str(prior[-1].date()),prior)
            dates = dates.intersection(frames[s].index)
        except ValueError as exc:
            issues[s] = str(exc)
    if len(dates)<127:
        issues['Calendar'] = 'Fewer than 127 common closes'
    if issues:
        return None,issues
    try:
        return {s:clean(f.loc[dates[-127:]],str(prior[-1].date())) for s,f in frames.items()},{}
    except ValueError as exc:
        return None,{'Calendar':str(exc)}


def stock_market(data,history,selected,days):
    names = [s for s in history if s in selected]
    if len(names)!=len(set(selected)) or len(names)!=len(selected) or not 1<=len(names)<=5:
        raise ValueError('Invalid stock targets')
    dates = history[INDEX].index.append(days)
    frames = []
    for s in [INDEX,*names]:
        try:
            f = clean(data[s].reindex(dates),str(days[-1].date()),dates)
            if not f.index.equals(dates):
                raise ValueError('Held dates missing')
            frames.append(f)
        except ValueError as exc:
            raise ValueError(s+' · '+str(exc)) from exc
    return market(frames,dates)


def simulate(etfs,stocks,picks,setting,length,errors):
    index,gold = etfs
    start,stop = 131,131+length
    funds_by_size = {}
    def core(n):
        if n not in funds_by_size:
            funds_by_size[n] = hold(index,start,stop,setting,(70-4*n)/100)
        return funds_by_size[n]
    g = hold(gold,start,stop,setting,.30)
    full = {'Matched':score([core(0),g])[0], 'ETF':score([hold(index,start,stop,setting,1.)])[0]}
    for k in STAGES:
        if k in errors:
            full[k] = invalid(errors[k])
            continue
        n = len(picks[k])
        if not n:
            full[k] = full['Matched'].copy()
            continue
        b = sleeve(stocks[k],127,127+length,setting,.04*n,np.full(n,1/n))
        result,_ = score([core(n),g,b])
        result.update(positions=int(np.count_nonzero(b.reviews[0]['shares'])),
                      cash=b.reviews[0]['cash'])
        full[k] = result
    return full


def window(data,companies,financials,prior,days):
    if len(days) not in (252,504) or prior[-1]>=days[0]:
        raise ValueError('Signal must precede execution')
    dates = prior.append(days)
    etfs = [market([data[s].loc[dates]],dates) for s in (INDEX,GOLD)]
    history,issues = signal_data(data,companies,prior)
    stocks,errors = {},{}
    decision = None
    if issues:
        errors = {k:'Signal unavailable' for k in STAGES}
    else:
        decision = decide(history,companies,financials)
        for k,names in decision['selected'].items():
            if names:
                try:
                    stocks[k] = stock_market(data,history,names,days)
                except ValueError as exc:
                    errors[k] = str(exc)
    picks = decision['selected'] if decision else {}
    return dict(signal=str(prior[-1].date()),entry=str(days[0].date()),end=str(days[-1].date()),
                issues=issues,decision=decision,errors=errors,
                runs=[simulate(etfs,stocks,picks,x,len(days),errors) for x in SETTINGS])


def calendar(data,year,end=None):
    end = end or (old.DATES[year][1] if year!='2025' else '2026-12-15')
    n = 252 if year=='2025' else 504
    def dates(s):
        return data[s].loc[:end].dropna().loc[lambda x:x.Volume>0].index
    reference = dates(INDEX).intersection(dates(GOLD))[-n-131:]
    if len(reference)!=n+131 or reference[130]<=pd.Timestamp(year+'-06-30'):
        raise ValueError('Unexpected formation window')
    for s in (INDEX,GOLD):
        clean(data[s].loc[reference],end)
    windows = dict(First=(reference[:131],reference[131:383]))
    if n==504:
        windows.update(Full=(reference[:131],reference[131:]),Second=(reference[252:383],reference[383:]))
    return windows


def subset(panels,horizon='First',unique=False):
    return {k:p['windows'][horizon] for k,p in panels.items() if horizon in p['windows']
            and not (unique and p['overlap'])}


def stats(windows,i,model='V72',benchmark='Matched'):
    rows = [x['runs'][i] for x in windows.values()]
    c = compare(rows,model,benchmark)
    gaps = [(a['net']-b['net'],b['dd']-a['dd']) for r in rows
            for a,b in [(r[model],r[benchmark])] if a['feasible'] and b['feasible']]
    c.update(net=float(np.median([x for x,_ in gaps])) if gaps else None,
             saved=float(np.median([y for _,y in gaps])) if gaps else None,
             positive=sum(r[model]['feasible'] and r[model]['net']>0 for r in rows),
             tied=sum(x==0 and y==0 for x,y in gaps))
    return c


def qualifies(panels):
    windows = subset(panels)
    if len(windows)!=12:
        return False
    for i in range(len(SETTINGS)):
        for benchmark in BENCH:
            c = stats(windows,i,benchmark=benchmark)
            if c['positive']!=12 or not c['passed']:
                return False
    return True


def verify_inputs():
    if hashes()!=json.loads(INPUTS.read_text())['files']:
        raise ValueError('Changed V7.2 inputs')
    return locked()


def additions():
    return dict(files={p.name:digest(p) for p in [RETRY,PLAN,INPUTS,ROOT/'desk/v72.py',v71.SEAL,
                ROOT/'desk/v71_history.py',ROOT/'desk/v58_data.py',ROOT/'desk/v59_data.py']},
                scope='Before scoring, retry only failed empty accounts from the same source. Show original snapshot separately. Flag three overlaps with V5 candidate text. Replay old V7.0 and V6.9 lists separately, using V7.1 corrections. No changes to selection or thresholds.')


def refreshed(original,retries):
    result = dict(original)
    for s in set(original)&set(retries):
        if original[s]['rows'] or not original[s]['issues'] or not retries[s]['rows']:
            raise ValueError('Only retry failed, empty reports')
        result[s] = retries[s]
    return result


def previous():
    v71.locked()
    result = {}
    for label,study in [('V7.0',v70_study),('V6.9',v69_study)]:
        result[label] = {}
        for k,data,members,end,accounts in study.cohorts():
            if label=='V7.0':
                data,_ = v71_history.recover(k,data,members,end)
            names = [r['symbol'] for r in members]
            periods = calendar(data,k[:4],end)
            windows = {h:window(data,names,accounts,*dates) for h,dates in periods.items()}
            result[label][k] = dict(names=names,overlap=[],windows=windows)
    return result


def compute():
    if json.loads(ADDENDUM.read_text())['sources']!=additions():
        raise ValueError('Supplementary sources changed')
    retries = json.loads(RETRY.read_text())['data']
    original = {}
    cohorts = verify_inputs()
    early,recent = funds()
    panels = {}
    for y,c in cohorts.items():
        data = load(prices(y))
        for s,n in c['aliases'].items():
            if s not in data and n in data:
                data[s] = data[n]
        data.update({s:(early if y=='2019' else recent)[s] for s in (INDEX,GOLD)})
        initial = json.loads(facts(y).read_text())
        financials = refreshed(initial,retries)
        calendars = calendar(data,y)
        for letter in 'AB':
            names = [m['symbol'] for m in c['members'] if m['basket']==letter]
            windows = {h:window(data,names,financials,*dates) for h,dates in calendars.items()}
            if 'Full' in windows and windows['First']['decision']!=windows['Full']['decision']:
                raise ValueError('Signal changed with horizon')
            original[y+' '+letter] = dict(names=names,overlap=sorted(set(names)&OLD_CANDIDATES),
                windows={h:window(data,names,initial,*dates) for h,dates in calendars.items()}
                    if set(names)&set(retries) else windows)
            panels[y+' '+letter] = dict(names=names,overlap=sorted(set(names)&OLD_CANDIDATES),windows=windows)
    return dict(panels=panels,met=qualifies(panels),paper_only=True,recovered=sorted(retries),original=original,earlier=previous())


def receipt():
    return {p.name:digest(p) for p in (ROOT/'desk/v72.py',INPUTS,OUT,PLAN,ADDENDUM,RETRY,v71.SEAL)}


def read():
    if receipt()!=json.loads(PIN.read_text()):
        raise ValueError('V7.2 study changed')
    verify_inputs()
    return json.loads(OUT.read_text())


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        verify_inputs()
        exclusive(ADDENDUM,dict(created=ist_now().isoformat(),sources=additions()))
    else:
        save(compute(),OUT,PIN,receipt,read,sys.argv[1])
