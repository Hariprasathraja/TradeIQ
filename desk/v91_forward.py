"""A dashboard-only shadow of V9.0. Never update V9.0 forecasts or paper positions."""
from hashlib import sha256
import json
from pathlib import Path
import threading

import numpy as np
import pandas as pd

from desk import v91_study as study

sig, fw = study.sig, study.fw
trial, dates = fw.trial, fw.DATES
REG = study.DIRECTORY / 'v91-forward.json'
FOLDER = fw.src.DIR.parent / 'v91' / 'forward'
LOCK = threading.Lock()


def load():
    from desk.v91_pin import REPORT_PIN, PLAN_PIN, DATA_PIN
    study.check()
    data = json.loads(study.REPORT.read_bytes())
    if (study.digest(study.REPORT) != REPORT_PIN or data['plan'] != PLAN_PIN
            or data['data_check'] != DATA_PIN):
        raise ValueError('V9.1 study receipts changed.')
    return data


def rules():
    from desk.v91_pin import REPORT_PIN
    load()
    return dict(parent=fw.locked(), study=REPORT_PIN, rules=study.digest(Path(__file__)))


def register():
    now = fw.src.ist_now()
    if str(now.date()) >= dates[0] or fw.read():
        raise ValueError('Registration must precede the first V9.0 forecast.')
    doc = dict(stamp=now.isoformat(), dates=dates, pins=rules(),
        method='Apply the fixed V9.1 rules to the V9.0 forecast on the same verified close. '
               'No orders or late forecasts. Only consecutive frozen observations count. '
               'Independent INR 100000 monthly accounts, liquidation included, normal and '
               'double costs. Compare both versions, NIFTYBEES and passive 85/10/5. '
               'Record matched forecast errors separately. No automatic promotion.')
    fw.once(REG, trial.encode(doc))
    print(study.digest(REG))


def locked():
    from desk.v91_pin import TRIAL_PIN
    doc = json.loads(REG.read_bytes())
    if study.digest(REG) != TRIAL_PIN or doc['dates'] != dates or doc['pins'] != rules():
        raise ValueError('V9.1 registration changed.')
    return TRIAL_PIN


def selection(source, previous, samples):
    frozen = source['forecast']
    if source['day'] == dates[-1]:
        if frozen is not None:
            raise ValueError('Unexpected final forecast.')
        return None, None
    frame = pd.DataFrame(frozen['screen'])
    if len(frame) < 16 or set(frame.day) != {source['day']}:
        raise ValueError('No verified source screen.')
    vectors = {k: np.asarray(v) for k, v in frozen['pred'].items()}
    _, state = sig.make_signal((frame, vectors, frozen['meta']), previous, samples)
    new = dict(screen=frozen['screen'], pred={sig.ENSEMBLE: state['decision']}, meta=frozen['meta'])
    return state, new


def read(folder=FOLDER):
    prior = locked()
    sources = {r['day']: r for r in fw.read()}
    records = []
    for path in sorted(folder.glob('month-*.json')):
        row = json.loads(path.read_bytes())
        receipt = row.pop('receipt')
        day = row['day']
        source = sources.get(day)
        stamp = pd.Timestamp(row['stamp']).tz_convert('Asia/Kolkata')
        eligible = bool(records and sig.adjacent(records[-1]['day'], day))
        if (not source or row['source'] != source['receipt'] or row['data'] != source['data']
                or stamp < pd.Timestamp(source['stamp']) or stamp.hour < 17 or str(stamp.date()) != day
                or path.name != 'month-' + day + '.json' or (records and day <= records[-1]['day'])
                or row['prior'] != prior or bool(row['outcomes']) != eligible
                or receipt != sha256(trial.encode(row)).hexdigest()):
            raise ValueError('Unverified V9.1 receipt.')
        row['receipt'] = prior = receipt
        records.append(row)
    return records


def decision(m, source, rows, evidence, seed):
    """Compute a prospective snapshot without any I/O to the paper ledgers."""
    day = source['day']
    if (str(m.p.dates[-1].date()) != day or source['data'] != m.data_id or
            evidence[-1]['day'] != day or source['source'] != evidence[-1]['receipt']):
        raise ValueError('V9.0 and the latest stock evidence disagree.')
    prior = rows[-1] if rows else None
    previous = prior['state'] if prior else seed['previous']
    samples = seed['samples'] + [r['sample'] for r in rows if r['sample']]
    state, forecast = selection(source, previous, samples)
    results = fw.outcomes(m, prior, day, evidence)
    if results:
        for scenario, accounts in results.items():
            original = source['outcomes'][scenario]
            if any(accounts[k] != original[k] for k in (fw.book.PASSIVE, fw.book.MIX)):
                raise ValueError('V9.0 benchmark mismatch.')
            accounts[sig.COMBINED] = accounts.pop(sig.ENSEMBLE)
            accounts[sig.BASE] = original[sig.ENSEMBLE]
    # The first partial history update trains future forecasts only. It is
    # never counted as prospective performance or prospective accuracy.
    sample = sig.observe(m, previous, day)
    return dict(day=day, source=source['receipt'], data=m.data_id, forecast=forecast,
                state=state, sample=sample, outcomes=results)


def collect(allowed):
    if not allowed():
        return 'Paused with dashboard reviews.'
    now = fw.src.ist_now()
    day = str(now.date())
    if day not in dates or now.hour < 17:
        return 'Waiting for a scheduled close.'
    sources = fw.read()
    if not sources or sources[-1]['day'] != day:
        return 'Waiting for the verified V9.0 month-end record.'
    rows = read()
    if rows and rows[-1]['day'] == day:
        return 'Recorded ' + day
    _, account = trial.stocks.source.storage().read(trial.stocks.source.KEY)
    m, _ = trial.stocks.verified(pd.Timestamp(day), account)
    row = decision(m, sources[-1], rows, trial.read(), load()['seed'])
    stamp = fw.src.ist_now()
    if str(stamp.date()) != day or stamp.hour < 17 or not allowed():
        return 'Review interrupted.'
    row.update(stamp=stamp.isoformat(), prior=rows[-1]['receipt'] if rows else locked())
    row['receipt'] = sha256(trial.encode(row)).hexdigest()
    fw.once(FOLDER / ('month-' + day + '.json'), trial.encode(row))
    return 'Recorded ' + day


class Watch(trial.StockWatch):
    def tick(self, cfg):
        with LOCK:
            return collect(lambda: trial.v70_monitor.enabled() and not self.done.is_set())


if __name__ == '__main__':
    register()
