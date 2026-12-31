"""Read-only 21-session comparison using the locked dashboard observations."""
from copy import deepcopy
from math import floor
from pathlib import Path
from statistics import median

import pandas as pd

from desk import shock_plan as shock, v81_monitor as source

e = source.e
NAME = shock.CANDIDATE
PLAN = source.BASE/'reports/shock-forward.json'
DAYS = source.DAYS[1:23]
WINDOW = 21


def spec():
    doc,pin = source.locked()
    return dict(original=pin,days=DAYS,rule=shock.RULE,
        code={p.name:source.digest(p) for p in (Path(__file__),Path(shock.__file__))},
        controls=list(e.BOOKS),capital=e.CAPITAL,assets=list(e.ASSETS),costs=list(e.MODES),
        execution=doc['execution'],scope='Research only. Use the same archived closes. Signal on Dec 30, earliest modeled entry Dec 31. Reset all books together. Mark after estimated exit costs at 21 sessions, before quarterly rebalancing or final liquidation.',
        criterion='Require timely records, valid fills, positive net return and strictly higher return and lower maximum drawdown than each control at both costs. No promotion or portfolio changes.')


def register():
    rows = source.read(replay=True)
    now = source.ist_now().tz_convert('Asia/Kolkata')
    if (str(now.date())!=DAYS[0] or now.hour>=15 or len(rows)!=1 or rows[0]['late']
            or PLAN.exists() or now<=pd.Timestamp(rows[0]['stamp'])):
        raise ValueError('Registration requires the pre-close window and one verified anchor.')
    record = dict(created=now.isoformat(),anchor=rows[0]['receipt'],spec=spec())
    source.once(PLAN,source.encode(record))
    return source.digest(PLAN)


def locked():
    from desk.shock_forward_lock import PIN
    doc = shock.load(PLAN)
    if source.digest(PLAN)!=PIN or doc['spec']!=spec():
        raise ValueError('Research plan or engine changed.')
    return doc


def step(history,previous,n,day,bars):
    if not 0<=n<=WINDOW or day!=DAYS[n]:
        raise ValueError('Unexpected comparison date.')
    # The frozen function validates bars, then runs controls with independent cash.
    values = e.step(history,previous,n,day,bars)
    all_rows = history+[bars]
    flags = shock.signals(pd.Series([r[0][4] for r in all_rows]))
    med = [median(r[j][5] for r in all_rows[-20:]) for j in range(2)]
    prices = [r[4] for r in bars]
    for mode in e.MODES:
        b = deepcopy(previous[mode][NAME]) if n else e.initial()
        scale = e.strategy.MODES[mode][1]
        b['fills'] = e.execute(b,n,bars,scale,day,len(set(flags[-6:-1]))==1) if n else []
        b['med'] = med
        b['weights'] = [.40,.40] if flags[-1] else [.70,.30]
        # The initial 21 sessions contain no 63-session drift or staged exit dates.
        if n==0 or flags[-1]!=flags[-2]:
            gross = b['cash']+sum(v*p for v,p in zip(b['held'],prices))
            b['pending'] = [floor(gross*w/p)-v for w,p,v in zip(b['weights'],prices,b['held'])]
            b.update(signal=day,expiry=n+4,action='Protect' if flags[-1] else 'Core')
            if n==0:
                b['initial'] = b['pending'][:]
        elif n>b['expiry']:
            b['pending'] = [0,0]
        values[mode][NAME] = b
    return values


def result(rows):
    if any(row['late'] for row in rows):
        return 'Late evidence'
    if rows and any(not b['valid'] for books in rows[-1]['values'].values() for b in books.values()):
        return 'Invalid fills'
    if len(rows)!=WINDOW+1:
        return 'Pending'
    for books in rows[-1]['values'].values():
        a = books[NAME]
        if a['net']<=0 or any(a['net']<=books[k]['net'] or a['dd']>=books[k]['dd'] for k in e.BOOKS):
            return 'Criteria missed'
    return 'Criteria met in one window only'


def compare(plan,history,observed):
    if not observed or observed[0]['receipt']!=plan['anchor']:
        raise ValueError('December 29 signal anchor changed.')
    if pd.Timestamp(observed[0]['stamp'])>=pd.Timestamp(plan['created']):
        raise ValueError('Invalid registration timestamp.')
    history = history+[observed[0]['bars']]
    rows = []
    for n,rec in enumerate(observed[1:WINDOW+2]):
        if pd.Timestamp(rec['stamp'])<=pd.Timestamp(plan['created']):
            raise ValueError('Observation predates comparison.')
        books = step(history,rows[-1]['values'] if rows else None,n,rec['day'],rec['bars'])
        rows.append(dict(day=rec['day'],reviewed=rec['stamp'],late=rec['late'],
                         source=rec['receipt'],values=books))
        history.append(rec['bars'])
    return dict(plan=plan,rows=rows,decision=result(rows))


def read():
    plan = locked()
    doc,pin = source.locked()
    observed = source.read()[:WINDOW+2]
    seen = []
    for n,r in enumerate(observed):
        bars,refs = source.source.fetch(source.DATES[n],source.DIR)
        if source.entry(doc,pin,seen,pd.Timestamp(r['stamp']),bars,refs)!=r:
            raise ValueError('Exchange evidence mismatch on '+r['day'])
        seen.append(r)
    return compare(plan,doc['warmup'],seen)
