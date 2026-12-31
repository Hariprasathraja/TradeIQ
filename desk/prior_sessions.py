"""Post a contiguous verified prefix of a blocked V7.0 review, always as late.

Only the dashboard can start the worker. No downloads and no edits to past records.
"""
from copy import deepcopy
import json

import pandas as pd
import streamlit as st
from streamlit.runtime import Runtime

from desk import v70_monitor as paper, v76 as audit, v77
from desk.v77_sources import once, FILES
from desk.v67_reviews import eligible
from desk.service import Monitor

fw = audit.fw
POLICY = 'Prior sessions only, exact provider and triple NSE checks, late v1'


def local(folder, day, template, parser, symbols):
    path = folder/template.format(day).rsplit('/',1)[-1]
    if not path.is_file() or not path.with_suffix(path.suffix+'.sha256').is_file():
        raise ValueError('Missing signed report.')
    return audit.side_source(folder,day,template,parser,symbols)


def prefix(old, path, stamp):
    fw.verify(old)
    doc = audit.read(path)
    observed = pd.Timestamp(doc['stamp']).tz_convert('Asia/Kolkata')
    stamp = stamp.tz_convert('Asia/Kolkata')
    if (not eligible(stamp) or not eligible(observed) or stamp.date()!=observed.date()
            or stamp<observed or doc['outcome']!='Blocked' or doc['prior']!=old['receipt']
            or doc['last']!=old['last'] or doc['recorded'] is not None):
        raise ValueError('Review is stale or ineligible.')
    data = {}
    for s,values in doc['provider'].items():
        f = pd.DataFrame.from_dict(values,orient='index',columns=fw.COLUMNS,dtype=float)
        f.index = pd.to_datetime(f.index)
        data[s] = f.sort_index()
    visited = []
    def archive(day):
        visited.append(day)
        return audit.archive_copy(day)
    # The unchanged engine only requests the next date after *all* checks and
    # the portfolio step for the preceding date have succeeded.
    try:
        fw.advance(old,data,observed,archive)
    except ValueError as exc:
        if str(exc)!=doc['reason']:
            raise ValueError('Original block did not reproduce.') from exc
    else:
        raise ValueError('Unblocked batches belong to the regular observer.')
    accepted = visited[:-1]
    if not accepted:
        return None
    state = deepcopy(old)
    sources = {}
    for i,day in enumerate(accepted):
        token = str(day.date())
        if day.date()>=stamp.date() or len(state['curve'])>=252:
            raise ValueError('Only prior sessions may be recovered.')
        check = doc['checks'][i]
        if check['day']!=token or check.get('matched')!=len(old['ids']) or check.get('confirmed')!=len(old['ids']):
            break
        current = audit.session(state,day,data,path.parent,audit.archive_copy,local)
        if current!=check:
            raise ValueError('Saved quotes or supplementary reports changed.')
        raw = {tag:(path.parent/url.format(day).rsplit('/',1)[1]).read_bytes()
               for tag,url in FILES.items() if tag!='primary'}
        raw['primary'] = (audit.feed.DIR/FILES['primary'].format(day).rsplit('/',1)[1]).read_bytes()
        independent = v77.independent(raw,day,state['ids'])
        bars = {}
        for s in state['ids']:
            bar = current['exchange'][s]
            if independent[s]!=(bar,True):
                raise ValueError('Independent exchange check failed.')
            scale = bar[4]/float(data[s].loc[day,'Close'])
            prior = float(data[s].loc[pd.Timestamp(state['last']),'Close'])
            if abs(bar[0]/(scale*prior)-1)>=1e-5:
                raise ValueError('Adjustments require the original full review.')
            bars[s] = bar[1:]
        fw.step(state,token,bars,dict.fromkeys(bars,1.),True)
        sources[token] = current['sources']['primary']
    if not sources:
        return None
    state['observations'].append(dict(timestamp=stamp.isoformat(),prior=old['receipt'],sources=sources,
        recovery=dict(policy=POLICY,review=path.name,observed=doc['stamp'],blocked=str(visited[-1].date()))))
    result = fw.seal(state)
    fw.verify(result)
    return result


def verify_post(old, new, folder=audit.DIR):
    fw.verify(new)
    obs = new['observations'][-1]
    name = obs['recovery']['review']
    path = folder/name
    if path.name!=name or prefix(old,path,pd.Timestamp(obs['timestamp']))!=new:
        raise ValueError('Late posting failed offline replay.')


def recover(worker, folder=paper.DIR, reports=audit.DIR):
    if not worker.active() or not paper.enabled() or not eligible(paper.ist_now()):
        return 'Waiting for an enabled evening review.'
    if not worker.review_lock.acquire(blocking=False):
        return 'Regular review in progress.'
    try:
        old = paper.read(folder)
        reports_today = sorted(reports.glob(paper.ist_now().strftime('%Y%m%d')+'T*.json'))
        if not reports_today or len(old['curve'])>=252:
            return 'No blocked review to recover.'
        path = reports_today[-1]
        check = audit.read(path)
        if (check['outcome']!='Blocked' or check['prior']!=old['receipt'] or
            len(check['checks'])<2 or check['checks'][0].get('matched')!=len(old['ids'])):
            return 'No eligible prior sessions.'
        result = prefix(old,path,paper.ist_now())
        if not result:
            return 'Prior sessions still require verification.'
        verify_post(old,result,reports)
        with paper.LOCK:
            now = paper.ist_now()
            if (not worker.active() or not paper.enabled() or not eligible(now) or
                    str(now.date())!=check['stamp'][:10] or paper.read(folder)['receipt']!=old['receipt']
                    or path!=max(reports.glob(now.strftime('%Y%m%d')+'T*.json'))):
                return 'Review interrupted or superseded.'
            target = folder/('close-'+result['last']+'.json')
            once(target,json.dumps(result,allow_nan=False).encode())
            if paper.read(folder)!=result:
                raise ValueError('Late posting failed readback.')
        return 'Verified and posted late through '+result['last']
    finally:
        worker.review_lock.release()


class Recovery(Monitor):
    def __init__(self,worker):
        super().__init__(db=object())
        self.worker = worker

    def run(self,cfg):
        while not self.done.is_set():
            try:
                self.message = recover(self.worker)
            except Exception as exc:
                self.message = 'Recovery needs review. '+str(exc)[:140]
            if self.done.wait(60):
                return


@st.cache_resource
def watch():
    from desk.v70_view import observer
    runner = Recovery(observer())
    if Runtime.exists() and issubclass(type(Runtime.instance()),Runtime):
        runner.start(None)
    return runner
