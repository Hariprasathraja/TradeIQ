"""Prospective ETF comparisons, isolated from the existing paper accounts."""
from copy import deepcopy
import json
import threading
from hashlib import sha256
import numpy as np
import pandas as pd
from desk import stock_trial as stock, relative_picks as picks, relative_inputs as src
from desk.v77_sources import once

FILE=src.PLAN.with_name('relative-forward.json')
FOLDER=src.DIR/'forward'
LOCK=threading.Lock()


def signature():
    src.locked()
    stock.locked()
    return {str(p.relative_to(src.ROOT)):src.digest(p) for p in (
        src.PLAN,src.OUTPUT,stock.REGISTRATION,src.ROOT/'desk/relative_forward.py',
        src.ROOT/'desk/relative_study.py',src.ROOT/'desk/stock_trial.py')}


def register():
    stamp=stock.ist_now()
    baseline=stock.read()[-1]
    if stamp.hour<17 or baseline['day']!=str(stamp.date()):
        raise ValueError('Register after a verified close.')
    doc=dict(stamp=stamp.isoformat(),baseline=baseline['day'],receipt=baseline['receipt'],rules=signature(),
             mode='Independent paper-only validation. First signal after the baseline. No retrospective signals. Track each trade against NIFTYBEES on the same dates. No promotion.')
    once(FILE,stock.encode(doc))
    print(src.digest(FILE))


def locked():
    from desk.relative_pin import PIN
    doc=json.loads(FILE.read_bytes())
    if src.digest(FILE)!=PIN or signature()!=doc['rules']:
        raise ValueError('Validation registration changed.')
    return doc,PIN


def read(folder=FOLDER):
    doc,prior=locked()
    records=[]
    sources={r['day']:r for r in stock.read()}
    day=doc['baseline']
    if sources.get(day,{}).get('receipt')!=doc['receipt']:
        raise ValueError('Baseline changed.')
    for path in sorted(folder.glob('close-*.json')):
        r=json.loads(path.read_bytes())
        receipt=r.pop('receipt')
        stamp=pd.Timestamp(r['stamp']).tz_convert('Asia/Kolkata')
        if (r['prior']!=prior or sha256(stock.encode(r)).hexdigest()!=receipt or
            path.name!='close-'+r['day']+'.json' or r['day']<=day or
            str(stamp.date())!=r['day'] or stamp.hour<17 or
            sources.get(r['day'],{}).get('receipt')!=r['source']):
            raise ValueError('Stock comparison receipt mismatch.')
        r['receipt']=prior=receipt
        day=r['day']
        records.append(r)
    return records


def advance(m,prior,stamp,source,pin):
    stamp=pd.Timestamp(stamp).tz_convert('Asia/Kolkata')
    day=str(stamp.date())
    p=m.p
    if (stamp.hour<17 or p.dates[-1]!=pd.Timestamp(day) or source['day']!=day or
            source['data']!=m.data_id or (prior and prior['day']>=day)):
        raise ValueError('Need matching verified close.')
    state=deepcopy(prior['state']) if prior else picks.initial()
    marks,orders,pairs,skipped=[],[],[],[]
    if prior:
        start=int(p.dates.get_loc(pd.Timestamp(prior['day'])))
        sessions=stock.stocks.feed.dates_between(p.dates[start],p.dates[-1])
        if not p.dates[start:].equals(sessions):
            raise ValueError('Missing market session.')
        ratios=np.array(prior['prices'])/p.c[start]
        fund=prior['fund']/float(m.close[start])
        if not np.isfinite([*ratios,fund]).all() or max(abs(np.r_[ratios,fund]-1))>.15:
            raise ValueError('Check material price revision before scoring.')
        # Adjust units with prices, preserving the original economic debit.
        if abs(fund-1)>1e-6:
            state['units']*=fund
            for h in state['hold'].values():
                h['etf_entry']/=fund
        for n,ratio in zip(p.names,map(float,ratios)):
            if abs(ratio-1)<=1e-6:
                continue
            h=state['hold'].get(n)
            if h:
                h['qty']*=ratio
                h['entry']/=ratio
                h['stop']/=ratio
            state['pending']=[r for r in state['pending'] if r['name']!=n]
        m.liq=pd.Series(m.volume).rolling(20).median().to_numpy()
        m.gaps=np.zeros(len(p.dates)-1,dtype=bool)
        for i in range(start+1,len(p.dates)):
            mark,trades,closed=picks.step(m,i,state)
            marks.append(mark)
            orders.extend(trades)
            pairs.extend(closed)
            if i<len(p.dates)-1 and state['count']%picks.INTERVAL==0:
                skipped.append(mark['day'])
    review=state['count']%picks.INTERVAL==0
    if review:
        state['pending']=picks.plan(m,len(p.dates)-1,state,1)
    row=dict(day=day,stamp=stamp.isoformat(),prior=prior['receipt'] if prior else pin,
             source=source['receipt'],data=m.data_id,prices=p.c[-1].tolist(),fund=float(m.close[-1]),
             state=state,marks=marks,orders=orders,pairs=pairs,review=review,skipped=skipped)
    return dict(row,receipt=sha256(stock.encode(row)).hexdigest())


def collect(allowed):
    if not allowed():
        return 'Paused with paper reviews.'
    now=stock.ist_now()
    day=str(now.date())
    if now.hour<17:
        return 'Waiting for the verified close after 5 PM IST.'
    doc,pin=locked()
    if day<=doc['baseline']:
        return 'Waiting for the next new close.'
    records=read()
    prior=records[-1] if records else None
    if prior and prior['day']==day:
        return 'Recorded '+day
    source=stock.read()[-1]
    if source['day']!=day:
        return 'Waiting for the verified stock trial.'
    _,book=stock.stocks.source.storage().read(stock.stocks.source.KEY)
    m,_=stock.stocks.verified(pd.Timestamp(day),book)
    # Every intervening session must have an immutable exchange receipt.
    if prior:
        history=stock.read()
        verified={d for r in history if r['day']>prior['day'] for d in r['source']['archives']}
        if any(str(d.date()) not in verified for d in m.p.dates if str(d.date())>prior['day']):
            raise ValueError('Unverified intermediate session.')
    row=advance(m,prior,stock.ist_now(),source,pin)
    if not allowed():
        return 'Paused with paper reviews.'
    once(FOLDER/('close-'+day+'.json'),stock.encode(row))
    return 'Recorded '+day


class Watch(stock.StockWatch):
    def tick(self,cfg):
        with LOCK:
            return collect(lambda:stock.v70_monitor.enabled() and not self.done.is_set())


if __name__=='__main__':
    register()
