"""V6.9 lock, dated Indian universes and immutable input inventory."""
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import time
import pandas as pd
from desk import v68_plan as prev,v66_plan as base
from desk.v66_plan import ROOT,FOLDER,exclusive,digest,ist_now,download,audit
from desk.v59_data import get_facts
from desk.v69 import SETTINGS,CONTROLS

DIR = FOLDER/'v69'
PLAN,INPUTS,REPORT,SEAL = [ROOT/'reports'/f'v69-{s}.json' for s in ('plan','inputs','results','receipt')]
YEARS = {'2016':2,'2019':2,'2022':3,'2024':3}


def prices(y):
    return DIR/f'prices-{y}.csv.gz'


def facts(y):
    return DIR/f'facts-{y}.json'


def prior_names():
    names = {m['symbol'][:-3] for c in prev.locked().values() for m in c['members']}
    names.update(m['symbol'][:-3] for c in json.loads(prev.ARCHIVE.read_text())['protocol']['members'].values() for m in c)
    names.update(m['symbol'][:-3] for c in base.check().values() for m in c['members'])
    for p in sorted(FOLDER.rglob('*.csv.gz')):
        if DIR not in p.parents:
            names.update(s[:-3] for s in pd.read_csv(p,usecols=['Symbol']).Symbol.unique() if s.endswith('.NS'))
    return sorted(names)


def universe(excluded):
    names = set(excluded)
    current = pd.read_csv(audit.CURRENT)
    current.columns = current.columns.str.strip()
    links = pd.read_csv(audit.NAMES,encoding='latin1')
    days = {}
    for y,(tokens,_) in base.DATES.items():
        days[y] = []
        for token in tokens.split():
            f = pd.read_csv(base.DIR/f'cm{token}{y}bhav.csv')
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
        result[y] = dict(members=members,aliases=ids['aliases'],end=base.DATES[y][1])
    return result


def rules():
    paths = [ROOT/'desk'/p for p in ('v69.py','v69_plan.py','v69_study.py','v68.py','v68_plan.py',
        'v67.py','v67_study.py','v64_study.py','v59_data.py','v58_data.py','v58.py')]
    paths += [prev.PLAN,prev.ARCHIVE,base.LISTS]
    paths += [base.DIR/f'cm{token}{y}bhav.csv' for y,(tokens,_) in base.DATES.items() for token in tokens.split()]
    return json.loads(json.dumps(dict(sources={**base.protect(),**{str(p.relative_to(ROOT)):digest(p) for p in paths}},
        selection='Exclude prior Indian price symbols, previous rosters and linked names and issuer prefixes. Dated NSE screen, median June turnover and prior January presence, 20,20,30,30 issuers by year in round robin baskets. No substitutions.',
        test='INR 100000. Last 504 common sessions with 127 prior, same V6.8 cutoffs, quality checks, costs, four settings and defensive rule. Passive and selected portfolios share the same ETF books. Score five of ten once at entry with equal stock targets. No annual resets inside full run. Restart annually as separate tests.',
        ranking='Equal percentile weights for momentum from 126 to 21 sessions ago, resilience (downside RMS and worst drawdown), and quality (profit and operating cash flow divided by assets). Stable ties in roster order. Compare single factors, technical blend, selection only, defense only, passive, NIFTYBEES, 80/20.',
        quality='Screener March annual reports, consolidated first. Lag one year and expire 550 days after assumed release. Missing ranks neutral. Potentially restated, provisional only.',
        gate='All ten full baskets, all settings. At least eight usable annual accounts each signal. Positive and strictly higher net return and lower drawdown against every required control. Annual restarts require 60% return and 50% joint wins without invalids. No paper promotion.',
        extra='Separately check older original NSE archives for unavailable companies. No optional reconstruction in primary totals.',
        settings=SETTINGS,controls=CONTROLS)))


def locked():
    doc = json.loads(PLAN.read_text())
    if doc['rules']!=rules():
        raise ValueError('V6.9 plan changed.')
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
