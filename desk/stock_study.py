"""Replay registered scanner rules and two controls. Run with python -m desk.stock_study."""
import json
from types import SimpleNamespace
import numpy as np
import pandas as pd
from desk import stock_protocol as spec
from desk import stock_account as book
from desk.v52_data import frames, paired
from desk.model import Panel
from desk.v51 import Signals
from desk.v52 import FundCosts


def datasets():
    doc = spec.registered()
    seal = json.loads(spec.SEAL.read_text())
    latest = spec.DIR/'current.csv.gz'
    if (spec.digest(spec.PLAN)!=seal['plan'] or spec.digest(spec.DATA)!=seal['data']
            or spec.digest(latest)!=seal['current']):
        raise ValueError('Unrecognised stock study inputs.')
    raw = frames(spec.DATA)
    etf = raw.pop(spec.ETF)
    valid = {}
    for name, f in raw.items():
        if f.index.has_duplicates or not f.index.is_monotonic_increasing:
            raise ValueError('Bad dates')
        valid[name] = (np.isfinite(f).all(axis=1) & (f>0).all(axis=1) &
                       (f.Low<=f[['Open','Close']].min(axis=1)) &
                       (f.High>=f[['Open','Close']].max(axis=1)))
    ok = pd.DataFrame(valid).eq(True)
    ok = ok[ok.sum(axis=1)>=len(doc['candidates'])/2]
    used = set()
    for label,year in [('Fresh',2005),('Second',2007)]:
        test = ok.loc[str(year):]
        coverage = test.mean()
        names = []
        for threshold in [.995,.99,.98,.97]:
            eligible = [s for s in doc['candidates'] if s not in used and coverage.get(s,0)>=threshold]
            if len(eligible)>=32:
                names = eligible[:32]
                if test[names].all(axis=1).mean()<.97:
                    names = sorted(eligible,key=lambda s:-coverage[s])[:32]
                break
        if not names:
            if label=='Fresh':
                raise ValueError('Insufficient stock histories.')
            yield label,None,dict(unavailable=True,eligible=len(eligible))
            continue
        used.update(names)
        common = test[names].all(axis=1)
        if common.mean()<.97:
            raise ValueError('Too many gaps.')
        dates = test.index[common]
        p = Panel({s:raw[s].loc[dates] for s in names}, {s:doc['candidates'][s] for s in names})
        fund = etf.reindex(dates)
        market = SimpleNamespace(p=p, model=Signals(p), op=fund.Open.to_numpy(), close=fund.Close.to_numpy(),
                                 volume=fund.Volume.to_numpy(), gaps=np.diff(np.flatnonzero(common))>1)
        yield label,market,dict(names=names,omitted=test.index[~common].strftime('%Y-%m-%d').tolist(),
                                coverage=coverage.to_dict(),aligned=len(dates),threshold=threshold)
    m = paired(frames(latest))
    m.gaps = np.zeros(len(m.p.dates)-1,dtype=bool)
    yield 'Reused',m,dict(names=m.p.names,aligned=len(m.p.dates))


def metric(values, fees):
    values = np.array([book.CASH,*values])
    peaks = np.maximum.accumulate(values)
    k = int(np.argmax(1-values/peaks))
    return dict(net=float(values[-1]/book.CASH-1), drawdown=float(1-values[k]/peaks[k]),
                cost=float(fees), end=float(values[-1]))


def compare(result):
    strat = result['strategy']
    for key in ['basket','fund']:
        if key not in result:
            continue
        b = result[key]
        result[key]['beat'] = strat['net']>b['net']
        result[key]['safer'] = strat['drawdown']<b['drawdown']
        result[key]['joint'] = b['beat'] and b['safer'] and strat['net']>0
    result['pass'] = all(result.get(k,{}).get('joint',False) for k in ('basket','fund'))
    return result


def stress_passive(m, a, b, fund):
    # Re-size passive controls for a funded first purchase under double fees.
    cost = FundCosts(multiple=2) if fund else book.CFG.costs(2)
    opens = np.atleast_1d(m.op[a] if fund else m.p.o[a])
    c = m.close[a:b+1,None] if fund else m.p.c[a:b+1]
    q = np.array([int(book.CASH/len(opens)/(op+cost.cost(op))) for op in opens])
    debit = sum(cost.cost(x) for x in opens*q if x)
    cash = book.CASH-np.dot(opens,q)-debit
    if cash<-.00001:
        raise ValueError('Negative passive cash.')
    values = cash+c@q
    sale = sum(cost.cost(x,True) for x in c[-1]*q if x)
    values[-1] -= sale
    return metric(values,debit+sale)


def run(m, a, b, continuous=False):
    p = m.p
    if a<511 or b<a:
        raise ValueError('Insufficient prior data.')
    fund = bool(m.volume[a]>0 and m.volume[b]>0 and m.op[a]>0 and
                np.isfinite(m.close[a:b+1]).all() and min(m.close[a:b+1])>0)
    s = book.initial()
    curve = []
    for i in range(a,b+1):
        book.reserve(m,i-1,s,continuous)
        curve.append(book.step(m,i,s,i==b,fund,not m.gaps[i-1]))
    if s['holdings'] or abs(s['cash']-book.CASH-sum(h['pnl'] for h in s['fills']))>.0001:
        raise ValueError('Trade reconciliation failed.')
    base = {k:metric([x['values'][k] for x in curve],s['spent'][k]) for k in curve[0]['values']}
    if any(x['cash']<x['fees']['strategy'] for x in curve):
        raise ValueError('Stress charges exceed strategy cash.')
    stress = dict(strategy=metric([x['values']['strategy']-x['fees']['strategy'] for x in curve],
                                  2*s['spent']['strategy']),basket=stress_passive(m,a,b,False))
    if fund:
        stress['fund'] = stress_passive(m,a,b,True)
    summary = dict(start=curve[0]['date'],end=curve[-1]['date'],days=s['days'],
                   trades=len(s['fills']),profitable=sum(h['pnl']>0 for h in s['fills']),
                   expired=s['misses'],exposure=s['exposure']/s['days'],
                   gross=s['cash']+s['spent']['strategy']-book.CASH,
                   base=compare(base),stress=compare(stress))
    return summary,s['fills'],curve


def evaluate():
    output = dict(inputs=spec.digest(spec.SEAL),code={name:spec.digest(spec.ROOT/'desk'/name)
                  for name in ['stock_study.py','stock_account.py']},panels={})
    trades,curves = [],[]
    for label,m,info in datasets():
        print(label,info.get('eligible',info.get('aligned')),flush=True)
        output['panels'][label] = info
        if not m:
            continue
        first,last = {'Fresh':(2008,2012),'Second':(2010,2012),'Reused':(2020,2026)}[label]
        windows = [('Full',first,last)]+[(str(y),y,y) for y in range(first,last+1)]
        if label=='Fresh':
            windows.append(('ETF overlap',2009,2011))
        for mode in ['flat','continuous']:
            info[mode] = {}
            for key,start,end in windows:
                years = m.p.dates.year
                indices = np.flatnonzero((years>=start)&(years<=end))
                result,fills,curve = run(m,int(indices[0]),int(indices[-1]),mode=='continuous')
                info[mode][key] = result
                if key=='Full':
                    trades.extend(dict(panel=label,mode=mode,**f) for f in fills)
                    for r in curve:
                        curves.append(dict(panel=label,mode=mode,date=r['date'],invested=r['invested'],
                            **r['values'],**{k+'_fees':v for k,v in r['fees'].items()}))
                print(mode,key,result['trades'],[(k,round(v['net']*100,2),round(v['drawdown']*100,2))
                      for k,v in result['base'].items() if k!='pass'],flush=True)
    return output, pd.DataFrame(trades),pd.DataFrame(curves)


if __name__=='__main__':
    output,trades,curves = evaluate()
    for key,table in [('trades',trades),('daily',curves)]:
        file = spec.RESULT.with_name('stock-validation-'+key+'.csv')
        if file.exists():
            if file.read_bytes()!=table.to_csv(index=False,lineterminator='\n').encode():
                raise ValueError('Ledger mismatch.')
        else:
            with file.open('xb') as stream:
                stream.write(table.to_csv(index=False,lineterminator='\n').encode())
        output[key] = spec.digest(file)
    if spec.RESULT.exists():
        if json.loads(spec.RESULT.read_text())!=output:
            raise ValueError('Replay mismatch.')
        print('Reproduced.')
    else:
        spec.exclusive(spec.RESULT,output)
