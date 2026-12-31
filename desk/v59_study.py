"""Freeze before prices, capture sources once, replay without network access."""
import json
import sys
import numpy as np
from desk import v58_study as old
from desk.v56_study import ROOT, digest, exclusive, ist_now
from desk.v59_data import (PANELS, PERIODS, ASOF, MEMBERS, FILES, FACTS, SEC_INDEX, SEC_URL,
                           INDIA_URL, prices, fundamentals, panels)
from desk.v59 import Trial, SETTINGS, evaluate

PLAN, MANIFEST, REPORT, SEAL = [ROOT/'reports'/f'v59-{s}.json'
                                for s in ('plan','inputs','results','receipt')]


COVERAGE = FACTS.with_name('v59-coverage.json')


def protocol():
    files = list(old.protocol()['hashes'])+['desk/v59.py','desk/v59_data.py','desk/v59_study.py',
                                             'reports/v58-receipt.json']
    return dict(hashes={p:digest(ROOT/p) for p in files},membership=digest(MEMBERS),
        prior_coverage=digest(COVERAGE),panels=PANELS,periods=PERIODS,asof=ASOF,settings=SETTINGS,
        sources=[SEC_INDEX,SEC_URL,INDIA_URL,'Yahoo Finance adjusted daily prices'],
        universe='New stock lists, unchanged V5.7 quality screens and V5.8 date ranges. First eligible pair per sector, minimum five sectors, require 253 warm-up bars and longest whole years meeting quality thresholds, never select on achieved returns. US membership as of 2014-12-31.',
        quality='Original SEC annual 10-K before signal, same accession, fiscal dates, USD and duration. Prefer NetIncomeLoss then ProfitLoss, operating cash flow then continuing operating cash flow. India March data from Screener with 1-year delay, consolidated then standalone per missing year. Later restatements possible. Missing facts neutral after 550 days. Require 75% at every reset.',
        strategy='Split initial 100000 local currency into 70% full-period ETF and 30% independent stock budget. No market timing. Annual review, one stock per sector using previous V5.8 cross-sectional quality / momentum / downside score 40/36/24. Prefer higher score, ties by list. Use V5.8 relative sector budgets, skip small resizing below 5% of sleeve for retained holdings. If neither peer affordable and liquid, keep sector in cash.',
        liquidity='Prior-close whole shares. Before buying require entire position at most half of daily limit using previous 20-session median volume. Recheck on every partial fill. No forced liquidations for shrinking volume. Up to 5 sessions for normal trades. Reserve last 5 closes for sales, front-load only quantity unlikely to fit remaining days at then-known volume. No uncapped final liquidation. Residual holdings or unfunded sleeves invalidate results.',
        costs='V5.6 fee schedule with ETF-specific STT and US proxy. Apply lagged participation, slippage and impact to every portfolio. Next open or close, base or double costs and 1% participation. Also stress 0.25% participation at next open. Zero cash yield, no personal taxes or FX.',
        benchmarks='Mandatory full ETF, equal stock buy-and-hold and passive 70% ETF / 30% equal stocks. Diagnostics 100% selection, same 70/30 with V5.8 severe cuts on the stock budget, and passive mix scaled to trailing 126-session V5.9 target volatility at entry capped at 100%. Before costs, caps and rounding, realized risk can differ.',
        gate='All four panels and all five settings. Require feasible purchases, complete liquidation, profit, higher full return and smaller maximum drawdown than every mandatory passive benchmark. At each non-overlapping 63/126/252 reset horizon require 60% return wins and 50% joint wins and no invalid comparisons. Overlapping market dates and survivor screens. No automatic promotion.')


def check():
    if json.loads(PLAN.read_text())['protocol'] != json.loads(json.dumps(protocol())):
        raise ValueError('Frozen rules changed.')


def hashes():
    return {p.name:digest(p) for p in [*FILES.values(),FACTS,MEMBERS,COVERAGE]}


def compute():
    check()
    manifest = json.loads(MANIFEST.read_text())
    if manifest['hashes']!=hashes() or manifest['plan']!=digest(PLAN):
        raise ValueError('Price or financial evidence changed.')
    facts = json.loads(FACTS.read_text())
    result = {}
    for name,m,meta in panels():
        if m is None:
            result[name] = dict(**meta,runs=[],passed=False)
            print(name,meta['failures'],flush=True)
            continue
        trial = Trial(m,meta['symbols'],facts)
        runs = [evaluate(trial,setting) for setting in SETTINGS]
        result[name] = dict(**meta,dates=m.dates[253:],audit=trial.audit,
            reduced=int(np.sum(trial.guard[252:-1]<1)),runs=runs,passed=all(x['passed'] for x in runs))
        print(name,meta['years'],'years',flush=True)
    return dict(manifest=digest(MANIFEST),panels=result,coverage=json.loads(COVERAGE.read_text())['stats'],
                passed=len(result)==4 and all(p['passed'] for p in result.values()))


def receipt():
    return {p.name:digest(p) for p in (PLAN,MANIFEST,REPORT)}


def read_results():
    check()
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('Result archive changed.')
    return json.loads(REPORT.read_text())


def main(action):
    if action=='freeze':
        if any(p.exists() for p in [*FILES.values(),FACTS,MANIFEST,REPORT,SEAL]):
            raise ValueError('Existing study data.')
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
        print(digest(PLAN))
    elif action=='fetch':
        check()
        prices()
        fundamentals()
        exclusive(MANIFEST,dict(created=ist_now().isoformat(),plan=digest(PLAN),hashes=hashes()))
    elif action=='study':
        result = compute()
        with REPORT.open('x',encoding='utf8') as f:
            json.dump(result,f,allow_nan=False)
        exclusive(SEAL,receipt())
        print('Passed',result['passed'])
    elif action=='verify':
        if read_results()!=compute():
            raise ValueError('Reproduction failed.')
        print('Exact offline reproduction.')
    else:
        raise ValueError('Use freeze, fetch, study or verify.')


if __name__=='__main__':
    main(sys.argv[1])
