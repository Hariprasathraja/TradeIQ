"""Recover absent stock histories for a separate diagnostic. No writes to V7.0."""
from functools import lru_cache
import numpy as np
import pandas as pd
from desk.v70_plan import DIR as OLD
from desk.v67_feed import parse, FIELDS
from desk.v68_history import COLS, RAW
from desk.v70_extra import split, rename
from desk.v70_study import INDEX

DIR = OLD.parent/'v71'
NAMES = {'2017 A':['PHILIPCARB','JPINFRATEC','KWALITY'],
         '2021 A':['CIGNITITEC'],'2021 B':['BURGERKING'],'2022 A':['ISEC']}
# Ex-dates and cash per share in the units trading on that day. Sources in reports/v71.md.
DIV = {'PHILIPCARB':{'2017-03-09':6.,'2017-11-07':6.,'2018-07-18':1.2,'2019-01-28':3.5},
       'KWALITY':{'2017-09-21':.1},
       'CIGNITITEC':{'2021-05-27':2.5,'2022-06-16':2.5,'2023-06-09':5.5},
       'ISEC':{'2022-08-18':12.75,'2022-10-31':9.75,'2023-08-22':9.25,
               '2023-10-27':12.,'2024-04-26':17.}}
SPECIAL = ('2023-11-12','2024-01-20','2024-03-02','2024-05-18')
PCBL = '2018-04-19'
RENAME = '2022-02-17'
FIELDS71 = ['OPEN','HIGH','LOW','CLOSE','VOLUME']


def identity(s,isin,day):
    if s=='PHILIPCARB' and day>pd.Timestamp(PCBL):
        return s,'INE602A01023'
    if s=='BURGERKING' and day>=pd.Timestamp(RENAME):
        return 'RBA',isin
    return s,isin


@lru_cache(None)
def daily(day):
    p = DIR/f'{day:%Y%m%d}.zip'
    if day>=pd.Timestamp('2024-07-01'):
        df = parse(p.read_bytes(),day)
        return df.rename(columns=dict(zip(FIELDS+['PrvsClsgPric'],RAW+['PREVCLOSE'])))
    df = pd.read_csv(p)
    if set(df.TIMESTAMP.str.strip().str.upper())!={day.strftime('%d-%b-%Y').upper()}:
        raise ValueError('Wrong archive date')
    return df[df.SERIES.isin(['EQ','BE'])].set_index('SYMBOL')


def official(day,s,isin):
    symbol,code = identity(s,isin,day)
    row = daily(day).loc[symbol]
    if not isinstance(row,pd.Series) or row.ISIN!=code:
        raise ValueError('Official identity mismatch for '+s)
    return row[RAW+['PREVCLOSE']].to_numpy(float)


def validate(f,s,isin):
    if f.empty or f.index.has_duplicates or not f.index.is_monotonic_increasing:
        raise ValueError('Invalid archive dates')
    for day,ticker,code in zip(f.index,f.SYMBOL,f.ISIN):
        expected,security = identity(s,isin,day)
        if ticker!=expected or (pd.notna(code) and code!=security):
            raise ValueError('Ticker or security mismatch for '+s)
    g = f[FIELDS71+['PREV_CLOSE']].astype(float).round(2)
    if not np.isfinite(g.values).all() or g.values.min()<=0:
        raise ValueError('Invalid quote for '+s)
    anchors = {f.index[0],f.index[-1],*map(pd.Timestamp,DIV.get(s,{}))}
    if s=='PHILIPCARB':
        anchors.update(pd.to_datetime(['2018-04-18',PCBL,'2018-04-20']))
    if s=='BURGERKING':
        anchors.update(pd.to_datetime(['2022-02-16',RENAME]))
    for day in sorted(anchors):
        if not np.allclose(official(day,s,isin),g.loc[day],rtol=0,atol=.001):
            raise ValueError(f'Official price or volume mismatch on {day} for {s}')
    # The monthly mirror omits four special sessions. Verify the intervening
    # closing prices without adding dates absent from the common ETF calendar.
    if s=='ISEC':
        for day in pd.to_datetime(SPECIAL):
            bar = official(day,s,isin)
            if day in g.index or not np.isclose(g.loc[g.index<day].CLOSE.iloc[-1],bar[-1],rtol=0,atol=.001):
                raise ValueError('Invalid intervening session')
            g.loc[day] = bar
            g = g.sort_index()
    if not np.allclose(g.CLOSE.values[:-1],g.PREV_CLOSE.values[1:],atol=.001,rtol=0):
        raise ValueError('Unexplained close break for '+s)
    return g.loc[f.index]


def adjusted(raw,s):
    g = raw[FIELDS71].copy().astype(float)
    g.columns = COLS
    if s=='PHILIPCARB':
        before = g.index<pd.Timestamp(PCBL)
        g.loc[before,COLS[:4]] /= 5
        g.loc[before,'Volume'] *= 5
    for day,amount in DIV.get(s,{}).items():
        ratio = 1-amount/raw.loc[day,'PREV_CLOSE']
        if not 0<ratio<1:
            raise ValueError('Dividend exceeds prior price')
        g.loc[g.index<pd.Timestamp(day),COLS[:4]] *= ratio
    return g


@lru_cache(None)
def archive():
    names = [s for group in NAMES.values() for s in group]+['RBA']
    return pd.concat([pd.read_parquet(p,filters=[('SYMBOL','in',names)])
                      for p in sorted(DIR.glob('*.parquet'))]).set_index('DATE').sort_index()


def recover(k,data,members,end):
    d = dict(data)
    if k=='2023 B':
        d['GPIL.NS'] = split(d['GPIL.NS'])
    if k=='2024 A':
        d['IIFLSEC.NS'] = rename(d['IIFLSEC.NS'],d[INDEX])
    codes = {r['symbol'][:-3]:r['isin'] for r in members}
    log = {}
    for s in NAMES.get(k,[]):
        ref = d[INDEX].loc[:end].dropna().loc[lambda f:f.Volume>0].tail(651).index
        a = archive().loc[ref[0]:end]
        f = a[a.SYMBOL.isin([s,'RBA'] if s=='BURGERKING' else [s]) & a.SERIES.isin(['EQ','BE'])]
        if s+'.NS' in d or len(ref)!=651 or len(ref.difference(f.index)):
            raise ValueError('Expected an absent series with complete replacement coverage')
        raw = validate(f,s,codes[s])
        d[s+'.NS'] = adjusted(raw,s)
        log[s] = dict(rows=len(f),nonEQ=int((f.SERIES!='EQ').sum()),missingID=int(f.ISIN.isna().sum()))
    return d,log
