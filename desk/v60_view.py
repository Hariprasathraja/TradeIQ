"""Forward evidence, with no broker or live trading controls."""
import json
import pandas as pd
import streamlit as st
from streamlit.runtime import Runtime
from dashboard.ui import stats, money
from data.market import ist_now, behind
from desk.v60 import CHECKS, GROUPS, PANELS, CAPITAL, verify
from desk.v60_feed import KEY, enabled
from desk.v67_reviews import Shadow, review

COLORS = ('#37dcb0','#8babf8','#e1b16a')


@st.cache_resource
def worker():
    w = Shadow()
    try:
        if Runtime.exists() and isinstance(Runtime.instance(),Runtime):
            w.resume()
    except (KeyError,OSError,ValueError) as exc:
        w.message = f'Auto review paused. {exc}'
    return w


def checkpoints(panel):
    rows = []
    done = {c['session']:c for c in panel['checkpoints']}
    for n in CHECKS:
        item = done.get(n,{})
        row = {'Session':n,'Close':item.get('day','—')}
        for label in GROUPS:
            v = item.get('values',{}).get(label)
            row[label] = f"{v['ret']:+.2%} / {v['dd']:.2%}" if v else '—'
        row['Assessment'] = item.get('verdict','Pending')
        rows.append(row)
    st.subheader('Review checkpoints')
    st.caption('Each cell shows net return / maximum drawdown since launch. V5.9 must earn a profit and beat both alternatives on both measures. These periods overlap.')
    st.dataframe(rows,hide_index=True,width='stretch')


def positions(state,panel):
    options = {'V5.9':['Core','Selected'],'Buy and hold':['ETF'],'Passive 70/30':['Core','Equal']}
    label = st.radio('Portfolio',list(options),horizontal=True,key='v60_book')
    rows = []
    for part in options[label]:
        b = panel['books'][part]
        for i,s in enumerate(b['symbols']):
            if b['target'][i] or b['qty'][i]:
                rows.append({'Symbol':s,'Allocation':part,'Signal close ₹':round(state['reference'][s]['Close'],2),
                    'Requested':b['requested'][i],'Pending':b['pending'][i],'Held':b['qty'][i],
                    'Last close ₹':round(state['marks'][s],2),'Value ₹':round(state['marks'][s]*b['qty'][i],2)})
    st.dataframe(rows,hide_index=True,width='stretch')
    books = [panel['books'][k] for k in options[label]]
    st.caption(f"Cash {money(sum(b['cash'] for b in books))} · Expired or cancelled shares {sum(b['expired'] for b in books)} · Orders expire after five sessions.")
    with st.expander('Selection scores and simulated fills'):
        audit = panel['audit']
        st.caption(f"{audit['covered']} of {len(audit['stocks'])} company records available at signal. A preferred stock can be skipped for price or liquidity.")
        st.dataframe([{k:r[k] for k in ('symbol','preferred','score','quality','available','basis')}
                      for r in audit['stocks']],hide_index=True,width='stretch')
        if panel['fills']:
            st.dataframe(panel['fills'],hide_index=True,width='stretch')
        else:
            st.write('No fills yet.')


def results(state,panel,chart):
    curve = panel['curve']
    if not curve:
        st.info('Orders are locked for the next eligible open. No fills or performance observations yet.')
        return
    current = curve[-1]['values']
    if not all(v['valid'] for v in current.values()):
        st.warning('An entry or exit capacity check failed. The comparison is inconclusive.')
    rows = []
    for label,v in current.items():
        rows.append({'Portfolio':label,'Net value':money(v['net']),'Net return':f"{v['ret']:+.2%}",
            'Max drawdown':f"{v['dd']:.2%}",'Costs paid':money(v['fees']),'Est. exit':money(v['exit'])})
    st.dataframe(rows,hide_index=True,width='stretch')
    dates = [state['signal']]+[r['day'] for r in curve]
    chart(dates,[(label,[CAPITAL]+[r['values'][label]['net'] for r in curve],color)
                 for label,color in zip(GROUPS,COLORS)])
    st.caption('Net values include simulated trading costs and estimated costs to exit remaining positions. The final five sessions allow for volume-limited sales.')
    daily = pd.DataFrame([dict(day=r['day'],late=r['late'],portfolio=k,**v)
                          for r in curve for k,v in r['values'].items()])
    st.download_button('Export daily comparisons',daily.to_csv(index=False),'v60-daily.csv')


def view(w,chart,primary):
    st.subheader('V6.0 · Forward paper comparison')
    st.caption(f"V5.2 auto review {'on' if primary.active() else 'off'} · Separate accounts · No broker orders")
    _,state = w.db.read(KEY)
    if state:
        try:
            verify(state)
        except (ValueError,KeyError) as exc:
            st.error(f'Cannot verify this account. {exc}')
            return
    complete = state and state['sessions']>=CHECKS[-1]
    if not complete:
        on = enabled(w.db)
        a,b,c = st.columns([1,1,2])
        try:
            if a.button('Pause auto review' if on else 'Enable auto review',key='v60_auto'):
                w.toggle(not on)
                st.rerun()
            if b.button('Check close now',key='v60_check'):
                with st.spinner('Checking 25 NSE histories…'):
                    state = review(w.db)
                st.rerun()
        except Exception as exc:
            st.warning(str(exc) if isinstance(exc,ValueError) else 'Review failed. Previous records retained.')
        c.caption(f"Auto review {'running' if w.active() else 'inactive'} · {w.message}")
        st.caption('Checks every 15 minutes after 17:00 IST on weekdays while the dashboard server is running. Reload to see new observations.')
    else:
        st.info('252 sessions complete. The trial is closed. No strategy is promoted automatically.')
    if not state:
        st.info('Awaiting the first complete close. No paper orders yet.')
        return
    n = state['sessions']
    if not complete and behind(state['last'],ist_now()):
        st.warning('The latest expected weekday close has not been recorded. Check market holidays or feed availability.')
    key = st.radio('Indian stock group',PANELS,horizontal=True,key='v60_panel')
    panel = state['panels'][key]
    next_due = next((str(i) for i in CHECKS if i>n),'Complete')
    stats([('Sessions',f'{n} / 252',f'Next checkpoint · {next_due}',''),
           ('Last close',state['last'],f"Recorded late · {state['late']}",''),
           ('Starting cash',money(CAPITAL),'Per comparison portfolio',''),
           ('Net return',f"{panel['curve'][-1]['values']['V5.9']['ret']:+.2%}" if n else 'Pending',
            f"V5.9 · {key}",'')])
    st.caption(f"Signal {state['signal']} · Orders locked {pd.Timestamp(state['opened']):%d %b %Y at %H:%M IST} · 70% NIFTYBEES and 30% selected stocks")
    st.caption('Buy and hold owns NIFTYBEES. Passive 70/30 splits the stock budget equally across all 12 names. Both groups share the same ETF and calendar.')
    results(state,panel,chart)
    checkpoints(panel)
    from desk.v61_view import view as execution_checks
    execution_checks(state,key)
    st.subheader('Paper orders and holdings')
    positions(state,panel)
    with st.expander('Data sources and trial receipt'):
        st.write(state['source'])
        if state['observations']:
            st.caption('Latest review · '+state['observations'][-1]['source'])
        st.caption(f"Latest observation {state['observed']} · {len(state['adjustments'])} adjusted price revisions")
        st.write('Only standing orders can fill during a missed review. Prices are adjusted daily bars. Execution uses simulated whole shares, zero brokerage, estimated charges, slippage and price impact. Personal taxes and cash interest are excluded.')
        st.code(state['receipt'])
        st.download_button('Download complete trial record',json.dumps(state,indent=2),'v60-trial.json')
