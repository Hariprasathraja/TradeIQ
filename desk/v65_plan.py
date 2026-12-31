"""Freeze rules and NSE lists before any extension prices are requested."""
import json
import sys
import pandas as pd
from desk import v64_audit as audit
from desk.v64_study import (ROOT,FOLDER,archive,exclusive,digest,ist_now,CYCLES,SETTINGS,COLUMNS)
from desk.v65 import REQUIRED

DIR = FOLDER/'v65'
PLAN,INPUTS,REPORT,SEAL = [ROOT/'reports'/f'v65-{s}.json' for s in ('plan','inputs','results','receipt')]


def extension(y):
    old = archive(int(y)-1,30)[0]
    days = [archive(int(y),d)[0] for d in (28,29,30)]
    df = pd.concat(days,keys=range(3),names=['day','row']).reset_index()
    prior = set(zip(old.SYMBOL,old.ISIN.str[:7]))
    df = df.loc[[(s,i[:7]) in prior for s,i in zip(df.SYMBOL,df.ISIN)]]
    grouped = df.groupby(['SYMBOL','ISIN']).agg(turnover=('TOTTRDVAL','median'),days=('day','nunique')).reset_index()
    ranked = grouped[grouped.days==3].sort_values(['turnover','SYMBOL'],ascending=[False,True])
    used = {m['symbol'] for m in audit.raw.locked()[y]['members']}
    pool = ranked[~(ranked.SYMBOL+'.NS').isin(used)].head(40)
    if pool.SYMBOL.nunique()!=40:
        raise ValueError('Expected 40 distinct original symbols.')
    return [dict(rank=i+1,symbol=r.SYMBOL+'.NS',isin=r.ISIN,turnover=float(r.turnover),
                 basket='EFGH'[i%4]) for i,r in enumerate(pool.itertuples())]


def protocol():
    verify = audit.protocol()
    current = pd.read_csv(audit.CURRENT)
    current.columns = current.columns.str.strip()
    changes = pd.read_csv(audit.NAMES,encoding='latin1')
    cohorts = {}
    for y in CYCLES:
        members = extension(y)
        result = audit.identity(members,archive(int(y)-1,30)[0],changes,current)
        if result['rejected']:
            raise ValueError('Prior ticker check failed.')
        cohorts[y] = dict(members=members,aliases=result['aliases'])
    return json.loads(json.dumps(dict(cohorts=cohorts,settings=SETTINGS,required=REQUIRED,
        versions={p:digest(ROOT/p) for p in ['desk/v65.py','desk/v65_plan.py','desk/v64_audit.py',
                 'desk/v64_stress.py','reports/v64-audited-receipt.json','reports/v64-stress.json']},
        prior=verify,method='Use original V6.4 A-D and next 40 eligible EQ names excluding original symbols, exact prior ticker plus issuer prefix, three June turnover days, ranked by median value descending then symbol, round robin E-H. Identical five-year endpoints, timing, liquidity, fees, checks and identity requirements. No replacements. Any incomplete basket blocks qualification. Separately report event reconstructions and stress runs only.',
        strategy='Equal is V6.4 equal-weight control unchanged. Compare with V6.4 buffered and annual ridge replacing only the ranking. Ridge fits cross-sectional standardized ranks of 21, 63 and skip-month momentum, 63-session volatility and downside RMS, and 127-close drawdown to next 21-session return ranks. Expanding nonoverlapping completed labels only, fixed L2 penalty 10.',
        gate='Positive five-year net result. Higher full return and smaller drawdown against each required control. At each 63/126/252 horizon at least 60% return wins and 50% joint wins with zero invalid comparisons. All settings and all 16 baskets. Research only.')))


def prices(y):
    return DIR/f'extension-{y}.csv.gz'


def check():
    p = json.loads(PLAN.read_text())['protocol']
    if p!=protocol():
        raise ValueError('Plan changed.')
    return p['cohorts']


def fetch():
    import yfinance as yf
    for y,c in check().items():
        if prices(y).exists():
            continue
        names = sorted({x['symbol'] for x in c['members']}|set(c['aliases'].values()))
        start,end,_ = CYCLES[y]
        bars = yf.download(names,start=start,end=str((pd.Timestamp(end)+pd.Timedelta(days=1)).date()),
            group_by='ticker',threads=3,auto_adjust=True,timeout=25,progress=False)
        frames = {s:bars[s][COLUMNS].dropna(how='all') for s in names if s in bars.columns.levels[0]}
        missing = [s for s in names if s not in frames or frames[s].empty]
        print(y,'Missing',missing,flush=True)
        if len(missing)>12:
            raise ValueError('Price service unavailable.')
        pd.concat(frames,names=['Symbol','Date']).to_csv(prices(y),compression='gzip',mode='x')
    exclusive(INPUTS,dict(created=ist_now().isoformat(),plan=digest(PLAN),prices={y:digest(prices(y)) for y in CYCLES}))


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        DIR.mkdir(exist_ok=True)
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
        print(digest(PLAN))
    elif sys.argv[1]=='fetch':
        fetch()
