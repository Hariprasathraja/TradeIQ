"""Independent prospective stock ledger. Enabled only inside the existing dashboard."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import threading
import pandas as pd
import numpy as np
from streamlit.runtime import Runtime
from desk import stock_account as book, stock_protocol as spec, stock_plans as stocks
from desk import v70_monitor
from desk.v77_sources import once
from desk.service import Monitor
from data.market import ist_now

FOLDER = spec.DIR/'forward'
REGISTRATION = spec.PLAN.with_name('stock-forward.json')
LOCK = threading.Lock()


def encode(obj):
    return json.dumps(obj,sort_keys=True,allow_nan=False,separators=(',',':')).encode()


def signature():
    spec.registered()
    return {p.name:spec.digest(p) for p in [spec.PLAN, spec.RESULT, Path(__file__),
        *[spec.ROOT/'desk'/name for name in ('stock_account.py','v67_feed.py')]]}


def freeze():
    now = ist_now()
    if now.hour>=15 or now.date()!=pd.Timestamp(spec.registered()['registered']).date():
        raise ValueError('Registration window closed.')
    once(REGISTRATION, encode(dict(stamp=now.isoformat(),code=signature(),cash=book.CASH,
        first=str(now.date()), mode='Flat-only. No order until the first new verified close. No late signals.',
        controls=['Equal sleeves in the original 32','NIFTYBEES'],strategy=spec.registered()['strategy'])))
    print(spec.digest(REGISTRATION))


def locked():
    from desk.stock_trial_pin import PIN
    doc = json.loads(REGISTRATION.read_bytes())
    if spec.digest(REGISTRATION)!=PIN or signature()!=doc['code']:
        raise ValueError('Stock trial registration changed.')
    return doc['first'],PIN


def read(folder=FOLDER):
    first,prior = locked()
    records = []
    for path in sorted(folder.glob('close-*.json')):
        row = json.loads(path.read_bytes())
        receipt = row.pop('receipt')
        stamp = pd.Timestamp(row['stamp']).tz_convert('Asia/Kolkata')
        if (row['prior']!=prior or sha256(encode(row)).hexdigest()!=receipt or
                row['day']<first or path.name!='close-'+row['day']+'.json' or
                row['day']!=str(stamp.date()) or stamp.hour<17 or
                (records and records[-1]['day']>=row['day'])):
            raise ValueError('Stock trial receipt or date mismatch.')
        row['receipt'] = prior = receipt
        records.append(row)
    return records


def adjust(p, state, start):
    ratios = np.asarray(state['mark'])/p.c[start]
    if not np.isfinite(ratios).all() or max(abs(ratios-1))>.15:
        raise ValueError('Material stock revision. Check corporate actions.')
    for name,ratio in zip(p.names,map(float,ratios)):
        if abs(ratio-1)<1e-6:
            continue
        if name in state['bench']:
            state['bench'][name] *= ratio
        held = state['holdings'].get(name)
        if held:
            held['qty'] *= ratio
            for field in ('entry','low','high','stop','target'):
                held[field] /= ratio
        if any(order['symbol']==name for order in state['pending']):
            state['pending'] = [order for order in state['pending'] if order['symbol']!=name]
            state['events'].append(dict(symbol=name,reason='Cancelled after adjustment'))


def advance(m, prior, stamp, first, pin, refs):
    stamp = pd.Timestamp(stamp).tz_convert('Asia/Kolkata')
    p = m.p
    day = str(stamp.date())
    if (day<first or stamp.hour<17 or p.dates[-1]!=pd.Timestamp(day) or
            stocks.feed.latest(stamp)!=p.dates[-1] or (prior and prior['day']>=day)):
        raise ValueError('A new verified same-day close is required.')
    state = deepcopy(prior['state']) if prior else book.initial()
    daily = []
    if prior:
        start = p.dates.get_loc(pd.Timestamp(prior['day']))
        expected = stocks.feed.dates_between(p.dates[start], p.dates[-1])
        if list(p.dates[start:])!=list(expected):
            raise ValueError('Stock session missing. Waiting for verified history.')
        # Rebase on adjusted prices only after checking for large revisions.
        adjust(p,state,start)
        factor = state['fund_mark']/float(m.close[start])
        if not np.isfinite(factor) or abs(factor-1)>.15:
            raise ValueError('Check the ETF corporate action.')
        if abs(factor-1)>=1e-6:
            state['fund_qty'] *= factor
        for i in range(start+1,len(p.dates)):
            mark = book.step(m,i,state)
            mark.update(net=book.liquidation(m,i,state), late=i!=len(p.dates)-1)
            daily.append(mark)
    state.update(last=day,mark=p.c[-1].tolist(),fund_mark=float(m.close[-1]))
    book.reserve(m,len(p.dates)-1,state)
    record = dict(prior=prior['receipt'] if prior else pin,day=day,stamp=stamp.isoformat(),
                  data=m.data_id,source=refs,state=state,daily=daily)
    return dict(record,receipt=sha256(encode(record)).hexdigest())


def verify_bar(m, i, frame, ids):
    p = m.p
    for j,name in enumerate([*p.names, spec.ETF]):
        isin,_,bar = stocks.feed.official(frame,name)
        if ids.setdefault(name,isin)!=isin:
            raise ValueError('Stock identity changed.')
        if name==spec.ETF:
            observed,official = [m.op[i],m.close[i]], bar[[0,3]]
        else:
            observed,official = [x[i,j] for x in (p.o,p.h,p.l,p.c)],bar[:4]
        if not np.allclose(observed,official,rtol=0,atol=.005):
            raise ValueError('Exchange price mismatch for '+name)


def collect(allowed, folder=FOLDER):
    stamp = ist_now()
    day = pd.Timestamp(stamp.date())
    if not allowed():
        return 'Paused with paper reviews.'
    if stamp.hour<17 or day!=stocks.feed.latest(stamp):
        return 'Waiting for a verified trading close after 5 PM IST.'
    first,pin = locked()
    rows = read(folder)
    prior = rows[-1] if rows else None
    if prior and prior['day']==str(day.date()):
        return 'Recorded '+prior['day']
    _,source = stocks.source.storage().read(stocks.source.KEY)
    if not source or source['last']!=str(day.date()):
        return 'Waiting for the stock closing prices.'
    # Populate the standard exchange cache even when the unbroken Yahoo feed did not need it.
    exchange,refs = stocks.feed.archive(day)
    m,differences = stocks.verified(day,source)
    ids = dict(prior['source']['ids']) if prior else {}
    archives = {str(day.date()):refs['sha256']}
    if prior:
        start = m.p.dates.get_loc(pd.Timestamp(prior['day']))
        for i in range(start+1,len(m.p.dates)-1):
            d = m.p.dates[i]
            old,meta = stocks.feed.archive(d)
            verify_bar(m,i,old,ids)
            archives[str(d.date())] = meta['sha256']
    verify_bar(m,-1,exchange,ids)
    row = advance(m,prior,ist_now(),first,pin,dict(ids=ids,archives=archives,volume_differences=differences))
    if not allowed():
        return 'Paused with paper reviews.'
    once(folder/('close-'+row['day']+'.json'),encode(row))
    return 'Recorded '+row['day']


class StockWatch(Monitor):
    def __init__(self):
        super().__init__(db=object())

    def resume(self):
        if (Runtime.exists() and isinstance(Runtime.instance(),Runtime) and
                type(Runtime.instance()).__module__.startswith('streamlit.runtime.') and not self.active()):
            self.start(None)

    def tick(self,cfg):
        with LOCK:
            return collect(lambda: v70_monitor.enabled() and not self.done.is_set())


if __name__=='__main__':
    freeze()
