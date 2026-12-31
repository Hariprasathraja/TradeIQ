"""V6.5 read-only research dashboard."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v56_view import SCENARIOS
from desk.v63_view import progress
from desk.v64_view import metric
from desk.v65 import REQUIRED,LABELS,outcome
from desk.v65_study import read
from desk.v65_events import verified


def view(chart,primary,shadow):
    st.subheader('V6.5 · Does AI stock selection help?')
    try:
        data = read()
    except (OSError,ValueError,KeyError) as exc:
        st.error(f'Research unavailable. {exc}')
        return
    try:
        events = verified()
    except (OSError,ValueError,KeyError) as exc:
        events = {}
        st.warning(f'Corporate action evidence unavailable. {exc}')
    panels = data['panels']
    complete = {k:p for k,p in panels.items() if p['complete']}
    extra = {**data['diagnostics'],**events.get('diagnostics',{})}
    st.warning('Neither approach qualified. Both paper accounts keep their existing rules.')
    st.caption('Start with ₹1 lakh. Target 50% NIFTYBEES, 20% GOLDBEES and 30% stocks. Equal weight targets all ten names once. Ridge and V6.4 aim to select five annually. All three use the same quarterly ETF rule.')
    i = st.radio('Trading assumptions',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,
                 key='v65_setting',horizontal=True)
    def wins(a,b):
        full = [p['runs'][i]['full'] for p in complete.values()]
        return f'{sum(all(outcome(f[a],f[b])) for f in full)} / {len(full)}'
    stats([('Complete baskets',f'{len(complete)} / {len(panels)}','Ten price histories each',''),
           ('Equal vs index',wins('Equal','ETF'),'Higher return and lower drawdown',''),
           ('Ridge vs equal',wins('Ridge','Equal'),'Higher return and lower drawdown',''),
           ('Qualified',str(sum(data['passed'].values())),'Every setting and time horizon','')])
    st.caption('Five-year net return / maximum drawdown. A–D reuse the prior study. E–H use additional stocks over the same historical years. Results share market conditions.')
    def row(key,p):
        full = p['runs'][i]['full']
        return {'Basket':key,**{LABELS[k]:metric(full[k]) for k in ('Equal','Ridge','V64','ETF')}}
    st.dataframe([row(k,p) for k,p in complete.items()],width='stretch',hide_index=True)
    with st.expander('Paper trading progress'):
        progress(primary,shadow)
    with st.expander('Excluded baskets and corporate actions'):
        st.dataframe([{'Basket':k,'Usable histories':len(p['symbols']),
            'Reason':' · '.join(f'{s} — {v}' for s,v in p['missing'].items()) or p.get('error')}
            for k,p in panels.items() if not p['complete']],hide_index=True,width='stretch')
        st.markdown('**Supplementary tests excluded from headline counts**')
        st.dataframe([row(k,p) for k,p in extra.items()],width='stretch',hide_index=True)
        st.caption('2016 D restores nine extreme moves confirmed by the exchange.')
        if events:
            d = events['dhfl']
            st.caption('The two C baskets restore HDFC Ltd using archived quotes and estimated dividend adjustments. From 13 July 2023 each legacy share tracks 42/25 HDFC Bank shares. Fractional entitlement proceeds and settlement timing are approximate.')
            st.caption(f"DHFL stress example · {d['quantity']} shares bought at ₹{d['entry']:.2f} in August 2016 would have had a final quoted value of ₹{d['last_value']:.2f}. Zero recovery means a ₹{abs(d['loss']):,.0f} principal loss before dividends and charges. This is a single holding, outside portfolio results.")
    name = st.selectbox('Inspect a basket',[*complete,*extra],key='v65_panel')
    p = {**complete,**extra}[name]
    if name in extra:
        st.info('Supplementary evidence only. This basket cannot qualify.')
    dates = p['dates']
    r = p['runs'][i]
    st.caption(f'Cumulative net return (%) · {dates[253]} to {dates[-1]}')
    lines = [(LABELS[k],[100*x for x in r['curves'][k]],c) for k,c in zip(
        ('Equal','Ridge','ETF','V64'),('#37dcb0','#c5a1fe','#8babf8','#e1b16a')) if k in r['curves']]
    if lines:
        chart(dates[253:],lines)
    st.dataframe([{'Strategy':LABELS[k],'Return / drawdown':metric(x),
        'Costs ₹':round(x['fees'],2),'Traded ₹':round(x['traded'],2),'Fills':x['fills'],
        'Initial stocks':x['initial_stock_count'],'Unfilled orders':x['unfilled']}
        for k,x in r['full'].items()],width='stretch',hide_index=True)
    st.caption('Cash left by share rounding stays idle. Costs include modeled slippage, impact, charges and exit costs. Gold uses equity ETF charges as a proxy. Personal taxes are excluded.')
    st.markdown('**Repeated starts from cash**')
    a = st.radio('Strategy',list(REQUIRED),format_func=LABELS.get,horizontal=True,key='v65_model')
    b = st.selectbox('Benchmark',REQUIRED[a],index=5 if a=='Ridge' else 0,
                     format_func=LABELS.get,key='v65_bench_'+a)
    checks,rows = [],[]
    for length,w in r['windows'].items():
        c = w['counts'][a][b]
        checks.append({'Sessions':int(length),'Windows':c['total'],'Higher return':c['higher'],
            'Lower drawdown':c['lower'],'Both':c['both'],'Invalid':c['invalid'],'Passed':c['passed']})
        for x in w['rows']:
            rows.append(dict(basket=name,scenario=SCENARIOS[i],sessions=int(length),start=x['start'],end=x['end'],
                **{f'{k}_{field}':x[k][field] for k in (a,b) for field in ('net','dd','fees','feasible')}))
    st.dataframe(checks,hide_index=True,width='stretch')
    st.caption('At each horizon, 60% must beat the benchmark return and 50% must also have a smaller drawdown. No invalid comparisons are allowed. Qualification also requires both full-period wins and positive net returns across all controls, scenarios and baskets.')
    st.download_button('Export comparisons',pd.DataFrame(rows).to_csv(index=False),f'v65-{name}-{a}-{b}-{i}.csv')
    with st.expander('Ridge training and annual stock targets'):
        st.caption('Each fit uses only 21-session returns completed by the signal close. It ranks momentum, volatility, downside risk and drawdown. The incumbent preference and order handling match V6.4.')
        st.dataframe([{'Signal':x['signal'],'Earliest order':x['first_fill_day'],
            'Training periods':x['training_blocks'],'Stock':s,'Score':round(score,3),
            'Target':f'{w:.0%}','Shares':q} for x in r['reviews']
            for s,score,w,q in zip(p['symbols'],x['scores'],x['weights'],x['shares'])],
            hide_index=True,width='stretch')
