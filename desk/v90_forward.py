"""Dashboard-only V9 forward checks. Frozen month-end forecasts, separate monthly paper budgets."""
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json,threading
import numpy as np
import pandas as pd
from desk import stock_trial as trial, v90_study as study, v90_source as src
from desk.v77_sources import once
from desk.stock_plans import archive_path

f,ml,book=study.f,study.ml,study.book
REG=src.ROOT/'reports/v90-forward.json'
FOLDER=src.DIR/'forward'
LOCK=threading.Lock()
DAYS=f.feed.dates_between(pd.Timestamp('2026-12-31'),pd.Timestamp('2027-06-30'))
DATES=pd.Series(DAYS,index=DAYS).groupby(DAYS.to_period('M')).last().dt.strftime('%Y-%m-%d').tolist()


def rules():
    study.check()
    trial.locked()
    return {str(p.relative_to(src.ROOT)):src.digest(p) for p in
            [study.PLAN,study.REPORT,trial.REGISTRATION,Path(__file__)]}


def register():
    now=src.ist_now()
    if str(now.date())!=src.ASOF or trial.read()[-1]['day']!=src.ASOF:
        raise ValueError('Wrong registration window')
    doc=dict(stamp=now.isoformat(),dates=DATES,files=rules(),baseline=src.ASOF,
             mode='Research only. Each month-end forecast is frozen before any subsequent fills. Evaluate on next verified month end in separate INR 100000 monthly accounts, including entry and liquidation costs. Missed forecasts skipped. No promotion.')
    once(REG,trial.encode(doc))
    print(src.digest(REG))


def locked():
    from desk.v90_pin import PIN
    doc=json.loads(REG.read_bytes())
    if src.digest(REG)!=PIN or doc['files']!=rules() or DATES!=doc['dates']:
        raise ValueError('V9 registration changed.')
    return PIN


def read(folder=FOLDER):
    prior=locked()
    rows=[]
    evidence={r['day']:r['receipt'] for r in trial.read()}
    for path in sorted(folder.glob('month-*.json')):
        row=json.loads(path.read_bytes())
        receipt=row.pop('receipt')
        day=row['day']
        stamp=pd.Timestamp(row['stamp']).tz_convert('Asia/Kolkata')
        if (day not in DATES or path.name!='month-'+day+'.json' or row['prior']!=prior
            or receipt!=sha256(trial.encode(row)).hexdigest() or str(stamp.date())!=day or stamp.hour<17
            or row['source']!=evidence.get(day) or (rows and day<=rows[-1]['day'])):
            raise ValueError('Invalid V9 month-end receipt.')
        row['receipt']=prior=receipt
        rows.append(row)
    return rows


def extra_filings(day):
    folder=FOLDER/day
    def fetch_new(n):
        code=n[:-3]
        for suffix in ('-old.json','-bridge.json'):
            once(folder/(code+suffix),(src.RAW/(code+suffix)).read_bytes())
        rows=[]
        for rec in src.index(n,folder):
            if rec['end']<='2026-09-30' or rec['published'][:10]>=day:
                continue
            # Historical cash market reports are immutable. Use the final trading day.
            try:
                end=pd.Timestamp(rec['end'])
                last=DAYS[DAYS<=end][-1]
                if (end-last).days>5:
                    continue
                close=f.prices.exchange(last)
                body=src.fetch(rec['url'],src.xml_path(rec))
                r=f.facts.parse(rec,body,close['quotes'][n])
                rows.append(dict(r,sha=src.digest(src.xml_path(rec)),price_day=close['day']))
            except (ValueError,KeyError,OSError):
                continue
        return rows
    if day==DATES[0]:
        return []
    with ThreadPoolExecutor(max_workers=2) as pool:
        return [r for group in pool.map(fetch_new,src.SYMBOLS) for r in group]


def forecast(m,day):
    new=extra_filings(day)
    history=f.history(json.loads(f.facts.FACTS.read_bytes())['accepted']+new)
    dates=m.p.dates
    points=np.r_[np.flatnonzero(dates.month[1:]!=dates.month[:-1]),len(dates)-1]
    screens={int(i):f.screen(m,history,int(i)) for i in points if dates[i]>=pd.Timestamp('2021-05-01')}
    baseline=f.market()
    missing=baseline.p.dates[1:][baseline.gaps]
    m.gaps=dates[1:].isin(missing)
    if not dates[dates>=DAYS[0]].equals(DAYS[DAYS<=dates[-1]]):
        raise ValueError('Missing session in V9 live history.')
    import sys
    present=str(ml.LIBS) in sys.path
    try:
        results,_=ml.walk(m,screens)
    finally:
        if not present and str(ml.LIBS) in sys.path:
            sys.path.remove(str(ml.LIBS))
    frame,pred,meta=results[len(dates)-1]
    if len(frame)<16:
        raise ValueError('Insufficient V9 filing coverage.')
    return dict(screen=frame.to_dict('records'),pred={k:v.tolist() for k,v in pred.items()},
                meta=meta,filings=new)


def outcomes(m,prior,day,source_rows):
    if not prior or DATES.index(day)-DATES.index(prior['day'])!=1:
        return {}
    dates=m.p.dates
    start=int(dates.get_loc(prior['day']))
    if not dates[start:].equals(DAYS[(DAYS>=pd.Timestamp(prior['day']))&(DAYS<=pd.Timestamp(day))]):
        raise ValueError('Missing verified stock session.')
    refs={d:h for r in source_rows for d,h in r['source']['archives'].items()}
    prices=[]
    for date in dates[start:]:
        path=archive_path(date)
        if src.digest(path)!=refs.get(str(date.date())):
            raise ValueError('Unverified gold session.')
        row=f.feed.parse(path.read_bytes(),date).loc['GOLDBEES']
        if row.ISIN!='INF204KB17I5' or min(row.OpnPric,row.ClsPric,row.TtlTradgVol)<=0:
            raise ValueError('Invalid gold session.')
        prices.append([row.OpnPric,row.ClsPric,row.TtlTradgVol])
    m.gold_open,m.gold,m.gold_liq=[np.r_[np.zeros(start),x] for x in np.array(prices).T]
    # Require genuine trailing liquidity for the initial gold order.
    gold_hist=[]
    history=pd.read_csv(f.prices.GOLD,parse_dates=['Date'],index_col='Date')
    for date in dates[start-19:start]:
        if str(date.date())<=src.ASOF:
            if date in history.index:
                gold_hist.append(float(history.loc[date,'Volume']))
                continue
            if date!=pd.Timestamp('2026-12-18'):
                raise ValueError('No verified gold volume.')
            path=f.RECOVERY
        else:
            path=archive_path(date)
            if src.digest(path)!=refs.get(str(date.date())):
                raise ValueError('Gold history receipt changed.')
        bar=f.feed.parse(path.read_bytes(),date).loc['GOLDBEES']
        if bar.ISIN!='INF204KB17I5' or bar.TtlTradgVol<=0:
            raise ValueError('Invalid prior gold volume.')
        gold_hist.append(bar.TtlTradgVol)
    m.gold_liq[start-19:start]=gold_hist
    m.gold_liq=pd.Series(m.gold_liq).rolling(20).median().to_numpy()
    m.liq=pd.Series(m.volume).rolling(20).median().to_numpy()
    m.gaps=np.zeros(len(dates)-1,dtype=bool)
    frozen=prior['forecast']
    screen=pd.DataFrame(frozen['screen'])
    if set(screen.day)!={prior['day']} or any(m.p.names[j]!=n for j,n in zip(screen.j,screen.name)):
        raise ValueError('Frozen signal mismatch.')
    screen['idx']=start
    signals={start:(screen,{k:np.array(v) for k,v in frozen['pred'].items()},frozen['meta'])}
    output={}
    for scale in [1,2]:
        records={}
        for method in (ml.ENSEMBLE,book.PASSIVE,book.MIX):
            result,ledger,_=book.simulate(m,signals,start+1,len(dates)-1,method,scale)
            records[method]=dict(result,orders=ledger)
        output[str(scale)]=records
    return output


def collect(allowed):
    if not allowed():
        return 'Paused with paper reviews.'
    now=src.ist_now()
    day=str(now.date())
    if day not in DATES or now.hour<17:
        return 'Waiting for a month-end close.'
    rows=read()
    prior=rows[-1] if rows else None
    if prior and day==prior['day']:
        return 'Recorded '+day
    sources=trial.read()
    if sources[-1]['day']!=day:
        return 'Waiting for the verified stock close.'
    _,account=trial.stocks.source.storage().read(trial.stocks.source.KEY)
    m,_=trial.stocks.verified(pd.Timestamp(day),account)
    if sources[-1]['data']!=m.data_id:
        raise ValueError('Unverified prices.')
    performance=outcomes(m,prior,day,sources)
    selection=forecast(m,day) if day!=DATES[-1] else None
    stamp=src.ist_now()
    if str(stamp.date())!=day or not allowed():
        return 'Review interrupted.'
    record=dict(day=day,stamp=stamp.isoformat(),prior=prior['receipt'] if prior else locked(),
                source=sources[-1]['receipt'],data=m.data_id,forecast=selection,outcomes=performance)
    record['receipt']=sha256(trial.encode(record)).hexdigest()
    once(FOLDER/('month-'+day+'.json'),trial.encode(record))
    return 'Recorded '+day


class Watch(trial.StockWatch):
    def tick(self,cfg):
        with LOCK:
            return collect(lambda:trial.v70_monitor.enabled() and not self.done.is_set())


if __name__=='__main__':
    register()
