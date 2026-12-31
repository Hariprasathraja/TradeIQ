"""V6.6 results are read-only. Worker state comes from the current dashboard."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v56_view import SCENARIOS
from desk.v63_view import progress
from desk.v64_view import metric
from desk.v66 import LABELS,REQUIRED,outcome
from desk.v66_study import read
from desk import v66_archive,v66_splits


def summarize(group,i,a,b):
    pairs = [p['runs'][i]['full'] for p in group.values()]
    wins = [outcome(f[a],f[b]) for f in pairs]
    invalid = sum(not f[a]['feasible'] or not f[b]['feasible'] for f in pairs)
    return dict(returns=sum(x for x,y in wins),drawdowns=sum(y for x,y in wins),
                both=sum(x and y for x,y in wins),invalid=invalid,total=len(pairs))


def paper(primary,shadow):
    from desk.v52_forward import KEY as key
    from desk.v60_feed import KEY as other
    with st.expander('Paper reviews and last verified closes'):
        progress(primary,shadow)
        for w,k,label in [(primary,key,'V5.2'),(shadow,other,'V5.9 shadow')]:
            _,state = w.db.read(k)
            if state:
                st.write(f"{label} · Last close {state['last']} · {w.message}")
        st.caption('Reviews run while the local dashboard is running. Missing prices can delay an update even when automatic review is on.')


def view(chart,primary,shadow):
    st.subheader('V6.6 · Does quarterly rebalancing help?')
    try:
        data = read()
    except (OSError,KeyError,ValueError) as exc:
        st.error(f'Comparison unavailable. {exc}')
        return
    panels = data['panels']
    complete = {k:p for k,p in panels.items() if p['complete']}
    extra = {'Prior · '+k:p for k,p in data['replication'].items()}
    archive = {}
    try:
        archive = v66_archive.read()['panels']
        extra.update({'Archive · '+k:p for k,p in archive.items() if p['complete']})
        extra['Split adjustment · 2009 D'] = v66_splits.read()
    except (OSError,KeyError,ValueError) as exc:
        st.warning(f'Additional evidence unavailable. {exc}')
    st.caption('Start with ₹1 lakh. Both portfolios buy the same positions targeting 50% NIFTYBEES, 20% GOLDBEES and 30% equal-weight stocks. One holds. The other checks every 63 sessions and trades only if gold drifts eight percentage points within the ETF budget.')
    if not any(data['passed'].values()):
        st.warning('Neither strategy passed every test. V6.6 stays in research. Both paper accounts retain their rules.')
    i = st.radio('Execution assumptions',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,
                 key='v66_setting',horizontal=True)
    def wins(a,b):
        s = summarize(complete,i,a,b)
        return f"{s['both']} / {s['total']}"
    stats([('Complete baskets',f'{len(complete)} / {len(panels)}','Five historical periods',''),
           ('Hold vs index',wins('Passive','ETF'),'Higher return and lower drawdown',''),
           ('Quarterly vs index',wins('Quarterly','ETF'),'Higher return and lower drawdown',''),
           ('Quarterly vs hold',wins('Quarterly','Passive'),'Higher return and lower drawdown','')])
    st.markdown('**How often did both goals hold?**')
    periods = []
    for year in sorted({k[:4] for k in panels}):
        group = {k:p for k,p in complete.items() if k.startswith(year)}
        h,q,d = [summarize(group,i,a,b) for a,b in [('Passive','ETF'),('Quarterly','ETF'),('Quarterly','Passive')]]
        periods.append({'Formation':year,'Complete':len(group),'Hold vs index':h['both'],
            'Quarterly vs index':q['both'],'Quarterly vs hold':d['both'],'Invalid vs index':q['invalid']})
    st.dataframe(periods,hide_index=True,width='stretch')
    st.caption('Counts use the full 504 sessions. Baskets in the same period share market conditions. Invalid comparisons count as failures. The 2022 and 2024 groups supply seven of the ten complete baskets.')
    paper(primary,shadow)
    def row(k,p):
        r = p['runs'][i]
        f = r['full']
        return {'Basket':k,**{LABELS[a]:metric(f[a]) for a in ('Passive','Quarterly','ETF','GoldMix')},
                'Rebalance fills':r['rebalance_fills'],
                'Added cost ₹':round(f['Quarterly']['fees']-f['Passive']['fees'],2)}
    st.markdown('**Cumulative net return / maximum drawdown**')
    st.dataframe([row(k,p) for k,p in complete.items()],hide_index=True,width='stretch')
    with st.expander('Historical checks and excluded baskets'):
        st.caption('Prior uses the four five-year V6.5 baskets. Archive uses unadjusted exchange prices without dividend credits. The separate 2009 D estimate adjusts M&M and Sterlite share counts. Older records can miss ticker changes and distributions. All are outside the main totals.')
        st.dataframe([row(k,p) for k,p in extra.items()],hide_index=True,width='stretch')
        st.dataframe([{'Study':source,'Basket':k,'Excluded security':s,'Reason':reason}
            for source,items in [('Main',panels),('Archive',archive)] for k,p in items.items()
            for s,reason in p['issues'].items()],hide_index=True,width='stretch')
    key = st.selectbox('Inspect a basket',[*complete,*extra],key='v66_panel')
    p = {**complete,**extra}[key]
    dates,r = p['dates'],p['runs'][i]
    if key in extra:
        st.info('Supplementary evidence only. Excluded from the headline results.')
    st.caption(f'Cumulative return (%) · {dates[0]} to {dates[-1]}')
    lines = [(LABELS[k],[100*x for x in r['curves'][k]],color) for k,color in zip(
        ('Quarterly','Passive','ETF','GoldMix'),('#37dcb0','#c5a1fe','#8babf8','#e1b16a')) if k in r['curves']]
    if lines:
        chart(dates,lines)
    st.dataframe([{'Portfolio':LABELS[k],'Return / drawdown':metric(v),'Costs ₹':round(v['fees'],2),
        'Traded ₹':round(v['traded'],2),'Fills':v['fills'],'Unfilled orders':v['unfilled']}
        for k,v in r['full'].items()],hide_index=True,width='stretch')
    st.caption('The separate cash comparison reproduces V6.5. The two V6.6 portfolios share identical starting positions. Costs include modeled charges, slippage, impact and liquidation. Gold uses equity ETF charges as a proxy. Personal taxes are excluded.')
    with st.expander('Opening shares and ETF orders'):
        st.dataframe([{'Stock':s,'Shares':q} for s,q in zip(p['symbols'],r['stock_entry']['shares'])],
            hide_index=True,width='stretch')
        st.dataframe([{'Signal':x['signal'],'First order day':x['trade'],'Index change':x['change'][0],
            'Gold change':x['change'][1],'ETF cash ₹':round(x['cash'],2)} for x in r['reviews']],
            hide_index=True,width='stretch')
        st.caption('The first row is the initial purchase. Zero-share targets leave cash idle. Adjusted historical prices can affect affordable quantities.')
    st.markdown('**Repeated starts from cash**')
    a = st.radio('Portfolio',['Quarterly','Passive'],format_func=LABELS.get,key='v66_strategy',horizontal=True)
    b = st.selectbox('Compare against',REQUIRED[a],format_func=LABELS.get,key='v66_against_'+a)
    checks,rows = [],[]
    for h,w in r['windows'].items():
        c = w['counts'][a][b]
        checks.append({'Sessions':int(h),'Starts':c['total'],'Higher return':c['higher'],
            'Lower drawdown':c['lower'],'Both':c['both'],'Invalid':c['invalid'],
            'Result':'Same entry' if h=='63' and b=='Passive' else 'Pass' if c['passed'] else 'Fail'})
        for x in w['rows']:
            rows.append(dict(basket=key,setting=SCENARIOS[i],sessions=int(h),start=x['start'],end=x['end'],
                rebalance_fills=x['rebalance_fills'],**{f'{k}_{f}':x[k][f] for k in (a,b)
                    for f in ('net','dd','fees','feasible')}))
    st.dataframe(checks,hide_index=True,width='stretch')
    st.caption('Each horizon needs 60% return wins, 50% joint wins and no invalid comparisons. Identical 63-session entries cannot test rebalancing. The full period must be profitable and beat each required benchmark on both measures across every basket and assumption.')
    st.download_button('Export comparison periods',pd.DataFrame(rows).to_csv(index=False),
                       f'v66-{key}-{a}-{b}-{i}.csv')
