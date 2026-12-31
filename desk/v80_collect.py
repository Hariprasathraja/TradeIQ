"""Preserve missing Yahoo panels in the original denominator, including a zero-row response."""
from desk.v80_study import engine, path, frozen, digest, store, once, COLS, PLAN, INVENTORY, ist_now
from pathlib import Path
import pandas as pd


def collect():
    import yfinance as yf
    frozen()
    if INVENTORY.exists():
        raise ValueError('Inventory already exists.')
    files={}
    for key,(_,first,_,symbols) in engine.PANELS.items():
        if key==engine.ARCHIVE:
            continue
        for s in symbols:
            if s in files:
                continue
            p=path(s)
            if not p.exists():
                df=yf.Ticker(s).history(start=str(first-2)+'-01-01',end='2026-01-01',
                                        auto_adjust=False,actions=True,timeout=24)
                if df.empty:
                    raise ValueError('Unavailable data for '+s)
                if df.index.tz is not None:
                    df.index=df.index.tz_localize(None)
                df.index.name='Date'
                once(p,df[COLS].to_csv().encode())
            f=pd.read_csv(p)
            files[s]=dict(sha=digest(p),rows=len(f),first=None if f.empty else f.Date.iloc[0],
                last=None if f.empty else f.Date.iloc[-1],url='https://finance.yahoo.com/quote/'+s+'/history/')
            print(s,len(f),flush=True)
    store(INVENTORY,dict(plan=digest(PLAN),stamp=ist_now().isoformat(),files=files,
                        collector=digest(Path(__file__))))
    
if __name__=='__main__':
    collect()
