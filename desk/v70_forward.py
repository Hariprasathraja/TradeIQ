"""Independent V7.0 observation. No broker or access to either legacy account."""
import json
from copy import deepcopy
from types import SimpleNamespace
import numpy as np
import pandas as pd
from desk.v70_plan import DIR,ROOT,PLAN,digest,locked,exclusive,ist_now
from desk.v67_study import load,clean,INDEX,GOLD
from desk.v67_feed import FIELDS,archive,parse,checksum,dates_between,historical_many
from desk.v70 import Book,SETTINGS,CAPITAL,weights
from desk.v69 import factors
from data.market import COLUMNS
from desk.v59 import fee,capacity

START = '2026-12-24'
FIRST = '2026-12-28'
RAW = DIR/'raw-signal.csv.gz'
INITIAL = DIR/'forward-lock.json'
CHECKS = (21,63,126,252)
PARTS = {'V70':['Core','Stocks'],'GoldMix':['Index80','Gold20'],
         'ETF':['Index100'],'Matched':['Index70','Gold30'],'Price':['OldCore','OldStocks']}


def version():
    return checksum({p.name:digest(p) for p in [PLAN,RAW,ROOT/'desk/v70_forward.py',
        ROOT/'desk/v67_feed.py',ROOT/'data/market.py',ROOT/'desk/v70.py',ROOT/'desk/v69.py',
        ROOT/'desk/v59.py',ROOT/'desk/v56.py',ROOT/'risk/charges.py']})


def checked(frame,s,code):
    row = frame.loc[s[:-3]]
    if not isinstance(row,pd.Series) or row.ISIN!=code:
        raise ValueError('Unconfirmed listing for '+s)
    x = row[FIELDS].to_numpy(float)
    if (not np.isfinite(x).all() or min(x)<=0 or x[2]>min(x[0],x[3]) or
        x[1]<max(x[0],x[3]) or x[4]!=int(x[4])):
        raise ValueError('Invalid exchange bar for '+s)
    return x,float(row.PrvsClsgPric)


def signal():
    if digest(RAW)!=json.loads((DIR/'raw-signal-audit.json').read_text())['sha256']:
        raise ValueError('Initial observation inputs changed.')
    c = locked()['2024']
    codes = {INDEX:'INF204KB14I2',GOLD:'INF204KB17I5'}
    codes.update({c['aliases'].get(m['symbol'],m['symbol']):m['isin'] for m in c['members'] if m['basket']=='A'})
    data = load(RAW)
    if set(data)!=set(codes) or len(data)!=12:
        raise ValueError('Observation list changed.')
    sources = {}
    for token in ('17','18','21','22','24'):
        day = pd.Timestamp('2026-12-'+token)
        path = DIR.parent/'v67'/f'BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'
        frame = parse(path.read_bytes(),day)
        sources[str(day.date())] = digest(path)
        for s in codes if token=='24' else (INDEX,GOLD):
            bar,prev = checked(frame,s,codes[s])
            f = data[s]
            if token in ('18','21','22') and not np.isclose(f.loc[f.index<day].Close.iloc[-1],prev,rtol=1e-6):
                raise ValueError('Broken NSE close chain.')
            if token in ('18','21'):
                if day in f.index:
                    raise ValueError('Unexpected provider quote.')
                f.loc[day] = bar
                f.sort_index(inplace=True)
            elif not np.allclose(f.loc[day].values,bar,rtol=1e-6):
                raise ValueError('Exchange reference mismatch for '+s)
    ref = data[INDEX].loc[:START].tail(130).index
    dates = ref
    for s,f in data.items():
        data[s] = clean(f,START,ref)
        dates = dates.intersection(data[s].index)
    if len(dates)<127 or not dates[-20:].equals(ref[-20:]) or (dates.diff().days>7).any():
        raise ValueError('Incomplete signal history.')
    tickers = list(codes)[2:]
    x = np.column_stack([data[s].loc[dates[-127:]].Close for s in tickers])
    scores = factors(x,[None]*10)['Price']
    return codes,{s:f.loc[dates[-20:]].values.tolist() for s,f in data.items()},scores,sources


def book(symbols,budget,etf,bars,cash=None):
    def cols(v):
        return np.array([[0.,*v],[0.,*v]])
    close = cols([bars[s][-1][3] for s in symbols])
    m = SimpleNamespace(region='IN',price={'Close':close,'Open':close.copy()},
        med=cols([np.median([r[4] for r in bars[s][-20:]]) for s in symbols]))
    b = Book(m,SETTINGS[0],budget if cash is None else cash,0,1)
    b.etf = etf
    return b


def seal(x):
    x.pop('receipt',None)
    x['receipt'] = checksum(x)
    return x


def initialize(stamp):
    if stamp.tzinfo is None or str(stamp.date())!='2026-12-26':
        raise ValueError('Signal window closed. Do not backdate.')
    ids,history,scores,sources = signal()
    names = list(ids)[2:]
    target = weights(scores)
    specs = {'Core':([INDEX,GOLD],.8,[5/8,3/8]),'OldCore':([INDEX,GOLD],.7,[5/7,2/7]),
             'Stocks':(names,.2,target),'OldStocks':(names,.3,target)}
    for size in (100,80,70,30,20):
        s = INDEX if size>=70 else GOLD
        specs[('Index' if size>=70 else 'Gold')+str(size)] = ([s],size/100,[1.])
    books = {}
    for label,(symbols,size,w) in specs.items():
        etf = label not in ('Stocks','OldStocks')
        b = book(symbols,size*CAPITAL,etf,history)
        b.submit(1,np.array(w),False)
        if not b.pending.any():
            raise ValueError('No shares available for '+label)
        books[label] = dict(symbols=symbols,etf=etf,budget=b.cash,cash=b.cash,fees=0.,
            requested=b.pending.tolist(),pending=b.pending.tolist(),qty=b.q.tolist(),valid=True)
    return seal(dict(created=stamp.isoformat(),version=version(),ids=ids,last=START,
        protocol=dict(sessions=252,checkpoints=list(CHECKS),signal=START,first=FIRST,
            rule='Price-only 2024 A. Whole shares. Entry up to five sessions. Terminal liquidation. Mark daily after exit costs. Late sessions disqualify a clean timing assessment. No real funds.'),
        scores=dict(zip(names,scores.tolist())),history=history,sources=sources,books=books,
        curve=[],fills=[],observations=[],adjustments=[]))


def verify(x):
    if checksum({k:v for k,v in x.items() if k!='receipt'})!=x['receipt'] or x['version']!=version():
        raise ValueError('V7.0 forward evidence changed.')
    if len(x['curve'])>252 or x['last']!=(x['curve'][-1]['date'] if x['curve'] else START):
        raise ValueError('Inconsistent forward calendar.')


def step(state,day,bars,ratios,late):
    n = len(state['curve'])+1
    values = {}
    for label,x in state['books'].items():
        names = x['symbols']
        b = book(names,x['budget'],x['etf'],state['history'],x['cash'])
        b.q[:] = x['qty']
        b.pending[:] = x['pending']
        for j,s in enumerate(names):
            b.price[0,j],b.close[0,j] = bars[s][0],bars[s][3]
            if ratios[s]!=1:
                # Credit the fractional share equivalent of a small cash distribution.
                units = b.q[j]*ratios[s]
                b.q[j] = int(units)
                b.cash += float((units-b.q[j])*state['history'][s][-1][3]/ratios[s])
        if n<=5 or n>247:
            for j in np.argsort(b.pending,kind='stable'):
                room = capacity(b.med[0,j],b.limit)
                delta = int(b.pending[j]) if n<=5 else -max(0,int(b.q[j])-(252-n)*room)
                if delta:
                    before = b.fees
                    q = b.fill(0,j,delta,n>247)
                    if n<=5:
                        b.pending[j] -= q
                    if q:
                        state['fills'].append(dict(date=day,book=label,symbol=names[j],qty=int(q),
                            price=float(b.price[0,j] if n<=5 else b.close[0,j]),cost=b.fees-before,late=late))
        if n==5:
            x['expired'] = b.pending.tolist()
            b.pending[:] = 0
            if not b.q.any() or (x['etf'] and (min(b.q)==0 or b.cash>.1*x['budget'])):
                x['valid'] = False
        if n==252 and b.q.any():
            x['valid'] = False
        x.update(qty=b.q.tolist(),pending=b.pending.tolist(),cash=float(b.cash),fees=float(x['fees']+b.fees))
        cost = sum(fee(int(q),b.close[0,j],b.med[0,j],True,b.scale,'IN',b.etf) for j,q in enumerate(b.q))
        fits = all(q<=capacity(b.med[0,j],b.limit) for j,q in enumerate(b.q))
        values[label] = (float(b.cash+b.q@b.close[0]-cost),bool(fits and x['valid']))
    row = dict(date=day,late=late,values={})
    for key,parts in PARTS.items():
        net = sum(values[p][0] for p in parts)
        prior = state['curve'][-1]['values'][key] if n>1 else {}
        peak = max(prior.get('peak',CAPITAL),net)
        row['values'][key] = dict(net=net,ret=net/CAPITAL-1,peak=peak,dd=max(prior.get('dd',0.),1-net/peak),
            valid=prior.get('valid',True) and all(values[p][1] for p in parts))
    state['curve'].append(row)
    for s,v in bars.items():
        state['history'][s] = state['history'][s][-19:]+[v]
    state['last'] = day


def advance(old,data,stamp,reader=archive):
    verify(old)
    if stamp.tzinfo is None:
        raise ValueError('IST timestamp required.')
    stamp = stamp.tz_convert('Asia/Kolkata')
    end = stamp.normalize().tz_localize(None)
    if stamp.hour<17 or end.weekday()>4 or str(end.date())<FIRST:
        raise ValueError('Waiting for the next eligible close.')
    if str(end.date())==old['last'] or len(old['curve'])==252:
        return old
    dates = dates_between(pd.Timestamp(old['last']),end)
    if len(dates)<2 or len(dates)>32 or dates[-1]!=end or dates[0]!=pd.Timestamp(old['last']):
        raise ValueError('Incomplete or unexpected forward calendar.')
    state = deepcopy(old)
    sources = {}
    for i,day in enumerate(dates[1:253-len(old['curve'])],1):
        f,source = reader(day)
        token = str(day.date())
        sources[token] = source
        bars,ratios = {},{}
        for s,isin in state['ids'].items():
            a,prev = checked(f,s,isin)
            if not np.isclose(prev,state['history'][s][-1][3],rtol=1e-6):
                raise ValueError('Unverified corporate event for '+s)
            if s not in data or not {day,dates[i-1]}<=set(data[s].index):
                raise ValueError('Missing provider cross-check for '+s)
            if data[s].index.has_duplicates or not data[s].index.is_monotonic_increasing:
                raise ValueError('Ambiguous price history.')
            daily = data[s].loc[day,COLUMNS].to_numpy(float)
            prior = float(data[s].loc[dates[i-1],'Close'])
            if not np.isfinite(daily).all() or not np.isfinite(prior) or min(daily)<=0 or prior<=0:
                raise ValueError('Bad adjusted quote.')
            scale = a[3]/daily[3]
            if not np.allclose(daily[:4]*scale,a[:4],rtol=1e-5,atol=.005) or daily[4]!=a[4]:
                raise ValueError('Conflicting NSE and provider quotes for '+s)
            ratio = prev/(scale*prior)
            if abs(ratio-1)<1e-5:
                ratio = 1.
            elif not 1<ratio<=1.05:
                raise ValueError('Unverified adjustment for '+s)
            else:
                state['adjustments'].append(dict(date=token,symbol=s,ratio=ratio))
            bars[s],ratios[s] = a.tolist(),ratio
        step(state,token,bars,ratios,day!=end)
    state['observations'].append(dict(timestamp=stamp.isoformat(),prior=old['receipt'],sources=sources))
    return seal(state)


if __name__=='__main__':
    x = initialize(ist_now())
    verify(x)
    exclusive(INITIAL,x)
    print(x['created'],x['last'],x['books']['Stocks']['requested'],x['receipt'])
