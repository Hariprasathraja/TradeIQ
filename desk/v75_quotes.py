"""Read-only diagnostics for a blocked paper observation. No order or ledger calls."""
import numpy as np
import pandas as pd
from desk.v67_feed import DIR, dates_between, parse, digest, latest
from desk.v70_forward import checked, COLUMNS, historical_many, ist_now


def pending(state,now):
    dates = dates_between(pd.Timestamp(state['last']),latest(now))
    return dates[1] if len(dates)>1 and len(state['curve'])<252 else None


def compare(state,day,frame,provider):
    rows = []
    prior = pd.Timestamp(state['last'])
    for s,code in state['ids'].items():
        bar,prev = checked(frame,s,code)
        row = {'Symbol':s,'NSE volume':int(bar[4]),'Provider volume':None,
               'Volume difference':None,'Prices':'Unavailable','Status':'Missing data'}
        rows.append(row)
        f = provider.get(s)
        if f is None or f.index.has_duplicates or not f.index.is_monotonic_increasing or not {prior,day}<=set(f.index):
            continue
        values = f.loc[day,COLUMNS].to_numpy(float)
        previous = float(f.loc[prior,'Close'])
        if not np.isfinite([*values,previous]).all() or min(*values,previous)<=0 or values[4]!=int(values[4]):
            continue
        scale = bar[3]/values[3]
        ratio = prev/(scale*previous)
        ok = (np.isclose(prev,state['history'][s][-1][3],rtol=1e-6)
              and np.allclose(values[:4]*scale,bar[:4],rtol=1e-5,atol=.005)
              and (abs(ratio-1)<1e-5 or 1<ratio<=1.05))
        row['Provider volume'] = int(values[4])
        row['Volume difference'] = int(values[4]-bar[4])
        row['Prices'] = 'Consistent' if ok else 'Check quotes'
        row['Status'] = 'Price conflict' if not ok else 'Volume conflict' if values[4]!=bar[4] else 'Matched'
    return rows


def snapshot(state,day):
    path = DIR/f'BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'
    pin = path.with_suffix('.sha256')
    if not pin.exists() or not path.exists():
        raise ValueError('Waiting for the dashboard to receive the NSE file.')
    if digest(path)!=pin.read_text():
        raise ValueError('NSE archive has changed.')
    frame = parse(path.read_bytes(),day)
    data,_ = historical_many(list(state['ids']),'2y',now=ist_now())
    return dict(day=str(day.date()),observed=ist_now().isoformat(),prior=state['receipt'],
                nse=digest(path),rows=compare(state,day,frame,data))
