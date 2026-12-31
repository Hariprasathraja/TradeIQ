"""Isolated diversified stock experiment. Column zero is the index ETF."""
from math import floor, sqrt
import numpy as np
from desk.v54 import charge
from risk.charges import Delivery

CAPITAL = 100000.
SETTINGS = [('Open', 1, .01), ('Open', 2, .01), ('Close', 1, .01),
            ('Close', 2, .01), ('Open', 1, .0025)]
LENGTHS = (63, 126, 252)
METHODS = ('Protected', 'Selection', 'Basket', 'ETF')
STOCK = Delivery(slippage=10)


def signals(prices):
    """Pair adjacent sector peers. Each row is known at that close."""
    p = np.asarray(prices, dtype=float)
    if (p.ndim != 2 or len(p) < 253 or p.shape[1] < 2 or p.shape[1] % 2
            or not np.isfinite(p).all() or p.min() <= 0):
        raise ValueError('Need complete positive sector pairs and 253 closes.')
    returns = p[1:] / p[:-1] - 1
    raw = np.zeros_like(p)
    protected = np.zeros_like(p)
    for i in range(252, len(p), 21):
        recent = returns[i-63:i]
        if (i - 252) % 63 == 0:
            strength = .5 * (p[i-21] / p[i-126] + p[i-21] / p[i-252]) - 1
            downside = np.sqrt(np.mean(np.minimum(recent, 0.) ** 2, axis=0))
            scores = (strength / np.maximum(downside, .005)).reshape(-1, 2)
            lead = np.sign(scores[:, 0] - scores[:, 1])
            weights = np.column_stack((1 + .30 * lead, 1 - .30 * lead)).flatten() / p.shape[1]
        breadth = np.mean(p[i] >= p[i-199:i+1].mean(axis=0))
        volatility = (recent @ weights).std(ddof=1) * sqrt(252)
        exposure = min(.65 if breadth < .40 else 1., .18 / max(volatility, 1e-8))
        raw[i:i+21] = weights
        protected[i:i+21] = weights * exposure
    return {'Protected': protected, 'Selection': raw}


def fee(q, price, median, sell, scale, region, etf=False):
    if q == 0:
        return 0.
    gross = q * price
    base = (charge(gross, sell, 0, 1, region) if etf or region == 'US'
            else STOCK.cost(gross, sell))
    return scale * (base + .0015 * gross * sqrt(q / (.01 * median)))


class Market:
    def __init__(self, frames, region):
        first = next(iter(frames.values()))
        if (region not in ('IN', 'US') or first.index.has_duplicates or
                not first.index.is_monotonic_increasing or
                any(not first.index.equals(x.index) for x in frames.values())):
            raise ValueError('Invalid market or dates.')
        self.dates = first.index.strftime('%Y-%m-%d').tolist()
        self.region = region
        self.price = {k: np.column_stack([f[k].to_numpy(float) for f in frames.values()])
                      for k in ('Open', 'Close', 'Volume')}
        if any(not np.isfinite(x).all() or x.min() <= 0 for x in self.price.values()):
            raise ValueError('Missing or invalid price or volume.')
        self.med = np.column_stack([f.Volume.rolling(20).median().shift().to_numpy()
                                    for f in frames.values()])
        self.weights = signals(self.price['Close'][:, 1:])

    def run(self, method, start, stop, setting):
        """[start,stop) starts with fresh cash. Hold benchmarks get full entry capacity."""
        if not (253 <= start < stop <= len(self.dates)) or method not in METHODS:
            raise ValueError('Invalid simulation window or rule.')
        when, scale, cap = setting
        etf = method == 'ETF'
        active = method in self.weights
        cols = slice(0, 1) if etf else slice(1, None)
        close = self.price['Close'][:, cols]
        fill = self.price[when][:, cols]
        median = self.med[:, cols]
        n = close.shape[1]
        cash = CAPITAL
        units = np.zeros(n, dtype=np.int64)
        nav = np.empty(stop-start)
        fees = turnover = 0.
        trades = unfilled = 0
        for day in range(start, stop, 21 if active else stop-start):
            end = min(stop, day + 21) if active else stop
            prev = close[day-1]
            value = cash + units @ prev
            if active:
                target = self.weights[method][day-1]
                pending = np.floor(value * target / prev).astype(np.int64) - units
                if day != start:
                    pending[np.abs(pending * prev) < .015 * value] = 0
            else:
                pending = np.floor(CAPITAL / n / fill[day]).astype(np.int64)
            mark = day
            for t in range(day, min(end, day + (5 if active else 1))):
                if not pending.any():
                    break
                for j in np.argsort(pending, kind='stable'):
                    if not pending[j]:
                        continue
                    sell = pending[j] < 0
                    price, adv = float(fill[t, j]), float(median[t, j])
                    q = abs(int(pending[j]))
                    if active:
                        q = min(q, floor(cap * adv))
                    budget = cash if active else min(cash, CAPITAL / n)
                    if not sell:
                        q = min(q, floor(max(0., budget) / price))
                        while q and q*price + fee(q, price, adv, False, scale, self.region, etf) > budget:
                            q -= 1
                    if not q:
                        continue
                    cost = fee(q, price, adv, sell, scale, self.region, etf)
                    delta = -q if sell else q
                    cash -= delta * price + cost
                    units[j] += delta
                    pending[j] -= delta
                    fees += cost
                    turnover += q * price
                    trades += 1
                if cash < -1e-6 or units.min() < 0:
                    raise ArithmeticError('Unfunded order.')
                nav[t-start] = cash + units @ close[t]
                mark = t + 1
            if active:
                unfilled += int(np.count_nonzero(pending))
            nav[mark-start:end-start] = cash + close[mark:end] @ units
        # Terminal liquidation is an estimate. Capacity breaches invalidate a pass.
        exit_cost = sum(fee(int(q), float(p), float(v), True, scale, self.region, etf)
                        for q, p, v in zip(units, close[stop-1], median[stop-1]))
        nav[-1] -= exit_cost
        peak = np.maximum.accumulate(np.maximum(nav, CAPITAL))
        result = dict(net=float(nav[-1]/CAPITAL-1), dd=float((1-nav/peak).max()),
                      fees=float(fees+exit_cost), traded=float(turnover/CAPITAL),
                      fills=trades, residual=unfilled,
                      over_cap=bool((units > cap*median[stop-1]).any()))
        return result, nav


def compare(a, b):
    return a['net'] > b['net'], a['dd'] < b['dd']


def evaluate(market, setting):
    stop = len(market.dates)
    if (stop-253) % 252 or stop <= 253:
        raise ValueError('Expected whole test years.')
    full, curves = {}, {}
    for method in METHODS:
        full[method], nav = market.run(method, 253, stop, setting)
        if setting == SETTINGS[0]:
            curves[method] = (nav/CAPITAL-1).round(8).tolist()
    a = full['Protected']
    passed = a['net'] > 0 and not a['over_cap']
    passed &= all(all(compare(a, full[b])) for b in ('Basket', 'ETF'))
    windows = {}
    for length in LENGTHS:
        rows = []
        for i in range(253, stop, length):
            row = {m: market.run(m, i, i+length, setting)[0] for m in METHODS}
            rows.append(dict(start=market.dates[i], end=market.dates[i+length-1], **row))
        counts = {}
        for name in ('Basket', 'ETF', 'Selection'):
            pairs = [compare(r['Protected'], r[name]) for r in rows]
            wins = sum(x for x, y in pairs)
            both = sum(x and y for x, y in pairs)
            counts[name] = dict(wins=wins, lower=sum(y for x, y in pairs), both=both)
            if name != 'Selection':
                passed &= wins >= .6*len(rows) and both >= .5*len(rows)
        passed &= not any(r['Protected']['over_cap'] for r in rows)
        windows[str(length)] = dict(counts=counts, rows=rows)
    return dict(setting=list(setting), full=full, windows=windows, curves=curves, passed=passed)
