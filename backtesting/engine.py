"""Long-only, one-symbol daily simulation. Decisions at close; fills next open.
Stop/target same-bar ambiguity resolved stop-first. No forced terminal exit.
"""
import pandas as pd
from strategies.indicators import enrich
from strategies.signals import evaluate, exit_signal
from risk.manager import plan

def simulate(frame, cfg, strategy='Trend pullback', start_after=None):
    x = enrich(frame)
    if start_after is not None:
        x = x.loc[x.index > pd.Timestamp(start_after)]
    return simulate_window(x, cfg, strategy)


def simulate_window(x, cfg, strategy):
    """Start flat on an already warmed-up, strictly bounded indicator window."""
    cash = cfg.capital
    position = None
    pending = None
    trades, curve = [], []
    peak = cash
    halted = False
    fees = cfg.fee_bps/10000
    slip = cfg.slippage_bps/10000
    def close_position(date, price, reason):
        nonlocal cash,position
        fill = price*(1-slip)
        qty = position['qty']
        exit_fee = fill*qty*fees
        cash += fill*qty-exit_fee
        trades.append(dict(entry_date=position['date'],exit_date=str(date.date()),qty=qty,entry=position['entry'],exit=fill,reason=reason,pnl=(fill-position['entry'])*qty-position['entry_fee']-exit_fee))
        position=None
    for date,row in x.iterrows():
        if position and pending and pending['type']=='exit':
            close_position(date,float(row.Open),pending['reason'])
        elif not position and pending and pending['type']=='entry' and not halted:
            proposal = plan(cash,float(row.Open)*(1+slip),pending['atr'],cfg)
            if proposal:
                position = dict(proposal,date=str(date.date()))
                cash -= position['entry']*position['qty']+position['entry_fee']
        pending = None
        if position:
            stop,target = position['stop'],position['target']
            if row.Open <= stop: close_position(date,float(row.Open),'gap stop')
            elif row.Open >= target: close_position(date,float(row.Open),'gap target')
            elif row.Low <= stop: close_position(date,stop,'stop (priority if both touched)')
            elif row.High >= target: close_position(date,target,'target')
        equity = cash + (position['qty']*float(row.Close) if position else 0)
        peak = max(peak,equity)
        drawdown = 1-equity/peak
        if drawdown >= cfg.max_drawdown: halted=True
        if position and (halted or exit_signal(row,strategy)):
            pending={'type':'exit','reason':'drawdown halt' if halted else 'trend exit'}
        elif not position and not halted and evaluate(row,strategy)['signal']=='LONG CANDIDATE':
            pending={'type':'entry','atr':float(row.ATR)}
        curve.append({'date':date,'equity':equity,'drawdown':drawdown})
    equity_frame = pd.DataFrame(curve,columns=['date','equity','drawdown']).set_index('date')
    last_equity = float(equity_frame.equity.iloc[-1]) if len(equity_frame) else cfg.capital
    winners = sum(t['pnl']>0 for t in trades)
    return {'equity':equity_frame,'trades':trades,'cash':cash,'position':position,'pending':pending,'halted':halted,
            'metrics':{'final_equity':last_equity,'return_pct':100*(last_equity/cfg.capital-1),'max_drawdown_pct':100*float(equity_frame.drawdown.max()) if len(equity_frame) else 0,'closed_trades':len(trades),'win_rate_pct':100*winners/len(trades) if trades else None}}
