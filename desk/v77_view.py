"""Inspect the candidate quote gate and the original observer side by side."""
import json

import pandas as pd
import streamlit as st

from dashboard.ui import stats
from desk import v77 as v, v77_monitor as monitor, v70_monitor
from desk.v70_view import observer, forward
from desk.v74_view import guidance


@st.cache_resource
def watch():
    worker = monitor.Watch(observer())
    worker.resume()
    return worker


def detail(check):
    frame = pd.DataFrame(check['rows']).rename(columns={
        'Provider volume':'Yahoo units','NSE volume':'NSE units','Status':'Original check',
        'Decision':'V7.7 decision','Volume difference':'Yahoo minus NSE'})
    frame = frame.sort_values('Original check',key=lambda x:x.eq('Matched'),kind='stable')
    st.dataframe(frame[['Symbol','Original check','V7.7 decision','NSE close','NSE units','Yahoo units',
                        'Yahoo minus NSE','NSE checks','Prices']],hide_index=True,width='stretch')
    if not check['bars']:
        st.warning('Incomplete session. No verified batch is available for this date.')
    else:
        bars = pd.DataFrame.from_dict(check['bars'],orient='index',
                columns=['Previous close','Open','High','Low','Close','NSE volume'])
        bars['NSE volume'] = bars['NSE volume'].astype(int)
        st.download_button('Export verified NSE bars',bars.to_csv(index_label='Symbol'),
                           'nse-'+check['day']+'.csv','text/csv')
    with st.expander('Source files and checksums'):
        for key,meta in check['sources'].items():
            st.markdown(f"[{key.title()}]({meta['url']})")
            st.caption(meta['sha256'])


@st.fragment(run_every='60s')
def panel():
    report = v.verified(v.REPORT)
    history,known = report['history'],report['known']
    rows = monitor.records()
    good,status = monitor.status(rows)
    paper = observer()
    old = v70_monitor.read()
    paper_status,_ = guidance(old,v.fw.ist_now(),paper.active())
    stats([('On time',f'{good} / 21',status,''),
           ('Dates checked',str(len(rows)),f"{sum(d['late'] for d in rows)} late",''),
           ('V7.0 paper trial',f"{len(old['curve'])} / 252",paper_status,''),
           ('Paper fills',str(len(old['fills'])),'Across original books','')])
    worker = watch()
    st.caption(('Study active' if worker.active() and paper.active() else 'Study paused')+' · '+worker.message)
    st.caption('Keep the server awake and online after 5 PM IST. Pausing the V7.0 observer also pauses new study downloads. The first complete check is retained even if it fails.')
    st.markdown('**Forward validation · December 29, 2026 to January 27, 2027**')
    st.progress(len(rows)/21,text=f'{len(rows)} of 21 sessions checked')
    if rows:
        st.dataframe([dict(v.summary([d['check']])[0],Timing='Late' if d['late'] else 'On time',
                          Checked=d['stamp'][:19]) for d in rows],hide_index=True,width='stretch')
    else:
        st.info('Awaiting the first new trading close. The December 28 discrepancy is excluded from this count.')
    from desk.trial_health import show_correction
    st.markdown('**December 28 · original evening sample**')
    st.caption('All three NSE reports agreed on 12 volumes. The two additional reports come from the same exchange. Yahoo remains a separate price check. V7.0 now has a separate volume review. This 21-session study remains independent.')
    stats([('Exact matches',f"{known['exact']} / 12",'Original quote rule',''),
           ('Verified by V7.7',f"{known['accepted']} / 12",'December 28 only',''),
           ('Earlier sessions',f"{sum(bool(r['bars']) for r in history)} / {len(history)}",'Complete under V7.7',''),
           ('Earlier exact',f"{sum(r['exact']==12 for r in history)} / {len(history)}",'Complete under original rule','')])
    options = {d['check']['day']:d['check'] for d in reversed(rows)}
    options.update({r['day']:r for r in [known,*reversed(history)]})
    day = st.selectbox('Inspect a session',list(options),key='v77_date')
    detail(options[day])
    with st.expander('Earlier sample · all 10 sessions'):
        st.caption('Exact and Accepted count securities out of 12. Both ETFs lacked a current or previous Yahoo quote on December 18, 21 and 22. Missing checks remain in the denominator.')
        st.dataframe(v.summary(history),hide_index=True,width='stretch')
    show_correction(old)
    st.download_button('Export study evidence',json.dumps(dict(report=report,forward=rows),indent=2),
                       'v77-evidence.json','application/json')


def view(chart):
    st.subheader('V7.7 · NSE volume validation')
    st.caption('Data quality study only · No paper orders or strategy changes · 21 complete, on-time sessions required before review')
    try:
        panel()
        with st.expander('Original V7.0 paper trial and controls'):
            forward(chart)
    except (KeyError,ValueError,TypeError,OSError) as exc:
        st.error(f'Unable to verify study or portfolio evidence. {exc}')
