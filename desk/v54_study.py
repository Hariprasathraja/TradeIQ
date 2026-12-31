"""V5.4 holdout protocol and offline replay. No access to the paper database."""
from hashlib import sha256
from pathlib import Path
import json
import sys
import numpy as np
import pandas as pd

from config import ROOT
from data.market import ist_now
from desk.v54 import Panel,assess

FOLDER=ROOT/'data/private/desk'
PLAN=ROOT/'reports/v54-plan.json'
MANIFEST=ROOT/'reports/v54-inputs.json'
REPORT=ROOT/'reports/v54-results.json'
COLUMNS=['Open','High','Low','Close','Volume']
INDIA=['NIF100BEES.NS','BANKBEES.NS','CPSEETF.NS']
GOLD=['GOLDSHARE.NS','QGOLDHALF.NS','IVZINGOLD.NS','GOLDIETF.NS','GOLDCASE.NS']
REQUESTS={'India':(INDIA+GOLD,'2013-01-01','2026-12-16'),
          'US':(['SPY','GLD'],'2005-01-01','2015-01-01')}
FILES={k:FOLDER/('v54-'+k+'.csv.gz') for k in REQUESTS}
CUTOFF='2026-12-15'


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def protocol():
    return dict(hashes={p:digest(ROOT/p) for p in
                ['desk/v54.py','desk/v54_study.py','desk/v53.py','desk/v52.py','risk/charges.py',
                 'desk/v53_replication.py','desk/v53_study.py','reports/v53-results.json']},
        data={k:list(v) for k,v in REQUESTS.items()},fields=COLUMNS,
        development='Three V5.3 pairs. Six exploratory variants including the initial rule were compared before locking the simpler participation rule. These old panels do not count as fresh evidence.',
        selection='Report every Indian equity series with a qualifying gold fund. For each equity, choose the longest 2 to 5 whole blocks with 253 warm-up sessions. Break ties by gold list order only. No return-based selection. Also run SPY/GLD for 8 blocks ending 2014 as an external USD stress test.',
        eligibility='Yahoo adjusted daily data, latest common date must match cutoff (2014-12-31 for US). Require positive volume, at least 97% shared dates in the test plus warm-up, gaps at most 7 days, valid OHLC, absolute close moves <=25% and open gaps <=35%. Exclude unresolved pairs and report why.',
        rule='Review the first close monthly. If gold leads equity by more than 5pp on average 126/252-session return, use 40% equity. Otherwise use 100% equity if at least 97% of MA200, else 65%. Balance in gold. Rebalance only for drift of at least 8pp. Start at prior target. Final sale at close.',
        costs='100000 local currency units, whole adjusted shares, no leverage or interest. India uses 10 bp adverse execution per side plus modeled NSE delivery fees, zero brokerage, sale debit and ETF-specific STT. US uses a hypothetical 10 bp plus USD 1 per order instead. All charges double under stress. Personal taxes excluded.',
        gate='Per pair across next open and next close with base and doubled costs require positive net return above equity and static 65/35, lower full maximum drawdown than equity, at least 60% wins over each passive portfolio in non-overlapping 252-session resets, and both higher return and lower drawdown than equity in at least half. Require all three Indian equities and the US check for a complete pass.',
        limitations='Indian dates overlap development. Some instruments previously had history length and integrity checked. Held-out instruments are not future observations. US returns are in USD and have no FX conversion. No automatic promotion.')


def exclusive(path,content):
    body=json.dumps(content,allow_nan=False,indent=None if path==REPORT else 2)
    with path.open('x',encoding='utf8') as f:
        f.write(body)


def download():
    import yfinance as yf
    for region,(names,start,end) in REQUESTS.items():
        path=FILES[region]
        if path.exists():
            continue
        result=yf.download(names,start=start,end=end,interval='1d',auto_adjust=True,
                           progress=False,group_by='ticker',threads=3)
        data={}
        for n in names:
            if n in result.columns.get_level_values(0):
                f=result[n][COLUMNS].dropna(how='all')
                if len(f):
                    data[n]=f
                    print(n,len(f),f.index.min().date(),f.index.max().date())
        if not set(data).intersection(names[:3] if region=='India' else names[:1]) or not set(data).intersection(GOLD if region=='India' else ['GLD']):
            raise ValueError('Feed missing a required asset class.')
        pd.concat(data,names=['Symbol','Date']).to_csv(path,compression='gzip',mode='x')
    exclusive(MANIFEST,dict(created=ist_now().isoformat(),plan=digest(PLAN),
                            hashes={name:digest(path) for name,path in FILES.items()}))


def load(region):
    df=pd.read_csv(FILES[region],parse_dates=['Date']).set_index('Date')
    return {n:g[COLUMNS] for n,g in df.groupby('Symbol')}


def eligible(data,names,years,end):
    if any(n not in data for n in names):
        raise ValueError('Unavailable ticker')
    a,b=[data[n] for n in names]
    common=a.index.union(b.index)
    for f in (a,b):
        if f.index.has_duplicates or not f.index.is_monotonic_increasing:
            raise ValueError('Unordered or duplicate history')
        common=common.intersection(f.index[f.Volume>0])
    size=years*252+253
    if len(common)<size:
        raise ValueError('Not enough shared positive-volume sessions')
    dates=common[-size:]
    if dates[-1]!=pd.Timestamp(end):
        raise ValueError('Cutoff missing')
    union=a.index.union(b.index)
    omitted=union[(union>=dates[0]) & (union<=dates[-1])].difference(dates)
    if len(dates)<.97*(len(dates)+len(omitted)) or dates.to_series().diff().max().days>7:
        raise ValueError('Gaps or thin volume')
    for n in names:
        f=data[n].loc[dates]
        if (not np.isfinite(f.values).all() or (f.Low<=0).any() or
                (f.Low>f[['Open','Close']].min(axis=1)).any() or
                (f.High<f[['Open','Close']].max(axis=1)).any()):
            raise ValueError(n+' invalid prices')
        if (f.Close.pct_change().abs()>.25).any() or ((f.Open/f.Close.shift()-1).abs()>.35).any():
            raise ValueError(n+' discontinuity')
    return dates,omitted


def select(data,equity,golds,years,end):
    failures=[]
    for count in years:
        for gold in golds:
            pair=[equity,gold]
            try:
                dates,missing=eligible(data,pair,count,end)
            except ValueError as exc:
                failures.append(dict(gold=gold,years=count,reason=str(exc)))
                continue
            info=dict(symbols=pair,years=count,omitted=missing.strftime('%Y-%m-%d').tolist(),
                      warmup=str(dates[0].date()),failed_checks=failures)
            return info,dates
    return dict(symbols=[equity],years=0,failed_checks=failures),None


def run(panel,years):
    return [assess(panel,years,k,mode) for mode in ('open','close') for k in (1,2)]


def build():
    from desk.v53_replication import YEARS,inputs
    from desk.v53_study import RESULT
    manifest=json.loads(MANIFEST.read_text(encoding='utf8'))
    if manifest['plan']!=digest(PLAN) or manifest['hashes']!={k:digest(p) for k,p in FILES.items()}:
        raise ValueError('Price archive or protocol changed.')
    out=dict(inputs=manifest,plan=json.loads(PLAN.read_text(encoding='utf8')),groups={},unavailable={})
    old=json.loads(RESULT.read_text(encoding='utf8'))
    for label,count in YEARS.items():
        m,qa=inputs(label)
        if qa!=old['groups'][label]['qa']:
            raise ValueError('Development archive changed.')
        p=Panel(*[pd.DataFrame(x,index=pd.to_datetime(m.dates),columns=m.names) for x in (m.c,m.o)])
        out['groups'][label]=dict(kind='Development',region='IN',symbols=m.names,years=count,runs=run(p,count))
    india=load('India')
    us=load('US')
    for equity in [*INDIA,'SPY']:
        foreign=equity=='SPY'
        data=us if foreign else india
        info,dates=select(data,equity,['GLD'] if foreign else GOLD,[8] if foreign else [5,4,3,2],
                          '2014-12-31' if foreign else CUTOFF)
        if dates is None:
            out['unavailable'][equity]=info
            continue
        region='US' if foreign else 'IN'
        def matrix(field):
            return pd.DataFrame({n:data[n].loc[dates,field] for n in info['symbols']})
        p=Panel(matrix('Close'),matrix('Open'),region)
        out['groups'][equity]=dict(kind='US stress' if foreign else 'Indian holdout',region=region,
                                    **info,runs=run(p,info['years']))
    tests=[r for g in out['groups'].values() if g['kind']!='Development' for r in g['runs']]
    out['passed']=not out['unavailable'] and bool(tests) and all(r['passed'] for r in tests)
    return out


def main(action):
    if action=='freeze':
        if any(p.exists() for p in FILES.values()) or MANIFEST.exists():
            raise ValueError('Holdout archive already present.')
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
        return
    if protocol()!=json.loads(PLAN.read_text(encoding='utf8'))['protocol']:
        raise ValueError('Rules changed after lock.')
    if action=='fetch':
        download()
        return
    if action not in ('study','verify'):
        raise ValueError('Use freeze, fetch, study or verify.')
    result=build()
    if action=='study':
        exclusive(REPORT,result)
    elif result!=json.loads(REPORT.read_text(encoding='utf8')):
        raise ValueError('Results do not reproduce.')
    for label,g in result['groups'].items():
        x=g['runs'][0]
        print(label,g['symbols'],g['years'],[(round(v['net'],2),round(v['dd'],2)) for v in x['full'].values()],
              x['tests']['Equity']['wins'],x['tests']['Equity']['both'],sum(r['passed'] for r in g['runs']))
    print('Unavailable',list(result['unavailable']),'Pass',result['passed'])


if __name__=='__main__':
    main(sys.argv[1])
