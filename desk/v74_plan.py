"""Lock a test on additional issuers before downloading their returns."""
import json
import sys
import pandas as pd
from desk import v73_plan as prior, v73_extra
from desk.v73_plan import (ROOT, FOLDER, exclusive, digest, ist_now, formation,
                           parse, audit, SETTINGS, funds, calendar, download)

YEARS = ('2021','2023','2024','2025')
DIR = FOLDER/'v74'
PLAN, INPUTS, OUT, PIN = [ROOT/'reports'/f'v74-{s}.json' for s in ('plan','inputs','results','receipt')]


def prices(y):
    return DIR/f'prices-{y}.csv.gz'


def formation_rows(p):
    if p.suffix=='.zip':
        f = parse(p.read_bytes(),pd.Timestamp(p.stem)).reset_index().rename(columns={
            'TckrSymb':'SYMBOL','TtlTrfVal':'TOTTRDVAL','SctySrs':'SERIES'})
    else:
        f = pd.read_csv(p)
        if set(f.TIMESTAMP.str.strip().str.upper().str.replace('-',''))!={p.name[2:11]}:
            raise ValueError('Mismatched formation date')
    return f[f.SERIES.eq('EQ') & f.ISIN.str.startswith('INE',na=False) & f.TOTTRDVAL.gt(0)]


def universe():
    previous = json.loads(prior.PLAN.read_text())
    names = set(previous['excluded'])
    issuers = set()
    for c in previous['lists'].values():
        names.update(m['symbol'][:-3] for m in c['members'])
        names.update(s[:-3] for s in c['aliases'].values())
        issuers.update(m['isin'][:7] for m in c['members'])
    frames = {y:[formation_rows(p) for p in formation(y)] for y in prior.YEARS}
    links = pd.read_csv(audit.NAMES,encoding='latin1')
    current = pd.read_csv(audit.CURRENT)
    current.columns = current.columns.str.strip()
    all_rows = pd.concat([*sum(frames.values(),[]),current.rename(columns={'ISIN NUMBER':'ISIN'})])
    lists = {}
    for y in YEARS:
        while True:
            n = len(names)+len(issuers)
            issuers.update(all_rows.loc[all_rows.SYMBOL.isin(names),'ISIN'].str[:7].dropna())
            names.update(all_rows.loc[all_rows.ISIN.str[:7].isin(issuers),'SYMBOL'].dropna())
            names.update(links.loc[links['OLD SYMBOL'].isin(names),'NEW SYMBOL'].dropna())
            names.update(links.loc[links['NEW SYMBOL'].isin(names),'OLD SYMBOL'].dropna())
            if len(names)+len(issuers)==n:
                break
        members = []
        for r in prior.old.prev.ranked(frames[y]).itertuples():
            if r.turnover<20_000_000 or r.SYMBOL in names or r.ISIN[:7] in issuers:
                continue
            members.append(dict(symbol=r.SYMBOL+'.NS',isin=r.ISIN,turnover=float(r.turnover),
                                basket='AB'[len(members)%2]))
            names.add(r.SYMBOL)
            issuers.add(r.ISIN[:7])
            if len(members)==20:
                break
        ids = audit.identity(members,frames[y][0],links,current)
        if ids['rejected'] or len(members)!=20:
            raise ValueError('Insufficient new listings for '+y)
        lists[y] = dict(members=members,aliases=ids['aliases'])
    return lists


def rules():
    files = [ROOT/'desk/v74.py',ROOT/'desk/v74_plan.py',prior.PLAN,prior.PIN,v73_extra.SEAL,
             audit.NAMES,audit.CURRENT]
    return dict(files={**prior.rules()['sources'],**{str(p.relative_to(ROOT)):digest(p) for p in files}},
        formation='V7.3 seasoning and INR 20m median turnover. Exclude earlier rosters and linked names and issuers. First 20 per year in 2021, 2023, 2024, 2025 alternating A/B. Insufficient 2022 names. No replacements.',
        signal='Keep only V7.3 picks beating NIFTYBEES on average across all negative index days in the prior 126 aligned daily returns. At least 20 down days required. Return rejected 4% slots to index. No substitutions.',
        test='First 252 sessions on V7.3 calendar. Same costs, fills and liquidation. All eight valid and positive, at least 60% strictly higher net and 50% joint wins vs each ETF benchmark in each scenario. Missing or tied count as misses. Compare V7.3 separately. Reused baskets are diagnostic only. No paper change.',
        risk='Zero-target Sortino using arithmetic mean daily return divided by root mean squared negative returns across all sessions times sqrt(252). Undefined when downside is zero. Attribute net gap to stock and index gross gains and extra costs, gold unchanged.',
        settings=[list(s) for s in SETTINGS])


def locked():
    p = json.loads(PLAN.read_text())
    if p['rules']!=rules() or p['lists']!=universe():
        raise ValueError('V7.4 rules or roster changed')
    return p['lists']


def hashes():
    return {p.name:digest(p) for p in [PLAN,*map(prices,YEARS)]}


def fetch():
    _,recent = funds()
    for y,c in locked().items():
        _,days = calendar(recent,y)['First']
        symbols = {m['symbol'] for m in c['members']} | set(c['aliases'].values())
        download(prices(y),symbols,y+'-01-01',str(days[-1].date()))
        if pd.read_csv(prices(y),usecols=['Symbol']).Symbol.nunique()<10:
            raise ValueError('Insufficient data for '+y)
    exclusive(INPUTS,dict(created=ist_now().isoformat(),files=hashes()))


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        DIR.mkdir(exist_ok=True)
        exclusive(PLAN,dict(created=ist_now().isoformat(),lists=universe(),rules=rules()))
        print('Locked',digest(PLAN))
    elif sys.argv[1]=='fetch':
        fetch()
