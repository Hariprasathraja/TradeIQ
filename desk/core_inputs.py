"""Freeze all screens and trading rules before downloading any held-out prices."""
import json,sys
import pandas as pd
from desk.stock_protocol import ROOT,CACHE,COLUMNS,digest,exclusive,ist_now

DIR=CACHE/'core-stock'
PLAN=ROOT/'reports/core-stock-plan.json'
INPUTS=DIR/'inputs.json'
OUTPUT=ROOT/'reports/core-stock-results.json'
SOURCES=['core_stock','core_inputs','model','v51','v52','engine']
GROUPS={'New':(2016,2019,2025),'Later':(2016,2017,2021),'Earlier':(2013,2014,2018)}
FUNDS=['SBINIFTY50.NS','NIFTYIETF.NS','NIFTY1.NS','NIFTYBETA.NS','BSLNIFTY.NS','QNIFTY.NS']


def code():
    files = ['desk/'+s+'.py' for s in SOURCES]+['risk/charges.py','strategies/indicators.py']
    return {s:digest(ROOT/s) for s in files}


def register():
    earliest={}
    sources={}
    for path in sorted(CACHE.rglob('*.csv.gz')):
        if DIR in path.parents:
            continue
        sources[str(path.relative_to(ROOT))]=digest(path)
        for n,d in pd.read_csv(path,usecols=['Symbol','Date']).groupby('Symbol').Date.min().items():
            earliest[n]=min(earliest.get(n,'9999'),d)
    for path in (ROOT/'data/private').glob('*-*.NS.csv'):
        earliest[path.name.split('-',1)[1][:-4]]='2000'
    if set(earliest).intersection(FUNDS):
        raise ValueError('Fund history already seen.')
    pit=pd.read_csv(ROOT/'data/private/pit_nifty_500.csv')
    listed=set(pd.read_csv(CACHE/'v64/EQUITY_L.csv').SYMBOL)
    groups={}
    assigned=set()
    for label,(year,start,end) in GROUPS.items():
        days=['28','29','30'] if year==2016 else ['26','27','28']
        rows=pd.concat([pd.read_csv(CACHE/'v66'/f'cm{n}JUN{year}bhav.csv') for n in days])
        rows=rows[(rows.SERIES=='EQ') & rows.ISIN.str.startswith('INE') & rows.SYMBOL.isin(listed)]
        ranked=rows.groupby(['SYMBOL','ISIN']).agg(amount=('TOTTRDVAL','median'),days=('SYMBOL','size')).reset_index()
        industry=pit[pit.pit_available_date<=f'{year}-06-30'].sort_values('pit_available_date').drop_duplicates('isin',keep='last')
        rank=ranked[ranked.days==3].merge(industry,left_on='ISIN',right_on='isin').sort_values(['amount','SYMBOL'],ascending=[False,True])
        basket={}
        for row in rank.itertuples():
            s=row.SYMBOL+'.NS'
            if s in assigned or earliest.get(s,'9999')<=f'{end}-12-31':
                continue
            basket[s]=str(row.industry)
            assigned.add(s)
            if len(basket)>=72:
                break
        print(label,len(basket))
        groups[label]=basket
    DIR.mkdir(exist_ok=True)
    exclusive(PLAN,dict(registered=ist_now().isoformat(),hashes=code(),prior=sources,earliest=earliest,
        groups=groups,years=GROUPS,funds=FUNDS,
        sample='NSE June turnover order, prior industry, current listing filter. No prior daily histories in scored periods for the selected symbols in project inventory. Isolated historical exchange snapshots and other names on the same dates can overlap. Survivor and coverage bias.',
        filters='Yahoo adjusted OHLCV. Three prior years warmup. Dates with >= half the downloaded candidates trading. First fund in listed order with >=97% valid scored dates, no >25% daily close discontinuity, >=200 prior valid sessions. Stock eligibility >=97% valid dates, no >40% daily close move during test. Greedy choose 32 minimizing additional missing dates, turnover tie break. Require >=97% retained scoring dates or mark incomplete. Remove gaps without filling, skip new decisions across omitted dates. No price-based substitution after results.',
        strategy='Rs 100000. 70% Nifty 50 ETF target, 30% up to five ranked stocks. Monthly review at first completed close, 5 percentage point ETF tolerance. Below 97% of ETF 200-day mean switch to 40% ETF with no stocks. Recover above 103%. Trailing three ATR stop tightened after close, gap at open, 20 session wait. Top eight entry, top twelve retention, sector and cost checks. No leverage, interest or tax on personal gains.',
        costs='Existing Indian stock and equity ETF delivery models, zero brokerage, 5 bp impact, stamp duty, regulatory charges, DP, GST, STT. Double modeled charges and repeat. 1% prior median liquidity cap on purchases. Full sells including liquidation.',
        gate='Positive cumulative return and strictly higher net return AND smaller daily peak-to-trough loss than ETF, same-stock basket and passive 70/30 in every panel and all independent calendar years, at base and doubled charges. Incomplete panels cannot pass. Paper only.'))


def locked():
    d=json.loads(PLAN.read_bytes())
    if d['hashes']!=code():
        raise ValueError('Changed hybrid code.')
    return d


def collect():
    import yfinance as yf
    doc=locked()
    paths={}
    orders=[('Funds',FUNDS,2011,2025)]+[(k,list(doc['groups'][k]),a-3,b) for k,(_,a,b) in GROUPS.items()]
    for key,names,start,end in orders:
        path=DIR/(key+'.csv.gz')
        if not path.exists():
            frames={}
            for i in range(0,len(names),24):
                chunk=names[i:i+24]
                raw=yf.download(chunk,start=f'{start}-01-01',end=f'{end+1}-01-01',group_by='ticker',
                                auto_adjust=True,threads=4,progress=False,timeout=18)
                for s in chunk:
                    if s in raw.columns.levels[0]:
                        f=raw[s][COLUMNS].dropna(how='all')
                        if len(f)>200:
                            frames[s]=f
            if len(frames)<(1 if key=='Funds' else min(32,len(names))):
                raise ValueError('Insufficient downloads for '+key)
            pd.concat(frames,names=['Symbol','Date']).to_csv(path,mode='x',compression='gzip')
            print(key,len(frames),flush=True)
        paths[key]=digest(path)
    exclusive(INPUTS,dict(stamp=ist_now().isoformat(),plan=digest(PLAN),hashes=paths))


if __name__=='__main__':
    {'register':register,'collect':collect}[sys.argv[1]]()
