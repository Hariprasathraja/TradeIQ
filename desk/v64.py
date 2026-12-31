"""V6.4 Indian fixed target research. Does not access live portfolios."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
from desk.v59 import Book, CAPITAL, LENGTHS, outcome, capacity
from desk.v63 import pair, mixed, hold, score

LABELS = {'V64':'V6.4', 'ETF':'Hold NIFTYBEES', 'Equal':'Equal stocks, same ETFs',
          'GoldMix':'Hold index 80 / gold 20', 'Matched':'Hold 50 / 20 / 30',
          'Basket':'Hold all stocks', 'Blend':'Passive 70 / 30',
          'NoBuffer':'Reselect annually', 'Monthly':'Monthly ETF review',
          'Standard':'Monthly and reselect'}
BENCH = ('ETF','Equal','GoldMix','Matched','Basket','Blend')


def ranking(prices):
    p = np.asarray(prices[-253:],dtype=float)
    if p.ndim!=2 or len(p)!=253 or p.shape[1]<6 or not np.isfinite(p).all() or p.min()<=0:
        raise ValueError('Expected 253 closes for at least six stocks.')
    def percentile(x):
        return (pd.Series(x).rank().to_numpy()-1)/(len(x)-1)
    momentum = .5*(p[-22]/p[0]+p[-22]/p[-127])-1
    losses = np.minimum(p[-126:]/p[-127:-1]-1,0.)
    downside = np.sqrt(np.mean(losses**2,axis=0))
    drawdown = np.max(1-p/np.maximum.accumulate(p,axis=0),axis=0)
    return .50*percentile(momentum)+.30*percentile(-downside)+.20*percentile(-drawdown)


def choose(scores,qty,prices,med,budget,limit,retain):
    order = np.argsort(-np.asarray(scores),kind='stable')
    count = (len(order)+1)//2
    if retain:
        keep = [j for j in order[:count+2] if qty[j]>0]
        order = keep+[j for j in order if j not in keep]
    w = np.zeros(len(order))
    selected = 0
    for j in order:
        needed = int(budget/count/prices[j])
        if 1<=needed<=max(int(qty[j]),capacity(med[j],limit)//2):
            w[j] = 1/count
            selected += 1
            if selected==count:
                break
    return w


def market(frames,dates):
    return SimpleNamespace(region='IN',dates=dates.strftime('%Y-%m-%d').tolist(),
        price={k:np.column_stack([f[k].to_numpy(float) for f in frames]) for k in ('Open','Close')},
        med=np.column_stack([f.Volume.rolling(20).median().shift().to_numpy() for f in frames]))


def core(m,start,stop,setting):
    b = Book(m,setting,.70*CAPITAL,start,stop)
    b.etf = True
    target = np.array([5/7,2/7])
    for day in range(start,stop-5,63):
        held = b.q*b.close[day-1]
        if day==start or abs(held[1]/(b.cash+held.sum())-target[1])>=.08:
            b.execute(day,min(day+63,stop-5),target,False)
    return b.finish()


class Trial:
    def __init__(self,frames,index,gold,symbols):
        dates = frames[index].index
        if any(not dates.equals(frames[k].index) for k in [gold,*symbols]):
            raise ValueError('Unaligned market histories.')
        self.symbols = symbols
        self.m = market([frames[s] for s in [index,*symbols]],dates)
        self.gold = market([frames[gold]],dates)
        self.pair = pair(self.m,self.gold)
        self.scores = {i:ranking(self.m.price['Close'][i-253:i,1:]) for i in range(253,len(dates),63)}

    def selected(self,start,stop,setting,retain):
        b = Book(self.m,setting,CAPITAL*.30,start,stop)
        for day in range(start,stop-5,252):
            prices = b.close[day-1]
            budget = b.cash+b.q@prices
            w = choose(self.scores[day],b.q,prices,b.med[day],budget,setting[2],retain)
            b.execute(day,min(stop-5,day+252),w,retain and day>start)
        return b.finish()

    def run(self,start,stop,setting):
        if start not in self.scores or not start+5<stop<=len(self.m.dates):
            raise ValueError('Invalid reset.')
        def equal(size):
            b = Book(self.m,setting,size*CAPITAL,start,stop)
            b.execute(start,stop-5,np.full(len(self.symbols),1/len(self.symbols)),False)
            return b.finish()
        def index(size):
            return hold(self.m,start,stop,setting,size)
        slow = core(self.pair,start,stop,setting)
        fast = mixed(self.pair,start,stop,setting,.70,False)
        picked = self.selected(start,stop,setting,True)
        plain = self.selected(start,stop,setting,False)
        passive = equal(.30)
        gold = hold(self.gold,start,stop,setting,.20)
        books = {'V64':[slow,picked], 'ETF':[index(1.)], 'Equal':[slow,passive],
                 'GoldMix':[index(.80),gold], 'Matched':[index(.50),gold,passive],
                 'Basket':[equal(1.)], 'Blend':[index(.70),passive],
                 'NoBuffer':[slow,plain], 'Monthly':[fast,picked], 'Standard':[fast,plain]}
        result,curves = {},{}
        for k,parts in books.items():
            r,nav = score(parts)
            r['traded'] = float(sum(b.gross for b in parts))
            r['initial_stock_count'] = sum(np.count_nonzero(b.reviews[0]['shares']) for b in parts if not b.etf)
            result[k] = r
            if start==253 and stop==len(self.m.dates) and r['feasible']:
                curves[k] = (nav/CAPITAL-1).round(8).tolist()
        return result,curves,picked.reviews

    def evaluate(self,setting):
        dates = self.m.dates
        end = len(dates)
        if end<=253 or (end-253)%252:
            raise ValueError('Require whole 252-session blocks.')
        full,curves,reviews = self.run(253,end,setting)
        a = full['V64']
        checks = {'Profit':a['feasible'] and a['net']>0}
        for b in BENCH:
            checks[b+' full period'] = all(outcome(a,full[b]))
        windows = {}
        for length in LENGTHS:
            rows = []
            for day in range(253,end,length):
                values,_,_ = self.run(day,day+length,setting)
                rows.append(dict(start=dates[day],end=dates[day+length-1],**values))
            counts = {}
            for b in BENCH:
                wins = [outcome(r['V64'],r[b]) for r in rows]
                higher = sum(x for x,y in wins)
                both = sum(x and y for x,y in wins)
                invalid = sum(not r['V64']['feasible'] or not r[b]['feasible'] for r in rows)
                counts[b] = dict(higher=higher,both=both,lower=sum(y for x,y in wins),invalid=invalid)
                checks[f'{length} vs {b}'] = invalid==0 and 5*higher>=3*len(rows) and 2*both>=len(rows)
            windows[str(length)] = dict(rows=rows,counts=counts)
        return dict(full=full,curves=curves,reviews=reviews,setting=list(setting),windows=windows,
                    checks=checks,passed=all(checks.values()))
