"""Read-only study of selective defense. No connection to trading or review workers."""
from math import ceil,floor
from pathlib import Path
import sys
import numpy as np
import pandas as pd

from desk import shock_plan as q, defense_study as d
from desk.shock_plan import p, CANDIDATE, digest, load, encode, once, RESULT
from desk.v55 import fill,bill
from desk.v80 import MODES
from desk.v81 import CHECKS


def source(manifest,token):
    ref = manifest['files'][token]
    if 'error' in ref:
        raise ValueError(token+' is unavailable')
    path = q.ROOT/ref['name']
    if path.name!=ref['name'] or digest(path)!=ref['sha']:
        raise RuntimeError('Unexpected source file')
    return path


def corrected(symbol,manifest,original):
    path = p.path(symbol)
    if digest(path)!=original['files'][symbol]['hash']:
        raise RuntimeError('Changed archive')
    frame = pd.read_csv(path,index_col='Date',parse_dates=['Date'])
    if symbol=='GOLDBEES.NS':
        days = ['2019-12-18','2019-12-19','2019-12-20','2019-12-23']
        ratio = 100
        src = pd.read_csv(p.history.archive.EXCHANGE)
        records = src.loc[src.Symbol=='GOLDBEES'].set_index('Date')
    elif symbol=='BSLNIFTY.NS':
        days,ratio = q.DATES,10
        records = {}
        for day in days:
            src = pd.read_csv(source(manifest,day))
            row = src.loc[(src.SYMBOL=='BSLNIFTY')&(src.SERIES=='EQ')]
            if len(row)!=1 or row.iloc[0].TIMESTAMP!=pd.Timestamp(day).strftime('%d-%b-%Y').upper():
                raise ValueError('Equity date or symbol mismatch')
            r = row.iloc[0]
            if records and r.PREVCLOSE!=list(records.values())[-1][1]:
                raise ValueError('Exchange continuity mismatch')
            records[day] = [r.OPEN,r.CLOSE,r.TOTTRDQTY]
        records = pd.DataFrame.from_dict(records,orient='index',columns=['Open','Close','Volume'])
    else:
        return frame
    for i,day in enumerate(days):
        ref = records.loc[day]
        row = frame.loc[day]
        scale = ratio if i in (1,2) else 1
        divisor = ratio if i==0 else 1
        if (not np.allclose([row.Open*scale,row.Close*scale,row['Adj Close']*scale],
                            [ref.Open/divisor,ref.Close/divisor,ref.Close/divisor],rtol=1e-6,atol=.00001)
            or row.Volume!=ref.Volume*scale*divisor):
            raise ValueError('Exchange cross-check failed '+symbol+' '+day)
        if scale>1:
            frame.loc[day,p.COLUMNS]=[ref.Open,ref.Close,ref.Close,ref.Volume]
    return frame


def align(data,region,first):
    a,b = data.values()
    union = a.index.union(b.index)
    common = a.index.intersection(b.index)
    for frame in data.values():
        if list(frame.columns)!=p.COLUMNS or frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
            raise ValueError('Ambiguous data')
        common = common.intersection(frame.index[np.isfinite(frame).all(axis=1)&(frame>0).all(axis=1)])
    omitted = union.difference(common)
    if (not len(common) or len(omitted)>.02*len(union) or common[0]<pd.Timestamp(first)
        or (common[0]-pd.Timestamp(first)).days>12 or common[-1]>=pd.Timestamp(p.STOP)
        or (pd.Timestamp(p.STOP)-common[-1]).days>13 or common.to_series().diff().max()>pd.Timedelta(days=12)
        or any((common.year==y).sum()<220 for y in range(pd.Timestamp(first).year+1,2026))):
        raise ValueError('Incomplete history')
    aligned = {}
    for s,frame in data.items():
        f = aligned[s] = frame.loc[common]
        c = f['Adj Close']
        if c.pct_change().abs().max()>.30 or (f.Open*c/f.Close/c.shift()-1).abs().max()>.40:
            raise ValueError('Unverified price jump for '+s)
        d.v80.Previous(f,region)
    return aligned,omitted.strftime('%Y-%m-%d').tolist()


def dynamic(panel,mode,flags,core=.70):
    """Use the prior close for orders, sell first and cap fills against trailing volume."""
    when,scale,limit = MODES[mode]
    start = d.WARM+1
    capital = panel.eq.capital
    region = panel.region
    held,pending = [0,0],[0,0]
    cash = peak = capital
    dd = fees = 0.
    expiry = -1
    valid = True
    defensive = count = 0
    out = {}
    for n in range(1,d.LENGTH+1):
        i = start+n-1
        t = i-1
        med,close = panel.median[t],panel.c[t]
        changed = flags[t]!=flags[t-1]
        defensive += int(flags[t])
        weights = (.40,.40) if flags[t] else (core,.15 if core==.85 else .30)
        if n>d.LENGTH-5:
            pending = [-ceil(v/(d.LENGTH-n+1)) for v in held]
        elif n==1 or changed or (n-1)%63==0:
            gross = cash+sum(v*x for v,x in zip(held,close))
            drift = max(abs(w-v*x/gross) for w,v,x in zip(weights,held,close))
            req = [floor(gross*w/x)-v for w,x,v in zip(weights,close,held)]
            cost = sum(bill(abs(v),close[j],med[j],v<0,scale,region,j) for j,v in enumerate(req))
            if n==1 or changed or (drift>=.10 and gross*drift*.02>2*cost):
                pending,expiry = req,n+4
                if n==1:
                    initial = req[:]
            else:
                pending = [0,0]
        elif n>expiry:
            pending = [0,0]
        px = panel.o[i] if when=='Open' else panel.c[i]
        for j in sorted(range(2),key=pending.__getitem__):
            if pending[j]:
                qty,fee,capped = fill(cash,held[j],pending[j],px[j],med[j],scale,region,j,limit)
                cash -= qty*px[j]+fee
                held[j] += qty
                pending[j] -= qty
                fees += fee
                count += int(qty!=0)
                if not capped and min(pending)>=0:
                    pending[j] = 0
        if cash<0 or min(held)<0:
            raise RuntimeError('Unfunded')
        if n==5:
            valid = held[0]>0 and all(v>0 for v,r in zip(held,initial) if r>0)
            if len(set(flags[start-1:start+4]))==1:
                valid &= all(v>=.90*r for v,r in zip(held,initial))
        mark = panel.c[i]
        nav = cash+sum(x*v for x,v in zip(mark,held))-sum(
            bill(v,mark[j],med[j],True,scale,region,j) for j,v in enumerate(held))
        peak = max(nav,peak)
        dd = max(dd,1-nav/peak)
        if n in CHECKS:
            out[str(n)] = dict(net=nav/capital-1,dd=dd,fees=fees,count=count,defensive=defensive,
                               valid=bool(valid and (n<d.LENGTH or not any(held))))
    return out


def study(data,region,offset=0):
    windows = d.blocks(data,region,offset)
    for w in windows:
        start = next(iter(data.values())).index.get_loc(pd.Timestamp(w['start']))
        panel = d.Block({s:f.iloc[start-d.WARM-1:start+d.LENGTH] for s,f in data.items()},region)
        flags = q.signals(pd.Series(panel.markets[0].close))
        for mode,cases in w['cases'].items():
            check = dynamic(panel,mode,panel.original,.85)
            model = dynamic(panel,mode,flags)
            for key,books in cases.items():
                for field,value in check[key].items():
                    if (field!='valid' or key=='252') and abs(books[d.ORIGINAL][field]-value)>1e-9:
                        raise RuntimeError('Control mismatch '+field)
                books[CANDIDATE] = model[key]
    return windows

def counts(periods,modes=d.BOTH):
    out = dict(total=len(periods),valid=0)
    names = (d.ORIGINAL,d.CANDIDATE,CANDIDATE,d.MATCH,d.MIX)
    for name in names:
        out[name] = dict(profit=0,ahead=0,safer=0,joint=0,strict=0,passed=0,fees=0.,fills=0,
                         returns=[],drawdowns=[])
    for p0 in periods:
        all_runs = [p0['cases'][mode] for mode in modes]
        ends = [run['252'] for run in all_runs]
        if not all(b['valid'] for x in ends for b in x.values()):
            continue
        out['valid'] += 1
        for name in names:
            z = out[name]
            z['profit'] += int(all(x[name]['net']>0 for x in ends))
            z['ahead'] += int(all(x[name]['net']>x[d.EQUITY]['net'] for x in ends))
            z['safer'] += int(all(x[name]['dd']<x[d.EQUITY]['dd'] for x in ends))
            z['joint'] += int(all(d.win(x,name,d.EQUITY) for x in ends))
            controls = [b for b in d.CONTROL if b!=name]
            z['strict'] += int(all(d.win(x,name,b) for b in controls for x in ends))
            z['passed'] += int(all(d.win(x,name,b) for b in controls for r in all_runs for x in r.values()))
            a = ends[0][name]
            z['fees'] += a['fees']
            z['fills'] += a['count']
            z['returns'].append(a['net'])
            z['drawdowns'].append(a['dd'])
    return out


def compute():
    q.check()
    manifest = load(q.MANIFEST)
    original = load(p.MANIFEST)
    if manifest['plan']!=digest(q.PLAN) or digest(p.MANIFEST)!=load(p.RESULT)['inputs']:
        raise RuntimeError('Plan or inputs changed')
    archive,missing = p.history.archive.prepare(d.v80.ARCHIVE)
    if missing:
        raise RuntimeError('Coverage changed')
    primary = study(archive,'IN')
    d.baseline_check(primary)
    report = dict(plan=digest(q.PLAN),manifest=digest(q.MANIFEST),code=digest(Path(__file__)),
                  primary=primary,offset=study(archive,'IN',126),development={},supplement={},additional={})
    for s,(region,gold) in p.PAIRS.items():
        table = report['supplement' if region=='IN' else 'development']
        try:
            if region=='IN':
                if 'error' in original['files'][s]:
                    raise ValueError('Original ticker unavailable')
                data,omitted = align({t:corrected(t,manifest,original) for t in (s,gold)},region,p.START)
            else:
                data,omitted = d.external(s,original)
        except ValueError as exc:
            table[s] = dict(error=str(exc))
            continue
        table[s] = dict(omitted=omitted,periods=study(data,region))
    for s in q.PAIRS:
        try:
            data,omitted = align({t:pd.read_csv(source(manifest,t),index_col='Date',parse_dates=['Date'])
                                  for t in (s,q.GOLD)},'US',q.START)
        except ValueError as exc:
            report['additional'][s] = dict(error=str(exc))
            continue
        report['additional'][s] = dict(omitted=omitted,periods=study(data,'US'))
    return report


def groups(data):
    for k in ('primary','offset'):
        yield k,data[k]
    for k in ('development','supplement','additional'):
        yield k,[r for info in data[k].values() for r in info.get('periods',[])]


def show(data):
    for k in ('development','supplement','additional'):
        print(k,[(s,x.get('error',len(x.get('periods',[])))) for s,x in data[k].items()])
    for label,periods in groups(data):
        x = counts(periods)
        print(label,x['valid'],x['total'])
        for name in (d.ORIGINAL,d.CANDIDATE,CANDIDATE,d.MIX,d.MATCH):
            r = x[name]
            if r['returns']:
                print(name,*[r[i] for i in ('profit','joint','strict','passed')],
                      *[round(v*100,2) for v in (np.mean(r['returns']),max(r['drawdowns']))])


if __name__=='__main__':
    report = compute()
    if sys.argv[1:]==['save']:
        once(RESULT,encode(report))
    elif sys.argv[1:]==['verify']:
        if report!=load(RESULT):
            raise RuntimeError('Changed analysis')
    else:
        raise SystemExit('Use save or verify')
    print(digest(RESULT))
    show(report)
