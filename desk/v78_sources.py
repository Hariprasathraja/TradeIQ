"""V7.8 extra inputs. Only the explicitly invoked collector uses the network."""
import json
from hashlib import sha256
from html.parser import HTMLParser
from decimal import Decimal
import pandas as pd
import requests
from desk import v77 as v
from desk.v77_sources import once, blob, inputs

ROOT = v.ROOT.parent/'v78'
PLAN = v.PLAN.with_name('v78-plan.json')
PIN = '799a56bcb99e7fbbf86efdf2dc3a830da373aca61a8511be1f36c11ccb9ec733'
REPORT = PLAN.with_name('v78-results.json')
DAYS = v.feed.dates_between(pd.Timestamp('2026-11-25'),pd.Timestamp('2026-12-10'))
MIRROR = 'https://marketscreen.in/data/ohlcv/{}/'
ETFS = {'NIFTYBEES.NS':'INF204KB14I2','GOLDBEES.NS':'INF204KB17I5'}


def plan():
    raw = PLAN.read_bytes()
    if sha256(raw).hexdigest()!=PIN:
        raise ValueError('V7.8 plan changed.')
    doc = json.loads(raw)
    ids = v.initial()['ids']
    if ETFS!=doc['instruments'] or any(ids[s]!=code for s,code in ETFS.items()):
        raise ValueError('Unexpected ETF identity.')
    return doc


def read(path):
    doc = json.loads(path.read_bytes())
    receipt = doc.pop('receipt')
    if doc['plan']!=PIN or receipt!=v.feed.checksum(doc):
        raise ValueError('V7.8 evidence changed. '+path.name)
    return dict(doc,receipt=receipt)


def save(path,**fields):
    doc = dict(plan=PIN,**fields)
    once(path,json.dumps(dict(doc,receipt=v.feed.checksum(doc)),sort_keys=True,allow_nan=False).encode())
    return read(path)


class Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cell = None
        self.row = []

    def handle_starttag(self,tag,attrs):
        if tag=='tr':
            self.row = []
        if tag=='td':
            self.cell = ''

    def handle_data(self,data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self,tag):
        if tag=='td' and self.cell is not None:
            self.row.append(self.cell.strip())
            self.cell = None
        if tag=='tr' and self.row:
            self.rows.append(self.row)


def mirror(body,s):
    parser = Table()
    parser.feed(body.decode('utf8'))
    rows = {}
    for row in parser.rows:
        if len(row)!=8 or row[1]!='EQ' or row[2]!=ETFS[s]:
            continue
        if row[0] in rows:
            raise ValueError('Duplicate reference row.')
        volume = int(row[-1].replace(',',''))
        rows[row[0]] = [float(Decimal(k)) for k in row[3:7]]+[volume]
    return rows


def collect():
    plan()
    path = ROOT/'sample.json'
    if not path.exists():
        data,err = v.fw.historical_many(list(ETFS),'2y',now=v.fw.ist_now())
        if err:
            raise ValueError('Provider download incomplete.')
        save(path,stamp=v.fw.ist_now().isoformat(),provider=v.v76.samples(dict(ids=ETFS),data,DAYS))
    for s in ETFS:
        target = ROOT/(s+'.json')
        if not target.exists():
            url = MIRROR.format(s[:-3])
            try:
                response = requests.get(url,timeout=15,allow_redirects=False)
                if response.status_code!=200 or response.url!=url or len(response.content)>4000000:
                    raise ValueError('Reference HTTP status '+str(response.status_code))
                rows = mirror(response.content,s)
                if not rows:
                    raise ValueError('No reference prices.')
                sha = sha256(response.content).hexdigest()
                once(ROOT/(s+'.html'),response.content)
                save(target,url=url,sha256=sha,stamp=v.fw.ist_now().isoformat())
                print(s,len(rows),'reference dates',flush=True)
            except (requests.RequestException,ValueError) as exc:
                print('Reference unavailable',s,str(exc)[:100],flush=True)
    for day in DAYS:
        try:
            inputs(day,ROOT,online=True)
            print(day.date(),'ready',flush=True)
        except (OSError,ValueError) as exc:
            print(day.date(),str(exc)[:120],flush=True)


if __name__=='__main__':
    collect()
