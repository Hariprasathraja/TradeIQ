"""V6.5 equal-weight baseline and a prequential stock ranking experiment."""
import numpy as np
import pandas as pd
from desk.v64 import Trial, core, score, outcome, CAPITAL, LENGTHS, LABELS as PREV
from desk.v56 import SETTINGS

LABELS = {**PREV, 'Equal':'V6.5 equal weight','Ridge':'Ridge selection'}
CONTROLS = ('ETF','GoldMix','Basket','Blend','Matched')
REQUIRED = {'Equal':CONTROLS, 'Ridge':(*CONTROLS,'Equal','V64')}


def ranks(x):
    a = pd.DataFrame(x).rank(axis=0).to_numpy()
    return (a-a.mean(axis=0))/np.maximum(a.std(axis=0),1e-8)


def features(p):
    # Cross-sectional normalization uses only the ten names at this close.
    p = p[-127:]
    daily = p[-63:]/p[-64:-1]-1
    return ranks(np.column_stack((p[-1]/p[-22],p[-1]/p[-64],p[-22]/p[0],
        daily.std(axis=0),np.sqrt(np.mean(np.minimum(daily,0)**2,axis=0)),
        np.max(1-p/np.maximum.accumulate(p,axis=0),axis=0))))


def predict(history):
    p = np.asarray(history,float)
    if p.ndim!=2 or p.shape[1]!=10 or len(p)<253 or not np.isfinite(p).all() or p.min()<=0:
        raise ValueError('Expected completed positive closes for ten stocks.')
    # Nonoverlapping 21-session labels. The last label ends at the signal close.
    x,y = [],[]
    for end in range(len(p)-1,146,-21):
        x.append(features(p[:end-20]))
        y.append(ranks(p[end]/p[end-21]).ravel())
    design = np.vstack(x)
    coefs = np.linalg.solve(design.T@design+10*np.eye(design.shape[1]),design.T@np.concatenate(y))
    return features(p)@coefs,len(y)


def compare(rows,model,benchmark):
    pairs = [(r[model],r[benchmark]) for r in rows]
    wins = [outcome(a,b) for a,b in pairs]
    invalid = sum(not a['feasible'] or not b['feasible'] for a,b in pairs)
    higher = sum(a for a,b in wins)
    joint = sum(a and b for a,b in wins)
    return dict(total=len(rows),invalid=invalid,higher=higher,lower=sum(b for a,b in wins),
                both=joint,passed=bool(rows) and not invalid and 5*higher>=3*len(rows) and 2*joint>=len(rows))


class Experiment:
    def __init__(self,t):
        from copy import copy
        self.trial = t
        self.ridge = copy(t)
        self.ridge.scores = {}
        self.training = {}
        for i in t.scores:
            self.ridge.scores[i],self.training[i] = predict(t.m.price['Close'][:i,1:])

    def run(self,start,stop,setting):
        full,curves,_ = self.trial.run(start,stop,setting)
        selected = self.ridge.selected(start,stop,setting,True)
        parts = [core(self.trial.pair,start,stop,setting),selected]
        r,nav = score(parts)
        r['traded'] = float(sum(b.gross for b in parts))
        r['initial_stock_count'] = int(np.count_nonzero(selected.reviews[0]['shares']))
        full['Ridge'] = r
        if r['feasible'] and start==253 and stop==len(self.trial.m.dates):
            curves['Ridge'] = (nav/CAPITAL-1).round(8).tolist()
        keep = ('Equal','Ridge','V64',*CONTROLS)
        return {k:full[k] for k in keep},{k:curves[k] for k in keep if k in curves},selected.reviews

    def evaluate(self,setting):
        dates = self.trial.m.dates
        end = len(dates)
        if end<=253 or (end-253)%252:
            raise ValueError('Require whole years.')
        full,curves,reviews = self.run(253,end,setting)
        for r in reviews:
            r.update(signal=dates[r['day']-1],first_fill_day=dates[r['day']],
                     training_blocks=self.training[r['day']],scores=self.ridge.scores[r['day']].tolist())
        windows = {}
        for size in LENGTHS:
            rows = [dict(start=dates[i],end=dates[i+size-1],**self.run(i,i+size,setting)[0])
                    for i in range(253,end,size)]
            counts = {k:{b:compare(rows,k,b) for b in bs} for k,bs in REQUIRED.items()}
            windows[str(size)] = dict(rows=rows,counts=counts)
        checks = {}
        for k,bs in REQUIRED.items():
            checks[k] = {b:all(outcome(full[k],full[b])) and all(
                w['counts'][k][b]['passed'] for w in windows.values()) for b in bs}
        passed = {k:bool(full[k]['feasible'] and full[k]['net']>0 and all(v.values())) for k,v in checks.items()}
        return dict(setting=list(setting),full=full,curves=curves,reviews=reviews,windows=windows,
                    checks=checks,passed=passed)
