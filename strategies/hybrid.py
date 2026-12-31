"""V4.1 hybrid. Separate from the locked V4 sources, including for the paper trial."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from backtesting.v4 import Book
from strategies.v4 import PASSIVE, RIDGE, STABLE, Ranking, standardize

HYBRID = 'Ridge + resilience'
PORTFOLIOS = (PASSIVE, RIDGE, STABLE, HYBRID)


class HybridRank(Ranking):
    def __init__(self, market):
        super().__init__(market)
        # Equal-weight daily returns of the fixed universe, compounded from the past.
        daily = pd.DataFrame(market.close).pct_change(fill_method=None).mean(axis=1).fillna(0.)
        index = (1+daily).cumprod()
        self.loss = (1-index/index.rolling(126,min_periods=1).max()).to_numpy()
        self.breadth = (self.x[:,:,6]>0).mean(axis=1)

    def defensive(self,i,previous):
        if self.loss[i] >= .10 or self.breadth[i] <= .3125:
            return True
        if self.loss[i] <= .06 and self.breadth[i] >= .5625:
            return False
        return previous

    def scores(self, i, rule):
        if rule != HYBRID:
            return super().scores(i,rule)
        if (i,rule) in self.cache:
            return self.cache[i,rule]
        resilience = super().scores(i,STABLE)
        ids = list(resilience)
        x,y,_ = self.training(i)
        # Huber reweighting reduces the influence of extreme forward returns.
        # Each previous 63-day outcome ends before today's decision.
        weight = np.ones(len(y))
        for _ in range(4):
            xt = x.T*weight
            beta = np.linalg.solve(xt@x + .25*weight.sum()*np.eye(x.shape[1]),xt@y)
            err = y-x@beta
            scale = max(1e-6,1.4826*np.median(abs(err-np.median(err))))
            weight = np.minimum(1.,1.35*scale/np.maximum(abs(err),1e-9))
        forecast = standardize(self.x[i,ids])@beta
        safety = .65 if self.loss[i]>=.06 or self.breadth[i]<.5 else .35
        combined = (1-safety)*standardize(forecast)+safety*standardize(np.array(list(resilience.values())))
        self.cache[i,rule] = dict(zip(ids,map(float,combined)))
        return self.cache[i,rule]


@dataclass
class HybridBook(Book):
    defensive_mode: bool = False
    next_risk: int = 0

    def decide(self,ranking,i,rule,elapsed):
        if rule!=HYBRID:
            return super().decide(ranking,i,rule,elapsed)
        changed = False
        if elapsed>=self.next_risk:
            new = ranking.defensive(i,self.defensive_mode)
            changed = new != self.defensive_mode
            self.defensive_mode = new
            self.next_risk = elapsed+5
        held = [j for j,q in enumerate(self.shares) if q]
        if elapsed>=self.next_review:
            self.pending = ranking.choose(i,rule,held)
            self.next_review = elapsed+63
        elif changed:
            self.pending = held or None

    def session(self,m,i,costs):
        if not self.defensive_mode or self.pending is None:
            return super().session(m,i,costs)
        # Size the order against half of opening equity. Sales precede buys.
        # Reuse V4's cash, whole-unit, drift band and cost handling.
        class ReducedBook(Book):
            def nav(self, prices):
                return .5*super().nav(prices)
        trade = ReducedBook(self.cash,self.shares,self.fills,self.next_review,self.pending)
        trade.session(m,i,costs)
        self.cash,self.pending = trade.cash,trade.pending
