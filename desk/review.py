"""Research only. Compare the frozen desk with a single change to its cost gate."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from config import ROOT
from desk.engine import Limits, new, decide, process, summary
from desk.model import Panel, HORIZON, WARMUP
from desk.service import CACHE, load
from desk.holdout import INPUT, NAMES, REPORT
from desk.evaluation import RESULT

OUTPUT = ROOT/'reports/decision-review.json'


class TrendContext:
    """A read-only overlay. Original checks, rank, costs and sizing still apply."""
    def __init__(self, panel):
        self.panel = panel

    def __getattr__(self, name):
        return getattr(self.panel, name)

    def market_term(self, i):
        if i < WARMUP:
            raise ValueError('Insufficient history.')
        if self.regime(i) != 'Trend':
            return 0.
        # Trailing daily equal-weight basket growth. Require both horizons to agree.
        growth = np.log1p(self.daily[i-125:i+1].mean(axis=1))
        rate = min(growth.mean(), growth[-63:].mean())
        return float(np.expm1(HORIZON * max(0., rate)))

    def scan(self, i):
        extra = self.market_term(i)
        # Only the forecast used by the cost gate changes. Original relative
        # estimate remains available and must independently be positive.
        return [dict(r, relative=r['forecast'], forecast=r['forecast']+extra)
                for r in self.panel.scan(i)]


def trial(panel, start, end, multiple=1, variant=False):
    """Replay [start,end) starting flat with the previous close's decision."""
    if not WARMUP < start < end-1 < len(panel.dates):
        raise ValueError('Invalid research interval.')
    cfg = Limits()
    cost = cfg.costs(multiple)
    p = TrendContext(panel) if variant else panel
    book = new(cfg)
    counts = Counter(qualified=0, cost_reject=0, reserved=0, trend_days=0, trend_invested=0)
    for i in range(start, end):
        final = i == end-1
        if not book['halted'] and not final:
            rows = decide(p, i-1, book, cost, commit=True)
            for r in rows:
                if all(r['checks'].values()):
                    counts['qualified'] += 1
                    # The cost hurdle is last in the desk's ordered checks.
                    if r['reason'].startswith('Estimated relative return '):
                        counts['cost_reject'] += 1
            counts['reserved'] += len(book['pending'])
        process(p, i, book, cost, final=final)
        if not final and p.regime(i-1)=='Trend':
            counts['trend_days'] += 1
            counts['trend_invested'] += int(book['curve'][-1]['exposure']>0)

    result = summary(book)
    curve = book['curve']
    if book['holdings'] or book['pending']:
        raise ValueError('Unliquidated trial.')
    passive = np.array([cfg.capital]+[q['passive'] for q in curve])
    result.update(counts)
    result.update(exposure=100*float(np.mean([q['exposure'] for q in curve])),
                  gross_pnl=result['realized']+result['costs'],
                  passive_dd=100*float((1-passive/np.maximum.accumulate(passive)).max()),
                  exits=dict(Counter(t['reason'] for t in book['fills'] if t['action']=='Sell')),
                  skipped=len(book['events']))
    return result


def compare(panel, reference):
    if (reference['data_id']!=panel.data_id or reference['rules_id']!=panel.rules_id
            or reference['limits']!=asdict(Limits())):
        raise ValueError('Desk or market archive has changed. This study needs its original inputs.')
    end = len(panel.dates)
    windows = []
    for index in range(5):
        start = end-(5-index)*252
        stop = start+252
        current = trial(panel,start,stop)
        candidate = trial(panel,start,stop,variant=True)
        windows.append(dict(start=str(panel.dates[start].date()),end=str(panel.dates[stop-1].date()),
                            desk=current,trend=candidate))
    periods = []
    for saved in reference['runs']:
        n = saved['sessions']
        start = end-n
        original = windows[-1]['desk'] if n==252 else trial(panel,start,end)
        if any(original[k]!=v for k,v in saved['normal'].items()):
            raise ValueError('Original results could not be reproduced.')
        candidate = windows[-1]['trend'] if n==252 else trial(panel,start,end,variant=True)
        stress = trial(panel,start,end,2,True)
        if candidate['passive']!=original['passive'] or stress['passive']!=saved['stress']['passive']:
            raise ValueError('The two benchmarks diverged.')
        periods.append(dict(sessions=n,start=saved['start'],end=saved['end'],desk=original,trend=candidate,
                            no_gate=saved['baseline'],desk_stress=saved['stress'],trend_stress=stress))
    return dict(periods=periods,windows=windows,data_id=panel.data_id,rules_id=panel.rules_id)


def build():
    raw = pd.read_csv(INPUT,parse_dates=['Date']).set_index('Date')
    separate = Panel({s:g.drop(columns='Symbol') for s,g in raw.groupby('Symbol')},NAMES)
    main = load(CACHE/'initial.csv.gz')
    groups = {label:compare(panel,json.loads(ref.read_text(encoding='utf8')))
              for label,panel,ref in [('Original 32',main,RESULT),('Separate 32',separate,REPORT)]}
    return dict(groups=groups,limits=asdict(Limits()),experiment=sha256(Path(__file__).read_bytes()).hexdigest(),
                scope='Historical diagnostic on reused stocks and dates. Research only.')


if __name__=='__main__':
    data = build()
    for name, group in data['groups'].items():
        print(name)
        for x in group['periods']:
            print(x['sessions'], {k:round(x['trend'][k],3) for k in ['net','exposure','drawdown','closed','passive']},
                  'stress',round(x['trend_stress']['net'],3))
    temp = OUTPUT.with_suffix('.tmp')
    temp.write_text(json.dumps(data,allow_nan=False,indent=2),encoding='utf8')
    temp.replace(OUTPUT)
