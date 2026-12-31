"""Fixed-length historical replays for the year-end paper review. No ledger access."""
from pathlib import Path
import pandas as pd

from desk import v80_study as archive, v81_monitor as trial
from desk.v77_sources import once

e = trial.e
FILE = archive.BASE/'reports'/'year-end-history.json'


def inputs():
    archive.frozen()
    frames, dropped = archive.prepare(archive.engine.ARCHIVE)
    if dropped or tuple(frames)!=e.ASSETS:
        raise ValueError('Historical coverage changed.')
    dates = frames[e.ASSETS[0]].index
    main = pd.read_csv(archive.MAIN,parse_dates=['Date']).set_index(['Symbol','Date'])
    official = pd.read_csv(archive.EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date'])
    data = []
    for symbol,f in frames.items():
        raw = main.loc[symbol].loc[dates].copy()
        for day in archive.load(archive.PLAN)['protocol']['correction']:
            t = pd.Timestamp(day)
            if t.year==2019 or raw.at[t,'Volume']==0:
                raw.loc[t,:] = official.loc[(symbol[:-3],t),raw.columns].values
        if not raw[['Open','Close','Volume']].equals(f[['Open','Close','Volume']]):
            raise ValueError('Archive alignment failed.')
        raw.insert(0,'Prior',raw.Close.shift())
        data.append(raw.to_numpy(float).tolist())
    return dates.strftime('%Y-%m-%d').tolist(),list(map(list,zip(*data)))


def stats(rows,n):
    result = {}
    for mode,books in rows[n]['values'].items():
        a = books[e.BOOKS[0]]
        b = books[e.strategy.HOLD]
        result[mode] = dict(profit=a['net']>0,ahead=a['net']>b['net'],safer=a['dd']<b['dd'],
                            valid=all(x['valid'] for x in books.values()),
                            books={name:{k:book[k] for k in ('net','dd','fees','count','valid')}
                                   for name,book in books.items()})
    return dict(session=n,day=rows[n]['day'],decision=e.decision(rows,n),costs=result)


def replay():
    doc,pin = trial.locked()
    warm = len(doc['warmup'])
    dates,bars = inputs()
    periods = []
    # Anchor the most recent complete run at the end of the sealed archive.
    # Training history and signal days may overlap, scored sessions never do.
    for start in reversed(range(len(dates)-e.END,warm+1,-e.END)):
        history = bars[start-1-warm:start-1]
        rows = []
        for n in range(e.END+1):
            i = start-1+n
            values = e.step(history,rows[-1]['values'] if rows else None,n,dates[i],bars[i])
            rows.append(dict(day=dates[i],late=False,values=values))
            history.append(bars[i])
        tests = [stats(rows,n) for n in e.CHECKS]
        periods.append(dict(start=dates[start],end=dates[start+e.END-1],signal=dates[start-1],
                            passed=all(r['decision']=='Criteria met' for r in tests),checks=tests))
    return dict(plan=pin,archive=archive.digest(archive.PLAN),engine=archive.digest(Path(__file__)),
                warmup=warm,periods=periods)


if __name__=='__main__':
    report = replay()
    once(FILE,trial.encode(report))
    print('Report',archive.digest(FILE))
    for p in report['periods']:
        print(p['start'],p['end'],[r['decision'] for r in p['checks']])
    for mode in e.MODES:
        cases = [p['checks'][-1]['costs'][mode] for p in report['periods']]
        print(mode,{k:sum(x[k] for x in cases) for k in ('valid','profit','ahead','safer')},
              'joint',sum(x['profit'] and x['ahead'] and x['safer'] and x['valid'] for x in cases))
