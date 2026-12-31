"""V6.2 research only. Gold allocation and a turnover buffer for sector peers."""
from types import SimpleNamespace
import numpy as np
from desk.v59 import Book, Trial, CAPITAL, summary, outcome, LENGTHS

GOLD = .20
STOCKS = .30
BUFFER = .10
BENCH = ('ETF','Basket','Blend','GoldMix','Matched')
LABELS = {'V62':'V6.2','ETF':'Hold index','Basket':'Hold stocks','Blend':'Passive 70/30',
          'GoldMix':'Index 80 / gold 20','Matched':'Passive 50/20/30',
          'V59':'V5.9','NoBuffer':'V6.2 without retention'}


class Diversified(Trial):
    def __init__(self,market,symbols,facts,gold):
        super().__init__(market,symbols,facts)
        if gold.index.strftime('%Y-%m-%d').tolist()!=market.dates:
            raise ValueError('Unaligned gold dates.')
        self.gold = SimpleNamespace(region=market.region,
            price={k:gold[[k]].to_numpy(float) for k in ('Open','Close')},
            med=gold[['Volume']].rolling(20).median().shift().to_numpy())
        self.scores = {253+i*63:np.array([r['score'] for r in audit['stocks']])
                       for i,audit in enumerate(self.audit)}

    def retain(self,day,budget,limit,qty):
        target = self.choose(day,budget,limit)
        for i in range(0,len(qty),2):
            for j in (i,i+1):
                peer = i+1 if j==i else i
                if (qty[j]>0 and target[peer]>0 and target[j]==0 and
                        self.scores[day][peer]-self.scores[day][j]<=BUFFER):
                    price = self.m.price['Close'][day-1,j+1]
                    desired = int(budget*target[peer]/price)
                    cap = int(self.m.med[day,j+1]*limit)//2
                    if 1<=desired<=max(int(qty[j]),cap):
                        target[j],target[peer] = target[peer],0.
                        break
        return target

    def buffered(self,start,stop,setting,budget):
        book = Book(self.m,setting,budget,start,stop)
        for day in range(start,stop-5,252):
            capital = book.cash+book.q@book.close[day-1]
            weights = self.retain(day,capital,setting[2],book.q)
            book.execute(day,min(day+252,stop-5),weights,day!=start)
        return book.finish()

    def run(self,start,stop,setting):
        if start not in self.allocations or not start+5<stop<=len(self.m.dates):
            raise ValueError('Invalid research window.')
        def hold(size,market=None,stocks=False):
            target = np.full(len(self.symbols),1/len(self.symbols)) if stocks else np.ones(1)
            b = Book(market or self.m,setting,CAPITAL*size,start,stop,not stocks)
            b.execute(start,stop-5,target,False)
            return b.finish()
        gold = hold(GOLD,self.gold)
        core = hold(1-GOLD-STOCKS)
        previous = hold(1-STOCKS)
        passive = hold(STOCKS,stocks=True)
        selected = self.selected(start,stop,setting,CAPITAL*STOCKS)
        new = self.buffered(start,stop,setting,CAPITAL*STOCKS)
        books = {'V62':[core,gold,new],'ETF':[hold(1)],'Basket':[hold(1,stocks=True)],
                 'Blend':[previous,passive],'GoldMix':[hold(1-GOLD),gold],
                 'Matched':[core,gold,passive],'V59':[previous,selected],
                 'NoBuffer':[core,gold,selected]}
        metrics,curves = {},{}
        for key,parts in books.items():
            metrics[key],nav = summary(parts)
            if start==253 and stop==len(self.m.dates) and metrics[key]['feasible']:
                curves[key] = (nav/CAPITAL-1).round(8).tolist()
        return metrics,curves


def study(trial,setting):
    m = trial.m
    end = len(m.dates)
    if end<=253 or (end-253)%252:
        raise ValueError('Require whole blocks.')
    full,curves = trial.run(253,end,setting)
    a = full['V62']
    checks = {'Profit after costs':a['feasible'] and a['net']>0,
              'Financial coverage':all(r['covered']>=.75*len(trial.symbols) for r in trial.audit)}
    for b in BENCH:
        checks[b+' full period'] = all(outcome(a,full[b]))
    windows = {}
    for length in LENGTHS:
        rows = []
        for day in range(253,end,length):
            value,_ = trial.run(day,day+length,setting)
            rows.append(dict(start=m.dates[day],end=m.dates[day+length-1],**value))
        counts = {}
        for b in BENCH:
            pairs = [outcome(r['V62'],r[b]) for r in rows]
            wins = sum(x for x,y in pairs)
            both = sum(x and y for x,y in pairs)
            invalid = sum(not r['V62']['feasible'] or not r[b]['feasible'] for r in rows)
            counts[b] = dict(wins=wins,lower=sum(y for x,y in pairs),both=both,invalid=invalid)
            checks[f'{length} vs {b}'] = invalid==0 and 5*wins>=3*len(rows) and 2*both>=len(rows)
        windows[str(length)] = dict(rows=rows,counts=counts)
    return dict(full=full,curves=curves,setting=list(setting),windows=windows,checks=checks,
                passed=all(checks.values()))
