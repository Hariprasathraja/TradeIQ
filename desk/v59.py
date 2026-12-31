"""V5.9 research. Independent index and stock budgets. No paper-account access."""
from math import floor
import numpy as np
import pandas as pd
from desk.v56 import CAPITAL, SETTINGS, LENGTHS, fee, compare
from desk.v57 import guard
from desk.v58 import allocate, quality_on, severe

CORE = .70
LABELS = {'V59':'V5.9','ETF':'Hold ETF','Basket':'Hold stocks','Blend':'Passive 70/30',
          'Selected':'Selection only','Guard':'With defensive sales','Matched':'Risk matched'}
BENCHMARKS = ('ETF','Basket','Blend')


def capacity(median,limit):
    """Volume is the median of 20 completed bars, excluding execution day."""
    if not np.isfinite(median) or median<=0 or not 0<limit<=.01:
        raise ValueError('Invalid volume or participation.')
    return floor(median*limit)


class Book:
    def __init__(self,market,setting,budget,start,stop,etf=False):
        when,self.scale,self.limit = setting
        self.region = market.region
        self.etf = etf
        cols = slice(0,1) if etf else slice(1,None)
        self.price = market.price[when][:,cols]
        self.close = market.price['Close'][:,cols]
        self.med = market.med[:,cols]
        self.q = np.zeros(self.close.shape[1],dtype=np.int64)
        self.pending = self.q.copy()
        self.start,self.stop = start,stop
        self.cash = budget
        self.fees = self.gross = 0.
        self.buys = self.fills = self.clipped = self.unfilled = 0
        self.exit_days = set()
        self.orders = []
        self.reviews = []
        self.nav = np.zeros(stop-start)
        self.last = start

    def mark(self,end):
        if end>self.last:
            self.nav[self.last-self.start:end-self.start] = self.cash+self.close[self.last:end]@self.q
            self.last = end

    def submit(self,day,target,rebalance):
        prev = self.close[day-1]
        if not np.isfinite(target).all() or min(target)<0 or sum(target)>1.00000001:
            raise ValueError('Invalid allocation.')
        value = self.cash+self.q@prev
        wanted = np.floor(value*target/prev).astype(np.int64)
        for j in range(len(wanted)):
            # Never sell merely because market liquidity shrank.
            ceiling = capacity(self.med[day,j],self.limit)//2
            if wanted[j]>max(self.q[j],ceiling):
                wanted[j] = max(self.q[j],ceiling)
                self.clipped += 1
        self.pending = wanted-self.q
        if rebalance:
            small = (np.abs(self.pending)*prev<.05*value)&(wanted>0)&(self.q>0)
            self.pending[small] = 0

    def fill(self,t,j,change,liquidating=False):
        adv = float(self.med[t,j])
        volume = capacity(adv,self.limit)
        price = float((self.close if liquidating else self.price)[t,j])
        sell = change<0
        qty = min(abs(int(change)),volume)
        if sell:
            qty = min(qty,int(self.q[j]))
        else:
            # A partly filled order is checked again using the latest lagged volume.
            room = max(0,volume//2-int(self.q[j]))
            if qty>room:
                self.clipped += 1
            qty = min(qty,room,floor(max(0,self.cash)/price))
            while qty and qty*price+fee(qty,price,adv,False,self.scale,self.region,self.etf)>self.cash:
                qty -= 1
        if not qty:
            return 0
        delta = -qty if sell else qty
        cost = fee(qty,price,adv,sell,self.scale,self.region,self.etf)
        self.cash -= delta*price+cost
        self.q[j] += delta
        self.fees += cost
        self.gross += qty*price
        self.buys += int(not sell)
        self.fills += 1
        if liquidating:
            self.exit_days.add(t)
        if self.q[j]<0 or self.cash < -1e-6:
            raise ArithmeticError('Unfunded order.')
        self.orders.append((t,int(j),int(delta),int(self.q[j]),volume))
        return delta

    def execute(self,day,end,target,rebalance):
        self.mark(day)
        self.submit(day,target,rebalance)
        before = self.q.copy()
        for t in range(day,min(day+5,end)):
            if not self.pending.any():
                break
            self.mark(t)
            for j in np.argsort(self.pending,kind='stable'):
                if self.pending[j]:
                    self.pending[j] -= self.fill(t,j,self.pending[j])
        self.unfilled += int(np.count_nonzero(self.pending))
        self.reviews.append(dict(day=day,weights=target.tolist(),shares=self.q.tolist(),
                                 changes=(self.q-before).tolist(),cash=float(self.cash)))

    def finish(self):
        liquidation = self.stop-5
        # Reserve the final five sessions. Sell early only if estimated capacity requires it.
        for t in range(liquidation,self.stop):
            self.mark(t)
            for j,q in enumerate(self.q):
                room = capacity(self.med[t,j],self.limit)
                sell = max(0,int(q)-(self.stop-t-1)*room)
                if sell:
                    self.fill(t,j,-sell,True)
        self.mark(self.stop)
        return self


def summary(books):
    nav = sum(b.nav for b in books)
    remainder = sum(float(b.q@b.close[b.stop-1]) for b in books)
    peak = np.maximum.accumulate(np.maximum(nav,CAPITAL))
    ok = all(b.buys>0 for b in books) and remainder==0
    return dict(net=float(nav[-1]/CAPITAL-1) if ok else None,
        dd=float((1-nav/peak).max()) if ok else None, feasible=ok,
        residual=remainder,fees=float(sum(b.fees for b in books)),
        fills=sum(b.fills for b in books),clipped=sum(b.clipped for b in books),
        unfilled=sum(b.unfilled for b in books),exit_days=len(set().union(*(b.exit_days for b in books)))),nav


class Trial:
    def __init__(self,m,symbols,facts):
        self.m = m
        self.symbols = symbols
        self.allocations = {}
        self.audit = []
        c = m.price['Close']
        self.guard = severe(c,guard(c))
        self.changes = np.flatnonzero(np.diff(self.guard)!=0)+2
        for i in range(252,len(c)-1,63):
            day = m.dates[i]
            def facts_at(key):
                return [quality_on(facts.get(s,{}).get(key,[]),day) for s in symbols]
            rows = facts_at('rows')
            w,_,metrics = allocate(c[:i+1,1:],rows)
            w /= w.sum()
            choices = []
            for j in range(0,len(w),2):
                leader = j+int(metrics['score'][j+1]>metrics['score'][j])
                choices.append((leader,2*j+1-leader,float(w[j]+w[j+1])))
            self.allocations[i+1] = choices
            details = []
            for j,(symbol,r) in enumerate(zip(symbols,rows)):
                details.append(dict(symbol=symbol,score=float(metrics['score'][j]),
                    quality=float(metrics['quality'][j]),preferred=choices[j//2][0]==j,
                    basis=r['basis'] if r else 'Neutral',source=r['source'] if r else None,
                    end=r['end'] if r else None,available=r['available'] if r else None,
                    accession=r.get('accession') if r else None,tags=r.get('tags') if r else None))
            self.audit.append(dict(signal=day,execution=m.dates[i+1],stocks=details,
                prior=sum(r is not None for r in facts_at('standard')),covered=sum(r is not None for r in rows)))

    def choose(self,day,budget,limit):
        w = np.zeros(len(self.symbols))
        for leader,other,weight in self.allocations[day]:
            for j in (leader,other):
                price = float(self.m.price['Close'][day-1,j+1])
                q = floor(budget*weight/price)
                if q>=1 and q<=capacity(self.m.med[day,j+1],limit)//2:
                    w[j] = weight
                    break
        return w

    def selected(self,start,stop,setting,budget,defensive=False):
        book = Book(self.m,setting,budget,start,stop)
        annual = set(range(start,stop-5,252))
        changes = set(self.changes[(self.changes>start)&(self.changes<stop-5)].tolist()) if defensive else set()
        times = sorted(annual|changes)
        for day,end in zip(times,times[1:]+[stop-5]):
            if day in annual:
                capital = book.cash+book.q@book.close[day-1]
                target = self.choose(day,capital,setting[2])
            scale = self.guard[day-1] if defensive else 1.
            # Submit online so sizing never uses a future portfolio value.
            book.execute(day,end,target*scale,day!=start and day not in changes)
        return book.finish()

    def run(self,start,stop,setting):
        if start not in self.allocations or not start+5<stop<=len(self.m.dates):
            raise ValueError('Invalid test range.')
        n = len(self.symbols)
        equal = np.full(n,1/n)
        def hold(budget,etf=False,scale=1.):
            target = np.ones(1) if etf else equal
            book = Book(self.m,setting,budget,start,stop,etf)
            book.execute(start,stop-5,target*scale,False)
            return book.finish()
        core = hold(CAPITAL*CORE,True)
        budget = CAPITAL*(1-CORE)
        active = self.selected(start,stop,setting,budget)
        passive = hold(budget)
        initial = self.choose(start,budget,setting[2])
        close = self.m.price['Close'][start-127:start]
        returns = close[1:]/close[:-1]-1
        risk = float((returns @ np.r_[CORE,(1-CORE)*initial]).std())
        reference = float((returns @ np.r_[CORE,(1-CORE)*equal]).std())
        match = min(1.,risk/reference) if reference>0 else 1.
        sets = {'V59':[core,active],'ETF':[hold(CAPITAL,True)],'Basket':[hold(CAPITAL)],
                'Blend':[core,passive],'Selected':[self.selected(start,stop,setting,CAPITAL)],
                'Guard':[core,self.selected(start,stop,setting,budget,True)],
                'Matched':[hold(CAPITAL*CORE,True,match),hold(budget,False,match)]}
        metrics,curves = {},{}
        for key,books in sets.items():
            result,nav = summary(books)
            metrics[key] = result
            if start==253 and stop==len(self.m.dates) and setting==SETTINGS[0] and result['feasible']:
                curves[key] = (nav/CAPITAL-1).round(8).tolist()
        metrics['Matched'].update(scale=match,capped=risk>reference)
        metrics['V59'].update(stock_buys=active.buys,initial=initial.tolist())
        if start==253 and stop==len(self.m.dates):
            metrics['V59']['reviews'] = active.reviews
            metrics['V59']['exits'] = [[t,j,delta,limit] for t,j,delta,q,limit in active.orders if t>=stop-5]
        return metrics,curves


def outcome(a,b):
    if not a['feasible'] or not b['feasible']:
        return False,False
    return compare(a,b)


def evaluate(trial,setting):
    m = trial.m
    end = len(m.dates)
    if end<=253 or (end-253)%252:
        raise ValueError('Incomplete period.')
    full,curves = trial.run(253,end,setting)
    a = full['V59']
    checks = {'Funded positions and completed sales':a['feasible'],
              'Net profit':a['feasible'] and a['net']>0,
              'Financial coverage':all(x['covered']>=.75*len(x['stocks']) for x in trial.audit)}
    for b in BENCHMARKS:
        checks[b+' full return and drawdown'] = all(outcome(a,full[b]))
    windows = {}
    for length in LENGTHS:
        rows = []
        for i in range(253,end,length):
            result,_ = trial.run(i,i+length,setting)
            rows.append(dict(start=m.dates[i],end=m.dates[i+length-1],**result))
        counts = {}
        for b in list(LABELS)[1:]:
            pairs = [outcome(r['V59'],r[b]) for r in rows]
            wins = sum(x for x,y in pairs)
            both = sum(x and y for x,y in pairs)
            invalid = sum(not r['V59']['feasible'] or not r[b]['feasible'] for r in rows)
            counts[b] = dict(wins=wins,lower=sum(y for x,y in pairs),both=both,invalid=invalid)
            if b in BENCHMARKS:
                checks[f'{length} vs {b}'] = invalid==0 and 5*wins>=3*len(rows) and 2*both>=len(rows)
        windows[str(length)] = dict(rows=rows,counts=counts)
    return dict(full=full,curves=curves,setting=list(setting),windows=windows,checks=checks,
                passed=all(checks.values()))
