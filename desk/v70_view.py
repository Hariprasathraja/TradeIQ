"""Price-only allocation study and the independent forward record."""
import json
import pandas as pd
import streamlit as st
from streamlit.runtime import Runtime
from dashboard.ui import stats
from desk import v70_study as study,v70_extra as extra,v70_monitor as monitor
from desk.v70_forward import CHECKS,PARTS
from desk.v70 import LABELS,compare
from desk.v68_view import SCENARIOS,COLORS,gap_view,metric


@st.cache_resource
def observer():
    worker = monitor.Observer()
    if Runtime.exists():
        try:
            worker.resume()
        except (ValueError,KeyError,OSError) as exc:
            worker.message = str(exc)
    return worker


def checkpoints(state):
    rows = []
    amended = {day for obs in state.get('observations',[]) for day,info in
               obs.get('volume_review',obs.get('price_review',{})).get('sessions',{}).items() if info['changes']}
    prices = {day for obs in state.get('observations',[]) for day in
              obs.get('price_review',{}).get('sessions',{})}
    for n in CHECKS:
        if n>len(state['curve']):
            rows.append({'Session':n,'Status':'Pending'})
            continue
        path = state['curve'][:n]
        last = path[-1]
        values = last['values']
        a = values['V70']
        valid = all(v['valid'] for v in values.values())
        ahead = a['ret']>0 and all(a['ret']>v['ret'] and a['dd']<v['dd']
                                    for k,v in values.items() if k!='V70')
        late = sum(r['late'] for r in path)
        status = 'Invalid' if not valid else 'Late records' if late else 'Ahead on both' if ahead else 'Criteria missed'
        verified = sum(row['date'] in amended for row in path)
        recovered = sum(row['date'] in prices for row in path)
        if (verified or recovered) and status=='Ahead on both':
            status = 'Ahead under amended data rules'
        rows.append({'Session':n,'Date':last['date'],'Status':status,'Late':late,'NSE volume sessions':verified,'Price review sessions':recovered,
                    **{LABELS[k]:f"{v['ret']:+.2%} / {v['dd']:.2%}" for k,v in values.items()}})
    return rows


def forward(chart):
    w = observer()
    x = monitor.read()
    n = len(x['curve'])
    late = sum(r['late'] for r in x['curve'])
    st.markdown('**V7.0 paper observation · 2024 A**')
    status = 'Complete' if n==252 else 'Review on' if w.active() else 'Review off'
    st.caption(f"{status} · {w.message} · {n-late} on time · {late} late · {len(x['fills'])} simulated fills across all books")
    if any('price_review' in obs for obs in x['observations']):
        st.caption('This trial includes verified ETF price recoveries. See V7.6 for the dates and source records.')
    if any('volume_review' in obs for obs in x['observations']):
        st.caption('This trial includes exchange-verified volumes under the amended V7.0 rule. See V7.6 for provider differences and receipts.')
    st.progress(n/252,text=f'{n} of 252 future sessions recorded')
    if not n:
        st.info('December 24 closes verified. Targets locked December 26. No fills or measured returns yet. The first eligible open is December 28, 2026.')
    else:
        st.caption('Estimated cumulative return after exit costs (%) through '+x['last'])
        chart([r['date'] for r in x['curve']],[(LABELS[k],[100*r['values'][k]['ret'] for r in x['curve']],c)
              for k,c in zip(PARTS,COLORS)])
    with st.expander('Paper targets, review controls and checkpoints'):
        st.caption('Independent ₹1 lakh simulation. No broker orders. Automatic reviews run only while the dashboard server is awake. Late closes are identified and disqualify a clean timing assessment.')
        if n<252:
            st.button('Pause V7.0 review' if monitor.enabled() else 'Resume V7.0 review',
                      key='review70',on_click=w.toggle,args=(not monitor.enabled(),))
        rows = []
        for key in PARTS['V70']:
            book = x['books'][key]
            for j,s in enumerate(book['symbols']):
                rows.append({'Symbol':s,'Signal score':x['scores'].get(s),
                    'Requested':book['requested'][j],'Pending':book['pending'][j],'Held':book['qty'][j],
                    'Latest close ₹':round(x['history'][s][-1][3],2)})
        st.dataframe(rows,hide_index=True,width='stretch')
        st.caption('The 2024 A forward roster was fixed before testing. KDDL ranked in the top five but one share cost more than its ₹4,000 target. No substitution. Checkpoints require a positive return with a lower drawdown and a higher return than each control.')
        st.dataframe(checkpoints(x),hide_index=True,width='stretch')
        if x['fills']:
            st.dataframe(x['fills'],hide_index=True,width='stretch')
        st.download_button('Export V7.0 paper evidence',json.dumps(x,allow_nan=False),'v70-paper.json','application/json')


def differences(r):
    row = {}
    for a,b,name in [('V70','Price','Allocation'),('Price','Select','Remove quality'),
                     ('Select','Combined','Remove defense'),('V70','Combined','Total')]:
        x,y = r['full'][a],r['full'][b]
        row[name+' (pp)'] = round(100*(x['net']-y['net']),2) if x['feasible'] and y['feasible'] else None
    return row


def export(main,more):
    return pd.DataFrame([dict(sample=g,basket=k,execution=SCENARIOS[i],portfolio=LABELS[a],
        start=p['dates'][0],end=p['dates'][-1],**v)
        for g,panels in [('Primary',main),('Supplementary',more)] for k,p in panels.items()
        for i,r in enumerate(p['runs']) for a,v in r['full'].items()]).to_csv(index=False)


def view(chart,w,other):
    st.subheader('V7.0 · Allocation and forward evidence')
    try:
        raw = study.read()
        more = extra.verified()['panels']
    except (ValueError,KeyError,OSError) as exc:
        st.error(f'Cannot verify research evidence. {exc}')
        return
    main = {k:p for k,p in raw['panels'].items() if p['complete']}
    if not raw['passed']:
        st.warning('Research only. The 50/30/20 allocation failed the consistency test. Both existing paper strategies remain unchanged.')
    st.caption('50% NIFTYBEES · 30% GOLDBEES · 20% in five stock targets ranked by momentum and downside resilience. Hold through 504 sessions. The 120 candidates were new to the study. Market periods and ETF histories were reused.')
    i = st.radio('Execution assumptions',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,horizontal=True,key='v70_cost')
    b = st.selectbox('Compare V7.0 against',[k for k in LABELS if k!='V70'],format_func=LABELS.get,
                     index=list(LABELS).index('GoldMix')-1,key='v70_control')
    runs = [v['runs'][i] for v in main.values()]
    c = compare([r['full'] for r in runs],'V70',b)
    stats([('Complete baskets',f'{len(main)} / {len(raw["panels"])}','Primary sample','')]+[
        (name,f"{c[field]} / {c['total']}",LABELS[b],'')
        for name,field in [('Higher return','higher'),('Lower drawdown','lower'),('Both improved','both')]])
    if c['invalid']:
        st.info(f"{c['invalid']} infeasible comparison remains in the denominator.")
    def table(panels):
        return [{'Basket':k,**{LABELS[a]:metric(p['runs'][i]['full'][a])
               for a in dict.fromkeys(['V70',b,'Combined','Price','ETF'])}} for k,p in panels.items()]
    st.caption('Cumulative net return / maximum drawdown. Base orders start at the next open. Costs include estimated charges, impact, slippage and liquidation. Tight volume reduces participation from 1% to 0.25%.')
    st.dataframe(table(main),width='stretch',hide_index=True)
    try:
        forward(chart)
    except (OSError,ValueError,KeyError) as exc:
        st.error(f'Paper evidence unavailable. {exc}')
    with st.expander('Return attribution and annual restarts',expanded=True):
        st.caption('Percentage points from V6.9 to V7.0. First remove defensive switches, then remove quality from stock ranking, then move ten points from stocks to gold. Whole-share rounding and costs are included.')
        st.dataframe([{'Basket':k,**differences(p['runs'][i])} for k,p in main.items()],hide_index=True,width='stretch')
        annual = [x['full'] for r in runs for x in r['annual']]
        rows = []
        for name in LABELS:
            if name=='V70':
                continue
            f,y = compare([r['full'] for r in runs],'V70',name),compare(annual,'V70',name)
            rows.append({'Control':LABELS[name],'Full return wins':f['higher'],'Full drawdown wins':f['lower'],
                'Full joint wins':f['both'],'Invalid':f['invalid'],'Annual joint wins':y['both'],'Annual invalid':y['invalid']})
        st.caption(f"{len(runs)} full portfolios and {len(annual)} separate one-year starts. Each new start ranks stocks again.")
        st.dataframe(rows,hide_index=True,width='stretch')
    with st.expander('Historical coverage and exchange corrections'):
        st.dataframe([{'Basket':k,'Symbol':s,'Reason':v} for k,p in raw['panels'].items()
                      for s,v in p['issues'].items()],hide_index=True,width='stretch')
        st.markdown('**Supplementary only · excluded from the main counts**')
        st.caption('2023 B reconciles a fivefold GPIL price and volume unit change. 2024 A restores 33 IIFL sessions using exchange quotes between matching endpoints after a ticker change.')
        st.dataframe(table(more),hide_index=True,width='stretch')
        st.caption('The plan requires all 12 portfolios, positive returns, higher return and lower drawdown against six controls in every scenario. Annual restarts need 60% return wins and 50% joint wins with no invalid runs. V6.9 uses lagged accounts that may be restated. Gold uses an ETF cost proxy. Personal taxes are excluded.')
        st.download_button('Export V7.0 plan',study.PLAN.read_bytes(),'v70-plan.json','application/json')
    choices = {**main,**{'Additional · '+k:p for k,p in more.items()}}
    l,r = st.columns(2)
    key = l.selectbox('Inspect a basket',list(choices),key='v70_basket')
    mode = r.radio('Chart',['Drawdown','Cumulative return'],horizontal=True,key='v70_chart')
    p = choices[key]
    run = p['runs'][i]
    if key not in main:
        st.info('This additional replay is excluded from primary counts.')
    st.caption(f"{mode} (%) · {p['dates'][0]} through {p['dates'][-1]}")
    def line(v):
        nav = pd.Series(v)+1
        return (100*(nav-1 if mode=='Cumulative return' else nav/nav.cummax().clip(lower=1)-1)).tolist()
    series = [(LABELS[a],line(run['curves'][a]),color)
              for a,color in zip(dict.fromkeys(['V70',b,'Combined','Price']),COLORS) if a in run['curves']]
    if series:
        chart(p['dates'],series)
    st.dataframe([{'Portfolio':LABELS[a],'Return / drawdown':metric(v),'Costs ₹':round(v['fees'],2),
        'Traded ₹':round(v['traded'],2),'Stock positions':v.get('stocks'),'Fills':v['fills']}
        for a,v in run['full'].items()],hide_index=True,width='stretch')
    st.download_button('Export V7.0 comparisons',export(main,more),'v70-comparisons.csv','text/csv')
    st.divider()
    try:
        gap_view(w,other)
    except (OSError,ValueError,KeyError) as exc:
        st.error(f'Cannot verify legacy paper trials. {exc}')
