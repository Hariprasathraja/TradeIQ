"""Lock before download. Validate against the saved, hashed sample without re-fetching."""
import argparse
import hashlib
import json
from pathlib import Path
import pandas as pd
from config import ROOT, EXPANDED
from data.market import ist_now
from data.v4 import Market, index_snapshots, SECTORS
from intelligence.v4_study import study
from strategies.v4 import RULES

STORE = ROOT/'data/private'
PIT = STORE/'pit_nifty_500.csv'
REPORT = ROOT/'reports'
LOCK = REPORT/'v4-protocol.json'
RESULT = REPORT/'v4-validation.json'
SOURCES = ['strategies/v4.py','data/v4.py','risk/charges.py','backtesting/v4.py',
           'intelligence/v4_study.py','intelligence/v4_run.py']
YEARS = (2008,2018)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def protocol():
    return dict(sources={f:digest(ROOT/f) for f in SOURCES}, membership_sha256=digest(PIT),
                universe=SECTORS, candidates=RULES, years=YEARS, cash_inr=100000,
                source='Yahoo adjusted open & close, positive volume, common sessions, no symbol replacement',
                membership='Nifty 500 reconstruction, available-date join, at most 45 days stale',
                design='Two eight-year runs plus four disjoint 2-year resets per run. 2005-02-10 onward training.',
                costs='NSE delivery schedule, 5 bps impact/side, INR 15.34 DP, 2x rerun including passive',
                pass_rule='Positive and ahead every period under both costs, full drawdown <= passive, '
                          'Bonferroni one-sided 95% block bootstrap lower bound > 0, <=3% missing days. Both runs required.')


def save(path,obj):
    with path.open('x',encoding='utf8') as out:
        json.dump(obj,out,indent=2,allow_nan=False)


def check():
    frozen = json.loads(LOCK.read_text(encoding='utf8'))
    frozen.pop('locked_ist')
    if json.dumps(frozen,sort_keys=True) != json.dumps(protocol(),sort_keys=True):
        raise ValueError('Source or universe changed since lock. Use a new validation sample.')


def collect():
    import yfinance as yf
    check()
    todo = [s for s in SECTORS if not (STORE/f'v4-{s}.csv').exists()]
    if not todo:
        return
    raw = yf.download(todo,start='2005-02-10',end='2026-01-01', interval='1d',auto_adjust=True,
                      threads=min(4,len(todo)),progress=False,group_by='ticker',multi_level_index=True,timeout=30)
    for s in todo:
        if s not in raw.columns.get_level_values(0):
            continue
        df = raw[s][['Open','Close','Volume']].dropna(how='all')
        if not df.empty:
            df.index = df.index.tz_localize(None)
            df.to_csv(STORE/f'v4-{s}.csv',mode='x',index_label='Date')
            print(s,len(df),df.index.min().date(),df.index.max().date())


def validate():
    check()
    files = {s:STORE/f'v4-{s}.csv' for s in SECTORS}
    metadata = {s:digest(f) for s,f in files.items()}
    if RESULT.exists() and json.loads(RESULT.read_text(encoding='utf8'))['prices'] != metadata:
        raise ValueError('Price snapshot changed.')
    frames = {s:pd.read_csv(f,index_col='Date',parse_dates=True) for s,f in files.items()}
    snapshots = index_snapshots(PIT)
    runs = []
    for year in YEARS:
        end = pd.Timestamp(f'{year+8}-01-01')
        m = Market.fixed({s:f[f.index < end] for s,f in frames.items()}, snapshots=snapshots)
        runs.append(study(m,year))
    passed = [s for s in RULES if all(r['decisions'][s]['passed'] for r in runs)]
    data = dict(protocol=digest(LOCK),prices=metadata,runs=runs,passed=passed)
    if not RESULT.exists():
        save(RESULT,data)
    elif json.loads(RESULT.read_text(encoding='utf8')) != data:
        raise ValueError('Results differ from the saved report.')
    print('Verified',digest(RESULT),'passed',passed)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['lock','fetch','verify'])
    args = parser.parse_args()
    if args.action == 'lock':
        if set(EXPANDED).intersection(SECTORS) or list(STORE.glob('v4-*.csv')):
            raise ValueError('Sample already used.')
        index_snapshots(PIT)
        save(LOCK,dict(locked_ist=ist_now().isoformat(),**protocol()))
        print('Locked',digest(LOCK))
    elif args.action == 'fetch':
        collect()
    else:
        validate()
