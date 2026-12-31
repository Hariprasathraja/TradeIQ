"""Read-only attribution and coverage checks."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v69_study as study,v69_extra as extra
from desk.v68_view import SCENARIOS,COLORS,gap_view,metric
from desk.v69 import LABELS,compare

CANDIDATES = ('Combined','Select','Guard','Price','Quality','Momentum','Resilient')
BENCHMARKS = ('ETF','Passive','GoldMix')


def summary(panels,i):
    return [{'Basket':k,'Sessions':len(p['dates']),
             **{LABELS[a]:metric(p['runs'][i]['full'][a]) for a in ('Combined','Passive','ETF','GoldMix')}}
            for k,p in panels.items()]


def export(main,more):
    return pd.DataFrame([dict(sample=group,basket=k,scenario=SCENARIOS[j],portfolio=LABELS[a],
        start=p['dates'][0],end=p['dates'][-1],**v)
        for group,panels in [('Primary',main),('Supplementary',more)] for k,p in panels.items()
        for j,r in enumerate(p['runs']) for a,v in r['full'].items()]).to_csv(index=False)


def view(chart,w,other):
    st.subheader('V6.9 · Stock selection and defense')
    try:
        raw = study.read()
        supplemental = extra.verified()
    except (ValueError,KeyError,OSError) as exc:
        st.error(f'Cannot verify study evidence. {exc}')
        return
    main = {k:p for k,p in raw['panels'].items() if p['complete']}
    more = {k:p for k,p in supplemental['panels'].items() if p['complete']}
    if not raw['passed']:
        st.warning('The combined strategy failed the consistency test. Both existing paper trials retain their rules.')
    st.caption('₹1 lakh per portfolio · 100 new stock candidates · 504 sessions per primary basket. The market periods and ETF histories were studied before. Annual accounts are lagged estimates and may contain revisions.')
    i = st.radio('Execution assumptions',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,
                 horizontal=True,key='v69_setting')
    left,right = st.columns(2)
    a = left.selectbox('Strategy',CANDIDATES,format_func=LABELS.get,key='v69_model')
    b = right.selectbox('Benchmark',BENCHMARKS,format_func=LABELS.get,key='v69_benchmark')
    runs = [p['runs'][i] for p in main.values()]
    full = [r['full'] for r in runs]
    annual = [x['full'] for r in runs for x in r['annual']]
    c = compare(full,a,b)
    stats([('Complete baskets',f'{len(main)} / {len(raw["panels"])}','Three distinct market periods',''),
           *[(title,f"{c[field]} / {c['total']}",'Against '+LABELS[b],'')
             for title,field in [('Higher return','higher'),('Lower drawdown','lower'),('Both improved','both')]]])
    if c['invalid']:
        st.info(f"{c['invalid']} comparison failed funding or liquidation checks. It remains in the denominator and cannot qualify.")
    if a=='Combined' or a=='Guard':
        st.caption('Defense uses the same ten-stock signal in both versions. The selection rule holds the five highest-ranked stock targets.')
    st.dataframe([{'Basket':k,LABELS[a]:metric(p['runs'][i]['full'][a]),
        LABELS[b]:metric(p['runs'][i]['full'][b]),'Strategy costs ₹':round(p['runs'][i]['full'][a]['fees'],2),
        'Benchmark costs ₹':round(p['runs'][i]['full'][b]['fees'],2)} for k,p in main.items()],
        hide_index=True,width='stretch')
    st.caption('Cumulative return after modeled costs / maximum drawdown. Volume limits use the previous 20 sessions. Tight volume lowers the cap from 1% to 0.25%. Costs include liquidation, estimated fees, slippage and market impact. Gold uses an equity ETF cost proxy. Personal taxes are excluded.')
    st.markdown('**What did each decision add?**')
    st.caption('Percentage points over holding the same ten stocks and ETFs. Stock selection and ETF defense use separate budgets. The two return changes add up before rounding. Drawdowns do not add up.')
    rows = []
    for k,p in main.items():
        r = p['runs'][i]
        change = r['attribution']
        rows.append({'Basket':k,**{label:round(100*change[field],2) if change else None for label,field in
            [('Selection (pp)','selection'),('Defense (pp)','defense'),('Combined (pp)','total')]},
            'ETF switches':r['switches'],'Stocks bought':r['full']['Combined']['stocks'],
            'Min. accounts':r['coverage']})
    st.dataframe(rows,width='stretch',hide_index=True)
    with st.expander('Factor comparisons and annual restarts',expanded=True):
        rows = []
        for name in CANDIDATES:
            f,y = compare(full,name,b),compare(annual,name,b)
            rows.append({'Strategy':LABELS[name],'Higher':f['higher'],'Lower drawdown':f['lower'],
                'Both':f['both'],'Invalid':f['invalid'],'Annual wins':y['higher'],'Annual both':y['both'],
                'Annual invalid':y['invalid']})
        st.caption(f"Against {LABELS[b]} · {len(full)} full portfolios and {len(annual)} annual restarts. Each restart ranks stocks again. The 2024 baskets share most dates.")
        st.dataframe(rows,hide_index=True,width='stretch')
    with st.expander('Data checks, rules and supplementary portfolios'):
        st.write('Start with 50% NIFTYBEES, 20% GOLDBEES and 30% in stocks. Rank ten names by equal parts quality, momentum and resilience. Target five at equal weight once. Leave unaffordable amounts in cash. Defense shifts the ETF budget between 5:2 and 1:1 using the V6.8 rule.')
        st.caption('Every basket and cost setting requires positive net return and improvements on both measures against NIFTYBEES, all ten, 80/20, selection alone and defense alone. Each annual test requires 60% return wins, 50% joint wins, zero invalid comparisons and at least eight usable accounts per ranking.')
        st.dataframe([{'Basket':k,'Symbol':s,'Exclusion':v} for k,p in raw['panels'].items()
                      for s,v in p['issues'].items()],hide_index=True,width='stretch')
        st.markdown('**Additional checks excluded from primary counts**')
        st.dataframe(summary(more,i),hide_index=True,width='stretch')
        for k,p in more.items():
            st.caption(k+' · '+p['note'])
        st.download_button('Export locked selection plan',study.PLAN.read_bytes(),'v69-plan.json','application/json')
    lookup = {**main,**{'Additional · '+k:p for k,p in more.items()}}
    l,rcol = st.columns(2)
    key = l.selectbox('Inspect a basket',list(lookup),key='v69_basket')
    mode = rcol.radio('Chart',['Cumulative return','Drawdown'],horizontal=True,key='v69_chart')
    p = lookup[key]
    if key not in main:
        st.info('Supplementary · '+p['note'])
    r = p['runs'][i]
    dates = p['dates']
    st.caption(f"{dates[0]} through {dates[-1]} · {mode} (%)")
    def line(v):
        nav = pd.Series(v)+1
        return (100*(nav-1 if mode=='Cumulative return' else nav/nav.cummax().clip(lower=1)-1)).tolist()
    lines = [(LABELS[k],line(r['curves'][k]),color)
             for k,color in zip(dict.fromkeys([a,b,'Select','Guard','Passive']),COLORS) if k in r['curves']]
    if lines:
        chart(dates,lines)
    st.dataframe([{'Portfolio':LABELS[k],'Return / drawdown':metric(v),'Charges ₹':round(v['fees'],2),
        'Trades':v['fills'],'Traded ₹':round(v['traded'],2),'Stocks held at entry':v.get('stocks')}
        for k,v in r['full'].items()],hide_index=True,width='stretch')
    with st.expander('Inspect the five stock targets and source accounts'):
        log = r['audit']
        st.caption(f"Combined strategy · signal {log['signal']} · entry from {log['entry']}. Scores range from 0 to 1. Missing accounts receive neutral quality. Targets are shares of the stock budget.")
        st.dataframe([{'Stock':x['symbol'],'Target %':round(x['target']*100),'Shares':x['shares'],
            'Score':round(x['Select'],3),'Quality':round(x['Quality'],3),'Momentum':round(x['Momentum'],3),
            'Resilience':round(x['Resilient'],3),'Fiscal end':x['year'],'Assumed available':x['available'],
            'Source':x['source']} for x in sorted(log['ranking'],key=lambda x:-x['Select'])],
            column_config={'Source':st.column_config.LinkColumn(display_text='Accounts')},hide_index=True,width='stretch')
        st.caption('Screener March annual accounts use profit and operating cash flow relative to assets, delayed one year. Momentum skips the last 21 sessions. Resilience combines downside volatility and drawdown. The price-only ranking removes accounting data.')
    st.download_button('Export all strategy comparisons',export(main,more),'v69-comparisons.csv','text/csv')
    st.divider()
    try:
        gap_view(w,other)
    except (OSError,KeyError,ValueError) as exc:
        st.error(f'Cannot verify paper records. {exc}')
