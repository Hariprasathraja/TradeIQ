"""Reconciliation status, control and audit trail for the dashboard-only observation."""
import json
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v76, v70_monitor
from desk.v67_reviews import eligible
from desk.v70_view import observer, forward, gap_view
from desk.v74_view import paper_rows, guidance


def explain(review,state):
    if review['outcome']=='Recorded':
        return 'Recorded' if state['receipt']==review['recorded'] else 'Earlier record'
    if review['prior']!=state['receipt']:
        return 'Earlier check'
    return 'Blocked'


def details(review):
    labels = [x['day'] for x in review['checks']]
    if not labels:
        return
    selected = st.selectbox('Session',labels,key='v76_day') if len(labels)>1 else labels[0]
    x = review['checks'][labels.index(selected)]
    st.caption(f"Session {selected} · Checked {review['stamp'][:19].replace('T',' ')} IST · {review['outcome']}")
    if 'error' in x:
        st.warning('Could not verify the primary exchange file. '+x['error'])
        return
    rows = x['rows']
    volumes = sum(r['Volume difference'] not in (None,0) for r in rows)
    n = len(rows)
    stats([('Prices consistent',f"{sum(r['Prices']=='Consistent' for r in rows)} / {n}",'Adjusted provider vs NSE',''),
           ('Volume differences',str(volumes),'Original exact check','down' if volumes else ''),
           ('Matched quotes',f"{x['matched']} / {n}",'Provider and daily archive',''),
           ('NSE reports agree',f"{x['confirmed']} / {n}",'Three exchange reports','')])
    if x['matched']!=n:
        st.warning('This attempt had incomplete provider checks. One unmatched quote blocked the batch at that time.')
    if x['confirmed']<n:
        st.info('Some supplementary exchange records are missing or disagree. See the NSE checks column below.')
    st.caption('This table preserves the original Yahoo check. A separate volume review can use the three reports from NSE when only traded quantities differ. Volume difference is Yahoo minus NSE.')
    frame = pd.DataFrame(rows).rename(columns={'Provider volume':'Yahoo volume','Status':'Provider check'})
    frame = frame.sort_values('Provider check',key=lambda z:z.eq('Matched'),kind='stable')
    st.dataframe(frame[['Symbol','Provider check','NSE checks','Volume difference','Yahoo volume',
                         'NSE volume','Daily report','Delivery report','Prices']],hide_index=True,width='stretch')
    with st.expander('Sources and evidence'):
        for tag,source in x['sources'].items():
            st.write(tag.title(),source['url'])
            st.caption(source.get('sha256') or 'Source unavailable · '+source.get('error','Unknown'))
        st.download_button('Export quote table',frame.to_csv(index=False),
                           'v76-'+selected+'.csv','text/csv')
        st.download_button('Export review evidence',json.dumps(review,allow_nan=False,indent=2),
                           'v76-'+review['stamp'][:19].replace(':','-')+'.json','application/json')


@st.fragment(run_every='60s')
def panel():
    worker = observer()
    try:
        state = v70_monitor.read()
        now = v76.fw.ist_now()
        status,message = guidance(state,now,worker.active())
        pending = worker.active() and eligible(now) and state['last']<str(now.date()) and len(state['curve'])<252
        ready = hasattr(worker,'review_lock')
        busy = ready and worker.review_lock.locked()
        left,right = st.columns([3,1])
        left.markdown('**V7.0 paper review · '+status+'**')
        left.caption(message)
        if right.button('Check again',key='v76_retry',disabled=not pending or not ready or busy,
                        help='Retry the normal paper review with fresh provider quotes. All original checks apply.'):
            with st.spinner('Checking the pending paper session…'):
                try:
                    worker.message = worker.tick(None)
                except ValueError as exc:
                    worker.message = str(exc)
                except Exception:
                    worker.message = 'Feed or ledger unavailable. Automatic checks will retry.'
            st.rerun()
        if not ready:
            st.warning('Restart the dashboard server once to activate reconciliation history.')
        if busy:
            st.caption('Review in progress. The table below shows the previous completed check.')
        else:
            st.caption(worker.message)
        if getattr(worker,'audit_error',''):
            st.warning(worker.audit_error)
        count = len(state['curve'])
        checkpoint = next((c for c in v76.fw.CHECKS if count<c),252)
        st.progress(count/checkpoint,text=f"{count} of {checkpoint} sessions · {sum(r['late'] for r in state['curve'])} late · {len(state['fills'])} simulated fills across all books")
        if pending:
            st.caption('Keep the dashboard server running and the PC awake and online. Automatic retries run every 15 minutes on trading evenings. A later catch-up is flagged as late.')
        elif not worker.active() and count<252:
            st.info('Automatic reviews are off. Check the paper controls below.')
        elif count<252:
            st.caption('Reviews run after 5 PM IST on trading days while the server is awake. This page refreshes every minute.')
        rows = paper_rows(state)
        if rows:
            st.dataframe(pd.DataFrame(rows).round(5),hide_index=True,width='stretch')
        checks = v76.history()
        if not checks:
            st.info('No V7.6 review history yet. A completed attempt will appear here.')
            return
        latest = checks[0]
        if explain(latest,state).startswith('Earlier') or latest['through']<str(v76.feed.latest(now).date()):
            st.info('Showing an earlier check. The current paper ledger is shown above.')
        from desk.trial_health import show_correction
        from desk.volume_view import panel as volume_panel
        from desk.feed_retry import panel as retry_panel
        retry_panel(state)
        volume_panel(state)
        show_correction(state)
        st.markdown('**Original paper review history**')
        options = ['Latest']+[r['stamp'] for r in checks]
        chosen = st.selectbox('Review time · IST',options,format_func=lambda s:s[:19].replace('T',' '),
                              key='v76_check') if len(options)>1 else options[0]
        review = latest if chosen=='Latest' else checks[options.index(chosen)-1]
        accepted = any(obs.get('volume_review',{}).get('checked')==review['stamp']
                       for obs in state['observations'])
        if any(obs.get('price_review',{}).get('checked')==review['stamp'] for obs in state['observations']):
            st.info('The original check below was subsequently reconciled using verified ETF prices.')
        elif accepted:
            st.info('The original check below was subsequently reconciled using verified NSE volume.')
        elif review['reason']:
            st.caption('Review message · '+review['reason'])
        details(review)
        with st.expander('Recent attempts · newest first'):
            st.dataframe([{'Time IST':c['stamp'][:19].replace('T',' '),'Through':c['through'],
                           'Outcome':c['outcome'],'Message':c['reason'],
                           'Sessions checked':len(c['checks'])} for c in checks],
                         hide_index=True,width='stretch')
            st.caption('Shows up to 50 attempts. Every retry is stored separately. Blocked attempts do not count as sessions.')
    except (OSError,ValueError,KeyError,TypeError) as exc:
        st.error(f'Unable to verify paper or review history. {exc}')


def view(chart,w,other):
    st.subheader('V7.6 · Market data reconciliation')
    panel()
    with st.expander('Paper targets, controls and checkpoints'):
        try:
            forward(chart)
        except (OSError,KeyError,ValueError) as exc:
            st.error(f'Unable to verify the V7.0 portfolio. {exc}')
    with st.expander('Earlier paper accounts'):
        try:
            gap_view(w,other)
        except (OSError,KeyError,ValueError) as exc:
            st.error(f'Unable to verify earlier accounts. {exc}')
