"""TradeIQ V4 research workspace. Immutable audit results and separate exploratory runs."""
import hashlib
import json
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.ui import stats, money, tone
from data.delistings import SOURCE, PATH, notices, coverage, flagged
from data.v4 import SECTORS, Market, index_snapshots, import_panel
from intelligence.v4_run import LOCK, RESULT, PIT, STORE, digest
from intelligence.coverage_check import DIAGNOSTIC
from intelligence.v4_study import study
from risk.charges import Delivery
from strategies.v4 import RULES, PASSIVE, RIDGE, LEADERS, STABLE

COLORS = {RIDGE:'#41dfb4', LEADERS:'#80a6ff', STABLE:'#eeb866', PASSIVE:'#c8d4e6'}
ABOUT = {
    RIDGE:'Every 63 sessions, a ridge regression estimates relative returns from seven price and risk features. Training excludes outcomes ending on or after the decision date.',
    LEADERS:'Every 63 sessions, rank six sectors and their stocks by trailing strength, skipping the latest month. Penalize higher volatility.',
    STABLE:'Every 126 sessions, favor smaller downside moves and lower volatility, with a smaller weight on longer-term momentum.',
}


def equity(run, focus, view):
    fig = go.Figure()
    for key in (PASSIVE,focus):
        curve = pd.Series(run['details'][key]['values'])
        if view == 'Drawdown':
            y = 100*(curve/curve.cummax().clip(lower=run['capital'])-1)
        else:
            y = 100*(curve/run['capital']-1)
        fig.add_scatter(x=run['dates'],y=y,name=key,mode='lines',
                        line=dict(width=2 if key==focus else 1.6,color=COLORS[key]),
                        hovertemplate='%{y:+.2f}%<extra>%{fullData.name}</extra>')
    fig.update_layout(height=300,margin=dict(l=8,r=58,t=10,b=30),hovermode='x unified',
                      legend=dict(orientation='h',yanchor='bottom',y=1.01,x=0,font_size=12),
                      plot_bgcolor='rgba(0,0,0,0)',paper_bgcolor='rgba(0,0,0,0)',
                      font=dict(color='#a4b6ca',size=11),
                      xaxis=dict(showgrid=False,hoverformat='%d %b %Y'),
                      yaxis=dict(side='right',ticksuffix='%',gridcolor='#213042',zerolinecolor='#536779'))
    st.plotly_chart(fig,config={'displayModeBar':False},theme=None)


def results(run, prefix):
    left, right = st.columns([1.1,1])
    focus = left.selectbox('Inspect strategy',RULES,index=2,key=prefix+'focus')
    view = right.radio('Chart',['Net return','Drawdown'],horizontal=True,key=prefix+'chart')
    full,*blocks = run['blocks']
    scores = full['metrics']
    q = scores[focus]
    decision = run['decisions'][focus]
    stats([('Net return',f"{q['net']:+.2f}%",f"{q['annual']:.2f}% annualized",tone(q['net'])),
           ('Buy and hold',f"{scores[PASSIVE]['net']:+.2f}%",'Equal initial amounts',''),
           ('Excess return',f"{q['excess']:+.2f} pp",f"{decision['wins']} of 4 windows ahead",tone(q['excess'])),
           ('Max drawdown',f"−{q['drawdown']:.2f}%",f"Passive −{scores[PASSIVE]['drawdown']:.2f}%",'down')])
    a,b = st.columns([1.8,1],gap='medium')
    with a:
        with st.container(key='v4curve'):
            equity(run,focus,view)
    with b:
        with st.container(key='v4checks'):
            tag = 'Passed' if decision['passed'] else 'Failed'
            rows = ''.join(f'<div class="rule"><i class="{"up" if ok else "down"}">{"✓" if ok else "×"}</i>{name}</div>'
                           for name,ok in decision['checks'].items())
            bound = decision['lower']
            bound_text = 'Unavailable' if bound is None else f'{bound:+.2f}%'
            st.html(f'<div class="split"><strong>Consistency</strong><span class="badge {"good" if decision["passed"] else "caution"}">{tag}</span></div>'
                    +rows+f'<div class="subtle v4foot">Annual relative return lower bound · {bound_text}</div>')
    st.caption(f"{full['start']} to {full['end']} · {full['days']:,} sessions · {money(run['capital'])} starting cash · {ABOUT[focus]}")
    st.subheader('Portfolio comparison')
    table = []
    for rule, row in scores.items():
        table.append({'Portfolio':rule,'Net %':row['net'],'Annual %':row['annual'],'Double costs %':row['stress'],
                      'Drawdown %':row['drawdown'],'Invested %':row['exposure'],'Orders':row['orders'],
                      'Costs ₹':row['costs'],'Turnover / yr':row['turnover']})
    st.dataframe(pd.DataFrame(table).round(2),hide_index=True)
    st.subheader('Two-year windows')
    st.caption('Each window starts with fresh cash. Green means ahead of buy and hold after costs. A portfolio can beat the benchmark and still lose money.')
    head = ''.join(f'<b>{x["start"][:4]}–{x["end"][:4]}</b>' for x in blocks)
    body = ''
    for rule in scores:
        body += f'<strong>{escape(rule)}</strong>'
        for block in blocks:
            cell = block['metrics'][rule]
            shade = 'flat' if rule==PASSIVE else 'win' if cell['excess']>0 else 'loss'
            body += f'<span class="{shade}">{cell["net"]:+.2f}%</span>'
    st.html(f'<div class="v4matrix"><div><b>Net return</b>{head}{body}</div></div>')
    with st.expander('Trade log, transaction costs and stress test'):
        fills = pd.DataFrame(run['details'][focus]['fills'])
        fields = ['impact','brokerage','stt','nse','sebi','ipft','gst','stamp','dp']
        st.caption('Daily consolidated fills · Prices before impact · Charges include slippage · Turnover is half of traded value divided by average equity and elapsed years.')
        st.dataframe(fills.reindex(columns=fields).sum().round(2).rename('₹').to_frame().T)
        st.dataframe(fills.round(4),hide_index=True)
        st.download_button('Download fill log',fills.to_csv(index=False),f'{focus}-{run["year"]}.csv',key=prefix+'log')
        st.dataframe(pd.DataFrame([{'Start':x['start'],'End':x['end'],'Strategy %':x['metrics'][focus]['stress'],
                                    'Passive %':x['metrics'][PASSIVE]['stress'],'Excess pp':x['metrics'][focus]['stress_excess']}
                                    for x in run['blocks']]).round(2),hide_index=True)
        st.caption('The stress test doubles statutory estimates, brokerage, DP fees and price impact on both sides of the comparison. Whole-share sizing changes can change the holdings.')


def locked():
    if not RESULT.exists() or not LOCK.exists():
        st.warning('Saved study unavailable. Use Custom test to evaluate an independent panel.')
        return
    data = json.loads(RESULT.read_text(encoding='utf8'))
    if data['protocol'] != digest(LOCK):
        st.error('Protocol mismatch. Saved conclusions are hidden.')
        return
    n = len(data['passed'])
    title = 'No consistent winner' if not n else f'{n} passed historical checks'
    st.html(f'<div class="v4banner"><div><strong>{title}</strong><div>{n} of 3 passed both periods · 12 stocks · 6 sectors · Modeled costs included</div></div>'
            '<span class="badge caution">Paper only</span></div>')
    labels = {f'{x["year"]}–{x["year"]+7}':x for x in data['runs']}
    latest = list(labels)[-1]
    extra = 'Other 12 stocks · diagnostic'
    if DIAGNOSTIC.exists():
        labels[extra] = None
    which = st.segmented_control('Evaluation period',list(labels),default=latest,selection_mode='single',required=True,key='v4_dates')
    if which == extra:
        check = json.loads(DIAGNOSTIC.read_text(encoding='utf8'))
        st.warning(f"Strict test rejected · {check['strict_prior_days']} shared warmup sessions, 505 required. This diagnostic omits the stale Firstsource history before 27 Feb 2017. It cannot count as a pass.")
        st.caption('A separate set of 12 stocks sampled from the November 2017 Nifty 500 reconstruction. Same 2018–2025 dates and trading rules. All three lagged the continuous passive portfolio.')
        results(check['results'],'supplement')
        st.caption(' · '.join(check['results']['names']))
        st.caption('Two-year resets equalize passive weights at each restart. The continuous benchmark keeps its winners, so winning all four resets can still mean losing over eight years.')
        st.download_button('Download diagnostic',DIAGNOSTIC.read_bytes(),DIAGNOSTIC.name)
        return
    current = labels[which]
    results(current,'saved')
    st.caption('Both runs use the same 12 surviving stocks. Their prices were new to this project when the rules were locked. The recent dates overlap earlier V3 work. Neither run establishes future profits.')
    with st.expander('Study design, coverage and downloads'):
        st.write('The benchmark buys the initial members in equal rupee amounts and holds through the final close. All portfolios use whole adjusted units, pay trading costs at entry and exit and leave spare cash uninvested.')
        st.write('Each rule holds up to six names with two per sector at most. Incumbents can remain in the top eight. Positions within 20% of their target weight are left alone. Orders use the next open. There are no protective stops in this comparison.')
        st.write('A passing strategy must be profitable and ahead over each continuous period and every reset, including doubled costs. Maximum drawdown cannot exceed passive over the full period. A paired 63-session block bootstrap must also give a positive lower bound after adjusting for three candidates.')
        st.caption('Yahoo adjusted prices · '+str(current['skipped'])+' incomplete sessions excluded including warmup. Monthly reconstructed Nifty 500 membership was joined by availability date. All 12 remained members. Delisted stocks are absent from these results.')
        st.caption(' · '.join(current['names']))
        if PIT.exists() and PATH.exists():
            try:
                info = coverage(PIT,notices())
                st.caption(f"NSE delisting audit · {info['notices']} dated notices · {info['former_members']} historical Nifty 500 ISINs matched by end-2025 · {info['fixed_matches']} notices matched the 12 tested stocks. This comparison omits those former members.")
                st.markdown(f'[NSE delisting records]({SOURCE})')
            except (OSError,ValueError,KeyError):
                st.warning('Exchange delisting audit unavailable.')
        st.markdown('[Membership source](https://github.com/prathmeshgupta/nifty-pit-universe) · [NSE delivery charge reference](https://zerodha.com/charges/)')
        st.caption('Zero brokerage, 5 bps impact per side, ₹15.34 DP per stock sold per day. The model applies a single fee schedule to all years. Personal taxes, unobserved fills and historical rate changes are excluded.')
        with st.container(horizontal=True):
            st.download_button('Protocol',LOCK.read_bytes(),LOCK.name)
            st.download_button('All results',RESULT.read_bytes(),RESULT.name)
            report = RESULT.with_suffix('.md')
            if report.exists():
                st.download_button('Research report',report.read_bytes(),report.name)


def custom():
    st.subheader('Independent portfolio test')
    st.caption('Exploratory runs cannot overwrite the locked results. Reusing a sample after adjusting assumptions weakens any inference.')
    source = st.radio('Price history',['Saved 12 stocks','Import daily panel'],horizontal=True)
    content = None
    if source.startswith('Import'):
        st.caption('One row per symbol and day, including before listing and after settlement. Use 0 or 1 for membership known at the close. Enter terminal net cash per share under Settlement, including zero for a total loss. Leave prices blank after removal from trading.')
        st.code('Date,Symbol,Sector,Open,Close,Member,Settlement\n2015-01-02,ABC.NS,Metals,100,105,1,\n2015-01-05,ABC.NS,Metals,101,99,0,\n2015-01-06,ABC.NS,Metals,,,0,92')
        st.caption('Use consistent total-return adjustments, stable sector labels and 505 or more warmup sessions before eight complete years. A removed member needs quotes until settlement. Include at least six eligible names in at least three sectors.')
        file = st.file_uploader('Point-in-time NSE panel',type=['csv'])
        if file is None:
            return
        content = file.getvalue()
    a,b = st.columns(2)
    year = a.number_input('First test year',1980,2100,2018) if content else a.selectbox('First test year',[2018,2008])
    cash = b.number_input('Initial cash (₹)',10000.,100000000.,100000.,step=10000.)
    c,d,e = st.columns(3)
    slip = c.number_input('One-way impact (bps)',0.,200.,5.)
    fee = d.number_input('Brokerage (bps)',0.,200.,0.)
    dp = e.number_input('DP charge (₹)',0.,1000.,15.34)
    st.caption('Includes modeled STT, stamp duty, exchange, SEBI, IPFT and GST charges. All costs double in the stress run.')
    key = (source,year,cash,slip,fee,dp,hashlib.sha256(content or b'').hexdigest())
    if st.button('Run comparison',type='primary'):
        st.session_state.pop('exploration',None)
        try:
            with st.spinner('Replaying portfolios and cost stress tests…'):
                if content is None:
                    frames = {s:pd.read_csv(STORE/f'v4-{s}.csv',index_col='Date',parse_dates=True) for s in SECTORS}
                    m = Market.fixed({s:x[x.index.year<year+8] for s,x in frames.items()},snapshots=index_snapshots(PIT))
                else:
                    m = import_panel(content)
                    if PATH.exists():
                        matches = flagged(m,notices())
                        if len(matches):
                            st.session_state.delisting_check = key,matches
                st.session_state.exploration = key,study(m,year,cash,Delivery(slip,fee,dp))
        except (ValueError,TypeError,IndexError,OSError,OverflowError) as exc:
            st.warning(f'Comparison unavailable. {exc}')
    seen, run = st.session_state.get('exploration',(None,None))
    if seen == key:
        audit, matches = st.session_state.get('delisting_check',(None,None))
        if audit == key:
            st.warning('This panel includes symbols found in NSE delisting notices. Verify the ISIN, date and realized settlement. A symbol may be reused.')
            st.dataframe(matches,hide_index=True)
        results(run,'explore')
        st.download_button('Download exploratory results',json.dumps(run,allow_nan=False),'custom-study.json')


def workspace(symbol):
    pages = ['Validation','Forward paper','Market checks','Custom test']
    choice = st.segmented_control('Research workspace',['Ridge blend','Live prices',*pages],default=pages[0],required=True,
                                  label_visibility='collapsed',key='v4_section')
    if choice=='Ridge blend':
        from dashboard.hybrid import research
        research()
    elif choice=='Live prices':
        from dashboard.hybrid import live
        live()
    elif choice==pages[0]:
        locked()
    elif choice==pages[1]:
        from dashboard.monitor import paper
        paper()
    elif choice==pages[2]:
        from dashboard.monitor import research
        research(symbol)
    else:
        custom()
