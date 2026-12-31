"""Dashboard-only monitoring and independent, atomic shadow storage."""
import json
import pandas as pd
import numpy as np

from autonomous.store import PortfolioStore
from config import ROOT
from data.market import historical_many, ist_now, cutoff
from desk.service import LOCK, Monitor
from desk.v59_study import read_results, FACTS, MANIFEST, digest
from desk.v60 import ETF, PANELS, CHECKS, advance, verify

KEY = 'shadow-v60'
PREF = 'auto-review'


def storage():
    return PortfolioStore(ROOT/'database/shadow-v60.db')


def inputs():
    panels = read_results()['panels']
    if digest(FACTS)!=json.loads(MANIFEST.read_text())['hashes'][FACTS.name]:
        raise ValueError('Financial evidence changed.')
    if any(panels[p]['etf']!=ETF or panels[p]['region']!='IN' for p in PANELS):
        raise ValueError('Unexpected market in archived trial.')
    return {p:panels[p]['symbols'] for p in PANELS},json.loads(FACTS.read_text())


def reference(frame, stamp, old):
    """Only the launch reference may use an already recorded complete ETF bar."""
    if old:
        day = pd.Timestamp(old['signal'])
        if day in frame.index or day<frame.index[0] or day>=frame.index[-1]:
            return frame, 'Yahoo adjusted daily'
        row = old['reference'][ETF]
        source = 'Launch ETF reference retained from '+old['source']
    else:
        day = cutoff(stamp)-pd.offsets.BDay(1)
        if day in frame.index:
            return frame, 'Yahoo adjusted daily'
        from desk import v52_forward as previous
        _,book = previous.storage().read(previous.KEY)
        if not book or book['last']!=str(day.date()):
            raise ValueError('Missing the completed ETF reference bar.')
        receipt = previous.forward_evidence.verify(book)
        m = previous.snapshot()
        obs = book['observations'][-1]
        prior = previous.frames(previous.DAILY)[ETF]
        if (m.data_id!=obs['data'] or prior.index[-1]!=day or
                book['fund_mark']!=prior.Close.iloc[-1] or
                pd.Timestamp(obs['timestamp'])>stamp or
                not prior.index[-4:-1].equals(frame.index[-3:]) or
                not np.allclose(prior.Close.iloc[-4:-1],frame.Close.iloc[-3:],rtol=1e-6)):
            raise ValueError('Could not verify the saved ETF reference.')
        row = prior.iloc[-1].to_dict()
        source = f"Yahoo adjusted daily with ETF from verified V5.2 snapshot {obs['timestamp']} ({receipt[:12]})"
    return pd.concat([frame,pd.DataFrame([row],index=[day])]).sort_index(),source


def enabled(db):
    _,pref = db.read(PREF)
    return bool(pref and pref['enabled'])


def remember(db,on):
    rev,_ = db.read(PREF)
    db.save(PREF,rev,dict(enabled=on))


def review(db, automatic=False):
    with LOCK:
        stamp = ist_now()
        rev,old = db.read(KEY)
        if old:
            verify(old)
            if old['sessions']>=CHECKS[-1] or old['last']==str((cutoff(stamp)-pd.offsets.BDay(1)).date()):
                return old
        if (stamp.weekday()>4 and old) or (stamp.weekday()<5 and stamp.hour<17):
            raise ValueError('Waiting for the next weekday close after 17:00 IST.')
        meta,facts = inputs()
        names = [ETF]+[s for p in PANELS for s in meta[p]]
        data,errors = historical_many(names,'2y',now=stamp)
        if errors or set(data)!=set(names):
            raise ValueError('Missing histories. Retry when all 25 symbols are available.')
        data[ETF],source = reference(data[ETF],stamp,old)
        end = ist_now()
        if end.date()!=stamp.date():
            raise ValueError('Date changed while requesting quotes. Retry.')
        state = advance(data,meta,facts,end,old,source)
        if automatic and not enabled(db):
            raise ValueError('Auto review paused.')
        if old!=state:
            db.save(KEY,rev,state)
        return state


class ShadowMonitor(Monitor):
    def __init__(self,db=None):
        super().__init__(db or storage())

    def resume(self):
        if enabled(self.db) and not self.active():
            _,state = self.db.read(KEY)
            if state:
                verify(state)
                if state['sessions']>=CHECKS[-1]:
                    self.message = 'Trial complete'
                    return
            self.start(None)

    def toggle(self,on):
        with LOCK:
            remember(self.db,on)
            if on:
                self.resume()
            else:
                self.stop()

    def tick(self,cfg):
        now = ist_now()
        if not enabled(self.db):
            self.stop()
            return 'Paused'
        _,state = self.db.read(KEY)
        if state and state['sessions']>=CHECKS[-1]:
            self.stop()
            return 'Trial complete'
        if now.weekday()>4 or now.hour<17 or (state and state['last']==str(now.date())):
            return 'Waiting for a new weekday close after 17:00 IST'
        result = review(self.db,automatic=True)
        if result['sessions']>=CHECKS[-1]:
            self.stop()
            return 'Trial complete'
        return 'Recorded '+result['last']
