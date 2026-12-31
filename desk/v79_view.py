"""Inspect V7.9 without changing either the original trial or its quote observers."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v79 as e, v79_study as primary, v79_india as supplement
from desk.v70_view import observer
from desk.v77_view import watch
from desk.v74_view import guidance
from desk import v70_monitor, v77_monitor

INDIA = 'NIFTYBEES · archive replay'
US = ('SPY','DIA','QQQ')
COLORS = ('#3AD9AF','#92A8FF','#EFB662','#DE85B5')


def comparison(panels,mode,other):
    rows = []
    for name,panel in panels.items():
        for year,group in panel['scenarios'][mode]['windows'].items():
            a,b = group[e.BOOKS[0]],group[other]
            result = e.compare(group,other)
            rows.append({'Market':name,'Period':year+'–'+str(int(year)+1),
                'Valid':result['valid'],'Higher return':result['ahead'],'Lower drawdown':result['safer'],
                'Both':result['both'],'Both and profitable':result['passed'],
                'V7.9 net %':100*a['net'],'Control net %':100*b['net'],
                'V7.9 drawdown %':100*a['dd'],'Control drawdown %':100*b['dd']})
    return pd.DataFrame(rows)


def table(group):
    return pd.DataFrame([{'Portfolio':b,'Net %':100*group[b]['net'],'Max drawdown %':100*group[b]['dd'],
        'Costs':group[b]['fees'],'Fills':group[b]['trades'],'Equity exposure %':100*group[b]['exposure'],
        'Valid':group[b]['valid']} for b in e.BOOKS]).round(2)


@st.fragment(run_every='60s')
def progress():
    try:
        paper = observer()
        state = v70_monitor.read()
        status,detail = guidance(state,primary.ist_now(),paper.active())
        rows = v77_monitor.records()
        good,label = v77_monitor.status(rows)
        st.caption(f"Original V7.0 trial · {status} · {len(state['curve'])} / 252 sessions · {detail}")
        st.caption(f"V7.7 quotes · {good} / 21 on time · {label} · "+(
            watch().message if paper.active() and watch().active() else 'Reviews paused'))
    except (KeyError,OSError,ValueError,TypeError) as exc:
        st.warning(f'Original reviews unavailable. {exc}')


def view(chart):
    st.subheader('V7.9 · Adaptive ETF exposure')
    try:
        main = primary.read()
        extra = supplement.read()
    except (ValueError,KeyError,TypeError,OSError) as exc:
        st.error(f'Cannot verify the saved V7.9 study. {exc}')
        return
    st.warning('Research only. The strategy failed the consistency test. Existing paper allocations remain unchanged.')
    progress()
    us = {s:main['panels'][s] for s in US}
    india = {INDIA:extra['replay']}
    panels = {**india,**us}
    st.markdown('**Two-year comparisons**')
    left,right = st.columns(2)
    mode = left.selectbox('Execution',list(e.MODES),key='v79_mode')
    other = right.selectbox('Compare V7.9 with',e.BOOKS[1:],key='v79_other')
    fresh = comparison(us,mode,other)
    repeated = comparison(india,mode,other)
    stats([(field,f"{int(fresh[field].sum())} / {len(fresh)}",'US · pre-2005','')
            for field in ('Higher return','Lower drawdown','Both','Both and profitable')])
    st.caption('SPY, DIA and QQQ use dates outside the earlier documented tests. Fund histories overlap. “Both and profitable” also requires a positive net return. The Indian replay uses previously studied dates.')
    st.markdown('**Full-period results**')
    key = st.selectbox('Market',list(panels),key='v79_market')
    row = panels[key]['scenarios'][mode]
    full = row['full']
    a,b = full['Adaptive'],full[other]
    currency = 'INR' if key==INDIA else 'USD'
    st.caption(f"{a['first']} to {a['last']} · {a['sessions']} sessions · Costs in {currency} · Returns include modeled exit charges")
    stats([('V7.9 net return',f"{a['net']:+.2%}",'Cumulative',''),
           ('Net gap',f"{100*(a['net']-b['net']):+.2f} pp",other,''),
           ('V7.9 drawdown',f"{a['dd']:.2%}",'Maximum loss from peak',''),
           ('Drawdown saved',f"{100*(b['dd']-a['dd']):+.2f} pp",other,'')])
    if key==INDIA:
        st.info('Supplementary India replay. Five dates use archived NSE data. The original India files failed validation. No verified 2003–04 Indian ETF series was available.')
    st.dataframe(table(full),hide_index=True,width='stretch')
    if mode=='Base':
        display = st.radio('Base path',['Net return %','Drawdown %'],horizontal=True,key='v79_path')
        amount = 100000 if key==INDIA else 10000
        chart([r[0] for r in a['curve']],[(name,[100*(r[1]/amount-1 if display=='Net return %' else -r[2])
              for r in full[name]['curve']],color) for name,color in zip(e.BOOKS,COLORS) if name in ('Adaptive',other)],285)
        with st.expander('Inspect simulated trades'):
            fills = pd.DataFrame(a['fills'])
            st.caption('Signal date precedes execution. Units and prices are adjusted. The last five sessions are reserved for liquidation.')
            st.dataframe(fills.round(4),hide_index=True,width='stretch')
            st.download_button('Download V7.9 fills',fills.to_csv(index=False),'v79-fills.csv','text/csv')
    st.markdown('**Each two-year reset**')
    selected = repeated if key==INDIA else fresh[fresh.Market==key]
    st.dataframe(selected.drop(columns=['Market','Valid','Higher return','Lower drawdown']).round(2),
                 hide_index=True,width='stretch')
    st.download_button('Download all comparison windows',pd.concat([fresh,repeated]).to_csv(index=False),
                       'v79-windows.csv','text/csv')
    with st.expander('Rules, costs and missing data'):
        st.write('V7.9 invests 20% to 100% in one equity ETF and holds the rest in cash. It checks trend, recent peak loss and downside volatility. It reviews every fifth session and on regime changes. After entry it requires at least eight percentage points of drift and a risk estimate greater than twice modeled round-trip costs.')
        st.write('US runs start with $10,000 and Indian runs with ₹100,000. Cash earns zero. The model uses split and dividend adjusted units, prior-close orders and trailing volume limits. The base case fills at the next open. Stress tests double costs, delay fills to the close or tighten participation. Personal taxes and currency conversion are excluded.')
        st.caption('The unfiltered strategy still pays all modeled trading costs. It skips the drift and cost thresholds. The 70% control buys once and lets the weights drift.')
        for name in ('Nifty early','Nifty recent'):
            st.caption(name+' · '+main['panels'][name]['error'])
        for change in extra['edits']:
            st.markdown(f"[NSE record for {change['date']}]({change['source']})")
        st.caption('The original decision requires positive returns, strict outperformance and lower drawdowns across every full run and every two-year window in all five settings. An unavailable period precludes a pass.')
