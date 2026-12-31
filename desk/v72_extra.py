"""Post-study recovery, never used to change primary counts."""
from functools import lru_cache
import sys
import json
import numpy as np
import pandas as pd
from desk import v72 as study
from desk.v71_history import RAW, COLS, SPECIAL, FIELDS, FIELDS71, official
from desk.v72 import (ROOT, DIR, INDEX, GOLD, PIN, RETRY, digest, funds, load, prices, facts,
                     refreshed, locked, calendar, window, save)
from desk.v71_history import DIR as MIRROR

EVIDENCE = DIR/'evidence'
OUT = ROOT/'reports/v72-extra.json'
SEAL = ROOT/'reports/v72-extra-receipt.json'
SYMBOLS = {'2021 B':['JSLHISAR','TCNSBRANDS'],'2022 B':['MANGCHEFER'],
           '2023 A':['CONFIPET'],'2023 B':['RBL']}
DIV = {'MANGCHEFER':{'2022-09-05':1.2,'2023-09-18':1.5},
       'RBL':{'2023-07-17':25.,'2024-07-15':30.}}


@lru_cache(None)
def exchange(day):
    f = pd.read_csv(EVIDENCE/f'{day:%Y%m%d}.zip',low_memory=False)
    if day>=pd.Timestamp('2024-07-01'):
        f = f[(f.Sgmt=='CM')&(f.Src=='NSE')&f.SctySrs.isin(['EQ','BE'])]
        if any(set(f[k])!={str(day.date())} for k in ('TradDt','BizDt')):
            raise ValueError('Invalid exchange date')
        return f.rename(columns=dict(zip(FIELDS+['PrvsClsgPric'],RAW+['PREVCLOSE']))).set_index('TckrSymb')
    if set(f.TIMESTAMP.str.strip().str.upper())!={day.strftime('%d-%b-%Y').upper()}:
        raise ValueError('Invalid archive date')
    return f[f.SERIES.isin(['EQ','BE'])].set_index('SYMBOL')


def quote(day,s,isin):
    row = exchange(day).loc[s]
    if not isinstance(row,pd.Series) or row.ISIN!=isin:
        raise ValueError('Invalid exchange identity for '+s)
    values = row[RAW+['PREVCLOSE']].to_numpy(float)
    if not np.isfinite(values).all() or min(values)<=0:
        raise ValueError('Bad exchange quote')
    return values


def bridge(f,isin):
    days = pd.to_datetime(['2024-01-12','2024-01-15','2024-01-16'])
    quotes = np.array([quote(day,'CONFIPET',isin) for day in days])
    if f.loc[days[1],'Volume']!=0 or not np.allclose(quotes[:-1,3],quotes[1:,-1],rtol=1e-7):
        raise ValueError('Invalid missing bar or prior close')
    ends = f.loc[days[[0,2]],COLS].to_numpy(float)
    raw = quotes[[0,2]]
    scale = ends[:,:4]/raw[:,:4]
    if not np.allclose(scale,scale[0,0],rtol=1e-5) or not np.array_equal(ends[:,4],raw[:,4]):
        raise ValueError('Conflicting volume or adjustment')
    g = f.copy()
    g.loc[days[1],COLS] = [*(quotes[1,:4]*np.median(scale)),quotes[1,4]]
    return g


def restore(s,isin,prior,days):
    months = pd.period_range(prior[0],days[-1],freq='M')
    f = pd.concat([pd.read_parquet(MIRROR/(str(m)+'.parquet'),filters=[('SYMBOL','==',s)])
                   for m in months]).set_index('DATE').sort_index().loc[prior[0]:days[-1]]
    f = f[f.SERIES.isin(['EQ','BE'])]
    if f.index.has_duplicates or len(prior.append(days).difference(f.index)) or set(f.ISIN.dropna())-{isin}:
        raise ValueError('Incomplete or ambiguous archive for '+s)
    raw = f[FIELDS71+['PREV_CLOSE']].astype(float).round(2)
    for t in {prior[0],prior[-1],days[-1],*map(pd.Timestamp,DIV.get(s,{}))}:
        if not np.allclose(quote(t,s,isin),raw.loc[t],atol=.001,rtol=0):
            raise ValueError('Unverified endpoint or event for '+s)
    for t in pd.to_datetime(SPECIAL):
        if prior[0]<t<days[-1] and t not in raw.index:
            raw.loc[t] = official(t,s,isin)
    raw = raw.sort_index()
    if not np.allclose(raw.CLOSE.values[:-1],raw.PREV_CLOSE.values[1:],atol=.001,rtol=0):
        raise ValueError('Broken previous close chain for '+s)
    g = raw.loc[f.index,FIELDS71].copy()
    g.columns = COLS
    for t,amount in DIV.get(s,{}).items():
        g.loc[g.index<pd.Timestamp(t),COLS[:4]] *= 1-amount/raw.loc[t,'PREV_CLOSE']
    return g


def compute():
    base = study.read()['panels']
    lists = locked()
    recent = funds()[1]
    extra = {}
    for k,names in SYMBOLS.items():
        y = k[:4]
        c = lists[y]
        data = load(prices(y))
        data.update({s:recent[s] for s in (INDEX,GOLD)})
        for s,n in c['aliases'].items():
            if s not in data and n in data:
                data[s] = data[n]
        prior,days = calendar(data,y)['First']
        for s in names:
            symbol = s+'.NS'
            code = next(m['isin'] for m in c['members'] if m['symbol']==symbol)
            if s=='CONFIPET':
                data[symbol] = bridge(data[symbol],code)
            else:
                if symbol in data:
                    raise ValueError('Do not overwrite provider data')
                data[symbol] = restore(s,code,prior,days)
        fs = refreshed(json.loads(facts(y).read_text()),json.loads(RETRY.read_text())['data'])
        new = window(data,base[k]['names'],fs,prior,days)
        orig = base[k]['windows']['First']
        if (orig['runs'][0]['V72']['feasible'] or orig['entry']!=new['entry']
            or (orig['decision'] and orig['decision']!=new['decision'])
            or any(a['Matched']!=b['Matched'] for a,b in zip(orig['runs'],new['runs'],strict=True))):
            raise ValueError('Original targets or benchmarks changed')
        extra[k] = new
    return dict(windows=extra,eligible=False)


def receipt():
    paths = [OUT,PIN,ROOT/'desk/v72_extra.py',ROOT/'desk/v71_history.py',*sorted(EVIDENCE.glob('*.zip')),
             *sorted(MIRROR.glob('*.parquet')),*[MIRROR/f'{d:%Y%m%d}.zip' for d in pd.to_datetime(SPECIAL)]]
    return {str(p.relative_to(ROOT)):digest(p) for p in paths}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('V7.2 archive checks changed')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    save(compute(),OUT,SEAL,receipt,read,sys.argv[1])
