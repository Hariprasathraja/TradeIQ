"""Freeze new issuer rosters and adverse-market tests before requesting prices."""
from desk.v72_plan import old, audit, formation, YEARS, parse, ROOT, FOLDER, digest, exclusive, ist_now, download
from desk import v72_plan as base, v56_study, v57_study, v58_data, v59_data
import pandas as pd
import json
import sys

def exclusions():
    doc = json.loads(base.PLAN.read_text())
    names = set(doc['excluded'])
    for c in base.locked().values():
        names.update(r['symbol'][:-3] for r in c['members'])
        names.update(v[:-3] for v in c['aliases'].values())
    for mod in (v56_study,v57_study,v58_data,v59_data):
        for region,_,groups in mod.PANELS.values():
            if region=='IN':
                for tickers in groups.values():
                    names.update(tickers.split())
    return sorted(names)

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
        count = 2 if y=='2019' else 3
        members = []
        for row in ranked.itertuples():
            if row.turnover<(10_000_000 if y=="2019" else 20_000_000) or row.SYMBOL in names or row.ISIN[:7] in issuers:
                continue
            members.append(dict(symbol=row.SYMBOL+'.NS',isin=row.ISIN,turnover=float(row.turnover),
                                basket='ABC'[len(members)%count]))
            names.add(row.SYMBOL)
            issuers.add(row.ISIN[:7])
            if len(members)==10*count:
                break
        ids = audit.identity(members,days[0],links,current)
        if ids['rejected'] or len(members)!=10*count:
            raise ValueError('Invalid roster')
        lists[y] = dict(members=members,aliases=ids['aliases'])
    return lists


from desk.v72 import SETTINGS
from desk.v67_study import funds
from desk.v72 import calendar

DIR = FOLDER/'v73'
PLAN, INPUTS, OUT, PIN = [ROOT/'reports'/f'v73-{s}.json' for s in ('plan','inputs','results','receipt')]


def prices(y):
    return DIR/f'prices-{y}.csv.gz'


def rules():
    deps = [ROOT/'desk'/f'{name}.py' for name in ('v73_plan','v72','v72_plan','v67_feed','v70','v69',
            'v70_plan','v68_plan','v67_study','v64_study','v66_plan','v58','v57_study','v58_data','v59_data')]
    deps.extend([base.PLAN,base.PIN,*[p for y in YEARS for p in formation(y)]])
    return dict(sources={**old.base.protect(),**{str(p.relative_to(ROOT)):digest(p) for p in deps}},
        design='Exclude V7.2 and earlier stock inventory, V5.6-V5.9 candidate text, NSE symbol links and issuer prefixes. No replacements. Same Jan seasoning, June three-day median EQ turnover and tie rules as V7.2. First 30 by year split round-robin into three tens in each of 2021-25 with INR 20m turnover floor. Separate 2019 crash study only, 20 names in two tens with INR 10m formation floor.',
        decision='Exact V7.2 Trend variant. Rank on 127 aligned prior closes using V7.0 price score. Require INR 10m median traded value over 20 closes, momentum from 126 to 21 sessions prior above both zero and NIFTYBEES. Up to five equal 4% slots, unused slots stay in NIFTYBEES, 30% GOLDBEES. No financials or trading during hold. Same V7.2 fill and exit rules, whole-share budgets, INR 100000.',
        tests='Primary first 252 sessions, identical V7.2 ETF calendars. Descriptive 504 sessions and second-year restart when available. Compare NIFTYBEES, 70/30, and liquidity-only ranking. All 15 primary baskets valid and positive at all settings, at least 60% strictly higher net and 50% higher net plus lower maximum drawdown versus each ETF benchmark. Missing and tied never pass. Separate diagnostic with verified archive repairs only. Never promote automatically.',
        adverse='For each window identify worst NIFTYBEES peak-to-trough decline on closes, including prior close. Compare net losses over exactly these dates. Classify index declines of at least 10% as stress. Record worst rolling 21-session net loss and worst day per book. Count distinct windows and group returns by year. Stress windows are assessed after trading, never used to choose positions. 2019 excluded from primary.',
        settings=[list(x) for x in SETTINGS])


def locked():
    x = json.loads(PLAN.read_text())
    if x['rules']!=rules() or x['lists']!=universe(x['excluded']):
        raise ValueError('Study or roster changed')
    return x['lists']


def hashes():
    return {p.name:digest(p) for p in (PLAN,*map(prices,YEARS))}


def fetch():
    early,recent = funds()
    for y,c in locked().items():
        dates = calendar(early if y=='2019' else recent,y)
        symbols = {m['symbol'] for m in c['members']} | set(c['aliases'].values())
        end = str(dates.get('Full',dates['First'])[1][-1].date())
        download(prices(y),symbols,y+'-01-01',end)
        found = set(pd.read_csv(prices(y),usecols=['Symbol']).Symbol)
        print(y,len(found),'series',flush=True)
        if len(found)<10:
            raise ValueError('Insufficient provider response')
    exclusive(INPUTS,dict(created=ist_now().isoformat(),files=hashes()))


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        DIR.mkdir(exist_ok=True)
        excluded = exclusions()
        exclusive(PLAN,dict(created=ist_now().isoformat(),excluded=excluded,lists=universe(excluded),rules=rules()))
        print('Locked',digest(PLAN))
    elif sys.argv[1]=='fetch':
        fetch()
