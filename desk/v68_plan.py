"""Freeze selection, rules and pass criteria before opening held-out daily returns."""
import json
import sys
import pandas as pd
from desk import v66_plan as prior
from desk.v66_plan import ROOT, FOLDER, DATES, audit, exclusive, digest, ist_now, download
from desk.v68 import SETTINGS, CONTROLS

DIR = FOLDER/'v68'
INITIAL = ROOT/'reports/v68-plan.json'
ARCHIVE = ROOT/'reports/v66-archive-plan.json'
PLAN, INPUTS, REPORT, SEAL = [ROOT/'reports'/('v68-'+x+'.json')
    for x in ('amended-plan','inputs','results','receipt')]


def prices(year):
    return DIR/f'holdout-{year}.csv.gz'


def inventory():
    return {str(p.relative_to(ROOT)):digest(p) for p in sorted(FOLDER.rglob('*.csv.gz'))
            if DIR not in p.parents}


def ranked(frames):
    old,*days = frames
    seen = set(zip(old.SYMBOL,old.ISIN.str[:7]))
    quotes = pd.concat(days,keys=range(3),names=['day','row']).reset_index()
    quotes = quotes.loc[[(s,i[:7]) in seen for s,i in zip(quotes.SYMBOL,quotes.ISIN)]]
    ranks = quotes.groupby(['SYMBOL','ISIN'],as_index=False).agg(
        turnover=('TOTTRDVAL','median'),n=('day','nunique'))
    return ranks[ranks.n==3].sort_values(['turnover','SYMBOL'],ascending=[False,True])


def select():
    lists = prior.check()
    files = inventory()
    names = {s[:-3] for p in files for s in pd.read_csv(ROOT/p,usecols=['Symbol']).Symbol.unique()
             if s.endswith('.NS')}
    names.update(m['symbol'][:-3] for c in lists.values() for m in c['members'])
    archived = json.loads(ARCHIVE.read_text())['protocol']['members']
    names.update(m['symbol'][:-3] for group in archived.values() for m in group)
    changes = pd.read_csv(audit.NAMES,encoding='latin1')
    current = pd.read_csv(audit.CURRENT)
    current.columns = current.columns.str.strip()
    frames = {}
    for y,(days,_) in DATES.items():
        frames[y] = []
        for day in days.split():
            f = pd.read_csv(prior.DIR/f'cm{day}{y}bhav.csv')
            frames[y].append(f[f.SERIES.eq('EQ') & f.ISIN.str.startswith('INE',na=False) & f.TOTTRDVAL.gt(0)])
    all_names = pd.concat([*sum(frames.values(),[]),current.rename(columns={'ISIN NUMBER':'ISIN'})],
                          ignore_index=True)[['SYMBOL','ISIN']]
    issuers = set()
    def exclude():
        while True:
            size = len(names),len(issuers)
            issuers.update(all_names.loc[all_names.SYMBOL.isin(names),'ISIN'].str[:7].dropna())
            names.update(all_names.loc[all_names.ISIN.str[:7].isin(issuers),'SYMBOL'].dropna())
            names.update(changes.loc[changes['NEW SYMBOL'].isin(names),'OLD SYMBOL'].dropna())
            names.update(changes.loc[changes['OLD SYMBOL'].isin(names),'NEW SYMBOL'].dropna())
            if size==(len(names),len(issuers)):
                return
    exclude()
    result = {}
    for y,days in frames.items():
        members = []
        for rank,r in enumerate(ranked(days).itertuples(),1):
            if r.SYMBOL in names or r.ISIN[:7] in issuers:
                continue
            members.append(dict(symbol=r.SYMBOL+'.NS',isin=r.ISIN,rank=rank,
                                basket='AB'[len(members)%2],turnover=float(r.turnover)))
            names.add(r.SYMBOL)
            issuers.add(r.ISIN[:7])
            if len(members)==20:
                break
        exclude()
        ids = audit.identity(members,days[0],changes,current)
        if ids['rejected'] or len(members)!=20:
            raise ValueError('Historical identity check failed.')
        result[y] = dict(members=members,aliases=ids['aliases'],end=DATES[y][1])
    return dict(prior_files=files,lists=result)


def rules():
    files = ['desk/v68.py','desk/v68_plan.py','desk/v67.py','desk/v66_study.py',
             'desk/v64_study.py','desk/v65_events.py','desk/v67_history.py','reports/v66-lists.json']
    return json.loads(json.dumps(dict(initial=digest(INITIAL),archive=digest(ARCHIVE),amendment='Before requesting prices exclude all V6.6 archive-only rosters as well.',code={**prior.protect(),**{p:digest(ROOT/p) for p in files}},
        selection='For each V6.6 dated NSE screen in ascending order take the first 20 new issuers by median June turnover, alternating A/B. Exclude earlier price files, V6.6 lists, linked tickers and issuers. No substitutions. Original formation archives, ETF series and cutoffs. This isolates new stock returns, not new market periods.',
        method='Start at 50% index, 20% gold, 30% ten equal target stocks. Every five days after entry use only 20 past closes. Shift the ETF budget to 50/50 if seven names have fallen 10% from their highs and at most three exceed their means. Return to 5:2 if six exceed their means or six gain 3% in five sessions. Recovery takes precedence. Hold between changes. Log subsequent 20-session performance as a diagnostic only.',
        execution='INR 100000. V6.6 cost, funding, lagged capacity and liquidation rules. Same 504 sessions plus 20 prior. No replacing missing names. Archived jump checks outside eligibility. Adjusted prices, equity ETF proxy for gold, personal taxes excluded.',
        gate='All 10 complete baskets, all settings. Positive full net, strictly higher return and smaller maximum drawdown than every control. For each, at least 60% return wins and 50% joint wins across two independent annual restarts, no invalid. No paper promotion.',
        settings=SETTINGS,controls=CONTROLS)))


def locked():
    doc = json.loads(PLAN.read_text())
    if doc['rules']!=rules():
        raise ValueError('Rules changed.')
    return doc['lists']


def hashes():
    return {p.name:digest(p) for p in [PLAN,*map(prices,DATES)]}


def fetch():
    for y,c in locked().items():
        names = {m['symbol'] for m in c['members']}|set(c['aliases'].values())
        download(prices(y),names,y+'-06-01',c['end'])
        if pd.read_csv(prices(y),usecols=['Symbol']).Symbol.nunique()<10:
            raise ValueError('Unreliable provider response.')
    exclusive(INPUTS,dict(created=ist_now().isoformat(),hashes=hashes()))


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        DIR.mkdir(exist_ok=True)
        doc = select()
        print({y:[m['symbol'] for m in c['members']] for y,c in doc['lists'].items()})
        exclusive(PLAN,dict(created=ist_now().isoformat(),rules=rules(),**doc))
    elif sys.argv[1]=='fetch':
        fetch()
