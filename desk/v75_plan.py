"""Lock a test on additional issuers before downloading their returns."""
import json
import sys
import pandas as pd
from desk import v73_plan as prior, v74_plan as last
from desk.v73_plan import (ROOT, FOLDER, exclusive, digest, ist_now, formation,
                           parse, audit, SETTINGS, funds, calendar, download)

YEARS = {'2021':3,'2023':2,'2024':3,'2025':3}
DIR = FOLDER/'v75'
PLAN, INPUTS, OUT, PIN = [ROOT/'reports'/f'v75-{s}.json' for s in ('plan','inputs','results','receipt')]


def prices(y):
    return DIR/f'prices-{y}.csv.gz'


def universe():
    previous = json.loads(prior.PLAN.read_text())
    names = set(previous['excluded'])
    issuers = set()
    for c in [*previous['lists'].values(),*json.loads(last.PLAN.read_text())['lists'].values()]:
        names.update(m['symbol'][:-3] for m in c['members'])
        names.update(s[:-3] for s in c['aliases'].values())
        issuers.update(m['isin'][:7] for m in c['members'])
    frames = {y:[last.formation_rows(p) for p in formation(y)] for y in prior.YEARS}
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
                                basket='ABC'[len(members)%YEARS[y]]))
            names.add(r.SYMBOL)
            issuers.add(r.ISIN[:7])
            if len(members)==10*YEARS[y]:
                break
        ids = audit.identity(members,frames[y][0],links,current)
        if ids['rejected'] or len(members)!=10*YEARS[y]:
            raise ValueError('Insufficient new listings for '+y)
        lists[y] = dict(members=members,aliases=ids['aliases'])
    return lists


def rules():
    files = [ROOT/'desk/v75.py',ROOT/'desk/v75_plan.py',last.PLAN,last.PIN]
    return dict(files={**last.rules()['files'],**{str(p.relative_to(ROOT)):digest(p) for p in files}},
        formation='V7.4 screen excluding previous names, aliases and linked issuers. Top 30 by turnover in 2021, 2024 and 2025 and 20 in 2023. Round-robin tens, no replacement.',
        strategy='V7.4 survivors must beat NIFTYBEES in at least four of six non-overlapping 21-session return blocks ending on the signal date. Sort by block wins, then previous rank. Keep up to two 4% targets. Gold fixed at 30%, index gets 62 to 70%.',
        controls='Compare V7.4, V7.4 first two without the new hurdle, NIFTYBEES and passive 70/30. Same V7.4 execution on first 252 sessions and all four cost settings. Calculate net and drawdown change and stock, index and cost attribution.',
        decision='All 11 baskets valid and positive in every setting with 60% higher net and 50% joint wins against both passive controls. Ties and missing comparisons miss. Count dates separately. Historical only. No paper changes.',
        settings=[list(s) for s in SETTINGS])


def locked():
    p = json.loads(PLAN.read_text())
    if p['rules']!=rules() or p['lists']!=universe():
        raise ValueError('V7.5 rules or roster changed')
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
