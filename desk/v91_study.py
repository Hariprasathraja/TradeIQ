"""Pre-registered V9.1 study. Reuse locked V9 forecasts and the identical execution engine."""
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from desk import v90_forward as fw, v91_signals as sig
from desk.v90_view import load as baseline
from desk.stock_protocol import ROOT, digest, exclusive, ist_now

s, book, ml = fw.study, fw.book, fw.ml
DIRECTORY = ROOT / 'reports'
PLAN = DIRECTORY / 'v91-plan.json'
REPORT = DIRECTORY / 'v91-results.json'
AMENDMENT = DIRECTORY / 'v91-data-check.json'
ARCHIVE = DIRECTORY / 'v90-forecasts.csv'
CONTROLS = (book.PASSIVE, book.MIX, book.FLAT)
PORTFOLIOS = (*sig.METHODS, *CONTROLS)
FILES = ('daily', 'trades', 'signals', 'calibration', 'rolling', 'pairs')


def path(key):
    return DIRECTORY / ('v91-' + key + '.csv')


def signature():
    result = baseline()
    if digest(ARCHIVE) != result['forecasts']:
        raise ValueError('V9.0 forecasts changed.')
    return {str(p.relative_to(ROOT)): digest(p) for p in
            (s.PLAN, s.REPORT, ARCHIVE, Path(__file__), Path(sig.__file__))}


def register():
    exclusive(PLAN, dict(stamp=ist_now().isoformat(), hashes=signature(), windows=s.WINDOWS,
        candidate=sig.COMBINED, diagnostics=[sig.SCALE, sig.STABLE], controls=CONTROLS,
        data='Reused V9.0 dates, watchlist, screens, anchored forecasts and execution engine. Standard and exact IDs.',
        rules='Estimate realized excess on raw forecasts through zero, averaging cross-products by month. '
              'Latest 12 active complete months ending strictly BEFORE decision, minimum 4. Restrict slope to [0,1], '
              'zero until ready. Suppress positive forecasts outside the prior V9.0 top ten. '
              'Use the resulting signal for the model rank and cost test. All V9.0 trade and risk rules retained.',
        forecast='Monthly mean absolute error across stocks on identical active months after warmup. Compare '
                 'raw, resized and zero predictions. Report top four raw predictions on the same names.',
        costs='V9.0 estimated delivery, slippage and final sale charges. Re-simulate at twice all charges. '
              'Whole units. No personal taxes, interest or account overhead.',
        test='Full period and both complete calendar years, INR 100000 per reset, both cost and ID tests. '
             'Require actual stock trades, profit, higher net and lower drawdown vs ETF and passive mix in each. '
             'Full window also requires 3 percentage points annualized edge and 20 percent smaller drawdown vs ETF, '
             'fewer trades, lower fees, higher net, no deeper drawdown vs V9.0. Require lower post-warmup error '
             'than both raw and zero for both ID tests. Report monthly rebalanced mix separately. '
             '24 overlapping 12-month resets at normal cost for Standard only, descriptive. Paper research only.'))
    print('Registered', digest(PLAN))


def amend():
    from desk.v91_pin import PLAN_PIN
    if digest(PLAN) != PLAN_PIN or REPORT.exists():
        raise ValueError('Amendment window closed.')
    before = json.loads(PLAN.read_bytes())['hashes']
    changed = [k for k, v in signature().items() if before[k] != v]
    if changed != [str(Path(__file__).relative_to(ROOT))]:
        raise ValueError('Unexpected source change.')
    exclusive(AMENDMENT, dict(plan=PLAN_PIN, stamp=ist_now().isoformat(), hashes=signature(),
        reason='The initial run stopped because the November 2024 start crosses a missing session '
               'in the fixed panel. Before results, omit any such rolling start for every portfolio '
               'and list it. Main windows and rules unchanged. Default CSV parsing reproduces all '
               '20 V9.0 comparisons and replaces a deprecated option.'))
    print(digest(AMENDMENT))


def check():
    from desk.v91_pin import PLAN_PIN, DATA_PIN
    doc = json.loads(AMENDMENT.read_bytes())
    if (digest(PLAN) != PLAN_PIN or digest(AMENDMENT) != DATA_PIN or
            doc['plan'] != PLAN_PIN or signature() != doc['hashes']):
        raise ValueError('V9.1 test or inputs changed.')
    return doc


def signals(m, case, data, raw):
    frames = s.f.dataset(m, case == 'Exact only')
    groups = {day: part.set_index('name') for day, part in raw[raw['case'] == case].groupby('signal')}
    coverage = {row['day']: row for row in data['coverage']}
    dates = m.p.dates
    previous = None
    samples, states, rows = [], [], []
    all_signals = {k: {} for k in sig.METHODS}
    for i, frame in frames.items():
        if frame.empty:
            previous = None
            continue
        day = str(dates[i].date())
        monthly = groups.pop(day)
        if monthly.index.has_duplicates or set(monthly.index) != set(frame.name):
            raise ValueError('V9.0 forecasts and company panel disagree.')
        monthly = monthly.loc[frame.name]
        vec = monthly[ml.ENSEMBLE].to_numpy()
        pred = {} if np.isnan(vec).all() else {ml.ENSEMBLE: vec}
        if bool(coverage[day]['active']) != bool(pred):
            raise ValueError('Inconsistent ensemble availability.')
        item = (frame, pred, coverage[day])
        rank = {a['name']: a['score'] for a in ml.ranking(item)}
        np.testing.assert_allclose(monthly.score, [rank[n] for n in frame.name], atol=1e-12, rtol=0)
        # Form today's prediction before observing the interval ending today.
        variants, state = sig.make_signal(item, previous, samples)
        for key, value in variants.items():
            all_signals[key][i] = value
        for k, n in enumerate(state['names']):
            rows.append(dict(case=case, day=day, name=n, active=state['active'],
                through=state['through'], months=state['months'], scale=state['scale'],
                raw=state['raw'][k], calibrated=state['calibrated'][k],
                confirmed=state['confirmed'][k], decision=state['decision'][k]))
        # The December 30 snapshot is incomplete and never enters calibration.
        if i != len(dates) - 1:
            obs = sig.observe(m, previous, day)
            if obs:
                samples.append(obs)
        previous = state
        states.append(state)
    if groups or states[-1]['day'] != fw.src.ASOF:
        raise ValueError('Unexpected dates in forecast archive.')
    return all_signals, samples, states, rows


def errors(samples):
    test = [a for a in samples if a['end'] >= '2024-01-01' and a['months'] >= sig.MIN_MONTHS]
    if not test:
        raise ValueError('No comparable predictions.')
    fields = ('raw_mae','calibrated_mae','zero_mae','raw_top','calibrated_top','actual_top')
    return dict(months=len(test), observations=sum(a['n'] for a in test),
                **{k: float(np.mean([a[k] for a in test])) for k in fields})


def pairs(m, trades, scale):
    open_positions = {}
    for trade in trades:
        n = trade['name']
        if n in (book.CORE, book.GOLD):
            continue
        day, price, reason = trade['day'], trade['price'], trade['why']
        i = m.p.dates.get_loc(day)
        if trade['qty'] > 0:
            open_positions[n] = dict(name=n, qty=trade['qty'], entry=price, opened=day,
                                     signal=trade['signal'], etf_entry=float(m.op[i]))
        else:
            at_open = reason == 'Monthly exit' or (reason == 'Trailing stop' and
                      price == m.p.o[i, m.p.names.index(n)])
            yield s.relative_picks.comparison(open_positions.pop(n), day, price, reason,
                                               float(m.op[i]), float(m.close[i]), scale, at_open)
    if open_positions:
        raise ValueError('Open positions after liquidation.')


def bounds(m, start, end):
    a = int(m.p.dates.searchsorted(pd.Timestamp(start)))
    b = int(m.p.dates.searchsorted(pd.Timestamp(end), side='right') - 1)
    if m.gaps[a - 1] or a > b:
        raise ValueError('Incomplete initial session.')
    return a, b


def simulate(m, variants, name, a, b, scale):
    method = name if name in CONTROLS else ml.ENSEMBLE
    selected = variants.get(name, variants[sig.BASE])
    if a - 1 not in selected:
        raise ValueError('No prior month signal.')
    return book.simulate(m, selected, a, b, method, scale)


def compare(books, years, full):
    primary, old = books[sig.COMBINED], books[sig.BASE]
    goals = {n: s.metrics(primary, books[n], years) for n in (*CONTROLS, sig.BASE)}
    passed = all(goals[n]['joint'] for n in CONTROLS[:2])
    if full:
        etf = goals[book.PASSIVE]
        passed = (passed and etf['annual_edge'] >= .03 and (etf['reduction'] or 0.) >= .20
                  and primary['trades'] < old['trades'] and primary['fees'] < old['fees']
                  and primary['net'] > old['net'] and primary['dd'] <= old['dd'])
    return dict(books=books, goals=goals, passed=bool(passed))


def rolling(m, variants, omitted):
    for first in pd.date_range('2024-01-01', periods=24, freq='MS'):
        if m.gaps[m.p.dates.searchsorted(first) - 1]:
            omitted.append(str(first.date()))
            continue
        end = first + pd.DateOffset(years=1) - pd.Timedelta(days=1)
        a, b = bounds(m, first, end)
        for name in (sig.COMBINED, sig.BASE, *CONTROLS):
            summary = simulate(m, variants, name, a, b, 1)[0]
            yield dict(first=str(m.p.dates[a].date()), last=str(m.p.dates[b].date()), method=name, **summary)


def evaluate():
    check()
    reference = baseline()
    raw = pd.read_csv(ARCHIVE)
    m = s.f.market()
    logs = {key: [] for key in FILES}
    report = dict(plan=digest(PLAN), data_check=digest(AMENDMENT), omitted=[], cases={}, passed=True)
    for label, data in reference['cases'].items():
        variants, samples, states, rows = signals(m, label, data, raw)
        logs['signals'].extend(rows)
        logs['calibration'].extend(dict(case=label, **x) for x in samples)
        accuracy = errors(samples)
        ok = accuracy['calibrated_mae'] < min(accuracy['raw_mae'], accuracy['zero_mae'])
        case = dict(errors=accuracy, forecast_pass=ok, windows={})
        report['cases'][label] = case
        report['passed'] &= ok
        if label == 'Standard':
            report['seed'] = dict(previous=states[-2], samples=samples[-sig.LOOKBACK:])
            logs['rolling'].extend(rolling(m, variants, report['omitted']))
        for key, (start, end) in s.WINDOWS.items():
            a, b = bounds(m, start, end)
            years = ((m.p.dates[b]-m.p.dates[a]).days+1)/365.25
            period = dict(first=str(m.p.dates[a].date()), last=str(m.p.dates[b].date()), costs={})
            case['windows'][key] = period
            for scale in (1, 2):
                books = {}
                for name in PORTFOLIOS:
                    result, trades, days = simulate(m, variants, name, a, b, scale)
                    books[name] = result
                    if name == sig.BASE or name in CONTROLS:
                        model = ml.ENSEMBLE if name == sig.BASE else name
                        old = data['windows'][key]['costs'][str(scale)]['books'][model]
                        if old != result:
                            raise ValueError('Baseline did not reproduce ' + label + ' ' + key + ' ' + name)
                    if key == 'Full':
                        header = dict(case=label, method=name, scenario=scale)
                        for log, items in [('daily', days), ('trades', trades), ('pairs', pairs(m,trades,scale))]:
                            logs[log].extend(dict(header, **x) for x in items)
                test = compare(books, years, key == 'Full')
                period['costs'][str(scale)] = test
                if key in ('Full','2024','2025'):
                    report['passed'] &= test['passed']
            print(label, key, 'verified', flush=True)
    return report, logs


def run():
    report, logs = evaluate()
    for key, rows in logs.items():
        content = pd.DataFrame(rows).to_csv(index=False, lineterminator='\n').encode('utf8')
        fw.once(path(key), content)
        report[key] = digest(path(key))
    fw.once(REPORT, fw.trial.encode(report))
    print('Historical gate', report['passed'], digest(REPORT))


if __name__ == '__main__':
    {'register': register, 'amend': amend, 'run': run}[sys.argv[1]]()
