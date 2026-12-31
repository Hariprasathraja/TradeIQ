"""V5.2 daily decision and execution path shared by the research and paper books."""
from dataclasses import replace,asdict
from hashlib import sha256
from pathlib import Path
from math import floor
import numpy as np
import pandas as pd

from desk.engine import Limits
from desk.model import WARMUP
from desk.v51 import Signals,initial,reserve,step,fingerprint
from risk.charges import Delivery

ETF='NIFTYBEES.NS'
CORE=.80


class FundCosts(Delivery):
    """Equity ETF delivery STT is sell-side only. Other delivery assumptions are shared."""
    def bill(self,gross,sell=False):
        bill=super().bill(gross,sell)
        bill['stt']=bill['stt']*.01 if sell else 0.
        return bill


class Market:
    def __init__(self,p,etf):
        self.p=p
        self.model=Signals(p)
        if etf.index.has_duplicates or etf.index.max()!=p.dates[-1]:
            raise ValueError('ETF and stocks have different last sessions or duplicates.')
        frame=etf.reindex(p.dates)[['Open','Close','Volume']].astype(float)
        if not np.isfinite(frame.values).all() or (frame[['Open','Close']]<=0).any().any() or (frame.Volume<0).any():
            raise ValueError('Invalid or missing ETF bars. No prices were filled in.')
        self.op,self.close,self.volume=[frame[c].to_numpy() for c in frame]
        self.ma=frame.Close.rolling(200).mean().to_numpy()
        self.data_id=sha256(p.data_id.encode()+frame.to_numpy().tobytes()).hexdigest()
        self.rules_id=sha256(fingerprint(p).encode()+Path(__file__).read_bytes()).hexdigest()


def fund(cash):
    return dict(cash=cash,units=0.,mode=None,fills=[])


def create(cfg=Limits(),multiple=1):
    if cfg.capital<50000:
        raise ValueError('V5.2 requires ₹50,000 to support the two paper allocations.')
    sat_cfg=replace(cfg,capital=round(cfg.capital*(1-CORE),8))
    return dict(limits=asdict(cfg),multiple=multiple,core=fund(cfg.capital-sat_cfg.capital),
                etf=fund(cfg.capital),sat=initial(sat_cfg),order=None,peak=cfg.capital,
                halted=False,curve=[],last=None,events=[],basket={},idle=cfg.capital)


def costs(s):
    stock=Limits(**s['limits']).costs(s['multiple'])
    return stock,FundCosts(**asdict(stock))


def regime(ratio,previous):
    if ratio<.97:
        return 'Reduced'
    if ratio>1.03:
        return 'Full'
    return previous or ('Full' if ratio>=1 else 'Reduced')


def review(m,i,s,allow_entry=True):
    """Use close i only. A change of mode queues one rebalance for the next open."""
    if not WARMUP<=i<len(m.close):
        raise ValueError('Not enough aligned history.')
    p=m.p
    price=float(m.close[i])
    state=s['core']
    mode='Halted' if s['halted'] else regime(price/m.ma[i],state['mode'])
    date=str(p.dates[i].date())
    if state['mode']!=mode:
        s['order']=dict(signal=date,mode=mode,weight={'Full':1.,'Reduced':.5,'Halted':0.}[mode])
    else:
        s['order']=None
    sat=s['sat']
    sat['pending']=[]
    if s['halted']:
        sat['halted']=True
    sat['exit_all']=sat['halted'] or p.regime(i)=='Risk off'
    if (allow_entry and mode=='Full' and not sat['halted'] and m.model.entry_day[i]):
        reserve(m.model,i,sat,costs(s)[0])
    return mode


def rebalance(f,op,weight,mode,cost,date):
    """The previous close fixes the weight. The opening print determines units."""
    value=f['cash']+f['units']*op
    target=floor(weight*value/op)
    if target>f['units']:
        qty=min(floor(target-f['units']),floor(f['cash']/(op+cost.cost(op))))
        side=1
    else:
        qty=f['units'] if not weight else floor(f['units']-target)
        side=-1
    if qty>0:
        fee=cost.cost(qty*op,side<0)
        f['cash']-=side*qty*op+fee
        f['units']+=side*qty
        f['fills'].append(dict(date=date,symbol=ETF,action='Buy' if side>0 else 'Sell',
                               qty=qty,price=op,costs=fee,reason=mode))
    f['mode']=mode
    if f['cash']<-.00001 or f['units']<0:
        raise ValueError('Fund allocation exceeds cash or available units.')


def process_day(m,i,s,final=False):
    p=m.p
    date=str(p.dates[i].date())
    prev=str(p.dates[i-1].date())
    if i<=0 or s['last'] and s['last']!=prev:
        raise ValueError('Use consecutive, unrepeated sessions.')
    if m.volume[i]<=0 or (p.dates[i]-p.dates[i-1]).days>5:
        raise ValueError('Unverified ETF session or calendar gap.')
    cfg=Limits(**s['limits'])
    stock,cost=costs(s)
    core,etf,sat=s['core'],s['etf'],s['sat']
    op,close=float(m.op[i]),float(m.close[i])
    order=s['order']
    if order and order['signal']!=prev:
        raise ValueError('Stale core reservation.')
    if etf['mode'] is None:
        rebalance(etf,op,1.,'Buy and hold',cost,date)
        for j,n in enumerate(p.names):
            px=float(p.o[i,j])
            q=floor(cfg.capital/len(p.names)/(px+stock.cost(px)))
            s['basket'][n]=q
            if q:
                s['idle']-=q*px+stock.cost(q*px)
    if s['halted']:
        sat['halted']=True
        rebalance(core,op,0.,'Halted',cost,date)
    elif order:
        rebalance(core,op,order['weight'],order['mode'],cost,date)
    s['order']=None
    step(m.model,i,sat,stock,final=final)
    if final:
        for f in [core,etf]:
            rebalance(f,close,0.,'Final liquidation',cost,date)
    core_value=core['cash']+core['units']*close
    passive=etf['cash']+etf['units']*close
    basket=s['idle']
    for j,n in enumerate(p.names):
        gross=s['basket'][n]*float(p.c[i,j])
        basket+=gross-(stock.cost(gross,True) if final and gross else 0.)
    sat_value=sat['curve'][-1]['equity']
    total=core_value+sat_value
    invested=total-core['cash']-sat['cash']
    s['peak']=max(s['peak'],total)
    dd=1-total/s['peak']
    if dd>=cfg.halt:
        s['halted']=True
        sat['halted']=True
        sat['exit_all']=True
    s['last']=date
    # A cash replacement using the exact same core fills isolates the stock P&L.
    s['curve'].append(dict(date=date,total=total,core_cash=core_value+sat['limits']['capital'],
                           passive=passive,basket=basket,exposure=invested/total,drawdown=dd))


def liquid_values(m,s):
    """Deduct hypothetical sale costs for the latest paper marks without creating fills."""
    point=s['curve'][-1].copy()
    stock,cost=costs(s)
    for key,fields in [('core',['total','core_cash']),('etf',['passive'])]:
        if s[key]['units']:
            fee=cost.cost(s[key]['units']*float(m.close[-1]),True)
            for field in fields:
                point[field]-=fee
    for j,n in enumerate(m.p.names):
        price=float(m.p.c[-1,j])
        if n in s['sat']['holdings']:
            point['total']-=stock.cost(price*s['sat']['holdings'][n]['qty'],True)
        if s['basket'][n]:
            point['basket']-=stock.cost(price*s['basket'][n],True)
    return point


def simulate(m,start,end,cfg=Limits(),multiple=1):
    if not WARMUP<start<end-1<len(m.close):
        raise ValueError('Invalid V5.2 test interval.')
    s=create(cfg,multiple)
    for i in range(start,end):
        final=i==end-1
        if not final:
            review(m,i-1,s)
        process_day(m,i,s,final)
    return s


def metrics(s):
    curve=s['curve']
    cap=s['limits']['capital']
    last=curve[-1]
    result={k:100*(last[k]/cap-1) for k in ['total','core_cash','passive','basket']}
    for k in ['total','passive','basket']:
        series=np.array([cap]+[r[k] for r in curve])
        result[k+'_dd']=100*float((1-series/np.maximum.accumulate(series)).max())
    fees=sum(f['costs'] for f in s['core']['fills']+s['sat']['fills'])
    result.update(ai_pp=result['total']-result['core_cash'],exposure=100*float(np.mean([r['exposure'] for r in curve])),
                  costs=fees,exits=sum(f['action']=='Sell' for f in s['sat']['fills']),halted=s['halted'],
                  core_trades=len(s['core']['fills']))
    return result
