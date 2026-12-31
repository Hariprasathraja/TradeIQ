"""Pre-register an Indian stock universe using dated NSE turnover, then request price histories."""
import io
import json
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd

from desk import v63_study as prior
from desk.v63_replay import corrected, EXCHANGE
from desk.v56_study import ROOT, FOLDER, clean, COLUMNS, exclusive, digest, ist_now
from desk.v56 import SETTINGS
from desk.v64 import Trial, BENCH

PLAN,LIST,MANIFEST,REPORT,SEAL = [ROOT/'reports'/f'v64-{s}.json' for s in ('plan','lists','inputs','results','receipt')]
DIR = FOLDER/'v64'
INITIAL = PLAN
PLAN = ROOT/'reports/v64-amended-plan.json'
INDEX,GOLD = prior.INDEX,prior.GOLD
CYCLES = {'2016':('2015-01-01','2021-09-30',prior.PRICES),
          '2021':('2020-01-01','2026-12-15',prior.prior.FILES['IN'])}
URL = 'https://archives.nseindia.com/content/historical/EQUITIES/{year}/JUN/cm{day}JUN{year}bhav.csv.zip'


def protocol():
    source = ROOT/'reports/v64-initial-source.txt'
    if digest(source)!=json.loads(INITIAL.read_text())['protocol']['hashes']['desk/v64_study.py']:
        raise ValueError('Initial protocol source mismatch.')
    return dict(initial=digest(INITIAL),amendment='Before forming either list or requesting any later stock prices, use NSE 4 Jan 2016 for prior presence in 2016 only. 30 June 2015 and nearby archive dates unavailable. All turnover dates unchanged.',
        hashes={**prior.protocol()['hashes'],**{p:digest(ROOT/p) for p in
        ['desk/v64.py','desk/v64_study.py','desk/v63_replay.py','reports/v63-replay-receipt.json']}},
        funds={p.name:digest(p) for p in [EXCHANGE,*[v[2] for v in CYCLES.values()]]},
        source=URL,dates={y:list(v[:2]) for y,v in CYCLES.items()},
        selection='NSE EQ shares with Indian company ISIN (INE), same issuer on 4 January 2016 or 30 June 2020 respectively, traded June 28-30 in formation year. Descending median rupee turnover across those three days, tie by symbol. Top 40, round-robin into four ten-stock baskets. Lock before adjusted price download. No current listing or return screen, no substitutions.',
        prices='Yahoo adjusted daily OHLC, reported volume. Existing NIFTYBEES and GOLDBEES inputs and four verified V6.3 corrections. Five whole years with 253 prior closes. Use same V5.6 quality limits and last 97% common calendar requirement. Any missing or rejected member blocks qualification. Show reduced panels with >=6 only as survivor-biased diagnostics, never replace a stock.',
        rules='Initial INR 100000. Separate 70% ETF and 30% stock budgets drift. Check ETFs every 63 sessions, rebalance to 5:2 equity/gold if gold deviates 8 percentage points of ETF budget. Annual selection by percentile of average 126/252-session momentum skipping last 21 sessions (50%), low 126-session downside RMS (30%), small 253-session drawdown (20%). Keep best half rounded up, retain incumbents within two ranks of cutoff first. Equal targets. Skip unaffordable or illiquid shares. Suppress retained resizes below 5% of stock budget.',
        comparison='Same ETFs with equal buy-and-hold stocks. Additional controls without retention, with monthly five-point ETF bands and with both changes. Turnover is traded notional including liquidation. Same V6.3 costs, funding, capacity, five-session entry and exit and drawdown rules. Zero interest, gold uses equity ETF fee proxy, no personal taxes.',
        settings=SETTINGS,required=list(BENCH),
        gate='All eight complete baskets across all five settings. Profit and higher return with smaller drawdown against all required benchmarks. Each of 63/126/252 nonoverlapping fresh starts needs 60% higher return and 50% joint wins with no invalid comparisons. No automatic promotion.')


def check():
    if json.loads(PLAN.read_text())['protocol']!=json.loads(json.dumps(protocol())):
        raise ValueError('Frozen rules changed.')


def archive(year,day):
    import requests
    month = 'JUN'
    if int(year)==2015:
        year,day,month = 2016,'04','JAN'
    url = URL.format(year=year,day=day).replace('JUN',month)
    path = DIR/url.split('/')[-1]
    if not path.exists():
        r = requests.get(url,timeout=25)
        r.raise_for_status()
        if not zipfile.is_zipfile(io.BytesIO(r.content)):
            raise ValueError('Not a valid exchange ZIP.')
        with path.open('xb') as f:
            f.write(r.content)
    df = pd.read_csv(path,compression='zip')
    if set(df.TIMESTAMP.str.strip().str.upper())!={f'{day}-{month}-{year}'}:
        raise ValueError(f'Archive date mismatch {url}')
    keep = df.SERIES.eq('EQ') & df.ISIN.str.startswith('INE',na=False) & df.TOTTRDVAL.gt(0)
    return df.loc[keep,['SYMBOL','ISIN','TOTTRDVAL']],dict(url=url,sha256=digest(path))


def choose(days,old):
    eligible = set(old.ISIN.str[:6])
    df = pd.concat(days,keys=range(len(days)),names=['day','row']).reset_index()
    ranks = df[df.ISIN.str[:6].isin(eligible)].groupby(['SYMBOL','ISIN'],as_index=False).agg(
        turnover=('TOTTRDVAL','median'),days=('day','nunique'))
    ranks = ranks[ranks.days==3].sort_values(['turnover','SYMBOL'],ascending=[False,True]).head(40)
    if len(ranks)!=40 or ranks.SYMBOL.nunique()!=40:
        raise ValueError('Incomplete NSE universe.')
    return [dict(rank=i+1,symbol=r.SYMBOL+'.NS',isin=r.ISIN,turnover=float(r.turnover),
                 basket='ABCD'[i%4]) for i,r in enumerate(ranks.itertuples())]


def lists():
    check()
    DIR.mkdir(exist_ok=True)
    result = {}
    for y in CYCLES:
        inputs = [(int(y)-1,30)]+[(int(y),d) for d in (28,29,30)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            frames = list(pool.map(lambda x:archive(*x),inputs))
        selected = choose([x[0] for x in frames[1:]],frames[0][0])
        result[y] = dict(sources=[x[1] for x in frames],members=selected)
    exclusive(LIST,dict(created=ist_now().isoformat(),plan=digest(PLAN),cycles=result))


def locked():
    check()
    doc = json.loads(LIST.read_text())
    if doc['plan']!=digest(PLAN):
        raise ValueError('Plan changed.')
    for y,c in doc['cycles'].items():
        for a in c['sources']:
            if digest(DIR/a['url'].split('/')[-1])!=a['sha256']:
                raise ValueError('NSE archive changed.')
        prev = archive(int(y)-1,30)[0]
        if choose([archive(y,d)[0] for d in (28,29,30)],prev)!=c['members']:
            raise ValueError('Universe does not reproduce.')
    return doc['cycles']


def path(y):
    return DIR/f'stocks-{y}.csv.gz'


def hashes():
    return {p.name:digest(p) for p in [PLAN,LIST,*[path(y) for y in CYCLES]]}


def fetch():
    import yfinance as yf
    for y,c in locked().items():
        if path(y).exists():
            continue
        names = [r['symbol'] for r in c['members']]
        start,end,_ = CYCLES[y]
        raw = yf.download(names,start=start,end=str((pd.Timestamp(end)+pd.Timedelta(days=1)).date()),
            group_by='ticker',threads=3,auto_adjust=True,timeout=18,progress=False)
        frames = {s:raw[s][COLUMNS].dropna(how='all') for s in names if s in raw.columns.levels[0]}
        missing = [s for s in names if s not in frames or frames[s].empty]
        print(y,'Missing histories',missing,flush=True)
        if len(missing)>12:
            raise ValueError('Incomplete feed. Retry.')
        pd.concat(frames,names=['Symbol','Date']).to_csv(path(y),compression='gzip',mode='x')
    exclusive(MANIFEST,dict(created=ist_now().isoformat(),hashes=hashes()))


def load(file):
    df = pd.read_csv(file,parse_dates=['Date']).set_index('Date')
    return {s:f[COLUMNS] for s,f in df.groupby('Symbol')}


def prepare(data,members,y):
    end = CYCLES[y][1]
    n = 253+5*252
    ref = data[INDEX].loc[:end].dropna().loc[lambda x:x.Volume>0].tail(int(np.ceil(n/.97)))
    clean_data = {s:clean(data[s],end,ref.index) for s in (INDEX,GOLD)}
    missing = {}
    for row in members:
        s = row['symbol']
        try:
            if s not in data:
                raise ValueError('Missing provider history')
            clean_data[s] = clean(data[s],end,ref.index)
        except ValueError as e:
            missing[s] = str(e)
    names = [x['symbol'] for x in members if x['symbol'] not in missing]
    dates = ref.index
    for f in clean_data.values():
        dates = dates.intersection(f.index)
    if len(names)<6 or len(dates)<max(n,.97*len(ref)):
        return None,dict(missing=missing,symbols=names,error='Insufficient common history or fewer than six stocks')
    trimmed = {s:clean(f.loc[dates[-n:]],end) for s,f in clean_data.items()}
    t = Trial(trimmed,INDEX,GOLD,names)
    if t.m.dates[252]<=y+'-06-30':
        raise ValueError('Formation must precede the first signal.')
    return t,dict(missing=missing,symbols=names,skipped=len(ref)-len(dates))


def compute():
    cycles = locked()
    if hashes()!=json.loads(MANIFEST.read_text())['hashes']:
        raise ValueError('Market data changed.')
    panels = {}
    for y,c in cycles.items():
        data = load(path(y))
        funds = load(CYCLES[y][2])
        if y=='2016':
            official = pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date'])
            funds,_ = corrected(funds,official)
        data.update({s:funds[s] for s in (INDEX,GOLD)})
        for letter in 'ABCD':
            members = [r for r in c['members'] if r['basket']==letter]
            t,meta = prepare(data,members,y)
            runs = [t.evaluate(setting) for setting in SETTINGS] if t else []
            dates = t.m.dates if t else []
            key = y+' '+letter
            panels[key] = dict(**meta,members=members,runs=runs,dates=dates,
                complete=bool(t and not meta['missing']),passed=bool(t and not meta['missing'] and all(r['passed'] for r in runs)))
            print(key,len(meta['symbols']),meta['missing'],panels[key]['passed'],flush=True)
    return dict(manifest=digest(MANIFEST),panels=panels,passed=len(panels)==8 and all(x['passed'] for x in panels.values()))


def receipt():
    return {p.name:digest(p) for p in (PLAN,LIST,MANIFEST,REPORT)}


def read_results():
    check()
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('Study evidence changed.')
    return json.loads(REPORT.read_text())


def main(action):
    if action=='freeze':
        if any(p.exists() for p in [LIST,MANIFEST,REPORT,SEAL,*[path(y) for y in CYCLES]]):
            raise ValueError('Evidence already present.')
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
        print('Frozen',digest(PLAN),flush=True)
    elif action=='lists':
        lists()
    elif action=='fetch':
        fetch()
    elif action=='run':
        result = compute()
        with REPORT.open('x',encoding='utf8') as f:
            json.dump(result,f,allow_nan=False)
        exclusive(SEAL,receipt())
    elif action=='verify':
        if compute()!=read_results():
            raise ValueError('Replay differs.')
        print('Verified replay')
    else:
        raise ValueError(action)


if __name__=='__main__':
    main(sys.argv[1])
