"""Reconcile the December 28 Yahoo revision without changing either trial or its clock."""
import json
from hashlib import sha256

import pandas as pd

from desk import v70_monitor as paper, v77 as v, v81_monitor as forward
from desk.v77_sources import FILES, once
from desk.v81_feed import verify, download, ASSETS

DAY = v.KNOWN
PREV = pd.Timestamp(v.fw.START)
FILE = v.fw.ROOT/'reports'/'dec28-verification.json'


def compare(provider, raw):
    start = v.initial()
    if start['receipt']!=paper.START_RECEIPT or len(start['ids'])!=12:
        raise ValueError('Unknown initial roster.')
    evidence = v.assess(DAY,start['ids'],provider)
    for name,blob in raw.items():
        if sha256(blob).hexdigest()!=evidence['sources'][name]['sha256']:
            raise ValueError('New NSE bytes differ from archived '+name)
    if set(raw)!=set(FILES):
        raise ValueError('Missing exchange report.')
    frame,source = v.v76.archive_copy(DAY)
    if source!=evidence['sources']['primary']:
        raise ValueError('Original paper archive differs.')
    data = {}
    for s in start['ids']:
        f = pd.DataFrame.from_dict(provider[s],orient='index',columns=v.fw.COLUMNS,dtype=float)
        f.index = pd.to_datetime(f.index)
        data[s] = f.sort_index()
    checks = v.v76.diagnostic.compare(start,DAY,frame,data)
    if (not all(c['Status']=='Matched' for c in checks) or evidence['exact']!=12
            or evidence['accepted']!=12 or evidence['confirmed']!=12):
        raise ValueError('A quote still conflicts with the original checks.')
    pair = verify(raw,DAY)
    plan,pin = forward.locked()
    if pair!=plan['warmup'][-1] or pair!=[evidence['bars'][s] for s in ASSETS]:
        raise ValueError('ETF inputs disagree with the frozen anchor.')
    old = v.verified(v.REPORT)['known']
    if old['sources']!=evidence['sources'] or old['bars']!=evidence['bars']:
        raise ValueError('Exchange evidence changed since the original review.')
    original = {r['Symbol']:r['Provider volume'] for r in old['rows']}
    rows = [dict(symbol=r['Symbol'],prior=original[r['Symbol']],current=r['Provider volume'],
                 nse=r['NSE volume'],close=evidence['bars'][r['Symbol']][4]) for r in checks]
    return dict(day=str(DAY.date()),start=start['receipt'],plan=pin,sources=evidence['sources'],
                rows=rows,etfs=pair,exact=evidence['exact'],confirmed=evidence['confirmed'])


def capture():
    if FILE.exists():
        return read()
    x = v.initial()
    now = v.fw.ist_now()
    if v.feed.latest(now)<DAY or not paper.enabled():
        raise ValueError('Outside the completed-session window or reviews disabled.')
    data,errors = v.fw.historical_many(list(x['ids']),'2y',now=now)
    if errors or set(data)!=set(x['ids']):
        raise ValueError('Incomplete Yahoo history.')
    provider = v.v76.samples(x,data,[PREV,DAY])
    raw = {k:download(url.format(DAY)) for k,url in FILES.items()}
    result = compare(provider,raw)
    doc = dict(stamp=v.fw.ist_now().isoformat(),provider=provider,verification=result)
    once(FILE,forward.encode(dict(doc,receipt=forward.checksum(doc))))
    return read()


def read():
    doc = json.loads(FILE.read_bytes())
    receipt = doc.pop('receipt')
    if (forward.checksum(doc)!=receipt or v.feed.latest(pd.Timestamp(doc['stamp']))<DAY
            or doc['verification']!=compare(doc['provider'],v.inputs(DAY)[0])):
        raise ValueError('December 28 verification failed offline replay.')
    return dict(doc,receipt=receipt)


if __name__=='__main__':
    result = capture()
    print(result['stamp'],result['receipt'])
    print(pd.DataFrame(result['verification']['rows']).to_string(index=False))
