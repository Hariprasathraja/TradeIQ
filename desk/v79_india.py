"""Descriptive replay with pre-existing V5.3 NSE corrections. Never edits the primary study."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from desk import v79_study as study
from desk.v53_study import EXCHANGE,PLAN as PRIOR

PLAN,OUT,SEAL = [study.BASE/'reports'/('v79-india-'+k+'.json') for k in ('plan','results','receipt')]
FIX = ('2019-12-19','2019-12-20','2024-11-01','2025-03-18','2025-12-19')


def protocol():
    study.read()
    old = study.load(PRIOR)['protocol']
    if (study.digest(EXCHANGE)!=old['hashes'][EXCHANGE.name] or list(FIX)!=old['corrections']):
        raise ValueError('Archive differs from V5.3.')
    return dict(study=study.digest(study.SEAL),code=study.digest(Path(__file__)),
        source=study.digest(EXCHANGE),dates=list(FIX),
        method='2016-25 descriptive only. Use exactly 200 preceding sessions. Correct two tenfold unit errors and three zero-volume dates from the existing NSE archive. Keep all evaluation dates and settings unchanged.')


def corrected():
    frame = pd.read_csv(study.path('Nifty recent'),index_col='Date',parse_dates=['Date'])
    f = frame.iloc[frame.index.searchsorted(pd.Timestamp('2016-01-01'))-200:].copy()
    official = pd.read_csv(EXCHANGE)
    official = official[official.Symbol=='NIFTYBEES'].set_index('Date',verify_integrity=True)
    if list(f.index[f.Volume==0].strftime('%Y-%m-%d'))!=list(FIX[2:]) or not f.Close.equals(f['Adj Close']):
        raise ValueError('Unexpected adjustment or missing data.')
    edits = []
    cols = ['Open','Close','Volume']
    for day in FIX:
        row = official.loc[day]
        old = f.loc[day,cols].to_numpy(float)
        new = row[cols].to_numpy(float)
        if day in FIX[:2]:
            if not np.allclose(old*[10,10,.1],new,rtol=.00001):
                raise ValueError('Unexpected split units.')
        elif old[2]!=0 or old[0]!=old[1] or new[2]<=0:
            raise ValueError('Unexpected volume correction.')
        f.loc[day,cols] = new
        f.loc[day,'Adj Close'] = new[1]
        edits.append(dict(date=day,old=old.tolist(),nse=new.tolist(),source=row.url))
    if f.Close.pct_change().abs().max()>.25:
        raise ValueError('Unresolved price jump.')
    return f,edits


def compute():
    if study.load(PLAN)['protocol']!=protocol():
        raise ValueError('Different India replay plan.')
    frame,edits = corrected()
    return dict(edits=edits,replay=study.e.evaluate(frame,'IN',2016,2025))


def read():
    if (study.load(PLAN)['protocol']!=protocol() or
        study.load(SEAL)!=[study.digest(p) for p in (PLAN,OUT)]):
        raise ValueError('India evidence changed.')
    return study.load(OUT)


if __name__=='__main__':
    action, = sys.argv[1:]
    if action=='lock':
        study.store(PLAN,dict(time=study.ist_now().isoformat(),protocol=protocol()))
    elif action=='run':
        study.store(OUT,compute())
        study.store(SEAL,[study.digest(p) for p in (PLAN,OUT)])
    elif action=='verify':
        if read()!=compute():
            raise ValueError('Replay failed.')
    else:
        raise ValueError('Unknown action.')
    if action!='lock':
        study.summary(dict(panels={'India':read()['replay']}))
