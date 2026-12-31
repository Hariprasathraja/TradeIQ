"""Immutable forward comparison. Runs only while the dashboard is awake and enabled."""
import json
import threading
from hashlib import sha256
import pandas as pd
from streamlit.runtime import Runtime

from desk import v81 as e, v81_feed as source, v70_monitor
from desk.v77_sources import once
from desk.service import Monitor
from desk.v80_study import BASE, CODE, digest, ist_now, frozen

DIR = source.v.fw.DIR.parent/'v81'
PLAN = BASE/'reports'/'v81-plan.json'
LOCK = threading.Lock()
DATES = source.v.feed.dates_between(pd.Timestamp('2026-12-29'),pd.Timestamp('2027-12-31'))[:e.END+1]
DAYS = DATES.strftime('%Y-%m-%d').tolist()


def encode(x):
    return json.dumps(x,sort_keys=True,allow_nan=False,separators=(',',':')).encode()


def checksum(doc):
    return sha256(encode(doc)).hexdigest()


def versions():
    files = CODE+['desk/'+s+'.py' for s in ('v81','v81_feed','v81_monitor','v67_feed',
                'v70_forward','v77','v76','v77_sources','v70_monitor','service')]
    return {p:digest(BASE/p) for p in files+['data/market.py','reports/v80-plan.json']}


def freeze():
    frozen()
    history = source.warmup()
    stamp = ist_now().tz_convert('Asia/Kolkata')
    if str(stamp.date())!=DAYS[0] or stamp.hour>=15 or PLAN.exists():
        raise ValueError('Registration requires the original pre-close window.')
    doc = dict(created=stamp.isoformat(),code=versions(),calendar=DAYS,ids=source.IDS,
        warmup=history,assets=list(e.ASSETS),capital=e.CAPITAL,books=list(e.BOOKS),
        scenarios=list(e.MODES),checkpoints=list(e.CHECKS),
        calendar_source='https://nsearchives.nseindia.com/content/circulars/CMTR78111.pdf',
        data='NSE final, daily cash and delivery files. Verify previous close, ISIN, OHLC and volume. Stop on gaps or unresolved adjustments. Preserve late observations.',
        signal='Day zero signal only. V8.0 slower 50/21 recovery with fixed 85/15 core and 40/40/20 protection. Prior close decisions. Passive holdings drift.',
        execution='Next open, prior 20-session median volume, 1% cap, 5-session expiry and staged final five exits. V8.0 Indian ETF fees plus impact. Net of estimated sale costs. No personal income taxes or cash yield.',
        rule='At 21, 63, 126 and 252 sessions require positive net return, higher net return and lower maximum drawdown than all three controls under both cost models. Require valid fills and timely records at every checkpoint. Research only. No automatic changes.')
    once(PLAN,encode(doc))
    return digest(PLAN)


def locked():
    from desk.v81_lock import PIN
    raw = PLAN.read_bytes()
    if sha256(raw).hexdigest()!=PIN:
        raise ValueError('Forward plan changed.')
    doc = json.loads(raw)
    if doc['code']!=versions() or doc['calendar']!=DAYS:
        raise ValueError('Forward code or calendar changed.')
    return doc,PIN


def eligible(stamp):
    t = stamp.tz_convert('Asia/Kolkata')
    return t.hour>=17 and t.weekday()<5 and pd.Timestamp(t.date()) not in source.v.feed.CLOSED


def entry(doc, pin, rows, stamp, bars, refs):
    n = len(rows)
    stamp = stamp.tz_convert('Asia/Kolkata')
    if n>=len(DAYS) or not eligible(stamp) or str(stamp.date())<DAYS[n]:
        raise ValueError('Unexpected review date or time.')
    if rows and stamp<pd.Timestamp(rows[-1]['stamp']):
        raise ValueError('Review clock moved backwards.')
    history = doc['warmup']+[r['bars'] for r in rows]
    values = e.step(history,rows[-1]['values'] if n else None,n,DAYS[n],bars)
    item = dict(day=DAYS[n],stamp=stamp.isoformat(),late=str(stamp.date())!=DAYS[n],
                prior=rows[-1]['receipt'] if n else pin,bars=bars,refs=refs,values=values)
    return dict(item,receipt=checksum(item))


def read(folder=DIR, replay=False):
    doc,pin = locked()
    if replay and doc['warmup']!=source.warmup():
        raise ValueError('Signal initialization changed.')
    rows = []
    for n,path in enumerate(sorted(folder.glob('close-*.json'))):
        row = json.loads(path.read_bytes())
        stamp = pd.Timestamp(row['stamp']).tz_convert('Asia/Kolkata')
        receipt = row.pop('receipt')
        if (n>=len(DAYS) or path.name!='close-'+DAYS[n]+'.json' or row['day']!=DAYS[n]
                or checksum(row)!=receipt or row['prior']!=(rows[-1]['receipt'] if n else pin)
                or not eligible(stamp) or str(stamp.date())<DAYS[n]
                or row['late']!=(str(stamp.date())!=DAYS[n])):
            raise ValueError('Forward record mismatch at '+path.name)
        row['receipt'] = receipt
        if replay and row!=entry(doc,pin,rows,stamp,*source.fetch(DATES[n],folder)):
            raise ValueError('Offline replay disagrees at '+path.name)
        rows.append(row)
    return rows


def collect(allowed, folder=DIR):
    now = ist_now().tz_convert('Asia/Kolkata')
    if not allowed() or not eligible(now):
        return 'Waiting for a trading close after 5 PM IST.'
    doc,pin = locked()
    rows = read(folder)
    while len(rows)<len(DAYS) and DAYS[len(rows)]<=str(now.date()):
        n = len(rows)
        if not allowed():
            return 'Paused'
        bars,refs = source.fetch(DATES[n],folder,online=True)
        stamp = ist_now().tz_convert('Asia/Kolkata')
        if stamp.date()!=now.date() or not allowed():
            return 'Review interrupted.'
        row = entry(doc,pin,rows,stamp,bars,refs)
        with v70_monitor.LOCK:
            if not allowed():
                return 'Paused'
            once(folder/('close-'+DAYS[n]+'.json'),encode(row))
        rows.append(row)
    return 'Trial complete.' if len(rows)==len(DAYS) else 'Next scheduled close '+DAYS[len(rows)]


class Watch(Monitor):
    def __init__(self):
        super().__init__(db=object())

    def resume(self):
        if Runtime.exists() and issubclass(type(Runtime.instance()),Runtime) and not self.active():
            self.start(None)

    def allowed(self):
        return v70_monitor.enabled() and not self.done.is_set()

    def tick(self,cfg):
        if not self.allowed():
            return 'Paused with paper reviews.'
        if not LOCK.acquire(blocking=False):
            return 'Review in progress.'
        try:
            return collect(self.allowed)
        finally:
            LOCK.release()


if __name__=='__main__':
    rows = read(replay=True)
    print('Forward observations',len(rows),'of',len(DAYS))
    for n in e.CHECKS:
        print(n,DAYS[n],e.decision(rows,n))
