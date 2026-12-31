"""Daily single-symbol testing and frozen paper replay."""
from dataclasses import asdict
import pandas as pd
import streamlit as st
from backtesting.engine import simulate
from dashboard.chart import candle
from dashboard.ui import stats, money, tone
from database.store import Journal
from intelligence.lab import metrics
from paper_trading.replay import Replay
from strategies.indicators import enrich


def show_result(result,frame,cfg):
    m = result['metrics']
    stats([('Final equity',money(m['final_equity']),f'Cash {money(result["cash"])}',''),
           ('Net return',f'{m["return_pct"]:+.2f}%','Marked at last close',tone(m['return_pct'])),
           ('Peak drawdown',f'{m["max_drawdown_pct"]:.2f}%','Close to close','down'),
           ('Closed trades',str(m['closed_trades']),f'{m["win_rate_pct"]:.1f}% wins' if m['closed_trades'] else 'No realized P&L','')])
    if result['halted']:
        st.warning('Drawdown limit reached. New simulated entries disabled for this run.')
    curve = result['equity']
    if not curve.empty:
        f = frame.loc[curve.index]
        fee, slip = cfg.fee_bps/10000, cfg.slippage_bps/10000
        entry = f.Open.iloc[0]*(1+slip)*(1+fee)
        qty = int(cfg.capital / entry)
        benchmark = cfg.capital + qty*(f.Close*(1-slip)*(1-fee)-entry)
        st.line_chart(pd.DataFrame({'Strategy':curve.equity,'Buy and hold':benchmark}),
                      color=['#39ddb0','#77a8ff'],height=245)
        st.caption(f'Buy and hold {100*(benchmark.iloc[-1]/cfg.capital-1):+.2f}% · Whole shares at first open, marked after exit costs. Strategy open positions exclude exit costs. Exposure differs.')
        if 'profit_factor' in m:
            a,b,c = st.columns(3)
            a.metric('Profit factor',f'{m["profit_factor"]:.2f}' if m['profit_factor'] is not None else '—')
            b.metric('Mean closed P&L',money(m['expectancy']) if m['expectancy'] is not None else '—')
            c.metric('Sharpe · 0% risk free',f'{m["sharpe_zero_rf"]:.2f}' if m['sharpe_zero_rf'] is not None else '—')
    if result['position'] or result['pending']:
        with st.expander('Open holding and pending instruction'):
            st.json({k:result[k] for k in ('position','pending')})
    if result['trades']:
        trades = pd.DataFrame(result['trades'])
        st.dataframe(trades,hide_index=True)
        st.download_button('Export closed trades',trades.to_csv(index=False),'trades.csv','text/csv')
    else:
        st.info('No closed trades in this sample.')


def backtest(frame,cfg,strategy,symbol,source,signature):
    st.caption('Daily signals at close. Orders fill next open with assumed slippage and fees. Stops take priority when both exits are touched. No leverage, taxes or portfolio correlation.')
    start = st.date_input('Start trading after this date',value=frame.index[min(59,len(frame)-2)].date(),
                          min_value=frame.index[49].date(),max_value=frame.index[-2].date())
    key = (signature,strategy,str(start),cfg)
    if st.button('Run backtest',type='primary'):
        result = simulate(frame,cfg,strategy,start_after=start)
        idx = int(frame.index.searchsorted(pd.Timestamp(start),side='right'))
        result['metrics'] = metrics(result,frame,idx,len(frame),cfg)
        st.session_state.backtest = (key,result)
        Journal().record('backtest',symbol,dict(source=source,strategy=strategy,settings=asdict(cfg),
                         start_after=str(start),end=str(frame.index[-1].date()),metrics=result['metrics'],
                         trades=result['trades']))
    saved = st.session_state.get('backtest')
    if saved and saved[0] == key:
        show_result(saved[1],frame,cfg)


def start_replay(frame,cfg,strategy,symbol,source):
    st.caption('Start with 60 candles of history and reveal later sessions at your own pace. The data and settings stay fixed until reset.')
    if len(frame)<=60:
        st.warning('Need more than 60 candles for replay.')
    elif st.button('Start replay',type='primary'):
        st.session_state.replay = Replay(frame,cfg,strategy)
        st.session_state.replay_label = dict(source=source,symbol=symbol,strategy=strategy,settings=asdict(cfg),end=str(frame.index[-1].date()))
        st.rerun()


def replay_panel():
    replay = st.session_state.replay
    label = st.session_state.replay_label
    st.caption(f'{label["symbol"]} · {label["strategy"]} · Frozen history and settings. Reloading the browser ends this session.')
    a,b,c = st.columns(3)
    steps = 1 if a.button('Next candle',disabled=replay.complete) else 0
    if b.button('Next 10 candles',disabled=replay.complete):
        steps = 10
    if c.button('Reset replay'):
        del st.session_state.replay
        st.rerun()
    result = replay.advance(steps) if steps else replay.result()
    st.progress(replay.cursor/len(replay.frame),text=f'{replay.visible.index[-1]:%d %b %Y} · {replay.cursor}/{len(replay.frame)} candles revealed')
    candle(enrich(replay.visible),span='6M',rsi=True)
    show_result(result,replay.visible,replay.cfg)
    if st.button('Save replay snapshot'):
        Journal().record('paper replay',label['symbol'],dict(session=label,cursor=replay.cursor,
                         as_of=str(replay.visible.index[-1].date()),metrics=result['metrics'],trades=result['trades'],
                         position=result['position'],pending=result['pending']))
        st.success('Snapshot saved in research history.')
