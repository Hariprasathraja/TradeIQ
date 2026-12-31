"""Separate verified split and rename diagnostics. Never alter primary counts."""
import json
import sys
import numpy as np
import pandas as pd
from desk.v70_plan import DIR,ROOT,digest,SEAL
from desk.v70_study import cohorts,align,replay,save,read,INDEX
from desk.v67_feed import parse,FIELDS
from desk.v68_history import COLS,RAW

EVENTS = DIR/'events'
OUT = ROOT/'reports/v70-extra.json'
PIN = ROOT/'reports/v70-extra-receipt.json'


def exchange(day,s,isin):
    p = EVENTS/(day.strftime('%Y%m%d')+'.zip')
    if day<pd.Timestamp('2024-07-01'):
        f = pd.read_csv(p)
        a = f[(f.SYMBOL==s)&(f.SERIES=='EQ')]
        if len(a)!=1 or a.iloc[0].TIMESTAMP.strip().upper()!=day.strftime('%d-%b-%Y').upper():
            raise ValueError('Wrong session.')
        row = a.iloc[0]
        values,prev = row[RAW].to_numpy(float),row.PREVCLOSE
    else:
        row = parse(p.read_bytes(),day).loc[s]
        if not isinstance(row,pd.Series):
            raise ValueError('Duplicate symbol.')
        values,prev = row[FIELDS].to_numpy(float),row.PrvsClsgPric
    if row.ISIN!=isin or not np.isfinite(values).all() or min(values)<=0:
        raise ValueError('Invalid exchange record.')
    return values,prev


def split(f):
    g = f.copy()
    g.loc['2024-01-01':,COLS[:4]] *= 5
    g.loc['2024-01-01':,'Volume'] /= 5
    for days in [('2023-12-28','2023-12-29','2024-01-01','2024-01-02'),('2024-10-03','2024-10-04')]:
        factors = []
        last = None
        for token in days:
            ratio = 5 if token>='2024-10-04' else 1
            bar,prev = exchange(pd.Timestamp(token),'GPIL','INE177H01039' if ratio==5 else 'INE177H01021')
            if last is not None and not np.isclose(last,prev,rtol=1e-6):
                raise ValueError('Broken price history.')
            last = bar[3]
            factors.extend(g.loc[token,COLS[:4]].values/(bar[:4]*ratio))
            if g.loc[token,'Volume']*ratio!=bar[-1]:
                raise ValueError('Unexpected GPIL units.')
        if not np.allclose(factors,factors[0],rtol=1e-5):
            raise ValueError('Split scale mismatch.')
    return g


def rename(f,ref):
    days = ref.loc['2024-12-02':'2025-01-20'].dropna().loc[lambda x:x.Volume>0].index
    if len(days)!=35:
        raise ValueError('IIFL calendar changed.')
    factors,rows = [],{}
    last = None
    for day in days:
        s = 'IIFLSEC' if day==days[0] else 'IIFLCAPS'
        bar,prev = exchange(day,s,'INE489L01022')
        if last is not None and not np.isclose(last,prev,rtol=1e-6):
            raise ValueError('Broken IIFL close chain on '+str(day.date()))
        last = bar[3]
        if day in (days[0],days[-1]):
            factors.extend(f.loc[day,COLS[:4]].values/bar[:4])
            if f.loc[day,'Volume']!=bar[-1]:
                raise ValueError('Endpoint volume mismatch.')
        elif day in f.index and f.loc[day,'Volume']!=0:
            raise ValueError('Never overwrite a traded bar.')
        else:
            rows[day] = bar
    if not np.allclose(factors,factors[0],rtol=1e-5):
        raise ValueError('Incompatible adjusted endpoints.')
    g = f.copy()
    for day,bar in rows.items():
        g.loc[day,COLS] = [*(bar[:4]*np.median(factors)),bar[-1]]
    return g.sort_index()


def compute():
    read()
    panels = {}
    for k,d,m,end,facts in cohorts():
        if k not in ('2023 B','2024 A'):
            continue
        data = dict(d)
        if k=='2023 B':
            data['GPIL.NS'] = split(d['GPIL.NS'])
        else:
            data['IIFLSEC.NS'] = rename(d['IIFLSEC.NS'],d[INDEX])
        t,p = align(data,m,end)
        if not t:
            raise ValueError(str(p['issues']))
        panels[k] = dict(**p,**replay(t,facts,k[:4]))
    return dict(panels=panels,eligible=False)


def receipt():
    paths = [OUT,SEAL,ROOT/'desk/v70_extra.py',ROOT/'desk/v67_feed.py',
             ROOT/'desk/v68_history.py',*sorted(EVENTS.glob('*.zip'))]
    return {p.name:digest(p) for p in paths}


def verified():
    if receipt()!=json.loads(PIN.read_text()):
        raise ValueError('Archive evidence changed.')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    save(compute(),OUT,PIN,receipt,verified,sys.argv[1])
