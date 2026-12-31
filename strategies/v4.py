"""Long-only research candidates. Every ranking is a function of a closed prefix."""
import numpy as np
import pandas as pd

PASSIVE = 'Buy and hold'
LEADERS = 'Sector leaders'
STABLE = 'Downside resilience'
RIDGE = 'Adaptive ridge'
PERIOD = {LEADERS: 63, STABLE: 126, RIDGE: 63}
RULES = tuple(PERIOD)
SLOTS = 6


def standardize(x):
    return (x - x.mean(axis=0)) / np.maximum(x.std(axis=0), 1e-8)


class Ranking:
    def __init__(self, market):
        self.m = market
        close = pd.DataFrame(market.close)
        ret = close.pct_change(fill_method=None)
        downside = ret.clip(upper=0).pow(2).rolling(126).mean().pow(.5)
        features = [
            close.shift(21) / close.shift(252) - 1,
            close.shift(21) / close.shift(126) - 1,
            close / close.shift(21) - 1,
            ret.rolling(126).std(), downside,
            close / close.rolling(252).max() - 1,
            close / close.rolling(200).mean() - 1,
        ]
        self.x = np.stack([df.to_numpy() for df in features], axis=2)
        self.eligible = np.isfinite(self.x).all(axis=2) & market.member
        self.cache = {}

    def training(self, i):
        # Predict relative 63-session open-to-open performance. Even the most
        # recent label must finish strictly before the current decision day.
        xs, ys, dates = [], [], []
        m = self.m
        for t in range(i-65, max(251, i-1260), -21):
            ids = np.flatnonzero(self.eligible[t])
            if len(ids) < SLOTS:
                continue
            entry = m.open[t+1, ids]
            exit_price = m.open[t+64, ids].copy()
            for j in np.flatnonzero(~np.isfinite(exit_price)):
                payments = m.pay[t+1:t+65, ids[j]]
                exit_price[j] = payments[np.isfinite(payments)].sum()
            tradable = np.isfinite(entry)
            if tradable.sum() < SLOTS:
                continue
            y = np.clip(exit_price[tradable] / entry[tradable] - 1, -1, 1)
            xs.append(standardize(self.x[t, ids[tradable]]))
            ys.append(y - y.mean())
            dates.append(t+64)
        if len(dates) < 8:
            raise ValueError('Ridge requires at least eight completed training cohorts.')
        return np.vstack(xs), np.concatenate(ys), dates

    def scores(self, i, rule):
        if (i,rule) in self.cache:
            return self.cache[i,rule]
        if i < 252 or i >= len(self.m.dates):
            raise ValueError('Need at least 253 completed sessions.')
        ids = np.flatnonzero(self.eligible[i])
        if len(ids) < SLOTS:
            raise ValueError('Fewer than six eligible stocks with sufficient history.')
        z = standardize(self.x[i,ids])
        if rule == RIDGE:
            x, y, _ = self.training(i)
            beta = np.linalg.solve(x.T @ x + .25 * len(x) * np.eye(x.shape[1]), x.T @ y)
            score = z @ beta
        elif rule == LEADERS:
            strength = .55*z[:,0] + .45*z[:,1]
            sectors = np.array(self.m.sectors)[ids]
            sector = np.array([strength[sectors == s].mean() for s in sectors])
            score = .50*sector + .35*strength - .15*z[:,3]
        elif rule == STABLE:
            score = -.55*z[:,4] - .2*z[:,3] + .25*z[:,0]
        else:
            raise ValueError('Unknown portfolio rule.')
        values = dict(zip(map(int, ids), map(float, score)))
        self.cache[i,rule] = values
        return values

    def choose(self, i, rule, held=()):
        if rule == PASSIVE:
            names = np.flatnonzero(self.m.member[i]).tolist()
            if len(names) < SLOTS:
                raise ValueError('Buy and hold needs at least six constituents.')
            return names
        scores = self.scores(i,rule)
        order = sorted(scores, key=lambda j: (-scores[j], self.m.names[j]))
        # Keep incumbents still in the top eight before opening new slots.
        keep = [j for j in order[:SLOTS+2] if j in held]
        chosen, sectors = [], []
        for j in keep + order:
            s = self.m.sectors[j]
            if j not in chosen and sectors.count(s) < 2:
                chosen.append(j)
                sectors.append(s)
            if len(chosen) == SLOTS:
                break
        if len(chosen) < SLOTS:
            raise ValueError('Sector limits require at least six eligible stocks across three sectors.')
        return chosen
