"""Read-only selection diagnostics and existing dashboard-managed observations."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v71, v70_monitor
from desk.v70_view import SCENARIOS, LABELS, metric, gap_view, forward, CHECKS


def pp(v):
    return '—' if v is None else f'{100*v:+.2f}'


def rows(group,scenario,annual):
    for k,p in group.items():
        if not p['complete']:
            continue
        for n,r in enumerate(p['scenarios'][scenario]):
            if (n>0)==annual:
                yield k,n,r


def export(groups):
    data = []
    for name,g in groups.items():
        for i,setting in enumerate(SCENARIOS):
            for annual in (False,True):
                for k,n,r in rows(g,i,annual):
                    v = r['full']
                    data.append(dict(roster=name,basket=k,execution=setting,year_restart=n,
                        signal=r['signal'],entry=r['entry'],end=r['end'],
                        targets=' | '.join(f'{s} {q}' for s,q in r['picks'].items()),
                        **{key+"_effect":value for key,value in v71.attribution(v).items()},**{a+'_'+field:value for a,b in v.items() for field,value in b.items()}))
    return pd.DataFrame(data).to_csv(index=False)


def paper_rows(state):
    out = []
    for n in CHECKS:
        path = state['curve'][:n]
        if len(path)<n:
            out.append({'Session':n,'Review':'Pending'})
            continue
        a,b = (path[-1]['values'][k] for k in ('V70','Matched'))
        valid = a['valid'] and b['valid']
        late = sum(r['late'] for r in path)
        ahead = a['ret']>b['ret'] and a['dd']<b['dd'] and a['ret']>0
        out.append({'Session':n,'Date':path[-1]['date'],
            'Review':'Invalid' if not valid else 'Late observations' if late else 'Ahead on both' if ahead else 'Criteria missed',
            'Return gap (pp)':pp(a['ret']-b['ret']) if valid else '—',
            'Drawdown saved (pp)':pp(b['dd']-a['dd']) if valid else '—'})
    return out


def view(chart,w,other):
    st.subheader('V7.1 · Does stock selection beat 70/30?')
    try:
        report = v71.read()
    except (KeyError,OSError,ValueError) as exc:
        st.error(f'Cannot verify V7.1 research. {exc}')
        return
    groups = report['groups']
    st.caption('50% NIFTYBEES, 30% GOLDBEES and 20% in five ranked stocks. The passive comparison puts that last 20% into NIFTYBEES. Each simulation starts with ₹1 lakh.')
    if not report['met']:
        st.warning('Paper only. The expanded V7.0 sample failed the consistency test. Five baskets remain unresolved. Historical replays reuse market periods and can favor surviving companies.')
    left,right = st.columns(2)
    name = left.selectbox('Historical roster',list(groups),key='v71_group')
    annual = right.radio('Holding period',[False,True],format_func=lambda x:'Annual restarts' if x else '504 sessions',
                         horizontal=True,key='v71_period')
    i = st.radio('Execution assumptions',range(4),format_func=SCENARIOS.__getitem__,horizontal=True,key='v71_cost')
    g = groups[name]
    summary = v71.summarize(g,i,annual)
    c = summary['counts']['Matched']
    stats([('Complete baskets',f"{sum(p['complete'] for p in g.values())} / {len(g)}",name+' roster','')]+[
        (label,f"{c[key]} / {c['total']}",'vs passive 70/30','')
        for label,key in [('Higher return','higher'),('Lower drawdown','lower'),('Both improved','both')]])
    st.caption({'V7.0':'Two original baskets, two earlier corrections and three V7.1 reconstructions. The original V7.0 test remains unchanged.',
        'V6.9':'Earlier rosters only. Every portfolio here uses V7.0 rules. Some dates overlap with the V7.0 sample.',
        'V6.7':'Earlier rosters only. These final two-year windows start about two years after roster formation. Several baskets share the same market period.'}[name])
    if annual:
        st.caption('Two separate 252-session runs per basket. Both start with fresh capital and rank the stocks again.')
    if c['invalid']:
        st.info(f"{c['invalid']} infeasible comparison(s) count as misses. Medians use feasible pairs only.")
    st.markdown('**What did the stock picks add?**')
    st.caption('The basket effect measures buying all ten stocks in place of 20% index exposure. The ranking effect measures switching from all ten to the top five. Together they give the return gap against 70/30. Positive drawdown saved means a smaller loss from peak to trough.')
    table,detail = [],[]
    for k,n,r in rows(g,i,annual):
        v = r['full']
        d = v71.attribution(v)
        key = k+(f' · Y{n}' if n else '')
        table.append({'Basket':key,'Basket (pp)':pp(d['basket']),'Ranking (pp)':pp(d['picking']),
                      'Net gap (pp)':pp(d['total']),'Drawdown saved (pp)':pp(d['dd_saved']),
                      'Extra cost ₹':round(d['extra_cost'],2) if d['extra_cost'] is not None else None})
        detail.append({'Basket':key,'Entry':r['entry'],'End':r['end'],**{LABELS[a]:metric(b) for a,b in v.items()},
                       'Stock positions':sum(q>0 for q in r['picks'].values())})
    st.dataframe(table,hide_index=True,width='stretch')
    med = summary['median']
    st.caption(f"Median net gap {pp(med['total'])} percentage points · Median drawdown saved {pp(med['dd_saved'])} points. Rounded components may differ by 0.01 point.")
    st.markdown('**Cumulative net return / maximum drawdown**')
    st.dataframe(detail,hide_index=True,width='stretch')
    st.caption('Estimated charges, slippage, impact, limited fills and exit costs included. Gold uses an ETF cost proxy. Adjusted prices can distort whole-share sizing. Personal taxes and account-specific fees are excluded.')
    with st.expander('Compare benchmarks and all 252 five-stock combinations',expanded=True):
        st.dataframe([{'Control':LABELS[k],'Runs':v['total'],'Return wins':v['higher'],'Drawdown wins':v['lower'],
                      'Both':v['both'],'Infeasible':v['invalid']} for k,v in summary['counts'].items()],
                      hide_index=True,width='stretch')
        st.caption('Fixed diagnostic below uses 504 sessions at next-open base costs regardless of the filters above. Each group of five gets the same stock budget and execution rules. Ties do not count as wins. The combinations overlap and cannot establish statistical significance.')
        dist = []
        for k,p in g.items():
            if not p['complete']:
                continue
            x = p['distribution']
            r = p['scenarios'][0][0]
            dist.append({'Basket':k,'Feasible sets':x['valid'],'Sets beaten on return':x.get('beaten'),
                'Sets with deeper drawdowns':x.get('safer'),'Median return':f"{x['median']:.2%}" if 'median' in x else '—',
                'Ranked return / drawdown':metric(r['full']['V70']),
                'Five targets and shares':', '.join(f'{s[:-3]} × {q}' for s,q in r['picks'].items())})
        st.dataframe(dist,hide_index=True,width='stretch')
    with st.expander('Coverage, corrections and downloads'):
        st.dataframe([{'Basket':k,'Status':p.get('source','Earlier replay') if p['complete'] else 'Blocked',
            'Restored':', '.join(p.get('archive',{})),
            'Unresolved issues':' · '.join(s+' — '+msg for s,msg in p['issues'].items())} for k,p in g.items()],
            hide_index=True,width='stretch')
        st.caption('V7.1 uses monthly archive prices and official NSE checks at endpoints and key events. Many daily security IDs are absent. The 2017 A reconstruction includes trade-for-trade rows. These remain supplementary results. No missing constituents were replaced.')
        st.caption('The study requires all 12 V7.0 baskets, positive full returns and feasible comparisons. Each execution setting and horizon requires at least 60% return wins and 50% joint wins against both 70/30 and all ten.')
        st.download_button('Export V7.1 comparisons',export(groups),'v71-comparisons.csv','text/csv')
        st.download_button('Export V7.1 evidence',v71.OUT.read_bytes(),'v71-results.json','application/json')
        st.download_button('Export V7.1 plan',v71.PLAN.read_bytes(),'v71-plan.json','application/json')
    st.divider()
    st.markdown('**Forward check against passive 70/30**')
    st.caption('Same locked V7.0 paper portfolio. These future observations are separate from all historical replays and filters above.')
    try:
        x = v70_monitor.read()
        st.dataframe(paper_rows(x),hide_index=True,width='stretch')
        forward(chart)
    except (OSError,ValueError,KeyError) as exc:
        st.error(f'Paper evidence unavailable. {exc}')
    try:
        gap_view(w,other)
    except (OSError,ValueError,KeyError) as exc:
        st.error(f'Legacy observations unavailable. {exc}')
