"""Fixed, cross-sectional daily strategies. No fitted thresholds or forward labels."""
import numpy as np
import pandas as pd

MOMENTUM = 'Momentum rotation'
DEFENSIVE = 'Defensive trend'
ROTATIONS = (MOMENTUM, DEFENSIVE)
WARMUP = 252
SLOTS = 4
COOLDOWN = 20
RISK_LIMIT = .02
CORRELATION_LIMIT = .80
MIN_TURNOVER = 10_000_000


class Panel:
    """Strictly aligned OHLCV matrices. No forward filling or silent universe changes."""

    def __init__(self, frames):
        self.symbols = sorted(frames)
        if len(self.symbols) < SLOTS + 1:
            raise ValueError('Portfolio strategies need at least five stocks for ranking.')
        self.dates = frames[self.symbols[0]].index
        if len(self.dates) <= WARMUP or not self.dates.is_unique or not self.dates.is_monotonic_increasing:
            raise ValueError('Need at least 253 unique, increasing daily sessions.')
        self.col = {s:j for j,s in enumerate(self.symbols)}
        for name, f in frames.items():
            if not self.dates.equals(f.index):
                raise ValueError(f'{name} has a different trading calendar. Check the history before ranking.')
            values = f[['Open','High','Low','Close','Volume']].to_numpy(dtype=float)
            o,h,l,c,v = values.T
            if (not np.isfinite(values).all() or (l <= 0).any() or (v < 0).any()
                    or (h < np.maximum(o,c)).any() or (l > np.minimum(o,c)).any()):
                raise ValueError(f'{name} has invalid prices or volume.')

        def matrix(field):
            return pd.DataFrame({k:frames[k][field] for k in self.symbols},dtype=float)

        op,hi,lo,c,volume = map(matrix, ('Open','High','Low','Close','Volume'))
        self.open, self.high, self.low, self.close, self.volume = (
            m.to_numpy() for m in (op,hi,lo,c,volume))
        prev = c.shift()
        tr = np.maximum(hi.to_numpy(),prev.fillna(c).to_numpy()) - np.minimum(lo.to_numpy(),prev.fillna(c).to_numpy())
        self.atr = pd.DataFrame(tr).rolling(20).mean().to_numpy()
        self.turnover = (c*volume).rolling(20).median().to_numpy()
        self.above = (c > c.rolling(200).mean()).to_numpy()
        self.breadth = self.above.mean(axis=1)
        below = c < c.rolling(100).mean()
        self.broken = (below & below.shift(1,fill_value=False)).to_numpy()
        self.r6 = c.pct_change(126,fill_method=None).to_numpy()
        self.r12 = c.pct_change(252,fill_method=None).to_numpy()
        returns = c.pct_change(fill_method=None)
        self.daily = returns.to_numpy()
        self.vol = (returns.rolling(63).std()*np.sqrt(252)).to_numpy()
        annual = (returns.rolling(252).std()*np.sqrt(252)).replace(0,np.nan).to_numpy()
        self.strength = (.5*self.r6 + .5*self.r12) / annual
        weeks = self.dates.to_period('W-FRI')
        self.review = np.r_[False, weeks[1:] != weeks[:-1]]

    def price_bar(self, i, symbol):
        j = self.col[symbol]
        return [float(a[i,j]) for a in (self.open,self.high,self.low,self.close,self.volume)]

    def correlation(self, i, name, other):
        a = self.daily[i-62:i+1,self.col[name]]
        b = self.daily[i-62:i+1,self.col[other]]
        if a.std()==0 or b.std()==0:
            return 1.
        return float(np.corrcoef(a,b)[0,1])

    def ranking(self, i, strategy):
        if i < WARMUP or strategy not in ROTATIONS:
            raise ValueError('Unknown rotation strategy or insufficient history.')
        momentum = strategy == MOMENTUM
        score = self.strength[i] if momentum else -self.vol[i]
        # Rank all stocks before entry filters so a weak universe can stay in cash.
        order = sorted(range(len(self.symbols)),key=lambda j: -score[j] if np.isfinite(score[j]) else np.inf)
        ranked = []
        for rank,j in enumerate(order,1):
            checks = {
                'Above 200-day average': bool(self.above[i,j]),
                'Positive six-month return': bool(self.r6[i,j]>0),
                'Trend intact': not self.broken[i,j],
                'Daily turnover and trading volume': bool(self.turnover[i,j]>=MIN_TURNOVER and self.volume[i,j]>0),
                'Valid volatility': bool(np.isfinite(score[j]) and self.vol[i,j]>0 and self.atr[i,j]>0),
                'At least half above 200-day average': bool(self.breadth[i]>=.5),
            }
            if momentum:
                checks['Positive twelve-month return'] = bool(self.r12[i,j]>0)
            ranked.append(dict(symbol=self.symbols[j],rank=rank,checks=checks,close=float(self.close[i,j]),
                               atr=float(self.atr[i,j]),as_of=str(self.dates[i].date()),
                               return6=float(self.r6[i,j]),return12=float(self.r12[i,j]),
                               volatility=float(self.vol[i,j]),score=round(100*sum(checks.values())/len(checks))))
        return ranked


def shortlist(panel, i, strategy, slots, positions, cooldown):
    """Use only data available at close i. Existing holdings occupy slots until actually sold."""
    rows = panel.ranking(i,strategy)
    reserved = list(positions)
    for row in rows:
        name = row['symbol']
        reasons = [key for key,passed in row['checks'].items() if not passed]
        if row['rank'] > slots:
            reasons.append('Outside entry ranks')
        if name in cooldown and i - panel.dates.searchsorted(pd.Timestamp(cooldown[name])) < COOLDOWN:
            reasons.append('20-session cooldown')
        if name in positions:
            reasons = [positions[name].get('exit_next','Position already open')]
            status = 'EXIT PENDING' if 'exit_next' in positions[name] else 'HELD'
        else:
            if not reasons and len(reserved)>=slots:
                reasons.append('All slots occupied')
            if not reasons:
                for other in reserved:
                    corr = panel.correlation(i,name,other)
                    if not np.isfinite(corr) or corr > CORRELATION_LIMIT:
                        reasons.append(f'High correlation with {other}')
                        break
            if reasons:
                status = 'WAIT'
            else:
                reserved.append(name)
                status = 'PAPER SETUP' if panel.review[i] else 'WATCH'
        row.update(signal=status,bear_case=reasons)
    return rows
