"""Post-audit corrections and corporate-action diagnostics. Never alter the raw report."""
import json
import sys
import zipfile
import numpy as np
import pandas as pd
from desk import v65_events as mergers,v66_plan as previous,v66_study as short
from desk.v67_study import (ROOT,DIR,INDEX,GOLD,EXCHANGE,SETTINGS,SEAL,read,save,load,
    corrected,inputs,align,replay,funds,digest)
from desk.v66 import evaluate
from desk.v54_extension import bounds

OUT = ROOT/'reports/v67-history.json'
RECEIPT = ROOT/'reports/v67-history-receipt.json'
EXTRA = DIR/'successors.csv.gz'


def mindtree(bank):
    rows = {}
    for p in sorted(mergers.FILES.glob('cm*2022bhav.csv.zip')):
        day = pd.to_datetime(p.name[2:11],format='%d%b%Y')
        if not pd.Timestamp('2022-06-01')<=day<=pd.Timestamp('2022-11-23'):
            continue
        a = pd.read_csv(p)
        if set(a.TIMESTAMP.str.strip().str.upper())!={day.strftime('%d-%b-%Y').upper()}:
            raise ValueError('Wrong Mindtree session.')
        if day==pd.Timestamp('2022-11-23'):
            if ((a.SYMBOL=='MINDTREE')&(a.SERIES=='EQ')).any():
                raise ValueError('Legacy quote still present.')
            bridge = mergers.quote(a,'LTI','INE214T01019')
        else:
            rows[day] = mergers.quote(a,'MINDTREE','INE018I01017')
            if day==pd.Timestamp('2022-11-22'):
                prior = mergers.quote(a,'LTI','INE214T01019')
    before = pd.DataFrame.from_dict(rows,orient='index',columns=previous.COLUMNS).sort_index()
    before = mergers.back_adjust(before,{'2022-07-05':27})
    after = bank.loc['2022-11-23':].copy()
    if (before.index[-1]!=pd.Timestamp('2022-11-22') or after.index[0]!=pd.Timestamp('2022-11-23')
        or not np.isclose(after.Close.iloc[0]/bank.loc['2022-11-22','Close'],bridge[3]/prior[3],rtol=1e-5)):
        raise ValueError('Successor price mismatch.')
    after[mergers.PRICES] *= .73*bridge[3]/after.Close.iloc[0]
    after['Volume'] /= .73
    return pd.concat([before,after])


def validate_jump(f,symbol,day):
    name = 'cm'+day.strftime('%d%b%Y').upper()+'bhav.csv'
    if day.year==2015:
        p = previous.DIR/'2015.zip'
        with zipfile.ZipFile(p) as z:
            a = pd.read_csv(z.open(name))
    else:
        p = next((d/(name+'.zip') for d in [DIR,mergers.FILES,DIR.parent/'v64']
                  if (d/(name+'.zip')).exists()),None)
        if p is None:
            raise ValueError('No archive for '+name)
        a = pd.read_csv(p)
    r = a[(a.SYMBOL==symbol[:-3]) & (a.SERIES=='EQ')]
    if len(r)!=1 or r.iloc[0].TIMESTAMP.strip().upper()!=day.strftime('%d-%b-%Y').upper():
        raise ValueError('Wrong quote.')
    row = r.iloc[0]
    prev = f.Close.shift().loc[day]
    if not np.allclose(f.loc[day,['Open','Close']].to_numpy(float)/prev,
                       np.array([row.OPEN,row.CLOSE])/row.PREVCLOSE,rtol=1e-6,atol=1e-8):
        raise ValueError('Exchange return mismatch for '+symbol)
    return dict(symbol=symbol,date=str(day.date()),file=p.name,source=digest(p))


def restore(data,members,end,approved):
    from desk.v64 import Trial
    ref = data[INDEX].loc[:end].dropna().loc[lambda x:x.Volume>0].tail(int(np.ceil(1028/.97))).index
    names = [r['symbol'] for r in members]
    log,frames = [],{}
    def quality(f,s):
        if (f.empty or len(f)<.98*len(ref) or f.index[-1]!=pd.Timestamp(end)
            or not f.index.is_monotonic_increasing or f.index.has_duplicates
            or (f.index.diff().days>7).any() or not np.isfinite(f.values).all() or f.values.min()<=0):
            raise ValueError('Invalid coverage for '+s)
        jumps = (f.Close.pct_change().abs()>.30)|((f.Open/f.Close.shift()-1).abs()>.40)
        for day in f.index[jumps]:
            if s not in approved:
                raise ValueError('Unresolved change for '+s)
            event = validate_jump(f,s,day)
            if event not in log:
                log.append(event)
        return bounds(f)[0]
    dates = ref
    for s in [INDEX,GOLD,*names]:
        f = data[s].dropna().loc[lambda x:x.Volume>0]
        frames[s] = quality(f.loc[f.index.intersection(ref)],s)
        dates = dates.intersection(frames[s].index)
    if len(dates)<max(1028,len(ref)*.97):
        raise ValueError('Insufficient common dates.')
    ref = dates[-1028:]
    t = Trial({s:quality(f.loc[ref],s) for s,f in frames.items()},INDEX,GOLD,names)
    return dict(symbols=names,events=log,**replay(t,20))


def compute():
    read()
    mergers.verified()
    extra = load(EXTRA)
    raw,bank,_,_ = mergers.archives()
    legacy = mergers.back_adjust(raw,mergers.DIVIDENDS)
    newer = load(previous.CYCLES['2021'][2])
    fixed,edits = corrected(newer,pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date']))
    changes = pd.read_csv(previous.audit.NAMES,encoding='latin1')
    pairs = set(zip(changes['OLD SYMBOL'],changes['NEW SYMBOL']))
    if not {('LTI','LTIM'),('LTIM','LTM'),('MCDOWELL-N','UNITDSPR')}.issubset(pairs):
        raise ValueError('Ticker change missing.')
    resolved,diagnostics,errors,shorter = {},{},{},{}
    accepted = {'2013 A':['BANKBARODA.NS','UNITECH.NS'],'2013 D':[],
        '2016 D':['IDEA.NS','IBULHSGFIN.NS'],'2016 E':['BANKBARODA.NS'],
        '2019 A':['ZEEL.NS'],'2019 E':['YESBANK.NS']}
    for key,d,m in inputs():
        y = key[:4]
        data = dict(d)
        if y=='2019':
            data.update({s:fixed[s] for s in (INDEX,GOLD)})
            t,p = align(data,m,y)
            if t:
                p.update(replay(t,20))
            resolved[key] = p
        if key in accepted:
            if key=='2013 D':
                old = pd.read_csv(previous.DIR/'cm28JUN2013bhav.csv')
                r = old[(old.SYMBOL=='MCDOWELL-N')&(old.ISIN=='INE854D01016')].iloc[0]
                q = extra['UNITDSPR.NS']
                if not np.isclose(q.loc['2013-06-28','Open']/q.loc['2013-06-28','Close'],r.OPEN/r.CLOSE,rtol=1e-5):
                    raise ValueError('United Spirits reference mismatch.')
                data['MCDOWELL-N.NS'] = q
            if key in ('2016 E','2019 A'):
                data['HDFC.NS'] = mergers.successor(legacy,d['HDFCBANK.NS'],bank) if y=='2019' else legacy
            try:
                from desk.v67_plan import ENDS
                diagnostics[key] = restore(data,m,ENDS[y],accepted[key])
            except ValueError as e:
                errors[key] = str(e)
        if key in ('2022 B','2022 C'):
            # Isolate the original two-year horizon. Later demergers remain blocked.
            small = load(previous.stocks('2022'))
            for s,n in previous.check()['2022']['aliases'].items():
                if s not in small and n in small:
                    small[s] = small[n]
            small.update({s:newer[s] for s in (INDEX,GOLD)})
            if key=='2022 B':
                small['MINDTREE.NS'] = mindtree(extra['LTM.NS'])
            else:
                small['HDFC.NS'] = mergers.successor(legacy,small['HDFCBANK.NS'],bank)
            t,p = short.align(small,m,previous.DATES['2022'][1])
            if not t:
                raise ValueError(str(p))
            shorter[key] = dict(symbols=t.symbols,runs=[evaluate(t,s,20) for s in SETTINGS],
                                dates=t.m.dates[20:])
    return dict(corrected=resolved,edits=edits,diagnostics=diagnostics,excluded=errors,shorter=shorter)


def receipt():
    return {p.name:digest(p) for p in (OUT,SEAL,EXTRA,mergers.RECEIPT,ROOT/'desk/v67_history.py')}


def verified():
    if receipt()!=json.loads(RECEIPT.read_text()):
        raise ValueError('Historical evidence changed.')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    result = compute()
    print('Reconstructed',list(result['diagnostics']),result['excluded'],list(result['shorter']))
    save(result,OUT,RECEIPT,receipt,verified,sys.argv[1])
