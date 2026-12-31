"""Write-once inputs and offline replay for the V8.0 comparison."""
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from desk import v80 as engine
from desk.v79_study import BASE,ROOT as LAST,store,load,once,digest,ist_now
from desk.v53_study import MAIN,EXCHANGE,PLAN as V53

ROOT=LAST.parent/'v80'
PLAN,INVENTORY,REPORT,SEAL=[BASE/'reports'/('v80-'+s+'.json') for s in ('plan','inputs','results','receipt')]
CODE=['desk/v80.py','desk/v80_study.py','desk/v79.py','desk/v55.py','desk/v54.py',
      'desk/v53.py','desk/v52.py','risk/charges.py']
COLS=['Open','Close','Adj Close','Volume']


def protocol():
    past=load(V53)['protocol']
    for p in (MAIN,EXCHANGE):
        if digest(p)!=past['hashes'][p.name]:
            raise ValueError('V5.3 archive has changed.')
    return dict(code={s:digest(BASE/s) for s in CODE},legacy={p.name:digest(p) for p in (MAIN,EXCHANGE)},
        samples={s:list(x) for s,x in engine.PANELS.items()},cases={s:list(x) for s,x in engine.MODES.items()},
        correction=past['corrections'],books=list(engine.BOOKS),
        design='First test on these nine equity tickers in the documented study plans. Market dates and some defensive histories overlap. Separate reused Nifty replay. All complete years and all non-overlapping two-year resets in the stated ranges. Never select a winner after seeing results.',
        rule='85% equity and 15% gold. Below the 200-session average, 12% down from a 126-session high and below the 21-session lag, move to 40% equity, 40% gold and 20% short US Treasuries or INR cash. Restore core above 10-session average and 10-session lag. Require 21 sessions between recovery and defense unless down 22%. Compare 50/21 recovery. Quarterly 10-point drift and estimated fee check.',
        costs='Use V7.9 costs, local capital, previous close orders, whole adjusted units, 20-session median participation, sale proceeds first, five-session expiry, staggered sale over final five sessions, daily after-exit marks. No cash interest, borrowing, personal tax or FX.',
        data='Yahoo daily adjusted sample. Require 98% common positive-volume coverage during evaluation, 220 to 260 days per year and at most 12 calendar days between observations. No imputation. For reused NIFTYBEES and GOLDBEES only, use existing V5.3 exchange corrections.',
        pass_rule='Each full run and every reset must be profitable with strictly higher net returns and smaller maximum drawdown than buy and hold, passive 85/15 and passive 70/30 under each execution mode. Missing and invalid samples cannot pass. No automatic allocation changes.')


def frozen():
    if load(PLAN)['protocol']!=protocol():
        raise ValueError('V8.0 specification changed.')


def path(symbol):
    return ROOT/(symbol+'.csv')


def collect():
    import yfinance as yf
    frozen()
    if INVENTORY.exists():
        raise ValueError('Study input manifest already exists.')
    symbols={}
    for name,(region,first,last,tickers) in engine.PANELS.items():
        if name!=engine.ARCHIVE:
            for symbol in tickers:
                symbols[symbol]=first-2
    files={}
    for s,start in symbols.items():
        p=path(s)
        if not p.exists():
            f=yf.Ticker(s).history(start=str(start)+'-01-01',end='2026-01-01',
                                   auto_adjust=False,actions=True,timeout=24)
            if f.empty:
                raise ValueError('No data for '+s)
            if f.index.tz is not None:
                f.index=f.index.tz_localize(None)
            f.index.name='Date'
            once(p,f[COLS].to_csv().encode())
        frame=pd.read_csv(p)
        files[s]=dict(sha=digest(p),rows=len(frame),first=frame.Date.iloc[0],last=frame.Date.iloc[-1],
                      url='https://finance.yahoo.com/quote/'+s+'/history/')
        print(s,len(frame),frame.Date.iloc[0],frame.Date.iloc[-1],flush=True)
    store(INVENTORY,dict(plan=digest(PLAN),stamp=ist_now().isoformat(),files=files))


def verify():
    frozen()
    data=load(INVENTORY)
    expected={s for k,(_,_,_,names) in engine.PANELS.items() if k!=engine.ARCHIVE for s in names}
    if set(data['files'])!=expected or data['plan']!=digest(PLAN):
        raise ValueError('Unexpected input list.')
    for s,d in data['files'].items():
        if digest(path(s))!=d['sha']:
            raise ValueError('Changed input. '+s)


def legacy():
    archive=pd.read_csv(MAIN,parse_dates=['Date'])
    official=pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date'])
    panels={}
    for s,f in archive.groupby('Symbol'):
        f=f.set_index('Date').sort_index().loc['2014':'2025'].copy()
        for day in load(PLAN)['protocol']['correction']:
            t=pd.Timestamp(day)
            if t.year==2019 or f.at[t,'Volume']==0:
                columns=['Open','Close','Volume']
                f.loc[t,columns]=official.loc[(s[:-3],t),columns].values
        f['Adj Close']=f.Close
        panels[s]=f[COLS]
    return panels


def prepare(name):
    region,first,last,symbols=engine.PANELS[name]
    old=legacy() if name==engine.ARCHIVE else None
    dates=union=None
    history={}
    for s in symbols:
        f=old[s] if old is not None else pd.read_csv(path(s),index_col='Date',parse_dates=['Date'])
        if list(f.columns)!=COLS or f.index.has_duplicates or not f.index.is_monotonic_increasing:
            raise ValueError('Ambiguous dates for '+s)
        union=f.index if union is None else union.union(f.index)
        ready=f.index[(f.Volume>0)&f.notna().all(axis=1)]
        dates=ready if dates is None else dates.intersection(ready)
        history[s]=f
    dropped=union.difference(dates)
    missing=dropped[dropped.year>=first]
    if len(missing)>.02*sum(union.year>=first):
        raise ValueError('More than 2% missing or zero-volume sessions.')
    if sum(dates.year<first)<200:
        raise ValueError('Insufficient signal history.')
    dates=dates[dates.searchsorted(pd.Timestamp(first,1,1))-200:]
    result={}
    for s,f in history.items():
        a=f.loc[dates].copy()
        if (a['Adj Close'].pct_change().abs().max()>.30 or
            (a.Open/a.Close.shift()-1).abs().max()>.35):
            raise ValueError('Large unverified price jump in '+s)
        engine.Previous(a,region).bounds(first,last)
        result[s]=a
    return result,missing.strftime('%Y-%m-%d').tolist()


def compute():
    verify()
    panels={}
    for name,(region,first,last,_) in engine.PANELS.items():
        try:
            frames,dropped=prepare(name)
        except ValueError as exc:
            panels[name]=dict(error=str(exc),passed=False)
            continue
        panels[name]=dict(engine.evaluate(frames,region,first,last),excluded=dropped)
    return dict(panels=panels,passed=all(v['passed'] for v in panels.values()))


def receipt():
    return {p.name:digest(p) for p in (PLAN,INVENTORY,REPORT)}


def read():
    verify()
    if receipt()!=load(SEAL):
        raise ValueError('Different study receipt.')
    return load(REPORT)


def counts(panels,names,mode='Base',control=engine.HOLD):
    count=dict(total=0,valid=0,profit=0,ahead=0,safer=0,both=0,passed=0)
    for s in names:
        panel=panels[s]
        _,first,last,_=engine.PANELS[s]
        count['total']+=(last-first+1)//2
        if 'error' not in panel:
            for r in panel['scenarios'][mode]['windows'].values():
                for k,x in engine.verdict(r,control).items():
                    count[k]+=int(x)
    return count


def summary(data):
    for name,p in data['panels'].items():
        if 'error' in p:
            print(name,p)
        else:
            print(name,'omitted',len(p['excluded']),[(b,round(a['net']*100,2),round(a['dd']*100,2),a['trades'],a['valid']) for b,a in p['scenarios']['Base']['full'].items()])
    for sample in (engine.FRESH_IN,engine.FOREIGN,[engine.ARCHIVE]):
        print(sample[0],counts(data['panels'],sample))


if __name__=='__main__':
    action,=sys.argv[1:]
    if action=='lock':
        store(PLAN,dict(time=ist_now().isoformat(),protocol=protocol()))
        print(digest(PLAN))
    elif action=='collect':
        collect()
    elif action=='run':
        store(REPORT,compute())
        store(SEAL,receipt())
        summary(read())
    elif action=='verify':
        data=read()
        if data!=compute():
            raise ValueError('Study replay mismatch.')
        summary(data)
    else:
        raise ValueError('Use lock, collect, run or verify.')
