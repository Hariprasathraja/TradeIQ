"""Independent archive diagnostic. Never replace the original test."""
import json
import sys
import pandas as pd
from desk import v74 as study, v73_extra as archive
from desk.v74_plan import ROOT, PIN, digest, prices, locked, funds, calendar
from desk.v67_study import INDEX, GOLD, save, load

OUT = ROOT/'reports/v74-extra.json'
SEAL = ROOT/'reports/v74-extra-receipt.json'
NAMES = {'2021 B':'DFMFOODS','2024 B':'UMANGDAIRY'}


def compute():
    base = study.read()['New']
    plans = locked()
    _,recent = funds()
    checks = {}
    for k,s in NAMES.items():
        y,b = k.split()
        p,d = calendar(recent,y)['First']
        ids = {r['symbol']:r['isin'] for r in plans[y]['members'] if r['basket']==b}
        data = load(prices(y))
        name = s+'.NS'
        if name in data or base[k]['issues'].get(name)!='No history':
            raise ValueError('Unexpected original data')
        f = archive.restore(s,ids[name],p,d)
        if s=='DFMFOODS':
            # INR 1 dividend, ex August 5, 2021. Exchange record date August 6.
            ex = pd.Timestamp('2021-08-05')
            prev = f.loc[f.index<ex,'Close'].iloc[-1]
            if prev!=352.35:
                raise ValueError('Unexpected pre-dividend quote')
            f.loc[f.index<ex,archive.COLS[:4]] *= 1-1/prev
        if f.index.max()!=p[-1]:
            raise ValueError('Unexpected signal cutoff')
        data.update({name:f,INDEX:recent[INDEX],GOLD:recent[GOLD]})
        x = study.window(data,list(ids),p,d)
        if name in x['selected']['Trend'] or x['dates']!=base[k]['dates']:
            raise ValueError('Signal-only history insufficient')
        for old,new in zip(base[k]['runs'],x['runs'],strict=True):
            if any(new['curves'].get(key)!=line for key,line in old['curves'].items()):
                raise ValueError('Earlier comparison changed')
        checks[k] = x
        print(k,ascii(x['issues'] or x['errors'] or x['selected']))
    return dict(windows=checks,eligible=False)


def receipt():
    paths = [PIN,OUT,ROOT/'desk/v74_extra.py',ROOT/'desk/v73_extra.py',
             ROOT/'desk/v71_history.py',archive.SEAL]
    for start,stop in [('2021-03-09','2021-09-20'),('2024-05-16','2024-11-26')]:
        paths.extend(archive.month(t) for t in pd.period_range(start,stop,freq='M'))
        paths.extend(archive.daily(pd.Timestamp(t)) for t in (start,stop))
    paths.append(archive.daily(pd.Timestamp('2024-05-18')))
    return {str(p.relative_to(ROOT)):digest(p) for p in paths}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('Archive replay changed')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    save(compute(),OUT,SEAL,receipt,read,sys.argv[1])
