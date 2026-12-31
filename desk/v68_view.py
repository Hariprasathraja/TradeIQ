"""V6.8 evidence viewer. Read only, including the paper status."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v68_study as study,v68_history as history
from desk.v68 import LABELS,CONTROLS,outcome
from desk.v67_view import gap_view
from desk.v64_view import metric

SCENARIOS = ['Next open','Open · 2× costs','Open · 3×, tight volume','Close · 3×, tight volume']
COLORS = ['#37dcb0','#c5a1fe','#e1b16a','#8babf8','#e78ba3']


def comparisons(panels,i):
    rows = []
    for k,p in panels.items():
        r = p['runs'][i]
        f = r['full']
        rows.append({'Basket':k,**{LABELS[a]:metric(f[a]) for a in LABELS},
            'Switches':len(r['events']),'Costs ₹':round(f['Guard']['fees'],2)})
    return rows


def view(chart,w,other):
    st.subheader('V6.8 · Downside risk and recovery')
    try:
        raw = study.read()
        extra = history.verified()
    except (ValueError,KeyError,OSError) as exc:
        st.error(f'Cannot verify research evidence. {exc}')
        return
    main = {k:p for k,p in raw['panels'].items() if p['complete']}
    if not raw['passed']:
        st.warning('Keep the existing paper rules. The recovery strategy failed the consistency test.')
    st.caption('₹1 lakh per portfolio · 504 trading sessions · 100 stocks across ten preselected baskets. Stock histories were held out. Index and gold histories, and the market periods, were previously studied.')
    i = st.radio('Execution assumptions',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,
                 horizontal=True,key='v68_setting')
    runs = [p['runs'][i] for p in main.values()]
    def count(a,j):
        pairs = [outcome(r['full']['Guard'],r['full'][a]) for r in runs]
        return f"{sum(all(x) if j is None else x[j] for x in pairs)} / {len(pairs)}"
    stats([('Complete baskets',f'{len(main)} / {len(raw["panels"])}','Two distinct market periods',''),
           ('Higher return',count('ETF',0),'Against NIFTYBEES',''),
           ('Lower drawdown',count('ETF',1),'Against NIFTYBEES',''),
           ('Both improved',count('ETF',None),'Against NIFTYBEES','')])
    st.markdown('**Held-out stocks · net return / maximum drawdown**')
    st.dataframe(comparisons(main,i),width='stretch',hide_index=True)
    st.caption('Costs include entry and exit, slippage, impact and estimated charges. Tight volume limits orders to 0.25% of trailing median volume, down from 1%. Gold uses an equity ETF cost proxy. Personal taxes and broker-specific differences are excluded.')
    with st.expander('Strategy rules, coverage and excluded portfolios'):
        st.write('Start with 50% NIFTYBEES, 20% GOLDBEES and 30% in ten equal stock targets. Every five sessions, move the ETF allocation to an even split if seven stocks are at least 10% below their 20-session highs and at most three exceed their averages. Restore the 5:2 split when at least six stocks exceed their 20-session averages or at least six gain 3% or more in five sessions.')
        st.caption('Only completed sessions drive orders. The recovery condition takes priority. Whole shares, cash and liquidity limits can leave some stocks unpurchased. Each basket must have positive net return and improve both measures against all four controls across all settings. Each annual comparison needs at least 60% return wins and 50% joint wins, with no invalid runs.')
        st.dataframe([{'Basket':k,'Member':s,'Reason':v} for k,p in raw['panels'].items()
                      for s,v in p['issues'].items()],width='stretch',hide_index=True)
        st.download_button('Export locked lists and rules',study.PLAN.read_bytes(),'v68-plan.json','application/json')
    other_panels = extra['panels']
    with st.expander('Additional historical checks · excluded from the main results'):
        st.dataframe(comparisons(other_panels,i),width='stretch',hide_index=True)
        st.caption('2024 A includes the NSE-confirmed POLICYBZR decline. Earlier portfolios cover four years and include reconciled UNITECH and RELINFRA bars and Jet Airways in the BZ series. Archive portfolios cover two years of unadjusted prices, including BE trading. Their dividends, corporate actions and execution restrictions are not modeled.')
        st.dataframe([{'Portfolio':k,'Stock':c['symbol'],'Session':c['day'],
                       'Provider close':c['provider'][3],'Archive close':c['exchange'][3]}
                      for k,p in other_panels.items() for c in p['changes']],hide_index=True,width='stretch')
    lookup = {**main,**{'Additional · '+k:p for k,p in other_panels.items()}}
    left,right = st.columns(2)
    key = left.selectbox('Inspect a basket',list(lookup),key='v68_basket')
    b = right.selectbox('Compare against',CONTROLS,index=2,format_func=LABELS.get,key='v68_control')
    p = lookup[key]
    r = p['runs'][i]
    dates = p['dates']
    if key not in main:
        st.info('Supplementary only · '+p['source'])
    st.caption(f"{dates[0]} through {dates[-1]} · {r['held']} of 10 stock targets purchased · "+', '.join(s[:-3] for s in p['symbols']))
    mode = st.radio('Chart',['Cumulative return','Drawdown'],horizontal=True,key='v68_chart')
    def line(values):
        nav = pd.Series(values)+1
        return (100*(nav-1 if mode=='Cumulative return' else nav/nav.cummax().clip(lower=1)-1)).tolist()
    st.caption(mode+' (%) after modeled costs')
    series = [(LABELS[a],line(r['curves'][a]),color) for a,color in zip(LABELS,COLORS)
              if a in ('Guard',b,'Passive') and a in r['curves']]
    if series:
        chart(dates,series)
    st.dataframe([{'Portfolio':LABELS[a],'Return / drawdown':metric(v),'Costs ₹':round(v['fees'],2),
                   'Traded ₹':round(v['traded'],2),'Fills':v['fills'],'Unfilled orders':v['unfilled']}
                  for a,v in r['full'].items()],width='stretch',hide_index=True)
    c = r['counts'][b]
    st.markdown(f"**Annual restarts · both measures improved in {c['both']} of {c['total']} against {LABELS[b]}**")
    st.dataframe([{'Start':x['start'],'End':x['end'],LABELS['Guard']:metric(x['Guard']),LABELS[b]:metric(x[b])}
                  for x in r['annual']],width='stretch',hide_index=True)
    st.markdown('**Defensive moves and recoveries**')
    if r['events']:
        st.caption('Each change uses the preceding close. The last column shows the following 20-session portfolio return minus the selected control, in percentage points. These periods may overlap.')
        st.dataframe([{'Signal':e['signal'],'Execution window starts':e['trade'],
            'ETF target':'50/50' if e['defensive'] else '5:2','Down ≥10%':e['down'],
            'Above mean':e['strong'],'Rebounded ≥3%':e['rebound'],
            '20-session difference (pp)':round(100*(e['Guard']-e[b]),2) if b in e and 'Guard' in e else None}
            for e in r['events']],width='stretch',hide_index=True)
    else:
        st.info('No defensive switches occurred. The strategy held its starting positions.')
    st.download_button('Export portfolio comparison',pd.DataFrame([
        dict(group=group,basket=k,scenario=SCENARIOS[j],portfolio=LABELS[a],start=p['dates'][0],end=p['dates'][-1],**v)
        for group,panels in [('Primary',main),('Supplementary',other_panels)] for k,p in panels.items()
        for j,run in enumerate(p['runs']) for a,v in run['full'].items()]).to_csv(index=False),'v68-comparison.csv')
    st.divider()
    try:
        gap_view(w,other)
    except (ValueError,KeyError,OSError) as exc:
        st.error(f'Cannot verify paper evidence. {exc}')
