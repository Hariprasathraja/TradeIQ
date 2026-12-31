"""Forward comparison with separately labeled checkpoints and executable evidence."""
import pandas as pd
import streamlit as st

from dashboard.ui import stats
from desk import v81 as e, v81_monitor as m
from desk.v79_view import progress, COLORS


@st.cache_resource
def watch():
    runner = m.Watch()
    runner.resume()
    return runner


def table(rows,mode):
    return pd.DataFrame([{'Date':r['day'],'Portfolio':name,'Late':r['late'],
            'Net %':100*b['net'],'Max drawdown %':100*b['dd'],'Paid ₹':b['fees'],
            'Exit estimate ₹':b['reserve'],'Cash ₹':b['cash'],'Nifty units':b['held'][0],
            'Gold units':b['held'][1],'Fills':b['count'],'Valid':b['valid']}
        for r in rows for name in e.BOOKS for b in [r['values'][mode][name]]])


@st.fragment(run_every='60s')
def board(chart):
    try:
        worker = watch()
        doc,pin = m.locked()
        rows = m.read()
        active = worker.allowed() and worker.active()
    except (OSError,ValueError,TypeError,KeyError,IndexError) as exc:
        st.error(f'Forward evidence requires review. {exc}')
        return
    n = max(0,len(rows)-1)
    late = sum(r['late'] for r in rows)
    upcoming = m.DAYS[len(rows)] if len(rows)<len(m.DAYS) else 'Complete'
    stages = [{'Sessions':k,'Scheduled close':m.DAYS[k],'Decision':e.decision(rows,k)} for k in e.CHECKS]
    stats([('Scored sessions',f'{n} / {e.END}','After the first signal',''),
           ('Next close',upcoming,'After 5 PM IST',''),
           ('Late reviews',str(late),'Includes initial signal','down' if late else ''),
           ('Dashboard checks','Running' if active else 'Paused','Every 15 minutes','up' if active else '')])
    st.progress(n/e.END)
    if not active:
        st.warning('Forward collection is paused. Check the dashboard paper review setting.')
    else:
        st.caption(worker.message)
    if late:
        st.warning('Late records are reconstructed for inspection. The on-time requirement was missed.')
    if not rows:
        st.info('Awaiting the first verified close on December 29. Earliest simulated entry is December 30, 2026. There are no forward returns yet.')
    elif not n:
        st.info('Initial signal recorded. No returns until the next verified session.')
    elif any(x['Decision'] in ('Invalid fills','Criteria missed') for x in stages):
        st.warning('The strategy missed a required checkpoint. Keep it in research.')
    elif n==e.END and not late:
        st.success('All four checkpoints met the locked criteria. Independent review required.')
    elif not late:
        st.info('Forward evidence is still accumulating. No strategy change.')
    if rows:
        last = rows[-1]
        mode = st.radio('Execution costs',e.MODES,horizontal=True,key='v81_costs')
        a = last['values'][mode][e.BOOKS[0]]
        if n:
            frame = table(rows[1:],mode)
            st.markdown('**Results through '+last['day']+'**')
            st.dataframe(frame.tail(len(e.BOOKS)).drop(columns=['Date','Late']).round(2),
                         hide_index=True,width='stretch')
            st.caption('Net returns include estimated exit fees. Drawdown is the largest peak-to-trough loss since entry. Initial fill quality is assessed at session five.')
            chart([r['day'] for r in rows],[(name,[100*r['values'][mode][name]['net'] for r in rows],color)
                  for name,color in zip(e.BOOKS,COLORS)],260)
            st.download_button('Export daily results',frame.to_csv(index=False),'v81-'+mode+'.csv','text/csv')
        st.markdown('**Last verified NSE close and next simulated requests**')
        st.caption(last['day']+' · Recorded '+last['stamp'][:19].replace('T',' ')+' IST · Slower recovery only. Negative units indicate sales.')
        st.dataframe(pd.DataFrame([{'ETF':s,'Open ₹':bar[1],'Close ₹':bar[4],'Volume':int(bar[5]),
             'Held':a['held'][j],'Requested units':a['pending'][j]}
             for j,(s,bar) in enumerate(zip(e.ASSETS,last['bars']))]),hide_index=True,width='stretch')
        fills = [f for r in rows for f in r['values'][mode][e.BOOKS[0]]['fills']]
        if fills:
            with st.expander('Simulated fills and charges'):
                st.dataframe(pd.DataFrame(fills),hide_index=True,width='stretch')
        for item in stages:
            if item['Sessions']<=n:
                for name,b in rows[item['Sessions']]['values'][mode].items():
                    item[name] = f"{b['net']:+.2%} / {b['dd']:.2%}"
    st.markdown('**Predefined checkpoints**')
    st.caption('Cumulative net return / maximum drawdown. Each decision requires a profit, higher return and smaller drawdown than every benchmark at both cost levels.')
    st.dataframe(pd.DataFrame(stages),hide_index=True,width='stretch')
    with st.expander('Locked rules and evidence'):
        st.caption('Registered '+doc['created'][:19].replace('T',' ')+' IST · SHA-256 '+pin)
        st.write('₹100,000 per portfolio. Compare slower recovery with NIFTYBEES alone and passive equity/gold mixes of 70/30 and 85/15. Passive weights drift.')
        st.write('Start with 85% equity and 15% gold. Move to 40% equity, 40% gold and 20% cash on a 12% decline from the 126-session high below the 200-session average and 21-session lag. Recover above the 50-session average and 21-session lag. Pause protection for 21 sessions after recovery unless down 22%.')
        for k in ('execution','data','rule'):
            st.write(doc[k])
        st.download_button('Download fixed plan',m.PLAN.read_bytes(),'v81-plan.json','application/json')
        if rows:
            st.download_button('Download observation history',m.encode(rows),'v81-evidence.json','application/json')


def view(chart):
    st.subheader('V8.1 · Slower recovery forward comparison')
    st.caption('Paper research only · Keep the dashboard server online after 5 PM IST. Existing paper allocations stay unchanged.')
    board(chart)
    progress()
