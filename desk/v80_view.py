"""Read-only V8.0 decision report and side-by-side portfolio diagnostics."""
import streamlit as st
import pandas as pd
from dashboard.ui import stats
from desk import v80 as e, v80_study as study, v80_metrics as metrics
from desk.v79_view import progress

GROUPS={'Nifty replay · 2016–25':[e.ARCHIVE],
        'International · 2006–25':e.FOREIGN,'Additional India · 2022–25':e.FRESH_IN}
BENCH=(e.HOLD,e.MIX,e.MATCH,e.SLOW,e.OLD)
COLORS=('#3AD9AF','#92A8FF','#EDB752')


def portfolio_table(q,up):
    return pd.DataFrame([{'Portfolio':name,'Net %':100*q[name]['net'],
        'Drawdown %':100*q[name]['dd'],'Costs':q[name]['fees'],'Fills':q[name]['trades'],
        'Equity %':100*q[name]['exposure'],'Turnover ×':q[name]['turnover'],
        'Up capture %':100*up[name] if up.get(name) is not None else None,
        'Valid':q[name]['valid']} for name in e.BOOKS]).dropna(axis=1,how='all').round(2)


def chart_view(chart,q,other,capital):
    plot=st.radio('Compare paths',['Net return','Drawdown','Trailing year'],horizontal=True,key='v80_plot')
    a=metrics.rolling(q,capital,e.MODEL)
    labels=list(dict.fromkeys([e.MODEL,other,e.HOLD]))
    if plot=='Trailing year':
        chart(a['Ending month'].tolist(),[(b,metrics.rolling(q,capital,b)['Net %'].tolist(),c)
            for b,c in zip(labels,COLORS)],270)
    else:
        chart([r[0] for r in q[e.MODEL]['curve']],[(b,[100*(r[1]/capital-1 if plot=='Net return' else -r[2])
              for r in q[b]['curve']],c) for b,c in zip(labels,COLORS)],270)
    day=a.loc[a['Net %'].idxmin()]
    st.markdown('**Consistency across rolling years**')
    st.caption('Overlapping 12-month returns from the continuous base simulation. Each month-end moves the window forward one month.')
    stats([('Profitable',f'{a.Profitable.sum()} / {len(a)}','V8.0',''),
           ('Beat equity ETF',f'{a.Ahead.sum()} / {len(a)}','V8.0',''),
           ('Worst year',f"{day['Net %']:+.2f}%",'Ending '+day['Ending month'],''),
           ('ETF that year',f"{day['Hold %']:+.2f}%",'Same dates','')])
    with st.expander('Inspect month-end returns and trades'):
        st.dataframe(a.round(2),hide_index=True,width='stretch')
        st.download_button('Export rolling returns',a.to_csv(index=False),'v80-rolling.csv','text/csv')
        f=pd.DataFrame(q[e.MODEL]['fills'])
        st.dataframe(f.round(4),hide_index=True,width='stretch')
        st.download_button('Export simulated fills',f.to_csv(index=False),'v80-fills.csv','text/csv')


def view(chart):
    st.subheader('V8.0 · Equity, gold and recovery')
    try:
        data=study.read()
    except (ValueError,KeyError,TypeError,OSError) as err:
        st.error(f'Cannot verify V8.0 evidence. {err}')
        return
    st.warning('Keep the current paper rules. V8.0 missed the consistency standard. The Nifty replay was profitable in all five two-year periods and beat equity buy-and-hold in two.')
    progress()
    panels=data['panels']
    left,right=st.columns([3,2])
    group=left.selectbox('Evidence',list(GROUPS),key='v80_group')
    names=GROUPS[group]
    mode=right.selectbox('Execution',list(e.MODES),key='v80_mode')
    available=[k for k in names if 'error' not in panels[k]]
    if not available:
        st.warning('All six planned comparisons lack sufficient data. None is counted as a success.')
        st.dataframe([{'ETF':s,'Reason':panels[s]['error']} for s in names],hide_index=True,width='stretch')
        st.caption('Yahoo returned no NIFTYIETF history. HDFCNIFTY and HDFCGOLD coverage starts in June 2023. The original test requires data before January 2022.')
        return
    if e.ARCHIVE in names:
        st.caption('Previously studied Indian dates · ₹100,000 initial capital · Includes the archived V5.3 NSE corrections.')
    else:
        st.caption('Six equity ETFs new to this study series · $10,000 each · Shared dates, gold and bond data. The windows overlap across markets.')
    st.markdown('**Two-year resets against equity buy-and-hold**')
    totals=study.counts(panels,names,mode)
    stats([(label,f"{totals[k]} / {totals['total']}",'V8.0','')
           for label,k in [('Profitable','profit'),('Higher return','ahead'),('Smaller loss from peak','safer'),('All three','passed')]])
    if totals['valid']<totals['total']:
        st.caption(f"{totals['total']-totals['valid']} comparison(s) failed execution checks and remain in the denominator.")
    st.dataframe(metrics.scoreboard(panels,names,mode),hide_index=True,width='stretch')
    l,r=st.columns(2)
    key=l.selectbox('Equity ETF',available,key='v80_market')
    other=r.selectbox('Compare V8.0 with',BENCH,key='v80_control')
    panel=panels[key]
    full=panel['scenarios'][mode]['full']
    a,b=full[e.MODEL],full[other]
    st.markdown('**Continuous investment**')
    st.caption(f"{a['first']} to {a['last']} · Cumulative returns after modeled costs · "+('INR' if key==e.ARCHIVE else 'USD'))
    stats([('V8.0 net',f"{a['net']:+.2%}",'Full run',''),
           ('Return gap',f"{100*(a['net']-b['net']):+.2f} pp",other,''),
           ('Drawdown',f"{a['dd']:.2%}",'Peak to trough',''),
           ('Drawdown saved',f"{100*(b['dd']-a['dd']):+.2f} pp",other,'')])
    st.dataframe(portfolio_table(full,panel['up'] if mode=='Base' else {}),hide_index=True,width='stretch')
    st.caption('Turnover is total traded value divided by initial capital. Up capture compares the sum of monthly returns during positive equity ETF months with that of the ETF.')
    if mode=='Base':
        chart_view(chart,full,other,100000 if key==e.ARCHIVE else 10000)
    st.markdown('**Individual two-year periods**')
    resets=metrics.records(panels,[key],mode,control=other)
    st.dataframe(resets.drop(columns=['ETF','Profitable','Ahead','Safer']).round(2),hide_index=True,width='stretch')
    st.download_button('Export all planned periods',metrics.records(panels,list(e.PANELS),mode,control=other).to_csv(index=False),'v80-resets.csv','text/csv')
    with st.expander('Allocation, safeguards and limitations'):
        st.write('The core holds 85% equity and 15% gold. Protection starts when the equity ETF falls at least 12% from its 126-session high, sits below the 200-session average and trails its price 21 sessions ago. Protection holds 40% equity, 40% gold and 20% cash in India or short Treasury bonds for the US-listed tests.')
        st.write('Restore the core above both the 10-session average and the price 10 sessions ago. The slower control uses 50 and 21 sessions. After recovery, protection waits 21 sessions unless the decline reaches 22%. Quarterly checks require 10 percentage points of drift and room for twice the estimated fees.')
        st.write('Passive allocations start at the named equity and gold weights and drift. Execution uses prior signals, adjusted units, trailing median volume limits and liquidation over the last five sessions. Personal taxes and currency conversion are excluded. These simulations do not authorize trades.')
        st.caption('Passing requires profit, a higher net return and lower drawdown than all three passive controls in every complete run and two-year reset under all five execution settings. Missing comparisons prevent a pass.')
