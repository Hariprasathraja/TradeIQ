"""Offline, fixed-rule comparison. No live prices, paper posting or position updates."""
from pathlib import Path
from types import SimpleNamespace
import sys
import numpy as np
import pandas as pd

from desk import defense_plan as plan, v80, v81
from desk.defense_plan import WARM,LENGTH,TRIGGER,PAIRS,digest,load,encode,once,RESULT

CANDIDATE = '20% defense'
ORIGINAL, EQUITY, MIX, MATCH = v81.BOOKS
CONTROL = (EQUITY,MIX,MATCH)
BOOKS = (*v81.BOOKS,CANDIDATE)
BOTH = v81.MODES


def signals(close,trigger=TRIGGER):
    """Change only the entry drawdown in V8.1. Every signal is for a later fill."""
    x = close.to_numpy(float)
    if not np.isfinite(x).all() or (x<=0).any() or close.index.has_duplicates or not close.index.is_monotonic_increasing:
        raise ValueError('Ambiguous price series')
    peak = close.rolling(126).max().to_numpy()
    slow = close.rolling(200).mean().to_numpy()
    recovery = close.rolling(50).mean().to_numpy()
    flags = []
    active,resume = False,-100
    for i,p in enumerate(x):
        if i>=199:
            if active:
                if p>recovery[i] and p>x[i-21]:
                    active,resume = False,i
            elif (p<slow[i] and p<=(1-trigger)*peak[i] and p<x[i-21]
                  and (i-resume>=21 or p<=.78*peak[i])):
                active = True
        flags.append(active)
    return flags


def external(symbol,manifest):
    region,gold = PAIRS[symbol]
    data = {}
    for ticker in (symbol,gold):
        meta = manifest['files'][ticker]
        if 'error' in meta:
            raise ValueError(ticker+' unavailable')
        path = plan.path(ticker)
        if digest(path)!=meta['hash']:
            raise RuntimeError('Changed input: '+ticker)
        f = pd.read_csv(path,index_col='Date',parse_dates=['Date'])
        if (list(f.columns)!=plan.COLUMNS or f.index.has_duplicates or f.index.hasnans
            or not f.index.is_monotonic_increasing or f.index[0]<pd.Timestamp(plan.START)
            or f.index[-1]>=pd.Timestamp(plan.STOP)):
            raise ValueError('Ambiguous input: '+ticker)
        data[ticker] = f
    a,b = data.values()
    union = a.index.union(b.index)
    common = a.index.intersection(b.index)
    for f in data.values():
        common = common.intersection(f.index[(f>0).all(axis=1)&np.isfinite(f).all(axis=1)])
    omitted = union.difference(common)
    if not len(common) or len(omitted)>.02*len(union):
        raise ValueError(f'{len(omitted)} of {len(union)} missing or invalid')
    if ((common[0]-pd.Timestamp(plan.START)).days>12 or (pd.Timestamp(plan.STOP)-pd.Timedelta(days=1)-common[-1]).days>12
        or common.to_series().diff().max()>pd.Timedelta(days=12)
        or any((common.year==y).sum()<220 for y in range(2019,2026))):
        raise ValueError('Insufficient date coverage '+str(common[0].date())+' to '+str(common[-1].date()))
    for ticker,f in data.items():
        f = data[ticker] = f.loc[common]
        adj = f['Adj Close']
        if adj.pct_change().abs().max()>.30 or (f.Open*adj/f.Close/adj.shift()-1).abs().max()>.40:
            raise ValueError('Unverified price jump: '+ticker)
        v80.Previous(f,region)
    return data,omitted.strftime('%Y-%m-%d').tolist()


class Block(v80.Panel):
    """Use the same two-asset simulator with explicit 252-day bounds in either currency."""
    def __init__(self,data,region):
        self.assets = list(data)
        self.region,self.n = region,2
        self.markets = [v80.Previous(f,region) for f in data.values()]
        self.dates = self.markets[0].dates
        if len(self.markets)!=2 or self.markets[1].dates!=self.dates or len(self.dates)!=WARM+1+LENGTH:
            raise ValueError('Unmatched block')
        self.eq = SimpleNamespace(capital=self.markets[0].capital,
                                  bounds=lambda *_:(WARM+1,len(self.dates)))
        self.c,self.o,self.median = [np.column_stack([getattr(m,k) for m in self.markets]).tolist()
                                      for k in ('close','open','med')]
        close = pd.Series(self.markets[0].close)
        self.fast = self.original = v80.signals(close,slow=True)
        if self.original!=signals(close,.12):
            raise RuntimeError('Entry implementation diverged from V8.1')
        self.candidate = signals(close)

    def simulate(self,name,mode):
        self.slow = self.candidate if name==CANDIDATE else self.original
        return self.run(ORIGINAL if name==CANDIDATE else name,0,0,mode,True)


def metrics(run,capital,n):
    curve = run['curve'][:n]
    fills = [f for f in run['fills'] if f['day']<=curve[-1][0]]
    if any(f['signal']>=f['day'] for f in fills):
        raise RuntimeError('Non-causal execution.')
    return dict(net=curve[-1][1]/capital-1,dd=max(r[2] for r in curve),
                fees=sum(r['fees'] for r in fills),count=len(fills),
                valid=bool(run['valid']),
                defensive=sum(r[3]=='Protect' for r in curve))


def block(data,region):
    panel = Block(data,region)
    checks = {}
    for mode in v80.MODES:
        books = {b:panel.simulate(b,mode) for b in BOOKS}
        checks[mode] = {str(n):{b:metrics(r,panel.eq.capital,n) for b,r in books.items()}
                        for n in v81.CHECKS}
    return dict(start=panel.dates[WARM+1],end=panel.dates[-1],cases=checks)


def blocks(data,region,offset=0):
    end = len(next(iter(data.values())))-offset
    size = WARM+1+LENGTH
    return [block({s:f.iloc[i-size:i] for s,f in data.items()},region)
            for i in reversed(range(end,size-1,-LENGTH))]


def baseline_check(periods):
    ref = load(plan.history.FILE)['periods']
    if len(ref)!=len(periods):
        raise RuntimeError('Mismatched historical count')
    for old,new in zip(ref,periods):
        if old['start']!=new['start'] or old['end']!=new['end']:
            raise RuntimeError('Mismatched dates')
        for check in old['checks']:
            for mode,case in check['costs'].items():
                fresh = new['cases'][mode][str(check['session'])]
                for name,original in case['books'].items():
                    for k,value in original.items():
                        if abs(fresh[name][k]-value)>1e-9:
                            raise RuntimeError(f"Failed baseline {old['start']} {mode} {name} {k}")


def win(books,name,control):
    a,b = books[name],books[control]
    return a['valid'] and b['valid'] and a['net']>max(0,b['net']) and a['dd']<b['dd']


def summary(periods,modes=BOTH):
    result = {'total':len(periods),'valid':0}
    for name in (ORIGINAL,CANDIDATE,MATCH,MIX):
        result[name] = dict(profit=0,ahead=0,safer=0,joint=0,strict=0,all_checks=0,
                            cost=0.,trades=0,defensive=0,net=[],dd=[])
    for p in periods:
        runs = [p['cases'][mode] for mode in modes]
        ends = [r[str(LENGTH)] for r in runs]
        if not all(v['valid'] for x in ends for v in x.values()):
            continue
        result['valid'] += 1
        for name in (ORIGINAL,CANDIDATE,MATCH,MIX):
            z = result[name]
            z['profit'] += int(all(x[name]['net']>0 for x in ends))
            z['ahead'] += int(all(x[name]['net']>x[EQUITY]['net'] for x in ends))
            z['safer'] += int(all(x[name]['dd']<x[EQUITY]['dd'] for x in ends))
            z['joint'] += int(all(win(x,name,EQUITY) for x in ends))
            others = [b for b in CONTROL if b!=name]
            z['strict'] += int(all(win(x,name,b) for x in ends for b in others))
            z['all_checks'] += int(all(win(x,name,b) for run in runs for x in run.values() for b in others))
            first = ends[0][name]
            z['cost'] += first['fees']
            z['trades'] += first['count']
            z['defensive'] += first['defensive']
            for k in ('net','dd'):
                z[k].append(first[k])
    return result

def compute():
    plan.check()
    manifest = load(plan.MANIFEST)
    if manifest['plan']!=digest(plan.PLAN):
        raise ValueError('Inputs collected under a different plan.')
    archive,missing = plan.history.archive.prepare(v80.ARCHIVE)
    if missing:
        raise ValueError('Benchmark dates changed.')
    primary = blocks(archive,'IN')
    baseline_check(primary)
    data = dict(plan=digest(plan.PLAN),inputs=digest(plan.MANIFEST),engine=digest(Path(__file__)),
                primary=primary,offset=blocks(archive,'IN',126),external={})
    for s,(region,gold) in PAIRS.items():
        try:
            frames,omitted = external(s,manifest)
        except ValueError as exc:
            data['external'][s] = dict(error=str(exc))
            continue
        data['external'][s] = dict(region=region,gold=gold,omitted=omitted,
                                   periods=blocks(frames,region))
    return data


def show(data):
    def output(label,ps):
        rows = summary(ps)
        print(label,rows['valid'],'/',rows['total'],[(k,*[rows[k][i] for i in ('profit','ahead','safer','joint','strict','all_checks')]) for k in (ORIGINAL,CANDIDATE,MATCH,MIX)])
    output('Primary',data['primary'])
    output('Offset',data['offset'])
    for name,info in data['external'].items():
        if 'error' in info:
            print(name,info['error'])
        else:
            output(name,info['periods'])


if __name__=='__main__':
    report = compute()
    if sys.argv[1:] == ['save']:
        once(RESULT,encode(report))
    elif sys.argv[1:] == ['verify']:
        if report!=load(RESULT):
            raise ValueError('Analysis changed.')
    else:
        raise SystemExit('Use save or verify')
    print(digest(RESULT))
    show(report)
