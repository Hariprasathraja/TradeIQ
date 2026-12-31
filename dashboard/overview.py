"""Market breadth, interactive watchlist and daily decision context."""
from html import escape
import pandas as pd
import streamlit as st
from data.market import INDICES, behind
from intelligence.lab import regime
from intelligence.patterns import analyze, K
from risk.manager import scenario
from dashboard.chart import UP, DOWN, price_panel
from dashboard.ui import DEMO, CSV, YAHOO, AI, PLAN, BACKTEST, goto, stats, money, tone, checks, edit_watchlist, svg_image


def change(frame):
    return float(frame.Close.iloc[-1] / frame.Close.iloc[-2] - 1)


def spark(frame, color, ident):
    y = frame.Close.tail(24).to_numpy()
    high, low = y.max(), y.min()
    pts = ' '.join(f'{i*98/(len(y)-1)+1:.1f},{32-29*(v-low)/(high-low or 1):.1f}' for i,v in enumerate(y))
    return f"""<svg viewBox="0 0 100 36" class="spark" aria-hidden="true">
      <defs><linearGradient id="grad{ident}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{color}" stop-opacity=".25"/>
      <stop offset="100%" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>
      <polygon points="1,36 {pts} 99,36" fill="url(#grad{ident})"/>
      <polyline points="{pts}" stroke="{color}" fill="none" stroke-width="1.8"
       stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>"""


def tape(frames, names, source, saved, active):
    if source == CSV:
        return
    tiles = []
    for i, (key,label) in enumerate(INDICES.items()):
        f = frames.get(key)
        if f is None:
            tiles.append(f'<div class="tile"><div class="ticker">{label}</div><div class="big">Unavailable</div></div>')
            continue
        move = change(f)
        points = f.Close.iloc[-1] - f.Close.iloc[-2]
        tag = 'Demo' if source == DEMO else ('Saved' if key in saved else f'{f.index[-1]:%d %b}')
        tiles.append(f'<div class="tile"><div class="split"><span class="ticker">{label}</span>'
                     f'<time>{tag}</time></div><div class="big">{f.Close.iloc[-1]:,.2f}</div>'
                     f'<div class="mini"><span class="delta {tone(move)}">{move:+.2%}</span>'
                     f'<span class="points {tone(move)}">{points:+,.2f}</span></div>'
                     f'{svg_image(spark(f,UP if move>=0 else DOWN,i),"spark")}</div>')
    values = [change(frames[k]) for k in names if k in frames and frames[k].index[-1]==active and k not in saved
              and (source==DEMO or not behind(active))]
    up, down = sum(v>0 for v in values), sum(v<0 for v in values)
    flat = len(values)-up-down
    tiles.append(f'<div class="tile"><div class="split"><span class="ticker">Watchlist breadth</span>'
                 f'<time>{len(values)}/{len(names)}</time></div><div class="big">'
                 f'<span class="up">{up} ↑</span> &nbsp;<span class="down">{down} ↓</span></div>'
                 f'<div class="breadth"><i style="flex:{up};background:{UP}"></i>'
                 f'<i style="flex:{flat};background:#677889"></i><i style="flex:{down};background:{DOWN}"></i></div>'
                 f'<div class="subtle">{flat} flat · {len(names)-len(values)} excluded</div></div>')
    st.html('<div class="tape">'+''.join(tiles)+'</div>')


# Only validated identifiers, escaped labels and numeric sparkline coordinates reach this component.
watch_rows = st.components.v2.component('tradeiq_watchlist', html='<div id="list"></div>', js="""
export default function({parentElement, data, setTriggerValue}) {
  const list = parentElement.querySelector('#list');
  list.innerHTML = data.rows;
  list.onclick = event => {
    const button = event.target.closest('button');
    if (button && !button.disabled) setTriggerValue('pick', button.dataset.name);
  };
}
""", css="""
#list {font-family:inherit;container-type:inline-size;max-height:414px;overflow-y:auto;scrollbar-width:thin}
button,.head {font:inherit;font-size:13px;color:#e3edf9;background:none;cursor:pointer;min-height:39px;
 border:0;border-bottom:1px solid #223043;box-sizing:border-box;width:100%;display:grid;align-items:center;
 grid-template-columns:minmax(0,1.25fr) .76fr .95fr .84fr;gap:6px;padding:0 6px;text-align:right;font-variant-numeric:tabular-nums}
.head {font-size:11px;color:#90a5bb;cursor:default;min-height:25px;position:sticky;top:0;background:#101a28}
.head span:first-child,b {text-align:left}
b {font-weight:600;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
button:hover,button:focus-visible {background:#1c2e41}
button[aria-pressed=true] {background:#13332f;border-radius:6px;color:#57e1bf;border-color:#13332f}
button:disabled {color:#ae91a2;cursor:default}
svg {width:100%;height:25px}
.up {color:#39ddb0}.down {color:#ff7586}.warn {color:#f6c46b}
@container (max-width:268px) {button,.head {font-size:12px;grid-template-columns:minmax(0,1.35fr) 1fr .8fr}
svg,.head span:nth-child(2),button span:nth-child(2) {display:none}}
""")


def watchlist(frames, names, symbol, saved, source, active):
    with st.container(horizontal=True, vertical_alignment='center'):
        st.html('<div class="section-title">Watchlist</div>')
        edit_watchlist()
    rows = ['<div class="head"><span>Symbol</span><span>24 bars</span><span>Close ₹</span><span>Day %</span></div>']
    for i,name in enumerate(names):
        f = frames.get(name)
        title = escape(name)
        label = escape(name.removesuffix('.NS'))
        if f is None:
            rows.append(f'<button disabled><b>{label}</b><span></span><span>—</span><span>N/A</span></button>')
            continue
        move = change(f)
        warn = name in saved or f.index[-1] != active or (source==YAHOO and behind(f.index[-1]))
        delta = '<span class="warn">Check</span>' if warn else f'<span class="{tone(move)}">{move:+.2%}</span>'
        rows.append(f'<button data-name="{title}" title="{title} · {f.index[-1]:%d %b %Y}" '
                    f'aria-pressed="{str(name==symbol).lower()}"><b>{label}</b>'
                    f'{spark(f, UP if move>=0 else DOWN, i)}<span>{f.Close.iloc[-1]:,.2f}</span>{delta}</button>')
    event = watch_rows(data={'rows': ''.join(rows)},key='watch_rows',on_pick_change=lambda: None)
    if event.pick in names and event.pick != symbol:
        st.session_state.jump = event.pick
        st.rerun()


def patterns(x, cfg, detailed=False):
    st.html('<div class="split"><strong>AI pattern study</strong><span class="badge">5 sessions</span></div>')
    report = analyze(x, cfg)
    if not report:
        st.info('Too few valid examples. Try a longer price history.')
        return
    f, base = report['frequency'], report['baseline']
    stats([('Positive outcomes', f'{round(K*f)} / {K}', f'{f:.0%} of similar periods', ''),
           ('Median net return', f'{report["median"]:+.2%}', 'After modeled costs', tone(report['median'])),
           ('All prior periods', f'{base:.1%}', 'Positive outcomes', '')])
    n = len(report['tests'])
    if n:
        model, baseline = report['model_brier'], report['baseline_brier']
        verdict = ('Limited test history' if n<20 else
                   'Lower error than baseline' if model < baseline else 'No improvement over baseline')
        st.markdown(f'**{verdict}**')
        st.caption(f'Walk-forward Brier score over {n} windows · Model {model:.3f} · Baseline {baseline:.3f}. Lower is better.')
    else:
        st.caption('Insufficient history for a walk-forward comparison.')
    st.caption('Historical frequencies, not a forecast or a trading rule. Model outcomes use a fixed exit and can differ from strategy returns.')
    if detailed:
        with st.expander('How this model works',expanded=True):
            st.write('The nearest-neighbour model compares trend, distance from EMA 20, momentum, RSI, volatility and volume. It selects 20 periods with non-overlapping outcomes. Each example buys at the next open and sells at the fifth close, including estimated slippage and fees.')
            st.write('The baseline includes every eligible earlier period, including overlapping returns. Each test refits scaling and selects neighbours using only outcomes known on its date. The Brier score averages squared differences between the positive fraction and the actual 0 or 1 outcome.')
        st.dataframe(pd.DataFrame(report['matches']), hide_index=True)
        if n:
            st.download_button('Export walk-forward predictions',pd.DataFrame(report['tests']).to_csv(index=False),
                               'model-tests.csv','text/csv')


def overview(x, symbol, source, frames, saved, signal, strategy, cfg, blocked):
    names = st.session_state.watchlist
    last = x.iloc[-1]
    active = x.index[-1]
    tape(frames,names,source,saved,active)
    if source != CSV:
        a,b = st.columns([2.15,1])
        with b.container(key='watchbox'):
            watchlist(frames,names,symbol,saved,source,active)
    else:
        a = st
    with a.container(key='chartbox'):
        price_panel(x, symbol, source)
    st.html(f'<div class="split"><strong>Daily analysis · {escape(symbol)}</strong>'
            f'<span class="subtle">{active:%d %b %Y} &nbsp; / &nbsp; {regime(last)} &nbsp; / &nbsp; '
            f'RSI 14 &nbsp; {last.RSI:.1f} &nbsp; / &nbsp; ATR &nbsp; {last.ATR:.2f}</span></div>')
    left,right = st.columns([1,1.35])
    with left.container(key='checkbox'):
        checks(signal,strategy)
        st.button('Backtest strategy', icon=':material/query_stats:', on_click=goto, args=(BACKTEST,))
    with right.container(key='modelbox'):
        patterns(x,cfg)
        st.button('Explore AI research', icon=':material/neurology:', on_click=goto, args=(AI,))
    if not blocked:
        p = scenario(cfg.capital, float(last.Close), float(last.ATR), cfg)
        if p:
            st.subheader('What if the next open matches this close?')
            stats([('Simulated fill',money(p['entry']),f'{p["qty"]} shares · long only',''),
                   ('Stop level',money(p['stop']),f'{money(p["loss"])} estimated loss','down'),
                   ('Target level',money(p['target']),f'{money(p["profit"])} estimated P&L',tone(p['profit'])),
                   ('Net reward / risk',f'{p["net_rr"]:.2f}×','Includes fees and slippage','')])
            st.caption('Illustrative sizing even when rules fail. Stops may fill below their level.')
            st.button('Adjust opening price',on_click=goto,args=(PLAN,))
