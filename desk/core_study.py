"""Offline comparison on the immutable hybrid input archive."""
import json
from types import SimpleNamespace
import numpy as np
import pandas as pd
from desk import core_inputs as data,core_stock as engine
from desk.v52_data import frames
from desk.model import Panel
from desk.v51 import Signals


def cleaned(f):
    if not f.index.is_monotonic_increasing or f.index.has_duplicates:
        raise ValueError('Unexpected timestamps.')
    valid = (np.isfinite(f).all(axis=1)&(f>0).all(axis=1)&
             (f.Low<=f[['Open','Close']].min(axis=1))&(f.High>=f[['Open','Close']].max(axis=1)))
    return f[valid]


def check():
    doc=data.locked()
    receipt=json.loads(data.INPUTS.read_bytes())
    if receipt['plan']!=data.digest(data.PLAN) or any(data.digest(data.DIR/(k+'.csv.gz'))!=v
            for k,v in receipt['hashes'].items()):
        raise ValueError('Source archive changed.')
    return doc


def panel(doc,label):
    names=doc['groups'][label]
    _,start,end=data.GROUPS[label]
    raw=frames(data.DIR/(label+'.csv.gz'))
    funds=frames(data.DIR/'Funds.csv.gz')
    if any(doc['earliest'].get(n,'9999')<=str(end)+'-12-31' for n in raw) or not set(raw)<=set(names):
        raise ValueError('Prior stock data overlap.')
    valid={s:cleaned(f) for s,f in raw.items()}
    calendar=pd.concat([f.Volume for f in valid.values()],axis=1).count(axis=1).sort_index()
    dates=calendar.index[calendar>=len(raw)/2]
    if dates[-1].year!=end or dates[0].year!=start-3:
        raise ValueError('Unexpected panel range.')
    scoring=dates[dates.year>=start]
    info=dict(start=start,end=end,missing=sorted(set(names)-set(raw)),calendar=len(scoring),fund_quality={})
    fund=None
    for name in data.FUNDS:
        if name not in funds:
            continue
        f=cleaned(funds[name]).loc[:dates[-1]]
        active=f.reindex(scoring).dropna()
        share=len(active)/len(scoring)
        prior=len(f[f.index.year<start])
        jump=float(active.Close.pct_change().abs().max()) if len(active)>1 else 1.
        info['fund_quality'][name]=[share,prior,jump]
        if share>=.97 and prior>=200 and jump<=.25:
            fund=f
            info['fund']=name
            break
    if fund is None:
        return None,dict(info,reason='No eligible ETF history.')
    eligible={}
    for s in names:
        if s not in valid:
            continue
        f=valid[s]
        if (len(dates.intersection(f.index))/len(dates)>=.97
                and f.loc[str(start):].Close.pct_change().abs().max()<=.4):
            eligible[s]=dates.difference(f.index)
    info['eligible']=len(eligible)
    if len(eligible)<32:
        return None,dict(info,reason='Fewer than 32 complete stocks.')
    # Remove only invalid stock dates and fund dates needed for the prior signal and scored trades.
    gap=set(scoring.difference(fund.index))
    basket={}
    for _ in range(32):
        n=min(eligible,key=lambda key:len(set(eligible[key])-gap))
        gap.update(eligible.pop(n))
        basket[n]=names[n]
    aligned=dates.difference(pd.DatetimeIndex(list(gap)))
    scored=aligned[aligned.year>=start]
    info.update(basket=basket,omitted=scoring.difference(scored).strftime('%Y-%m-%d').tolist(),sessions=len(scored))
    if len(scored)<.97*len(scoring):
        return None,dict(info,reason='Less than 97% aligned coverage.')
    p=Panel({n:valid[n].loc[aligned] for n in basket},basket)
    f=fund.reindex(aligned)
    ma=fund.Close.rolling(200).mean().reindex(aligned).to_numpy()
    liq=fund.Volume.rolling(20).median().reindex(aligned).to_numpy()
    a=aligned.get_loc(scored[0])
    if not np.isfinite([ma[a-1:],liq[a-1:],f.Close.to_numpy()[a-1:]]).all():
        return None,dict(info,reason='No verified fund warmup.')
    gaps=np.diff(dates.get_indexer(aligned))>1
    return SimpleNamespace(p=p,model=Signals(p),ma=ma,liq=liq,op=f.Open.to_numpy(),
            close=f.Close.to_numpy(),gaps=gaps),info


def comparison(runs):
    h=runs['Hybrid']
    return {k:dict(beat=h['net']>v['net'],smaller=h['drawdown']<v['drawdown'],
                    joint=h['net']>max(0,v['net']) and h['drawdown']<v['drawdown'])
            for k,v in runs.items() if k!='Hybrid'}


def evaluate():
    doc=check()
    out=dict(plan=data.digest(data.PLAN),sources=data.digest(data.INPUTS),
             evaluator=data.digest(data.ROOT/'desk/core_study.py'),panels={},passed=True)
    ledger,curves=[],[]
    for label in data.GROUPS:
        m,d=panel(doc,label)
        out['panels'][label]=d
        if m is None:
            out['passed']=False
            print(label,d['reason'],d.get('eligible'),d.get('sessions'))
            continue
        print(label,d['fund'],d['sessions'],d['eligible'],flush=True)
        dates=m.p.dates
        windows=[('Full',d['start'],d['end'])]+[(str(y),y,y) for y in range(d['start'],d['end']+1)]
        d['windows']={}
        for key,lo,hi in windows:
            ix=np.flatnonzero((dates.year>=lo)&(dates.year<=hi))
            a,b=int(ix[0]),int(ix[-1])
            result=dict(first=str(dates[a].date()),last=str(dates[b].date()),sessions=len(ix))
            d['windows'][key]=result
            if m.gaps[a-1]:
                result['reason']='Missing prior session'
                out['passed']=False
                continue
            for scale in [1,2]:
                runs={}
                for mode in engine.MODES:
                    r,trades,curve=engine.run(m,a,b,mode,scale)
                    runs[mode]=r
                    if key=='Full':
                        header=dict(panel=label,mode=mode,cost=scale)
                        ledger.extend(dict(header,**row) for row in trades)
                        curves.extend(dict(header,**row) for row in curve)
                goals=comparison(runs)
                passed=all(x['joint'] for x in goals.values()) and runs['Hybrid']['buys']>0
                result[str(scale)]=dict(books=runs,goals=goals,passed=passed)
                if not passed:
                    out['passed']=False
                if scale==1 or key=='Full':
                    print(key,scale,[(round(v['net']*100,2),round(v['drawdown']*100,2)) for v in runs.values()],
                          runs['Hybrid']['buys'],flush=True)
    return out,ledger,curves


def main():
    out,ledger,curves=evaluate()
    for name,rows in [('trades',ledger),('daily',curves)]:
        file=data.OUTPUT.with_name('core-stock-'+name+'.csv')
        blob=pd.DataFrame(rows).to_csv(index=False,lineterminator='\n').encode()
        if file.exists():
            if file.read_bytes()!=blob:
                raise ValueError('Ledger changed.')
        else:
            with file.open('xb') as stream:
                stream.write(blob)
        out[name]=data.digest(file)
    if data.OUTPUT.exists():
        if json.loads(data.OUTPUT.read_bytes())!=out:
            raise ValueError('Results changed.')
        print('Reproduced.')
    else:
        data.exclusive(data.OUTPUT,out)
    print('Passed:',out['passed'])


if __name__=='__main__':
    main()
