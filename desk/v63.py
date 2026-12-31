"""Indian adaptive gold research. No paper account access."""
from types import SimpleNamespace
import numpy as np

from desk.v59 import Book, CAPITAL, LENGTHS, summary, outcome
from desk.v62 import Diversified, BENCH

LABELS = {'V63':'V6.3','V62':'Fixed V6.2','ETF':'Hold NIFTYBEES','GoldMix':'Fixed 80/20',
          'Balanced':'Rebalanced 20% gold','Passive':'Adaptive with equal stocks',
          'Matched':'Passive 50/20/30','Basket':'Hold stocks','Blend':'Passive 70/30',
          'Adaptive':'Adaptive ETFs only'}
REQUIRED = (*BENCH,'V62','Balanced','Passive')


def gold_target(closes):
    """Return the weight in the total starting portfolio, using only completed bars."""
    c = np.asarray(closes[-253:],float)
    if c.shape!=(253,2) or not np.isfinite(c).all() or c.min()<=0:
        raise ValueError('Expected 253 valid closes for equity and gold.')
    relative = .5*(c[-1]/c[-127]+c[-1]/c[0])-1
    trend = c[-1,0]/c[-200:,0].mean()
    lead = relative[1]-relative[0]
    if trend<.97 and lead>.05:
        return .35
    if trend>1.03 and lead<-.05:
        return .10
    return .20


def pair(m,gold):
    # Book excludes column zero in multi-instrument mode. Both remaining legs use ETF fees.
    def join(e,g):
        return np.column_stack([e[:,0],e[:,0],g[:,0]])
    return SimpleNamespace(region='IN',dates=m.dates,med=join(m.med,gold.med),
        price={k:join(m.price[k],gold.price[k]) for k in ('Open','Close')})


def mixed(m,start,stop,setting,size,adaptive=True):
    if not (253<=start<stop-5<=len(m.dates)-5):
        raise ValueError('Outside the research calendar.')
    b = Book(m,setting,CAPITAL*size,start,stop)
    b.etf = True
    b.decisions = []
    for day in range(start,stop-5,21):
        target = (gold_target(b.close[day-253:day]) if adaptive else .20)/size
        holdings = b.q*b.close[day-1]
        before = holdings[1]/(b.cash+holdings.sum())
        trade = day==start or abs(before-target)>=.05
        b.decisions.append(dict(signal=m.dates[day-1],execution=m.dates[day],
            current=float(before),target=float(target),submit=bool(trade)))
        if trade:
            b.execute(day,min(day+21,stop-5),np.array([1-target,target]),False)
    return b.finish()


def hold(m,start,stop,setting,size):
    b = Book(m,setting,CAPITAL*size,start,stop,True)
    b.execute(start,stop-5,np.ones(1),False)
    return b.finish()


def score(parts):
    value,nav = summary(parts)
    # If cash or liquidity prevents funding either requested ETF leg, flag the run.
    funded = True
    for b in parts:
        if not b.etf:
            continue
        entry = b.reviews[0]
        cost = np.asarray(entry['shares'])@b.close[b.start-1]
        funded &= min(entry['shares'])>0 and cost>=9*entry['cash']
    value['funded'] = bool(funded)
    if not funded:
        value.update(feasible=False,net=None,dd=None)
    return value,nav


class Adaptive(Diversified):
    def __init__(self,m,symbols,facts,gold):
        super().__init__(m,symbols,facts,gold)
        self.market = pair(m,self.gold)

    def run(self,start,stop,setting):
        if start not in self.allocations:
            raise ValueError('Unscheduled signal.')
        def index(size):
            return hold(self.m,start,stop,setting,size)
        def stocks(size):
            b = Book(self.m,setting,CAPITAL*size,start,stop)
            b.execute(start,stop-5,np.full(len(self.symbols),1/len(self.symbols)),False)
            return b.finish()
        core = mixed(self.market,start,stop,setting,.70)
        stable = mixed(self.market,start,stop,setting,.70,False)
        gold = hold(self.gold,start,stop,setting,.20)
        equity = index(.50)
        se = self.buffered(start,stop,setting,CAPITAL*.30)
        eq = stocks(.30)
        parts = {'V63':[core,se],'V62':[equity,gold,se],'ETF':[index(1.)],
            'Balanced':[stable,se],'Passive':[core,eq],'Matched':[equity,gold,eq],
            'GoldMix':[index(.80),gold],'Basket':[stocks(1.)],'Blend':[index(.70),eq],
            'Adaptive':[mixed(self.market,start,stop,setting,1.)]}
        values,curves = {},{}
        for k,books in parts.items():
            values[k],nav = score(books)
            if start==253 and stop==len(self.m.dates) and values[k]['feasible']:
                curves[k] = (nav/CAPITAL-1).round(8).tolist()
        return values,curves,core.decisions


def evaluate(trial,setting):
    m = trial.m
    end = len(m.dates)
    if end<=253 or (end-253)%252:
        raise ValueError('Require whole years.')
    full,curves,log = trial.run(253,end,setting)
    a = full['V63']
    checks = {'Net profit':a['feasible'] and a['net']>0,
              'Financial coverage':all(x['covered']>=.75*len(trial.symbols) for x in trial.audit)}
    for key in REQUIRED:
        checks[key+' full period'] = all(outcome(a,full[key]))
    windows = {}
    for length in LENGTHS:
        rows = []
        for start in range(253,end,length):
            vals,_,_ = trial.run(start,start+length,setting)
            rows.append(dict(start=m.dates[start],end=m.dates[start+length-1],**vals))
        counts = {}
        for b in REQUIRED:
            pairs = [outcome(r['V63'],r[b]) for r in rows]
            wins = sum(x for x,y in pairs)
            both = sum(x and y for x,y in pairs)
            invalid = sum(not r['V63']['feasible'] or not r[b]['feasible'] for r in rows)
            counts[b] = dict(wins=wins,lower=sum(y for x,y in pairs),both=both,invalid=invalid)
            checks[f'{length} vs {b}'] = invalid==0 and 5*wins>=3*len(rows) and 2*both>=len(rows)
        windows[str(length)] = dict(rows=rows,counts=counts)
    return dict(full=full,curves=curves,decisions=log,setting=list(setting),windows=windows,
                checks=checks,passed=all(checks.values()))
