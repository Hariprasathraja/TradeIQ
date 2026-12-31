"""Read-only V9.2 research in both recommendation views."""
import streamlit as st
from desk import v92_forward as fw

e, s = fw.e, fw.s
NAMES = {e.ADAPTIVE:'Adaptive ETFs only', e.MIX:'Hold ETF mix', e.FLAT:'Monthly ETF mix'}


@st.cache_resource
def watch():
    worker = fw.Watch()
    worker.resume()
    return worker


def label(name, axis):
    if name == e.HOLD and axis:
        return 'Hold NIFTYAXIS'
    return NAMES.get(name,name)


def results(report, diagnostic):
    selections = {'V9.2 and earlier versions · 2024–26':s.MAIN,
                  'ETF allocation · 2020–26':s.LONG, 'Axis funds · exploratory only':s.EXTERNAL}
    series = selections[st.selectbox('Comparison',list(selections),key='v92_panel')]
    axis = series == s.EXTERNAL
    if axis:
        st.warning('The Axis check failed the price validation on 23 July 2020. '
                   'This separate calculation omits the suspect session using later information. '
                   'It cannot count as validation.')
    case = 'Standard'
    if series == s.MAIN and st.checkbox('Require exact security IDs',key='v92_exact'):
        case = 'Exact only'
    windows = (diagnostic if axis else report)['panels'][series][case]['windows']
    a,b = st.columns([2,1],vertical_alignment='bottom')
    window = a.selectbox('Period',['Full',*sorted(k for k in windows if k!='Full')],key='v92_period')
    level = '2' if b.checkbox('Double costs',key='v92_cost') else '1'
    w = windows[window]
    books = w['costs'][level]['books']
    active = e.MODEL if series == s.MAIN else e.ADAPTIVE
    selected = books[active]
    diff = (selected['net']-books[e.FLAT]['net'])*100000
    st.caption(f"{w['first']} to {w['last']} · Starting with ₹1 lakh · Includes estimated trading and sale costs")
    st.write(f"{label(active,axis)} finished at ₹{(1+selected['net'])*100000:,.0f}. "
             + (f"That was ₹{abs(diff):,.0f} {'ahead of' if diff>0 else 'behind'} the monthly ETF mix."
                if abs(diff)>=.005 else 'That matched the monthly ETF mix.'))
    order = [e.MODEL, e.ADAPTIVE, e.HOLD, e.FLAT, e.MIX, 'V9.1','V9.0']
    st.dataframe([{'Portfolio':label(n,axis),'Net return':f"{books[n]['net']:+.2%}",
                   'Worst fall':f"{books[n]['dd']:.2%}",'Stock buys':books[n]['entries'],
                   'Orders':books[n]['trades'],'Costs':f"₹{books[n]['fees']:,.0f}"}
                  for n in order if n in books],width='stretch',hide_index=True)
    st.caption('Worst fall measures the largest drop from a previous daily peak. Both ETF mixes start '
               'with 85% equity, 10% gold and 5% cash. The monthly mix reviews these weights each month.')
    if series == s.MAIN:
        st.caption('At normal costs V9.2 earned more and fell less than NIFTYBEES in 22 of 23 overlapping '
                   'one-year windows, compared with 12 of 23 against the monthly mix. Five windows lost money. '
                   'These counts use standard filings. The dates were previously studied.')
    else:
        st.caption('ETF allocation only. These portfolios do not select individual stocks.')


def paper():
    worker = watch()
    rows = fw.read()
    completed = [r for r in rows if r['outcomes']]
    active = worker.active() and fw.trial.v70_monitor.enabled()
    st.markdown(f"**{len(completed)} of 6 monthly comparisons complete**")
    st.caption(('Running' if active else 'Paused') + ' · ' + worker.message)
    if rows and rows[-1]['policy']:
        plan = rows[-1]['policy']
        st.markdown(f"**Paper targets for the next month · {plan['day']} close**")
        cols = st.columns(3)
        for col, key, name in zip(cols,['equity','gold','cash'],['Equity','Gold','Cash']):
            col.metric(name,f"{plan[key]:.0%}")
        st.write(f"Equity passed {plan['equity_checks']} of 2 trend checks. Gold passed {plan['gold_checks']} of 2.")
        if plan['stock_limit']:
            st.write('Up to 10% of the total may move from NIFTYBEES to qualifying stocks.')
        else:
            st.write('No individual stock allocation. The equity target stays in NIFTYBEES.')
        st.dataframe([{'Trading cost':'Normal' if k=='1' else 'Double','Closed trades':v['n'],
                       'Beat ETF at both exit prices':v['wins'],
                       'Total vs ETF':f"₹{v['edge']:+,.0f}",'Stock check':'Pass' if v['passed'] else 'Fail'}
                      for k,v in plan['evidence'].items()],hide_index=True,width='stretch')
        st.caption('These are earlier V9.0 comparisons used for stock eligibility. Targets are paper research '
                   'and can differ from simulated fills. GOLDBEES is the gold fund.')
    if completed:
        level = '2' if st.checkbox('Double costs',key='v92_paper_cost') else '1'
        st.dataframe([{'Close':r['day'], **{label(n,False):f"{b['net']:+.2%}"
                       for n,b in r['outcomes'][level].items()}} for r in completed],
                     hide_index=True,width='stretch')
    st.caption('Each month uses fresh simulated cash of ₹1 lakh and includes final sale costs. '
               'Keep the dashboard running after 5 PM IST. Missed forecasts are skipped.')
    st.caption('Scheduled closes · '+' · '.join(fw.dates))


def show():
    with st.expander('V9.2 · Equity, gold and cash'):
        try:
            report, diagnostic = fw.load()
            st.markdown('**Paper research only · The monthly ETF mix did better in the main test**')
            st.caption('This study runs separately from your practice trade cards.')
            page = st.radio('View V9.2',['Results','Forward check','Rules'],key='v92_page',horizontal=True)
            if page=='Results':
                results(report,diagnostic)
            elif page=='Forward check':
                paper()
            else:
                st.write('At each month end, compare each ETF with its 200-session average and its price '
                         '126 sessions earlier. Each higher close earns one point.')
                st.dataframe([{'Equity points':n,'Equity':eq,'Gold if both gold checks pass':g,
                               'Gold otherwise':'10%'} for n,eq,g in [(2,'85%','10%'),(1,'70%','20%'),(0,'50%','25%')]],
                             width='stretch',hide_index=True)
                st.write('The rest stays in cash. With two equity points, up to 10% of the portfolio may '
                         'go to stocks if earlier matched trades show an advantage at both cost levels.')
                st.caption('Each cost test needs eight or more closed V9.0 trades from at least three entry '
                           'months in the prior year. A majority must beat the ETF under both exit timing '
                           'assumptions, with a positive total under each. Existing risk checks still apply.')
        except (ValueError, KeyError, TypeError, OSError):
            st.warning('V9.2 evidence unavailable. Check the registered files and local market archive.')
