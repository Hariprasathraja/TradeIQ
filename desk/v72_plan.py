from desk import v70_plan as old
from desk.v67_feed import parse
from desk.v70_plan import ROOT, FOLDER, audit, digest, ist_now, exclusive, download, get_facts
import pandas as pd
import json
DIR = FOLDER/'v72'
YEARS = {'2019':'2017','2021':'2019','2022':'2019','2023':'2021','2024':'2022','2025':'2023'}


def formation(year):
    paths = [old.DIR/f'cm{old.DATES[y][0].split()[0]}{y}bhav.csv' for y in [YEARS[year]]]
    if year=='2025':
        paths += [DIR/f'202506{day}.zip' for day in (26,27,30)]
    else:
        paths += [old.DIR/f'cm{token}{year}bhav.csv' for token in old.DATES[year][0].split()[1:]]
    return paths


def universe(excluded):
    frames = {}
    links = pd.read_csv(audit.NAMES,encoding='latin1')
    current = pd.read_csv(audit.CURRENT)
    current.columns = current.columns.str.strip()
    for y in YEARS:
        frames[y] = []
        for p in formation(y):
            if p.suffix=='.zip':
                a = parse(p.read_bytes(),pd.Timestamp(p.stem)).reset_index().rename(columns={
                    'TckrSymb':'SYMBOL','TtlTrfVal':'TOTTRDVAL','SctySrs':'SERIES'})
            else:
                a = pd.read_csv(p)
                if set(a.TIMESTAMP.str.strip().str.upper().str.replace('-',''))!={p.name[2:11]}:
                    raise ValueError('Screen date mismatch')
            frames[y].append(a[a.SERIES.eq('EQ') & a.ISIN.str.startswith('INE',na=False) & a.TOTTRDVAL.gt(0)])
    all_rows = pd.concat([*sum(frames.values(),[]),current.rename(columns={'ISIN NUMBER':'ISIN'})])
    names = set(excluded)
    issuers = set()
    lists = {}
    for y,days in frames.items():
        while True:
            n = len(names)+len(issuers)
            issuers.update(all_rows.loc[all_rows.SYMBOL.isin(names),'ISIN'].str[:7].dropna())
            names.update(all_rows.loc[all_rows.ISIN.str[:7].isin(issuers),'SYMBOL'].dropna())
            names.update(links.loc[links['OLD SYMBOL'].isin(names),'NEW SYMBOL'].dropna())
            names.update(links.loc[links['NEW SYMBOL'].isin(names),'OLD SYMBOL'].dropna())
            if len(names)+len(issuers)==n:
                break
        ranked = old.prev.ranked(days)
        members = []
        for row in ranked.itertuples():
            if row.turnover<20_000_000 or row.SYMBOL in names or row.ISIN[:7] in issuers:
                continue
            members.append(dict(symbol=row.SYMBOL+'.NS',isin=row.ISIN,turnover=float(row.turnover),
                                basket='AB'[len(members)%2]))
            names.add(row.SYMBOL)
            issuers.add(row.ISIN[:7])
            if len(members)==20:
                break
        ids = audit.identity(members,days[0],links,current)
        if ids['rejected'] or len(members)!=20:
            raise ValueError('Invalid roster')
        lists[y] = dict(members=members,aliases=ids['aliases'])
    return lists

from concurrent.futures import ThreadPoolExecutor
import sys
import time
from desk.v70 import SETTINGS

PLAN, INPUTS, OUT, PIN = [ROOT/'reports'/f'v72-{s}.json' for s in ('plan','inputs','results','receipt')]


def prices(y):
    return DIR/f'prices-{y}.csv.gz'


def facts(y):
    return DIR/f'facts-{y}.json'


def rules():
    files = [ROOT/'desk'/f'{s}.py' for s in ('v72_plan','v70','v69','v70_plan','v67_feed','v59_data','v58_data','v58','v67_study','v64_study','v68_plan','v66_plan')]
    files += [p for y in YEARS for p in formation(y)]
    return dict(sources={**old.base.protect(),**{str(p.relative_to(ROOT)):digest(p) for p in files}},
        years=YEARS,settings=[list(s) for s in SETTINGS],
        lists='Exclude prior Indian research symbols, linked tickers and issuer prefixes. Require EQ under the same name and ISIN prefix in January two or three years earlier. Median turnover at least INR 20m on three June dates. Top 20 per year by turnover then name, alternate into A and B. No replacements.',
        horizons='First 252 sessions in each basket are primary. Use the last 504 matched ETF sessions to the V7.0 cutoff per year, except 2025 uses last 252 through 2026-12-15. Also show the full 504 and second 252 restart separately. Never change trading dates because of stock availability. Require 127 aligned signal closes ending on the decision date out of the prior 131 ETF dates, >=98% individual. Only chosen positions need subsequent histories, require all held dates. Expose missing results.',
        selection='Same V7.0 price rank of ten on 127 closes, stable ties. Compare raw top five, liquid top five (trailing 20 median close times volume at least INR 10m), then require two consecutive March years of positive profits and positive operating cash flow using the same basis, latest fiscal year ended March of previous calendar year, 12 month lag. Missing fails. Final rule additionally requires positive 126 to 21 session momentum exceeding index momentum. Rank within eligible group. Also test liquid + momentum hurdle without accounting data.',
        budget='INR 100000. Up to five 4% stock targets. 30% gold, rest in index (70% without stocks). Separate index, gold and aggregate stock cash budgets. Same V7.0 costs, capacity, liquidation and whole shares. Zero picks equals passive 70/30 and ties never win. Additional benchmark NIFTYBEES.',
        decision='Paper only. For all four settings require valid primary comparisons on all 12 baskets with positive returns, at least 60% higher return and 50% joint wins against passive 70/30 and NIFTYBEES. Count missing and invalid as misses. Secondary results descriptive. Financial statements may be revised. No tuning after observation.')


def locked():
    x = json.loads(PLAN.read_text())
    if x['rules']!=rules() or x['lists']!=universe(x['excluded']):
        raise ValueError('V7.2 formation or rules changed')
    return x['lists']


def hashes():
    return {p.name:digest(p) for p in (PLAN,*map(prices,YEARS),*map(facts,YEARS))}


def fetch():
    def get(s):
        time.sleep(.75)
        return get_facts(s,{})
    for y,c in locked().items():
        names = {m['symbol']:c['aliases'].get(m['symbol'],m['symbol']) for m in c['members']}
        end = old.DATES[y][1] if y!='2025' else '2026-12-15'
        download(prices(y),set(names)|set(names.values()),y+'-01-01',end)
        found = set(pd.read_csv(prices(y),usecols=['Symbol']).Symbol)
        print(y,len(found),'price series',flush=True)
        if len(found)<10:
            raise ValueError('Insufficient provider response')
        if not facts(y).exists():
            with ThreadPoolExecutor(max_workers=2) as pool:
                data = dict(zip(names,pool.map(get,names.values())))
            print(y,sum(bool(v['rows']) for v in data.values()),'account histories',flush=True)
            if not any(v['rows'] for v in data.values()):
                raise ValueError('Missing account data')
            exclusive(facts(y),data)
    exclusive(INPUTS,dict(created=ist_now().isoformat(),files=hashes()))


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        excluded = old.prior_names()
        for x in old.locked().values():
            excluded.extend(m['symbol'][:-3] for m in x['members'])
            excluded.extend(v[:-3] for v in x['aliases'].values())
        excluded = sorted(set(excluded))
        exclusive(PLAN,dict(created=ist_now().isoformat(),excluded=excluded,lists=universe(excluded),rules=rules()))
        print('Locked',digest(PLAN))
    elif sys.argv[1]=='fetch':
        fetch()
