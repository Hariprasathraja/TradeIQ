"""V7.2 screening research. Paper status is the unchanged V7.0 experiment."""
from copy import deepcopy
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v72 as study, v72_extra as extra
from desk.v70_view import SCENARIOS, metric, forward, gap_view
from desk.v71_view import pp

PRIMARY = 'V7.2 · primary'
EXPANDED = 'V7.2 · archive sensitivity'
CLEAN = 'Without earlier candidate names'
INITIAL = 'Before statement retries'


def samples(doc,archive):
    primary = doc['panels']
    expanded = deepcopy(primary)
    for k,x in archive['windows'].items():
        expanded[k]['windows'] = {'First':x}
    expanded = {k:{**p,'windows':{'First':p['windows']['First']}} for k,p in expanded.items()}
    return {PRIMARY:primary,EXPANDED:expanded,CLEAN:{k:p for k,p in primary.items() if not p['overlap']},
            INITIAL:doc['original'],**doc['earlier']}


def export(group):
    rows = []
    for k,p in group.items():
        for h,x in p['windows'].items():
            for i,r in enumerate(x['runs']):
                for a,v in r.items():
                    picks = x['decision']['selected'].get(a,[]) if x['decision'] else []
                    rows.append(dict(basket=k,window=h,scenario=SCENARIOS[i],model=a,
                       signal=x['signal'],entry=x['entry'],end=x['end'],targets=' | '.join(picks),
                       overlap=' | '.join(p['overlap']),issues=str(x['issues']),**v))
    return pd.DataFrame(rows).to_csv(index=False)


def paired(windows,i,a,b):
    return study.stats(windows,i,a,b)


def compare_table(windows,i,b):
    rows = []
    for a,label in study.STAGES.items():
        r = paired(windows,i,a,b)
        rows.append({'Rule':label,'Valid':r['total']-r['invalid'],'Higher return':r['higher'],
            'Lower drawdown':r['lower'],'Both':r['both'],'Tied':r['tied'],
            'Median net gap (pp)':pp(r['net']),'Median drawdown saved (pp)':pp(r['saved'])})
    return rows


def allocation(x):
    if not x['decision']:
        return 'Unavailable'
    n = len(x['decision']['selected']['V72'])
    return f'{70-4*n}% / 30% / {4*n}%'


def inspect(windows,i):
    available = sorted(windows,key=lambda k:not windows[k]['runs'][i]['V72']['feasible'])
    key = st.selectbox('Inspect historical decision',available,key='v72_basket')
    x = windows[key]
    st.caption(f"Signal {x['signal']} · Entry window starts {x['entry']} · End {x['end']}")
    d = x['decision']
    if d:
        st.markdown('**Target weights · index / gold / stocks**  '+allocation(x))
        st.caption(f"Momentum had to exceed {d['hurdle']:.2%}. Turnover is the median of 20 completed sessions. The two preceding March years must have positive earnings and operating cash flow on the same accounting basis.")
        st.dataframe([{'Symbol':r['symbol'],'Price score':round(r['score'],3),
            'Momentum':f"{r['momentum']:+.2%}",'Turnover ₹ crore':round(r['turnover']/1e7,2),
            'Accounts':r['accounts'],'Decision':r['reason']} for r in d['audit']],hide_index=True,width='stretch')
        st.dataframe([{'Strategy':label,'Stocks':', '.join(s[:-3] for s in d['selected'][k]) or 'Index only for equity',
            'Net / drawdown':metric(x['runs'][i][k]),'Costs ₹':round(x['runs'][i][k]['fees'],2)
            if x['runs'][i][k]['feasible'] else None} for k,label in study.STAGES.items()],
            hide_index=True,width='stretch')
        for a,reason in x['errors'].items():
            st.caption(study.STAGES[a]+' · '+reason)
    else:
        st.warning('No decision. The ten-stock signal window was incomplete.')
        st.dataframe([{'Symbol':s,'Reason':msg} for s,msg in x['issues'].items()],hide_index=True,width='stretch')


def view(chart,w,other):
    st.subheader('V7.2 · Stock screening and index allocation')
    try:
        doc,archive = study.read(),extra.read()
    except (KeyError,ValueError,OSError) as exc:
        st.error(f'Cannot verify V7.2 evidence. {exc}')
        return
    if not doc['met']:
        st.warning('Paper only. V7.2 missed the consistency requirements. The existing paper portfolio is unchanged.')
    st.caption('Hold 30% gold and up to five stocks at 4% each. NIFTYBEES takes the remaining 50–70%. Candidates must pass the liquidity and accounting tests, then beat both zero and index momentum.')
    groups = samples(doc,archive)
    a,b = st.columns(2)
    label = a.selectbox('Sample',list(groups),key='v72_sample')
    group = groups[label]
    periods = ['First'] if label==EXPANDED else list(study.HORIZONS)
    h = b.selectbox('Time window',periods,format_func=study.HORIZONS.get,key='v72_period')
    bench = st.radio('Benchmark',list(study.BENCH),format_func=study.BENCH.get,horizontal=True,key='v72_bench')
    i = st.radio('Execution assumptions',range(4),format_func=SCENARIOS.__getitem__,horizontal=True,key='v72_cost')
    windows = study.subset(group,h)
    c = paired(windows,i,'V72',bench)
    stats([('Valid tests',f"{c['total']-c['invalid']} / {c['total']}",'Scheduled baskets','')]+[
        (name,f"{c[field]} / {c['total']}",study.BENCH[bench],'') for name,field in
        [('Higher return','higher'),('Lower drawdown','lower'),('Both improved','both')]])
    notes = {PRIMARY:'The first 252 sessions are the primary test. Prior market periods and ETF prices are reused. Three tickers appeared in earlier candidate lists.',
        EXPANDED:'Supplementary only. Four baskets use exchange checks and archived prices. The primary counts remain fixed.',
        INITIAL:'Original account downloads before 30 missing company histories were recovered. All selection thresholds are unchanged.',
        CLEAN:'Excludes the three baskets containing DAAWAT, JBCHEPHARM or TIDEWATER.'}
    st.caption(notes.get(label,'Previously studied rosters. Only the selection rules are from V7.2.'))
    st.caption(f"{c['invalid']} invalid and {c['tied']} tied. Both count as misses. Medians use valid pairs only. Net gap {pp(c['net'])} points · Drawdown saved {pp(c['saved'])} points.")
    st.markdown('**Cumulative net return / maximum drawdown**')
    rows = []
    for k,x in windows.items():
        r = x['runs'][i]
        model,base = r['V72'],r[bench]
        valid = model['feasible'] and base['feasible']
        rows.append({'Basket':k,'Index / gold / stocks':allocation(x),'V7.2':metric(model),
            study.BENCH[bench]:metric(base),'Net gap (pp)':pp(model['net']-base['net'] if valid else None),
            'Drawdown saved (pp)':pp(base['dd']-model['dd'] if valid else None)})
    st.dataframe(rows,width='stretch',hide_index=True)
    st.caption('₹1 lakh simulated capital. Percentages are targets before share rounding, costs and volume limits. Positive drawdown saved means a smaller decline. The 2025 baskets have one year of history.')
    with st.expander('Which filters helped?',expanded=True):
        st.dataframe(compare_table(windows,i,bench),hide_index=True,width='stretch')
        st.caption('Each row uses valid pairs against the selected benchmark. The two comparisons below hold the other filters fixed.')
        for name,k in [('Adding the financial screen','Trend'),('Adding the momentum hurdle','Quality')]:
            z = paired(windows,i,'V72',k)
            st.write(f"{name} improved return and drawdown in {z['both']} of {z['total']-z['invalid']} valid pairs. Median net change {pp(z['net'])} points.")
    inspect(windows,i)
    with st.expander('Data gaps, test rules and downloads'):
        st.caption('The first 252 sessions require all twelve comparisons, positive net returns, 60% return wins and 50% joint wins against both benchmarks in every setting. Ties and missing comparisons cannot pass. Two-year holds and year-two restarts are separate checks.')
        st.caption('V7.2 uses historical NSE turnover, prior listing evidence, ₹1 crore trailing median trading value, and a one-year lag on annual accounts. Reports may be restated. Adjusted prices can affect affordability. Costs estimate charges, slippage, impact and exits. Personal taxes and exact broker fees are excluded.')
        st.dataframe([{'Basket':k,'Issue':s,'Details':msg} for k,x in windows.items()
            for s,msg in {**x['issues'],**x['errors']}.items()],hide_index=True,width='stretch')
        st.download_button('Export selected sample',export(group),'v72-comparisons.csv','text/csv')
        for title,p in [('Comparison plan',study.PLAN),('Research evidence',study.OUT),('Archive diagnostics',extra.OUT)]:
            st.download_button(title,p.read_bytes(),p.name,'application/json')
    st.divider()
    st.caption('Forward monitoring uses the locked V7.0 portfolio. V7.2 has no paper fills or live orders of its own.')
    try:
        forward(chart)
        gap_view(w,other)
    except (KeyError,ValueError,OSError) as exc:
        st.error(f'Paper evidence unavailable. {exc}')
