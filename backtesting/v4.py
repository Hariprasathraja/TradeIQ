"""Single-cash portfolio accounting shared by historical and forward paper books."""
from dataclasses import asdict, dataclass, field
from math import floor
import numpy as np
from strategies.v4 import PASSIVE, PERIOD


@dataclass
class Book:
    cash: float
    shares: list
    fills: list = field(default_factory=list)
    next_review: int = 0
    pending: list | None = None

    def snapshot(self):
        return asdict(self)

    def nav(self, prices):
        return float(self.cash + np.dot(self.shares, prices))

    def decide(self, ranking, i, rule, elapsed):
        if elapsed < self.next_review:
            return
        held = [j for j, qty in enumerate(self.shares) if qty]
        self.pending = ranking.choose(i, rule, held)
        self.next_review = elapsed + PERIOD.get(rule, 10**9)

    def fill(self, m, i, j, change, price, costs, kind):
        gross = abs(change)*float(price)
        bill = {} if kind == 'Settlement' else costs.bill(gross, change < 0)
        fee = sum(bill.values())
        self.cash -= float(change*price) + fee
        self.shares[j] += change
        if self.shares[j] < 0 or self.cash < -1e-6:
            raise ValueError('Position or cash limit exceeded.')
        self.fills.append(dict(date=str(m.dates[i].date()), symbol=m.names[j], reason=kind,
                               shares=change, price=float(price), charges=fee, **bill))

    def session(self, m, i, costs):
        for j in np.flatnonzero(np.isfinite(m.pay[i])):
            if self.shares[j]:
                self.fill(m,i,j,-self.shares[j],m.pay[i,j],costs,'Settlement')
        if self.pending is None:
            return
        # Targets fixed at the previous close. Simulate notional orders converted
        # to whole units at the opening print. No reranking on opening prices.
        orders = self.pending
        self.pending = None
        px = np.nan_to_num(m.open[i], nan=0.)
        nav = self.nav(px)
        slot = nav / len(orders)
        goal = [0]*len(self.shares)
        for j in orders:
            if not px[j]:
                continue  # no entry if settled overnight
            old = self.shares[j]
            weight = old*px[j]/slot if slot > 0 else 0
            goal[j] = old if .8 <= weight <= 1.2 else floor(slot/(px[j]+costs.cost(px[j])))
        for j, target in enumerate(goal):
            if target < self.shares[j]:
                self.fill(m,i,j,target-self.shares[j],px[j],costs,'Rebalance')
        for j in orders:
            if goal[j] <= self.shares[j]:
                continue
            affordable = floor(max(0.,self.cash)/(px[j]+costs.cost(px[j])))
            quantity = min(goal[j]-self.shares[j], affordable)
            if quantity:
                self.fill(m,i,j,quantity,px[j],costs,'Rebalance')

    def liquidate(self, m, i, costs):
        for j, qty in enumerate(self.shares):
            if qty:
                self.fill(m,i,j,-qty,m.close[i,j],costs,'Final close')


def simulate(ranking, rule, start, stop, capital, costs, detail=False):
    """Trade [start, stop), with the first decision made at close start-1."""
    m = ranking.m
    if start < 1 or stop > len(m.dates) or start >= stop-1 or capital <= 0:
        raise ValueError('Invalid simulation window or capital.')
    book = Book(float(capital), [0]*len(m.names))
    values, exposure = [], []
    for i in range(start,stop):
        if i < stop-1:
            book.decide(ranking,i-1,rule,i-start)
        book.session(m,i,costs)
        nav = book.nav(m.price[i])
        exposure.append((nav-book.cash)/nav if nav > 0 else 0)
        if i == stop-1:
            book.liquidate(m,i,costs)
        values.append(book.nav(m.price[i]))
    curve = np.array([capital]+values)
    years = max(1,(m.dates[stop-1]-m.dates[start]).days)/365.25
    charges = sum(f['charges'] for f in book.fills)
    turnover = sum(abs(f['shares'])*f['price'] for f in book.fills)
    result = dict(net=100*(values[-1]/capital-1), annual=100*((max(0.,values[-1])/capital)**(1/years)-1),
                  drawdown=float(100*(1-curve/np.maximum.accumulate(curve)).max()),
                  exposure=float(100*np.mean(exposure)), orders=len(book.fills), costs=charges,
                  turnover=float(turnover/(2*np.mean(curve)*years)))
    if detail:
        result.update(values=values, fills=book.fills)
    return result
