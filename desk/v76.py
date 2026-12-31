"""Read-only reconciliation evidence. Never fill, alter or feed quotes to the paper ledger."""
import csv
import io
import json
import re
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from desk import v67_feed as feed, v70_forward as fw, v75_quotes as diagnostic

DIR = fw.DIR.parent/'v76'
CASH = 'https://archives.nseindia.com/products/content/sec_bhavdata_full_{:%d%m%Y}.csv'
DELIVERY = 'https://archives.nseindia.com/archives/equities/mto/MTO_{:%d%m%Y}.DAT'
FIELDS = ('PREV_CLOSE','OPEN_PRICE','HIGH_PRICE','LOW_PRICE','CLOSE_PRICE')
MONTHS = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()


def date_label(day):
    return f'{day.day:02d}-{MONTHS[day.month-1]}-{day.year}'


def quantity(s):
    if not re.fullmatch(r'[0-9]+',s):
        raise ValueError('Non-integer quantity')
    return int(s)


def insert(out,s,vol,delivered,prices=None):
    if s in out or vol<=0 or not 0<=delivered<=vol:
        raise ValueError('Ambiguous EQ row or invalid quantity')
    out[s] = dict(volume=vol,delivery=delivered,prices=prices)


def cash_file(blob,day,symbols):
    f = csv.DictReader(io.StringIO(blob.decode('utf-8-sig')),skipinitialspace=True)
    needed = {'SYMBOL','SERIES','DATE1','TTL_TRD_QNTY','DELIV_QTY',*FIELDS}
    if not f.fieldnames or len(set(f.fieldnames))!=len(f.fieldnames) or not needed<=set(f.fieldnames):
        raise ValueError('Incorrect daily report columns')
    result = {}
    for r in f:
        if r['DATE1'].strip().upper()!=date_label(day):
            raise ValueError('Incorrect daily report date')
        s = r['SYMBOL'].strip()+'.NS'
        if r['SERIES'].strip()!='EQ' or s not in symbols:
            continue
        p = [float(r[k]) for k in FIELDS]
        if not np.isfinite(p).all() or min(p)<=0:
            raise ValueError('Invalid daily price')
        insert(result,s,quantity(r['TTL_TRD_QNTY'].strip()),quantity(r['DELIV_QTY'].strip()),p)
    return result


def delivery_file(blob,day,symbols):
    lines = blob.decode('utf-8-sig').splitlines()
    if len(lines)<5 or not lines[0].startswith('Security Wise Delivery Position'):
        raise ValueError('Incorrect delivery header')
    header = lines[1].split(',')
    if (len(header)!=5 or header[:3]!=['10','MTO',day.strftime('%d%m%Y')] or
        lines[2]!=f'Trade Date <{date_label(day)}>,Settlement Type <N>' or
        not lines[3].startswith('Record Type,Sr No,Name of Security,Quantity Traded') or
        quantity(header[4])!=len(lines)-4):
        raise ValueError('Incorrect delivery date or size')
    result = {}
    for j,r in enumerate(csv.reader(lines[4:]),1):
        if len(r)!=7 or r[0]!='20' or quantity(r[1])!=j:
            raise ValueError('Invalid delivery row')
        s = r[2].strip()+'.NS'
        if r[3].strip()=='EQ' and s in symbols:
            insert(result,s,quantity(r[4].strip()),quantity(r[5].strip()))
    return result


def side_source(folder,day,template,parser,symbols):
    url = template.format(day)
    path = folder/url.rsplit('/',1)[-1]
    pin = path.with_suffix(path.suffix+'.sha256')
    if path.exists() or pin.exists():
        blob = path.read_bytes()
        if sha256(blob).hexdigest()!=pin.read_text():
            raise ValueError('Saved report changed')
        rows = parser(blob,day,symbols)
    else:
        response = requests.get(url,timeout=10,allow_redirects=False)
        if response.status_code!=200 or response.url!=url or not 0<len(response.content)<=8_000_000:
            raise ValueError('Report unavailable')
        blob = response.content
        rows = parser(blob,day,symbols)
        if set(rows)==set(symbols):
            feed.atomic(path,blob)
            feed.atomic(pin,sha256(blob).hexdigest().encode())
    return rows,dict(url=url,sha256=sha256(blob).hexdigest())


def corroborate(rows,official,cash,delivery):
    for row in rows:
        s = row['Symbol']
        c,d = cash.get(s),delivery.get(s)
        row['Daily report'] = c['volume'] if c else None
        row['Delivery report'] = d['volume'] if d else None
        if not c or not d:
            status = 'Incomplete'
        elif c['prices']!=official[s][:5]:
            status = 'Price mismatch'
        elif not row['NSE volume']==c['volume']==d['volume']:
            status = 'Volume mismatch'
        elif c['delivery']!=d['delivery']:
            status = 'Delivery mismatch'
        else:
            status = 'Confirmed'
        row['NSE checks'] = status


def archive_copy(day):
    name = f'BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'
    path = feed.DIR/name
    blob = path.read_bytes()
    digest = sha256(blob).hexdigest()
    if path.with_suffix('.sha256').read_text()!=digest:
        raise ValueError('Primary archive differs from its receipt')
    return feed.parse(blob,day),dict(url=feed.BASE+name,sha256=digest)


def samples(state,data,dates):
    # Only the provider bars at the decision boundary and the pending dates are needed.
    records = {}
    for s in state['ids']:
        f = data.get(s)
        if f is None or f.index.has_duplicates or not f.index.is_monotonic_increasing:
            records[s] = {}
            continue
        records[s] = {str(t.date()):[float(a) if np.isfinite(a) else None for a in f.loc[t,fw.COLUMNS]]
                      for t in dates if t in f.index}
    return records


def session(anchor,day,data,folder,reader=archive_copy,source=side_source):
    frame,meta = reader(day)
    raw = {}
    for s,isin in anchor['ids'].items():
        bar,prev = fw.checked(frame,s,isin)
        if not np.isfinite(prev) or prev<=0:
            raise ValueError('Invalid previous close')
        raw[s] = [prev,*bar.tolist()]
    rows = diagnostic.compare(anchor,day,frame,data)
    tables,sources = {},{'primary':meta}
    for tag,url,parser in [('daily',CASH,cash_file),('delivery',DELIVERY,delivery_file)]:
        try:
            tables[tag],sources[tag] = source(folder,day,url,parser,anchor['ids'])
        except (OSError,requests.RequestException,ValueError,KeyError,TypeError,IndexError,csv.Error,AttributeError) as exc:
            tables[tag] = {}
            sources[tag] = dict(url=url.format(day),error=type(exc).__name__)
    corroborate(rows,raw,tables['daily'],tables['delivery'])
    return dict(day=str(day.date()),sources=sources,exchange=raw,rows=rows,
                matched=sum(r['Status']=='Matched' for r in rows),
                confirmed=sum(r['NSE checks']=='Confirmed' for r in rows))


def capture(state,data,stamp,outcome,reason='',recorded=None,folder=DIR,reader=archive_copy,source=side_source):
    fw.verify(state)
    if stamp.tzinfo is None:
        raise ValueError('Timestamp must be timezone aware')
    stamp = stamp.tz_convert('Asia/Kolkata')
    end = stamp.normalize().tz_localize(None)
    dates = fw.dates_between(pd.Timestamp(state['last']),end)[:253-len(state['curve'])]
    if not 2<=len(dates)<=32 or dates[0]!=pd.Timestamp(state['last']):
        raise ValueError('Unexpected audit period')
    if outcome not in ('Blocked','Recorded') or (outcome=='Recorded')!=(recorded is not None):
        raise ValueError('Missing review outcome')
    folder.mkdir(parents=True,exist_ok=True)
    anchor = state
    checks = []
    for day in dates[1:]:
        try:
            x = session(anchor,day,data,folder,reader,source)
        except (OSError,KeyError,ValueError,IndexError,TypeError) as exc:
            checks.append(dict(day=str(day.date()),error=type(exc).__name__))
            break
        checks.append(x)
        anchor = dict(ids=state['ids'],last=x['day'],history={s:[r[1:]] for s,r in x['exchange'].items()})
    doc = dict(version='7.6',stamp=stamp.isoformat(),prior=state['receipt'],last=state['last'],
               through=str(dates[-1].date()),outcome=outcome,reason=reason,recorded=recorded,
               provider=samples(state,data,dates),checks=checks)
    key = feed.checksum(doc)
    path = folder/(stamp.strftime('%Y%m%dT%H%M%S%f')+'-'+key+'.json')
    if not path.exists():
        feed.publish(path,doc)
    return path


def read(path):
    doc = json.loads(path.read_text(encoding='utf8'))
    key = feed.checksum(doc)
    prefix = pd.Timestamp(doc['stamp']).strftime('%Y%m%dT%H%M%S%f')
    if path.name!=prefix+'-'+key+'.json' or doc['version']!='7.6':
        raise ValueError('Quote review receipt changed')
    return doc


def history(folder=DIR,limit=50):
    return [read(p) for p in sorted(folder.glob('*.json'),reverse=True)[:limit]]


def replay(path,state):
    """Recheck stored inputs with the unchanged engine, without publishing a close."""
    doc = read(path)
    fw.verify(state)
    if doc['prior']!=state['receipt']:
        raise ValueError('Different starting record')
    provider = {s:pd.DataFrame.from_dict(rows,orient='index',columns=fw.COLUMNS,dtype=float)
                for s,rows in doc['provider'].items()}
    for f in provider.values():
        f.index = pd.to_datetime(f.index)
    for x in doc['checks']:
        if 'error' in x:
            raise ValueError('Incomplete exchange evidence')
        for meta in x['sources'].values():
            if 'error' in meta:
                raise ValueError('Incomplete secondary evidence')
        day = pd.Timestamp(x['day'])
        def local(folder,t,template,parser,symbols):
            file = folder/template.format(t).rsplit('/',1)[-1]
            if not file.exists():
                raise ValueError('Missing saved report')
            return side_source(folder,t,template,parser,symbols)
        if x is doc['checks'][0]:
            anchor = state
        fresh = session(anchor,day,provider,path.parent,archive_copy,local)
        if x!=fresh:
            raise ValueError('Saved evidence no longer reproduces')
        anchor = dict(ids=state['ids'],last=x['day'],history={s:[r[1:]] for s,r in x['exchange'].items()})
    try:
        result = fw.advance(state,provider,pd.Timestamp(doc['stamp']),archive_copy)
    except ValueError as exc:
        if doc['outcome']=='Blocked' and str(exc)==doc['reason']:
            return 'Blocked'
        raise
    if result['receipt']!=doc['recorded']:
        raise ValueError('Paper close does not reproduce')
    return 'Recorded'
