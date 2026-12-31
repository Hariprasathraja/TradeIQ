"""Read-only comparison and distinct audit preview for delayed sessions."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v56_view import SCENARIOS
from desk.v64_view import metric
from desk.v63_view import progress
from desk.v67 import LABELS,CONTROLS,outcome
from desk.v67_reviews import primary,shadow,last_audit,ist_now,latest
from desk import v67_study,v67_history,v67_audit


def gap_view(w,other):
    st.markdown('**Paper accounts · recorded closes**')
    _,main = w.db.read(primary.KEY)
    _,trial = other.db.read(shadow.KEY)
    if not main or not trial:
        st.info('Open the paper accounts to check their status.')
        return
    primary.forward_evidence.verify(main)
    shadow.verify(trial)
    expected = str(latest(ist_now()).date())
    delayed = min(main['last'],trial['last'])<expected
    if delayed:
        st.warning(f"Latest regular close expected {expected}. V5.2 recorded through {main['last']}. V5.9 recorded through {trial['last']}. Late estimates are excluded from both records.")
    progress(w,other)
    st.caption(f'V5.2 · {w.message}   |   V5.9 · {other.message}')
    with st.expander('NSE gap checks and late estimates',expanded=delayed):
        for name in ('primary','shadow'):
            latest_check = last_audit(name)
            if latest_check:
                st.caption(f"{name.title()} data check · {latest_check['through']} · {len(latest_check['events'])} reconciled bars")
                if latest_check['events']:
                    st.dataframe(table(latest_check['events']),hide_index=True,width='stretch')
        audit = v67_audit.read()
        accounts = audit['accounts']
        recovery = accounts['primary']['result']
        st.markdown('**December 21–24, 2026 · historical replay only**')
        st.caption('Uses standing orders and exits only. No backdated trading signals. These values are estimates after modeled exit costs, separate from the recorded paper accounts.')
        st.dataframe(table(accounts['primary']['audit']['events']),hide_index=True,width='stretch')
        net = recovery['net']
        rows = [{'Account':'V5.2','Estimated value ₹':round(net['total'],2),
            'Hold index ₹':round(net['passive'],2),'Difference ₹':round(net['total']-net['passive'],2)}]
        for key,p in accounts['shadow']['result'].items():
            a,b = (p['values'][k]['net'] for k in ('V5.9','Buy and hold'))
            rows.append({'Account':'V5.9 · '+key,'Estimated value ₹':round(a,2),
                'Hold index ₹':round(b,2),'Difference ₹':round(a-b,2)})
        st.dataframe(rows,hide_index=True,width='stretch')
        st.caption('The saved December 18 volume is retained. December 21 uses NSE volume. Missing rows require two matching provider anchors and a continuous exchange price history. Inconsistent quotes stop the review.')
        st.download_button('Export December reconciliation',v67_audit.OUT.read_bytes(),
                           'December-reconciliation.json','application/json')


def table(events):
    return [{'Session':e['day'],'Symbol':e['symbol'],'Source':e['origin'],'Open ₹':round(e['values']['Open'],2),
        'Close ₹':round(e['values']['Close'],2),'Volume used':int(e['values']['Volume']),
        'NSE volume':e['exchange_volume']} for e in events]


def view(chart,w,other):
    st.subheader('V6.7 · Market data and rebalancing costs')
    try:
        gap_view(w,other)
    except (OSError,KeyError,ValueError) as e:
        st.error(f'Cannot verify paper evidence. {e}')
    try:
        data = v67_study.read()
        history = v67_history.verified()
    except (OSError,KeyError,ValueError) as e:
        st.error(f'Research evidence unavailable. {e}')
        return
    panels = {**data['panels'],**history['corrected']}
    main = {k:v for k,v in panels.items() if v['complete']}
    extra = {'Reconstructed · '+k:v for k,v in history['diagnostics'].items()}
    extra.update({'Five years · '+k:v for k,v in data['previous'].items()})
    st.subheader('Does trading less often help?')
    st.caption('Start with ₹1 lakh targeting 50% NIFTYBEES, 20% gold and 30% equal-weight stocks. Check the ETF mix every 126 sessions. When gold drifts eight percentage points inside the ETF budget, correct half the drift. Quarterly review corrects the full drift every 63 sessions if needed.')
    st.info('Research only. Semiannual review failed the consistency tests. Both paper strategies retain their original trading rules.')
    i = st.radio('Execution assumptions',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,
                 horizontal=True,key='v67_setting')
    runs = [p['runs'][i] for p in main.values()]
    def wins(b):
        return sum(all(outcome(r['full']['Half'],r['full'][b])) for r in runs)
    def count(x):
        return f'{x} / {len(runs)}'
    stats([('Four-year baskets',f'{len(runs)} / {len(panels)}','Complete after ETF checks',''),
           ('Lower costs',count(sum(r['cheaper'] for r in runs)),'Compared with quarterly',''),
           ('Beat index',count(wins('ETF')),'Higher return and lower drawdown',''),
           ('Beat quarterly',count(wins('Quarterly')),'Higher return and lower drawdown','')])
    st.caption('Cumulative return after modeled costs / maximum drawdown. Four of the six complete baskets share the latest market period. Cost changes include liquidation. Negative values indicate savings.')
    def row(k,p):
        r = p['runs'][i]
        f = r['full']
        return {'Basket':k,**{LABELS[a]:metric(f[a]) for a in ('Half','Quarterly','Passive','ETF')},
                'Cost change ₹':round(f['Half']['fees']-f['Quarterly']['fees'],2)
                 if f['Half']['feasible'] and f['Quarterly']['feasible'] else None}
    st.dataframe([row(k,p) for k,p in main.items()],width='stretch',hide_index=True)
    with st.expander('Restored histories, earlier tests and exclusions'):
        st.caption('The 2019 test uses four exchange-verified ETF unit corrections. Five reconstructed baskets and four older five-year comparisons below are outside the main counts. Large price moves require matching open and close ratios in the exchange archive.')
        st.dataframe([row(k,p) for k,p in extra.items()],width='stretch',hide_index=True)
        st.markdown('**V6.6 two-year checks with discontinued listings**')
        st.caption('The original 2022 B and C portfolios now include Mindtree and HDFC Ltd histories. Mindtree was too expensive for the initial allocation. Successor prices approximate fractional entitlements. Later demergers still block the four-year comparison.')
        st.dataframe([{'Basket':key,**{LABELS[a]:metric(p['runs'][i]['full'][a]) for a in ('Quarterly','Passive','ETF')}}
                      for key,p in history['shorter'].items()],width='stretch',hide_index=True)
        st.dataframe([{'Basket':k,'Security':s,'Issue':reason} for k,p in panels.items()
                      for s,reason in p['issues'].items()],hide_index=True,width='stretch')
        for k,v in history['excluded'].items():
            st.caption(k+' · '+v)
    key = st.selectbox('Inspect a basket',[*main,*extra],key='v67_basket')
    p = {**main,**extra}[key]
    if key in extra:
        st.caption('Supplementary only. Excluded from the main counts.')
    r = p['runs'][i]
    dates = p['dates'][p['start']:]
    st.caption(f'Cumulative net return (%) · {dates[0]} to {dates[-1]}')
    lines = [(LABELS[a],[100*x for x in r['curves'][a]],color)
             for a,color in zip(('Half','Quarterly','Passive','ETF'),('#37dcb0','#c5a1fe','#e1b16a','#8babf8'))
             if a in r['curves']]
    if lines:
        chart(dates,lines)
    st.dataframe([{'Portfolio':LABELS[k],'Return / drawdown':metric(v),'Costs ₹':round(v['fees'],2),
        'Rebalance orders':v['rebalances'],'Traded ₹':round(v['traded'],2),'Fills':v['fills']}
        for k,v in r['full'].items()],hide_index=True,width='stretch')
    st.caption('Whole shares, volume caps, impact, slippage and estimated trading charges through liquidation. Gold uses an equity ETF fee estimate. Personal taxes are excluded.')
    b = st.selectbox('Compare semiannual review against',CONTROLS,format_func=LABELS.get,key='v67_benchmark')
    rows,periods = [],[]
    for h,x in r['windows'].items():
        c = x['counts'][b]
        rows.append({'Sessions':int(h),'Starts':c['total'],'Higher return':c['higher'],
            'Lower drawdown':c['lower'],'Both':c['both'],'Invalid':c['invalid'],'Pass':c['passed']})
        for d in x['rows']:
            periods.append(dict(basket=key,assumptions=SCENARIOS[i],sessions=int(h),start=d['start'],end=d['end'],
                **{f'{a}_{field}':d[a][field] for a in ('Half',b) for field in ('net','dd','fees','feasible')}))
    st.dataframe(rows,hide_index=True,width='stretch')
    st.caption('Starts are 252 sessions apart. Two- and three-year windows overlap. Each horizon needs 60% return wins, 50% joint wins and no invalid cases. Each full run needs positive returns, lower costs than quarterly and both wins against all controls.')
    st.download_button('Export holding periods',pd.DataFrame(periods).to_csv(index=False),f'v67-{key}-{i}-{b}.csv')
