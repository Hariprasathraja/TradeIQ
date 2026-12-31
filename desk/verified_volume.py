"""V7.0 paper-only volume policy. Keep all raw Yahoo samples and original decisions."""
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd

from desk import v70_monitor as paper, v76 as audit, v77
from desk.v67_reviews import eligible
from desk.v77_sources import FILES, blob, once

fw = audit.fw
POLICY = 'V7.0 / NSE traded volume v1'
SUPPLEMENT = paper.DIR.parent/'v70-volume'
CONFLICT = 'Conflicting NSE and provider quotes for '


def eligible_review(state, review, now):
    t = pd.Timestamp(review['stamp']).tz_convert('Asia/Kolkata')
    now = now.tz_convert('Asia/Kolkata')
    return (eligible(t) and eligible(now) and t.date()==now.date() and t<=now
            and str(t.date())>state['last'] and len(state['curve'])<252
            and review['outcome']=='Blocked' and review['recorded'] is None
            and review['reason'].startswith(CONFLICT)
            and review['last']==state['last'] and review['prior']==state['receipt'])


def evidence(day, check, folder, backup, online):
    """Read the original signed files first. Independently cache only missing reports."""
    raw, refs = {}, {}
    for key,template in FILES.items():
        url = template.format(day)
        ref = check.get('sources',{}).get(key)
        if ref is None or 'error' in ref:
            # The original review can predate publication of a supporting report.
            # A separate cache keeps this path deterministic during later replay.
            body,ref = blob(day,key,backup,online)
        else:
            name = url.rsplit('/',1)[1]
            path = (audit.feed.DIR if key=='primary' else folder)/name
            pin = path.with_suffix('.sha256') if key=='primary' else path.with_name(name+'.sha256')
            body = path.read_bytes()
            if pin.read_text()!=ref['sha256']:
                raise ValueError('Exchange receipt changed for '+name)
        if ref!=dict(url=url,sha256=sha256(body).hexdigest()):
            raise ValueError('Unexpected exchange report for '+key)
        raw[key],refs[key] = body,ref
    return raw,refs


def validate(day, ids, previous, provider, raw):
    # Two parsers check all three NSE files, including identity and delivery fields.
    result = v77.evaluate(day,ids,previous,provider,raw)
    if (result['confirmed']!=len(ids) or result['accepted']!=len(ids)
            or set(result['bars'])!=set(ids)):
        failed = [r['Symbol']+' '+r['Decision'] for r in result['rows'] if r['Decision']!='Accepted']
        raise ValueError('Incomplete exchange or price checks. '+', '.join(failed))
    differences = {}
    for row in result['rows']:
        s = row['Symbol']
        if row['Status']=='Volume conflict':
            differences[s] = dict(yahoo=row['Provider volume'],nse=row['Verified volume'])
        elif row['Status']!='Matched':
            raise ValueError('Only volume discrepancies are eligible.')
    return result['bars'], differences


def reconcile(state, path, stamp, backup=SUPPLEMENT, online=False):
    """Replay the blocked attempt, then apply the amended data rule in memory."""
    fw.verify(state)
    review = audit.read(path)
    stamp = stamp.tz_convert('Asia/Kolkata')
    if not eligible_review(state,review,stamp):
        raise ValueError('Stale or ineligible review.')
    ids = state['ids']
    if len(ids)!=12 or set(review['provider'])!=set(ids):
        raise ValueError('Incomplete provider roster.')
    data = {}
    for s,values in review['provider'].items():
        frame = pd.DataFrame.from_dict(values,orient='index',columns=fw.COLUMNS,dtype=float)
        frame.index = pd.to_datetime(frame.index)
        data[s] = frame.sort_index()
    observed = pd.Timestamp(review['stamp'])
    try:
        fw.advance(state,data,observed,audit.archive_copy)
    except ValueError as exc:
        if str(exc)!=review['reason']:
            raise ValueError('Original block did not reproduce.') from exc
    else:
        raise ValueError('Unblocked review belongs to the original observer.')
    dates = fw.dates_between(pd.Timestamp(state['last']),stamp.tz_localize(None).normalize())
    if not 2<=len(dates)<=32:
        raise ValueError('Unverified calendar gap.')
    dates = dates[1:253-len(state['curve'])]
    if str(dates[-1].date())!=review['through']:
        raise ValueError('Review calendar changed.')
    previous = {s:state['history'][s][-1][3] for s in ids}
    checks = {c['day']:c for c in review['checks']}
    if len(checks)!=len(review['checks']) or not set(checks)<=set(dates.strftime('%Y-%m-%d')):
        raise ValueError('Invalid review dates.')
    archives, sessions = {}, {}
    for day in dates:
        token = str(day.date())
        raw,refs = evidence(day,checks.get(token,{}),path.parent,backup,online)
        bars,changes = validate(day,ids,previous,review['provider'],raw)
        captured = checks.get(token,{})
        if 'exchange' in captured and captured['exchange']!=bars:
            raise ValueError('Original exchange values changed.')
        archives[day] = (audit.feed.parse(raw['primary'],day),refs['primary'])
        for symbol,change in changes.items():
            # Only the derived frame changes. audit.read(path) always returns original Yahoo.
            data[symbol].at[day,'Volume'] = change['nse']
        sessions[token] = dict(reports=refs,changes=changes)
        previous = {s:bars[s][4] for s in ids}
    if not any(s['changes'] for s in sessions.values()):
        raise ValueError('No verified volume discrepancy.')
    result = fw.advance(state,data,stamp,archives.__getitem__)
    result['observations'][-1]['volume_review'] = dict(policy=POLICY,review=path.name,
        checked=review['stamp'],engine=sha256(Path(__file__).read_bytes()).hexdigest(),sessions=sessions)
    result = fw.seal(result)
    fw.verify(result)
    return result


def replay(old,new,folder=audit.DIR,backup=SUPPLEMENT):
    fw.verify(new)
    obs = new['observations'][-1]
    name = obs['volume_review']['review']
    path = folder/name
    if name!=path.name or reconcile(old,path,pd.Timestamp(obs['timestamp']),backup)!=new:
        raise ValueError('NSE volume review failed replay.')


def latest(folder,stamp):
    return max(folder.glob(stamp.strftime('%Y%m%d')+'T*.json'),default=None)


def post(worker,folder=paper.DIR,reports=audit.DIR,backup=SUPPLEMENT):
    now = paper.ist_now()
    if not eligible(now) or not worker.active() or not paper.enabled():
        return 'Waiting for enabled evening reviews.'
    state = paper.read(folder)
    if state['last']>=str(now.date()) or len(state['curve'])>=252:
        return 'Recorded through '+state['last']
    path = latest(reports,now)
    if path is None or not eligible_review(state,audit.read(path),now):
        return 'Waiting for a volume-only discrepancy.'
    # Download outside the publication lock. No ledger writes until a second offline replay.
    reconcile(state,path,now,backup,online=True)
    if not worker.review_lock.acquire(blocking=False):
        return 'Original review in progress.'
    try:
        stamp = paper.ist_now()
        if not worker.active() or not paper.enabled() or latest(reports,stamp)!=path:
            return 'Paused or superseded.'
        new = reconcile(state,path,stamp,backup)
        replay(state,new,reports,backup)
        with paper.LOCK:
            end = paper.ist_now()
            if (not worker.active() or not paper.enabled() or not eligible(end)
                or end.date()!=stamp.date() or latest(reports,end)!=path
                or paper.read(folder)['receipt']!=state['receipt']):
                return 'Review interrupted or superseded.'
            target = folder/('close-'+new['last']+'.json')
            once(target,json.dumps(new,allow_nan=False).encode())
            if paper.read(folder)!=new:
                raise ValueError('Volume review failed readback.')
            worker.message = 'Recorded '+new['last']+' with verified NSE volume.'
            return worker.message
    finally:
        worker.review_lock.release()
