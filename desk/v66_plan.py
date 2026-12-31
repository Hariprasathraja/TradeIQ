"""Lock a new comparison before requesting subsequent stock prices."""
import json
import sys
import pandas as pd
from desk import v64_audit as audit
from desk.v64_study import (ROOT,FOLDER,SETTINGS,COLUMNS,INDEX,GOLD,CYCLES,EXCHANGE,
                            digest,ist_now,exclusive)
from desk.v66 import REQUIRED

DIR = FOLDER/'v66'
PLAN,LISTS,MANIFEST,OUT,SEAL = [ROOT/'reports'/f'v66-{s}.json' for s in
                              ('plan','lists','inputs','results','receipt')]
DATES = {'2013':('30JAN 26JUN 27JUN 28JUN','2015-10-30'),
         '2016':('28JAN 28JUN 29JUN 30JUN','2018-09-28'),
         '2019':('30JAN 26JUN 27JUN 28JUN','2021-09-30'),
         '2022':('28JAN 28JUN 29JUN 30JUN','2024-09-30'),
         '2024':('30JAN 26JUN 27JUN 28JUN','2026-12-15')}
LETTERS = 'ABCDEF'


def protect():
    paths = [ROOT/'desk'/n for n in ['v66.py','v66_plan.py','v65.py','v64.py','v63.py','v59.py',
        'v56.py','v54.py','v56_study.py','v54_extension.py','v63_replay.py','v64_audit.py']]
    paths += [ROOT/'risk/charges.py',audit.NAMES,audit.CURRENT,EXCHANGE,*[v[2] for v in CYCLES.values()]]
    return {str(p.relative_to(ROOT)):digest(p) for p in paths}


def protocol():
    return json.loads(json.dumps(dict(code=protect(),dates=DATES,required=REQUIRED,settings=SETTINGS,
        universe='Same ticker and issuer prefix in January and all three June EQ records. Rank Indian company ISINs by median June rupee turnover then ticker. First 60 in six round-robin baskets of ten. No replacements. Missing histories may use an exchange-documented rename with identical full ISIN only.',
        method='INR 100000. Buy stocks once at equal targets using 30%. Identical pooled ETF entries targeting 50% NIFTYBEES and 20% GOLDBEES. Hold or check each 63 sessions, trade only on gold drift of 8 percentage points of the ETF pool. Same whole shares, lagged volume, funding, fees, impact and liquidation as V6.5. Compare with buy-and-hold NIFTYBEES, 80/20 and the old separate cash control.',
        data='Adjusted Yahoo OHLCV, frozen V6.3 and V6.2 funds with verified V6.3 unit fixes. Last 504 common sessions plus 20 prior for volume. V5.6 checks, 98% coverage and 97% aligned. End at the specified cutoff. Incomplete lists cannot qualify. Replay the four prior complete V6.5 panels separately. Additional 2009 and 2011 archived ETF tests, if available, descriptive only due to identity and adjustment differences.',
        gate='Every basket and setting. Positive full net return and higher returns with lower drawdowns versus each required benchmark. Each 63/126/252 window group needs 60% return wins, 50% joint wins and zero invalid. Against the identical-entry passive control only, 63 days are reported as a parity check since no rebalance is possible. No automatic promotion.')))


def screen(frames):
    old,*days = frames
    prior = set(zip(old.SYMBOL,old.ISIN.str[:7]))
    a = pd.concat(days,keys=range(3),names=['day','row']).reset_index()
    a = a.loc[[(s,v[:7]) in prior for s,v in zip(a.SYMBOL,a.ISIN)]]
    ranks = a.groupby(['SYMBOL','ISIN'],as_index=False).agg(
        value=('TOTTRDVAL','median'),n=('day','nunique'))
    top = ranks[ranks.n==3].sort_values(['value','SYMBOL'],ascending=[False,True]).head(60)
    if top.SYMBOL.nunique()!=60 or top.ISIN.nunique()!=60:
        raise ValueError('Expected 60 distinct historical securities.')
    return [dict(symbol=r.SYMBOL+'.NS',isin=r.ISIN,turnover=float(r.value),rank=i+1,basket=LETTERS[i%6])
            for i,r in enumerate(top.itertuples())]


def lists():
    if json.loads(PLAN.read_text())['protocol']!=protocol():
        raise ValueError('V6.6 rules or source inputs changed.')
    current = pd.read_csv(audit.CURRENT)
    current.columns = current.columns.str.strip()
    changes = pd.read_csv(audit.NAMES,encoding='latin1')
    result = {}
    for y,(dates,_) in DATES.items():
        frames,sources = [],{}
        for token in dates.split():
            day = token+y
            path = DIR/f'cm{day}bhav.csv'
            a = pd.read_csv(path)
            if set(a.TIMESTAMP.str.upper().str.replace('-','').str.strip())!={day}:
                raise ValueError('Unexpected exchange date.')
            url = ('https://www.kaggle.com/api/v1/datasets/download/mayookhlad/nsecashmarketbhavcopies2013/'+path.name
                if y=='2013' else f'https://archives.nseindia.com/content/historical/EQUITIES/{y}/{token[2:]}/{path.name}.zip')
            sources[path.name] = dict(url=url,extracted=digest(path))
            frames.append(a[a.SERIES.eq('EQ') & a.ISIN.str.startswith('INE',na=False) & a.TOTTRDVAL.gt(0)])
        members = screen(frames)
        ids = audit.identity(members,frames[0],changes,current)
        if ids['rejected']:
            raise ValueError('Listing mismatch.')
        result[y] = dict(sources=sources,members=members,aliases=ids['aliases'])
    return result


def stocks(y):
    return DIR/f'prices-{y}.csv.gz'


def check():
    manifest = json.loads(LISTS.read_text())
    if manifest['plan']!=digest(PLAN) or manifest['lists']!=lists():
        raise ValueError('Historical baskets changed.')
    return manifest['lists']


def hashes():
    return {p.name:digest(p) for p in [PLAN,LISTS,*map(stocks,DATES)]}


def download(path,names,start,end):
    import yfinance as yf
    if path.exists():
        return
    data = yf.download(sorted(names),start=start,end=str((pd.Timestamp(end)+pd.Timedelta(days=1)).date()),
        threads=3,progress=False,group_by='ticker',auto_adjust=True,timeout=18)
    frames = {s:data[s][COLUMNS].dropna(how='all') for s in names if s in data.columns.levels[0]}
    missing = sorted(s for s in names if s not in frames or frames[s].empty)
    print(path.name,'Missing',missing,flush=True)
    if len(missing)>20:
        raise ValueError('Incomplete price service.')
    pd.concat(dict(sorted(frames.items())),names=['Symbol','Date']).to_csv(path,compression='gzip',mode='x')


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
        exclusive(LISTS,dict(created=ist_now().isoformat(),plan=digest(PLAN),lists=lists()))
        print(digest(PLAN),digest(LISTS))
    elif sys.argv[1]=='fetch':
        for y,c in check().items():
            names = {m['symbol'] for m in c['members']}|set(c['aliases'].values())
            download(stocks(y),names,y+'-06-01',DATES[y][1])
        exclusive(MANIFEST,dict(created=ist_now().isoformat(),hashes=hashes()))
