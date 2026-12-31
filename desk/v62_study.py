"""Freeze, collect and score V6.2 independently of both paper portfolios."""
import json
import sys
import numpy as np
import pandas as pd

from desk import v59_study as old
from desk.v56 import SETTINGS
from desk.v56_study import ROOT,FOLDER,COLUMNS,clean,names,digest,exclusive,ist_now
from desk.v57_study import build,MEMBERS
from desk.v59_data import ASOF,PERIODS,fetch_facts
from desk.v62 import Diversified,study

PLAN,MANIFEST,REPORT,SEAL = [ROOT/'reports'/f'v62-{k}.json' for k in ('plan','inputs','results','receipt')]
FILES = {k:FOLDER/f'v62-{k}.csv.gz' for k in PERIODS}
FACTS = FOLDER/'v62-facts.json'
GOLD = {'IN':['GOLDBEES.NS','GOLDSHARE.NS','QGOLDHALF.NS'],'US':['IAU','GLD']}
LISTS = """India I|IN|NIFTYBEES|Tyres: CEATLTD APOLLOTYRE JKTYRE MRF|Specialty: NAVINFLUOR SRF FLUOROCHEM AARTIIND|Paints: BERGEPAINT KANSAINER AKZOINDIA INDIGOPNTS|Batteries: EXIDEIND ARE&M HBLENGINE EVERREADY|Pipes: ASTRAL SUPREMEIND FINPIPE PRINCEPIPE|IT: CYIENT ZENSARTECH BSOFT SONATSOFTW
India J|IN|NIFTYBEES|Banks: FEDERALBNK KARURVYSYA CUB SOUTHBANK|Apparel: PAGEIND ARVIND KPRMILL GOKEX|Ceramics: KAJARIACER CERA SOMANYCERA HSIL|Sugar: BALRAMCHIN TRIVENI EIDPARRY DALMIASUG|Paper: JKPAPER WSTCSTPAPR TNPL SESHAPAPER|Pharma: AJANTPHARM NATCOPHARM IPCALAB GLENMARK
US I|US|IVV|Asset management: BEN AMP IVZ AMG|Technology: ACN CTSH CRM ADSK|Biotech: GILD BIIB REGN VRTX|Builders: DHI LEN PHM|Defense: GD LMT TXT|Energy infrastructure: KMI WMB OKE
US J|US|IVV|Exchanges: ICE CME NDAQ|Freight: EXPD CHRW PCAR|Tobacco: MO PM|Telecom: VZ T CMCSA|Building materials: VMC MLM MAS|Health: UNH HUM UHS"""
PANELS = {}
for line in LISTS.splitlines():
    key,region,etf,*groups = line.split('|')
    PANELS[key] = [region,etf,dict(g.split(': ') for g in groups)]


def protocol():
    base = old.protocol()
    return dict(hashes={**base['hashes'],**{k:digest(ROOT/k) for k in
                ['desk/v62.py','desk/v62_study.py','reports/v59-receipt.json']}},
        membership=digest(MEMBERS),panels=PANELS,periods=PERIODS,gold=GOLD,settings=SETTINGS,
        quality=base['quality'],sources=base['sources'],liquidity=base['liquidity'],
        selection='New stock candidates outside V5.6 through V5.9 lists. V5.7 data quality and first eligible pairs. Longest whole years first. First qualifying gold ETF per region in listed order. Gold must share at least 98% of index dates. US membership as of 2014-12-31. Dates, index funds and gold history may overlap prior work.',
        rule='50% equity index ETF, 20% gold ETF and 30% annual V5.9 selection. Budgets drift independently. Keep incumbent when peer score advantage is at most 0.10 and incumbent can meet whole-share and liquidity rules. No timing, leverage or interest.',
        costs=base['costs']+' Gold uses equity ETF fee proxy including small extra sell charge in India. Max drawdown starts at original cash and uses daily marked value after charges already paid, with actual modeled terminal liquidation.',
        controls='V5.9 and no-buffer gold version for diagnostics. Required benchmarks are buy and hold equity ETF, equal stocks, passive 70/30, passive 80 index / 20 gold, passive 50 index / 20 gold / 30 equal stocks.',
        gate='All four panels, five settings. Funded entry and full exit, at least 75% financial coverage on each quarterly reset, profit and strict full return and drawdown wins against every required benchmark. Nonoverlapping fresh starts at 63/126/252 sessions need 60% return wins, 50% joint wins and zero invalid comparisons at every horizon. No promotion.')


def check():
    if json.loads(PLAN.read_text())['protocol']!=json.loads(json.dumps(protocol())):
        raise ValueError('Frozen study rules changed.')


def prices():
    import yfinance as yf
    for r,path in FILES.items():
        if path.exists():
            continue
        start,end,_,_ = PERIODS[r]
        symbols = sorted({s for region,e,g in PANELS.values() if region==r
                          for s in names(r,' '.join([e,*g.values()]))}|set(GOLD[r]))
        raw = yf.download(symbols,start=start,end=str((pd.Timestamp(end)+pd.Timedelta(days=1)).date()),
                          group_by='ticker',progress=False,auto_adjust=True,threads=3,timeout=15)
        frames = {s:raw[s][COLUMNS].dropna(how='all') for s in symbols if s in raw.columns.levels[0]}
        missing = [s for s in symbols if s not in frames or frames[s].empty]
        print(r,'missing',missing,flush=True)
        if (len(missing)>.30*len(symbols) or all(s in missing for s in GOLD[r])
                or any(names(r,e)[0] in missing for rr,e,g in PANELS.values() if r==rr)):
            raise ValueError('Feed incomplete.')
        pd.concat(frames,names=['Symbol','Date']).to_csv(path,compression='gzip',mode='x')


def panels():
    history = pd.read_csv(MEMBERS).sort_values('date')
    member = history.loc[history.date<=ASOF].iloc[-1]
    for r,path in FILES.items():
        df = pd.read_csv(path,parse_dates=['Date']).set_index('Date')
        data = {s:f[COLUMNS] for s,f in df.groupby('Symbol')}
        members = set(member.tickers.split(',')) if r=='US' else None
        _,end,high,low = PERIODS[r]
        for key,(region,etf,groups) in PANELS.items():
            if region!=r:
                continue
            failures = {}
            index = names(r,etf)[0]
            for years in range(high,low-1,-1):
                ref = data[index].dropna().loc[lambda f:f.Volume>0].tail(int(np.ceil((253+252*years)/.97)))
                for fund in GOLD[r]:
                    try:
                        if fund not in data:
                            raise ValueError('Missing gold history.')
                        gold = clean(data[fund],end,ref.index)
                        # Trim the index to gold trading sessions before sector screening.
                        common = data[index].loc[data[index].index.intersection(data[fund].dropna().loc[lambda f:f.Volume>0].index)]
                        market,meta = build({**data,index:common},r,etf,groups,years,members)
                        dates = pd.to_datetime(market.dates)
                        if not dates.isin(gold.index).all():
                            raise ValueError('Insufficient aligned gold dates.')
                        gold = clean(gold.loc[dates],end)
                    except ValueError as exc:
                        failures[f'{years} {fund}'] = str(exc)
                        continue
                    if r=='US' and member.date>=market.dates[253]:
                        raise ValueError('Membership after test start.')
                    symbols = [s for pair in meta['sectors'].values() for s in pair]
                    yield key,market,gold,dict(**meta,symbols=symbols,gold=fund,failures=failures)
                    break
                else:
                    continue
                break
            else:
                yield key,None,None,dict(region=r,failures=failures,symbols=[])


def hashes():
    return {p.name:digest(p) for p in [*FILES.values(),FACTS,MEMBERS]}


def compute():
    check()
    manifest = json.loads(MANIFEST.read_text())
    if manifest['hashes']!=hashes() or manifest['plan']!=digest(PLAN):
        raise ValueError('Study inputs changed.')
    facts = json.loads(FACTS.read_text())
    results = {}
    for key,m,gold,meta in panels():
        if m is None:
            results[key] = dict(**meta,runs=[],passed=False)
            continue
        trial = Diversified(m,meta['symbols'],facts,gold)
        runs = [study(trial,setting) for setting in SETTINGS]
        results[key] = dict(**meta,runs=runs,dates=m.dates[253:],audit=trial.audit,
                            passed=all(r['passed'] for r in runs))
        print(key,meta['years'],results[key]['passed'],flush=True)
    return dict(manifest=digest(MANIFEST),panels=results,passed=len(results)==4 and all(p['passed'] for p in results.values()))


def receipt():
    return {p.name:digest(p) for p in (PLAN,MANIFEST,REPORT)}


def read_results():
    check()
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('Study receipt changed.')
    return json.loads(REPORT.read_text())


def main(action):
    if action=='freeze':
        from desk import v56_study,v57_study,v58_data,v59_data
        for r,e,groups in PANELS.values():
            prior = {s for mod in (v56_study,v57_study,v58_data,v59_data)
                     for rr,_,g in mod.PANELS.values() if rr==r for xs in g.values() for s in xs.split()}
            overlap = set(' '.join(groups.values()).split())&prior
            if overlap:
                raise ValueError(str(overlap))
        if any(p.exists() for p in [*FILES.values(),FACTS,MANIFEST,REPORT,SEAL]):
            raise ValueError('Inputs already present.')
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
        print('Frozen',digest(PLAN))
    elif action=='fetch':
        check()
        prices()
        instruments = []
        for key,m,gold,meta in panels():
            instruments.extend(meta['symbols'])
            print(key,meta.get('gold'),meta.get('years'),meta['symbols'],flush=True)
        if not instruments:
            raise ValueError('No qualifying panels.')
        if not FACTS.exists():
            folder = FOLDER/'v62-companies'
            folder.mkdir(exist_ok=True)
            facts = fetch_facts(instruments,folder)
            if not any(x['rows'] for x in facts.values()):
                raise ValueError('No usable annual reports.')
            exclusive(FACTS,facts)
        exclusive(MANIFEST,dict(created=ist_now().isoformat(),plan=digest(PLAN),hashes=hashes()))
    elif action=='run':
        data = compute()
        with REPORT.open('x',encoding='utf8') as f:
            json.dump(data,f,allow_nan=False)
        exclusive(SEAL,receipt())
    elif action=='verify':
        if compute()!=read_results():
            raise ValueError('Offline replay differs.')
        print('Verified replay')
    else:
        raise ValueError(action)


if __name__=='__main__':
    main(sys.argv[1])
