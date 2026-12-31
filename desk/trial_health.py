"""Read-only checks shared by the paper desk and the quote reconciliation page."""
import pandas as pd
import streamlit as st

from desk import dec28_check as correction, v70_monitor, v77_monitor, v81_monitor
from desk import v76
from desk.v81_feed import ASSETS, fetch

PIN = '9ad27855fc75f201f5c9b507771b6b0cf8a8e43c89ec3b656407e9705ce3c8f6'
DAY = str(correction.DAY.date())


@st.cache_data(show_spinner=False,ttl=300,max_entries=2)
def _verified(file_digest):
    result = correction.read()
    if result['receipt']!=PIN:
        raise ValueError('Unrecognized December 28 receipt.')
    return result


def receipt():
    return _verified(v81_monitor.digest(correction.FILE))


def pending_message(state, now, expected):
    # The receipt establishes the quotes, never a fill or a clean timing record.
    if state.get('receipt')!=v70_monitor.START_RECEIPT or not correction.FILE.exists():
        return None
    d = receipt()
    if pd.Timestamp(d['stamp'])>now or d['verification']['start']!=state['receipt']:
        return None
    if expected==DAY:
        return 'Quotes verified', 'December 28 matched 12/12. Ledger posting awaits the next evening review and will be late.'
    return 'Batch pending', f'December 28 matched 12/12 on recheck. The ledger is checking outstanding sessions through {expected}.'


def shared(state, records, validation):
    """Compare source identities by date. V7.7 can hold an incomplete price batch."""
    paper = {day:ref for obs in state['observations'] for day,ref in obs['sources'].items()}
    quotes = {r['check']['day']:r['check'] for r in validation}
    count = 0
    for row in records:
        day = row['day']
        if day in paper:
            if paper[day]!=row['refs']['primary']:
                raise ValueError('Paper and ETF exchange files differ for '+day)
            count += 1
        if day in quotes:
            check = quotes[day]
            if any(check['sources'][k]!=row['refs'][k] for k in ('primary','daily','delivery')):
                raise ValueError('Quote study sources differ for '+day)
            if check['bars'] and [check['bars'][s] for s in ASSETS]!=row['bars']:
                raise ValueError('Quote study ETF prices or volumes differ for '+day)
    return count


def source_check(rows):
    if rows:
        last = rows[-1]
        bars,refs = fetch(pd.Timestamp(last['day']),v81_monitor.DIR)
        if bars!=last['bars'] or refs!=last['refs']:
            raise ValueError('Latest ETF observation does not match archived reports.')


def show_correction(state):
    doc = receipt()
    items = doc['verification']['rows']
    changed = [r for r in items if r['prior']!=r['current']]
    recorded = state['last']>=DAY
    st.caption('December 28 · 12/12 Yahoo prices and volumes matched NSE on '+doc['stamp'][:19].replace('T',' ')+
               ' IST · '+('Posted to the paper ledger.' if recorded else 'Verified separately. No ledger credit yet.'))
    recoveries = [obs for obs in state.get('observations',[]) if 'recovery' in obs]
    if recoveries:
        last = recoveries[-1]
        st.caption('Prior sessions posted late · '+', '.join(last['sources'])+
                   ' · Actual review '+last['timestamp'][:16].replace('T',' ')+' IST. These sessions cannot qualify as on time.')
    with st.expander('Inspect the December 28 correction'):
        st.write(f'{len(changed)} Yahoo volume figures changed. All three exchange files matched the archived copies. Both ETF rows match the frozen V8.1 starting data.')
        frame = pd.DataFrame(items).rename(columns={'symbol':'Symbol','prior':'Original Yahoo units',
            'current':'Revised Yahoo units','nse':'NSE units','close':'NSE close ₹'})
        st.dataframe(frame[['Symbol','Original Yahoo units','Revised Yahoo units','NSE units','NSE close ₹']],
                     hide_index=True,width='stretch')
        st.caption('The recheck does not replace the original failed attempts or count as a forward session.')
        st.download_button('Download verification receipt',v81_monitor.encode(doc),
                           'dec28-verification.json','application/json',key='dec28-receipt')


@st.fragment(run_every='60s')
def panel():
    from desk.v70_view import observer
    from desk.v81_view import watch
    st.markdown('**Market data checks**')
    try:
        from desk.prior_sessions import watch as watch_prior
        prior = watch_prior()
        if prior.message.startswith('Recovery needs review'):
            st.warning(prior.message)
        state = v70_monitor.read()
        records = v81_monitor.read()
        quotes = v77_monitor.records()
        from desk.volume_view import panel as volume_panel
        from desk.feed_retry import panel as retry_panel
        retry_panel(state)
        volume_panel(state)
        show_correction(state)
        source_check(records)
        matched = shared(state,records,quotes)
        latest = str(v76.feed.latest(v81_monitor.ist_now()).date())
        due = [d for d in v81_monitor.DAYS if d<=latest]
        if not v70_monitor.enabled():
            st.warning('The paper review switch is off.')
        if len(state['curve'])<252 and not observer().active():
            st.warning('The original paper monitor is offline.')
        if len(records)<len(v81_monitor.DAYS) and not watch().active():
            st.warning('The ETF monitor is offline.')
        if len(due)>len(records):
            st.warning('ETF reports pending from '+due[len(records)]+'. Check the dashboard message above for the retry status.')
        if state['last']<latest and len(state['curve'])<252:
            latest_checks = v76.history(limit=1)
            if latest_checks and latest_checks[0]['through']>state['last']:
                review = latest_checks[0]
                if pd.Timestamp(review['stamp'])>pd.Timestamp(receipt()['stamp']):
                    st.caption('Latest paper attempt · '+review['stamp'][:19]+' IST · '+review['reason'])
                    for x in review['checks']:
                        if 'matched' in x and x['day']>state['last']:
                            st.caption(f"{x['day']} · {x['matched']} of 12 exact matches · {x['confirmed']} confirmed across NSE reports")
        if records:
            st.caption('Latest ETF files rechecked through '+records[-1]['day']+
                       f' · {matched} common paper and ETF dates with matching NSE files.')
        else:
            st.caption('No common forward dates yet. The December 28 ETF prices initialize V8.1 only.')
    except (OSError,KeyError,ValueError,IndexError,TypeError,ArithmeticError) as exc:
        st.warning('Market data needs inspection. '+str(exc))
