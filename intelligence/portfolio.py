"""Portfolio validation with separate cash accounts for continuous and block tests."""
import numpy as np

from backtesting.rotation import Costs, simulate_portfolio
from strategies.rotation import ROTATIONS, WARMUP

BLOCK = 504
BLOCKS = 4
MIN_BARS = WARMUP + BLOCK*BLOCKS


def passive(panel,cfg,costs,start,end,weight=1.):
    """Equal starting amounts, whole shares, flat cash, same simulated liquidation costs."""
    unit = costs.buy(panel.open[start])
    qty = np.floor(cfg.capital*weight/len(unit)/unit)
    cash = cfg.capital-float(np.dot(qty,unit))
    curve = panel.close[start:end] @ qty + cash
    curve[-1] = cash + np.dot(qty,costs.sell(panel.close[end-1])) - (qty>0).sum()*costs.sale
    return curve


def drawdown(curve,capital):
    values = np.r_[capital,curve]
    return 100*float((1-values/np.maximum.accumulate(values)).max())


def evaluate_period(panel,cfg,strategy,start,end,stress=False,detail=False):
    state = simulate_portfolio(panel,cfg,strategy,start,end,stress=stress)
    trades = state['trades']
    pnl = [t['pnl'] for t in trades]
    losses = -sum(min(0,p) for p in pnl)
    exposure = float(np.mean([p['exposure_pct'] for p in state['curve']]))
    # This ex-post cash-scaled comparison is diagnostic, not a selectable strategy.
    costs = Costs.for_settings(cfg,stress)
    benchmark = passive(panel,cfg,costs,start,end)
    matched = passive(panel,cfg,costs,start,end,weight=exposure/100)
    equity = np.array([v['equity'] for v in state['curve']])
    daily = np.diff(np.r_[cfg.capital,equity])/np.r_[cfg.capital,equity[:-1]]
    net = float(100*(equity[-1]/cfg.capital-1))
    days = (panel.dates[end-1]-panel.dates[start]).days
    annualized = float(100*((equity[-1]/cfg.capital)**(365.25/days)-1)) if days>0 and equity[-1]>0 else None
    summary = dict(
        start=str(panel.dates[start].date()),end=str(panel.dates[end-1].date()),sessions=end-start,
        net_pct=net,annualized_pct=annualized,exposure_pct=exposure,passive_pct=float(100*(benchmark[-1]/cfg.capital-1)),
        matched_pct=float(100*(matched[-1]/cfg.capital-1)),
        passive_dd_pct=drawdown(benchmark,cfg.capital),matched_dd_pct=drawdown(matched,cfg.capital),
        max_dd_pct=drawdown(equity,cfg.capital),trades=len(trades),costs=sum(t['costs'] for t in trades),
        win_pct=100*sum(v>0 for v in pnl)/len(pnl) if pnl else None,
        expectancy=sum(pnl)/len(pnl) if pnl else None,
        profit_factor=sum(max(0,p) for p in pnl)/losses if losses else None,
        sharpe=float(np.sqrt(252)*daily.mean()/daily.std(ddof=1)) if len(daily)>1 and daily.std()>0 else None,
        halted=state['halted'],terminal_exits=sum(t['reason']=='test end' for t in trades))
    if detail:
        summary['fills'] = trades
        summary['curve'] = [dict(date=p['date'],portfolio=p['equity'],passive=float(b),matched=float(m))
                            for p,b,m in zip(state['curve'],benchmark,matched)]
    return summary


def evidence_checks(full, windows):
    earlier, recent = windows[:-1], windows[-1]
    checks = {
        'Three earlier blocks with at least 30 closed trades combined':
            len(earlier)>=3 and sum(r['trades'] for r in earlier)>=30,
        'Majority of earlier blocks profitable': sum(r['net_pct']>0 for r in earlier)>len(earlier)/2,
        'Positive combined P&L in earlier equal-capital blocks': sum(r['net_pct'] for r in earlier)>0,
        'Continuous return above cash and exposure-matched basket':
            full['net_pct']>max(0,full['matched_pct']),
        'No drawdown halt in continuous or base block tests':
            not full['halted'] and not any(r['halted'] for r in windows),
        'At least 10 trades in latest block': recent['trades']>=10,
        'Latest profit factor above one with observed losses': (recent['profit_factor'] or 0)>1,
        'Latest return above cash and exposure-matched basket':
            recent['net_pct']>max(0,recent['matched_pct']),
        'Positive latest return at double costs without halt':
            recent['stress_pct']>0 and not recent['stress_halted'],
    }
    return {k:bool(v) for k,v in checks.items()}


def validate(panel,cfg,strategy,detail=False):
    n = len(panel.dates)
    if n<MIN_BARS or strategy not in ROTATIONS:
        raise ValueError(f'Use at least {MIN_BARS} matching daily bars to validate a portfolio.')
    start = n - BLOCK*BLOCKS
    full = evaluate_period(panel,cfg,strategy,start,n,detail=detail)
    stress = evaluate_period(panel,cfg,strategy,start,n,stress=True)
    windows = []
    for lo in range(start,n,BLOCK):
        row = evaluate_period(panel,cfg,strategy,lo,lo+BLOCK)
        high_cost = evaluate_period(panel,cfg,strategy,lo,lo+BLOCK,stress=True)
        row.update(stress_pct=high_cost['net_pct'],stress_halted=high_cost['halted'])
        windows.append(row)
    checks = evidence_checks(full,windows)
    return dict(strategy=strategy,continuous=full,stress=stress,blocks=windows,
                checks=checks,passed=all(checks.values()))
