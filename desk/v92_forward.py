"""Paired V9.2 trials. Read existing verified prices, never write to earlier trials."""
from hashlib import sha256
import json
from pathlib import Path
import threading

import numpy as np
import pandas as pd
from desk import v92_study as s, v92_funds as funds, v92_diagnostic as diagnostic

e, fw, parent = s.engine, s.fw, s.parent
trial, dates = fw.trial, fw.DATES
REG = s.REPORTS / 'v92-forward.json'
FOLDER = s.FOLDER / 'forward'
LOCK = threading.Lock()


def load():
    from desk.v92_pin import PLAN_PIN, RESULT_PIN, AXIS_PIN, FUNDS_PIN
    for path, digest in [(s.PLAN, PLAN_PIN), (s.RESULT, RESULT_PIN), (funds.MANIFEST, FUNDS_PIN),
                         (diagnostic.OUT, AXIS_PIN)]:
        if s.digest(path) != digest:
            raise ValueError('V9.2 study files changed.')
    return json.loads(s.RESULT.read_bytes()), json.loads(diagnostic.OUT.read_bytes())


def rules():
    s.locked()
    load()
    return dict(parent=parent.locked(), report=s.digest(s.RESULT), code=s.digest(Path(__file__)))


def register():
    now = s.ist_now()
    if str(now.date()) != dates[0] or now.hour < 17 or not parent.read():
        raise ValueError('Register after the verified baseline and before the next session.')
    doc = dict(stamp=now.isoformat(), dates=dates, files=rules(),
        method='Use the published V9.0 and V9.1 signals for the same verified close. First decision '
               'made after December 31 close. Only later sessions can contribute returns. '
               'No backdating. Separate monthly INR 100000 paper budgets and both fee scenarios. '
               'Consecutive months only. Include adaptive ETFs, equity hold, passive and monthly mixes. '
               'Earlier closed V9.0 comparisons become usable only at subsequent reviews. No promotion.')
    s.once(REG,s.encode(doc))
    print(s.digest(REG))


def locked():
    from desk.v92_pin import TRIAL_PIN
    doc = json.loads(REG.read_bytes())
    if s.digest(REG) != TRIAL_PIN or doc['files'] != rules() or doc['dates'] != dates:
        raise ValueError('V9.2 registration changed.')
    return TRIAL_PIN


def read(folder=FOLDER):
    prior = locked()
    sources = {x['day']:x for x in parent.read()}
    rows = []
    for p in sorted(folder.glob('month-*.json')):
        row = json.loads(p.read_bytes())
        day = row['day']
        source = sources.get(day)
        receipt = row.pop('receipt')
        stamp = pd.Timestamp(row['stamp']).tz_convert('Asia/Kolkata')
        eligible = bool(rows and dates.index(day) == dates.index(rows[-1]['day'])+1)
        if (not source or row['source'] != source['receipt'] or row['data'] != source['data']
                or stamp < pd.Timestamp(source['stamp']) or str(stamp.date()) != day or stamp.hour < 17
                or p.name != 'month-'+day+'.json' or (rows and day <= rows[-1]['day'])
                or row['prior'] != prior or bool(row['outcomes']) != eligible
                or bool(row['policy']) != (day != dates[-1]) or receipt != sha256(s.encode(row)).hexdigest()):
            raise ValueError('Invalid V9.2 month-end record.')
        row['receipt'] = prior = receipt
        rows.append(row)
    return rows


def gold_history(m, evidence):
    base = fw.f.market()
    series = pd.Series(base.gold, index=base.p.dates)
    refs = {d:h for r in evidence for d,h in r['source']['archives'].items()}
    current = m.p.dates[m.p.dates>=fw.DAYS[0]]
    if not current.equals(fw.DAYS[fw.DAYS<=m.p.dates[-1]]):
        raise ValueError('Missing trading session.')
    previous = base.gold[-1]
    for d in current:
        path = fw.archive_path(d)
        if s.digest(path) != refs.get(str(d.date())):
            raise ValueError('Unverified gold history.')
        bar = fw.f.feed.parse(path.read_bytes(), d).loc['GOLDBEES']
        if (bar.ISIN != 'INF204KB17I5' or min(bar.ClsPric,bar.TtlTradgVol) <= 0 or
                not np.isclose(bar.PrvsClsgPric,previous,atol=.005,rtol=0)):
            raise ValueError('Gold identity or prior close mismatch.')
        previous = series.loc[d] = float(bar.ClsPric)
    return series.reindex(m.p.dates).to_numpy()


def outcomes(m, day, rows, evidence, original, paired):
    if not rows or dates.index(day) != dates.index(rows[-1]['day'])+1:
        return {}, []
    last = rows[-1]
    start = int(m.p.dates.get_loc(last['day']))
    source = original[last['day']]
    # This helper reconstructs the complete monthly execution panel including
    # verified gold prices and trailing liquidity. Reconcile both controls.
    check = fw.outcomes(m, source, day, evidence)
    data = source['forecast']
    frame = pd.DataFrame(data['screen'])
    frame['idx'] = start
    signals = {start:(frame,{k:np.asarray(v) for k,v in data['pred'].items()},data['meta'])}
    plan = {start:last['policy']}
    output, samples = {}, []
    for level in (1,2):
        key = str(level)
        baseline = paired['outcomes'][key]
        if check[key] != original[day]['outcomes'][key] or check[key][s.old.ml.ENSEMBLE] != baseline['V9.0']:
            raise ValueError('V9.0 execution did not reproduce.')
        records = {}
        for method in (e.MODEL,e.ADAPTIVE,*e.CONTROLS):
            stats, ledger, _ = e.run(m, signals, plan, start+1, len(m.close)-1, method, level)
            records[method] = dict(stats,orders=ledger)
        for name in (e.HOLD,e.MIX):
            if records[name] != baseline[name]:
                raise ValueError('V9 benchmark mismatch.')
        for name in ('V9.0','V9.1'):
            records[name] = baseline[name]
        output[key] = records
        for pair in s.old.pairs(m,baseline['V9.0']['orders'],level):
            samples.append(dict(scale=level, **{k:pair[k] for k in ('opened','sold','edge','open_edge')}))
    return output,samples


def decision(m, paired, rows, evidence, original):
    day = paired['day']
    if (day != str(m.p.dates[-1].date()) or paired['data'] != m.data_id or
            paired['source'] != original[day]['receipt'] or evidence[-1]['day'] != day or
            original[day]['source'] != evidence[-1]['receipt']):
        raise ValueError('Month-end price records disagree.')
    # Decide before measuring this month's trades. Do not train on its outcomes.
    policy = None
    if day != dates[-1]:
        m.gold = gold_history(m, evidence)
        history = s.history() + [pair for row in rows for pair in row['pairs']]
        policy = e.target(m, len(m.close)-1, history)
    result, pairs = outcomes(m,day,rows,evidence,original,paired)
    return dict(day=day,data=m.data_id,source=paired['receipt'],policy=policy,outcomes=result,pairs=pairs)


def collect(allowed):
    if not allowed():
        return 'Paused with paper reviews.'
    now = s.ist_now()
    day = str(now.date())
    if day not in dates or now.hour < 17:
        return 'Waiting for a scheduled close.'
    sources = parent.read()
    if not sources or sources[-1]['day'] != day:
        return 'Waiting for the verified V9.1 record.'
    rows = read()
    if rows and rows[-1]['day'] == day:
        return 'Recorded '+day
    _,account = trial.stocks.source.storage().read(trial.stocks.source.KEY)
    m,_ = trial.stocks.verified(pd.Timestamp(day),account)
    result = decision(m,sources[-1],rows,trial.read(),{r['day']:r for r in fw.read()})
    stamp = s.ist_now()
    if str(stamp.date()) != day or stamp.hour < 17 or not allowed():
        return 'Review interrupted.'
    result.update(stamp=stamp.isoformat(),prior=rows[-1]['receipt'] if rows else locked())
    result['receipt'] = sha256(s.encode(result)).hexdigest()
    s.once(FOLDER / ('month-'+day+'.json'),s.encode(result))
    return 'Recorded '+day


class Watch(trial.StockWatch):
    def tick(self, cfg):
        with LOCK:
            return collect(lambda: trial.v70_monitor.enabled() and not self.done.is_set())


if __name__ == '__main__':
    register()
