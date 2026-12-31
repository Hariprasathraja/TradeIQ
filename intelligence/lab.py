"""Chronological, isolated single-symbol experiments; no current fundamentals in historical tests."""
import math
from dataclasses import replace
import numpy as np
import pandas as pd
from strategies.signals import ACTIVE_SINGLE
from strategies.indicators import enrich
from backtesting.engine import simulate_window


def regime(row):
    if not all(math.isfinite(float(row.get(k,float('nan')))) for k in ('Close','EMA20','EMA50','ATR')): return 'Unknown'
    if row.Close<=0: return 'Unknown'
    if row.ATR/row.Close>.04: return 'High volatility'
    if row.Close>row.EMA20>row.EMA50: return 'Bullish'
    if row.Close<row.EMA20<row.EMA50: return 'Bearish'
    return 'Sideways'


def buy_hold(frame, cfg):
    fee=cfg.fee_bps/10000; slip=cfg.slippage_bps/10000
    entry=float(frame.Open.iloc[0])*(1+slip)*(1+fee)
    final=float(frame.Close.iloc[-1])*(1-slip)*(1-fee)
    qty=int(cfg.capital/entry)
    return 100*qty*(final-entry)/cfg.capital


def metrics(result,frame,start,end,cfg):
    m=dict(result['metrics']); pnl=[t['pnl'] for t in result['trades']]
    gains=sum(v for v in pnl if v>0); losses=-sum(v for v in pnl if v<0)
    m['profit_factor']=gains/losses if losses else None
    m['expectancy']=sum(pnl)/len(pnl) if pnl else None
    eq=result['equity'].equity
    daily=pd.concat([pd.Series([cfg.capital]),eq.reset_index(drop=True)],ignore_index=True).pct_change().dropna()
    sd=daily.std(); m['sharpe_zero_rf']=float(daily.mean()/sd*np.sqrt(252)) if len(daily)>1 and sd>0 else None
    m['buy_hold_pct']=buy_hold(frame.iloc[start:end],cfg)
    m['open_position']=bool(result['position']); return m


def window(frame,cfg,strategy,start,end):
    if not 50<=start<end<=len(frame): raise ValueError('Invalid window')
    result=simulate_window(enrich(frame.iloc[:end]).iloc[start:end],cfg,strategy)
    return metrics(result,frame,start,end,cfg)


def eligible(m,min_trades=3):
    return (m['closed_trades']>=min_trades and m['return_pct']>0 and m['profit_factor'] is not None and m['profit_factor']>1 and not m['open_position'])


def robust_score(base, stressed, min_trades):
    """Reject fragile training winners. Drawdown and thin samples reduce ranking."""
    if not eligible(base, min_trades) or not eligible(stressed, min_trades):
        return None
    lower = min(base['return_pct'], stressed['return_pct'])
    worst = max(base['max_drawdown_pct'], stressed['max_drawdown_pct'])
    trades = min(base['closed_trades'], stressed['closed_trades'])
    return (lower - .5*worst) * trades/(trades+min_trades)


def stressed_costs(cfg):
    # Settings cap each input at 100 bps. Report the actual stress assumptions.
    return replace(cfg, fee_bps=min(100,cfg.fee_bps*2),slippage_bps=min(100,cfg.slippage_bps*2))


def experiment(frame,cfg,train=252,test=126, min_trades=3,optimize=False):
    if train<100 or test<40 or len(frame)<60+train+2*test: raise ValueError('Need at least 60 warmup + training + two full test windows; select 5y or smaller windows.')
    variants=[(s,cfg) for s in ACTIVE_SINGLE]
    if optimize: variants += [(s,replace(cfg,stop_atr=1.5,reward_risk=2.5)) for s in ACTIVE_SINGLE if (cfg.stop_atr,cfg.reward_risk)!=(1.5,2.5)]
    # Reserve final complete test window; anchor folds at end. Training windows never include test data.
    starts=list(range(len(frame)-test,60+train-1,-test))[::-1]
    # All indicators are causal. Share warmup work, never order state, between folds.
    x = enrich(frame)
    def score(strategy, settings, lo, hi):
        result = simulate_window(x.iloc[lo:hi], settings, strategy)
        return metrics(result, frame, lo, hi, settings)

    folds=[]; selected=[]
    for start in starts:
        end=start+test
        scored=[]
        candidates=[]
        for strategy,settings in variants:
            m=score(strategy,settings,start-train,start)
            scored.append((strategy,settings,m))
            if eligible(m,min_trades):
                stress=score(strategy,stressed_costs(settings),start-train,start)
                rank=robust_score(m,stress,min_trades)
                if rank is not None and rank>0:
                    candidates.append((rank,strategy,settings,m,stress))
        best=max(candidates,key=lambda q:q[0],default=None)
        # Evaluate only the preselected variant on each unseen fold, including final holdout.
        if best:
            rank,strategy,settings,training,stress=best
            m=score(strategy,settings,start,end)
            selected_stress=score(strategy,stressed_costs(settings),start,end)
            selected.append(dict(start=str(frame.index[start].date()),end=str(frame.index[end-1].date()),
                                 strategy=strategy,stop_atr=settings.stop_atr,reward_risk=settings.reward_risk,
                                 train_return_pct=training['return_pct'],train_stress_pct=stress['return_pct'],
                                 train_score=rank,stress_pct=selected_stress['return_pct'],
                                 stress_open=selected_stress['open_position'],**m))
        else:
            selected.append(dict(start=str(frame.index[start].date()),end=str(frame.index[end-1].date()),strategy='CASH',return_pct=0.,closed_trades=0,profit_factor=None,max_drawdown_pct=0.,open_position=False,buy_hold_pct=buy_hold(frame.iloc[start:end],cfg),stress_pct=0.,stress_open=False))
        # Fixed-variant diagnostic only, not used to select within fold. Omit final fold diagnostics to preserve holdout.
        if start!=starts[-1]:
            for strategy,settings,_ in scored:
                folds.append(dict(start=str(frame.index[start].date()),end=str(frame.index[end-1].date()),strategy=strategy,stop_atr=settings.stop_atr,reward_risk=settings.reward_risk,**score(strategy,settings,start,end)))
    # Conservative research gate: previous selected folds, plus final untouched selected fold.
    prior=selected[:-1]; last=selected[-1]; active=[m for m in prior if m['strategy']!='CASH']
    criteria = {
        'Too few earlier active windows': len(active)>=2,
        'Too few earlier trades': sum(m['closed_trades'] for m in active)>=2*min_trades,
        'Earlier returns sum to zero or less': sum(m['return_pct'] for m in active)>0,
        'Earlier stressed returns sum to zero or less': sum(m['stress_pct'] for m in active)>0,
        'Cash selected for holdout': last['strategy']!='CASH',
    }
    if last['strategy']!='CASH':
        criteria.update({
            'Too few holdout trades': last['closed_trades']>=min_trades,
            'Nonpositive holdout return': last['return_pct']>0,
            'Holdout profit factor missing or ≤1': (last['profit_factor'] or 0)>1,
            'Holdout ended with an open position': not last['open_position'],
            'Holdout failed the cost stress test': last['stress_pct']>0 and not last['stress_open'],
        })
    failed = [name for name, ok in criteria.items() if not ok]
    return {'diagnostics':folds,'selected':selected,'holdout':last,'research_gate':not failed,
            'failed_checks':failed,'regime':regime(x.iloc[-1])}
