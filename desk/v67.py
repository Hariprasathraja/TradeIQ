"""Long holding period comparison. Identical ETF and stock entries, no ledger access."""
import numpy as np
from desk.v66 import Book,CAPITAL,hold,fixed,core,score,compare,outcome

LABELS = {'Half':'Semiannual, half drift','Quarterly':'Quarterly, full drift',
          'Passive':'Buy and hold 50/20/30','ETF':'Hold NIFTYBEES','GoldMix':'Hold 80/20'}
CONTROLS = ('Quarterly','Passive','ETF','GoldMix')


def gradual(pair,start,stop,setting):
    b = Book(pair,setting,.70*CAPITAL,start,stop)
    b.etf = True
    target = 2/7
    for i in range(start,stop-5,126):
        values = b.q*b.close[i-1]
        share = values[1]/(b.cash+values.sum())
        if i==start or abs(share-target)>=.08:
            goal = target if i==start else (share+target)/2
            b.execute(i,min(i+126,stop-5),np.array([1-goal,goal]),False)
    return b.finish()


def simulate(t,start,stop,setting,plot=False):
    if len(t.symbols)!=10 or not 20<=start<stop-5<=len(t.m.dates)-5:
        raise ValueError('Invalid dates or roster.')
    stock = Book(t.m,setting,.30*CAPITAL,start,stop)
    stock.execute(start,stop-5,np.full(10,.10),False)
    stock.finish()
    funds = {k:fn(t.pair,start,stop,setting) for k,fn in
        [('Half',gradual),('Quarterly',core),('Passive',fixed)]}
    if any(f.reviews[0]!=funds['Passive'].reviews[0] for f in funds.values()):
        raise ValueError('Unequal opening positions.')
    portfolios = {k:[v,stock] for k,v in funds.items()}
    portfolios.update(ETF=[hold(t.m,start,stop,setting,1.)],
                      GoldMix=[hold(t.m,start,stop,setting,.8),hold(t.gold,start,stop,setting,.2)])
    results,curves = {},{}
    for key,books in portfolios.items():
        r,line = score(books)
        r.update(traded=float(sum(b.gross for b in books)),
            rebalances=len(funds[key].reviews)-1 if key in funds else 0)
        results[key] = r
        if plot and r['feasible']:
            curves[key] = (line/CAPITAL-1).round(8).tolist()
    return results,curves,{k:v.reviews for k,v in funds.items()}


def evaluate(t,setting,start):
    end = len(t.m.dates)
    if end-start not in (1008,1260):
        raise ValueError('Need four or five blocks of 252 sessions.')
    full,curves,orders = simulate(t,start,end,setting,True)
    windows = {}
    for length in (252,504,756):
        rows = []
        for i in range(start,end-length+1,252):
            values,_,_ = simulate(t,i,i+length,setting)
            rows.append(dict(start=t.m.dates[i],end=t.m.dates[i+length-1],**values))
        windows[str(length)] = dict(rows=rows,counts={k:compare(rows,'Half',k) for k in CONTROLS})
    a = full['Half']
    checks = {k:all(outcome(a,full[k])) and all(w['counts'][k]['passed'] for w in windows.values())
              for k in CONTROLS}
    cheaper = a['feasible'] and full['Quarterly']['feasible'] and a['fees']<full['Quarterly']['fees']
    return dict(full=full,curves=curves,windows=windows,checks=checks,orders=orders,
                cheaper=cheaper,passed=bool(cheaper and a['net']>0 and all(checks.values())))
