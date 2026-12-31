"""Dashboard lifecycle and evidence display for V7.0-only volume reconciliation."""
import json

import pandas as pd
import streamlit as st
from streamlit.runtime import Runtime

from desk import verified_volume as rule
from desk.service import Monitor


class VolumeWatch(Monitor):
    def __init__(self,observer):
        super().__init__(db=object())
        self.observer = observer

    def tick(self,cfg):
        return rule.post(self.observer)

    def run(self,cfg):
        while not self.done.is_set():
            try:
                self.message = self.tick(cfg)
            except (OSError,ValueError,KeyError,TypeError,IndexError,ArithmeticError) as exc:
                self.message = 'Verification pending. '+str(exc)[:150]
            except Exception as exc:
                self.message = 'Verification pending. '+type(exc).__name__
            if self.done.wait(60):
                return


@st.cache_resource
def watch():
    from desk.v70_view import observer
    runner = VolumeWatch(observer())
    if Runtime.exists() and issubclass(type(Runtime.instance()),Runtime):
        runner.start(None)
    return runner


def history(state):
    return [(obs['timestamp'],review) for obs in state['observations']
            for review in [obs.get('volume_review',obs.get('price_review',{}))]
            if any(item['changes'] for item in review.get('sessions',{}).values())]


def panel(state):
    runner = watch()
    posted = history(state)
    if runner.message.startswith('Verification pending'):
        st.warning(runner.message+' · Will retry while reviews are enabled.')
    if not posted:
        st.caption('V7.0 can use confirmed NSE traded volume for a Yahoo volume-only conflict after all three reports agree.')
        return
    stamp,record = posted[-1]
    changed = [(d,s,vol) for d,item in record['sessions'].items() for s,vol in item['changes'].items()]
    days = sum(bool(item['changes']) for _,r in posted for item in r['sessions'].values())
    st.markdown('**V7.0 · Verified NSE volume**')
    st.caption(f"{days} session(s) used the amended volume rule. Last posted {stamp[:16].replace('T',' ')} IST · {len(changed)} volume differences in that review.")
    with st.expander('Compare Yahoo with NSE traded volume'):
        st.write('Prices must agree after adjustment. The three NSE publications must agree on traded units, and the two delivery totals must match. All three reports come from one exchange. The original Yahoo record remains unchanged.')
        rows = [{'Session':d,'Symbol':s,'Yahoo units':v['yahoo'],'NSE units used':v['nse'],
                 'Yahoo minus NSE':v['yahoo']-v['nse']} for d,s,v in changed]
        st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        st.caption('Original attempt · '+record['checked'][:16].replace('T',' ')+' IST · '+record['review'])
        st.download_button('Download all volume decisions',json.dumps(posted,indent=2,allow_nan=False),
                           'v70-volume-decisions.json','application/json',key='v70_volume_export')
