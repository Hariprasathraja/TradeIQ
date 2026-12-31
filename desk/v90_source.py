"""Download public NSE financial filings into a dated research snapshot."""
from concurrent.futures import ThreadPoolExecutor
import json, re, time, threading
from urllib.parse import urlsplit
from pathlib import Path
import requests
import pandas as pd
from desk.stock_protocol import CACHE, ROOT, digest, exclusive, ist_now
from desk.v52_data import UNIVERSE
from desk.v77_sources import once

DIR=CACHE/'v90'
SYMBOLS=list(UNIVERSE)
ASOF='2026-12-30'
RAW=DIR/ASOF
HOST='https://www.nseindia.in/api/'
LOCAL=threading.local()


def fetch(url,path,params=None):
    if path.exists():
        return path.read_bytes()
    if urlsplit(url).hostname not in ('www.nseindia.in','www.nseindia.com','nsearchives.nseindia.in','nsearchives.nseindia.com','archives.nseindia.com'):
        raise ValueError('Unrecognized filing host.')
    if not hasattr(LOCAL,'session'):
        LOCAL.session=requests.Session()
        LOCAL.session.headers.update({'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36'})
    for attempt in range(3):
        time.sleep(.35+attempt*2)
        try:
            resp=LOCAL.session.get(url,params=params,timeout=16)
            resp.raise_for_status()
            data=resp.content
            if len(data)>12_000_000 or not data:
                raise ValueError('Bad document size')
            if path.suffix=='.json':
                json.loads(data)
            elif path.suffix=='.xml' and b'xbrl' not in data[:1800].lower():
                raise ValueError('No XBRL body')
            once(path,data)
            return data
        except (requests.RequestException,ValueError) as exc:
            if attempt==2 or getattr(getattr(exc,'response',None),'status_code',0) in (403,404):
                raise


def index(symbol,folder=RAW):
    code=symbol.removesuffix('.NS')
    older=json.loads(fetch(HOST+'corporates-financial-results',folder/(code+'-old.json'),
          dict(index='equities',symbol=code,from_date='01-01-2018',to_date='31-12-2024',period='Quarterly')))
    older+=json.loads(fetch(HOST+'corporates-financial-results',folder/(code+'-bridge.json'),
          dict(index='equities',symbol=code,from_date='01-01-2025',to_date='31-03-2025',period='Quarterly')))
    newer=[]
    for page in range(1,12):
        chunk=json.loads(fetch(HOST+'integrated-filing-results',folder/(code+'-'+str(page)+'.json'),
              dict(index='equities',type='Integrated Filing- Financials',page=page,size=20,period_ended='all',symbol=code)))
        newer+=chunk['data']
        if len(newer)>=int(chunk['totalCount']) or not chunk['data']:
            break
    rows=[]
    for item in older+newer:
        if item.get('symbol')!=code or item.get('type_Sub','Original')!='Original' or item.get('reInd') in ('R','Y'):
            continue
        dates=[pd.to_datetime(item[n],dayfirst=True) for n in ('broadcast_Date','creation_Date','exchdisstime','broadCastDate','filingDate','revised_Date') if item.get(n) and item[n]!='-']
        url=item.get('xbrl') or ''
        if not dates or not re.fullmatch(r'https://[a-z.]+/corporate/xbrl/[A-Za-z0-9_.-]+\.xml',url,re.I):
            continue
        end=pd.to_datetime(item.get('toDate') or item['qe_Date'],dayfirst=True)
        public=max(dates)
        if str(end.date())<'2018-03-31' or public.date()<=end.date() or str(public.date())>folder.name:
            continue
        rows.append(dict(name=symbol,end=str(end.date()),published=str(public),basis=item['consolidated'].replace('Non-Consolidated','Standalone'),
                         url=url,isin=item.get('isin'),seq=str(item.get('seqNumber') or item.get('seq_Id'))))
    # Never mix standalone and consolidated statements for the same issuer.
    basis='Consolidated' if any(r['basis']=='Consolidated' for r in rows) else 'Standalone'
    return sorted([r for r in rows if r['basis']==basis],key=lambda r:(r['end'],r['published']))


def xml_path(row):
    return DIR/'xml'/row['url'].split('/')[-1]


def download(symbol):
    try:
        records=index(symbol)
    except Exception as e:
        print(symbol,'index',str(e)[:180],flush=True)
        return []
    output=[]
    for r in reversed(records):
        path=xml_path(r)
        try:
            fetch(r['url'],path)
            output.append(dict(r,sha=digest(path)))
        except Exception as exc:
            output.append(dict(r,error=str(exc)[:200]))
    print(symbol,len(records),sum('sha' in r for r in output),flush=True)
    return output


if __name__=='__main__':
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows=[r for portion in pool.map(download,SYMBOLS) for r in portion]
    print('Downloaded',sum('sha' in r for r in rows),'of',len(rows))
