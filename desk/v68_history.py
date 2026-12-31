"""Independent historical diagnostics. Never add these panels to the eligibility gate."""
import csv
import io
import json
import sys
import zipfile
import numpy as np
import pandas as pd
from desk import v67_study as old, v66_plan as prior
from desk.v54_extension import bounds
from desk.v67_plan import ENDS
from desk.v67_feed import parse,FIELDS
from desk.v68_plan import DIR,ROOT,locked,SEAL,digest,exclusive
from desk.v68_study import cohorts,replay,INDEX,GOLD,read

REPORT = ROOT/'reports/v68-history.json'
RECEIPT = ROOT/'reports/v68-history-receipt.json'
COLS = ['Open','High','Low','Close','Volume']
RAW = ['OPEN','HIGH','LOW','CLOSE','TOTTRDQTY']


def archive(day):
    name = day.strftime('cm%d%b%Ybhav.csv')
    name = 'cm'+name[2:11].upper()+'bhav.csv'
    if day.year==2015:
        path = prior.DIR/'2015.zip'
        with zipfile.ZipFile(path) as z:
            a = pd.read_csv(z.open(name))
    else:
        path = next((d/(name+'.zip') for d in [DIR,old.DIR,DIR.parent/'v64']
                     if (d/(name+'.zip')).exists()),None)
        if path is None:
            raise ValueError('Missing evidence for '+name)
        a = pd.read_csv(path)
    if set(a.TIMESTAMP.str.strip().str.upper())!={day.strftime('%d-%b-%Y').upper()}:
        raise ValueError('Exchange date mismatch.')
    return a,path


def quote(symbol,isin,day,series='EQ'):
    # MCX-SX/LIST/2564/2015. Provider is already split-adjusted.
    if symbol=='BANKBARODA.NS' and isin=='INE028A01013' and day>=pd.Timestamp('2015-01-22'):
        isin = 'INE028A01039'
    a,path = archive(day)
    r = a[(a.SYMBOL==symbol[:-3]) & (a.SERIES==series)]
    if len(r)!=1 or r.iloc[0].ISIN!=isin:
        raise ValueError('Exchange identity mismatch for '+symbol)
    row = r.iloc[0]
    return row[RAW].to_numpy(float),float(row.PREVCLOSE),path


def anchored(f,isin,symbol,dates,log):
    # Only entire unadjusted bars, bracketed by two matching OHLCV anchors.
    frame = f.copy()
    previous = None
    changes = []
    for i,day in enumerate(dates):
        official,prev,path = quote(symbol,isin,day)
        original = f.loc[day,COLS].to_numpy(float)
        if previous is not None and not np.isclose(previous,prev,rtol=1e-8):
            raise ValueError('Broken unadjusted close chain.')
        previous = official[3]
        if not np.allclose(official,original,rtol=1e-6):
            if i in (0,len(dates)-1) or official[4]!=original[4]:
                raise ValueError('No matching volume or endpoint for '+symbol)
            changes.append(dict(symbol=symbol,day=str(day.date()),provider=original.tolist(),
                                exchange=official.tolist(),file=path.name))
            frame.loc[day,COLS] = official
    log.extend(changes)
    return frame


def policy(f,isin):
    last = None
    for day in pd.date_range('2026-09-23','2026-09-25'):
        path = DIR/f'BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'
        row = parse(path.read_bytes(),day).loc['POLICYBZR']
        if not isinstance(row,pd.Series) or row.ISIN!=isin:
            raise ValueError('POLICYBZR identity mismatch.')
        prev = float(row.PrvsClsgPric)
        if not np.isclose(f.Close.shift().loc[day],prev,rtol=1e-6) or (last is not None and last!=prev):
            raise ValueError('POLICYBZR previous close mismatch.')
        if not np.allclose(row[FIELDS].to_numpy(float),f.loc[day,COLS],rtol=1e-6):
            raise ValueError('POLICYBZR price mismatch.')
        last = float(row.ClsPric)


def diagnostic(data,members,end,n,source,changes):
    ids = {r['symbol']:r['isin'] for r in members}
    if len(ids)!=10:
        raise ValueError('Incomplete historical roster.')
    ref = data[INDEX].loc[:end].dropna().loc[lambda f:f.Volume>0].tail(int(np.ceil(n/.97))).index
    frames,events = {},[]
    dates = ref
    for s in [INDEX,GOLD,*ids]:
        f = data[s].dropna().loc[lambda f:f.Volume>0]
        f = f.loc[f.index.intersection(ref)]
        if len(f)<.98*len(ref) or f.index.has_duplicates or not f.index.is_monotonic_increasing:
            raise ValueError('Invalid coverage for '+s)
        dates = dates.intersection(f.index)
        frames[s] = f
    if len(dates)<max(n,.97*len(ref)) or dates[-1]!=pd.Timestamp(end) or (dates.diff().days>7).any():
        raise ValueError('Invalid common sessions.')
    for s,f in frames.items():
        f = f.loc[dates]
        if not np.isfinite(f.values).all() or f.values.min()<=0:
            raise ValueError('Invalid price or volume.')
        jumps = (f.Close.pct_change().abs()>.30)|((f.Open/f.Close.shift()-1).abs()>.40)
        for day in f.index[jumps]:
            if s=='POLICYBZR.NS' and str(day.date())=='2026-09-24':
                policy(f,ids[s])
            elif s in ids and source=='Adjusted history':
                a,prev,_ = quote(s,ids[s],day)
                if not np.allclose(f.loc[day,['Open','Close']].to_numpy(float)/f.Close.shift().loc[day],
                                   a[[0,3]]/prev,rtol=1e-6):
                    raise ValueError('Unconfirmed price change for '+s)
            else:
                raise ValueError('Unresolved price jump for '+s)
            events.append(dict(symbol=s,day=str(day.date()),move=float(f.Close.pct_change()[day])))
        frames[s] = bounds(f.iloc[-n:])[0]
    t = old.Trial(frames,INDEX,GOLD,list(ids))
    return dict(source=source,symbols=list(ids),events=events,changes=changes,
                **replay(t,str(dates[-1].year-(n-20)//252)))


def raw2013(members):
    ids = {r['symbol'][:-3]:r['isin'] for r in members}
    rows = {s:[] for s in [*ids,INDEX[:-3],GOLD[:-3]]}
    series = {}
    for year in range(2013,2016):
        with zipfile.ZipFile(prior.DIR/f'{year}.zip') as z:
            for name in sorted(z.namelist()):
                if not name.endswith('bhav.csv'):
                    continue
                day = pd.to_datetime(name[2:11],format='%d%b%Y')
                if not pd.Timestamp('2013-06-01')<=day<=pd.Timestamp('2015-10-30'):
                    continue
                with z.open(name) as stream:
                    reader = csv.DictReader(io.TextIOWrapper(stream,encoding='latin1'))
                    for r in reader:
                        s = r['SYMBOL']
                        if s not in rows or r['SERIES'] not in ('EQ','BE'):
                            continue
                        if r['TIMESTAMP'].strip().upper().zfill(11)!=day.strftime('%d-%b-%Y').upper():
                            raise ValueError('Wrong exchange date.')
                        if r['ISIN']!=ids.setdefault(s,r['ISIN']):
                            raise ValueError('Archive ISIN change for '+s)
                        if r['SERIES']=='BE':
                            series[s] = series.get(s,0)+1
                        rows[s].append([day,*[float(r[k]) for k in RAW]])
    return {s+'.NS':pd.DataFrame(v,columns=['Date',*COLS]).set_index('Date').sort_index()
            for s,v in rows.items()},series


def compute():
    read()
    panels,blocked = {},{}
    for k,d,m,end in cohorts():
        if k=='2024 A':
            panels[k] = diagnostic(d,m,end,524,'NSE-confirmed decline',[])
    for k,d,m in old.inputs():
        if k not in ('2013 A','2016 C','2016 F'):
            continue
        ids = {r['symbol']:r['isin'] for r in m}
        changes = []
        data = dict(d)
        if k!='2016 F':
            s,days = ('UNITECH.NS',['2015-06-02','2015-06-03','2015-06-04']) if k=='2013 A' else (
                'RELINFRA.NS',['2019-06-17','2019-06-18','2019-06-19','2019-06-20','2019-06-21'])
            data[s] = anchored(d[s],ids[s],s,pd.to_datetime(days),changes)
        else:
            day = pd.Timestamp(ENDS['2016'])
            s = 'JETAIRWAYS.NS'
            a,_,_ = quote(s,ids[s],day,'BZ')
            if not np.allclose(a,data[s].loc[day,COLS],rtol=1e-6):
                raise ValueError('Jet Airways terminal quote changed.')
        panels['Earlier '+k] = diagnostic(data,m,ENDS[k[:4]],1028,'Adjusted history',changes)
    c = locked()['2013']
    data,series = raw2013(c['members'])
    for l in 'AB':
        key = 'Archive 2013 '+l
        members = [m for m in c['members'] if m['basket']==l]
        try:
            panels[key] = diagnostic(data,members,c['end'],524,'Unadjusted prices',[])
        except ValueError as exc:
            blocked[key] = str(exc)
    return dict(panels=panels,blocked=blocked,series=series,eligible=False)


def receipt():
    paths = [SEAL,REPORT,ROOT/'desk/v68_history.py',ROOT/'desk/v67_feed.py',
             *sorted(DIR.glob('*.zip')),*[prior.DIR/f'{y}.zip' for y in range(2013,2016)],
             old.DIR/'cm25OCT2017bhav.csv.zip',*[DIR.parent/'v64'/f'cm{d}bhav.csv.zip'
             for d in ['06FEB2019','20JUN2019','17APR2017']],old.MANIFEST]
    return {str(p.relative_to(ROOT)):digest(p) for p in paths}


def verified():
    if receipt()!=json.loads(RECEIPT.read_text()):
        raise ValueError('Historical checks changed.')
    return json.loads(REPORT.read_text())


if __name__=='__main__':
    result = compute()
    print(list(result['panels']),result['series'],result['blocked'])
    old.save(result,REPORT,RECEIPT,receipt,verified,sys.argv[1])
