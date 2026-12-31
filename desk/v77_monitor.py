"""Dashboard-only 21-close quote observation, isolated from portfolio storage."""
import threading

import pandas as pd
from streamlit.runtime import Runtime

from desk import v77 as v
from desk.service import Monitor
from desk.v67_reviews import eligible
from desk.v70_monitor import enabled

LOCK = threading.Lock()


def location(day,root):
    return root/'forward'/f'{day:%Y-%m-%d}.json'


def records(root=v.ROOT,replay=False):
    ids = v.initial()['ids']
    out = []
    for day in v.FORWARD:
        path = location(day,root)
        if not path.exists():
            continue
        doc = v.verified(path)
        stamp = pd.Timestamp(doc['stamp']).tz_convert('Asia/Kolkata')
        if (doc['check']['day']!=str(day.date()) or not eligible(stamp) or
            stamp.date()<day.date() or doc['late']!=(stamp.date()!=day.date())):
            raise ValueError('Unexpected quote timestamp or review date.')
        if replay and v.assess(day,ids,doc['provider'],root)!=doc['check']:
            raise ValueError('Quote replay disagrees.')
        out.append(doc)
    return out


def status(rows):
    good = sum(bool(d['check']['bars']) and not d['late'] for d in rows)
    if good==len(v.FORWARD):
        return good,'Ready for review'
    return good,'Criteria missed' if good<len(rows) else 'Collecting'


def collect(now,allowed,root=v.ROOT):
    now = now.tz_convert('Asia/Kolkata')
    if not eligible(now) or not allowed():
        return 'Waiting for a trading evening with paper reviews enabled.'
    rows = records(root)
    dates = [d for d in v.FORWARD if d.date()<=now.date() and not location(d,root).exists()]
    if not dates:
        return 'All 21 dates checked.' if len(rows)==21 else 'Waiting for the next eligible close.'
    ids = v.initial()['ids']
    data,errors = v.fw.historical_many(list(ids),'2y',now=now)
    if errors or set(data)!=set(ids):
        return 'Incomplete provider response. Retrying in 15 minutes.'
    pending = []
    for day in reversed(dates):
        if not allowed():
            return 'Paused'
        prior = v.feed.dates_between(day-pd.Timedelta(days=12),day)[-2]
        provider = v.v76.samples(dict(ids=ids),data,[prior,day])
        try:
            check = v.assess(day,ids,provider,root,online=True)
        except (OSError,ValueError,KeyError,IndexError,TypeError,ArithmeticError) as exc:
            pending.append(f'{day.date()} ({type(exc).__name__})')
            continue
        stamp = v.fw.ist_now().tz_convert('Asia/Kolkata')
        if stamp.date()!=now.date() or not allowed():
            return 'Review interrupted. Waiting for the next eligible check.'
        v.save(location(day,root),stamp=stamp.isoformat(),late=stamp.date()!=day.date(),
               provider=provider,check=check)
    if pending:
        return 'Unverified reports. Retrying in 15 minutes. '+', '.join(pending)
    return 'Updated the separate quote study.'


class Watch(Monitor):
    def __init__(self,observer):
        super().__init__(db=object())
        self.observer = observer

    def allowed(self):
        return not self.done.is_set() and self.observer.active() and enabled()

    def resume(self):
        if (Runtime.exists() and issubclass(type(Runtime.instance()),Runtime)
            and not self.active()):
            self.start(None)

    def run(self,cfg):
        # Offset the study downloads from the paper worker's startup cycle.
        if not self.done.wait(90):
            super().run(cfg)

    def tick(self,cfg):
        if not self.allowed():
            return 'Paused with the original paper observer.'
        if not LOCK.acquire(blocking=False):
            return 'Quote study already running.'
        try:
            now = v.fw.ist_now()
            if now.date()<v.FORWARD[0].date():
                return 'First new session due December 29 after 5 PM IST.'
            if self.observer.review_lock.locked():
                return 'Paper review in progress. Retrying next cycle.'
            return collect(now,self.allowed)
        finally:
            LOCK.release()
