"""Compare paper results with passive ETFs and inspect the separate V7.4 study."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v74 as study, v74_extra, v70_monitor
from desk.v70_forward import FIRST, CHECKS, ist_now
from desk.v67_feed import latest
from desk.v70_view import SCENARIOS, COLORS, metric, forward, observer, gap_view
from desk.v71_view import pp
from desk.v74 import LABELS, summary

SAMPLES = {'New':'New stocks · original','Archive':'New stocks · archive checks',
           'Prior':'Previous 15 baskets','Crash':'Earlier crash sample'}


def paper_rows(state):
    rows = []
    curve = state['curve']
    for n in sorted({len(curve),*[c for c in CHECKS if c<=len(curve)]}-{0}):
        path = curve[:n]
        last = path[-1]
        a,b = [last['values'][k] for k in ('V70','Matched')]
        valid = all(r['values'][k]['valid'] for r in path for k in ('V70','Matched'))
        late = sum(r['late'] for r in path)
        def ratio(k):
            if n>=21 and valid:
                return study.risk([r['values'][k]['ret'] for r in path])['sortino']
        rows.append({'Sessions':n,'Through':last['date'],
            'Record':'Invalid' if not valid else 'Includes late data' if late else 'On time',
            'V7.0 net':a['ret'] if valid else None,'70/30 net':b['ret'] if valid else None,
            'Net gap (pp)':100*(a['ret']-b['ret']) if valid else None,
            'Drawdown saved (pp)':100*(b['dd']-a['dd']) if valid else None,
            'V7.0 Sortino':ratio('V70'),'70/30 Sortino':ratio('Matched')})
    return rows


def guidance(state,now,active):
    n = len(state['curve'])
    if n==CHECKS[-1]:
        return 'Complete','All 252 sessions recorded.'
    if not active:
        return 'Review off','Check the paper controls below and the last worker message.'
    expected = str(latest(now).date())
    if state['last']<expected and expected>=FIRST:
        from desk.trial_health import pending_message
        try:
            message = pending_message(state,now,expected)
            if message:
                return message
        except (OSError,ValueError,TypeError,KeyError,IndexError):
            return 'Close pending','Could not reproduce the separate quote verification. Check the paper review history.'
        return 'Close pending',f'Waiting for verified prices through {expected}. Keep the server online.'
    if not n:
        return 'Review on',f'First eligible session {FIRST}. No fills or measured returns yet.'
    if state.get('observations') and 'price_review' in state['observations'][-1]:
        return 'Recorded '+state['last'],'Missing ETF data was recovered from verified records. See V7.6 for details.'
    if state.get('observations') and 'volume_review' in state['observations'][-1]:
        return 'Recorded '+state['last'],'Verified NSE traded volume used. The original Yahoo sample is saved in the review history.'
    return 'Recorded '+state['last'],'The latest expected close is recorded. No action needed today.'


@st.fragment(run_every='60s')
def paper(chart):
    try:
        worker = observer()
        x = v70_monitor.read()
        n = len(x['curve'])
        target = next((c for c in CHECKS if n<c),CHECKS[-1])
        status,message = guidance(x,ist_now(),worker.active())
        st.markdown('**V7.0 paper review**  ·  '+status)
        st.caption(message+'  ·  '+worker.message)
        st.progress(n/target,text=f'{n} of {target} sessions · {sum(r["late"] for r in x["curve"])} late · {len(x["fills"])} simulated fills across all books')
        st.caption('Keep the PC awake, online and the dashboard server running after 5 PM IST until the close is recorded. Checks run every 15 minutes on trading days. After restarting, open Portfolio desk once. This panel refreshes every minute.')
        rows = paper_rows(x)
        if rows:
            frame = pd.DataFrame(rows)
            for col in ['V7.0 net','70/30 net']:
                frame[col] = frame[col].map(lambda v:'—' if pd.isna(v) else f'{v:+.2%}')
            st.dataframe(frame.round(3),hide_index=True,width='stretch')
            st.caption('The latest session and completed checkpoints compare the locked portfolio with passive 70/30. Sortino starts at 21 sessions. Late observations disqualify a clean timing assessment.')
        with st.expander('Paper controls, targets and all benchmarks'):
            forward(chart)
    except (KeyError,ValueError,OSError) as exc:
        st.error(f'Cannot verify paper evidence. {exc}')


def export(windows):
    rows = []
    for k,x in windows.items():
        for i,run in enumerate(x['runs']):
            for m,r in run['full'].items():
                rows.append(dict(basket=k,execution=SCENARIOS[i],model=LABELS[m],
                    signal=x['signal'],entry=x['dates'][0],end=x['dates'][-1],
                    selected=' | '.join(x['selected'].get(m,[])),issues=str(x['issues']),
                    **{a:v for a,v in r.items() if a!='attribution'},**r.get('attribution',{})))
    return pd.DataFrame(rows).to_csv(index=False)


def inspect(chart,windows,i,b):
    left,right = st.columns(2)
    k = left.selectbox('Basket',list(windows),key='v74_basket')
    mode = right.radio('Chart',['Net return','Drawdown'],horizontal=True,key='v74_chart')
    x = windows[k]
    run = x['runs'][i]
    st.caption(f"Signal {x['signal']} · {x['dates'][0]} to {x['dates'][-1]} · Percent of capital")
    if x['issues']:
        st.warning('Missing signal data. '+', '.join(f'{s} · {e}' for s,e in x['issues'].items()))
    elif x['errors']:
        st.warning(str(x['errors']))
    def line(c):
        nav = pd.Series([1.,*[1+z for z in c]])
        return (100*(nav/nav.cummax()-1 if mode=='Drawdown' else nav-1)).tolist()
    series = [(LABELS[m],line(run['curves'][m]),color)
              for m,color in zip(dict.fromkeys(['Filter',b,'Matched','Trend','ETF']),COLORS)
              if m in run['curves']]
    if series:
        chart([x['signal'],*x['dates']],series)
    r = run['full']['Filter']
    if 'attribution' in r:
        a = r['attribution']
        st.markdown('**What changed versus passive 70/30**')
        stats([(title,f"₹{a[key]:+,.2f}",note,'') for title,key,note in [
            ('Stocks','stock','Gross profit or loss'),('Index difference','index','Change in Nifty P&L'),
            ('Cost difference','costs','Negative means extra cost'),('Net difference','delta','Gold allocation unchanged')]])
    if not x['issues']:
        picks = x['selected']['Filter']
        st.caption(f"{70-4*len(picks)}% index · 30% gold · {4*len(picks)}% stock targets · {x['down_days']} prior index down days. Rejected slots stay in NIFTYBEES.")
        if x['audit']:
            st.dataframe([{'V7.3 pick':a['symbol'],'Average advantage on down days (bp)':
                round(10000*a['edge'],2) if a['edge'] is not None else None,
                'V7.4 target':'4% stock' if a['keep'] else 'Keep in index'} for a in x['audit']],
                hide_index=True,width='stretch')


def view(chart,w,other):
    st.subheader('V7.4 · Stock selection and downside risk')
    paper(chart)
    st.divider()
    try:
        doc = study.read()
        checks = v74_extra.read()['windows']
    except (KeyError,ValueError,OSError) as exc:
        st.error(f'Cannot verify V7.4 study. {exc}')
        return
    st.markdown('**Historical test · 252 sessions**')
    if not doc['passed']:
        st.warning('V7.4 missed the consistency requirements. The V7.0 paper portfolio remains unchanged.')
    st.caption('V7.4 keeps a V7.3 stock only if it beat NIFTYBEES on average on prior index down days. It requires at least 20 down days in 126 returns. Unused stock slots stay in the index.')
    left,right = st.columns(2)
    key = left.selectbox('Evidence',list(SAMPLES),format_func=SAMPLES.get,key='v74_sample')
    b = right.selectbox('Compare V7.4 with',['Matched','ETF','Trend'],format_func=LABELS.get,key='v74_bench')
    i = st.radio('Execution assumptions',range(4),format_func=SCENARIOS.__getitem__,horizontal=True,key='v74_cost')
    windows = {**doc['New'],**checks} if key=='Archive' else doc[key]
    c = summary(windows,i,b)
    n = len(windows)
    stats([('Valid comparisons',f"{n-c['invalid']} / {n}",'Planned baskets','')]+[
        (title,f'{c[k]} / {n}',LABELS[b],'') for title,k in [
        ('Higher return','higher'),('Lower drawdown','lower'),('Both improved','both')]])
    st.caption(f"{len(set(x['signal'] for x in windows.values()))} entry dates · {c['invalid']} unavailable · {c['ties']} ties · {c['positive']} positive among valid pairs. Missing results and ties count as misses.")
    st.caption(f"Median net gap {pp(c['gap'])} pp · Drawdown saved {pp(c['saved'])} pp · Higher Sortino in {c['better']} of {c['ratios']} defined pairs. Medians use valid pairs.")
    st.caption({'New':'80 newly screened stocks on previously studied dates. Four provider histories were unavailable.',
        'Archive':'Diagnostic only. Archive checks restored 2021 B and 2024 B. JSWISPL and OCCL remain unresolved.',
        'Prior':'Reused V7.3 baskets including archive checks. These results are exploratory.',
        'Crash':'Two earlier baskets shared the same 2020 crash. The full year is shown.'}[key])
    st.dataframe([{'Basket':k,**{LABELS[m]:metric(run[m]) for m in LABELS},
        'V7.4 Sortino':run['Filter'].get('sortino'),'Benchmark Sortino':run[b].get('sortino')}
        for k,x in windows.items() for run in [x['runs'][i]['full']]],hide_index=True,width='stretch')
    st.caption('Each result shows net return / maximum drawdown. Sortino uses the mean daily return and downside deviation below zero, annualized over 252 sessions. Higher is better.')
    inspect(chart,windows,i,b)
    with st.expander('Costs, methods and downloads'):
        st.dataframe([{'Execution':label,'Valid':n-r['invalid'],'Positive':r['positive'],
            'Higher return':r['higher'],'Lower drawdown':r['lower'],'Both':r['both'],
            'Net gap (pp)':pp(r['gap']),'Drawdown saved (pp)':pp(r['saved'])}
            for j,label in enumerate(SCENARIOS) for r in [summary(windows,j,b)]],hide_index=True,width='stretch')
        st.caption('₹1 lakh per basket. Modeled fees, slippage, volume limits, impact and liquidation. Exact brokerage and personal taxes excluded. All eight new baskets must be valid and profitable in all scenarios with 60% higher return and 50% joint wins against both ETF benchmarks. Only original results count.')
        st.download_button('Export comparison',export(windows),'v74-'+key+'.csv','text/csv')
        st.download_button('Download research plan',study.PLAN.read_bytes(),study.PLAN.name,'application/json')
    with st.expander('Earlier paper accounts and data gaps'):
        try:
            gap_view(w,other)
        except (KeyError,ValueError,OSError) as exc:
            st.error(f'Cannot verify earlier accounts. {exc}')
