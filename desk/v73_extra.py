"""Archive sensitivity. Never reclassify primary evidence or alter paper accounts."""
import json
import sys
from functools import lru_cache
import numpy as np
import pandas as pd
from desk import v73 as study
from desk.v73_plan import DIR, ROOT, PIN, digest, FOLDER
from desk.v71_history import DIR as MIRROR, COLS, RAW, FIELDS71, FIELDS
from desk.v67_study import save

EVIDENCE = DIR/'archive'
OUT = ROOT/'reports/v73-extra.json'
SEAL = ROOT/'reports/v73-extra-receipt.json'
MISSING = {'2019 A':['SORILINFRA','WABCOINDIA'], '2021 C':['UTTAMSTL'],
           '2024 B':['UDAICEMENT'],'2024 C':['AMIORG']}
BRIDGES = {'2022 A':('GEOJITFSL',1),'2022 C':('JCHAC',1),
           '2023 A':('BECTORFOOD',5),'2023 C':('SHAREINDIA',5)}
DIV = {'WABCOINDIA':{'2019-08-06':9.,'2020-03-26':10.},
       'AMIORG':{'2024-09-13':3.,'2025-09-18':1.5}}
SPLIT = pd.Timestamp('2025-04-25')
RENAME = pd.Timestamp('2025-06-02')


def daily(day):
    name = f'{day:%Y%m%d}.zip'
    return next(d/name for d in (EVIDENCE,FOLDER/'v72/evidence',MIRROR) if (d/name).exists())


def identity(s,isin,day):
    if s=='AMIORG' and day>=SPLIT:
        return ('ACUTAAS' if day>=RENAME else s),'INE00FF01025'
    return s,isin


@lru_cache(None)
def exchange(day):
    f = pd.read_csv(daily(day),low_memory=False)
    if day>=pd.Timestamp('2024-07-01'):
        f = f[(f.Sgmt=='CM')&(f.Src=='NSE')&f.SctySrs.isin(['EQ','BE'])]
        if any(set(f[k])!={str(day.date())} for k in ('TradDt','BizDt')):
            raise ValueError('Invalid exchange date')
        return f.rename(columns=dict(zip(FIELDS+['PrvsClsgPric'],RAW+['PREVCLOSE']))).set_index('TckrSymb')
    if set(f.TIMESTAMP.str.strip().str.upper())!={day.strftime('%d-%b-%Y').upper()}:
        raise ValueError('Invalid archive date')
    return f[f.SERIES.isin(['EQ','BE'])].set_index('SYMBOL')


def quote(day,s,isin):
    s,isin = identity(s,isin,day)
    row = exchange(day).loc[s]
    if not isinstance(row,pd.Series) or row.ISIN!=isin:
        raise ValueError('Invalid exchange identity for '+s)
    values = row[RAW+['PREVCLOSE']].to_numpy(float)
    if not np.isfinite(values).all() or min(values)<=0:
        raise ValueError('Bad exchange quote')
    return values



def bridge(f,s,isin,units):
    days = pd.to_datetime(['2022-10-21','2022-10-24','2022-10-25'] if units==1 else
                          ['2024-01-12','2024-01-15','2024-01-16'])
    q = np.array([quote(day,s,isin) for day in days])
    if f.loc[days[1],'Volume']!=0 or not np.allclose(q[:-1,3],q[1:,-1],rtol=1e-7):
        raise ValueError('Missing bar or previous close mismatch')
    ends = f.loc[days[[0,2]],COLS].to_numpy(float)
    scale = ends[:,:4]/q[[0,2],:4]
    if not np.allclose(scale,scale[0,0],rtol=1e-5) or not np.array_equal(ends[:,4],units*q[[0,2],4]):
        raise ValueError('Conflicting adjusted price or volume for '+s)
    g = f.copy()
    g.loc[days[1],COLS] = [*(q[1,:4]*np.median(scale)),units*q[1,4]]
    return g


def month(token):
    p = MIRROR/f'{token}.parquet'
    return p if p.exists() else EVIDENCE/p.name


def restore(s,isin,prior,days):
    # Securities absent from both orders only require signal data.
    end = days[-1] if s in ('WABCOINDIA','AMIORG') else prior[-1]
    names = [s,'ACUTAAS'] if s=='AMIORG' else [s]
    a = pd.concat([pd.read_parquet(month(m),filters=[('SYMBOL','in',names)])
                   for m in pd.period_range(prior[0],end,freq='M')])
    f = a[a.SERIES.isin(['EQ','BE'])].set_index('DATE').sort_index().loc[prior[0]:end]
    if f.index.has_duplicates or f.empty:
        raise ValueError('Ambiguous archive')
    for t,ticker,code in zip(f.index,f.SYMBOL,f.ISIN):
        expected,number = identity(s,isin,t)
        if ticker!=expected or (pd.notna(code) and code!=number):
            raise ValueError('Identity mismatch '+s)
    raw = f[FIELDS71+['PREV_CLOSE']].astype(float).round(2)
    extra = pd.to_datetime(['2019-10-27','2020-02-01','2024-05-18','2025-02-01'])
    for t in extra:
        if prior[0]<t<end and t not in raw.index:
            raw.loc[t] = quote(t,s,isin)
    raw = raw.sort_index()
    anchors = {prior[0],prior[-1],end,*map(pd.Timestamp,DIV.get(s,{}))}
    if s=='AMIORG':
        anchors.update([SPLIT,RENAME,pd.Timestamp('2025-04-24'),pd.Timestamp('2025-05-30')])
    for t in anchors:
        if not np.allclose(quote(t,s,isin),raw.loc[t],rtol=0,atol=.001):
            raise ValueError(f'Endpoint mismatch for {s} at {t}')
    if not np.allclose(raw.CLOSE.values[:-1],raw.PREV_CLOSE.values[1:],atol=.001,rtol=0):
        raise ValueError('Unexplained close break for '+s)
    if len(prior.difference(raw.index)) or (end==days[-1] and len(days.difference(raw.index))):
        raise ValueError('Missing reference date')
    g = raw[FIELDS71].copy()
    g.columns = COLS
    if s=='AMIORG':
        g.loc[g.index<SPLIT,COLS[:4]] /= 2
        g.loc[g.index<SPLIT,'Volume'] *= 2
    for t,payment in DIV.get(s,{}).items():
        g.loc[g.index<pd.Timestamp(t),COLS[:4]] *= 1-payment/raw.loc[t,'PREV_CLOSE']
    return g


def compute():
    base = study.read()['panels']
    fixes = {}
    for k,source,members,periods in study.inputs():
        if k not in MISSING and k not in BRIDGES:
            continue
        data = dict(source)
        ids = {m['symbol'][:-3]:m['isin'] for m in members}
        prior,days = periods['First']
        if k in BRIDGES:
            s,n = BRIDGES[k]
            data[s+'.NS'] = bridge(data[s+'.NS'],s,ids[s],n)
        for s in MISSING.get(k,[]):
            if s+'.NS' in data:
                raise ValueError('Do not overwrite listing')
            data[s+'.NS'] = restore(s,ids[s],prior,days)
        old = base[k]['windows']['First']
        x = study.window(data,base[k]['names'],prior,days)
        if old['dates']!=x['dates'] or old['selected'] and old['selected']!=x['selected']:
            raise ValueError('Original decision changed')
        for a,b in zip(old['runs'],x['runs'],strict=True):
            for name,r in a['full'].items():
                if r['feasible'] and (r!=b['full'][name] or a['curves'][name]!=b['curves'][name]):
                    raise ValueError('Previously feasible replay changed')
        fixes[k] = x
        print(k,ascii(x['issues'] or x['errors'] or 'verified'))
    return dict(windows=fixes,eligible=False)


def receipt():
    files = [PIN,OUT,ROOT/'desk/v73_extra.py',ROOT/'desk/v71_history.py',
        *sorted(EVIDENCE.glob('*.zip')),*sorted(EVIDENCE.glob('*.parquet')),
        *sorted(MIRROR.glob('*.parquet')),*[daily(pd.Timestamp(t)) for t in
        ['2021-03-09','2021-09-20','2024-01-12','2024-01-15','2024-01-16','2024-05-18']]]
    return {str(p.relative_to(ROOT)):digest(p) for p in files}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('Supplementary evidence changed')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    save(compute(),OUT,SEAL,receipt,read,sys.argv[1])
