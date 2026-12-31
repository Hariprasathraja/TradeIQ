"""Forward-only adapter for the cross-sectional paper book."""
from copy import deepcopy
import math
import pandas as pd
from autonomous.engine import event
from backtesting.rotation import Costs, step
from data.market import behind, cutoff
from risk.manager import Settings
from strategies.rotation import Panel


def track_passive(s,panel,i,cfg,costs):
    """Buy equal amounts once, at the first observed post-start open. Never rebalance."""
    if len(s['curve'])==1:
        s['curve'][-1]['passive'] = cfg.capital
        return
    if 'reference' not in s:
        budget = cfg.capital/len(panel.symbols)
        shares, cash = {}, cfg.capital
        for sym,j in panel.col.items():
            cost = float(costs.buy(panel.open[i,j]))
            qty = int(budget/cost)
            if qty:
                shares[sym] = qty
                cash -= qty*cost
        s['reference'] = dict(cash=cash,shares=shares)
    ref = s['reference']
    s['curve'][-1]['passive'] = ref['cash'] + sum(
        qty*float(costs.sell(panel.close[i,panel.col[sym]]))-costs.sale
        for sym,qty in ref['shares'].items())


def advance_rotation(state, frames, now):
    if set(frames)!=set(state['config']['symbols']):
        raise ValueError('Incomplete portfolio. No change saved.')
    panel = Panel({s:f.loc[f.index < cutoff(now)] for s,f in frames.items()})
    latest = panel.dates[-1]
    if (now.date()-latest.date()).days>5:
        raise ValueError('Stale price history. No change saved.')
    s = deepcopy(state)
    cfg = Settings(**s['config']['risk'])
    first = len(panel.dates)-1
    if s['last_date']:
        anchor = pd.Timestamp(s['last_date'])
        if anchor not in panel.dates:
            raise ValueError('Previous portfolio date missing from history.')
        idx = panel.dates.get_loc(anchor)
        for name in panel.symbols:
            if not all(math.isclose(a,b,rel_tol=1e-5,abs_tol=.01)
                       for a,b in zip(panel.price_bar(idx,name),s['last_bars'][name],strict=True)):
                raise ValueError(f'{name} prices changed since the previous scan. Check revisions or corporate actions.')
        first = idx+1
        if first==len(panel.dates):
            return s
    # Observe after the close on the signal date. Never create late or catch-up entries.
    for i in range(first,len(panel.dates)):
        current = i==len(panel.dates)-1
        observe = current and latest.date()==now.date() and not behind(latest,now)
        costs = Costs.for_settings(cfg)
        step(s,panel,i,cfg,costs,observe=observe,show_scan=current)
        track_passive(s,panel,i,cfg,costs)
    s['last_bars'] = {k:panel.price_bar(-1,k) for k in panel.symbols}
    event(s,f'Processed {s["last_date"]} · {len(s["pending"])} pending paper entries',now.date())
    return s
