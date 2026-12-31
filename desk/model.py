"""Walk-forward stock scoring and breadth regime using completed bars only."""
from hashlib import sha256
from pathlib import Path
import numpy as np
import pandas as pd

from intelligence.hybrid import BASKETS
from strategies.indicators import enrich

UNIVERSE = {**BASKETS['A'], **BASKETS['B']}
HORIZON = 10
WARMUP = 510


def rules_id(universe=UNIVERSE):
    root = Path(__file__).resolve().parents[1]
    digest = sha256(repr(universe).encode())
    for source in ['desk/model.py','desk/engine.py','desk/service.py','risk/charges.py','strategies/indicators.py']:
        digest.update((root/source).read_text(encoding='utf8').encode())
    return digest.hexdigest()


def zscore(x):
    return np.clip((x-x.mean(axis=1,keepdims=True))/x.std(axis=1,keepdims=True).clip(1e-7),-3,3)


class Panel:
    def __init__(self,frames,universe=UNIVERSE):
        if set(frames)!=set(universe) or len(universe)!=32:
            raise ValueError('Missing a required symbol. The previous snapshot is unchanged.')
        self.sectors = dict(universe)
        self.names = list(universe)
        dates = pd.DatetimeIndex(sorted(set.intersection(*(set(f.index) for f in frames.values()))))
        if len(dates)<WARMUP+2 or any(f.index.has_duplicates or f.index.max()!=dates[-1] for f in frames.values()):
            raise ValueError('Insufficient aligned history or different last sessions.')
        if any(not f.tail(21).index.equals(dates[-21:]) for f in frames.values()):
            raise ValueError('Missing recent trading session. Decisions paused.')
        self.dates = dates
        self.skipped = len(set.union(*(set(f.index) for f in frames.values())))-len(dates)
        if self.skipped>len(dates)*.03:
            raise ValueError('Too many gaps in the price histories.')
        bars = {s:frames[s].loc[dates] for s in self.names}
        def mat(field):
            return pd.DataFrame({s:f[field].astype(float) for s,f in bars.items()},index=dates)
        c,o,h,l,v = [mat(k) for k in ('Close','Open','High','Low','Volume')]
        if (not np.isfinite(np.stack([c,o,h,l,v])).all() or (l<=0).any().any() or
            (h<np.maximum(o,c)).any().any() or (l>np.minimum(o,c)).any().any() or (v<0).any().any()):
            raise ValueError('Invalid OHLCV values.')
        self.o,self.h,self.l,self.c,self.v = [x.to_numpy() for x in (o,h,l,c,v)]
        digest = sha256(dates.to_numpy('datetime64[ns]').tobytes())
        for matrix in (self.o,self.h,self.l,self.c,self.v):
            digest.update(matrix.tobytes())
        self.data_id = digest.hexdigest()
        self.rules_id = rules_id(self.sectors)
        self.atr = np.column_stack([enrich(bars[s]).ATR for s in self.names])
        self.liquidity = (c*v).rolling(20).median().to_numpy()
        ret = c.pct_change(fill_method=None)
        self.daily = ret.to_numpy()
        index = (1+ret.mean(axis=1).fillna(0)).cumprod()
        self.dd = (1-index/index.rolling(126).max()).to_numpy()
        self.ma = c.rolling(200).mean().to_numpy()
        self.breadth = (c.to_numpy()>self.ma).mean(axis=1)
        self.ema = c.ewm(span=20,adjust=False).mean().to_numpy()
        downside = ret.clip(upper=0).pow(2).rolling(63).mean().pow(.5)
        features = [c.shift(5)/c.shift(126)-1,c/c.shift(21)-1,c/c.shift(5)-1,
                    downside,ret.rolling(63).std(),c/c.rolling(126).max()-1,
                    c/c.rolling(200).mean()-1,v/v.rolling(20).mean().clip(lower=1)]
        self.x = zscore(np.stack(features,axis=2))
        self.cache = {}

    def regime(self,i):
        if self.dd[i]>=.12 or self.breadth[i]<.375:
            return 'Risk off'
        return 'Trend' if self.breadth[i]>=.625 and self.dd[i]<.07 else 'Defensive'

    def scores(self,i):
        if i < WARMUP or i>=len(self.dates):
            raise ValueError('Insufficient training history.')
        if i in self.cache:
            return self.cache[i]
        # Train on non-overlapping ten-session open-to-close returns. The latest
        # target ends strictly before the decision bar. Model relative returns.
        t = np.arange(i-HORIZON-1,max(199,i-760),-HORIZON)
        x = self.x[t].reshape(-1,self.x.shape[-1])
        raw = np.clip(self.c[t+HORIZON]/self.o[t+1]-1,-.25,.25)
        y = (raw-raw.mean(axis=1,keepdims=True)).ravel()
        w = np.ones(len(x))
        for _ in range(3):
            xt = x.T*w
            beta = np.linalg.solve(xt@x+.25*w.sum()*np.eye(x.shape[1]),xt@y)
            e = abs(y-x@beta)
            w = np.minimum(1.,max(.005,2*np.median(e))/np.maximum(e,1e-9))
        estimate = self.x[i]@beta
        ridge = zscore(estimate[None,:])[0]
        f = self.x[i]
        stable = -.6*f[:,3]-.2*f[:,4]+.2*f[:,0]
        mix = .35 if self.regime(i)=='Trend' else .7
        scores = (1-mix)*ridge + mix*stable
        if not np.isfinite(scores).all():
            raise ValueError('Non-finite feature. Decisions paused.')
        self.cache[i] = (estimate,scores,len(t),int(t[0]+HORIZON))
        return self.cache[i]

    def scan(self,i):
        estimate,scores,cohorts,through = self.scores(i)
        regime = self.regime(i)
        rows = []
        for rank,j in enumerate(np.argsort(-scores,kind='stable'),1):
            sym = self.names[j]
            price,atr = float(self.c[i,j]),float(self.atr[i,j])
            above = price/self.ma[i,j]-1
            liquid = self.liquidity[i,j]>=1e7 and self.v[i,j]>0
            checks = {
                'Market permits entries': regime!='Risk off',
                'Price above 200-day average': above>0,
                'Positive estimated relative return': estimate[j]>0,
                'Top eight by combined rank': rank<=8,
                'ATR between 0.4% and 5%': .004<=atr/price<=.05,
                'Median daily value at least ₹1 crore': liquid,
                'Within two ATR of the 20-day EMA': abs(price-self.ema[i,j])<=2*atr,
            }
            failed = [k for k,v in checks.items() if not v]
            status = 'Avoid' if (regime=='Risk off' or above<=0 or not liquid) else 'Wait' if failed else 'Eligible'
            rows.append(dict(symbol=sym,sector=self.sectors[sym],rank=rank,price=price,atr=atr,
                             score=float(scores[j]),forecast=float(estimate[j]),above=float(above),
                             change=float(self.daily[i,j]),status=status,checks={k:bool(v) for k,v in checks.items()},
                             reason=' · '.join(failed) or 'All technical and model checks passed',
                             cohorts=cohorts,through=str(self.dates[through].date())))
        return rows
