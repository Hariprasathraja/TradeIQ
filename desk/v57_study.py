"""Frozen V5.7 cross-market study. All files are local and write-once."""
import io
import json
import sys
import zipfile
import numpy as np
import pandas as pd
from desk import v56_study as old
from desk.v56_study import ROOT, FOLDER, COLUMNS, names, clean, digest, exclusive, ist_now
from desk.v56 import Market, SETTINGS
from desk.v57 import Trial, evaluate, rebounds

PLAN, MANIFEST, REPORT, SEAL = [ROOT/'reports'/f'v57-{s}.json'
                                for s in ('plan','inputs','results','receipt')]
FILES = {r:FOLDER/f'v57-{r}.csv.gz' for r in ('IN','US','AX')}
MEMBERS = FOLDER/'v57-members.csv'
MEMBERS_URL = 'https://raw.githubusercontent.com/fja05680/sp500/master/S%26P%20500%20Historical%20Components%20%26%20Changes%20%28Updated%29.csv'
ARCHIVE = 'https://api.kaggle.com/v1/datasets/download/camnugent/sandp500'
PERIODS = {'IN':['2019-01-01','2026-12-15',5,3],
           'US':['2008-01-01','2025-12-31',15,12],
           'AX':['2013-02-08','2018-02-07',3,3]}
ASOF = {'US':'2010-01-01','AX':'2014-02-20'}
LISTS = """India C|IN|NIFTYBEES|Finance: MOTILALOFS IIFL JMFINANCIL ANGELONE|Water: WABAG IONEXCH KSB WPIL|Textiles: GARFIBRES RUPA LUXIND RAYMOND|Cables: FINCABLES KEI POLYCAB RRKABEL|Pharma: FDC NEULANDLAB CAPLIPOINT MARKSANS|Food: HERITGFOOD PARAGMILK DODLA TASTYBITE
India D|IN|NIFTYBEES|Private banks: RBLBANK IDFCFIRSTB BANDHANBNK YESBANK|Auto parts: TIINDIA SUBROS LUMAXIND GABRIEL|Technology: ZENTEC NEWGEN INTELLECT ROUTE|Steel: JSL JINDALSAW MAHSEAMLES JTLIND|Chemicals: ALKYLAMINE FINEORG VINATIORGA CLEAN|Healthcare: METROPOLIS NH KIMS ASTERDM
US C|US|IVV|Technology: QCOM TXN ADI|Insurance: AFL ALL TRV|Industrial: EMR ITW ETN|Retail: WMT COST KR|Energy: SLB HAL OXY|Healthcare: MDT SYK BDX
US D|US|IVV|Consumer: MCD SBUX YUM|Software: ADBE INTU PAYX|Capital markets: BLK SCHW TROW|Materials: NUE FCX APD|Defense: NOC BA RTX|Utilities: EXC ED XEL
US archive|AX|SPY|Agriculture: MON MOS CF|Biotech: CELG GILD BIIB|Health: AET UNH HUM|Retail: TIF JWN M|Media: TWX DIS CMCSA|Defense: COL LMT GD"""
PANELS = {}
for line in LISTS.splitlines():
    label, region, benchmark, *entries = line.split('|')
    PANELS[label] = [region,benchmark,dict(entry.split(': ') for entry in entries)]


def protocol():
    files = list(old.protocol()['hashes'])+['desk/v57.py','desk/v57_study.py','reports/v56-receipt.json']
    return dict(hashes={p:digest(ROOT/p) for p in files}, panels=PANELS, periods=PERIODS,
        membership=MEMBERS_URL, asof=ASOF, archive=ARCHIVE, scenarios=SETTINGS,
        development='V5.6 four baskets only. Changed two weak weekly readings to eight weak closes in ten. No performance selection on new data.',
        sample='First two qualifying stocks per sector in listed order. Minimum five sectors. US membership on or before anchor dates. Yahoo adjusted prices for IN and US. Supplement AX uses archived price-only Kaggle sample and Yahoo unadjusted SPY. Require end date, V5.6 quality thresholds, last whole 252-session years with 253 warm-up, step down to stated minimum. Report exclusions and missing panels.',
        rule='Set initial 60/40 weights per equal sector from prior V5.6 momentum score and let shares drift. Cut to 70% on current weakness plus at least 8 weak closes in 10 with no intervening recovery. Weak requires ETF under 96% of MA200 and under MA50 and under 40% of stocks meeting MA200. Restore fully when ETF meets MA50 or breadth reaches 55%. Resize original share mix at each state change.',
        execution='V5.6 fee model, India delivery and US proxy, 100000 local units. Prior close sized whole shares. Next open or next close, sell first, five sessions maximum or until reversal. Zero interest. Estimated final sale. No personal tax or FX. 1% prior 20-day median cap, 0.25% stress. All modeled costs doubled in two settings.',
        comparisons='Passive basket and ETF with full entry capacity, original V5.6, same entry without guard, and equal 80% basket plus idle cash at entry. All reset windows get fresh capital. Recovery diagnostics use first 63 sessions after restoration, drop partial and overlapping windows.',
        gate='All four main panels, all five settings. Require positive full net return and both higher return and lower maximum drawdown than each passive alternative, at least 60% return wins and 50% joint wins per 63/126/252 horizon vs each. Require V5.7 fills and feasible terminal volume. Report AX separately regardless of outcome.',
        limitations='Historical stock holdouts, reused benchmarks and overlapping dates. Current Indian names. US start membership plus retrospective completeness filters, AX includes later acquisitions but misses earlier failures and dividends. No live trading.')


def check():
    if json.loads(PLAN.read_text())['protocol'] != json.loads(json.dumps(protocol())):
        raise ValueError('V5.7 protocol or implementation changed.')


def download(url):
    import requests
    response = requests.get(url,timeout=60)
    response.raise_for_status()
    return response.content


def archive(symbols):
    raw = zipfile.ZipFile(io.BytesIO(download(ARCHIVE)))
    f = pd.read_csv(raw.open('all_stocks_5yr.csv'), parse_dates=['date'])
    f.columns = f.columns.str.title()
    f = f[f.Name.isin(symbols)].set_index('Date')
    return {s:g[COLUMNS].sort_index() for s,g in f.groupby('Name')}


def fetch():
    import yfinance as yf
    check()
    if not MEMBERS.exists():
        body = download(MEMBERS_URL)
        if not {'date','tickers'} <= set(pd.read_csv(io.BytesIO(body),nrows=2).columns):
            raise ValueError('Invalid historical membership file.')
        with MEMBERS.open('xb') as file:
            file.write(body)
    for r,path in FILES.items():
        if path.exists():
            continue
        start,end,_,_ = PERIODS[r]
        instruments = sorted({s for region,etf,groups in PANELS.values() if region==r
                              for s in names(r,' '.join([etf,*groups.values()]))})
        required = {names(r,e)[0] for region,e,g in PANELS.values() if region==r}
        tickers = instruments if r!='AX' else sorted(required)
        raw = yf.download(tickers,start=start,end=str((pd.Timestamp(end)+pd.Timedelta(days=1)).date()),
                          auto_adjust=r!='AX',group_by='ticker',threads=3,progress=False)
        frames = {s:raw[s][COLUMNS].dropna(how='all') for s in tickers if s in raw.columns.levels[0]}
        if r=='AX':
            frames.update(archive(instruments))
        missing = [s for s in instruments if s not in frames or frames[s].empty]
        print(r,'unavailable',missing,flush=True)
        if required.intersection(missing) or len(missing)>.35*len(instruments):
            raise ValueError('Incomplete source.')
        pd.concat(frames,names=['Symbol','Date']).to_csv(path,compression='gzip',mode='x')
    exclusive(MANIFEST,dict(created=ist_now().isoformat(),plan=digest(PLAN),hashes=hashes()))


def hashes():
    return {f.name:digest(f) for f in [*FILES.values(),MEMBERS]}


def build(data,r,etf,groups,years,members):
    end = PERIODS[r][1]
    count = 253 + 252*years
    key = names(r,etf)[0]
    ref = data[key].dropna().loc[lambda f:f.Volume>0].tail(int(np.ceil(count/.97)))
    frames = {key:clean(ref,end)}
    chosen, skipped = {}, {}
    for sector,symbols in groups.items():
        pair = {}
        for symbol in names(r,symbols):
            if members is not None and symbol not in members:
                skipped[symbol] = 'Missing from historical membership'
                continue
            if symbol not in data:
                skipped[symbol] = 'No history'
                continue
            try:
                pair[symbol] = clean(data[symbol],end,ref.index)
            except ValueError as err:
                skipped[symbol] = str(err)
            if len(pair)==2:
                frames.update(pair)
                chosen[sector] = list(pair)
                break
        else:
            skipped[sector] = 'No eligible pair'
    if len(chosen)<5:
        raise ValueError('Too few sectors '+str(skipped))
    dates = ref.index
    for frame in frames.values():
        dates = dates.intersection(frame.index)
    if len(dates)<max(count,.97*len(ref)):
        raise ValueError('Insufficient common dates')
    aligned = {s:clean(f.loc[dates[-count:]],end) for s,f in frames.items()}
    market = Market(aligned,'IN' if r=='IN' else 'US')
    return market,dict(region=r,years=years,etf=key,skipped=skipped,sectors=chosen,coverage=len(dates)/len(ref))


def compute():
    check()
    manifest = json.loads(MANIFEST.read_text())
    if manifest['hashes']!=hashes() or manifest['plan']!=digest(PLAN):
        raise ValueError('Inputs changed.')
    membership = pd.read_csv(MEMBERS).sort_values('date')
    panels = {}
    for r,path in FILES.items():
        df = pd.read_csv(path,parse_dates=['Date']).set_index('Date')
        data = {s:f[COLUMNS] for s,f in df.groupby('Symbol')}
        members,asof = None,None
        if r in ASOF:
            row = membership[membership.date<=ASOF[r]].iloc[-1]
            members,asof = set(row.tickers.split(',')),row.date
        for name,(region,etf,groups) in PANELS.items():
            if r!=region:
                continue
            failures = {}
            panels[name] = dict(region=r,failures=failures,runs=[],passed=False)
            for years in range(PERIODS[r][2],PERIODS[r][3]-1,-1):
                try:
                    m,meta = build(data,r,etf,groups,years,members)
                except ValueError as err:
                    failures[str(years)] = str(err)
                    continue
                if asof and asof>=m.dates[253]:
                    raise ValueError('Constituents after test start.')
                t = Trial(m)
                runs = [evaluate(t,setting) for setting in SETTINGS]
                panels[name] = dict(**meta,asof=asof,failures=failures,dates=m.dates[253:],
                    reduced=int(np.sum(t.path[252:-1]<1)),runs=runs,passed=all(x['passed'] for x in runs),
                    recoveries=rebounds(t,runs[0]['curves']))
                break
            print(name,panels[name].get('years',failures),flush=True)
    return dict(manifest=digest(MANIFEST),panels=panels,
                passed=all(p['passed'] for p in panels.values() if p['region']!='AX'))


def receipt():
    return {p.name:digest(p) for p in (PLAN,MANIFEST,REPORT)}


def read_results():
    check()
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('Study receipt changed.')
    return json.loads(REPORT.read_text())


def main(action):
    if action=='freeze':
        if any(p.exists() for p in [*FILES.values(),MEMBERS,MANIFEST,REPORT,SEAL]):
            raise ValueError('Existing study data.')
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
        print(digest(PLAN))
    elif action=='fetch':
        fetch()
    elif action=='study':
        result = compute()
        with REPORT.open('x',encoding='utf8') as f:
            json.dump(result,f,allow_nan=False)
        exclusive(SEAL,receipt())
        print('Main pass',result['passed'])
    elif action=='verify':
        if read_results()!=compute():
            raise ValueError('Reproduction failed.')
        print('Exact offline reproduction.')
    else:
        raise ValueError('Use freeze, fetch, study or verify.')


if __name__=='__main__':
    main(sys.argv[1])
