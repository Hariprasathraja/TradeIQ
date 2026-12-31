"""Check missing recent prices against NSE archives. Never overwrite provider rows."""
import io
import json
import os
from uuid import uuid4
from zipfile import ZipFile,BadZipFile
import numpy as np
import pandas as pd
from data.market import COLUMNS,cutoff,ist_now,historical_many
from desk.service import LOCK
from desk.v56_study import FOLDER,digest
from desk.v60 import ETF,checksum
from desk import v52_forward as primary, v60_feed as shadow
from desk.trial_monitor import TrialMonitor

DIR = FOLDER/'v67'
BASE = 'https://archives.nseindia.com/content/cm/'
FIELDS = ['OpnPric','HghPric','LwPric','ClsPric','TtlTradgVol']
# NSE CMTR71775 and CMTR78111. Special sessions need an explicit calendar review.
CLOSED = pd.to_datetime(['2026-11-24','2026-12-25','2027-01-26','2027-03-10',
    '2027-03-22','2027-03-26','2027-04-14','2027-04-15','2027-04-19','2027-05-17','2027-06-16'])


def atomic(path,body):
    temp = path.with_name(uuid4().hex+'.part')
    try:
        temp.write_bytes(body)
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


def publish(path,doc):
    atomic(path,json.dumps(doc,allow_nan=False,sort_keys=True).encode())


def latest(stamp):
    day = cutoff(stamp)-pd.offsets.BDay(1)
    while day in CLOSED:
        day -= pd.offsets.BDay(1)
    return day


def dates_between(start,end):
    if start>end:
        raise ValueError('Check the NSE session calendar before proceeding.')
    return pd.bdate_range(start,end).difference(CLOSED)


def parse(blob,day):
    try:
        with ZipFile(io.BytesIO(blob)) as archive:
            items = archive.infolist()
            if len(items)!=1 or items[0].file_size>25000000 or not items[0].filename.endswith('.csv'):
                raise ValueError('Unexpected exchange contents.')
            frame = pd.read_csv(archive.open(items[0]),low_memory=False)
    except (BadZipFile,OSError,UnicodeError,pd.errors.ParserError) as exc:
        raise ValueError('Cannot read the NSE daily file.') from exc
    need = {'TradDt','BizDt','Sgmt','Src','TckrSymb','SctySrs','ISIN','PrvsClsgPric',*FIELDS}
    if not need.issubset(frame.columns):
        raise ValueError('Unknown NSE file format.')
    frame = frame[(frame.Sgmt=='CM') & (frame.Src=='NSE') & (frame.SctySrs=='EQ')]
    if frame.empty or any(set(frame[k])!={str(day.date())} for k in ['TradDt','BizDt']):
        raise ValueError('Exchange date or market mismatch.')
    return frame.set_index('TckrSymb')


def archive(day):
    name = f'BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'
    path = DIR/name
    pin = path.with_suffix('.sha256')
    if not path.exists():
        import requests
        r = requests.get(BASE+name,timeout=15)
        r.raise_for_status()
        if not r.url.startswith(BASE):
            raise ValueError('Unexpected archive origin.')
        f = parse(r.content,day)
        atomic(path,r.content)
    else:
        f = parse(path.read_bytes(),day)
    sha = digest(path)
    if pin.exists():
        if pin.read_text()!=sha:
            raise ValueError('Exchange file changed. Review required.')
    else:
        atomic(pin,sha.encode())
    return f,dict(url=BASE+name,sha256=sha)


def official(frame,s):
    if not s.endswith('.NS') or s[:-3] not in frame.index:
        raise ValueError('Missing EQ record for '+s)
    row = frame.loc[s[:-3]]
    if (not isinstance(row,pd.Series) or not isinstance(row.ISIN,str) or len(row.ISIN)!=12 or
        (s==ETF and row.ISIN!='INF204KB14I2') or (s!=ETF and not row.ISIN.startswith('INE'))):
        raise ValueError('Ambiguous exchange identity for '+s)
    a = row[FIELDS].to_numpy(float)
    prev = float(row.PrvsClsgPric)
    o,h,l,c,v = a
    if (not np.isfinite(a).all() or min(a)<=0 or not np.isfinite(prev) or prev<=0 or
        l>min(o,c) or h<max(o,c) or v!=int(v) or abs(c/prev-1)>.30 or abs(o/prev-1)>.40):
        raise ValueError('Invalid or discontinuous NSE quote for '+s)
    return row.ISIN,prev,a


def reconcile(data,last,through,saved=None,reader=archive):
    """Only fill holes bracketed by matching unadjusted and adjusted price levels.
    A missing terminal quote needs two earlier anchors. Any conflict blocks the batch.
    """
    saved = saved or {}
    start = pd.Timestamp(last)
    calendar = dates_between(start,through)
    if len(calendar)>32 or start not in calendar or through not in calendar:
        raise ValueError('Unverified or long absence. Review required.')
    if any(f.index.has_duplicates or not f.index.is_monotonic_increasing or
            f.empty or f.index[-1]>through for f in data.values()):
        raise ValueError('Invalid provider calendar.')
    prior = sorted(set().union(*(f.index[f.index<start][-22:] for f in data.values())))
    if len(prior)<20:
        raise ValueError('Need verified volume history.')
    dates = dates_between(prior[-20],through)
    if not any(through in f.index for f in data.values()):
        raise ValueError('No current provider session for comparison.')
    if any(len(f.loc[dates[0]:].index.difference(dates)) for f in data.values()):
        raise ValueError('Unexpected session outside the regular NSE calendar.')
    out,cache,events = dict(data),{},[]
    for s,f in data.items():
        present = f.index[f.Volume>0]
        gaps = dates.difference(present)
        if not len(gaps):
            continue
        if any(day in f.index for day in gaps) or len(gaps)>10:
            raise ValueError('Zero volume or too many gaps for '+s)
        # Include two preceding sessions for gaps at the current close.
        ext = dates_between(prior[0],through)
        if gaps.min()<=ext[0]:
            raise ValueError('Missing prior anchor for '+s)
        patches = {}
        for group in np.split(ext.get_indexer(gaps),np.where(np.diff(ext.get_indexer(gaps))>1)[0]+1):
            terminal = group[-1]==len(ext)-1
            left = group[0]-(2 if terminal else 1)
            if left<0:
                raise ValueError('Missing earlier reference.')
            span = ext[left:group[-1]+2]
            previous = isin = None
            anchors = 0
            for day in span:
                if day not in cache:
                    cache[day] = reader(day)
                exchange,source = cache[day]
                code,prev,a = official(exchange,s)
                if isin and (code!=isin or not np.isclose(prev,previous,rtol=0,atol=.005)):
                    raise ValueError('Broken NSE price or ISIN chain for '+s)
                previous,isin = a[3],code
                if day not in gaps:
                    if day not in present or not np.allclose(f.loc[day,COLUMNS].to_numpy(float)[:4],a[:4],rtol=1e-6,atol=.005):
                        raise ValueError('Adjusted price mismatch for '+s)
                    anchors += 1
                    continue
                if day<ext[group[0]]:
                    continue
                old = saved.get((s,str(day.date())))
                use = a.copy()
                if old is not None:
                    old = np.array([old[k] for k in COLUMNS],float)
                    if not np.allclose(a[:4],old[:4],rtol=1e-6,atol=.005) or not np.isfinite(old).all() or old[4]<=0:
                        raise ValueError('Saved reference conflicts with NSE for '+s)
                    use = old
                patches[day] = use
                events.append(dict(day=str(day.date()),symbol=s,isin=code,source=source,
                    origin='Verified saved bar' if old is not None else 'NSE daily file',
                    values=dict(zip(COLUMNS,use.tolist())),exchange_volume=int(a[4])))
            if anchors!=2:
                raise ValueError('Need two verified price anchors.')
        extra = pd.DataFrame.from_dict(patches,orient='index',columns=COLUMNS)
        if set(extra.index)!=set(gaps):
            raise ValueError('Unverified gaps remain.')
        out[s] = pd.concat([f,extra]).sort_index()
        out[s].index.name = 'Date'
    if any(not f.loc[dates[0]:].index.equals(dates) for f in out.values()):
        raise ValueError('Incomplete reconciliation.')
    return out,dict(through=str(through.date()),last=last,events=events,
                    sources={str(day.date()):ref for day,(_,ref) in cache.items()})
