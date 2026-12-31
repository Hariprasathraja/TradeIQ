"""Register once, fetch the second instrument pair, then replay V9.2."""
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import numpy as np
import pandas as pd

from desk import v91_forward as parent, v92_engine as engine, v92_account as account
from desk.stock_protocol import ROOT, CACHE, digest, ist_now
from desk.v77_sources import once

old, fw = parent.study, parent.fw
encode = fw.trial.encode
REPORTS = ROOT / 'reports'
PLAN = REPORTS / 'v92-plan.json'
RESULT = REPORTS / 'v92-results.json'
PAIRS = REPORTS / 'v90-pairs.csv'
FOLDER = CACHE / 'v92'
FUNDS = ('AXISNIFTY.NS', 'AXISGOLD.NS')
FILES = ('orders', 'daily', 'targets', 'matches', 'rolling')
MAIN = '2024-2026'
LONG = '2020-2026'
EXTERNAL = 'Axis ETFs'
END = '2026-12-30'


def path(key):
    return REPORTS / ('v92-' + key + '.csv')


def signature():
    parent.load()
    if digest(PAIRS) != old.baseline()['pairs']:
        raise ValueError('Changed V9.0 paired trades.')
    return {str(p.relative_to(ROOT)):digest(p) for p in
            (Path(__file__), Path(account.__file__), Path(engine.__file__), old.REPORT, PAIRS)}


def register():
    if any((FOLDER / (n+'.csv')).exists() for n in FUNDS):
        raise ValueError('Holdout already present.')
    doc = dict(stamp=ist_now().isoformat(), files=signature(), cutoff=END,
        primary='V9.2 on familiar V9.0 panel 2024 through cutoff. Separate annual cash resets. '
                'Both filing ID tests and cost scenarios. Allocation-only check 2020 through cutoff.',
        other=list(FUNDS), external='Previously untested daily histories of two other funds tracking the '
                'same markets on overlapping dates. Older isolated exchange rows exist. Yahoo adjusted '
                'daily bars from 2017. Test ETF allocation only over 2020 to cutoff, at least 97% of '
                'the original panel per year and 511 earlier common rows. No substitution or price fills.',
        policy='Review at month end. Positive 126-session price change and above 200-session mean '
               'count one each. Equity 50%, 70%, 85% for zero, one, two. Gold 10%, increased to '
               '25% or 20% in defensive or mixed only if gold passes both. Remainder in cash. '
               'No leverage. V9.0 fill, fee, stop and tolerance rules. Next open, whole units, '
               'INR 100000, final sale costs, no cash interest or personal tax. Repeat at double costs.',
        stocks='At most two sectors and 10% inside strong equity. Use V9.0 picks only if trailing '
               '365-day matched V9.0 results at both cost levels have at least eight trades closed '
               'strictly earlier and three entry months. Positive sum and a strict majority positive '
               'under both timing assumptions. Exclude artificial end-of-study sales. '
               'Prospective matched monthly V9.0 accounts contribute after their close is known.',
        goal='Positive, higher net return and strictly lower maximum drawdown versus equity hold, '
             'passive mix and monthly mix overall and each complete year on all panels at both costs. '
             'Each full period needs 3pp annualized advantage and 20% shallower relative decline vs equity. '
             'Stock benefit requires actual entries and better net with no deeper fall than adaptive ETFs '
             'in both standard and strict ID full periods under both costs. Rolling starts descriptive. '
             'No promotion without forward evidence.')
    once(PLAN, encode(doc))
    print(digest(PLAN))


def locked():
    from desk.v92_pin import PLAN_PIN
    if digest(PLAN) != PLAN_PIN or json.loads(PLAN.read_bytes())['files'] != signature():
        raise ValueError('V9.2 plan mismatch.')


def fetch():
    locked()
    import yfinance as yf
    for symbol in FUNDS:
        dest = FOLDER / (symbol+'.csv')
        if dest.exists():
            continue
        frame = yf.Ticker(symbol).history(start='2017-01-01', end='2026-12-31',
                                         auto_adjust=True, timeout=25, raise_errors=True)
        frame.index = frame.index.tz_localize(None)
        if frame.empty or frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
            raise ValueError('Missing or unordered fund data.')
        once(dest, frame[['Open','Close','Volume']].to_csv(lineterminator='\n').encode())
        print(symbol, len(frame), frame.index[0], frame.index[-1], digest(dest))


def external(original):
    frames = []
    for symbol in FUNDS:
        bars = pd.read_csv(FOLDER / (symbol+'.csv'), index_col=0, parse_dates=True)
        bars = bars[np.isfinite(bars).all(axis=1) & (bars > 0).all(axis=1)]
        if bars.empty or bars.Close.pct_change().abs().max() > .25:
            raise ValueError('Discontinuous external price series.')
        frames.append(bars)
    base = original.p.dates
    dates = base.intersection(frames[0].index).intersection(frames[1].index)
    expected = base[base.year >= 2020]
    coverage = {str(y):int(sum(dates.year==y))/int(sum(expected.year==y)) for y in expected.year.unique()}
    if min(coverage.values()) < .97 or sum(dates.year < 2020) < 511 or dates[-1] != expected[-1]:
        raise ValueError('Fund panel below registered coverage. '+str(coverage))
    a,b = (x.loc[dates] for x in frames)
    loc = base.get_indexer(dates)
    missing = (np.diff(loc)>1) | original.gaps[loc[:-1]]
    m = SimpleNamespace(p=SimpleNamespace(dates=dates,names=[]), gaps=missing,
        op=a.Open.to_numpy(), close=a.Close.to_numpy(), liq=a.Volume.rolling(20).median().to_numpy(),
        gold_open=b.Open.to_numpy(), gold=b.Close.to_numpy(), gold_liq=b.Volume.rolling(20).median().to_numpy())
    return m, coverage


def history(label='Standard'):
    pairs = pd.read_csv(PAIRS)
    rows = pairs[(pairs['case']==label) & (pairs.method==old.ml.ENSEMBLE) & (pairs.reason!='Final sale')]
    return rows[['scale','opened','sold','edge','open_edge']].to_dict('records')


def compare(books, name, years, full):
    new = books[name]
    goals = {}
    for control in engine.CONTROLS:
        oldbook = books[control]
        goals[control] = dict(
            joint=new['net'] > max(0,oldbook['net']) and new['dd'] < oldbook['dd'],
            annual=(1+new['net'])**(1/years)-(1+oldbook['net'])**(1/years),
            reduction=1-new['dd']/oldbook['dd'] if oldbook['dd'] else 0.)
    passed = all(x['joint'] for x in goals.values())
    if full:
        eq = goals[engine.HOLD]
        passed &= eq['annual'] >= .03 and eq['reduction'] >= .20
    return dict(books=books, goals=goals, passed=bool(passed))


def evaluate(m, name, label, output, logs):
    primary = name == MAIN
    active = engine.MODEL if primary else engine.ADAPTIVE
    methods = [engine.ADAPTIVE, *engine.CONTROLS]
    signals = {}
    if primary:
        signals = old.signals(m, label, old.baseline()['cases'][label],
                              pd.read_csv(old.ARCHIVE))[0][old.sig.BASE]
        methods.insert(0, engine.MODEL)
    plan = engine.schedule(m, history(label) if primary else [])
    headers = {'panel':name,'case':label}
    dates = m.p.dates
    first = 2024 if primary else 2020
    for i,policy in plan.items():
        if i+1>=len(dates) or dates[i+1].year < first:
            continue
        info = dict(headers, **policy)
        for level, check in info.pop('evidence').items():
            info.update({k+level:v for k,v in check.items()})
        logs['targets'].append(info)
    windows = {'Full': (str(first)+'-01-01',END)}
    for year in range(first,2027):
        windows[str(year)] = (str(year)+'-01-01',min(str(year)+'-12-31',END))
    case = dict(windows={})
    output['panels'].setdefault(name,{})[label] = case
    for key, (start,end) in windows.items():
        a,b = old.bounds(m,start,end)
        months = int(sum(i in plan for i in range(a-1,b)))
        duration = ((dates[b]-dates[a]).days+1)/365.25
        win = dict(first=str(dates[a].date()), last=str(dates[b].date()), sessions=b-a+1,
                   gaps=int(m.gaps[a-1:b].sum()), reviews=months, costs={})
        case['windows'][key] = win
        for scenario in (1,2):
            books = {}
            for method in methods:
                summary, orders, daily = engine.run(m,signals,plan,a,b,method,scenario)
                books[method] = summary
                if key == 'Full':
                    prefix = dict(headers,method=method,scenario=scenario)
                    logs['daily'].extend(dict(prefix,**r) for r in daily)
                    logs['orders'].extend(dict(prefix,**r) for r in orders)
                    if method == engine.MODEL:
                        logs['matches'].extend(dict(prefix,**r) for r in old.pairs(m,orders,scenario))
            if primary:
                prev = parent.load()['cases'][label]['windows'][key if key!='2026' else '2026 YTD']
                reference = prev['costs'][str(scenario)]['books']
                if any(reference[k] != books[k] for k in engine.CONTROLS):
                    raise ValueError('Shared benchmarks differ from V9.1.')
                for k in (old.sig.BASE, old.sig.COMBINED):
                    books[k] = reference[k]
                if key == 'Full':
                    v, etf = books[active], books[engine.ADAPTIVE]
                    output['stocks_passed'] &= bool(v['entries'] and v['net']>etf['net'] and v['dd']<=etf['dd'])
            test = compare(books,active,duration,key=='Full')
            win['costs'][str(scenario)] = test
            if key != '2026':
                output['passed'] &= test['passed']
    if label=='Standard' and primary:
        for date in pd.date_range('2024-01-01',periods=24,freq='MS'):
            if m.gaps[dates.searchsorted(date)-1]:
                continue
            a,b = old.bounds(m,date,date+pd.DateOffset(years=1)-pd.Timedelta(days=1))
            for method in methods:
                metrics = engine.run(m,signals,plan,a,b,method,1)[0]
                logs['rolling'].append(dict(first=str(dates[a].date()),last=str(dates[b].date()),
                                            method=method, **metrics))


def run():
    locked()
    m = old.s.f.market()
    results = dict(plan=digest(PLAN), panels={}, passed=True, stocks_passed=True,
                   external={n:digest(FOLDER/(n+'.csv')) for n in FUNDS})
    logs = {key:[] for key in FILES}
    try:
        extra, results['coverage'] = external(m)
    except ValueError as exc:
        extra = None
        results.update(passed=False, unavailable=str(exc))
    for label in ('Standard','Exact only'):
        evaluate(m, MAIN, label, results, logs)
    evaluate(m, LONG, 'Standard', results, logs)
    if extra is not None:
        evaluate(extra, EXTERNAL, 'Standard', results, logs)
    for key, rows in logs.items():
        content = (pd.DataFrame(rows) if rows else pd.DataFrame(columns=['panel','case','method','scenario','name','edge'])).to_csv(index=False, lineterminator='\n').encode()
        once(path(key), content)
        results[key] = digest(path(key))
    once(RESULT, encode(results))
    print('Allocation',results['passed'],'stock benefit',results['stocks_passed'],digest(RESULT))


if __name__ == '__main__':
    {'register':register,'fetch':fetch,'run':run}[sys.argv[1]]()
