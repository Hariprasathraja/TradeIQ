"""Separate opt-in V5.1 account. No broker or real orders."""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from data.market import ist_now
from desk.model import UNIVERSE
from desk.service import LOCK,Monitor,current,refresh,storage
from desk.v51 import initial,Signals,step,reserve,fingerprint

KEY = 'v51-forward'


def version(p):
    return sha256(fingerprint(p).encode()+Path(__file__).read_bytes()).hexdigest()


def adjust(p,s,i):
    # Keep value invariant if the data provider restates adjusted share units.
    factors=np.asarray(s['mark'])/p.c[i]
    if not np.isfinite(factors).all() or np.max(np.abs(factors-1))>.15:
        raise ValueError('Material price revision. Review the corporate action before continuing.')
    for n,f in zip(p.names,map(float,factors)):
        if abs(f-1)<1e-6:
            continue
        if n in s['bench']:
            s['bench'][n]*=f
        if n in s['holdings']:
            h=s['holdings'][n]
            h['qty']*=f
            for k in ('entry','low','high','stop','initial_stop','reference','high_close'):
                h[k]/=f
        if any(q['symbol']==n for q in s['pending']):
            s['pending']=[q for q in s['pending'] if q['symbol']!=n]
            s['events'].append(dict(date=str(p.dates[-1].date()),symbol=n,reason='Cancelled after data revision'))


def advance(p,stamp,cfg,old=None):
    day=str(stamp.date())
    if p.sectors!=UNIVERSE or p.names!=list(UNIVERSE):
        raise ValueError('Use the original decision desk basket for paper reviews.')
    if not current(p,stamp) or str(p.dates[-1].date())!=day:
        raise ValueError('A fresh same-day close after 17:00 IST is required.')
    model = Signals(p)
    cost=cfg.costs()
    if old is None:
        s=initial(cfg)
        s.update(opened=stamp.isoformat(),reviews=[],rules_id=version(p))
    else:
        if old['limits']!=asdict(cfg) or old['rules_id']!=version(p):
            raise ValueError('Position limits or frozen V5.1 rules changed.')
        if old['last']==day:
            if old['reviews'][-1]['data_id']!=p.data_id:
                raise ValueError('Data changed after the recorded close. Original decisions are frozen.')
            return old
        prev=pd.Timestamp(old['last'])
        if prev not in p.dates or prev>p.dates[-1]:
            raise ValueError('Missing or out-of-order observation.')
        start=p.dates.get_loc(prev)
        if (np.diff(p.dates[start:].to_numpy())>np.timedelta64(5,'D')).any() or (p.v[start:]<=0).any():
            raise ValueError('Unverified calendar gap or volume. Review paused.')
        s=deepcopy(old)
        adjust(p,s,start)
        # Prior reservations expire after one open. Mechanical exit rules apply
        # to held shares during catch-up. Never reconstruct missed entry reviews.
        for i in range(start+1,len(p.dates)):
            step(model,i,s,cost)
        missed=len(p.dates)-start-2
        if missed:
            s['events'].append(dict(date=day,symbol='Portfolio',reason=f'{missed} missed closes. No retroactive entries.'))
    rows=reserve(model,len(p.dates)-1,s,cost)
    s['reviews'].append(dict(observed=stamp.isoformat(),data_id=p.data_id,regime=p.regime(-1),
                             entry_day=bool(model.entry_day[-1]),plans=deepcopy(s['pending']),
                             reasons={r['symbol']:r['reason'] for r in rows},
                             stops={n:h['stop'] for n,h in s['holdings'].items()}))
    s.update(last=day,mark=p.c[-1].tolist())
    if s['curve']:
        point=s['curve'][-1]
        for field,positions in [('equity',{n:h['qty'] for n,h in s['holdings'].items()}),('passive',s['bench'])]:
            charge=sum(cost.cost(s['mark'][p.names.index(n)]*q,True) for n,q in positions.items() if q)
            point[field+'_net']=point[field]-charge
    return s


def record(p,cfg,db=None,stamp=None):
    db=db or storage()
    with LOCK:
        rev,old=db.read(KEY)
        s=advance(p,stamp if stamp is not None else ist_now(),cfg,old)
        if s!=old:
            db.save(KEY,rev,s)
        return s


class TrendMonitor(Monitor):
    def tick(self,cfg):
        now=ist_now()
        _,old=self.db.read(KEY)
        if now.weekday()>4 or now.hour<17 or (old and old['last']==str(now.date())):
            return 'Waiting for the next weekday close after 17:00 IST'
        p=refresh()
        with self.lock:
            if self.done.is_set():
                return 'Stopped'
            return 'V5.1 recorded '+record(p,cfg,self.db)['last']
