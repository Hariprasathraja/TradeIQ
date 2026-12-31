"""Separate sensitivity check. Keep the failed registered Axis data check intact."""
from types import SimpleNamespace
import json
import numpy as np
import pandas as pd

from desk import v92_study as s, v92_funds as funds

OUT = s.REPORTS / 'v92-axis-diagnostic.json'


def run():
    s.locked()
    report = json.loads(s.RESULT.read_bytes())
    manifest = json.loads(funds.MANIFEST.read_bytes())
    if report.get('unavailable') != 'Discontinuous external price series.':
        raise ValueError('Unexpected primary test status')
    base = s.old.s.f.market()
    dates = base.p.dates
    bars = []
    excluded = {}
    for symbol in s.FUNDS:
        f = s.FOLDER / (symbol+'.csv')
        if digest_mismatch(f,symbol,report,manifest):
            raise ValueError('Price file changed.')
        a = pd.read_csv(f,index_col=0,parse_dates=True)
        a = a[np.isfinite(a).all(axis=1) & (a > 0).all(axis=1)]
        before, after = a.Close.shift(), a.Close.shift(-1)
        isolate = ((a.Close/before-1).abs()>.25) & ((after/a.Close-1).abs()>.25) & ((after/before-1).abs()<.25)
        excluded[symbol] = list(a.index[isolate].strftime('%Y-%m-%d'))
        a = a[~isolate]
        if a.Close.pct_change().abs().max()>.25:
            raise ValueError('Unresolved anomaly')
        dates = dates.intersection(a.index)
        bars.append(a)
    expected = base.p.dates
    coverage = {str(y):float(sum(dates.year==y)/sum(expected.year==y)) for y in range(2020,2027)}
    if min(coverage.values()) < .97 or sum(dates.year<2020)<511 or dates[-1] != expected[-1]:
        raise ValueError('Insufficient history')
    a,b = (x.loc[dates] for x in bars)
    loc = expected.get_indexer(dates)
    gaps = (np.diff(loc)>1) | base.gaps[loc[:-1]]
    m = SimpleNamespace(p=SimpleNamespace(dates=dates,names=[]),gaps=gaps,
        op=a.Open.to_numpy(),close=a.Close.to_numpy(),liq=a.Volume.rolling(20).median().to_numpy(),
        gold_open=b.Open.to_numpy(),gold=b.Close.to_numpy(),gold_liq=b.Volume.rolling(20).median().to_numpy())
    result = dict(panels={}, passed=False, coverage=coverage, omitted=excluded,
        plan=s.digest(s.PLAN), original=s.digest(s.RESULT), code=s.digest(s.Path(__file__)),
        note='Exploratory only. A later bar identifies an isolated outlier. No prices filled. '
             'The removed observation and zero volume days are gaps. No change to the primary test.')
    s.evaluate(m,s.EXTERNAL,'Standard',result,{k:[] for k in s.FILES})
    s.once(OUT,s.encode(result))
    print('Diagnostic',s.digest(OUT),coverage,excluded)


def digest_mismatch(path,symbol,report,manifest):
    return not (s.digest(path)==report['external'][symbol]==manifest['instruments'][symbol]['sha'])


if __name__=='__main__':
    run()
