"""Independent, append-only protocol for the ETF-relative experiment."""
import json,sys
import pandas as pd
from desk.core_inputs import ROOT,CACHE,COLUMNS,digest,exclusive,ist_now
from desk import core_inputs as old

DIR=CACHE/'relative-picks'
PLAN=ROOT/'reports/relative-picks-plan.json'
INPUTS=DIR/'inputs.json'
OUTPUT=ROOT/'reports/relative-picks-results.json'
START={'G':2026,'H':2026}
FUNDS=['NIFTY1.NS','QNIFTY.NS']
FALLBACK=['NIFTYBEES.NS']

def candidates(latest):
    pit=pd.read_csv(ROOT/'data/private/pit_nifty_500.csv')
    listed=pd.read_csv(CACHE/'v64/EQUITY_L.csv')
    listed.columns=listed.columns.str.strip()
    dates=pd.to_datetime(listed['DATE OF LISTING'].str.strip(),format='%d-%b-%Y',errors='coerce')
    groups={}
    used=set()
    for key,start in START.items():
        group={}
        for y in (2024,2022,2019,2016,2013):
            days=[26,27,28] if y in (2024,2019,2013) else [28,29,30]
            raw=pd.concat([pd.read_csv(CACHE/'v66'/f'cm{d}JUN{y}bhav.csv') for d in days])
            good=listed[dates<=f'{start-3}-01-01'].SYMBOL
            raw=raw[(raw.SERIES=='EQ') & raw.ISIN.str.startswith('INE') & raw.SYMBOL.isin(good)]
            rank=raw.groupby(['SYMBOL','ISIN']).agg(amount=('TOTTRDVAL','median'),days=('SYMBOL','size')).reset_index()
            prior=pit[pit.pit_available_date<=f'{y}-06-30'].sort_values('pit_available_date').drop_duplicates('isin',keep='last')
            rank=rank[rank.days==3].merge(prior,left_on='ISIN',right_on='isin').sort_values(['amount','SYMBOL'],ascending=[False,True])
            for r in rank.itertuples():
                n=r.SYMBOL+'.NS'
                if n in used or latest.get(n,'0000')>=f'{start}-01-01':
                    continue
                group[n]=str(r.industry)
                used.add(n)
                if len(group)>=38:
                    break
            if len(group)>=38:
                break
        groups[key]=group
    return groups


def hashes():
    return {**old.code(),**{key:digest(ROOT/key) for key in [
        'desk/relative_picks.py','desk/relative_inputs.py','desk/index_study.py','desk/index_core.py','desk/index_inputs.py','desk/v52_data.py','desk/vol_study.py','desk/adaptive_invested.py','desk/volatility.py','desk/vol_inputs.py','desk/adaptive_study.py','desk/core_study.py','desk/core_audit.py',
        'reports/core-stock-plan.json','reports/core-stock-results.json']}}


def freeze():
    latest={}
    for path in CACHE.rglob('*.csv.gz'):
        if DIR in path.parents:
            continue
        for n,d in pd.read_csv(path,usecols=['Symbol','Date']).groupby('Symbol').Date.max().items():
            latest[n]=max(latest.get(n,'0000'),d)
    for path in (ROOT/'data/private').glob('*-*.NS.csv'):
        latest[path.name.split('-',1)[1][:-4]]='2026-12-30'
    groups=candidates(latest)
    if min(map(len,groups.values()))<32:
        raise ValueError('Not enough new histories.')
    DIR.mkdir(exist_ok=True)
    exclusive(PLAN,dict(registered=ist_now().isoformat(),files=hashes(),latest=latest,groups=groups,start=START,
        funds=FUNDS+FALLBACK,
        sample='Disjoint NSE baskets ranked by June turnover in descending roster year order (2024, 2022, 2019, 2016, 2013), 38 per group, last historical industry, listed by start of warmup. Collect from January three years before start, score January of start year through November 30 2026. No earlier daily bars in project matching the scored stock tickers and periods. Prefer ETFs without a scored-date overlap by ticker. Explicitly label previously used ETF histories. Common market dates and isolated roster snapshots may overlap.',
        filter='Dates with at least half the stock names trading. Prefer listed order of ETFs with >=511 aligned warmup bars, >=98% valid scored dates, no >25% daily jump and 20-session median capacity at first signal worth >=INR 10000 at 1% turnover. Require 97% coverage per stock, no >40% daily close change. Select 32 minimizing missing bars, turnover order breaks ties. Require >=97% aligned scored dates. No synthetic bars. Report incomplete panels, listing and coverage bias.',
        strategy='85% ETF target floor at entry. Review every 21 sessions with 42-session holding cap and 3.5 ATR trailing stop, 42-session cooldown. Up to 3 distinct sectors at 5% per name and 0.5% stop risk. Require positive 63 day momentum, 63 and 126 day ETF outperformance, weekly and 200 day uptrends and liquidity. Estimate excess return directly via ridge on non-overlapping completed 42 day blocks. Rank expected edge after switch costs per unit of ATR risk. Whole shares and 2% minimum ticket. Next open execution. No defensive ETF sales.',
        pairs='Equal initial debit in ETF, whole units, idle cash, independent entry and sale costs. Same dates, gap stops at open, intraday stops use ETF closing price with ETF open sensitivity. Count positive net edge separately from portfolio outperformance.',
        controls='Previous quarterly index core, staged hold ETF, hold equal stocks, hold 85% ETF / 15% stocks. Report old panels as reused. Also repeat with no purchase volume cap. 100000 initial cash, whole units, 1% lagged liquidity cap on buys, full sells, final liquidation. Indian Delivery and FundCosts with 5 bp impact per side, zero brokerage, DP and statutory charges. Repeat with double charges. No interest, overhead or income taxes.',
        criteria='Positive return, strictly higher net return and smaller daily max drawdown than all passive benchmarks in each full panel and each complete calendar year under base and double fees. Annual resets from cash. Partial years shown separately. Require stock purchases, positive aggregate paired excess under both exit conventions and more than half of picks beating ETF in full tests. No promotion.'))
    print(PLAN,digest(PLAN),[(k,len(v)) for k,v in groups.items()])


def locked():
    doc=json.loads(PLAN.read_bytes())
    if hashes()!=doc['files']:
        raise ValueError('Registered rules changed.')
    return doc


def collect():
    import yfinance as yf
    doc=locked()
    pins={}
    for key,names in [('Funds',FUNDS+FALLBACK),*doc['groups'].items()]:
        path=DIR/(key+'.csv.gz')
        if not path.exists():
            start=2021 if key=='Funds' else START[key]-3
            frames={}
            for offset in range(0,len(names),24):
                symbols=list(names)[offset:offset+24]
                raw=yf.download(symbols,start=f'{start}-01-01',end='2026-12-01',group_by='ticker',
                                auto_adjust=True,threads=4,progress=False,timeout=18)
                for n in symbols:
                    if n in raw.columns.levels[0]:
                        f=raw[n][COLUMNS].dropna(how='all')
                        if len(f)>200:
                            frames[n]=f
            if not frames:
                raise ValueError('No usable market download.')
            pd.concat(frames,names=['Symbol','Date']).to_csv(path,mode='x',compression='gzip')
            print(key,len(frames),flush=True)
        pins[key]=digest(path)
    exclusive(INPUTS,dict(downloaded=ist_now().isoformat(),plan=digest(PLAN),data=pins))


if __name__=='__main__':
    {'freeze':freeze,'collect':collect}[sys.argv[1]]()
