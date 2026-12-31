"""Dashboard-only retry coordinator. Never posts directly to the frozen ETF trial."""
from time import monotonic

import pandas as pd
import streamlit as st
from streamlit.runtime import Runtime

from desk import price_recovery as prices, v81_monitor as etfs
from desk.service import Monitor

paper = prices.paper


def retry_etfs(worker,now):
    if not worker.active() or not worker.allowed() or not etfs.eligible(now):
        return 'Paused or outside review hours.'
    rows = etfs.read()
    if len(rows)>=len(etfs.DAYS) or etfs.DAYS[len(rows)]>str(now.date()):
        return 'Current'
    # Reuse the frozen observer's own clock, collection path, pause check and lock.
    message = worker.tick(None)
    worker.message = message
    return message


def retry_paper(worker,now):
    if not worker.active() or not paper.enabled() or not prices.eligible(now):
        return 'Paused or outside review hours.'
    state = paper.read()
    if len(state['curve'])>=252 or state['last']>=str(now.date()):
        return 'Current'
    if worker.review_lock.locked():
        return 'Paper review in progress.'
    latest = prices.volume.latest(prices.audit.DIR,now)
    review = prices.audit.read(latest) if latest else None
    # Avoid repeatedly fetching a two-year history when only a late NSE file is missing.
    if review and review['prior']==state['receipt']:
        age = (now-pd.Timestamp(review['stamp'])).total_seconds()
        if age<180:
            return prices.recover(worker) or 'Waiting for the regular review.'
    try:
        worker.message = worker.tick(None)
    except Exception as exc:
        worker.message = str(exc) if isinstance(exc,ValueError) else 'Provider unavailable. Retrying.'
    return prices.recover(worker) or worker.message


class Retry(Monitor):
    def __init__(self,observer,forward):
        super().__init__(db=object())
        self.jobs = [('V8.1',forward,retry_etfs),('V7.0',observer,retry_paper)]
        self.status = {}
        self.due = {}
        self.failures = {}

    def cycle(self):
        now = paper.ist_now()
        if not paper.enabled() or not prices.eligible(now):
            self.due.clear()
            self.failures.clear()
            self.status = {}
            return
        for name,worker,action in self.jobs:
            if self.done.is_set() or not paper.enabled():
                return
            if monotonic()<self.due.get(name,0):
                continue
            try:
                message = action(worker,paper.ist_now())
            except Exception as exc:
                message = str(exc)[:150] if isinstance(exc,ValueError) else type(exc).__name__
            current = message=='Current' or message.startswith(('Recorded ','Next scheduled close','Trial complete'))
            count = 0 if current else min(4,self.failures.get(name,0)+1)
            seconds = (60,60,120,240,300)[count]
            self.failures[name] = count
            self.due[name] = monotonic()+seconds
            self.status = {**self.status,name:(message,seconds)}

    def run(self,cfg):
        while not self.done.is_set():
            try:
                self.cycle()
                self.message = 'Running'
            except Exception as exc:
                self.message = 'Retry checks need attention. '+type(exc).__name__
            if self.done.wait(15):
                return


@st.cache_resource
def watch():
    from desk.v70_view import observer
    from desk.v81_view import watch as forward
    runner = Retry(observer(),forward())
    if Runtime.exists() and issubclass(type(Runtime.instance()),Runtime):
        runner.start(None)
    return runner


def reviews(state):
    return [(obs['timestamp'],obs['price_review']) for obs in state.get('observations',[]) if 'price_review' in obs]


def panel(state):
    runner = watch()
    if runner.active():
        st.caption('Automatic retries enabled · Delayed inputs are checked again after 1 to 5 minutes during evening reviews.')
    if runner.message.startswith('Retry checks need attention'):
        st.warning(runner.message)
    for name,(message,seconds) in runner.status.items():
        if message!='Current' and not message.startswith(('Recorded ','Next scheduled close','Trial complete')):
            st.caption(f'{name} · {message} · Retry interval {seconds//60} min')
    history = reviews(state)
    if history:
        with st.expander('V7.0 · Verified ETF price recoveries'):
            st.write('Missing ETF rows use actual exchange prices. A missing previous close uses the prior verified ledger entry. Original Yahoo records are retained.')
            for stamp,item in reversed(history):
                st.caption('Posted '+stamp[:16].replace('T',' ')+' IST')
                if item['prior_from_ledger']:
                    st.write('Prior ledger values for '+item['anchor']+' · '+', '.join(item['prior_from_ledger']))
                for day,row in item['sessions'].items():
                    for symbol,bar in row['recovered'].items():
                        st.write(f'{day} · {symbol} · NSE close ₹{bar[3]:,.2f} · {int(bar[4]):,} units')
            st.download_button('Export price recoveries',prices.json.dumps(history,indent=2,allow_nan=False),
                               'v70-price-recoveries.json','application/json',key='v70_price_export')


def guide():
    st.caption('Follow V8.1 for slower recovery and V7.0 for the allocation trial. Both use simulated orders.')
    with st.expander('Why are there multiple versions?'):
        st.markdown('**V8.1** tracks the frozen equity and gold strategy on new sessions. **V7.0** tracks a separate portfolio with equity, gold and stocks. Both have their own dates, holdings and benchmarks.')
        st.markdown('**V7.6** shows price and volume checks. **V7.7** measures quote availability. These screens help diagnose missing data.')
        st.markdown('**V5.2** is the original desk and paper account. **V6.0** holds earlier shadow portfolios. Other entries preserve research results, including unsuccessful strategies, so historical evidence stays separate from forward performance.')
        st.caption('Opening a study does not switch strategies. One running dashboard server handles the enabled reviews.')
