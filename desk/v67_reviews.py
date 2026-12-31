"""Dashboard-only adapters. Keep V5.2 and V5.9 strategy, clock and receipt checks."""
import json
import os
from uuid import uuid4
import pandas as pd
from desk.v52 import Limits
from desk.v67_feed import (primary,shadow,TrialMonitor,LOCK,latest,reconcile,DIR,ETF,checksum,
                            ist_now,historical_many,publish)


def reference(account,old):
    if account=='shadow':
        shadow.verify(old)
        saved = {(s,old['signal']):r for s,r in old['reference'].items()}
        for obs in old['observations']:
            for day,bars in obs.get('prices',{}).items():
                saved.update({(s,day):r for s,r in bars.items()})
        return saved
    primary.forward_evidence.verify(old)
    if not primary.DAILY.exists():
        return {}
    f = primary.frames(primary.DAILY)
    m = primary.paired(f)
    if m.data_id!=old['observations'][-1]['data']:
        return {}
    return {(s,str(t.date())):row.to_dict() for s,frame in f.items()
            for t,row in frame.tail(30).iterrows() if str(t.date())<=old['last']}


def fetch(account,old,stamp,names):
    frames,errors = historical_many(names,'2y' if account=='shadow' else '10y',now=stamp)
    if errors or set(frames)!=set(names):
        raise ValueError('Missing a full provider history. Retaining verified records.')
    saved = reference(account,old)
    return reconcile(frames,old['last'],latest(stamp),saved)


def log(account,report,stamp,data_id):
    body = dict(**report,account=account,observed=stamp.isoformat(),data_id=data_id)
    key = checksum(body)
    publish(DIR/(key+'.json'),body)
    publish(DIR/(account+'-latest.json'),dict(receipt=key))
    return key


def last_audit(account):
    ref = DIR/(account+'-latest.json')
    if not ref.exists():
        return None
    key = json.loads(ref.read_text())['receipt']
    if len(key)!=64 or not all(x in '0123456789abcdef' for x in key):
        raise ValueError('Bad receipt.')
    body = json.loads((DIR/(key+'.json')).read_text())
    if key!=checksum(body) or body['account']!=account:
        raise ValueError('Review evidence has changed.')
    return body


def eligible(stamp):
    return stamp.weekday()<5 and stamp.hour>=17 and latest(stamp).date()==stamp.date()


def refresh(db=None,worker=None,cfg=None):
    db = db or primary.storage()
    with LOCK:
        rev,old = db.read(primary.KEY)
        if not old:
            if worker is not None:
                raise ValueError('Missing primary account.')
            return primary.refresh()
        stamp = ist_now()
        if not eligible(stamp):
            raise ValueError('Waiting for a regular trading date after 17:00 IST. See V6.7 for the gap check.')
        if old['last']==str(stamp.date()):
            return primary.snapshot()
        data,report = fetch('primary',old,stamp,[ETF,*primary.UNIVERSE])
        temp = primary.DAILY.with_name(uuid4().hex+'.csv.gz')
        try:
            pd.concat(data,names=['Symbol','Date']).to_csv(temp,compression='gzip')
            m = primary.paired(primary.frames(temp))
            end = ist_now()
            if end.date()!=stamp.date() or not primary.current(m.p,end):
                raise ValueError('No complete same-day close.')
            # Check every frozen constraint before replacing even the cached data.
            new = primary.advance(m,cfg or Limits(**old['limits']),end,old)
            primary.forward_evidence.verify(new)
            if worker is not None and (worker.done.is_set() or not worker.enabled(old)):
                raise ValueError('Review stopped.')
            log('primary',report,end,m.data_id)
            os.replace(temp,primary.DAILY)
            if worker is not None:
                db.save(primary.KEY,rev,new)
            return m
        finally:
            temp.unlink(missing_ok=True)


class Primary(TrialMonitor):
    def tick(self,cfg):
        _,old = self.db.read(primary.KEY)
        if not old:
            return super().tick(cfg)
        if not self.enabled(old):
            self.stop()
            return 'Stopped'
        now = ist_now()
        if not eligible(now) or old['last']==str(now.date()):
            return 'Waiting for the next trading close after 17:00 IST'
        m = refresh(self.db,self,cfg)
        return 'Recorded '+str(m.p.dates[-1].date())


def review(db,automatic=False):
    with LOCK:
        rev,old = db.read(shadow.KEY)
        if not old:
            return shadow.review(db,automatic)
        shadow.verify(old)
        stamp = ist_now()
        if old['sessions']>=shadow.CHECKS[-1] or old['last']==str(latest(stamp).date()):
            return old
        if not eligible(stamp):
            raise ValueError('Waiting for the next trading close after 17:00 IST.')
        meta,facts = shadow.inputs()
        data,report = fetch('shadow',old,stamp,[ETF]+[s for p in shadow.PANELS for s in meta[p]])
        end = ist_now()
        if end.date()!=stamp.date():
            raise ValueError('Date changed during review.')
        receipt = log('shadow',report,end,checksum({s:f.tail(64).to_json() for s,f in data.items()}))
        source = 'Yahoo adjusted daily'
        if report['events']:
            source += ' with verified NSE reconciliation '+receipt
        state = shadow.advance(data,meta,facts,end,old,source)
        shadow.verify(state)
        if automatic and not shadow.enabled(db):
            raise ValueError('Auto review paused.')
        if old!=state:
            db.save(shadow.KEY,rev,state)
        return state


class Shadow(shadow.ShadowMonitor):
    def tick(self,cfg):
        if not shadow.enabled(self.db):
            self.stop()
            return 'Paused'
        _,old = self.db.read(shadow.KEY)
        if old and old['sessions']>=shadow.CHECKS[-1]:
            self.stop()
            return 'Trial complete'
        now = ist_now()
        if not eligible(now) or (old and old['last']==str(now.date())):
            return 'Waiting for the next trading close after 17:00 IST'
        state = review(self.db,automatic=True)
        if state['sessions']>=shadow.CHECKS[-1]:
            self.stop()
            return 'Trial complete'
        return 'Recorded '+state['last']
