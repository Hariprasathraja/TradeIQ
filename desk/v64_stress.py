"""Supplementary stress replay for the complete 2016 D roster after NSE checks."""
import json
import numpy as np
import pandas as pd

from desk.v64_audit import raw,DIR,ROOT,SEAL,EXTRA,read_results,exclusive,digest
from desk.v64_study import INDEX,GOLD,CYCLES,SETTINGS,COLUMNS,EXCHANGE,corrected
from desk.v54_extension import bounds
from desk.v64 import Trial

OUT = ROOT/'reports/v64-stress.json'
KEY = '2016 D'


def check_prices(f,ticker,end,ref,log):
    data = f.dropna().loc[lambda x:x.Volume>0]
    data = data.loc[data.index.intersection(ref)]
    if (len(data)<.98*len(ref) or str(data.index[-1].date())!=end or
            data.index.has_duplicates or not data.index.is_monotonic_increasing or
            (data.index.diff().days>7).any() or not np.isfinite(data.values).all()
            or data.values.min()<=0):
        raise ValueError('Coverage or price checks failed.')
    previous = data.Close.shift()
    moves = (data.Close.pct_change().abs()>.30)|((data.Open/previous-1).abs()>.40)
    for day,x in data.loc[moves].iterrows():
        month = day.strftime('%b').upper()
        url = f'https://archives.nseindia.com/content/historical/EQUITIES/{day.year}/{month}/cm{day.day:02}{month}{day.year}bhav.csv.zip'
        path = DIR/url.split('/')[-1]
        archive = pd.read_csv(path,compression='zip')
        match = archive[(archive.SYMBOL==ticker[:-3]) & (archive.SERIES=='EQ')]
        if len(match)!=1 or str(match.iloc[0].TIMESTAMP).strip().upper()!=day.strftime('%d-%b-%Y').upper():
            raise ValueError('Wrong exchange session or symbol.')
        official = match.iloc[0]
        for field in ('Open','Close'):
            if not np.isclose(x[field]/previous.loc[day],official[field.upper()]/official.PREVCLOSE,
                              rtol=1e-6,atol=1e-8):
                raise ValueError('Unverified price jump for '+ticker)
        log[(ticker,str(day.date()))] = dict(symbol=ticker,date=str(day.date()),url=url,
            source=digest(path),change=float(x.Close/previous.loc[day]-1))
    return bounds(data)[0]


def compute():
    data = read_results()
    if raw.hashes()!=json.loads(raw.MANIFEST.read_text())['hashes']:
        raise ValueError('Study data changed.')
    from desk.v64_audit import MANIFEST
    if digest(EXTRA)!=json.loads(MANIFEST.read_text())['prices']:
        raise ValueError('Additional price file changed.')
    original = data['panels'][KEY]
    if set(original['missing'])!={'YESBANK.NS','IBULHSGFIN.NS'}:
        raise ValueError('Unexpected stress basket.')
    names = [x['symbol'] for x in original['members']]
    _,end,source = CYCLES['2016']
    prices = raw.load(raw.path('2016'))
    extra = raw.load(EXTRA)
    for s in names:
        if s not in prices:
            prices[s] = extra[data['audit']['2016']['aliases'][s]].loc[:end]
    funds,_ = corrected(raw.load(source),pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date']))
    prices.update({k:funds[k] for k in (INDEX,GOLD)})
    n = 253+5*252
    ref = prices[INDEX].loc[:end].dropna().loc[lambda x:x.Volume>0].tail(int(np.ceil(n/.97))).index
    log = {}
    frames = {s:check_prices(prices[s],s,end,ref,log) for s in (INDEX,GOLD,*names)}
    common = ref
    for f in frames.values():
        common = common.intersection(f.index)
    if len(common)<max(n,.97*len(ref)):
        raise ValueError('Insufficient common sessions.')
    t = Trial({s:check_prices(f,s,end,common[-n:],log) for s,f in frames.items()},INDEX,GOLD,names)
    runs = [t.evaluate(setting) for setting in SETTINGS]
    return dict(key=KEY,symbols=names,dates=t.m.dates,runs=runs,events=list(log.values()),
                receipt=digest(SEAL),code=digest(__file__),eligible=False)


def read():
    x = json.loads(OUT.read_text())
    if x['code']!=digest(__file__) or x['receipt']!=digest(SEAL):
        raise ValueError('Stress replay changed.')
    return x


if __name__=='__main__':
    from desk.v64_audit import encode
    result = compute()
    if OUT.exists():
        if result!=read():
            raise ValueError('Stress replay differs.')
    else:
        exclusive(OUT,json.loads(json.dumps(result,default=encode,allow_nan=False)))
    print('Verified',len(result['events']),'price moves')
    for k,v in result['runs'][0]['full'].items():
        print(k,v['net'],v['dd'],v['fees'],v['fills'])
