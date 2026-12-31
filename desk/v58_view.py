"""Historical V5.8 evidence and allocation audit. No simulated or live orders."""
import json
import numpy as np
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v56_view import SCENARIOS
from desk.v58_study import read_results, REPORT, digest
from desk.v58_exit import EXIT

LABELS = {'V58':'V5.8','Basket':'Hold stocks','Matched':'Risk matched','ETF':'Hold ETF',
          'V57':'V5.7','Price':'No financials','Unguarded':'No defensive sales'}
COLORS = ['#37dcb0','#e1b16a','#c5a1fe','#8babf8']


def audit(p):
    with st.expander('Stock weights and financial data by date'):
        st.caption('Only annual signals apply to the continuous portfolio. Other dates show independent fresh starts. Targets precede rounding, previous positions and minimum trade limits.')
        day = st.selectbox('Signal close',[x['signal'] for x in p['audit']],key='v58_day')
        a = next(x for x in p['audit'] if x['signal']==day)
        kind = 'Annual review' if a['annual'] else 'Fresh start only'
        st.write(f"{kind} · Next execution {a['execution']} · Risk-matched stock budget {a['matched']:.1%}")
        rows = []
        for s in a['stocks']:
            rows.append({'Stock':s['symbol'],'Target':f"{s['target']:.1%}",
                'Quality':f"{s['quality']:.2f}" if s['end'] else 'Neutral',
                'Momentum':f"{s['momentum']:+.1%}",'Resilience':f"{s['resilience']:.2f}",
                'Score':f"{s['score']:.2f}",'Year end':s['end'] or 'Missing',
                ('Filing date' if p['region']=='US' else 'Assumed available'):s['available'] or '—',
                'Source':p['sources'][s['symbol']]})
        frame = pd.DataFrame(rows)
        st.dataframe(frame,hide_index=True,width='stretch',column_config={'Source':st.column_config.LinkColumn(display_text='Financials')})
        st.caption('Quality uses net income and operating cash flow divided by assets. Momentum averages six and twelve months excluding the latest month. Resilience rewards smaller losses. Scores range from zero to one.')
        st.download_button('Download target weights',frame.to_csv(index=False),f'v58-{day}-targets.csv','text/csv')
        for sector,pair in p['sectors'].items():
            st.caption(f"{sector} · {', '.join(pair)}")
        for s,reason in p['skipped'].items():
            st.caption(f'{s} · {reason}')


def exit_note(name):
    st.warning('The last close could not accommodate the full V5.8 sale under this volume limit. The headline return uses an estimated exit.')
    if not EXIT.exists():
        return
    try:
        extra = json.loads(EXIT.read_text())
        if extra['report']!=digest(REPORT) or name not in extra['panels']:
            return
        r = extra['panels'][name]
        if all(x['net'] is not None for x in r.values()):
            st.info(f"Separate check at base costs · Starting sales five sessions before the end gave {r['V58']['net']:+.2%} for V5.8, {r['Basket']['net']:+.2%} for holding stocks and {r['Matched']['net']:+.2%} for the risk-matched basket. The original check still failed.")
    except (OSError,ValueError,KeyError,TypeError):
        st.caption('Supplementary exit check unavailable.')


def view(chart):
    st.subheader('V5.8 · Stock selection and risk')
    try:
        data = read_results()
    except (OSError,KeyError,ValueError):
        st.error('The V5.8 study is incomplete or has changed. Verify the saved study before use.')
        return
    if not data['passed']:
        st.warning('V5.8 failed the consistency test. Paper reviews continue under the original V5.2 rules.')
    available = {n:p for n,p in data['panels'].items() if p['runs']}
    for n,p in data['panels'].items():
        if not p['runs']:
            st.warning(f'{n} had insufficient price history.')
    if not available:
        return
    st.caption('Historical simulations · Estimated trading and exit costs included · Indian figures may reflect later revisions. The US tests use filing dates. Stock selection and complete-history filters can bias results.')
    scenario = st.selectbox('Execution assumptions',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,key='v58_scenario')
    full = {n:p['runs'][scenario]['full'] for n,p in available.items()}
    size = len(full)
    higher = sum(f['V58']['net']>f['Basket']['net'] for f in full.values())
    lower = sum(f['V58']['dd']<f['Basket']['dd'] for f in full.values())
    benefit = sum(f['V58']['net']>f['Price']['net'] for f in full.values())
    passed = sum(p['passed'] for p in available.values())
    stats([('Higher return',f'{higher} / {size}','Vs holding stocks',''),
           ('Lower drawdown',f'{lower} / {size}','Vs holding stocks',''),
           ('Quality helped',f'{benefit} / {size}','Higher return with financials',''),
           ('All checks passed',f"{passed} / {len(data['panels'])}",'Five scenarios per basket','')])
    summary = []
    for name,f in full.items():
        row = {'Basket':name}
        for key in ('V58','Basket','Matched','ETF'):
            row[LABELS[key]] = f"{f[key]['net']:+.2%}"
            row[LABELS[key]+' DD'] = f"{f[key]['dd']:.2%}"
        summary.append(row)
    st.dataframe(pd.DataFrame(summary),hide_index=True,width='stretch')
    st.caption('Compare cumulative returns within each row. DD is the largest loss from a peak. The risk-matched basket starts with equal stock budgets. The higher-risk side is scaled down using the previous 126 sessions, before rounding. Realized risk may diverge.')
    left,right = st.columns(2)
    name = left.selectbox('Inspect basket',list(available),key='v58_panel')
    length = right.selectbox('Sessions per reset',['63','126','252'],key='v58_length')
    p = available[name]
    r = p['runs'][scenario]
    dates = p['dates']
    currency = '₹' if p['region']=='IN' else 'USD '
    st.markdown(f"**{name}** · {dates[0]} to {dates[-1]} · {p['etf']} · {currency}100,000 starting cash")
    minimum = min(a['covered'] for a in p['audit'])
    st.caption(f"Minimum financial coverage {minimum} of {len(p['symbols'])} stocks · Severe risk limits applied for {p['reduced']} of {len(dates)} sessions.")
    if p['region']=='IN':
        st.info('Provisional · Indian annual figures enter after a one-year delay. Original publication dates and later revisions could not be verified.')
    if not r['checks']['Financial coverage']:
        st.warning('Financial coverage fell below 75% on at least one date. Missing figures received a neutral score.')
    if r['full']['V58']['over_cap']:
        exit_note(name)
    if r['curves']:
        mode = st.radio('Chart',['Cumulative return','Drawdown'],horizontal=True,key='v58_chart')
        lines = []
        for (key,label),color in zip(LABELS.items(),COLORS):
            v = 1+np.asarray(r['curves'][key])
            if mode=='Drawdown':
                v = v/np.maximum.accumulate(np.maximum(1.,v))
            lines.append((label,100*(v-1),color))
        chart(dates,lines,255)
        st.caption(f'{mode} % · Green V5.8 · Gold hold stocks · Purple risk matched · Blue hold ETF')
    st.dataframe(pd.DataFrame([{'Approach':LABELS[k],'Return':f"{m['net']:+.2%}",
        'Max drawdown':f"{m['dd']:.2%}",'Est. costs':f"{currency}{m['fees']:,.2f}",
        'Fills before exit':m['fills'],'Exit over cap':'Yes' if m['over_cap'] else 'No'}
        for k,m in r['full'].items()]),hide_index=True,width='stretch')
    audit(p)
    window = r['windows'][length]
    count = len(window['rows'])
    st.markdown(f'**{count} separate {length}-session periods**')
    st.dataframe(pd.DataFrame([{'V5.8 compared with':LABELS[k],'Higher return':f"{v['wins']} / {count}",
        'Lower drawdown':f"{v['lower']} / {count}",'Both goals':f"{v['both']} / {count}"}
        for k,v in window['counts'].items()]),hide_index=True,width='stretch')
    with st.expander('Individual periods and CSV download'):
        rows = []
        for x in window['rows']:
            row = {'From':x['start'],'To':x['end']}
            for k,label in LABELS.items():
                row[label+' net %'] = round(100*x[k]['net'],2)
                row[label+' DD %'] = round(100*x[k]['dd'],2)
            rows.append(row)
        frame = pd.DataFrame(rows)
        st.dataframe(frame,hide_index=True,width='stretch')
        st.download_button('Download periods',frame.to_csv(index=False),f'v58-{name}-{length}-{scenario}.csv','text/csv')
    with st.expander('Pass criteria and execution assumptions'):
        st.write('Against each passive portfolio, require higher net returns and smaller drawdowns overall, 60% return wins and 50% joint wins per horizon. Require positive profit, sufficient financial coverage, fills and feasible final sales in all five scenarios.')
        st.dataframe(pd.DataFrame([{'Check':k,'Result':'Pass' if v else 'Fail'} for k,v in r['checks'].items()]),hide_index=True,width='stretch')
        st.caption('Indian delivery charges or USD 1 per fill, plus slippage and volume impact. No cash yield, personal taxes or currency conversion. Annual reallocation, with a 20% exposure cut during severe sustained market weakness.')
