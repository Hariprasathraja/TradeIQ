"""Shared presentation and persistence of navigation choices."""
from base64 import b64encode
from html import escape
from pathlib import Path
import streamlit as st
from config import DEFAULT_CAPITAL, WATCHLIST
from database.store import Preferences
from data.market import ticker, universe
from risk.manager import Settings

YAHOO, DEMO, CSV = 'Yahoo historical', 'Offline demo', 'Import CSV'
ASSISTANT = 'Trading assistant'
DESK = 'Decision desk'
HOME = 'Portfolio desk'
RECOMMEND = 'Recommendations'
OVERVIEW, SCAN, AI, PLAN, BOOK = 'Market overview', 'Watchlist scanner', 'AI research', 'Trade planner', 'Trade journal'
BACKTEST, LAB, REPLAY, AGENT = 'Backtest', 'Strategy lab', 'Paper replay', 'Paper portfolio'

NAV = {
    'TradeIQ V5.2': [(HOME, 'donut_large'),(RECOMMEND, 'explore'),(DESK, 'candlestick_chart')],
    'Markets': [(ASSISTANT, 'insights'), (OVERVIEW, 'space_dashboard'), (SCAN, 'filter_alt'), (AI, 'neurology'),
                (PLAN, 'calculate'), (BOOK, 'book_2')],
    'Simulation': [(BACKTEST, 'query_stats'), (LAB, 'science'), (REPLAY, 'history'),
                   (AGENT, 'account_balance_wallet')],
}


def goto(page, symbol=None):
    st.session_state.page = page
    if symbol:
        st.session_state.instrument = ticker(symbol)


def svg_image(content, css_class):
    # Streamlit sanitizes inline SVG in HTML. Only use with locally generated paths.
    raw = content.replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    data = b64encode(raw.encode()).decode('ascii')
    return f'<img alt="" class="{css_class}" src="data:image/svg+xml;base64,{data}">'


def edit_watchlist():
    with st.popover('Edit', icon=':material/edit:', use_container_width=False):
        with st.form('edit_list'):
            raw = st.text_area('Up to 20 tickers', ', '.join(st.session_state.watchlist))
            if st.form_submit_button('Update watchlist', type='primary'):
                try:
                    names = universe(raw)
                    Preferences().save('watchlist', names)
                    st.session_state.watchlist = names
                    if st.session_state.instrument not in names:
                        st.session_state.jump = names[0]
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))


def sidebar(strategies):
    state = st.session_state
    state.setdefault('page', RECOMMEND if st.query_params.get('study')=='recommendations' else OVERVIEW if state.get('source')==DEMO else HOME)
    if 'watchlist' not in state:
        state.watchlist = Preferences().read('watchlist',WATCHLIST.copy())
    state.setdefault('instrument', state.watchlist[0])
    st.html(Path(__file__).with_name('style.css'))
    with st.sidebar:
        logo = svg_image("""<svg width="37" height="37" viewBox="0 0 40 40">
          <rect width="40" height="40" rx="11" fill="#38dab0"/>
          <path d="M8 27L16 18L22 23L32 11M23 11H32V20" stroke="#0a2124" stroke-width="3.5"
           stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>""","logo")
        st.html(f"""<div class="brand">{logo}
          <div><b>Trade<span class="up">IQ</span></b><small>Decision assistant · V5.2</small></div></div>""")
        for group, pages in NAV.items():
            st.html(f'<div class="eyebrow">{group}</div>')
            for label, icon in pages:
                prefix = 'current' if label == state.page else 'link'
                st.button(label, icon=f':material/{icon}:', key=f'nav_{prefix}_{icon}', width='stretch',
                          on_click=goto, args=(label,))
        if state.page==RECOMMEND:
            st.caption('Practice only · No broker connected')
            return RECOMMEND,YAHOO,state.instrument,None,None,None
        if state.page==HOME:
            st.caption('V5.2 · Local paper trading only. Open Decision desk for V5 and V5.1.')
            return HOME,YAHOO,state.instrument,None,None,None
        st.html('<div class="eyebrow">Single-stock tools</div>')
        source = st.selectbox('Market data', [YAHOO, DEMO, CSV], key='source')
        if not state.instrument:
            state.instrument = state.watchlist[0]
        names = list(dict.fromkeys([*state.watchlist, state.instrument]))
        raw = st.selectbox('Symbol', names, key='instrument', accept_new_options=True,required=True,
                           help='Type a custom NSE or BSE symbol. Bare symbols default to .NS.')
        period = st.selectbox('History', ['2y', '1y', '5y'], key='period', disabled=source == CSV or state.page in (DESK,ASSISTANT))
        strategy = st.selectbox('Single-stock strategy', strategies, key='strategy',disabled=state.page in (DESK,ASSISTANT))
        with st.expander('Single-stock settings', icon=':material/tune:'):
            capital = st.number_input('Starting capital (₹)', 1000., 100_000_000., DEFAULT_CAPITAL, 1000.)
            risk = st.slider('Risk per trade (%)', .1, 2., .5, .1)
            alloc = st.slider('Max allocation (%)', 5, 100, 20, 5)
            dd = st.slider('Drawdown halt (%)', 2, 30, 10)
            stop = st.slider('Stop distance (ATR)', .5, 4., 2., .5)
            rr = st.slider('Reward / risk', 1., 4., 2., .5)
            fee = st.number_input('Fees per side (bps)', 0., 100., 10., 1.)
            slip = st.number_input('Slippage per side (bps)', 0., 100., 5., 1.)
            st.caption('100 bps = 1%. Gaps can exceed the risk budget.')
        cfg = Settings(capital, risk/100, alloc/100, stop, rr, fee, slip, dd/100)
        st.caption('Local workspace · No order execution')
    return state.page, source, raw, period, strategy, cfg


def header(page, source, refresh):
    if page == RECOMMEND:
        status = 'Paper trading only'
    elif page == HOME:
        status = 'V5.2 · Paper only'
    elif page == DESK:
        status = 'NSE cash · Paper only'
    elif page == ASSISTANT and source != DEMO:
        status = 'Research & paper trading'
    elif page == BOOK:
        status = 'Manual records · Local storage'
    elif page == AGENT:
        status = 'Yahoo daily · Simulation only'
    elif page == REPLAY and 'replay' in st.session_state:
        status = f"Frozen replay · {st.session_state.replay_label['source']}"
    else:
        status = {DEMO: 'Synthetic prices · Demo only', CSV: 'Imported prices · Unverified',
                  YAHOO: 'Yahoo Finance · Delayed'}[source]
    tone = 'caution' if source != YAHOO and page not in (AGENT, BOOK) else ''
    with st.container(key='heading', horizontal=True, vertical_alignment='center'):
        st.html(f'<div class="topline"><div class="title">{page}</div>'
                f'<div class="badge {tone}"><span class="dot"></span>{status}</div></div>')
        if page not in (BOOK, AGENT, LAB, REPLAY, ASSISTANT, DESK, HOME, RECOMMEND) and source != CSV:
            st.button('Refresh', icon=':material/refresh:', on_click=refresh, help='Fetch market data again')


def stats(items):
    cells = []
    for label, value, hint, tone in items:
        cells.append(f'<div class="card"><div class="subtle">{escape(label)}</div>'
                     f'<div class="figure {tone}">{escape(value)}</div><div class="subtle">{escape(hint)}</div></div>')
    st.html('<div class="grid">' + ''.join(cells) + '</div>')


def money(v):
    return f'₹{v:,.2f}'


def tone(v):
    return 'up' if v > 0 else 'down' if v < 0 else ''


def checks(signal, title):
    n = len(signal['checks'])
    count = sum(signal['checks'].values())
    color = 'good' if n and count == n else 'caution'
    rows = ''.join(f'<div class="rule"><i class="{"up" if ok else "down"}">{"✓" if ok else "×"}</i>'
                   f'{escape(label)}</div>' for label, ok in signal['checks'].items())
    st.html(f'<div class="split"><strong>{escape(title)}</strong>'
            f'<span class="badge {color}">{signal["signal"]}</span></div>'
            f'<div class="track"><div style="width:{signal["score"]}%"></div></div>'
            f'<div class="subtle">{count} of {n} rules passed · {signal["score"]}%</div>{rows}')
    if not n:
        st.caption(signal['bear_case'][0])
