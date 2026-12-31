"""Fixed Indian portfolios. No signals or writes to either forward account."""
import numpy as np
from desk.v59 import CAPITAL, Book, LENGTHS, outcome
from desk.v63 import hold,score
from desk.v64 import core
from desk.v65 import compare

LABELS = {'Passive':'Hold 50/20/30','Quarterly':'Quarterly 50/20/30',
          'ETF':'Hold NIFTYBEES','GoldMix':'Hold 80/20','Separate':'V6.5 separate cash'}
REQUIRED = {'Passive':('ETF','GoldMix'),'Quarterly':('Passive','ETF','GoldMix')}


def fixed(pair,start,stop,setting):
    # Same cash pool, order priority, five-day entry and funding test as V6.5 core.
    book = Book(pair,setting,CAPITAL*.70,start,stop)
    book.etf = True
    book.execute(start,stop-5,np.array([5/7,2/7]),False)
    return book.finish()


def simulate(t,start,stop,setting,curves=False):
    if not 20<=start<stop-5<=len(t.m.dates)-5 or len(t.symbols)!=10:
        raise ValueError('Need ten stocks and at least 20 prior sessions.')
    stocks = Book(t.m,setting,.30*CAPITAL,start,stop)
    stocks.execute(start,stop-5,np.full(10,.10),False)
    stocks.finish()
    passive = fixed(t.pair,start,stop,setting)
    reviewed = core(t.pair,start,stop,setting)
    if passive.reviews[0]!=reviewed.reviews[0]:
        raise ValueError('Opening positions differ.')
    gold = hold(t.gold,start,stop,setting,.20)
    books = {'Passive':[passive,stocks],'Quarterly':[reviewed,stocks],
             'ETF':[hold(t.m,start,stop,setting,1.)],
             'GoldMix':[hold(t.m,start,stop,setting,.8),gold],
             'Separate':[hold(t.m,start,stop,setting,.5),gold,stocks]}
    full,lines = {},{}
    for k,parts in books.items():
        r,nav = score(parts)
        r.update(traded=float(sum(b.gross for b in parts)))
        full[k] = r
        if curves and r['feasible']:
            lines[k] = (nav/CAPITAL-1).round(8).tolist()
    review_log = []
    if curves:
        for r in reviewed.reviews:
            day = r['day']
            review_log.append(dict(signal=t.m.dates[day-1],trade=t.m.dates[day],
                    change=r['changes'],shares=r['shares'],cash=r['cash']))
    return dict(full=full,curves=lines,reviews=review_log,
                stock_entry=stocks.reviews[0],rebalance_fills=sum(
                    start+63<=order[0]<stop-5 for order in reviewed.orders))


def evaluate(t,setting,start):
    dates = t.m.dates
    n = len(dates)
    if n<=start or (n-start)%252:
        raise ValueError('Expected full 252-session blocks.')
    result = simulate(t,start,n,setting,True)
    full = result['full']
    windows = {}
    for length in LENGTHS:
        rows = []
        for i in range(start,n,length):
            window = simulate(t,i,i+length,setting)
            rows.append(dict(start=dates[i],end=dates[i+length-1],
                             rebalance_fills=window['rebalance_fills'],**window['full']))
        counts = {a:{b:compare(rows,a,b) for b in bs} for a,bs in REQUIRED.items()}
        windows[str(length)] = dict(rows=rows,counts=counts)
    checks = {}
    for a,bs in REQUIRED.items():
        checks[a] = {}
        for b in bs:
            # Quarterly cannot submit a rebalance before session 64. Identical
            # 63-day holds still appear in the output, but cannot test that action.
            horizons = ['126','252'] if (a,b)==('Quarterly','Passive') else list(windows)
            checks[a][b] = all(outcome(full[a],full[b])) and all(
                windows[h]['counts'][a][b]['passed'] for h in horizons)
    passed = {a:bool(full[a]['feasible'] and full[a]['net']>0 and all(v.values())) for a,v in checks.items()}
    return dict(**result,windows=windows,checks=checks,passed=passed,setting=list(setting))
