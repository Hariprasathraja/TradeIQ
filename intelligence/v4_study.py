"""Frozen walk-forward comparisons. The protocol never optimizes on evaluation scores."""
from dataclasses import asdict, replace
import numpy as np
import pandas as pd
from backtesting.v4 import simulate
from risk.charges import Delivery
from strategies.v4 import Ranking, PASSIVE, RULES


def interval(a, b, capital):
    """Paired circular block bootstrap of annualized geometric relative return."""
    active = np.diff(np.log([capital]+a)) - np.diff(np.log([capital]+b))
    if not np.isfinite(active).all():
        return None
    n = len(active)
    rng = np.random.default_rng(410)
    starts = rng.integers(0,n,(2000,(n+62)//63))
    # Avoid allocating a full 2000 x history matrix.
    prefix = np.r_[0., np.cumsum(np.tile(active,2))]
    lengths = np.full(starts.shape[1],63)
    lengths[-1] = n - 63*(len(lengths)-1)
    mean = (prefix[starts+lengths]-prefix[starts]).sum(axis=1)/n
    # One-sided 5% family-wise threshold for the three predeclared candidates.
    return float(100*np.expm1(252*np.quantile(mean,.05/len(RULES))))


def windows(m, year):
    breaks = [m.dates.searchsorted(pd.Timestamp(f'{y}-01-01')) for y in range(year,year+9,2)]
    if breaks[0] < 505 or min(np.diff(breaks)) < 440:
        raise ValueError('Need 505 prior sessions and four complete two-year blocks with at least 440 sessions each.')
    if m.dates[breaks[0]] > pd.Timestamp(f'{year}-01-15') or m.dates[breaks[-1]-1] < pd.Timestamp(f'{year+7}-12-15'):
        raise ValueError('The requested eight calendar years are incomplete.')
    return [(int(breaks[0]),int(breaks[-1]))] + [(int(a),int(b)) for a,b in zip(breaks,breaks[1:])]


def study(m, year, capital=100000., costs=Delivery()):
    rank = Ranking(m)
    stress = replace(costs, multiple=2*costs.multiple)
    report = dict(year=year, capital=capital, costs=asdict(costs), names=m.names, sectors=m.sectors,
                  skipped=m.skipped, blocks=[], details={}, decisions={})
    gaps = m.skipped / (m.skipped + len(m.dates))
    for idx, (start,stop) in enumerate(windows(m,year)):
        dates = m.dates[start:stop].strftime('%Y-%m-%d').tolist()
        block = dict(start=dates[0], end=dates[-1], days=stop-start, metrics={})
        for rule in (PASSIVE,*RULES):
            base = simulate(rank,rule,start,stop,capital,costs,detail=idx==0)
            double = simulate(rank,rule,start,stop,capital,stress)
            if not idx:
                report['dates'] = dates
                report['details'][rule] = dict(values=base.pop('values'),fills=base.pop('fills'))
            base['stress'] = double['net']
            baseline = block['metrics'].get(PASSIVE,base)
            base['excess'] = base['net'] - baseline['net']
            base['stress_excess'] = base['stress'] - baseline['stress']
            block['metrics'][rule] = base
        report['blocks'].append(block)
    for rule in RULES:
        a, *parts = [b['metrics'][rule] for b in report['blocks']]
        lower = interval(report['details'][rule]['values'], report['details'][PASSIVE]['values'], capital)
        checks = {'Net profit in all periods': all(x['net'] > 0 for x in [a,*parts]),
                  'Beat passive in all periods': all(x['excess'] > 0 for x in [a,*parts]),
                  'Double costs, profitable and ahead': all(x['stress'] > 0 and x['stress_excess'] > 0 for x in [a,*parts]),
                  'Drawdown no worse than passive': a['drawdown'] <= report['blocks'][0]['metrics'][PASSIVE]['drawdown'],
                  'Positive bootstrap lower bound': lower is not None and lower > 0,
                  'At most 3% excluded sessions': gaps <= .03}
        report['decisions'][rule] = dict(checks=checks, passed=all(checks.values()), lower=lower,
                                           wins=sum(b['excess']>0 for b in parts))
    return report
