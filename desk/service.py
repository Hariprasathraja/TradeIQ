"""Single-writer paper cycles. Snapshots are replaced atomically after validation."""
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import os
import threading
from uuid import uuid4
import numpy as np
import pandas as pd

from autonomous.store import PortfolioStore
from config import ROOT
from data.market import cutoff,behind,historical_many,ist_now
from desk.model import Panel,UNIVERSE
from desk.engine import Limits,new,decide,process

CACHE = ROOT/'data/private/desk'
KEY = 'v5-main'
LOCK = threading.RLock()


def storage():
    return PortfolioStore(ROOT/'database/decision.db')


def path():
    latest = CACHE/'daily.csv.gz'
    return latest if latest.exists() else CACHE/'initial.csv.gz'


def load(file=None):
    frame = pd.read_csv(file or path(),parse_dates=['Date']).set_index('Date')
    return Panel({name:f.drop(columns='Symbol') for name,f in frame.groupby('Symbol')})


def refresh():
    with LOCK:
        stamp = ist_now()
        frames,errors = historical_many(list(UNIVERSE),'10y',now=stamp)
        if errors:
            raise ValueError('Incomplete download for '+', '.join(errors))
        p = Panel(frames)
        if behind(p.dates[-1],stamp) or p.dates[-1]>=cutoff(stamp):
            raise ValueError('Latest completed daily session unavailable. Check for a holiday or feed delay.')
        if not np.all(p.v[-1]>0):
            raise ValueError('Latest session has unconfirmed volume.')
        CACHE.mkdir(parents=True,exist_ok=True)
        temp = CACHE/(uuid4().hex+'.csv.gz')
        pd.concat(frames,names=['Symbol','Date']).to_csv(temp,compression='gzip')
        os.replace(temp,CACHE/'daily.csv.gz')
        return p


def current(p,stamp):
    day = p.dates[-1]
    return day<cutoff(stamp) and not behind(day,stamp) and bool((p.v[-1]>0).all())


def advance(p,stamp,cfg,old=None):
    if p.sectors!=UNIVERSE:
        raise ValueError('Research baskets cannot be used in the live paper book.')
    today = str(stamp.date())
    if not current(p,stamp) or str(p.dates[-1].date())!=today:
        raise ValueError('Observe a fresh same-day close after 17:00 IST.')
    if old is not None:
        if old['limits']!=asdict(cfg) or old['symbols']!=p.names or old.get('rules_id')!=p.rules_id:
            raise ValueError('This book has frozen rules, universe and settings.')
        if old['last']==today:
            return old
        previous = pd.Timestamp(old['last'])
        if previous not in p.dates or previous>p.dates[-1]:
            raise ValueError('Missing prior observation. No changes made.')
        a = p.dates.get_loc(previous)
        if (np.diff(p.dates[a:].to_numpy())>np.timedelta64(5,'D')).any() or (p.v[a:]<=0).any():
            raise ValueError('Unverified calendar gap. Paper accounting paused.')
        s = deepcopy(old)
        # Preserve original units when adjusted history is restated for a distribution.
        factors = np.asarray(s['mark'])/p.c[a]
        if np.max(np.abs(factors-1))>.15 or not np.isfinite(factors).all():
            raise ValueError('Large historical price revision. Review corporate actions before continuing.')
        # Value the existing shares in the newly adjusted units instead of
        # changing the live prices in a new order. No artificial P&L jump.
        for j,name in enumerate(p.names):
            factor = float(factors[j])
            if abs(factor-1)<1e-6:
                continue
            if name in s['bench']:
                s['bench'][name] *= factor
            if name in s['holdings']:
                h=s['holdings'][name]
                h['qty'] *= factor
                for field in ['entry','stop','target','low','high']:
                    h[field] /= factor
            if any(q['symbol']==name for q in s['pending']):
                s['events'].append(dict(date=today,symbol=name,reason='Pending setup cancelled after price revision'))
                s['pending']=[q for q in s['pending'] if q['symbol']!=name]
        for i in range(a+1,len(p.dates)):
            process(p,i,s,cfg.costs())
        if len(p.dates)-a>2:
            s['events'].append(dict(date=today,symbol='Portfolio',reason=f'{len(p.dates)-a-2} missed reviews. No backfilled entries.'))
    else:
        s = new(cfg)
        s.update(opened=stamp.isoformat(),symbols=p.names,reviews=[],rules_id=p.rules_id)
    rows = decide(p,len(p.dates)-1,s,cfg.costs(),True)
    s['reviews'].append(dict(observed=stamp.isoformat(),regime=p.regime(-1),data_id=p.data_id,
                             picks=deepcopy(s['pending']),breadth=float(p.breadth[-1]),
                             reasons={r['symbol']:r['reason'] for r in rows}))
    s.update(last=today,mark=p.c[-1].tolist())
    if s['curve']:
        # Record an after-exit comparison without manufacturing actual paper sales.
        last = s['curve'][-1]
        cost = cfg.costs()
        for key,positions in [('equity',{n:h['qty'] for n,h in s['holdings'].items()}),('passive',s['bench'])]:
            debit = sum(cost.cost(s['mark'][p.names.index(n)]*q,True) for n,q in positions.items() if q)
            last[key+'_net'] = last[key]-debit
    return s


def commit(p,cfg,db=None,now=None):
    db = db or storage()
    with LOCK:
        rev,old = db.read(KEY)
        s = advance(p,now or ist_now(),cfg,old)
        if old!=s:
            db.save(KEY,rev,s)
        return s


class Monitor:
    """While the server is awake, pick up a new completed session once per day."""
    def __init__(self,db=None):
        self.db = db or storage()
        self.thread = None
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.message = 'Stopped'

    def active(self):
        return bool(self.thread and self.thread.is_alive() and not self.done.is_set())

    def start(self,cfg):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError('The worker is active or finishing a request.')
            self.done.clear()
            self.message = 'Starting'
            self.thread = threading.Thread(target=self.run,args=(cfg,),name='v5-close',daemon=True)
            self.thread.start()

    def stop(self):
        with self.lock:
            self.done.set()
            self.message = 'Stopped'

    def tick(self,cfg):
        now = ist_now()
        _,old = self.db.read(KEY)
        if now.weekday()>4 or now.hour<17 or (old and old['last']==str(now.date())):
            return 'Waiting for the next weekday close after 17:00 IST'
        p = refresh()
        with self.lock:
            if self.done.is_set():
                return 'Stopped'
            return 'Recorded '+commit(p,cfg,self.db)['last']

    def run(self,cfg):
        while not self.done.is_set():
            try:
                self.message = self.tick(cfg)
            except Exception as exc:
                self.message = str(exc) if isinstance(exc,ValueError) else 'Feed or ledger unavailable. Retrying in 15 minutes.'
            if self.done.wait(900):
                return
