"""Late-only ETF price recovery. The output is research data, never a broker or ledger input."""
import json
import math
import sys
from hashlib import sha256
import pandas as pd
from desk.v78_sources import v, ROOT, REPORT, DAYS, ETFS, MIRROR, plan, inputs, mirror, save, read
from desk import v77_monitor


def token(t):
    return str(t.date())


def exchange(day,folder,expected=None):
    """Reparse both price files and both quantity checks from pinned raw bytes."""
    raw,meta = inputs(day,folder)
    if expected is not None and any(expected[k]!=meta[k] for k in meta):
        raise ValueError('Source differs from V7.7. '+token(day))
    frame = v.feed.parse(raw['primary'],day)
    cash = v.v76.cash_file(raw['daily'],day,ETFS)
    delivery = v.v76.delivery_file(raw['delivery'],day,ETFS)
    second = v.independent(raw,day,ETFS)
    approved = {}
    for s,isin in ETFS.items():
        a,previous = v.fw.checked(frame,s,isin)
        bar = [previous,*a.tolist()]
        if not math.isfinite(previous) or previous<=0:
            raise ValueError('Bad prior close.')
        row = {'Symbol':s,'NSE volume':int(a[4])}
        v.v76.corroborate([row],{s:bar},cash,delivery)
        if second[s]!=(bar,row['NSE checks']=='Confirmed'):
            raise ValueError('Exchange parsers disagree. '+s)
        if row['NSE checks']=='Confirmed':
            approved[s] = [*bar[:5],int(bar[5])]
    return approved,meta


def matches(value,actual):
    if not isinstance(value,(list,tuple)) or len(value)!=5:
        return False
    if not all(type(k) in (float,int) and math.isfinite(k) and k>0 for k in value):
        return False
    o,h,l,c,vol = value
    return (int(vol)==vol and l<=min(o,c) and h>=max(o,c) and
            all(abs(a-b)<=.005 for a,b in zip(value[:4],actual[:4])))


def recover(calendar,market,provider,stamps=None,revisions=None):
    """Use only adjacent quotes. No outputs before the right boundary exists."""
    if not calendar:
        return []
    expected = v.feed.dates_between(pd.Timestamp(calendar[0]),pd.Timestamp(calendar[-1]))
    if list(calendar)!=list(map(token,expected)):
        raise ValueError('Unexpected, missing or duplicate session.')
    stamps = stamps or {d:d for d in calendar}
    revisions = revisions or {}
    found = []
    for s in ETFS:
        if s not in provider:
            continue
        observed = provider[s]
        anchors = [i for i,d in enumerate(calendar) if d in observed]
        for left,right in zip(anchors,anchors[1:]):
            if right-left not in (2,3):
                continue
            span = calendar[left:right+1]
            if any(d not in stamps or s not in market.get(d,{}) for d in span):
                continue
            bars = [market[d][s] for d in span]
            if any(a[4]!=b[0] for a,b in zip(bars,bars[1:])):
                continue
            if not all(matches(observed[span[i]],bars[i][1:]) for i in (0,-1)):
                continue
            if any(not matches(q,market[d][s][1:]) for d in span
                   for q in revisions.get((s,d),[])):
                continue
            available = max(stamps[d] for d in span)
            for d in span[1:-1]:
                found.append(dict(symbol=s,date=d,bar=market[d][s][1:],
                    left=span[0],right=span[-1],available=available,late=True))
    return found


def challenge(market,provider):
    dates = list(map(token,DAYS))
    cases = []
    for s in ETFS:
        for width in (1,2):
            for i in range(1,len(dates)-width):
                hidden = dates[i:i+width]
                visible = {d:b for d,b in provider[s].items() if d not in hidden}
                recovered = recover(dates,market,{s:visible})
                got = {r['date']:r['bar'] for r in recovered if r['date'] in hidden}
                matched = [d for d in hidden if d in got and matches(provider[s].get(d),got[d])]
                cases.append(dict(symbol=s,hidden=hidden,recovered=len(got),matched=len(matched),
                    volume=sum(provider[s][d][4]==got[d][4] for d in matched),
                    passed=len(matched)==width))
    return cases


def reference(found):
    refs = {}
    for s in ETFS:
        info = read(ROOT/(s+'.json'))
        body = (ROOT/(s+'.html')).read_bytes()
        if info['url']!=MIRROR.format(s[:-3]) or info['sha256']!=sha256(body).hexdigest():
            raise ValueError('Changed external reference. '+s)
        table = mirror(body,s)
        refs[s] = info
        for item in found:
            if item['symbol']==s:
                item['mirror'] = item['bar']==table.get(item['date'])
    return refs


def coverage(history,found,market,provider):
    """Separate missing rows from dependencies on the preceding day's close."""
    fixed = {(r['symbol'],r['date']):r for r in found if r.get('mirror') is True}
    result = []
    for i,check in enumerate(history):
        d = check['day']
        prior = history[i-1]['day'] if i else None
        repaired,dependent = [],[]
        for row in check['rows']:
            s = row['Symbol']
            if (s not in ETFS or row['Status']!='Missing data' or row['NSE checks']!='Confirmed'
                or s not in market[d]):
                continue
            if (s,d) in fixed:
                repaired.append(s)
            elif ((s,prior) in fixed and fixed[s,prior]['right']==d
                  and matches(provider[s].get(d),market[d][s][1:])):
                dependent.append(s)
        result.append(dict(day=d,before=check['accepted'],recovered=len(repaired),prior=len(dependent),
                           after=check['accepted']+len(repaired)+len(dependent)))
    return result


def study():
    rules = plan()
    report = v.verified(v.REPORT)
    sample = v.verified(v.ROOT/'sample.json')
    if report['receipt']!=rules['v77'] or sample['receipt']!=report['sample']:
        raise ValueError('Different original inputs.')
    history = report['history']
    dates = [row['day'] for row in history]
    market = {r['day']:exchange(pd.Timestamp(r['day']),v.ROOT,r['sources'])[0] for r in history}
    provider = sample['provider']
    found = recover(dates,market,provider)
    references = reference(found)
    sessions = coverage(history,found,market,provider)
    test = read(ROOT/'sample.json')
    control,sources = {},{}
    for day in DAYS:
        control[token(day)],sources[token(day)] = exchange(day,ROOT)
    cases = challenge(control,test['provider'])
    return dict(prior=report['receipt'],challenge_sample=test['receipt'],stamp=test['stamp'],
                sources=sources,reference=references,found=found,sessions=sessions,cases=cases)


def forward():
    """Recompute from immutable V7.7 observations without a new worker or downloads."""
    rules = plan()
    report = v.verified(v.REPORT)
    if report['receipt']!=rules['v77']:
        raise ValueError('Different initial observation.')
    rows = v77_monitor.records()
    if not rows:
        return [],[]
    sample = v.verified(v.ROOT/'sample.json')
    if sample['receipt']!=report['sample']:
        raise ValueError('Unexpected starting quotes.')
    base = token(v.KNOWN)
    checks = {base:report['known']}
    stamps = {base:sample['stamp']}
    provider = {s:{base:sample['provider'][s][base]} for s in ETFS}
    versions = {}
    for doc in rows:
        day = doc['check']['day']
        checks[day] = doc['check']
        stamps[day] = doc['stamp']
        for s in ETFS:
            quotes = doc['provider'][s]
            if day in quotes:
                provider[s][day] = quotes[day]
            for d,q in quotes.items():
                if d!=day:
                    versions.setdefault((s,d),[]).append(q)
    dates = [base]+[token(t) for t in v.FORWARD if token(t)<=max(checks)]
    missing = [(s,d) for s in ETFS for d in dates[1:] if d in checks and d not in provider[s]]
    if not missing:
        return [],[]
    market = {}
    for d,c in checks.items():
        market[d] = exchange(pd.Timestamp(d),v.ROOT,c['sources'])[0]
    found = recover(dates,market,provider,stamps,versions)
    return missing,found


if __name__=='__main__':
    data = study()
    if sys.argv[1:]==['collect']:
        save(REPORT,**data)
    doc = read(REPORT)
    if data!={k:doc[k] for k in data}:
        raise ValueError('Offline replay failed.')
    print('Known gaps',data['found'])
    print('Sessions',sum(r['after']==12 for r in data['sessions']))
    print('Cases',sum(c['passed'] for c in data['cases']),'of',len(data['cases']))
    print('Price / volume matches',sum(c['matched'] for c in data['cases']),sum(c['volume'] for c in data['cases']))
    print('Forward',forward())
