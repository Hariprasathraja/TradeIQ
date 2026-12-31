"""Independent NSE archive cache for the V7.7 data study. No portfolio writes."""
import json
import os
from hashlib import sha256
from uuid import uuid4

import pandas as pd
import requests

from desk import v76
from desk.v76 import fw, feed

ROOT = fw.DIR.parent/'v77'
PLAN = fw.ROOT/'reports'/'v77-plan.json'
PIN = 'd2768d8b39c275a7dc57521d2fe33f11988e2bfeaa262235058a66c585854681'
PRIMARY = feed.BASE+'BhavCopy_NSE_CM_0_0_0_{:%Y%m%d}_F_0000.csv.zip'
FILES = dict(primary=PRIMARY, daily=v76.CASH, delivery=v76.DELIVERY)
BASE = pd.Timestamp('2026-12-10')
KNOWN = pd.Timestamp('2026-12-28')
DATES = feed.dates_between(BASE,KNOWN)
FORWARD = feed.dates_between(KNOWN,pd.Timestamp('2027-02-15'))[1:22]


def initial():
    if sha256(PLAN.read_bytes()).hexdigest()!=PIN:
        raise ValueError('V7.7 plan changed.')
    x = json.loads(fw.INITIAL.read_bytes())
    fw.verify(x)
    if x['receipt']!=json.loads(PLAN.read_bytes())['start_receipt']:
        raise ValueError('Unexpected roster.')
    return x


def once(path,body):
    """Publish complete evidence without replacing an earlier capture."""
    path.parent.mkdir(parents=True,exist_ok=True)
    temp = path.with_name(uuid4().hex+'.part')
    try:
        temp.write_bytes(body)
        try:
            os.link(temp,path)
        except FileExistsError:
            if path.read_bytes()!=body:
                raise ValueError('Conflicting evidence for '+path.name)
    finally:
        temp.unlink(missing_ok=True)


def blob(day,tag,folder=ROOT,online=False):
    url = FILES[tag].format(day)
    path = folder/'raw'/url.rsplit('/',1)[1]
    pin = path.with_name(path.name+'.sha256')
    if path.exists() or pin.exists() or not online:
        body = path.read_bytes()
        if sha256(body).hexdigest()!=pin.read_text():
            raise ValueError('NSE file changed. '+path.name)
    else:
        with requests.get(url,timeout=15,allow_redirects=False,stream=True) as response:
            if response.status_code!=200 or response.url!=url:
                raise ValueError('NSE report unavailable. '+path.name)
            out = bytearray()
            for chunk in response.iter_content(65536):
                out.extend(chunk)
                if len(out)>8000000:
                    raise ValueError('Oversized NSE report.')
            body = bytes(out)
        if tag=='primary':
            feed.parse(body,day)
        else:
            parser = v76.cash_file if tag=='daily' else v76.delivery_file
            ids = initial()['ids']
            if set(parser(body,day,ids))!=set(ids):
                raise ValueError('Incomplete NSE file. '+path.name)
        once(path,body)
        once(pin,sha256(body).hexdigest().encode())
    return body,dict(url=url,sha256=sha256(body).hexdigest())


def inputs(day,folder=ROOT,online=False):
    raw,meta = {},{}
    for tag in FILES:
        raw[tag],meta[tag] = blob(day,tag,folder,online)
    return raw,meta


def collect():
    """Capture the specified retrospective sample once, including missing rows."""
    x = initial()
    target = ROOT/'sample.json'
    if not target.exists():
        now = fw.ist_now()
        data,errors = fw.historical_many(list(x['ids']),'2y',now=now)
        if errors:
            raise ValueError('Provider download incomplete. '+str(list(errors)))
        sample = dict(stamp=fw.ist_now().isoformat(),provider=v76.samples(x,data,DATES),plan=PIN)
        once(target,json.dumps(dict(sample,receipt=feed.checksum(sample)),allow_nan=False).encode())
    for day in DATES:
        try:
            for tag in (['primary'] if day==BASE else FILES):
                blob(day,tag,online=True)
            print(day.date(),'ready',flush=True)
        except (ValueError,requests.RequestException,OSError) as exc:
            print(day.date(),str(exc)[:150],flush=True)


if __name__=='__main__':
    collect()
