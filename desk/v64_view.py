"""V6.4 displays only complete baskets in the headline comparisons."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v56_view import SCENARIOS
from desk.v59 import outcome
from desk.v63_view import progress
from desk.v64 import LABELS,BENCH
from desk.v64_audit import read_results
from desk.v64_stress import read as stress


def metric(x):
    return f"{x['net']:+.2%} / {x['dd']:.2%}" if x['feasible'] else 'Infeasible'


def view(chart,primary,shadow):
    st.subheader('V6.4 · Fixed allocation and stock selection')
    try:
        data = read_results()
        extra = stress()
    except (ValueError,OSError,KeyError) as exc:
        st.warning(f'Research unavailable. {exc}')
        return
    panels = data['panels']
    valid = [key for key,p in panels.items() if p['complete']]
    if not data['passed']:
        st.warning('Research only. No basket passed all requirements. Both paper strategies remain unchanged.')
    st.caption('The ETF budget starts at 50% NIFTYBEES and 20% gold. The remaining 30% targets stocks ranked on momentum and downside risk. The ETF mix is checked quarterly and the stocks annually.')
    i = st.radio('Execution scenario',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,
                 horizontal=True,key='v64_cost')
    full = [panels[k]['runs'][i]['full'] for k in valid]
    def wins(b):
        return f"{sum(all(outcome(f['V64'],f[b])) for f in full)} / {len(full)}"
    stats([('Complete baskets',f'{len(valid)} / {len(panels)}','All ten stocks available',''),
           ('Beat the index',wins('ETF'),'Higher return and smaller drawdown',''),
           ('Beat equal stocks',wins('Equal'),'Same ETF rules, both goals',''),
           ('Qualified',str(sum(p['passed'] for p in panels.values())),'All costs and horizons','')])
    st.caption('Five-year cumulative net return / maximum drawdown. The table omits performance for incomplete groups. Inspect a basket below for its exclusions or select 2016 D · stress for the separate replay of nine exchange-confirmed jumps.')
    rows = []
    for key in valid+[k for k in panels if k not in valid]:
        p = panels[key]
        row = {'Basket':key,'Stocks':f"{len(p['symbols'])}/10",'Evidence':'Complete' if p['complete'] else 'Incomplete'}
        for k in ('V64','ETF','Equal'):
            row[LABELS[k]] = metric(p['runs'][i]['full'][k]) if p['complete'] else '—'
        rows.append(row)
    st.dataframe(rows,hide_index=True,width='stretch')
    with st.expander('Forward paper progress'):
        progress(primary,shadow)
    name = st.selectbox('Inspect a basket',list(dict.fromkeys([*valid,*panels,'2016 D · stress'])),key='v64_basket')
    is_stress = name.endswith('stress')
    p = extra if is_stress else panels[name]
    if is_stress:
        st.info('Supplementary replay only. All ten original stocks are included after nine large moves were checked against exchange records. This replay cannot qualify V6.4.')
        with st.expander('NSE price checks'):
            st.dataframe([{k:v for k,v in x.items() if k!='source'} for x in extra['events']],hide_index=True,width='stretch')
    elif not p['complete']:
        st.warning('Incomplete history. Removing stocks can overstate results. This basket is excluded from the headline figures.')
    raw = panels[extra['key']] if is_stress else p
    with st.expander('Original NSE list and price coverage',expanded=not is_stress and not p['complete']):
        aliases = data['audit'][name[:4]]['aliases']
        st.caption('Rank uses median daily rupee turnover on June 28–30 of the formation year. The prior listing check uses January 4, 2016 or June 30, 2020. A ticker change requires the same full security identifier.')
        st.dataframe([{'Rank':x['rank'],'Original ticker':x['symbol'],'ISIN':x['isin'],
                       'Price ticker':aliases.get(x['symbol'],x['symbol']),
                       'Coverage':'Verified' if is_stress else p['missing'].get(x['symbol'],'Available')}
                      for x in raw['members']],hide_index=True,width='stretch')
    if not p['runs']:
        return
    run = p['runs'][i]
    dates = p['dates']
    st.caption(f"{dates[253]} to {dates[-1]} · ₹100,000 starting capital · Cumulative percentage returns")
    lines = [(LABELS[k],[100*x for x in run['curves'][k]],color)
             for k,color in zip(('V64','ETF','Equal','Standard'),('#37dcb0','#8babf8','#e1b16a','#c5a1fe'))
             if k in run['curves']]
    if lines:
        chart(dates[253:],lines)
    st.subheader('Returns and trading activity')
    st.caption('Equal stocks buys all available names once with the same quarterly ETF rule. The monthly comparison uses a five-point drift threshold. Reselecting removes the preference for current holdings.')
    st.dataframe([{'Portfolio':LABELS[k],'Return / drawdown':metric(x),'Costs ₹':round(x['fees'],2),
                   'Fills':x['fills'],'Traded ₹':round(x['traded'],2),'Incomplete orders':x['unfilled']}
                  for k,x in run['full'].items()],hide_index=True,width='stretch')
    b = st.selectbox('Compare V6.4 against',BENCH,format_func=LABELS.get,key='v64_benchmark')
    checks,periods = [],[]
    for length,w in run['windows'].items():
        c = w['counts'][b]
        checks.append({'Sessions':int(length),'Periods':len(w['rows']),'Higher return':c['higher'],
            'Smaller drawdown':c['lower'],'Both':c['both'],'Invalid':c['invalid'],
            'Period test':run['checks'][f'{length} vs {b}']})
        for row in w['rows']:
            periods.append(dict(basket=name,primary=not is_stress and raw['complete'],sessions=int(length),
                start=row['start'],end=row['end'],benchmark=b,
                **{f'{k}_{field}':row[k][field] for k in ('V64',b) for field in ('net','dd','fees','feasible')}))
    st.dataframe(checks,hide_index=True,width='stretch')
    st.caption('Each horizon requires 60% return wins, 50% joint wins and no invalid comparisons. Annual windows start from cash and cannot test retention across years.')
    st.download_button('Export holding periods',pd.DataFrame(periods).to_csv(index=False),f'v64-{name}-{i}-{b}.csv')
    with st.expander('Annual stock orders and limitations'):
        orders = []
        for r in run['reviews']:
            for s,w,q,change in zip(p['symbols'],r['weights'],r['shares'],r['changes']):
                if w or q or change:
                    orders.append({'Signal':dates[r['day']-1],'First eligible':dates[r['day']],
                        'Stock':s,'Stock budget target':f'{w:.1%}','Shares':q,'Change':change})
        st.dataframe(orders,hide_index=True,width='stretch')
        st.caption('Modeled costs include estimated execution impact, slippage and charges through liquidation. Gold uses the equity ETF cost proxy. Personal taxes are excluded. Historical baskets share market conditions. Original dates and the price filters can still bias results.')
