"""V7.5 findings and dashboard-only quote diagnostics."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v75 as study, v75_extra as extra, v75_quotes as quotes, v70_monitor
from desk.v74_view import paper
from desk.v70_view import observer, SCENARIOS, COLORS, gap_view, metric
from desk.v71_view import pp
from desk.v75 import LABELS, summary


@st.cache_data(ttl=900,max_entries=2,show_spinner=False)
def check_quotes(receipt,day):
    x = v70_monitor.read()
    if x['receipt']!=receipt:
        raise ValueError('Review updated. Refresh this page.')
    return quotes.snapshot(x,day)


@st.fragment(run_every='60s')
def diagnostics():
    try:
        x = v70_monitor.read()
        w = observer()
        d = quotes.pending(x,quotes.ist_now())
        if d is None or not w.active() or not w.message.startswith('Conflicting NSE'):
            return
        result = check_quotes(x['receipt'],d)
        rows = result['rows']
        bad = [r for r in rows if r['Status']!='Matched']
        if not bad:
            st.info('Quote comparison now agrees. The paper review must still verify the full session.')
            return
        volumes = sum(r['Status']=='Volume conflict' for r in rows)
        st.warning(f"{result['day']} · {len(bad)} of {len(rows)} quotes need verification. {volumes} have matching prices but different volumes. No fills recorded for this session.")
        with st.expander('Check the conflicting quotes'):
            st.caption('Separate read-only comparison at '+result['observed'][:19]+' IST. Volume difference is Yahoo minus NSE. Volume-only differences require three matching exchange reports and consistent adjusted prices. Automatic retries continue on eligible evenings.')
            st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
            st.download_button('Export quote check',pd.DataFrame(rows).to_csv(index=False),
                               'quotes-'+result['day']+'.csv','text/csv')
    except (KeyError,ValueError,OSError,RuntimeError) as exc:
        st.caption(f'Quote diagnostic unavailable. {exc}')


def common(windows,i):
    pairs = [x['runs'][i]['full'] for x in windows.values() if all(
        x['runs'][i]['full'][k]['feasible'] for k in ('Matched','Filter','Cap','Focus'))]
    rows = []
    for m in ['Filter','Cap','Focus']:
        if not pairs:
            break
        def avg(field):
            return round(sum(r[m]['attribution'][field] for r in pairs)/len(pairs),2)
        rows.append({'Strategy':LABELS[m],'Baskets':len(pairs),'Gross stocks ₹':avg('stock'),
            'Nifty change ₹':avg('index'),'Cost difference ₹':avg('costs'),
            'Net vs 70/30 ₹':avg('delta')})
    return rows


def export(windows):
    return pd.DataFrame([dict(basket=k,signal=x['signal'],entry=x['dates'][0],end=x['dates'][-1],
        model=LABELS[m],execution=SCENARIOS[i],targets=' | '.join(x['selected'].get(m,[])),
        issues=str(x['issues']),**{a:b for a,b in r.items() if a!='attribution'},**r.get('attribution',{}))
        for k,x in windows.items() for i,run in enumerate(x['runs'])
        for m,r in run['full'].items()]).to_csv(index=False)


def inspect(chart,windows,i,b):
    left,right = st.columns(2)
    options = sorted(windows,key=lambda k:not windows[k]['runs'][i]['full']['Focus']['feasible'])
    k = left.selectbox('Inspect a basket',options,key='v75_basket')
    mode = right.radio('Chart',['Net return','Drawdown'],horizontal=True,key='v75_chart')
    x = windows[k]
    run = x['runs'][i]
    st.caption(f"Signal {x['signal']} · {x['dates'][0]} to {x['dates'][-1]} · Percent")
    def line(path):
        p = pd.Series([1.,*[1+r for r in path]])
        return (100*(p/p.cummax()-1 if mode=='Drawdown' else p-1)).tolist()
    series = [(LABELS[m],line(run['curves'][m]),color)
              for m,color in zip(dict.fromkeys(['Focus',b,'Matched','Filter','Cap','ETF']),COLORS)
              if m in run['curves']]
    if series:
        chart([x['signal'],*x['dates']],series)
    if x['issues']:
        st.warning('Signal unavailable. '+', '.join(f'{s} · {msg}' for s,msg in x['issues'].items()))
        return
    for model,msg in x['errors'].items():
        st.caption(f'{LABELS[model]} unavailable · {msg}')
    picks = x['selected']['Focus']
    st.markdown(f'**V7.5 targets**  ·  {70-4*len(picks)}% Nifty  ·  30% gold  ·  {4*len(picks)}% stocks')
    if x['audit']:
        st.caption('Each period shows the stock return minus the index return in percentage points, oldest first. Ties in the count of wins follow the original rank.')
        st.dataframe([{'Stock':r['symbol'],'Wins':r['wins'],'Target':'4%' if r['symbol'] in picks else 'Index',
            **{f'Period {j+1}':pp(edge) for j,edge in enumerate(r['edge'])}} for r in x['audit']],
            hide_index=True,width='stretch')
    else:
        st.caption('No stocks qualified under V7.4. The passive mix remains in place.')


def view(chart,w,other):
    st.subheader('V7.5 · When to replace index holdings')
    paper(chart)
    diagnostics()
    with st.expander('Earlier paper accounts and recorded closes'):
        try:
            gap_view(w,other)
        except (KeyError,ValueError,OSError) as exc:
            st.error(f'Cannot verify earlier accounts. {exc}')
    st.divider()
    try:
        doc = study.read()
        checks = extra.read()['windows']
    except (KeyError,ValueError,OSError) as exc:
        st.error(f'Cannot verify V7.5 results. {exc}')
        return
    st.markdown('**Historical test · 110 stocks across four entry dates**')
    if not doc['passed']:
        st.warning('V7.5 missed the consistency requirements. The V7.0 paper targets remain locked.')
    st.caption('V7.5 considers only V7.4 picks that beat NIFTYBEES in at least four of six prior 21-session periods. It takes up to two with the most wins. Each stock gets 4%, gold stays at 30% and the rest stays in NIFTYBEES.')
    left,right = st.columns(2)
    evidence = left.radio('Price history',['Original','With archive checks'],horizontal=True,key='v75_sample')
    b = right.selectbox('Compare V7.5 with',['Matched','ETF','Filter','Cap'],format_func=LABELS.get,key='v75_bench')
    i = st.radio('Execution assumptions',range(4),format_func=SCENARIOS.__getitem__,horizontal=True,key='v75_cost')
    windows = dict(doc['windows'])
    if evidence!='Original':
        windows.update(checks)
        st.caption('Supplementary only. Archive checks add three 2021 baskets and repair the GLS ticker change. Two suspended listings remain unresolved.')
    c = summary(windows,i,b,'Focus')
    n = len(windows)
    stats([('Valid comparisons',f"{n-c['invalid']} / {n}",'Planned baskets','')]+[
        (label,f'{c[k]} / {n}',LABELS[b],'') for label,k in
        [('Higher return','higher'),('Lower drawdown','lower'),('Both improved','both')]])
    st.caption(f"{c['positive']} profitable among valid pairs · {c['ties']} tied · {c['invalid']} missing. Ties and unavailable comparisons count as misses. Median net gap {pp(c['gap'])} pp · Drawdown saved {pp(c['saved'])} pp.")
    st.markdown('**What did replacing the index cost?**')
    st.caption('Mean difference per ₹1 lakh versus passive 70/30, using only baskets valid for all three stock rules. First two limits V7.4 to its first two picks. Negative costs mean extra charges.')
    rows = common(windows,i)
    if rows:
        st.dataframe(rows,hide_index=True,width='stretch')
    st.caption('Net return / maximum drawdown. Baskets with the same entry date share market conditions.')
    st.dataframe([{'Basket':k,**{LABELS[m]:metric(x['runs'][i]['full'][m]) for m in LABELS}}
                  for k,x in windows.items()],hide_index=True,width='stretch')
    inspect(chart,windows,i,b)
    with st.expander('Execution tests, rules and downloads'):
        st.dataframe([{'Execution':label,'Valid':n-r['invalid'],'Positive':r['positive'],
            'Higher return':r['higher'],'Lower drawdown':r['lower'],'Both':r['both'],
            'Median net gap (pp)':pp(r['gap']),'Drawdown saved (pp)':pp(r['saved'])}
            for j,label in enumerate(SCENARIOS) for r in [summary(windows,j,b,'Focus')]],
            hide_index=True,width='stretch')
        st.caption('252 sessions with modeled fees, impact, slippage, capacity limits, whole shares and liquidation. Personal tax and exact brokerage excluded. All 11 original baskets must be valid and positive in every scenario, with 60% higher return and 50% joint wins against both ETF benchmarks. Newly screened stocks share previously studied dates.')
        st.download_button('Export V7.5 comparisons',export(windows),'v75-results.csv','text/csv')
        st.download_button('Download V7.5 plan',study.PLAN.read_bytes(),study.PLAN.name,'application/json')
