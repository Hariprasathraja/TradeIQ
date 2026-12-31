"""The portfolio uses an independent, revision-checked paper account."""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import os
from pathlib import Path
from uuid import uuid4
import numpy as np
import pandas as pd

from data.market import historical_many,ist_now
from desk.model import UNIVERSE
from desk.service import CACHE,LOCK,Monitor,current,storage
from desk.v51_forward import adjust
from desk.v52 import create,review,process_day,liquid_values,ETF
from desk.v52_data import paired,frames,PRICES
from desk import forward_evidence

KEY='v52-core'
DAILY=CACHE/'v52-daily.csv.gz'


def version(m):
    digest=sha256(m.rules_id.encode())
    for name in ['v52_data.py','v52_forward.py','v51_forward.py','forward_evidence.py']:
        digest.update(Path(__file__).with_name(name).read_bytes())
    return digest.hexdigest()


def snapshot():
    if DAILY.exists():
        return paired(frames(DAILY))
    return paired({**frames(CACHE/'initial.csv.gz'),ETF:frames(PRICES)[ETF]})


def refresh():
    with LOCK:
        stamp=ist_now()
        data,errors=historical_many([ETF,*UNIVERSE],'10y',now=stamp)
        if errors:
            raise ValueError('Missing histories for '+', '.join(errors))
        m=paired(data)
        if not current(m.p,stamp):
            raise ValueError('Daily data are incomplete. The last verified file was retained.')
        CACHE.mkdir(parents=True,exist_ok=True)
        temp=CACHE/(uuid4().hex+'.csv.gz')
        pd.concat(data,names=['Symbol','Date']).to_csv(temp,compression='gzip')
        saved=paired(frames(temp))
        os.replace(temp,DAILY)
        return saved


def advance(m,cfg,stamp,old=None):
    p=m.p
    date=str(stamp.date())
    if p.names!=list(UNIVERSE) or p.sectors!=UNIVERSE:
        raise ValueError('The research baskets cannot be recorded here.')
    if not current(p,stamp) or date!=str(p.dates[-1].date()) or m.volume[-1]<=0:
        raise ValueError('Wait for the completed same-day close after 17:00 IST.')
    if old is None:
        s=create(cfg)
        s.update(opened=stamp.isoformat(),observations=[],version=version(m))
        forward_evidence.start(s,p.names)
    else:
        if old['version']!=version(m) or old['limits']!=asdict(cfg):
            raise ValueError('The paper rules and settings are frozen.')
        forward_evidence.verify(old)
        if old['last']==date:
            if old['observations'][-1]['data']!=m.data_id:
                raise ValueError('Historical prices changed since this review. Original record preserved.')
            return old
        prev=pd.Timestamp(old['last'])
        if prev not in p.dates or prev>=p.dates[-1]:
            raise ValueError('Previous observation missing or out of order.')
        a=p.dates.get_loc(prev)
        if (np.diff(p.dates[a:].to_numpy())>np.timedelta64(5,'D')).any() or (p.v[a:]<=0).any():
            raise ValueError('Unverified calendar gap. No changes made.')
        s=deepcopy(old)
        factors=np.asarray(s['sat']['mark'])/p.c[a]
        adjust(p,s['sat'],a)
        for n,f in zip(p.names,map(float,factors)):
            if n in s['basket'] and abs(f-1)>=1e-6:
                s['basket'][n]*=f
        ratio=s['fund_mark']/float(m.close[a])
        if abs(ratio-1)>.15:
            raise ValueError('Material ETF price revision. Review before resuming.')
        if abs(ratio-1)>=1e-6:
            for key in ['core','etf']:
                s[key]['units']*=ratio
        for i in range(a+1,len(p.dates)):
            process_day(m,i,s)
        missed=len(p.dates)-a-2
        if missed:
            s['events'].append(dict(date=date,reason=f'{missed} missed reviews. Only prior orders, exits and halts were processed.'))
    mode=review(m,len(p.dates)-1,s)
    s.update(last=date,fund_mark=float(m.close[-1]))
    s['sat']['mark']=p.c[-1].tolist()
    s['observations'].append(dict(timestamp=stamp.isoformat(),data=m.data_id,mode=mode,
                             order=deepcopy(s['order']),stocks=deepcopy(s['sat']['pending']),
                             liquidation=liquid_values(m,s) if s['curve'] else None))
    forward_evidence.seal(s,m)
    return s


def record(m,cfg,db=None,stamp=None):
    db=db or storage()
    with LOCK:
        rev,old=db.read(KEY)
        new=advance(m,cfg,stamp if stamp is not None else ist_now(),old)
        if new!=old:
            db.save(KEY,rev,new)
        return new


class CoreMonitor(Monitor):
    def tick(self,cfg):
        now=ist_now()
        _,s=self.db.read(KEY)
        if now.weekday()>4 or now.hour<17 or (s and s['last']==str(now.date())):
            return 'Waiting for a new weekday close after 17:00 IST'
        m=refresh()
        with self.lock:
            if self.done.is_set():
                return 'Stopped'
            return 'Recorded '+record(m,cfg,self.db)['last']
