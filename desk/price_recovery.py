"""V7.0 paper recovery of absent ETF bars. Never modify a provider sample."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd

from desk import verified_volume as volume, v81_feed as exchange
from desk.verified_volume import audit, eligible, fw, once, paper

POLICY = 'Absent ETF rows only / three NSE publications / v1'
CACHE = paper.DIR.parent/'price-reports'
ASSETS = exchange.ASSETS


def calendar(old,review,now):
    stamp = pd.Timestamp(review['stamp']).tz_convert('Asia/Kolkata')
    now = now.tz_convert('Asia/Kolkata')
    if (not eligible(stamp) or not eligible(now) or now<stamp or now.date()!=stamp.date()
            or review['outcome']!='Blocked' or review['recorded'] is not None
            or review['prior']!=old['receipt'] or review['last']!=old['last']
            or not review['reason'].startswith(('Missing provider cross-check for ',
                    'A V7.0 quote is unavailable.',volume.CONFLICT))):
        return []
    days = fw.dates_between(pd.Timestamp(old['last']),stamp.tz_localize(None).normalize())
    if not 2<=len(days)<=32 or len(old['curve'])>=252:
        return []
    days = days[:253-len(old['curve'])]
    if str(days[-1].date())!=review['through'] or str(days[0].date())!=old['last']:
        raise ValueError('Unverified review calendar.')
    return list(days)


def missing(ids,sample,days):
    if len(ids)!=12 or set(sample)!=set(ids) or any(ids.get(k)!=v for k,v in exchange.IDS.items()):
        raise ValueError('Unexpected paper roster.')
    gaps = {}
    for day in days:
        token = str(day.date())
        symbols = sorted(s for s in ids if token not in sample[s])
        if set(symbols)-set(ASSETS):
            raise ValueError('Waiting for missing stock prices on '+token)
        if symbols:
            gaps[token] = symbols
    return gaps


def resolve(ids,anchor,days,sample,reader):
    """anchor is the previous verified OHLCV row for each symbol, never an estimate."""
    gaps = missing(ids,sample,days)
    if not gaps:
        raise ValueError('No missing ETF observations.')
    first = str(days[0].date())
    effective = deepcopy(sample)
    for s in gaps.get(first,[]):
        effective[s][first] = anchor[s][:]
    previous = {s:anchor[s][3] for s in ids}
    archives, sessions = {}, {}
    for day in days[1:]:
        token = str(day.date())
        raw,refs = reader(day)
        # Validate exchange identity, both sets of OHLC, three exact traded
        # quantities and both delivered quantities before using any missing row.
        pair = dict(zip(ASSETS,exchange.verify(raw,day)))
        for s,row in pair.items():
            prev,o,_,_,c,_ = row
            if abs(prev-previous[s])>1e-7 or abs(o/prev-1)>.40 or abs(c/prev-1)>.30:
                raise ValueError('Unverified ETF close chain for '+s)
            if s in gaps.get(token,[]):
                effective[s][token] = row[1:]
        # Keep the original adjusted-price tests on all provider rows. Any
        # unexplained change of scale across an absent session fails this check.
        bars,changes = volume.validate(day,ids,previous,effective,raw)
        for s,change in changes.items():
            effective[s][token][4] = change['nse']
        for s in ASSETS:
            if bars[s]!=pair[s]:
                raise ValueError('Independent ETF checks disagree.')
        sessions[token] = dict(reports=refs,changes=changes,
                               recovered={s:pair[s][1:] for s in gaps.get(token,[])})
        archives[day] = audit.feed.parse(raw['primary'],day),refs['primary']
        previous = {s:bars[s][4] for s in ids}
    return effective,archives,dict(policy=POLICY,anchor=first,
        prior_from_ledger=gaps.get(first,[]),sessions=sessions)


def reconcile(old,path,stamp,backup=CACHE,online=False):
    fw.verify(old)
    review = audit.read(path)
    days = calendar(old,review,stamp)
    if not days:
        raise ValueError('Ineligible or superseded price review.')
    checks = {item['day']:item for item in review['checks']}
    if len(checks)!=len(review['checks']) or not set(checks)<={str(d.date()) for d in days[1:]}:
        raise ValueError('Unexpected audit dates.')
    def reader(day):
        check = checks.get(str(day.date()),{})
        return volume.evidence(day,check,path.parent,backup,online)
    anchor = {s:rows[-1] for s,rows in old['history'].items()}
    effective,archives,proof = resolve(old['ids'],anchor,days,review['provider'],reader)
    data = {}
    for s,values in effective.items():
        f = pd.DataFrame.from_dict(values,orient='index',columns=fw.COLUMNS,dtype=float)
        f.index = pd.to_datetime(f.index)
        data[s] = f.sort_index()
    result = fw.advance(old,data,stamp,archives.__getitem__)
    if result['adjustments']!=old['adjustments']:
        raise ValueError('Corporate actions require a separate review.')
    obs = result['observations'][-1]
    proof.update(review=path.name,checked=review['stamp'],engine=sha256(Path(__file__).read_bytes()).hexdigest())
    obs['price_review'] = proof
    result = fw.seal(result)
    fw.verify(result)
    return result


def replay(old,new,reports=audit.DIR,backup=CACHE):
    fw.verify(new)
    obs = new['observations'][-1]
    name = obs['price_review']['review']
    path = reports/name
    if path.name!=name or reconcile(old,path,pd.Timestamp(obs['timestamp']),backup)!=new:
        raise ValueError('Price recovery does not reproduce.')


def recover(worker,folder=paper.DIR,reports=audit.DIR,backup=CACHE):
    now = paper.ist_now()
    if not eligible(now) or not worker.active() or not paper.enabled():
        return None
    old = paper.read(folder)
    path = volume.latest(reports,now)
    if path is None or old['last']>=str(now.date()) or len(old['curve'])>=252:
        return None
    review = audit.read(path)
    days = calendar(old,review,now)
    if not days or not missing(old['ids'],review['provider'],days):
        return None
    # Fetch missing reports outside both locks, then replay from disk.
    reconcile(old,path,now,backup,online=True)
    if not worker.review_lock.acquire(blocking=False):
        return 'Paper review in progress.'
    try:
        stamp = paper.ist_now()
        if not worker.active() or not paper.enabled() or path!=volume.latest(reports,stamp):
            return None
        result = reconcile(old,path,stamp,backup)
        replay(old,result,reports,backup)
        with paper.LOCK:
            end = paper.ist_now()
            if (not worker.active() or not paper.enabled() or not eligible(end)
                or end.date()!=stamp.date() or path!=volume.latest(reports,end)
                or paper.read(folder)['receipt']!=old['receipt']):
                return None
            once(folder/('close-'+result['last']+'.json'),json.dumps(result,allow_nan=False).encode())
            if paper.read(folder)!=result:
                raise ValueError('Price recovery failed readback.')
            worker.message = 'Recorded '+result['last']+' with verified NSE ETF prices.'
            return worker.message
    finally:
        worker.review_lock.release()
