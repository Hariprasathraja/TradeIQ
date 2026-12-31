"""Decision review, model evidence and execution assumptions."""
from html import escape
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard.ui import stats,money,tone,AI,OVERVIEW,goto


def plot(fig,height=300):
    fig.update_layout(height=height,margin=dict(l=10,r=68,t=15,b=30),hovermode='x unified',
                      showlegend=False,plot_bgcolor='rgba(0,0,0,0)',paper_bgcolor='rgba(0,0,0,0)',
                      font=dict(color='#acbcd0',size=11),xaxis=dict(showgrid=False,rangeslider_visible=False),
                      yaxis=dict(side='right',gridcolor='#233045',zerolinecolor='#4a5b73'))
    st.plotly_chart(fig,theme=None,config={'displayModeBar':False})


def detail(p,rows,chosen,cfg,fresh):
    r = next(x for x in rows if x['symbol']==chosen)
    j = p.names.index(chosen)
    s = r['plan'] or r['scenario']
    st.html(f'<div class="split"><strong>{escape(chosen)} · {escape(r["sector"])}</strong>'
            f'<span class="badge caution">{r["status"] if fresh else "Stale scan"}</span></div>')
    st.write(r['reason'])
    st.caption(f"Model estimate {r['forecast']:+.2%} relative to the basket over ten sessions · Price {money(r['price'])} · ATR {money(r['atr'])} · {r['above']:+.1%} vs 200-day average")
    fig = go.Figure()
    days = p.dates[-90:]
    fig.add_candlestick(x=days,open=p.o[-90:,j],high=p.h[-90:,j],low=p.l[-90:,j],close=p.c[-90:,j],
                        increasing_line_color='#40dbae',decreasing_line_color='#fc8194',name=chosen)
    fig.add_scatter(x=days,y=p.ema[-90:,j],line=dict(color='#80a8f7',width=1.5),name='EMA 20')
    if s:
        fig.add_hrect(y0=s['low'],y1=s['high'],fillcolor='#8bb4ff',line_width=0,opacity=.16)
        for field,color in [('stop','#fc8194'),('target','#40dbae')]:
            fig.add_hline(y=s[field],line_width=1,line_color=color,line_dash='dot')
    plot(fig,270)
    st.caption('90 completed sessions · Blue line is EMA 20. Shading shows the reference opening band. Dotted lines show the hypothetical stop and target.')
    if s:
        label = 'Proposed paper order' if fresh and r['plan'] else 'What-if scenario · no entry'
        st.subheader(label)
        stats([('Opening range',f"{s['low']:,.2f}–{s['high']:,.2f}",'₹ per share',''),
               ('Stop',money(s['stop']),f"Modeled loss {money(s['loss'])}",'down'),
               ('Target',money(s['target']),f"Modeled gain {money(s['profit'])}",'up'),
               ('Size',str(s['qty'])+' shares',f"Net {s['rr']:.2f} to 1",'')])
        st.caption(f"At the high end of the band · Capital {money(s['basis'])} · Round trip at unchanged price {s['friction']:.2%} · Estimated loss if filled 5% below stop {money(s['gap'])}. Gap losses may be larger.")
        if not r['plan']:
            st.caption('Scenario uses standalone risk capacity. An actual paper reservation also needs sufficient portfolio cash and exposure room.')
    else:
        st.info('No order size available. Even one share would exceed a sizing limit or the price range is invalid.')
    with st.expander('Why this decision?'):
        st.write(f"The model learned from {r['cohorts']} non-overlapping periods of ten sessions each. The latest label ended {r['through']}. Its estimate is a relative return, not a probability of profit.")
        st.write('The model compares momentum, recent returns, downside deviation, volatility, distance to the recent high and long moving average, and volume. A robust ridge fit limits the effect of extreme outcomes.')
        for label,passed in r['checks'].items():
            st.text(('✓  ' if passed else '×  ')+label)
        if s:
            st.text(('✓  ' if r['forecast']>s['friction'] else '×  ')+'Relative estimate exceeds modeled round-trip cost')
        st.caption('Check results dates, large corporate actions, news and the current spread before interpreting any setup. No language model can authorize execution.')
    with st.container(horizontal=True):
        st.button('Open chart',on_click=goto,args=(OVERVIEW,chosen))
        st.button('AI research for this stock',on_click=goto,args=(AI,chosen))
    with st.expander('Issuer disclosures and quarterly results'):
        if st.button('Fetch NSE notices and earnings'):
            from dashboard.monitor import show_exchange
            from data.filings import exchange,income
            show_exchange(exchange(chosen))
            try:
                date,prior,details = income(chosen)
                st.caption(f'Yahoo reported figures · {date:%d %b %Y} · Verify against the issuer filing.')
                st.dataframe(pd.DataFrame(details).round(2),hide_index=True)
            except Exception:
                st.caption('No usable quarterly statement returned.')


def overview(p,rows,cfg,s,fresh):
    picks = [r for r in rows if r['plan']]
    regime = p.regime(-1)
    status = 'Review paused' if not fresh else 'Drawdown halt' if s['halted'] else 'No new entry' if not picks else f'{len(picks)} paper setups'
    description = {'Risk off':'No new entries. Existing holdings exit at the next open.',
                   'Defensive':'Downside resilience gets 70% weight. Half risk per entry, 40% exposure ceiling.',
                   'Trend':'Model score gets 65% weight. Standard risk per entry, 75% exposure ceiling.'}[regime]
    st.html(f'<div class="v4banner"><div><strong>{status}</strong><div>{description}</div></div>'
            f'<span class="badge caution">{regime}</span></div>')
    stats([('Market breadth',f'{p.breadth[-1]:.1%}',f"{round(p.breadth[-1]*len(rows))} of {len(rows)} above MA 200",''),
           ('Basket drawdown',f'{p.dd[-1]:.2%}','From 126-session peak','down'),
           ('Max entry risk',money(cfg.capital*cfg.risk*{'Trend':1,'Defensive':.5,'Risk off':0}[regime]),'At starting capital',''),
           ('Reserved risk',money(sum(r['plan']['loss'] for r in picks)) if fresh else 'Paused','New paper setups only','')])
    st.subheader('Decision queue')
    with st.expander('What blocked entries?'):
        eligible = [r for r in rows if all(r['checks'].values())]
        costs = [r for r in eligible if r['reason'].startswith('Estimated relative return ')]
        if not fresh:
            st.warning('Historical scan only. Entry decisions are paused.')
        st.write(f"{len(eligible)} of {len(rows)} passed all signal checks. The cost filter blocked {len(costs)}. Holdings or other portfolio checks accounted for {len(eligible)-len(costs)-len(picks)}.")
        if costs:
            st.write('**Rejected on estimated round-trip costs**')
            for r in costs:
                st.caption(f"{r['symbol']} · {r['reason']}")
        checks = [{'Check':k,'Stocks failing':sum(not r['checks'][k] for r in rows)} for k in rows[0]['checks']]
        st.dataframe(pd.DataFrame(checks).sort_values('Stocks failing',ascending=False),hide_index=True)
        st.caption('A stock may fail several checks. See Evidence → Strategy review for the effects of changing the cost filter.')
    default = next((r for r in rows if r['plan']),next((r for r in rows if r['scenario']),rows[0]))
    names = [r['symbol'] for r in rows]
    if 'desk_pick' in st.session_state and st.session_state.desk_pick in names:
        default = next(r for r in rows if r['symbol']==st.session_state.desk_pick)
    with st.container(horizontal=True):
        group = st.selectbox('Show',['Top eight','All stocks','Paper setup','Wait','Avoid','Held'],key='desk_filter')
        chosen = st.selectbox('Inspect stock',names,index=names.index(default['symbol']),key='desk_pick')
    subset = rows[:8] if group=='Top eight' else [x for x in rows if group=='All stocks' or group==x['status']]
    table = pd.DataFrame([{'Rank':x['rank'],'Stock':x['symbol'],'Decision':x['status'] if fresh else 'Stale',
                           'Close ₹':x['price'],'Day %':100*x['change'],'Model pp':100*x['forecast'],
                           'Sector':x['sector'],'Reason':x['reason']} for x in subset])
    if subset:
        ev = st.dataframe(table.round(2),hide_index=True,height=min(330,38+35*len(subset)),
                          on_select='rerun',selection_mode='single-row',key='rank_'+group,
                          column_config={'Stock':st.column_config.TextColumn(pinned=True)})
        if ev.selection.rows:
            i = ev.selection.rows[0]
            if i<len(subset) and st.session_state.get('last_row')!=(group,i):
                st.session_state.last_row = (group,i)
                st.session_state.next_symbol = subset[i]['symbol']
                st.rerun()
    else:
        st.info('No stocks in this group.')
    st.caption('Select a row or choose a stock above. Model pp is estimated excess return in percentage points. A rejected setup remains available for scenario analysis.')
    detail(p,rows,chosen,cfg,fresh)
    log = pd.DataFrame(rows)
    log.insert(0,'session',str(p.dates[-1].date()))
    if not fresh:
        log['status'] = 'Paused'
        log['plan'] = None
    st.download_button('Download full decision log',log.to_csv(index=False),'decision-scan.csv')


def evaluation(report):
    r = report['runs']
    st.subheader('Portfolio vs equal-weight buy and hold')
    if report['cleared']:
        st.info('Historical checks passed. Independent forward testing is still required.')
    else:
        st.warning('Historical checks failed. The strategy remains experimental.')
    if 'plan' in report:
        st.caption('The stock list, decision rules and pass criteria were fixed before downloading these histories. The model trains only on earlier bars of these stocks. Current survivors and overlapping calendar dates limit this test. Future returns are unknown.')
    else:
        st.caption('Each window starts from cash and ends at the same close. These overlapping historical runs use current survivors. They are development results. The cost filter was added after reviewing the baseline.')
    data = []
    for x in r:
        n = x['normal']
        series = pd.DataFrame(x['curve'])
        peak = series.passive.cummax().clip(lower=report['limits']['capital'])
        data.append({'Sessions':x['sessions'],'V5 net %':n['net'],
                     'Passive %':n['passive'],'Excess pp':n['excess'],'V5 DD %':n['drawdown'],
                     'Passive DD %':100*(1-series.passive/peak).max(),'Exposure %':100*series.exposure.mean(),
                     'Baseline %':x['baseline']['net'],
                     'Closed':n['closed'],'Costs ₹':n['costs'],'2× cost %':x['stress']['net'],
                     '2× passive %':x['stress']['passive'],'2× closed':x['stress']['closed']})
    st.dataframe(pd.DataFrame(data).round(2),hide_index=True)
    selected = st.radio('Sessions',[x['sessions'] for x in r],horizontal=True)
    x = next(z for z in r if z['sessions']==selected)
    df = pd.DataFrame(x['curve'])
    comparison = next(z for z in data if z['Sessions']==selected)
    st.caption(f"Maximum drawdown · V5 {comparison['V5 DD %']:.2f}% vs passive {comparison['Passive DD %']:.2f}% · Average V5 exposure {comparison['Exposure %']:.2f}%")
    fig = go.Figure()
    for k,color in [('passive','#92a9cf'),('equity','#37dcb0')]:
        fig.add_scatter(x=df.date,y=100*(df[k]/report['limits']['capital']-1),name=k,
                        mode='lines',line=dict(color=color,width=2))
    plot(fig)
    st.caption(f"{x['start']} to {x['end']} · Return % · Green V5 · Grey passive · Dates excluded including warmup {report['skipped']}")
    st.caption('Baseline omits the relative-return cost hurdle. Stress reruns the decisions with doubled charges, which can suppress all entries. The historical screen requires at least 20 exits, positive net and excess return, and no drawdown halt at both cost levels in each of three windows.')
    st.caption('Buy and hold allocates equal starting budgets to all 32 names, rounds down to whole shares and leaves unused cash idle. The two portfolios pay modeled entry and exit costs. Both start at the first open and liquidate at the last close.')
    with st.expander('Simulated transactions'):
        st.dataframe(pd.DataFrame(x['fills']),hide_index=True)
    st.caption('Costs include brokerage settings, modeled NSE delivery levies, GST, DP and slippage. Same-day exits use delivery assumptions. Opening gaps, taxes, changing tariffs and true fills can differ. Historical results cannot predict future profits.')
