"""Daily forward simulation: no orders to brokers, no retrospective signal creation."""
from copy import deepcopy
from dataclasses import asdict
from datetime import date,timedelta
import math
import pandas as pd
from risk.manager import Settings,plan
from strategies.indicators import enrich
from strategies.signals import evaluate,exit_signal


def new_state(cfg,symbols,strategy,max_positions=3):
    return dict(config=dict(risk=asdict(cfg),symbols=list(symbols),strategy=strategy,max_positions=max_positions),
                cash=cfg.capital,positions={},pending={},trades=[],curve=[],last_date=None,last_bars={},scan=[],reviews={},events=[],peak=cfg.capital,equity=cfg.capital,halted=False)

def event(s,msg,day):
    s['events'].append({'date':str(day),'message':msg}); s['events']=s['events'][-300:]

def snapshot(row):
    return [float(row[k]) for k in ['Open','High','Low','Close','Volume']]

def prepare(state,frames,today,*,exclusive_end=None):
    today=pd.Timestamp(today).normalize(); symbols=state['config']['symbols']
    if set(frames)!=set(symbols): raise ValueError('Incomplete watchlist; cycle skipped.')
    end = today if exclusive_end is None else pd.Timestamp(exclusive_end)
    x={k:enrich(v.loc[v.index<end]) for k,v in frames.items()}
    if any(len(v)<60 for v in x.values()): raise ValueError('Insufficient completed candles.')
    ends={v.index[-1] for v in x.values()}
    if len(ends)!=1: raise ValueError('Watchlist has mismatched latest dates; no portfolio change.')
    latest=next(iter(ends))
    if (today-latest).days>5: raise ValueError('Latest candle too old; no portfolio change.')
    last=state['last_date']
    if last:
        anchor=pd.Timestamp(last)
        if latest<anchor: raise ValueError('Data moved backwards.')
        for k,v in x.items():
            if anchor not in v.index: raise ValueError('Missing previous processed bar; cannot safely recover.')
            if any(not math.isclose(a,b,rel_tol=1e-5,abs_tol=.01) for a,b in zip(snapshot(v.loc[anchor]),state['last_bars'][k])):
                raise ValueError(f'{k}: prior candle changed (revision or corporate action). Portfolio frozen; investigate or start a new named portfolio.')
        dates=list(x[symbols[0]].index[x[symbols[0]].index>anchor])
        if any(list(v.index[v.index>anchor])!=dates for v in x.values()): raise ValueError('Missing/misaligned daily candles; cycle skipped.')
    else: dates=[]
    return x,latest,dates

def scan_rows(x,latest,strategy):
    out=[]
    for symbol,v in x.items():
        r=v.loc[latest]; sig=evaluate(r,strategy)
        out.append(dict(symbol=symbol,as_of=str(latest.date()),close=float(r.Close),rsi=float(r.RSI) if math.isfinite(float(r.RSI)) else None,atr=float(r.ATR) if math.isfinite(float(r.ATR)) else None,**sig))
    return sorted(out,key=lambda r:(-r['score'],r['symbol']))

def advance(state,x,latest,dates,rows,reviews,today,require_review=False,allow_new=True):
    """Only new signals on latest observed day; fill on a session strictly after observation date."""
    s=deepcopy(state); today=pd.Timestamp(today).date(); cfg=Settings(**s['config']['risk']); strategy=s['config']['strategy']
    fee=cfg.fee_bps/10000; slip=cfg.slippage_bps/10000
    if s['last_date']==str(latest.date()): return s
    def close(sym,day,price,reason):
        p=s['positions'].pop(sym); fill=price*(1-slip); proceeds=fill*p['qty']*(1-fee); s['cash']+=proceeds
        s['trades'].append(dict(symbol=sym,entry_date=p['date'],exit_date=str(day.date()),qty=p['qty'],entry=p['entry'],exit=fill,reason=reason,pnl=proceeds-p['entry']*p['qty']-p['entry_fee']))
        event(s,f'{sym} paper exit: {reason}',day.date())
    for day in dates:
        # Execute existing exits before entries; deterministic symbol order.
        for sym,p in list(s['positions'].items()):
            r=x[sym].loc[day]
            if p.get('exit_next'): close(sym,day,float(r.Open),p['exit_next'])
            elif r.Open<=p['stop']: close(sym,day,float(r.Open),'gap stop')
            elif r.Open>=p['target']: close(sym,day,float(r.Open),'gap target')
        for sym,o in list(s['pending'].items()):
            if day.date()<=date.fromisoformat(o['observed']): continue
            del s['pending'][sym]
            if s['halted'] or (day.date()-date.fromisoformat(o['observed'])).days>7 or sym in s['positions'] or len(s['positions'])>=s['config']['max_positions']:
                event(s,f'{sym} pending entry expired or rejected',day.date()); continue
            r=x[sym].loc[day]; fill=float(r.Open)*(1+slip)
            # Skip large opening gaps rather than chase a stale setup.
            if abs(float(r.Open)-o['close'])>o['atr']:
                event(s,f'{sym} opening gap > signal ATR; entry rejected',day.date()); continue
            p=plan(s['cash'],fill,o['atr'],cfg)
            if not p: event(s,f'{sym} sizing rejected',day.date()); continue
            s['cash']-=p['entry']*p['qty']+p['entry_fee']; s['positions'][sym]=dict(p,date=str(day.date()))
            event(s,f'{sym} paper entry: {p["qty"]} shares',day.date())
        for sym,p in list(s['positions'].items()):
            r=x[sym].loc[day]
            if r.Low<=p['stop']: close(sym,day,p['stop'],'stop (priority if both touched)')
            elif r.High>=p['target']: close(sym,day,p['target'],'target')
        s['equity']=s['cash']+sum(p['qty']*float(x[sym].loc[day].Close) for sym,p in s['positions'].items())
        s['peak']=max(s['peak'],s['equity']); dd=1-s['equity']/s['peak']
        if dd>=cfg.max_drawdown:
            s['halted']=True; s['pending'].clear()
        for sym,p in s['positions'].items():
            if s['halted'] or exit_signal(x[sym].loc[day], strategy): p['exit_next']='drawdown halt' if s['halted'] else 'trend exit'
        s['curve'].append({'date':str(day.date()),'equity':s['equity'],'drawdown_pct':100*dd})
    # No fills during first scan, and no new signals for historical catch-up bars.
    if not allow_new:
        event(s,'Data behind expected weekday close. No new entries queued.',today)
    if not s['halted'] and allow_new:
        for r in rows:
            sym=r['symbol']
            if r['signal']!='LONG CANDIDATE' or sym in s['positions'] or sym in s['pending']: continue
            if len(s['positions'])+len(s['pending'])>=s['config']['max_positions']: break
            if require_review and not reviews.get(sym,{}).get('review'):
                event(s,f'{sym} rejected: valid AI review unavailable',today); continue
            s['pending'][sym]={'observed':str(today),'signal_date':str(latest.date()),'atr':r['atr'],'close':r['close']}
            event(s,f'{sym} queued for a future session (not a real order)',today)
    s['last_date']=str(latest.date()); s['last_bars']={sym:snapshot(v.loc[latest]) for sym,v in x.items()}; s['scan']=rows; s['reviews']=reviews
    if not s['curve']: s['curve'].append({'date':s['last_date'],'equity':s['equity'],'drawdown_pct':0.0})
    event(s,f'Processed completed bar {s["last_date"]}; {len(dates)} new bars since prior scan.',today)
    return s
