"""Separate V4.1 holdout. Historic prices stop before the live quote capture."""
from dataclasses import asdict
import numpy as np
import pandas as pd

from backtesting.v4 import simulate
from intelligence.v4_study import interval
from risk.charges import Delivery
from strategies.hybrid import HybridRank, HybridBook, HYBRID, PORTFOLIOS
from strategies.v4 import RIDGE, PASSIVE

CAPITAL = 100000.
GROUPS = {
    'Auto': ('ASHOKLEY','BAJAJ-AUTO','TVSMOTOR','EICHERMOT'),
    'Banks': ('CANBK','FEDERALBNK','INDIANB','INDUSINDBK'),
    'Software': ('MPHASIS','PERSISTENT','TATAELXSI','SONATSOFTW'),
    'Pharma': ('BIOCON','AUROPHARMA','GLENMARK','DIVISLAB'),
    'Power': ('TATAPOWER','NHPC','JSWENERGY','TORNTPOWER'),
    'Durables': ('HAVELLS','BATAINDIA','VOLTAS','BLUESTARCO'),
    'Capital goods': ('BHEL','BEL','BEML','THERMAX'),
    'Staples': ('COLPAL','MARICO','EMAMILTD','BERGEPAINT'),
}
BASKETS = {key:{s+'.NS':sector for sector,names in GROUPS.items() for s in names[k:k+2]}
           for key,k in [('A',0),('B',2)]}


def hybrid_test(rank,start,end,costs,detail):
    m = rank.m
    book = HybridBook(CAPITAL,[0]*len(m.names))
    values,invested,switches = [],[],[]
    for i in range(start,end):
        if i<end-1:
            before = book.defensive_mode
            book.decide(rank,i-1,HYBRID,i-start)
            if before!=book.defensive_mode:
                switches.append(dict(date=str(m.dates[i].date()),defensive=book.defensive_mode))
        book.session(m,i,costs)
        nav = book.nav(m.price[i])
        invested.append(1-book.cash/nav if nav>0 else 0.)
        if i==end-1:
            book.liquidate(m,i,costs)
        values.append(book.nav(m.price[i]))
    x = np.array([CAPITAL]+values)
    years = (m.dates[end-1]-m.dates[start]).days/365.25
    costs_paid = sum(f['charges'] for f in book.fills)
    r = dict(net=100*(values[-1]/CAPITAL-1), annual=100*((values[-1]/CAPITAL)**(1/years)-1),
             exposure=float(100*np.mean(invested)), drawdown=float(100*(1-x/np.maximum.accumulate(x)).max()),
             orders=len(book.fills), costs=costs_paid,changes=len(switches))
    if detail:
        r.update(values=values,fills=book.fills,switches=switches)
    return r


def compare(m):
    rank = HybridRank(m)
    bounds = [int(m.dates.searchsorted(f'{y}-01-01')) for y in range(2016,2027,2)]+[len(m.dates)]
    if bounds[0]<505 or min(np.diff(bounds)[:-1])<440 or bounds[-1]-bounds[-2]<220:
        raise ValueError('Insufficient common sessions. Do not replace the missing stock.')
    periods = [(bounds[0],bounds[-1]),*zip(bounds,bounds[1:])]
    out = dict(capital=CAPITAL,names=m.names,costs=asdict(Delivery()),skipped=m.skipped,
               details={},dates=m.dates[bounds[0]:].strftime('%Y-%m-%d').tolist(),blocks=[])
    for idx,(a,b) in enumerate(periods):
        rows = {}
        for rule in PORTFOLIOS:
            def replay(multiplier,details=False):
                costs = Delivery(multiple=multiplier)
                if rule == HYBRID:
                    return hybrid_test(rank,a,b,costs,details)
                return simulate(rank,rule,a,b,CAPITAL,costs,details)
            result = replay(1,idx==0)
            if idx==0:
                out['details'][rule] = {k:result.pop(k) for k in ('values','fills','switches') if k in result}
            stress = replay(2)
            result.update(stress=stress['net'],stress_dd=stress['drawdown'])
            rows[rule] = result
        out['blocks'].append(dict(start=str(m.dates[a].date()),end=str(m.dates[b-1].date()),days=b-a,metrics=rows))
    full,*splits = [b['metrics'] for b in out['blocks']]
    lower = interval(out['details'][HYBRID]['values'],out['details'][PASSIVE]['values'],CAPITAL)
    def wins(x,k='net'):
        return x[HYBRID][k]>x[PASSIVE][k]
    checks = {
        'Positive net return in every period':all(x[HYBRID]['net']>0 for x in [full,*splits]),
        'Ahead of passive in every period':all(wins(x) for x in [full,*splits]),
        'Profitable and ahead at double costs':all(wins(x,'stress') and x[HYBRID]['stress']>0 for x in [full,*splits]),
        'Lower drawdown than ridge':full[HYBRID]['drawdown']<full[RIDGE]['drawdown'],
        'Drawdown no worse than passive':full[HYBRID]['drawdown']<=full[PASSIVE]['drawdown'],
        'Positive block bootstrap lower bound':lower is not None and lower>0,
        'Adequate common history':bool(m.skipped/(len(m.dates)+m.skipped)<=.03 and
            np.diff(m.dates.to_numpy()).max()<=np.timedelta64(10,'D') and str(m.dates[-1].date())=='2026-12-14'),
    }
    out.update(lower=lower,checks=checks,passed=all(checks.values()),wins=sum(wins(x) for x in splits))
    return out
