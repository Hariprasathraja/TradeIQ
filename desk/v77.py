"""V7.7 quote eligibility only. This module has no order or account interface."""
import csv
import io
import json
import sys
from decimal import Decimal
from zipfile import ZipFile

import numpy as np
import pandas as pd

from desk import v76
from desk.v77_sources import (fw, feed, ROOT, PIN, PLAN, DATES, KNOWN,
                              FORWARD, initial, blob, inputs, once)

REPORT = PLAN.with_name('v77-results.json')


def independent(raw,day,ids):
    """Second pass from the original bytes using CSV rows and exact decimals."""
    def select(rows,indices):
        out = {}
        for r in rows:
            sym = r[indices[0]].strip()+'.NS'
            if sym not in ids or r[indices[1]].strip()!='EQ':
                continue
            if sym in out:
                raise ValueError('Duplicate listing. '+sym)
            out[sym] = r
        if set(out)!=set(ids):
            raise ValueError('Missing EQ listing.')
        return out

    def table(stream,names):
        rows = csv.reader(stream,skipinitialspace=True)
        header = [s.strip() for s in next(rows)]
        if len(set(header))!=len(header):
            raise ValueError('Duplicate field.')
        selected = select(rows,[header.index(n) for n in names])
        return {s:dict(zip(header,r,strict=True)) for s,r in selected.items()}

    with ZipFile(io.BytesIO(raw['primary'])) as z:
        info, = z.infolist()
        if info.file_size>25000000:
            raise ValueError('Invalid daily archive.')
        with z.open(info) as f:
            primary = table(io.TextIOWrapper(f,encoding='utf-8-sig'),('TckrSymb','SctySrs'))
    cash = table(io.StringIO(raw['daily'].decode('utf-8-sig')),('SYMBOL','SERIES'))
    lines = raw['delivery'].decode('utf-8-sig').splitlines()
    if lines[1].split(',')[2]!=day.strftime('%d%m%Y') or int(lines[1].split(',')[4])!=len(lines)-4:
        raise ValueError('Wrong delivery file.')
    mto = select(csv.reader(lines[4:]),(2,3))
    result = {}
    for s,isin in ids.items():
        p,c,m = primary[s],cash[s],mto[s]
        if (p['ISIN']!=isin or p['Sgmt']!='CM' or p['Src']!='NSE' or
            p['TradDt']!=str(day.date()) or p['BizDt']!=p['TradDt'] or
            c['DATE1'].strip().upper()!=v76.date_label(day) or m[0]!='20'):
            raise ValueError('Independent identity or date check failed. '+s)
        prices = [Decimal(p[k]) for k in ('PrvsClsgPric','OpnPric','HghPric','LwPric','ClsPric')]
        full = [Decimal(c[k]) for k in ('PREV_CLOSE','OPEN_PRICE','HIGH_PRICE','LOW_PRICE','CLOSE_PRICE')]
        vol,other,traded,delivered,units = [int(val) for val in
            (p['TtlTradgVol'],c['TTL_TRD_QNTY'],m[4],c['DELIV_QTY'],m[5])]
        ok = (prices==full and vol==other==traded and vol>0 and 0<=units==delivered<=traded)
        result[s] = ([float(x) for x in prices]+[vol],ok)
    return result


def evaluate(day,ids,previous,provider,raw):
    frame = feed.parse(raw['primary'],day)
    cash = v76.cash_file(raw['daily'],day,ids)
    delivery = v76.delivery_file(raw['delivery'],day,ids)
    checked = independent(raw,day,ids)
    prior = feed.dates_between(day-pd.Timedelta(days=12),day)[-2]
    anchor = dict(ids=ids,last=str(prior.date()),history={s:[[0,0,0,p,0]] for s,p in previous.items()})
    yahoo = {}
    for s,values in provider.items():
        f = pd.DataFrame.from_dict(values,orient='index',columns=fw.COLUMNS,dtype=float)
        f.index = pd.to_datetime(f.index)
        yahoo[s] = f.sort_index()
    rows = v76.diagnostic.compare(anchor,day,frame,yahoo)
    official = {}
    for s,code in ids.items():
        a,prev = fw.checked(frame,s,code)
        if not np.isfinite(prev) or prev<=0:
            raise ValueError('Invalid previous close. '+s)
        official[s] = [prev,*a.tolist()]
    v76.corroborate(rows,official,cash,delivery)
    for row in rows:
        s = row['Symbol']
        bar,ok = checked[s]
        if bar!=official[s] or ok!=(row['NSE checks']=='Confirmed'):
            raise ValueError('Independent verification disagrees. '+s)
        reason = 'Accepted'
        if not ok:
            reason = row['NSE checks']
        elif abs(bar[0]-previous[s])>1e-7:
            reason = 'Broken close chain'
        elif row['Prices']!='Consistent' or not row['Provider volume']:
            reason = 'Check provider prices or data'
        else:
            current = yahoo[s].loc[day]
            ratio = bar[0]*current.Close/(bar[4]*yahoo[s].loc[prior,'Close'])
            if abs(ratio-1)>=1e-5:
                reason = 'Adjustment needs review'
        row['Decision'] = reason
        row['NSE close'] = bar[4]
        row['Verified volume'] = bar[5] if reason=='Accepted' else None
    return dict(day=str(day.date()),rows=rows,
        exact=sum(r['Status']=='Matched' for r in rows),
        accepted=sum(r['Decision']=='Accepted' for r in rows),
        differences=sum(r['Volume difference'] not in (0,None) for r in rows),
        confirmed=sum(r['NSE checks']=='Confirmed' for r in rows),
        bars=official if all(r['Decision']=='Accepted' for r in rows) else {})


def assess(day,ids,provider,folder=ROOT,online=False):
    prior = feed.dates_between(day-pd.Timedelta(days=12),day)[-2]
    prev,ref = blob(prior,'primary',folder,online)
    frame = feed.parse(prev,prior)
    previous = {s:float(fw.checked(frame,s,code)[0][3]) for s,code in ids.items()}
    raw,sources = inputs(day,folder,online)
    return dict(evaluate(day,ids,previous,provider,raw),sources=dict(previous=ref,**sources))


def verified(path):
    doc = json.loads(path.read_bytes())
    receipt = doc.pop('receipt')
    if doc['plan']!=PIN or receipt!=feed.checksum(doc):
        raise ValueError('V7.7 evidence changed. '+path.name)
    return dict(doc,receipt=receipt)


def save(path,**fields):
    doc = dict(plan=PIN,**fields)
    once(path,json.dumps(dict(doc,receipt=feed.checksum(doc)),sort_keys=True,allow_nan=False).encode())
    return verified(path)


def study():
    x = initial()
    sample = verified(ROOT/'sample.json')
    results = []
    for day in DATES[1:]:
        result = assess(day,x['ids'],sample['provider'])
        results.append(result)
    return dict(sample=sample['receipt'],stamp=sample['stamp'],history=results[:-1],known=results[-1])


def summary(items):
    return [dict(Date=q['day'],Exact=q['exact'],Confirmed=q['confirmed'],
                 Differences=q['differences'],Accepted=q['accepted'],
                 Session='Ready' if q['bars'] else 'Blocked') for q in items]


if __name__=='__main__':
    report = study()
    if sys.argv[1:]==['collect']:
        save(REPORT,**report)
    prior = verified(REPORT)
    if prior!=dict(report,plan=PIN,receipt=prior['receipt']):
        raise ValueError('Offline replay failed.')
    print(pd.DataFrame(summary(report['history']+[report['known']])).to_string(index=False))
