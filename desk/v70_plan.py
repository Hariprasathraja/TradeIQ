"""V7.0 lock, dated Indian universes and immutable input inventory."""
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import time
import pandas as pd
from desk import v68_plan as prev,v66_plan as base
from desk.v66_plan import ROOT,FOLDER,exclusive,digest,ist_now,download,audit
from desk.v59_data import get_facts
from desk.v70 import SETTINGS,CONTROLS

DIR = FOLDER/'v70'
PLAN,INPUTS,REPORT,SEAL = [ROOT/'reports'/f'v70-{s}.json' for s in ('plan','inputs','results','receipt')]
DATES = {"2017":["30JAN 28JUN 29JUN 30JUN","2019-09-30"],"2019":["30JAN 26JUN 27JUN 28JUN","2021-09-30"],"2021":["29JAN 28JUN 29JUN 30JUN","2023-09-29"],"2022":["28JAN 28JUN 29JUN 30JUN","2024-09-30"],"2023":["30JAN 27JUN 28JUN 30JUN","2025-09-30"],"2024":["30JAN 26JUN 27JUN 28JUN","2026-12-15"]}
YEARS = {y:2 for y in DATES}


def prices(y):
    return DIR/f'prices-{y}.csv.gz'


def facts(y):
    return DIR/f'facts-{y}.json'


def prior_names():
    from desk import v69_plan as original
    names = set(original.prior_names())
    for c in original.locked().values():
        names.update(r['symbol'][:-3] for r in c['members'])
        names.update(s[:-3] for s in c['aliases'].values())
    for file,key in [('v64-lists.json','cycles'),('v65-plan.json','cohorts')]:
        d = json.loads((ROOT/'reports'/file).read_text())
        for c in d.get('protocol',d)[key].values():
            names.update(r['symbol'][:-3] for r in c['members'])
    return sorted(names)


def universe(excluded):
    names = set(excluded)
    current = pd.read_csv(audit.CURRENT)
    current.columns = current.columns.str.strip()
    links = pd.read_csv(audit.NAMES,encoding='latin1')
    days = {}
    for y,(tokens,_) in DATES.items():
        days[y] = []
        for token in tokens.split():
            f = pd.read_csv(DIR/f'cm{token}{y}bhav.csv')
            if set(f.TIMESTAMP.str.strip().str.upper().str.replace('-',''))!={token+y}:
                raise ValueError('Bad formation date.')
            days[y].append(f[f.SERIES.eq('EQ') & f.ISIN.str.startswith('INE',na=False) & f.TOTTRDVAL.gt(0)])
    listings = pd.concat([*sum(days.values(),[]),current.rename(columns={'ISIN NUMBER':'ISIN'})])
    issuers = set()
    result = {}
    for y,n in YEARS.items():
        while True:
            size = len(names),len(issuers)
            issuers.update(listings.loc[listings.SYMBOL.isin(names),'ISIN'].str[:7].dropna())
            names.update(listings.loc[listings.ISIN.str[:7].isin(issuers),'SYMBOL'].dropna())
            names.update(links.loc[links['OLD SYMBOL'].isin(names),'NEW SYMBOL'].dropna())
            names.update(links.loc[links['NEW SYMBOL'].isin(names),'OLD SYMBOL'].dropna())
            if size==(len(names),len(issuers)):
                break
        members = []
        for rank,row in enumerate(prev.ranked(days[y]).itertuples(),1):
            if row.SYMBOL in names or row.ISIN[:7] in issuers:
                continue
            members.append(dict(symbol=row.SYMBOL+'.NS',isin=row.ISIN,rank=rank,
                                turnover=float(row.turnover),basket='ABC'[len(members)%n]))
            names.add(row.SYMBOL)
            issuers.add(row.ISIN[:7])
            if len(members)==10*n:
                break
        ids = audit.identity(members,days[y][0],links,current)
        if len(members)!=10*n or ids['rejected']:
            raise ValueError('Invalid security identity.')
        result[y] = dict(members=members,aliases=ids['aliases'],end=DATES[y][1])
    return result


def rules():
    modules = ['v70','v70_plan','v70_study','v69','v69_study','v69_plan','v68','v68_plan','v67',
               'v67_study','v64_study','v59_data','v58_data','v58']
    paths = [ROOT/'desk'/(name+'.py') for name in modules]
    paths += [ROOT/'reports/v69-plan.json',ROOT/'reports/v69-receipt.json']
    paths += [DIR/f'cm{token}{y}bhav.csv' for y,(tokens,_) in DATES.items() for token in tokens.split()]
    return json.loads(json.dumps(dict(sources={**base.protect(),**{str(p.relative_to(ROOT)):digest(p) for p in paths}},
        selection='120 new issuers. Exclude earlier Indian price symbols and rosters plus connected tickers and ISIN prefixes. Rank EQ listings with prior January presence by median turnover across three June dates. Two baskets of ten per year alternately, no substitutions.',
        test='Fixed INR 100000. Last 504 common sessions with 127 prior. Same V6.9 aligned calendar, liquidity, settings, costs and annual restarts. Never promote automatically.',
        rule='Hold 50% NIFTYBEES, 30% GOLDBEES, 20% equal targets in the five best price ranks. No switches. Price ranks equally weight momentum skipping one month and resilience, averaging ranks for smaller downside RMS and maximum drawdown. Whole shares and unspent cash. Same entry as price-only 50/20/30 except budgets.',
        comparisons='Original V6.9 on the same data with one-year delayed March financials from Screener, possibly restated. Also V6.9 selection without defense, price only with old budgets, equal stocks with new budgets, NIFTYBEES, 80/20 and 70/30 equity/gold.',
        gate='All twelve complete, all settings. Positive net and higher return with lower maximum drawdown versus each required control. Two annual restarts per basket need 60% return and 50% joint wins with zero invalid and 8 of 10 V6.9 accounts. V7.0 scores never use financials.',
        prospective='Independently observe the fixed 2024 A roster with price-only scores from 24 December 2026, subject to complete verified bars. First possible execution after the lock, no actual orders. No edits to legacy trials.',
        settings=SETTINGS,controls=CONTROLS)))


def locked():
    doc = json.loads(PLAN.read_text())
    if doc['rules']!=rules():
        raise ValueError('V7.0 plan changed.')
    return doc['lists']


def hashes():
    return {p.name:digest(p) for p in [PLAN,*map(prices,YEARS),*map(facts,YEARS)]}


def fetch():
    def collect(s):
        time.sleep(.65)
        return get_facts(s,{})
    for y,c in locked().items():
        symbols = [m['symbol'] for m in c['members']]
        download(prices(y),set(symbols)|set(c['aliases'].values()),y+'-01-01',c['end'])
        found = set(pd.read_csv(prices(y),usecols=['Symbol']).Symbol)
        if len(found)<10:
            raise ValueError('Price provider unavailable.')
        if not facts(y).exists():
            lookup = {s:c['aliases'].get(s,s) for s in symbols if s in found or c['aliases'].get(s) in found}
            with ThreadPoolExecutor(max_workers=2) as pool:
                data = dict(zip(lookup,pool.map(collect,lookup.values())))
            print(y,'accounts',sum(bool(v['rows']) for v in data.values()),flush=True)
            if not any(v['rows'] for v in data.values()):
                raise ValueError('Account provider unavailable.')
            exclusive(facts(y),data)
    exclusive(INPUTS,dict(created=ist_now().isoformat(),files=hashes()))


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        DIR.mkdir(exist_ok=True)
        excluded = prior_names()
        lists = universe(excluded)
        exclusive(PLAN,dict(created=ist_now().isoformat(),excluded=excluded,lists=lists,rules=rules()))
        print('Locked',digest(PLAN))
    elif sys.argv[1]=='fetch':
        fetch()
