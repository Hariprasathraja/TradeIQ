"""Freeze before prices, capture sources once, replay without network access."""
import json
import sys
import numpy as np
from desk import v57_study as old
from desk.v56_study import ROOT, digest, exclusive, ist_now
from desk.v58_data import (PANELS, PERIODS, ASOF, MEMBERS, FILES, FACTS, SEC_INDEX, SEC_URL,
                           INDIA_URL, prices, fundamentals, panels)
from desk.v58 import Trial, SETTINGS, evaluate

PLAN, MANIFEST, REPORT, SEAL = [ROOT/'reports'/f'v58-{s}.json'
                                for s in ('plan','inputs','results','receipt')]


def protocol():
    files = list(old.protocol()['hashes'])+['desk/v58.py','desk/v58_data.py','desk/v58_study.py',
                                              'reports/v57-receipt.json']
    return dict(hashes={p:digest(ROOT/p) for p in files},membership=digest(MEMBERS),
        panels=PANELS,periods=PERIODS,asof=ASOF,settings=SETTINGS,
        sources=[SEC_INDEX,SEC_URL,INDIA_URL,'Yahoo Finance adjusted daily prices'],
        universe='First two eligible peers in listed order per sector using V5.7 screens, minimum five sectors. US membership as of 2014-12-31. Require last whole 252-day years and 253 warm-up bars. Step down to minimum only for data exclusions. Financial coverage never selects stocks.',
        fundamentals='US original annual 10-K, same accession and end date, available strictly after filing day. India March accounts from Screener consolidated then standalone. Assume a full year delay and mark provisional because figures may be restated. Available facts expire after 550 days. Missing quality gets neutral rank. Require 75% coverage at each reset.',
        score='Cross-sectional percent ranks. 40% quality (net profit/assets and operating cash flow/assets), 36% momentum (6 and 12 months excluding most recent month), 24% resilience (126-day downside RMS and annual drawdown). Within sector use half the score difference to tilt 50/50, capped at 70/30. Weight sectors inversely to typical downside RMS with multiplier bounded 0.8-1.2 before normalization. 14% per-stock target ceiling.',
        risk='Full portfolio reviewed every 252 sessions. Ignore annual review if all changes below 3 percentage points, skip trades below one point at annual reviews. Only cut 20% of targeted exposure when V5.7 weakness and ETF 20% off its 252-close peak coincide. Restore on V5.7 recovery. No leverage. Scale the higher-volatility side of active vs equal to the lower 126-session volatility at entry. Matched passive then holds. Whole shares and prices can cause tracking error.',
        comparisons='Equal basket, matched initial-risk basket and broad ETF are mandatory. V5.7, V5.8 without quality and V5.8 without severe sales are diagnostics. V5.7 fill model, 100000 local currency, next open or close, volume and doubled cost stress, estimated final exits. Passive full budget reference prints for basket and ETF. Matched uses identical lagged sizing and participation as V5.8. No personal tax or FX.',
        gate='All four panels and all five settings. Require profit, higher full return and lower drawdown than each mandatory comparison, 60% return wins and 50% joint wins per 63/126/252 reset for each, financial coverage, entries and feasible exits. No promotion. History overlaps earlier dates, completeness and surviving stocks create bias.')


def check():
    if json.loads(PLAN.read_text())['protocol'] != json.loads(json.dumps(protocol())):
        raise ValueError('Frozen rules changed.')


def hashes():
    return {p.name:digest(p) for p in [*FILES.values(),FACTS,MEMBERS]}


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
            sources={s:facts[s]['source'] for s in meta['symbols']},
            reduced=int(np.sum(trial.path[252:-1]<1)),runs=runs,passed=all(x['passed'] for x in runs))
        print(name,meta['years'],'years',flush=True)
    return dict(manifest=digest(MANIFEST),panels=result,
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
