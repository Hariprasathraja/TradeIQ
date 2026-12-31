"""Locked India historical extension, using the same stock lists and accounts as V6.2."""
import json
import sys
from types import SimpleNamespace
import numpy as np
import pandas as pd

from desk import v62_study as prior
from desk.v56 import Market, SETTINGS
from desk.v56_study import ROOT,FOLDER,COLUMNS,exclusive,clean,digest,ist_now
from desk.v63 import Adaptive,evaluate,pair,hold,mixed,score,REQUIRED

PLAN,MANIFEST,REPORT,SEAL = [ROOT/'reports'/f'v63-{k}.json' for k in ('plan','inputs','results','receipt')]
PRICES = FOLDER/'v63-India.csv.gz'
INDEX,GOLD = 'NIFTYBEES.NS','GOLDBEES.NS'
EARLY = '2021-09-30'
TICKERS = ('India I','India J')


def universe():
    prev = prior.read_results()['panels']
    return {p:prev[p]['symbols'] for p in TICKERS}


def protocol():
    return dict(hashes={**prior.protocol()['hashes'],**{k:digest(ROOT/k) for k in
                ('desk/v63.py','desk/v63_study.py','reports/v62-receipt.json')}},
        panels=universe(),prices=[INDEX,GOLD,'Yahoo adjusted daily OHLCV 2007-01-01 through '+EARLY],
        rules='Keep V6.2 annual stock budget of 30%. Every 21 sessions after 253 closes, review remaining 70%. Target gold as 10/70 when equity is over 103% of its 200-close mean and beats gold by over 5pp on mean 126/252-session return. Use 35/70 if below 97% and trailing gold by over 5pp. Else 20/70. Trade initially or when drift reaches 5 percentage points of ETF budget. Independent stock budget drifts. No leverage or cash yield.',
        periods='Same Indian symbols as V6.2. Earlier five whole 252-session blocks ending Sep 2021, then four or three if data fail. No substitutions. Report all failures. Compare with known V6.2 calendars separately. Additional ETF-only diagnostic ending 2016-03-31, 7 down to 2 whole years, same signals targeting 10/20/35% of total.',
        quality='V5.6 price checks and 253 prior common bars. Each symbol covers 98% of positive index dates and 97% common. Use prior V6.2 facts, 75% minimum eligible each quarterly reset. Previously tested ETFs and dates, survivor selection, restatement and coverage risk.',
        execution='V6.2 fills, volume, impact, fee and terminal sale rules, ETF proxy for gold, same close marks. Require positive opening shares in each ETF leg and at least 90% deployment for each ETF budget measured at the prior close versus remaining cash. Invalid comparisons fail.',
        benchmarks=list(REQUIRED),settings=SETTINGS,
        gate='All 4 panels and 5 settings require profit, funded positions, complete sales and higher net return with smaller drawdown than all benchmarks. At 63/126/252 sessions require 60% return wins, 50% joint wins, zero invalid. ETF diagnostic cannot qualify the strategy.')


def check():
    if json.loads(PLAN.read_text())['protocol']!=json.loads(json.dumps(protocol())):
        raise ValueError('Locked rules changed.')


def hashes():
    return {p.name:digest(p) for p in (PRICES,prior.FILES['IN'],prior.FACTS,prior.REPORT,prior.MANIFEST)}


def fetch():
    import yfinance as yf
    check()
    if prior.hashes()!=json.loads(prior.MANIFEST.read_text())['hashes']:
        raise ValueError('Prior data changed.')
    if not PRICES.exists():
        symbols = [INDEX,GOLD]+sum(universe().values(),[])
        raw = yf.download(symbols,start='2007-01-01',end='2021-10-01',auto_adjust=True,
                          progress=False,threads=3,group_by='ticker',timeout=18)
        frames = {s:raw[s][COLUMNS].dropna(how='all') for s in symbols if s in raw.columns.levels[0]}
        missing = [s for s in symbols if s not in frames or frames[s].empty]
        if missing:
            raise ValueError('Incomplete feed '+str(missing))
        pd.concat(frames,names=['Symbol','Date']).to_csv(PRICES,compression='gzip',mode='x')
    exclusive(MANIFEST,dict(created=ist_now().isoformat(),hashes=hashes(),plan=digest(PLAN)))


def align(data,symbols,end,maximum,minimum):
    failures = {}
    for years in range(maximum,minimum-1,-1):
        count = 253+252*years
        ref = data[INDEX].loc[:end].dropna().loc[lambda x:x.Volume>0].tail(int(np.ceil(count/.97)))
        try:
            frames = {}
            for s in [INDEX,GOLD,*symbols]:
                try:
                    frames[s] = clean(data[s],end,ref.index)
                except ValueError as exc:
                    raise ValueError(f'{s} {exc}') from exc
            common = ref.index
            for f in frames.values():
                common = common.intersection(f.index)
            if len(common)<max(count,.97*len(ref)):
                raise ValueError(f'Insufficient common dates {len(common)} of {len(ref)}')
            frames = {s:clean(f.loc[common[-count:]],end) for s,f in frames.items()}
        except ValueError as exc:
            failures[str(years)] = str(exc)
            continue
        return frames,dict(years=years,failures=failures,skipped=len(ref)-len(common))
    return None,dict(failures=failures)


def diagnostic(data):
    frames,meta = align(data,[],'2016-03-31',7,2)
    if frames is None:
        return dict(**meta,runs=[])
    def fund(f):
        return SimpleNamespace(region='IN',dates=f.index.strftime('%Y-%m-%d').tolist(),
            price={k:f[[k]].to_numpy(float) for k in ('Open','Close')},
            med=f[['Volume']].rolling(20).median().shift().to_numpy())
    equity,gold = fund(frames[INDEX]),fund(frames[GOLD])
    market = pair(equity,gold)
    end = len(market.dates)
    runs = []
    for setting in SETTINGS:
        books = {'Adaptive':[mixed(market,253,end,setting,1.)],
                 'ETF':[hold(equity,253,end,setting,1.)],
                 'GoldMix':[hold(equity,253,end,setting,.80),hold(gold,253,end,setting,.20)]}
        runs.append({k:score(v)[0] for k,v in books.items()})
    return dict(**meta,start=market.dates[253],end=market.dates[-1],runs=runs)


def compute():
    check()
    info = json.loads(MANIFEST.read_text())
    if info['plan']!=digest(PLAN) or info['hashes']!=hashes():
        raise ValueError('Historical inputs changed.')
    df = pd.read_csv(PRICES,parse_dates=['Date']).set_index('Date')
    data = {s:f[COLUMNS] for s,f in df.groupby('Symbol')}
    facts = json.loads(prior.FACTS.read_text())
    result = {}
    def add(key,m,gold,meta):
        trial = Adaptive(m,meta['symbols'],facts,gold)
        runs = [evaluate(trial,s) for s in SETTINGS]
        result[key] = dict(**meta,dates=m.dates[253:],runs=runs,passed=all(r['passed'] for r in runs),
            coverage=min(a['covered'] for a in trial.audit))
        print(key,meta['years'],result[key]['passed'],flush=True)
    for key,symbols in universe().items():
        frames,meta = align(data,symbols,EARLY,5,3)
        if frames is None:
            result[key+' earlier'] = dict(**meta,runs=[],passed=False)
            print(key,meta,flush=True)
            continue
        gold = frames.pop(GOLD)
        add(key+' earlier',Market(frames,'IN'),gold,dict(**meta,symbols=symbols))
    for key,m,gold,meta in prior.panels():
        if key in TICKERS:
            add(key+' recent',m,gold,dict(years=meta['years'],symbols=meta['symbols'],failures={}))
    return dict(panels=result,diagnostic=diagnostic(data),manifest=digest(MANIFEST),
                passed=len(result)==4 and all(p['passed'] for p in result.values()))


def receipt():
    return {p.name:digest(p) for p in (PLAN,MANIFEST,REPORT)}


def read_results():
    check()
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('Study evidence changed.')
    return json.loads(REPORT.read_text())


def main(action):
    if action=='freeze':
        if any(p.exists() for p in (PRICES,MANIFEST,REPORT,SEAL)):
            raise ValueError('Inputs already exist.')
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
        print('Frozen',digest(PLAN),flush=True)
    elif action=='fetch':
        fetch()
    elif action=='run':
        data = compute()
        with REPORT.open('x',encoding='utf8') as f:
            json.dump(data,f,allow_nan=False)
        exclusive(SEAL,receipt())
    elif action=='verify':
        if compute()!=read_results():
            raise ValueError('Replay differs.')
        print('Verified replay')
    else:
        raise ValueError(action)


if __name__=='__main__':
    main(sys.argv[1])
