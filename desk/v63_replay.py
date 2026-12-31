"""Supplement to the raw study. Reuse the V5.3 NSE unit corrections, never edit the feed."""
import json
import sys

import numpy as np
import pandas as pd
from desk import v63_study as raw
from desk.v53_study import EXCHANGE, PLAN as OLD
from desk.v63_study import (ROOT,PRICES,INDEX,GOLD,EARLY,COLUMNS,SETTINGS,Market,Adaptive,
                            evaluate,align,clean,exclusive,digest,ist_now,prior)
from desk.v63 import pair,hold,mixed,score

ADDENDUM,REPORT,SEAL = [ROOT/'reports'/f'v63-{k}.json' for k in ('addendum','replay','replay-receipt')]
FIX = ('2019-12-19','2019-12-20')


def protocol():
    raw.read_results()
    if json.loads(OLD.read_text())['protocol']['hashes'][EXCHANGE.name]!=digest(EXCHANGE):
        raise ValueError('NSE archive differs from the prior receipt.')
    if json.loads(raw.MANIFEST.read_text())['hashes']!=raw.hashes():
        raise ValueError('Research inputs changed.')
    return dict(code=digest(__file__),raw=digest(raw.SEAL),exchange=digest(EXCHANGE),
        dates=list(FIX),method='Only replace the two known unit errors in both funds with archived NSE OHLCV after verifying price and volume scaling. Same calendars, settings, lists, benchmarks, gates and code. Preserve unmodified study.',
        extra='Original pre-2016 ETF diagnostic failed for missing data. Separately use every common session from 2013-06-24 through 2016-03-31 with 253 warm-up days. Descriptive only. No interpolation or stock substitution.')


def corrected(data,official):
    output = dict(data)
    edits = []
    for s,multiple in ((INDEX,10),(GOLD,100)):
        output[s] = data[s].copy()
        for date in FIX:
            day = pd.Timestamp(date)
            row = official.loc[(s[:-3],day)]
            old = output[s].loc[day,COLUMNS].astype(float)
            expected = old.to_numpy()*np.array([multiple]*4+[1/multiple])
            if not np.allclose(expected,row[COLUMNS].to_numpy(float),rtol=1e-5,atol=1e-6):
                raise ValueError('Unverified split adjustment.')
            output[s].loc[day,COLUMNS] = row[COLUMNS].astype(float)
            edits.append(dict(symbol=s,date=date,source=row.url,old=float(old.Close),new=float(row.Close)))
    return output,edits


def short_etfs(data):
    from types import SimpleNamespace
    def fund(f):
        return SimpleNamespace(region='IN',dates=f.index.strftime('%Y-%m-%d').tolist(),
            price={k:f[[k]].to_numpy(float) for k in ('Open','Close')},
            med=f[['Volume']].rolling(20).median().shift().to_numpy())
    a,b = [clean(data[s].loc['2013-06-24':'2016-03-31'],'2016-03-31') for s in (INDEX,GOLD)]
    days = a.index.intersection(b.index)
    if len(days)<505 or len(days)<.97*max(len(a),len(b)):
        raise ValueError('Insufficient common dates.')
    eq,metal = [fund(clean(x.loc[days],'2016-03-31')) for x in (a,b)]
    market = pair(eq,metal)
    end = len(days)
    runs = []
    for setting in SETTINGS:
        options = {'Adaptive':[mixed(market,253,end,setting,1.)],
                   'ETF':[hold(eq,253,end,setting,1.)],
                   'GoldMix':[hold(eq,253,end,setting,.80),hold(metal,253,end,setting,.20)]}
        runs.append({k:score(v)[0] for k,v in options.items()})
    return dict(start=market.dates[253],end=market.dates[-1],sessions=end-253,runs=runs)


def compute():
    if protocol()!=json.loads(ADDENDUM.read_text())['protocol']:
        raise ValueError('Addendum changed.')
    df = pd.read_csv(PRICES,parse_dates=['Date']).set_index('Date')
    official = pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date'])
    data,edits = corrected({s:f[COLUMNS] for s,f in df.groupby('Symbol')},official)
    facts = json.loads(prior.FACTS.read_text())
    original = raw.read_results()
    result = {}
    for key,symbols in raw.universe().items():
        frames,meta = align(data,symbols,EARLY,5,3)
        if frames is None:
            raise ValueError(str(meta))
        gold = frames.pop(GOLD)
        m = Market(frames,'IN')
        trial = Adaptive(m,symbols,facts,gold)
        runs = [evaluate(trial,setting) for setting in SETTINGS]
        result[key+' earlier'] = dict(**meta,symbols=symbols,dates=m.dates[253:],runs=runs,
            passed=all(r['passed'] for r in runs),coverage=min(a['covered'] for a in trial.audit))
    for key in raw.TICKERS:
        result[key+' recent'] = original['panels'][key+' recent']
    return dict(panels=result,edits=edits,short=short_etfs(data),raw_failures=original['diagnostic']['failures'],
                passed=len(result)==4 and all(p['passed'] for p in result.values()))


def receipt():
    return {p.name:digest(p) for p in (ADDENDUM,REPORT,raw.SEAL)}


def read_results():
    if receipt()!=json.loads(SEAL.read_text()) or protocol()!=json.loads(ADDENDUM.read_text())['protocol']:
        raise ValueError('Replay evidence changed.')
    return json.loads(REPORT.read_text())


if __name__=='__main__':
    action = sys.argv[1]
    if action=='freeze':
        exclusive(ADDENDUM,dict(created=ist_now().isoformat(),protocol=protocol()))
    elif action=='run':
        result = compute()
        with REPORT.open('x',encoding='utf8') as f:
            json.dump(result,f,allow_nan=False)
        exclusive(SEAL,receipt())
    elif action=='verify':
        if compute()!=read_results():
            raise ValueError('Replay differs.')
        print('Verified corrected replay.')
    else:
        raise ValueError(action)
