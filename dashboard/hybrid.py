"""Separate locked V4.1 study, quote replay and prospective paper evidence."""
import json
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.ui import stats, money, tone
from data.broker import configured
from data.hybrid_quotes import YAHOO,KITE,archive_path,fetch,local,synchronized
from data.market import historical_many,ist_now
from data.v4 import Market
from intelligence.hybrid import BASKETS,CAPITAL
from intelligence.hybrid_run import PLAN,RESULT,digest
from paper_trading.forward import performance
from paper_trading.hybrid import frozen_market,store,update,preview
from strategies.hybrid import HYBRID, PORTFOLIOS
from strategies.v4 import PASSIVE,RIDGE,STABLE

COLORS = {HYBRID:'#44e2b8',RIDGE:'#8aabff',STABLE:'#efb76a',PASSIVE:'#ccdaec'}


def basket(key):
    return st.segmented_control('16-stock basket',list(BASKETS),format_func=lambda k:'Basket '+k,
                                default='A',required=True,key=key)


def chart(r,drawdown):
    fig = go.Figure()
    for rule in PORTFOLIOS:
        y = pd.Series(r['details'][rule]['values'])
        ratio = y/y.cummax().clip(lower=CAPITAL) if drawdown else y/CAPITAL
        fig.add_scatter(x=r['dates'],y=100*(ratio-1),name=rule,mode='lines',
                        line=dict(color=COLORS[rule],width=2.4 if rule==HYBRID else 1.25),
                        hovertemplate='%{y:+.2f}%<extra>%{fullData.name}</extra>')
    fig.update_layout(height=335,margin=dict(l=10,r=60,t=18,b=32),hovermode='x unified',
                      legend=dict(orientation='h',yanchor='bottom',y=1.01,x=0,font_size=11),
                      plot_bgcolor='rgba(0,0,0,0)',paper_bgcolor='rgba(0,0,0,0)',
                      font=dict(color='#a4b6ca',size=11),
                      xaxis=dict(showgrid=False,hoverformat='%d %b %Y'),
                      yaxis=dict(side='right',ticksuffix='%',gridcolor='#213042',zerolinecolor='#536779'))
    st.plotly_chart(fig,theme=None,config={'displayModeBar':False})


def research():
    if not RESULT.exists() or not PLAN.exists():
        st.warning('V4.1 results unavailable.')
        return
    study = json.loads(RESULT.read_text(encoding='utf8'))
    if study['plan']!=digest(PLAN):
        st.error('Protocol mismatch.')
        return
    st.html('<div class="v4banner"><div><strong>Ridge + resilience</strong><div>Smaller drawdowns in both baskets · Ahead in 5 of 12 windows</div></div><span class="badge caution">Paper only</span></div>')
    a,b = st.columns(2)
    with a:
        key = basket('blend_basket')
    view = b.radio('Chart',['Drawdown','Net return'],horizontal=True,key='blend_view')
    r = study['runs'][key]
    full,*windows = r['blocks']
    m = full['metrics']
    h = m[HYBRID]
    excess = h['net']-m[PASSIVE]['net']
    stats([('Max drawdown',f"−{h['drawdown']:.2f}%",f"Ridge −{m[RIDGE]['drawdown']:.2f}%",'down'),
           ('Reduction',f"{m[RIDGE]['drawdown']-h['drawdown']:.2f} pp",'vs Adaptive ridge','up'),
           ('Annual return',f"{h['annual']:+.2f}%",f"Passive {m[PASSIVE]['annual']:+.2f}%",tone(h['annual'])),
           ('Net advantage',f"{excess:+.2f} pp",f"{r['wins']} of 6 windows ahead",tone(excess))])
    with st.container(key='v4curve'):
        chart(r,view=='Drawdown')
    st.caption(f"{full['start']} to {full['end']} · 16 stocks across 8 sectors · ₹100,000 per portfolio · {r['skipped']} excluded sessions including warmup. Stocks were new to these tests. The dates overlap earlier work and the fixed list favors survivors.")
    st.dataframe(pd.DataFrame([{'Portfolio':s,'Net %':q['net'],'Annual %':q['annual'],'Drawdown %':q['drawdown'],
        '2× costs %':q['stress'],'Invested %':q['exposure'],'Orders':q['orders'],'Costs ₹':q['costs']} for s,q in m.items()]).round(2),hide_index=True)
    st.subheader('Independent cash resets')
    rows = []
    for w in windows:
        q = w['metrics']
        rows.append({'Start':w['start'],'End':w['end'],**{s+' %':v['net'] for s,v in q.items()},
                     'Advantage pp':q[HYBRID]['net']-q[PASSIVE]['net'],'2× costs pp':q[HYBRID]['stress']-q[PASSIVE]['stress']})
    st.dataframe(pd.DataFrame(rows).round(2),hide_index=True)
    st.caption('All windows restart from cash. The last window is partial 2026. The other five cover two years each. The continuous test holds the passive basket without resetting its weights.')
    with st.expander('Rules and acceptance criteria'):
        st.write('A robust ridge regression downweights extreme residuals. Downside resilience receives 35% weight in normal conditions and 65% during weakness. The strategy reviews six positions every 63 sessions with a two-stock sector limit.')
        st.write('Every five sessions, a basket loss of 10% from the trailing peak or at most five stocks above their 200-session average cuts target exposure to 50%. Recovery requires a loss of 6% or less and at least nine stocks above average. Actual weights drift between reviews.')
        st.write('Trades use the next open. The model includes delivery levies, GST, stamp duty, DP, zero brokerage and five basis points of impact per side. Stress doubles these charges for every portfolio. Actual execution, historical tariff changes and personal taxes are unknown.')
        for label,ok in r['checks'].items():
            st.text(('✓  ' if ok else '×  ')+label)
        st.caption(f"Annual relative performance lower bound {r['lower']:+.2f}% · 2,000 paired block resamples of 63 sessions. {h['changes']} defensive mode changes.")
        st.caption(' · '.join(r['names']))
    with st.expander('Fills and risk changes'):
        fills = pd.DataFrame(r['details'][HYBRID]['fills'])
        st.dataframe(fills.round(4),hide_index=True)
        st.download_button('Download fills',fills.to_csv(index=False),f'blend-{key}-fills.csv')
        st.dataframe(pd.DataFrame(r['details'][HYBRID]['switches']),hide_index=True)
    with st.container(horizontal=True):
        report = RESULT.with_suffix('.md')
        if report.exists():
            st.download_button('Research report',report.read_bytes(),report.name)
        st.download_button('Full results',RESULT.read_bytes(),RESULT.name)
        st.download_button('Study protocol',PLAN.read_bytes(),PLAN.name)


def paper(key):
    st.subheader('Forward trial · Basket '+key)
    db = store()
    _, state = db.read(key)
    now = ist_now()
    if st.button('Update completed day' if state else 'Record first decision', disabled=now.hour<17 or now.weekday()>4):
        try:
            state = update(key,db)
        except Exception as exc:
            st.warning(str(exc) if isinstance(exc,ValueError) else 'Paper update paused. Check the price feed and local database.')
    st.caption('Record completed daily prices after 17:00 IST. This control updates only the selected basket. The quote refresh never posts trades.')
    if not state:
        return
    reviews = [x for x in state['reviews'] if x['rule']==HYBRID]
    last = next(x for x in reversed(reviews) if x['selected'])
    st.caption(f"First decision {state['opened'][:16].replace('T',' ')} IST · Daily data through {state['last']} · {len(state['history'])} subsequent sessions")
    if not state['history']:
        st.info('No forward returns yet. Orders can first fill at an open after the observation date.')
    else:
        df = performance(dict(state,capital=CAPITAL)).drop(columns='Review in sessions')
        st.dataframe(df.round(2),hide_index=True)
        st.line_chart(pd.DataFrame(state['history']).set_index('date')[list(PORTFOLIOS)])
    st.write('**Last recorded hybrid selection**')
    st.caption(' · '.join(last['selected'])+' · '+('Half exposure target' if last['defensive'] else 'Full exposure target'))
    st.download_button('Download forward ledger',json.dumps(state,indent=2),f'blend-paper-{key}.json')


@st.cache_data(ttl=300,show_spinner=False,max_entries=6)
def recent_market(key,session):
    if session=='2026-12-15':
        return frozen_market(key)
    frames,errors = historical_many(list(BASKETS[key]),'10y')
    if errors:
        raise ValueError('Daily histories unavailable for the quote replay.')
    return Market.fixed(frames,BASKETS[key])


def quote_panel(key,source,auto):
    cache = 'quotes_'+key+source
    now = ist_now()
    active = now.weekday()<5 and 555<=now.hour*60+now.minute<930
    archive = archive_path(key)
    if cache not in st.session_state and source==YAHOO and archive.exists():
        st.session_state[cache] = json.loads(archive.read_text(encoding='utf8')),True
    refresh = st.button('Refresh prices',icon=':material/refresh:',key='refresh_blend')
    if refresh or (auto and active):
        try:
            with st.spinner('Checking timestamped quotes…'):
                st.session_state[cache] = fetch(key,source),False
        except Exception:
            st.session_state.pop(cache,None)
            st.warning('Quote request failed. Check the feed or broker session. Replay is paused.')
            return
    if cache not in st.session_state:
        st.info('Refresh prices to request a market snapshot.')
        return
    snap,saved = st.session_state[cache]
    asof = local(snap['retrieved'])
    status = 'Saved snapshot' if saved else 'Fetched snapshot'
    st.caption(f"{status} · {source} · Retrieved {asof:%d %b %Y, %H:%M:%S} IST · "+('Regular trading hours' if active else 'Outside regular hours')+' · Quotes may be delayed.')
    frame = pd.DataFrame(snap['rows'])
    frame['sector'] = frame.symbol.map(BASKETS[key])
    frame['asof'] = frame['asof'].map(lambda t:local(t).strftime('%d %b %Y %H:%M:%S'))
    if not synchronized(snap,ist_now()):
        st.warning('Delayed, incomplete or mixed timestamps. Refresh prices for a same-session replay. Missing symbols · '+(', '.join(snap['missing']) or 'none'))
    else:
        try:
            m = recent_market(key,str(asof.date()))
            replay = preview(snap,m,ist_now())
            outcomes = {x['rule']:x for x in replay['results']}
            h = outcomes[HYBRID]
            peer = outcomes[PASSIVE]
            st.subheader('Session replay · '+replay['session'])
            stats([('Hybrid P&L',money(h['net']),'After modeled costs',tone(h['net'])),
                   ('Passive P&L',money(peer['net']),'Equal amounts',tone(peer['net'])),
                   ('Difference',money(h['net']-peer['net']),'Hybrid less passive',tone(h['net']-peer['net'])),
                   ('Hybrid costs',money(h['costs']),'Entry and assumed exit','')])
            st.caption(f"Retrospective simulation from ₹100,000 using signals through {replay['signal']}. It uses the opening reference and latest mark, with hypothetical delivery costs on both sides. This is separate from forward performance and is not an intraday broker statement.")
            frame['hybrid'] = frame.symbol.isin(h['selected']).map({True:'Selected',False:'—'})
            with st.expander('Compare all four portfolios'):
                st.dataframe(pd.DataFrame([{'Portfolio':s,'Marked value ₹':x['mark'],'Round-trip costs ₹':x['costs'],'Net P&L ₹':x['net']} for s,x in outcomes.items()]).round(2),hide_index=True)
        except (ValueError,OSError,KeyError) as exc:
            st.warning(f'Replay unavailable. {exc}')
    st.subheader('Market prices · Basket '+key)
    st.caption('Change from the session open. Yahoo timestamps show the end of the latest five-minute interval with reported volume. The last bar can differ from the official closing price.')
    order = [c for c in ['symbol','hybrid','opening','price','change','asof','sector'] if c in frame]
    view = frame[order].sort_values('change',ascending=False).rename(columns={'symbol':'Symbol','opening':'Open ₹','price':'Last ₹','asof':'As of IST','change':'Move %','sector':'Sector','hybrid':'Hybrid'})
    st.dataframe(view.round(2),hide_index=True,height=420)
    st.download_button('Download price snapshot',view.to_csv(index=False),f'quotes-{key}-{asof.date()}.csv')


def live():
    st.caption('Ridge + resilience · Timestamped quotes and simulated trades. No broker orders.')
    key = basket('live_basket')
    source = st.radio('Market feed',[YAHOO,KITE] if configured() else [YAHOO],horizontal=True)
    auto = st.toggle('Refresh every minute during regular hours while this view is open',value=False)
    @st.fragment(run_every='60s' if auto else None)
    def monitor():
        quote_panel(key,source,auto)
    monitor()
    st.divider()
    paper(key)
