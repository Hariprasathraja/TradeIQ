"""V9.2 monthly targets. Values are fractions of unlevered capital."""
import numpy as np
import pandas as pd

from desk import v90_account as book

ADAPTIVE = 'Adaptive ETFs'
MODEL = 'V9.2'
HOLD, MIX, FLAT = book.PASSIVE, book.MIX, book.FLAT
CONTROLS = (HOLD, MIX, FLAT)


def trend(series, t):
    window = np.asarray(series[t-199:t+1], dtype=float)
    if t < 199 or len(window) != 200 or not np.isfinite(window).all() or min(window) <= 0:
        raise ValueError('Need 200 valid closes through the review date.')
    return int(window[-1] > window.mean()) + int(window[-1] > window[-127])


def advantage(pairs, day):
    """Both fee levels must show an advantage on previously closed V9.0 trades."""
    cutoff = str((pd.Timestamp(day) - pd.Timedelta(days=365)).date())
    checks = {}
    for scenario in (1, 2):
        sample = [x for x in pairs if x['scale'] == scenario and cutoff <= x['sold'] < day]
        count = len(sample)
        months = len({x['opened'][:7] for x in sample})
        edge = sum(x['edge'] for x in sample)
        alt = sum(x['open_edge'] for x in sample)
        wins = sum(min(x['edge'], x['open_edge']) > 0 for x in sample)
        checks[str(scenario)] = dict(n=count, months=months, edge=edge, alternate=alt, wins=wins,
            passed=bool(count >= 8 and months >= 3 and wins*2 > count and min(edge, alt) > 0))
    return checks


def target(m, t, pairs):
    day = str(m.p.dates[t].date())
    eq = trend(m.close, t)
    metal = trend(m.gold, t)
    equity = (.50, .70, .85)[eq]
    gold = (.25, .20, .10)[eq] if metal == 2 else .10
    evidence = advantage(pairs, day)
    stocks = eq == 2 and all(x['passed'] for x in evidence.values())
    return dict(day=day, regime=('Defensive', 'Mixed', 'Growth')[eq], equity=equity,
                gold=gold, cash=round(1-equity-gold, 5), stock_limit=.10 if stocks else 0.,
                equity_checks=eq, gold_checks=metal, evidence=evidence)


def schedule(m, pairs):
    dates = m.p.dates
    return {int(t): target(m, int(t), pairs) for t in np.flatnonzero(dates.month[1:] != dates.month[:-1])
            if t >= 199 and dates[t] >= pd.Timestamp('2019-12-01')}


def run(m, signals, plan, start, stop, method, scale):
    if method in CONTROLS:
        return book.simulate(m, plan, start, stop, method, scale)
    if method not in (MODEL, ADAPTIVE):
        raise ValueError('Unknown policy')
    from desk.v92_account import simulate
    return simulate(m, signals, plan, start, stop, method == MODEL, scale)
