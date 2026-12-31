"""V7.0. Static starting budgets and price-only stock selection."""
import numpy as np
from desk import v69
from desk.v69 import Book,score,hold,CAPITAL,SETTINGS,LOOKBACK,compare,outcome

LABELS = {'V70':'V7.0 · 50/30/20','Price':'Price only · 50/20/30','Combined':'V6.9',
          'Select':'V6.9 selection only','Equal':'All ten · 50/30/20',
          'ETF':'NIFTYBEES','GoldMix':'80/20 ETFs','Matched':'70/30 ETFs'}
CONTROLS = ('GoldMix','ETF','Combined','Price','Equal','Matched')


def weights(x):
    if len(x)!=10 or not np.isfinite(x).all():
        raise ValueError('Ten finite scores required.')
    w = np.zeros(10)
    w[np.argsort(-np.asarray(x),kind='stable')[:5]] = .2
    return w


def sleeve(m,start,stop,setting,size,target,etf=False):
    b = Book(m,setting,CAPITAL*size,start,stop)
    b.etf = etf
    b.execute(start,stop-5,target,False)
    return b.finish()


def run(t,facts,start,stop,setting,detail=False):
    base = v69.run(t,facts,start,stop,setting,detail)
    vals,audit = v69.selection(t,facts,start)
    target = weights(vals['Price'])
    core = sleeve(t.pair,start,stop,setting,.80,np.array([5/8,3/8]),True)
    stock = sleeve(t.m,start,stop,setting,.20,target)
    equal = sleeve(t.m,start,stop,setting,.20,np.full(10,.10))
    for j,row in enumerate(audit['ranking']):
        row['target'] = float(target[j])
        row['shares'] = stock.reviews[0]['shares'][j]
    books = dict(V70=[core,stock],Equal=[core,equal],
                 Matched=[hold(t.m,start,stop,setting,.70),hold(t.gold,start,stop,setting,.30)])
    full = {k:base['full'][k] for k in LABELS if k not in books}
    curves = {k:v for k,v in base['curves'].items() if k in full}
    for k,parts in books.items():
        value,line = score(parts)
        value['traded'] = float(sum(b.gross for b in parts))
        if k!='Matched':
            shares = parts[1].reviews[0]['shares']
            value.update(stocks=sum(q>0 for q in shares),cash=parts[1].reviews[0]['cash'])
        full[k] = value
        if detail and value['feasible']:
            curves[k] = (line/CAPITAL-1).round(9).tolist()
    return dict(full=full,curves=curves,audit=audit,end=t.m.dates[stop-1])


def evaluate(t,facts,setting):
    n = len(t.m.dates)
    if n!=LOOKBACK+504:
        raise ValueError('Expected 504 sessions and 127 prior closes.')
    r = run(t,facts,LOOKBACK,n,setting,True)
    annual = [run(t,facts,i,i+252,setting) for i in range(LOOKBACK,n,252)]
    a = r['full']['V70']
    counts = {k:compare([y['full'] for y in annual],'V70',k) for k in CONTROLS}
    coverage = min(x['audit']['coverage'] for x in [r,*annual])
    passed = bool(a['feasible'] and a['net']>0 and coverage>=8 and all(
        all(outcome(a,r['full'][k])) and counts[k]['passed'] for k in CONTROLS))
    return dict(**r,annual=annual,counts=counts,coverage=coverage,passed=passed)


def qualify(panels):
    return len(panels)==12 and all(p['complete'] and len(p['runs'])==len(SETTINGS)
        and all(r['passed'] for r in p['runs']) for p in panels.values())
