"""Replay and compare the registered adaptive strategy without touching live accounts."""
import json
from types import SimpleNamespace
import pandas as pd
import numpy as np
from desk import adaptive_invested as adaptive, adaptive_inputs as src
from desk import core_audit as audit, core_study as old, core_stock as base
from desk.v52_data import frames
from desk.model import Panel
from desk.v51 import Signals

CONTROLS=base.MODES[1:]


def check():
    doc=src.locked()
    rec=json.loads(src.INPUTS.read_bytes())
    if rec['plan']!=src.digest(src.PLAN) or any(
        src.digest(src.DIR/(name+'.csv.gz'))!=pin for name,pin in rec['data'].items()):
        raise ValueError('Adaptive price files or protocol changed.')
    return doc


def panel(doc,key):
    start=pd.Timestamp(key+'-07-01')
    end=src.END[key]
    basket=doc['groups'][key]
    frameset=frames(src.DIR/(key+'.csv.gz'))
    if any(n not in basket or doc['first'].get(n,'9999')<=str(end)+'-12-31' for n in frameset):
        raise ValueError('Stock input overlap.')
    stocks={n:old.cleaned(f) for n,f in frameset.items()}
    count=pd.concat([f.Volume for f in stocks.values()],axis=1,sort=True).count(axis=1)
    dates=count.index[count>=len(stocks)/2]
    active=dates[dates>=start]
    if active[-1].year!=end or active[-1].month!=12 or active[0].month!=7:
        raise ValueError('Unexpected market coverage.')
    anchor=dates[dates<start][-1]
    info=dict(start=str(start.date()),end=end,calendar=len(active),missing=sorted(set(basket)-set(stocks)),quality={})
    funds=frames(src.DIR/'Funds.csv.gz')
    funds.update({k:v for k,v in frames(src.old.DIR/'Funds.csv.gz').items() if k in src.FALLBACK})
    fund=None
    for n in doc['funds']:
        if n not in funds:
            continue
        f=old.cleaned(funds[n]).loc[:active[-1]]
        scored=f.loc[f.index.intersection(active)]
        prior=f.loc[:anchor]
        if len(prior)<200 or anchor not in prior.index or len(scored)<2:
            continue
        capacity=float(prior.Volume.tail(20).median()*.01*prior.Close.iloc[-1])
        jump=float(scored.Close.pct_change().abs().max())
        share=len(scored)/len(active)
        info['quality'][n]=dict(share=share,capacity=capacity,jump=jump)
        if share>=.98 and jump<=.25 and capacity>=10000:
            info.update(fund=n,previous_fund=n in src.FALLBACK)
            fund=f
            break
    if fund is None:
        return None,dict(info,reason='Insufficient ETF coverage or volume.')
    missing={}
    for n in basket:
        if n not in stocks:
            continue
        f=stocks[n]
        gaps=dates.difference(f.index)
        if len(gaps)<=.03*len(dates) and f.loc[start:].Close.pct_change().abs().max()<=.40:
            missing[n]=gaps
    info['eligible']=len(missing)
    if len(missing)<32:
        return None,dict(info,reason='Insufficient stock coverage.')
    gap=set(active.difference(fund.index))
    selected={}
    while len(selected)<32:
        n=min(missing,key=lambda name:len(set(missing[name])-gap))
        selected[n]=basket[n]
        gap.update(missing.pop(n))
    aligned=dates.difference(pd.DatetimeIndex(list(gap)))
    scored=aligned[aligned>=start]
    info.update(names=selected,sessions=len(scored),omitted=active.difference(scored).strftime('%Y-%m-%d').tolist())
    if len(scored)<.97*len(active):
        return None,dict(info,reason='Incomplete common dates.')
    p=Panel({n:stocks[n].loc[aligned] for n in selected},selected)
    f=fund.reindex(aligned)
    ma=fund.Close.rolling(200).mean().reindex(aligned).to_numpy()
    liq=fund.Volume.rolling(20).median().reindex(aligned).to_numpy()
    a=aligned.get_loc(scored[0])
    if a<511 or not np.isfinite([ma[a-1:],liq[a-1:],f.Close.to_numpy()[a-1:]]).all():
        return None,dict(info,reason='Incomplete warmup.')
    # Rolling peak comes from the 126 actual verified fund closes, including warmup.
    gaps=np.diff(dates.get_indexer(aligned))>1
    m=SimpleNamespace(p=p,model=Signals(p),ma=ma,liq=liq,op=f.Open.to_numpy(),close=f.Close.to_numpy(),gaps=gaps)
    return m,info


def comparison(books):
    h=books['Adaptive']
    return {n:dict(beat=h['net']>books[n]['net'],safer=h['drawdown']<books[n]['drawdown'],
             joint=h['net']>max(0,books[n]['net']) and h['drawdown']<books[n]['drawdown']) for n in CONTROLS}


def window(m,a,b,cost,full):
    books={}
    books['Adaptive'],trades,curve=adaptive.simulate(m,a,b,cost)
    books['Cash invested only']=adaptive.simulate(m,a,b,cost,legacy_switch=True)[0]
    books['Previous hybrid']=base.run(m,a,b,'Hybrid',cost)[0]
    for n in CONTROLS:
        books[n]=audit.staged(m,a,b,n,cost)
    goals=comparison(books)
    return dict(books=books,goals=goals,passed=all(x['joint'] for x in goals.values())),trades if full else [],curve if full else []


def evaluate():
    doc=check()
    prev=old.check()
    result=dict(plan=src.digest(src.PLAN),inputs=src.digest(src.INPUTS),engine=src.digest(src.ROOT/'desk/adaptive_study.py'),
                fresh={},replay={},passed=True)
    trades,days=[],[]
    for kind,rosters in [('fresh',src.END),('replay',src.old.GROUPS)]:
        for key in rosters:
            m,info=panel(doc,key) if kind=='fresh' else old.panel(prev,key)
            result[kind][key]=info
            if m is None:
                print(kind,key,info['reason'])
                if kind=='fresh':
                    result['passed']=False
                continue
            start=pd.Timestamp(info['start']) if kind=='fresh' else pd.Timestamp(str(info['start'])+'-01-01')
            dates=m.p.dates
            info['windows']={}
            for year in ['Full',*range(start.year,info['end']+1)]:
                loc=np.flatnonzero((dates>=start)&((dates.year==year) if year!='Full' else True))
                a,b=int(loc[0]),int(loc[-1])
                partial=year==start.year and start.month!=1
                name=str(year)+(' H2' if partial else '')
                record=dict(first=str(dates[a].date()),last=str(dates[b].date()),sessions=len(loc),partial=partial)
                info['windows'][name]=record
                if m.gaps[a-1]:
                    record['reason']='Unverified first open'
                    if kind=='fresh' and not partial:
                        result['passed']=False
                    continue
                for method,panel_m in [('Staged',m),('Uncapped',audit.unrestricted(m))]:
                    record[method]={}
                    for cost in [1,2]:
                        r,ledger,curve=window(panel_m,a,b,cost,year=='Full')
                        record[method][str(cost)]=r
                        if kind=='fresh' and not partial and not r['passed']:
                            result['passed']=False
                        header=dict(sample=kind,group=key,method=method,cost=cost)
                        trades.extend(dict(header,**x) for x in ledger)
                        days.extend(dict(header,**x) for x in curve)
                summary=record['Staged']['1']['books']
                if kind=='fresh' or year=='Full':
                    print(kind,key,name,[(round(x['net']*100,2),round(x['drawdown']*100,2))
                          for x in summary.values()],flush=True)
    return result,trades,days


def main():
    result,trades,days=evaluate()
    for key,rows in [('trades',trades),('daily',days)]:
        path=src.OUTPUT.with_name('adaptive-'+key+'.csv')
        body=pd.DataFrame(rows).to_csv(index=False,lineterminator='\n').encode()
        if path.exists():
            if path.read_bytes()!=body:
                raise ValueError('Replay changed '+key)
        else:
            with path.open('xb') as f:
                f.write(body)
        result[key]=src.digest(path)
    if src.OUTPUT.exists():
        if json.loads(src.OUTPUT.read_bytes())!=result:
            raise ValueError('Results differ from the saved report.')
        print('Reproduced.')
    else:
        src.exclusive(src.OUTPUT,result)
    print('Passed',result['passed'])


if __name__=='__main__':
    main()
