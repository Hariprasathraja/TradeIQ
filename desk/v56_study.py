"""Write-once V5.6 protocol, input manifest, results and offline verification."""
import json
import sys
import numpy as np
import pandas as pd
from desk.v54_study import ROOT, FOLDER, digest, exclusive, ist_now, COLUMNS
from desk.v54_extension import bounds
from desk.v56 import Market, SETTINGS, evaluate

PLAN, MANIFEST, REPORT, SEAL = (ROOT/'reports'/('v56-'+x+'.json')
                                for x in ('plan', 'inputs', 'results', 'receipt'))
FILES = {r: FOLDER/('v56-'+r+'.csv.gz') for r in ('IN','US')}
# Last date inclusive. Five years in India, 18 in the US, plus a warm-up.
RANGES = {'IN': ['2019-01-01','2026-12-15',5], 'US': ['2005-01-01','2025-12-31',18]}
PANELS = {
    'India A': ('IN', 'NIFTYBEES', {
        'Insurance':'SBILIFE HDFCLIFE ICICIPRULI ICICIGI',
        'Industrial':'KEC APLAPOLLO CGPOWER SIEMENS',
        'Health':'ZYDUSLIFE LAURUSLABS LALPATHLAB GLAND',
        'Retail':'TRENT DMART ABFRL SHOPERSTOP',
        'Cement':'AMBUJACEM ACC DALBHARAT NUVOCO',
        'Gas':'IGL MGL GUJGASLTD GSPL'}),
    'India B': ('IN', 'NIFTYBEES', {
        'Finance':'MUTHOOTFIN BAJAJFINSV HDFCAMC PFC',
        'Technology':'COFORGE LTTS TATACOMM KPITTECH',
        'Metals':'VEDL NMDC HINDCOPPER WELCORP',
        'Consumer':'GODREJIND JYOTHYLAB HATSUN UNITDSPR',
        'Hotels':'INDHOTEL EIHOTEL LEMONTREE CHALET',
        'Agriculture':'COROMANDEL CHAMBLFERT UPL GNFC'}),
    'US A': ('US', 'IVV', {
        'Technology':'MSFT AAPL IBM', 'Health':'JNJ MRK ABT', 'Banks':'JPM WFC BAC',
        'Energy':'XOM CVX COP', 'Staples':'KO PEP PG', 'Industrial':'CAT DE HON'}),
    'US B': ('US', 'VTI', {
        'Technology':'ORCL CSCO INTC', 'Health':'PFE AMGN BMY', 'Finance':'GS MS USB',
        'Retail':'HD LOW TGT', 'Transport':'UNP UPS FDX', 'Utilities':'SO DUK AEP'})
}


def names(region, symbols):
    return [s + ('.NS' if region == 'IN' else '') for s in symbols.split()]


def protocol():
    modules = ['desk/v56.py','desk/v56_study.py','desk/v54_study.py','desk/v54_extension.py',
               'desk/v54.py','desk/v53.py','desk/v52.py','risk/charges.py']
    return dict(hashes={p:digest(ROOT/p) for p in modules}, ranges=RANGES, settings=SETTINGS,
        baskets=PANELS, source='Yahoo daily adjusted OHLC and reported volume. End date inclusive.',
        selection='In listed order accept first two eligible peers per sector, at least five sectors. No returns ranking for universe selection. Require cutoff, 98% individual date coverage against ETF, 97% common, max seven calendar days between bars, valid OHLC, positive volume, absolute close jumps <=30% and opening gaps <=40%. Allow 1e-10 OHLC rounding. Use final full 252-day blocks plus 253 common warm-up bars. Fall back one block at a time to three India or twelve US. Report failures.',
        strategy='Equal sector budgets. Every 63 sessions tilt 65/35 to higher average 126/252 momentum excluding final 21 sessions divided by 63-day downside RMS floored at 0.5%. Every 21 sessions cap at 18% projected annual volatility using trailing 63 sessions and 65% exposure when fewer than 40% are above or at MA200. No risk scaling in Selection.',
        execution='100000 local units, whole adjusted shares, zero cash yield. Prior close sizes, next open or next close, sell first, ignore changes below 1.5% NAV after initial purchase, 5 sessions to fill, 1% or 0.25% of trailing 20-day median volume per day. Equal starting budgets for passive stock basket and full ETF, bought at first execution print with fees within budget and no volume cap. Daily close drawdown including initial cash and estimated terminal sale.',
        costs='Indian delivery, zero brokerage, STT by security type, exchange, GST, SEBI, IPFT, stamp and DP debit. US proxy USD 1 per order. Both include 10bp plus 15bp times square root of order participation divided by 1%, per side. Stress scales all. No personal taxes or FX.',
        gate='Require all four panels and all five settings. Positive net return, strictly higher net return and strictly lower peak-to-trough drawdown than each passive alternative over full sample. At each 63/126/252 nonoverlapping reset horizon require >=60% return wins and >=50% joint wins against each separately. No protected terminal capacity breaches. Selection is diagnostic.',
        limits='New stock histories selected retrospectively from current names. Survivor bias, shared dates, adjusted shares, correlated blocks and reused NIFTYBEES benchmark. Historical holdouts only. No paper or broker writes.')


def check_plan():
    if json.loads(PLAN.read_text())['protocol'] != json.loads(json.dumps(protocol())):
        raise ValueError('Frozen experiment changed.')


def fetch():
    import yfinance as yf
    check_plan()
    for region, path in FILES.items():
        if path.exists():
            continue
        start, end, _ = RANGES[region]
        symbols = sorted({s for r, etf, groups in PANELS.values() if region == r
                          for s in names(r, ' '.join([etf,*groups.values()]))})
        stop = str((pd.Timestamp(end)+pd.Timedelta(days=1)).date())
        raw = yf.download(symbols, start=start, end=stop, interval='1d', progress=False,
                          auto_adjust=True, group_by='ticker', threads=3)
        frames = {s:raw[s][COLUMNS].dropna(how='all') for s in symbols if s in raw.columns.levels[0]}
        missing = [s for s in symbols if s not in frames or frames[s].empty]
        print(region, len(symbols), 'missing', missing)
        if len(missing) > .25*len(symbols) or any(s in missing for r,e,_ in PANELS.values()
                                                  if r==region for s in names(r,e)):
            raise ValueError('Insufficient coverage from provider.')
        pd.concat(frames, names=['Symbol','Date']).to_csv(path,compression='gzip',mode='x')
    exclusive(MANIFEST, dict(created=ist_now().isoformat(), plan=digest(PLAN),
                             hashes={r:digest(p) for r,p in FILES.items()}))


def clean(frame, end, ref=None):
    f = frame.dropna().loc[lambda x:x.Volume > 0]
    if ref is not None:
        f = f.loc[f.index.intersection(ref)]
        if len(f) < .98*len(ref):
            raise ValueError('Coverage below 98%')
    if f.empty or str(f.index[-1].date()) != end:
        raise ValueError('Missing cutoff')
    if f.index.has_duplicates or not f.index.is_monotonic_increasing or (f.index.diff().days > 7).any():
        raise ValueError('Invalid dates or gap above 7 days')
    if not np.isfinite(f.values).all() or f.values.min() <= 0:
        raise ValueError('Invalid values')
    if f.Close.pct_change().abs().max() > .30 or (f.Open/f.Close.shift()-1).abs().max() > .40:
        raise ValueError('Price discontinuity')
    return bounds(f)[0]


def build(data, region, etf, groups, years):
    end = RANGES[region][1]
    count = years*252+253
    key = names(region,etf)[0]
    ref = data[key].dropna().loc[lambda f:f.Volume>0].tail(int(np.ceil(count/.97)))
    frames = {key:clean(ref,end)}
    chosen, skipped = {}, {}
    for group, symbols in groups.items():
        pair = {}
        for name in names(region,symbols):
            try:
                pair[name] = clean(data[name], end, ref.index)
            except (ValueError, KeyError) as err:
                skipped[name] = str(err)
            if len(pair) == 2:
                chosen[group] = list(pair)
                frames.update(pair)
                break
        else:
            skipped[group] = 'Incomplete sector'
    if len(chosen) < 5:
        raise ValueError('Too few sectors '+str(skipped))
    index = ref.index
    for f in frames.values():
        index = index.intersection(f.index)
    if len(index) < max(count,.97*len(ref)):
        raise ValueError('Too few shared dates')
    aligned = {s:clean(f.loc[index[-count:]],end) for s,f in frames.items()}
    return Market(aligned,region), dict(sectors=chosen, skipped=skipped, years=years,
                                      coverage=len(index)/len(ref), etf=key, region=region)


def compute():
    check_plan()
    manifest = json.loads(MANIFEST.read_text())
    if manifest['plan'] != digest(PLAN) or manifest['hashes'] != {r:digest(p) for r,p in FILES.items()}:
        raise ValueError('Input digest mismatch.')
    panels = {}
    for region, path in FILES.items():
        df = pd.read_csv(path, parse_dates=['Date']).set_index('Date')
        data = {s:f[COLUMNS] for s,f in df.groupby('Symbol')}
        for name, (r, etf, groups) in PANELS.items():
            if r != region:
                continue
            failures = {}
            for years in range(RANGES[r][2], 2 if r=='IN' else 11, -1):
                try:
                    market, info = build(data,r,etf,groups,years)
                except ValueError as error:
                    failures[str(years)] = str(error)
                    continue
                print(name, years, 'blocks', flush=True)
                panels[name] = dict(**info, failures=failures, dates=market.dates[253:],
                                    runs=[evaluate(market, setting) for setting in SETTINGS])
                break
            else:
                print(name, 'excluded', failures)
                panels[name] = dict(failures=failures, runs=[])
    passed = all(len(p['runs']) == len(SETTINGS) and all(x['passed'] for x in p['runs'])
                 for p in panels.values())
    return dict(manifest=digest(MANIFEST), panels=panels, passed=passed)


def receipt():
    return {p.name:digest(p) for p in (PLAN,MANIFEST,REPORT)}


def main(action):
    if action == 'freeze':
        if any(p.exists() for p in [*FILES.values(), MANIFEST, REPORT, SEAL]):
            raise ValueError('Existing inputs or results.')
        exclusive(PLAN, dict(created=ist_now().isoformat(), protocol=protocol()))
        print(digest(PLAN))
    elif action == 'fetch':
        fetch()
    elif action == 'study':
        result = compute()
        with REPORT.open('x', encoding='utf8') as file:
            json.dump(result, file, allow_nan=False)
        exclusive(SEAL, receipt())
        print('Pass:', result['passed'])
    elif action == 'verify':
        if receipt() != json.loads(SEAL.read_text()) or compute() != json.loads(REPORT.read_text()):
            raise ValueError('Reproduction failed.')
        print('Exact offline reproduction.')
    else:
        raise ValueError('Use freeze, fetch, study or verify.')


if __name__ == '__main__':
    main(sys.argv[1])
