"""Research only. Five-session reviews using ten prior-day stock histories."""
import numpy as np
from desk.v67 import Book, CAPITAL, hold, fixed, core, score, compare, outcome, CONTROLS

SETTINGS = [('Open',1,.01), ('Open',2,.01), ('Open',3,.0025), ('Close',3,.0025)]
LABELS = dict(Guard='Recovery rule',Quarterly='Quarterly',Passive='Hold same portfolio',
              ETF='Hold NIFTYBEES',GoldMix='Hold 80/20')


def signal(closes,defensive):
    x = np.asarray(closes,float)
    if x.shape!=(20,10) or not np.isfinite(x).all() or x.min()<=0:
        raise ValueError('Need 20 completed sessions for ten stocks.')
    down = int((x[-1]<=.90*x.max(axis=0)).sum())
    strong = int((x[-1]>x.mean(axis=0)).sum())
    rebound = int((x[-1]>=1.03*x[-6]).sum())
    if strong>=6 or rebound>=6:
        defensive = False
    elif down>=7 and strong<=3:
        defensive = True
    return defensive,dict(down=down,strong=strong,rebound=rebound)


def protected(t,start,stop,setting):
    book = Book(t.pair,setting,.70*CAPITAL,start,stop)
    book.etf = True
    flag = False
    changes = []
    closes = t.m.price['Close'][:,1:]
    for i in range(start,stop-5,5):
        if i>start:
            new,counts = signal(closes[i-20:i],flag)
            if new==flag:
                continue
            changes.append(dict(signal=t.m.dates[i-1],trade=t.m.dates[i],day=i,
                                defensive=new,**counts))
            flag = new
        weights = [.5,.5] if flag else [5/7,2/7]
        book.execute(i,stop-5,np.array(weights),False)
    return book.finish(),changes


def run(t,start,stop,setting,detail=False):
    if len(set(t.symbols))!=10 or not 20<=start<stop-5<=len(t.m.dates)-5:
        raise ValueError('Invalid dates or symbols.')
    stock = Book(t.m,setting,.30*CAPITAL,start,stop)
    stock.execute(start,stop-5,np.full(10,.10),False)
    stock.finish()
    guard,events = protected(t,start,stop,setting)
    funds = dict(Guard=guard,Quarterly=core(t.pair,start,stop,setting),
                 Passive=fixed(t.pair,start,stop,setting))
    if any(b.reviews[0]!=guard.reviews[0] for b in funds.values()):
        raise ValueError('Unequal entry.')
    books = {k:[b,stock] for k,b in funds.items()}
    books.update(ETF=[hold(t.m,start,stop,setting,1.)],
                 GoldMix=[hold(t.m,start,stop,setting,.8),hold(t.gold,start,stop,setting,.2)])
    full,lines = {},{}
    for k,parts in books.items():
        r,nav = score(parts)
        r['traded'] = float(sum(b.gross for b in parts))
        full[k] = r
        if detail and r['feasible']:
            lines[k] = (nav/CAPITAL-1).round(9).tolist()
    if detail:
        for e,order in zip(events,guard.reviews[1:],strict=True):
            e.update(changes=order['changes'],shares=order['shares'])
            # Post-decision attribution only. Never used for sizing.
            i = e['day']-start
            if i+19<len(guard.nav):
                for k,v in lines.items():
                    e[k] = (1+v[i+19])/(1+v[i-1])-1
    return dict(full=full,events=events,curves=lines,
                held=sum(q>0 for q in stock.reviews[0]['shares']))


def evaluate(t,setting):
    end = len(t.m.dates)
    if end not in (524,1028):
        raise ValueError('Expected two or four years with prior closes.')
    result = run(t,20,end,setting,True)
    rows = []
    for i in range(20,end,252):
        r = run(t,i,i+252,setting)
        rows.append(dict(start=t.m.dates[i],end=t.m.dates[i+251],**r['full']))
    a = result['full']['Guard']
    counts = {k:compare(rows,'Guard',k) for k in CONTROLS}
    passed = bool(a['feasible'] and a['net']>0 and all(
        all(outcome(a,result['full'][k])) and counts[k]['passed'] for k in CONTROLS))
    return dict(**result,annual=rows,counts=counts,passed=passed)


def qualify(panels):
    return len(panels)==10 and all(p['complete'] and len(p['runs'])==len(SETTINGS)
        and all(r['passed'] for r in p['runs']) for p in panels.values())
