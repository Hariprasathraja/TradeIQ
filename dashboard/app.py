"""Streamlit entry point for the local Indian equities workspace."""
import hashlib
import pandas as pd
import streamlit as st
from autonomous.page import page as portfolio
from dashboard.book import book
from dashboard.assistant import assistant
from dashboard.chart import five_minutes
from dashboard.overview import overview
from dashboard.research import planner, research
from dashboard.simulations import backtest, start_replay, replay_panel
from dashboard.ui import (
    AGENT, AI, ASSISTANT, BACKTEST, BOOK, CSV, DEMO, DESK, HOME, LAB, OVERVIEW, PLAN, RECOMMEND, REPLAY, SCAN, YAHOO,
    edit_watchlist, goto, header, sidebar, stats,
)
from data.market import INDICES, behind, cutoff, demo_data, from_csv, ticker
from data.snapshot import quotes
from database.store import Journal
from intelligence.lab import regime
from intelligence.page import page as lab
from strategies.indicators import enrich
from strategies.signals import evaluate, ACTIVE_SINGLE


@st.cache_data(ttl=300, max_entries=32, show_spinner=False)
def load(source, symbols, period, daily_cutoff):
    if source == DEMO:
        n = {'1y':250,'2y':500,'5y':1250}[period]
        return {s:demo_data(s,1250).tail(n) for s in symbols}, {}, {}, 'Synthetic'
    return quotes(symbols,period)


def refresh():
    load.clear()
    five_minutes.clear()
    st.session_state.pop('review',None)


def imported(symbol):
    st.caption('Single-symbol daily file · YYYY-MM-DD dates and Open, High, Low, Close, Volume. Use consistent price adjustments. Only completed sessions are included.')
    upload = st.file_uploader(f'CSV for {symbol}',type=['csv'],key=f'upload_{symbol}_{st.session_state.get("upload_version",0)}')
    if upload:
        content = upload.getvalue()
        try:
            from_csv(content)
        except ValueError:
            st.session_state.pop('imported',None)
            raise
        st.session_state.imported = (symbol,content,upload.name)
    stored = st.session_state.get('imported')
    if not stored or stored[0]!=symbol:
        return None
    st.caption(f'Using {stored[2]} for {symbol} in this session.')
    if st.button('Clear imported data'):
        del st.session_state.imported
        st.session_state.upload_version = st.session_state.get('upload_version',0)+1
        st.rerun()
    return from_csv(stored[1])


def scanner(names,frames,saved,strategy,source):
    if source != CSV:
        edit_watchlist()
    rows = []
    for sym in names:
        if sym not in frames:
            rows.append({'Symbol':sym,'Setup':'Unavailable'})
            continue
        x = enrich(frames[sym])
        r = x.iloc[-1]
        signal = evaluate(r,strategy)
        held = sym in saved or (source!=DEMO and behind(r.name))
        rows.append({'Symbol':sym,'Setup':'Check date' if held else signal['signal'],
                     'Passed %':None if held else signal['score'],'Close ₹':round(float(r.Close),2),
                     'Day %':round(float(100*(r.Close/x.Close.iloc[-2]-1)),2),
                     '20 bars %':round(float(r.Return20*100),2),'RSI':round(float(r.RSI),1),
                     'ATR %':round(float(100*r.ATR/r.Close),2),'Trend':regime(r),'Date':str(r.name.date()),
                     'Failed checks':' · '.join(k for k,v in signal['checks'].items() if not v)})
    table = pd.DataFrame(rows)
    if 'Passed %' in table:
        table = table.sort_values('Passed %',ascending=False,na_position='last',kind='stable')
    eligible = [r for r in rows if r.get('Passed %') is not None]
    stats([('Available',f'{len(eligible)} / {len(names)}','Current daily histories',''),
           ('Candidates',str(sum(r['Setup']=='LONG CANDIDATE' for r in eligible)),strategy,''),
           ('Above prior close',str(sum(r['Day %']>0 for r in eligible)),'Advancing symbols','up')])
    st.caption('Select a row to open its chart. Rule pass rates describe the chosen strategy. They are not probabilities of profit.')
    event = st.dataframe(table,hide_index=True,on_select='rerun',selection_mode='single-row',
                         column_config={'Passed %':st.column_config.ProgressColumn('Rules',min_value=0,max_value=100,format='%d%%')})
    if event.selection.rows:
        choice = table.iloc[event.selection.rows[0]]['Symbol']
        if choice in frames:
            st.session_state.jump = choice
            st.rerun()
    with st.container(horizontal=True):
        st.download_button('Export scan',table.to_csv(index=False),'scan.csv','text/csv')
        if st.button('Save scan'):
            Journal().record('scan','WATCHLIST',dict(source=source,strategy=strategy,rows=rows))
            st.success('Saved in research history.')


def main():
    st.set_page_config(page_title='TradeIQ V5.2 · Portfolio desk',page_icon=':material/candlestick_chart:',layout='wide')
    state = st.session_state
    if 'jump' in state:
        goto(OVERVIEW,state.pop('jump'))
    if state.pop('switch_demo',False):
        state.source = DEMO
    page,source,raw,period,strategy,cfg = sidebar(ACTIVE_SINGLE)
    header(page,source,refresh)
    if page in (HOME, RECOMMEND):
        from desk.v52_ui import workspace
        workspace(recommendations=page==RECOMMEND)
        return
    if page == DESK:
        from desk.page import workspace
        workspace()
        return
    if page == ASSISTANT:
        if source == DEMO:
            st.info('V3 archive · Weekly rotation demo only. Select Yahoo historical to review the locked V4 study.')
            assistant(cfg,source,load)
        else:
            from dashboard.v4 import workspace
            workspace(raw)
        return
    if page == BOOK:
        book(raw,cfg)
        return
    if page == AGENT:
        portfolio(cfg,strategy)
        return
    if page == REPLAY and 'replay' in state:
        replay_panel()
        return
    if page == LAB and source!=CSV:
        lab(cfg,source)
        return
    try:
        symbol = ticker(raw)
        names = state.watchlist
        if source == CSV:
            frame = imported(symbol)
            if frame is None:
                return
            names = [symbol]
            frames,errors,saved,stamp = {symbol:frame},{},{},'Imported'
        else:
            symbols = list(dict.fromkeys([*names,*INDICES,symbol]))
            with st.spinner('Loading market history…'):
                frames,errors,saved,stamp = load(source,tuple(symbols),period,str(cutoff()))
    except Exception as exc:
        st.error(f'Unable to load data. {exc}')
        return
    if errors:
        st.warning(f'{len(errors)} data issue(s) · {len(saved)} saved histories in use. Check dates before relying on prices.')
        with st.expander('Feed details'):
            for name,reason in errors.items():
                st.text(f'{reason} ' + (f'Saved {saved[name]}' if name in saved else ''))
    if page==SCAN:
        scanner(names,frames,saved,strategy,source)
        return
    if symbol not in frames:
        st.error(f'{symbol} unavailable. Check the ticker or switch to imported daily data or Offline demo.')
        if st.button('Open synthetic demo'):
            state.switch_demo = True
            st.rerun()
        return
    frame = frames[symbol]
    if page==LAB:
        lab(cfg,source,uploaded=(symbol,frame))
        return
    x = enrich(frame)
    latest = x.iloc[-1]
    blocked = symbol in saved or (source!=DEMO and behind(latest.name))
    signal = evaluate(latest,strategy)
    if blocked:
        st.warning(f'{symbol} · Last bar {latest.name:%d %b %Y}. Saved or behind the expected weekday close. Holidays can cause this warning. Current setups and sizing are paused.')
        signal = {**signal,'signal':'CHECK DATE'}
    if page != OVERVIEW:
        st.caption(f'{symbol} · {latest.name:%d %b %Y} · {len(x)} daily bars · {strategy} · {source}')
    digest = hashlib.sha256(pd.util.hash_pandas_object(frame).values.tobytes()).hexdigest()
    signature = (source,symbol,period,digest,blocked)
    if page==OVERVIEW:
        overview(x,symbol,source,frames,saved,signal,strategy,cfg,blocked)
    elif page==AI:
        research(x,symbol,source,strategy,signal,cfg,signature)
    elif page==PLAN:
        planner(x,symbol,source,strategy,signal,cfg,blocked)
    elif page==BACKTEST:
        backtest(frame,cfg,strategy,symbol,source,signature)
    elif page==REPLAY:
        start_replay(frame,cfg,strategy,symbol,source)
    with st.expander('Price history & data quality'):
        st.caption(f'{symbol} · {frame.index[0]:%d %b %Y} to {latest.name:%d %b %Y} · {len(x)} bars')
        if source == YAHOO:
            st.caption(f'Yahoo adjusted daily OHLCV · Retrieved {saved.get(symbol,stamp)}. Cached for five minutes. Weekday bars accepted after 17:00 IST. Prices can be delayed or revised. Special sessions and holidays are not verified.')
        st.dataframe(frame.tail(10).sort_index(ascending=False))
        st.download_button('Download daily CSV',frame.to_csv(index_label='Date'),f'{symbol}-{source}.csv','text/csv')
