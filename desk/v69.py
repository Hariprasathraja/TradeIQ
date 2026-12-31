"""Factor selection and defense with independent budgets. No paper state."""
import numpy as np
from desk.v58 import ranks, quality_on
from desk.v68 import protected, fixed, hold, score, Book, CAPITAL, SETTINGS, compare, outcome

LABELS = dict(Combined='Selection + defense', Select='Selection only', Guard='Defense only',
              Passive='Hold all ten', Price='Momentum + resilience', Quality='Quality',
              Momentum='Momentum', Resilient='Resilience', ETF='NIFTYBEES', GoldMix='80/20 ETFs')
CONTROLS = ('Passive','ETF','GoldMix','Select','Guard')
LOOKBACK = 127


def factors(closes, records):
    p = np.asarray(closes,float)
    if p.shape!=(LOOKBACK,10) or len(records)!=10 or not np.isfinite(p).all() or p.min()<=0:
        raise ValueError('Expected 127 completed daily prices for ten stocks.')
    momentum = ranks(p[-22]/p[0]-1)
    loss = np.minimum(p[1:]/p[:-1]-1,0)
    dd = (1-p/np.maximum.accumulate(p,axis=0)).max(axis=0)
    resilience = (ranks(-np.sqrt((loss**2).mean(axis=0)))+ranks(-dd))/2
    quality = sum(ranks([r[k]/r['assets'] if r is not None else np.nan for r in records])
                  for k in ('profit','cashflow'))/2
    return dict(Quality=quality,Momentum=momentum,Resilient=resilience,
                Price=(momentum+resilience)/2,Select=(quality+momentum+resilience)/3)


def selection(t, facts, start):
    if start<LOOKBACK or len(set(t.symbols))!=10:
        raise ValueError('Invalid lookback or basket.')
    signal = t.m.dates[start-1]
    records = [quality_on(facts.get(s,{}).get('rows',[]),signal) for s in t.symbols]
    values = factors(t.m.price['Close'][start-LOOKBACK:start,1:],records)
    audit = [dict(symbol=s,year=r['end'] if r else None,available=r['available'] if r else None,
                  source=r['source'] if r else None,**{k:float(v[j]) for k,v in values.items()})
             for j,(s,r) in enumerate(zip(t.symbols,records))]
    return values,dict(signal=signal,entry=t.m.dates[start],ranking=audit,
                       coverage=sum(r is not None for r in records))


def stocks(t,start,stop,setting,values=None):
    b = Book(t.m,setting,.30*CAPITAL,start,stop)
    target = np.full(10,.10)
    if values is not None:
        target[:] = 0
        target[np.argsort(-values,kind='stable')[:5]] = .2
    b.execute(start,stop-5,target,False)
    return b.finish()


def run(t,facts,start,stop,setting,detail=False):
    if not LOOKBACK<=start<stop-5<=len(t.m.dates):
        raise ValueError('Invalid trading window.')
    values,audit = selection(t,facts,start)
    selected = {k:stocks(t,start,stop,setting,v) for k,v in values.items()}
    equal = stocks(t,start,stop,setting)
    base = fixed(t.pair,start,stop,setting)
    hedge,events = protected(t,start,stop,setting)
    if base.reviews[0]!=hedge.reviews[0]:
        raise ValueError('ETF entry mismatch.')
    portfolios = {k:[base,v] for k,v in selected.items()}
    portfolios.update(Combined=[hedge,selected['Select']],Passive=[base,equal],Guard=[hedge,equal],
                      ETF=[hold(t.m,start,stop,setting,1.)],
                      GoldMix=[hold(t.m,start,stop,setting,.8),hold(t.gold,start,stop,setting,.2)])
    full,curves = {},{}
    for k in LABELS:
        books = portfolios[k]
        r,line = score(books)
        if k not in ('ETF','GoldMix'):
            opening = books[1].reviews[0]
            r.update(stocks=sum(q>0 for q in opening['shares']),cash=opening['cash'])
        r['traded'] = float(sum(b.gross for b in books))
        full[k] = r
        if detail and r['feasible']:
            curves[k] = (line/CAPITAL-1).round(9).tolist()
    keys = ['Passive','Guard','Select','Combined']
    attribution = {}
    if all(full[k]['feasible'] for k in keys):
        p,g,s,c = (full[k]['net'] for k in keys)
        if abs((c-p)-(s-p)-(g-p))>1e-10:
            raise ArithmeticError('Return attribution mismatch.')
        attribution = dict(selection=s-p,defense=g-p,total=c-p)
    for j,row in enumerate(audit['ranking']):
        row.update(target=selected['Select'].reviews[0]['weights'][j],
                   shares=selected['Select'].reviews[0]['shares'][j])
    return dict(full=full,curves=curves,attribution=attribution,switches=len(events),
                audit=audit,end=t.m.dates[stop-1])


def evaluate(t,facts,setting):
    n = len(t.m.dates)
    if n-LOOKBACK not in (252,504):
        raise ValueError('Invalid study horizon.')
    result = run(t,facts,LOOKBACK,n,setting,True)
    annual = [run(t,facts,i,i+252,setting) for i in range(LOOKBACK,n,252)]
    a = result['full']['Combined']
    counts = {k:compare([r['full'] for r in annual],'Combined',k) for k in CONTROLS}
    coverage = min(r['audit']['coverage'] for r in [result,*annual])
    passed = bool(coverage>=8 and a['feasible'] and a['net']>0 and
        all(all(outcome(a,result['full'][k])) and counts[k]['passed'] for k in CONTROLS))
    return dict(**result,annual=annual,counts=counts,coverage=coverage,passed=passed)


def qualify(panels):
    return len(panels)==10 and all(p['complete'] and len(p['runs'])==len(SETTINGS)
        and all(r['passed'] for r in p['runs']) for p in panels.values())
