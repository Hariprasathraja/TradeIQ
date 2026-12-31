"""Follow-up only. The strict common-calendar stock holdout failed its warmup requirement."""
import json
import pandas as pd

from data.v4 import Market
from intelligence.cohort import sample
from intelligence.stock_holdout import PLAN, REPORT, STORE, SYMBOLS
from intelligence.v4_run import digest, save, check
from intelligence.v4_study import study

DIAGNOSTIC = REPORT/'stock-coverage.json'
FROZEN = REPORT/'stock-coverage-plan.json'


def diagnostic():
    check()
    plan = json.loads(PLAN.read_text(encoding='utf8'))
    if (plan['selection']!=digest(PLAN.parents[1]/'intelligence/cohort.py')
            or plan['runner']!=digest(PLAN.parents[1]/'intelligence/stock_holdout.py')):
        raise ValueError('Cohort changed.')
    _, members = sample()
    members.index = pd.to_datetime(members.index)
    sectors = {row['symbol']:row['industry'] for row in plan['sample']}
    files = {s:STORE/f'holdout-{s}.csv' for s in sectors}
    lock = dict(strict_plan=digest(PLAN), code=digest(__file__), prices={s:digest(p) for s,p in files.items()},
                status='Diagnostic only. Common-calendar warmup failed. Discard each stale prefix through the last zero-volume pre-test day excluding shared closures.')
    if not FROZEN.exists():
        save(FROZEN,lock)
    if lock!=json.loads(FROZEN.read_text(encoding='utf8')):
        raise ValueError('Diagnostic inputs changed.')
    raw = pd.concat({s:pd.read_csv(f,index_col='Date',parse_dates=True) for s,f in files.items()},axis=1)
    traded = raw.xs('Volume',axis=1,level=1).gt(0)
    first = pd.Timestamp('2018-01-01')
    keep = traded.any(axis=1) & ((raw.index<first) | traded.all(axis=1))
    valid = traded.loc[keep]
    eligible = pd.DataFrame({s+'.NS':members.map(lambda batch: k in batch) for k,s in SYMBOLS.items()})
    eligible = eligible[list(sectors)].reindex(valid.index,method='ffill',tolerance=pd.Timedelta(days=45))
    if eligible.isna().any().any():
        raise ValueError('Membership unavailable.')
    late = {}
    for s in sectors:
        bad = valid.index[~valid[s]]
        if len(bad):
            valid.loc[:bad.max(),s] = False
            late[s] = str(valid.index[valid[s]][0].date())
    def prices(field):
        return raw.xs(field,axis=1,level=1).loc[keep].where(valid)
    market = Market(prices('Open'),prices('Close'),sectors,eligible & valid,skipped=int((~keep).sum()))
    strict = int(traded.loc[traded.index<first].all(axis=1).sum())
    changes = int(eligible.loc[first:].astype(int).diff().abs().sum().sum())
    data = dict(official_pass=False, strict_prior_days=strict,late_start=late,membership_changes=changes,
                results=study(market,2018))
    if not DIAGNOSTIC.exists():
        save(DIAGNOSTIC,data)
    if json.loads(DIAGNOSTIC.read_text(encoding='utf8'))!=data:
        raise ValueError('Diagnostic output changed.')
    print('Common warmup',strict,'Late starts',late,'membership changes',changes)
    for s,m in data['results']['blocks'][0]['metrics'].items():
        print(s,round(m['net'],2),round(m['stress'],2),round(m['drawdown'],2),data['results']['decisions'].get(s,{}).get('wins'))


if __name__ == '__main__':
    diagnostic()
