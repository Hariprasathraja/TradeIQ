"""Write-once strategy, data and result archives for the V5.5 evaluation."""
import json
import sys
import pandas as pd
from config import ROOT
from data.market import ist_now
from desk.v54_extension import corrected,bounds
from desk.v54_study import FOLDER,COLUMNS,digest,eligible
from desk.v55 import Panel,evaluate,LIMIT

PLAN=ROOT/'reports/v55-plan.json'
INPUTS=ROOT/'reports/v55-inputs.json'
REPORT=ROOT/'reports/v55-results.json'
EQUITY=['MID150BEES.NS','ITBEES.NS','PSUBNKBEES.NS','PHARMABEES.NS','INFRABEES.NS']
GOLD=['BSLGOLDETF.NS','GOLDADD.NS','GOLD360.NS','GOLDBEES.NS']
FOREIGN=['IWM','QQQ']
DATA={'IN':(EQUITY+GOLD,'2020-01-01','2026-12-16'),'US':(FOREIGN+['IAU'],'2005-01-01','2026-01-01')}
FILES={k:FOLDER/('v55-'+k+'.csv.gz') for k in DATA}
SCENARIOS=[('open',1,.01),('open',2,.01),('close',1,.01),('close',2,.01),('open',1,.0025)]


def save(path,content):
    text=json.dumps(content,allow_nan=False,indent=None if path==REPORT else 2)
    with path.open('x',encoding='utf8') as f:
        f.write(text)


def rules():
    sources=[ROOT/p for p in ['desk/v55.py','desk/v55_study.py','desk/v54.py','desk/v54_study.py',
              'desk/v54_extension.py','desk/v53.py','desk/v52.py','risk/charges.py']]
    sources.extend([FOLDER/'v54-India.csv.gz',FOLDER/'v54-exchange.csv'])
    return dict(hashes={p.name:digest(p) for p in sources},data={k:list(v) for k,v in DATA.items()},
        scenarios=[list(v) for v in SCENARIOS],capital=100000,
        development='Ten exploratory rules on earlier Nifty, banking and CPSE histories. Use monthly persistent risk state with a 95/50 equity tilt. Rerun old banking and CPSE panels for context only.',
        allocation='First completed close each month. Defensive after price below 97% of MA200 and negative 63-day return. Restore above 103% of MA200 or in uptrend. Uptrend requires price and MA50 above MA200 and positive 63-day return. Equity target 50% if defensive or gold leads on mean 126/252-session return by over five percentage points, otherwise 95%. Remainder in gold. Rebalance at 8pp drift or more.',
        execution='All methods start at prior target. Fixed whole-unit requests sized at signal close, sales first, cash-limited buys. Allow five sessions, replacing on a new decision. Max daily units per fund equal 1% of trailing 20-session median volume through previous close, 0.25% under capacity stress. Final net mark estimates sale fees without a fictitious fill. Reject exits above capacity.',
        costs='India uses delivery fee model with 10bp slippage per side, zero brokerage, exchange and regulatory fees, GST, stamp duty, ETF-specific STT and sale debit. US proxy 10bp plus USD 1 per order. Both add 15bp times square root of participation divided by 1%. Double all fees under cost stress. Zero cash interest. Excludes personal taxes and FX.',
        selection='All specified Indian equities, longest of 4 then 3 complete 252-bar blocks ending 15 Dec 2026. At each length choose first eligible gold ticker in listed order. GOLDBEES is a previously seen fallback. US stress uses 18 blocks ending 31 Dec 2025. Require 253 warm-up sessions, 97% coverage, gaps at most 7 days and V5.4 price quality checks, allowing rounding differences below 1e-10 in high and low.',
        pass_rule='Every eligible fresh pair must pass all five scenarios. Require at least three Indian pairs and both US pairs. Positive net above both passive comparisons, smaller full drawdown than equity, beat each passive comparison in 60% of reset periods, both objectives vs equity in at least half, fills in each portfolio and exits within capacity for strategy and passive portfolios. Separately require higher compounded uptrend return than V5.4 in a majority of base runs.',
        caveat='Dates, gold assets and economic exposures can overlap. A new ticker is historical evidence only. Volume is an estimate from past days, not an order book. No live orders.')


def fetch():
    import yfinance as yf
    for k,(names,a,b) in DATA.items():
        if FILES[k].exists():
            continue
        df=yf.download(names,start=a,end=b,auto_adjust=True,group_by='ticker',threads=3,progress=False)
        raw={}
        for n in names:
            if n in df.columns.get_level_values(0):
                f=df[n][COLUMNS].dropna(how='all')
                if len(f):
                    raw[n]=f
                    print(n,len(f),f.index[0].date(),f.index[-1].date())
        if not set(raw).intersection(EQUITY if k=='IN' else FOREIGN) or not set(raw).intersection(GOLD if k=='IN' else ['IAU']):
            raise ValueError('Asset class unavailable.')
        pd.concat(raw,names=['Symbol','Date']).to_csv(FILES[k],compression='gzip',mode='x')
    save(INPUTS,dict(created=ist_now().isoformat(),plan=digest(PLAN),prices={k:digest(p) for k,p in FILES.items()}))


def read(region):
    raw=pd.read_csv(FILES[region],parse_dates=['Date']).set_index('Date')
    return {k:g[COLUMNS] for k,g in raw.groupby('Symbol')}


def make_panel(data,pair,years,end,region):
    checked={}
    changes={}
    for n in pair:
        if n not in data:
            raise ValueError(n+' unavailable')
        checked[n],changes[n]=bounds(data[n])
    dates,miss=eligible(checked,pair,years,end)
    def matrix(key):
        return pd.DataFrame({n:checked[n].loc[dates,key] for n in pair})
    material={k:v for k,v in changes.items() if v}
    return Panel(matrix('Close'),matrix('Open'),matrix('Volume'),region),dict(
        omitted=miss.strftime('%Y-%m-%d').tolist(),rounding=material,first=str(dates[0].date()))


def choose(data,equity,metals,counts,end,region):
    reasons=[]
    for years in counts:
        for metal in metals:
            try:
                p,qa=make_panel(data,[equity,metal],years,end,region)
            except ValueError as exc:
                reasons.append(dict(gold=metal,years=years,reason=str(exc)))
                continue
            return p,years,dict(**qa,failed=reasons)
    return None,0,dict(failed=reasons)


def build():
    manifest=json.loads(INPUTS.read_text(encoding='utf8'))
    if manifest['prices']!={k:digest(p) for k,p in FILES.items()} or manifest['plan']!=digest(PLAN):
        raise ValueError('Locked data or protocol differ.')
    report=dict(plan=json.loads(PLAN.read_text(encoding='utf8')),manifest=manifest,groups={},skipped={})
    old,_=corrected()
    sets=[('India','IN',read('IN'),EQUITY,GOLD,[4,3],'2026-12-15'),
          ('US','US',read('US'),FOREIGN,['IAU'],[18],'2025-12-31'),
          ('Development','IN',old,['BANKBEES.NS','CPSEETF.NS'],['QGOLDHALF.NS'],[11],'2026-12-15')]
    for kind,region,data,names,gold,counts,end in sets:
        for n in names:
            p,years,qa=choose(data,n,gold,counts,end,region)
            if p is None:
                report['skipped'][n]=qa
                continue
            runs=[evaluate(p,years,k,mode,limit) for mode,k,limit in SCENARIOS]
            f=runs[0]['full']
            report['groups'][n]=dict(kind=kind,region=region,symbols=p.names,years=years,qa=qa,runs=runs,
                      pass_all=all(x['passed'] for x in runs),uptrend_gain=f['Regime']['bull_net']-f['Adaptive']['bull_net'])
    fresh=[g for g in report['groups'].values() if g['kind']!='Development']
    report['coverage']=sum(g['kind']=='India' for g in fresh)>=3 and sum(g['kind']=='US' for g in fresh)==2
    report['bull_wins']=sum(g['uptrend_gain']>0 for g in fresh)
    report['passed']=report['coverage'] and report['bull_wins']>len(fresh)/2 and all(g['pass_all'] for g in fresh)
    return report


def main(action):
    if action=='freeze':
        if INPUTS.exists() or any(p.exists() for p in FILES.values()):
            raise ValueError('Input archive already exists.')
        save(PLAN,dict(created=ist_now().isoformat(),rules=rules()))
        return
    if json.loads(PLAN.read_text(encoding='utf8'))['rules']!=rules():
        raise ValueError('Frozen protocol differs.')
    if action=='fetch':
        fetch()
        return
    if action not in ('study','verify'):
        raise ValueError('Use freeze, fetch, study or verify.')
    result=build()
    if action=='study':
        save(REPORT,result)
    elif result!=json.loads(REPORT.read_text(encoding='utf8')):
        raise ValueError('Study does not reproduce.')
    for g in result['groups'].values():
        x=g['runs'][0]
        print(g['symbols'],g['years'],[(round(y['net'],2),round(y['dd'],2)) for y in x['full'].values()],
              x['wins'],x['both'],round(g['uptrend_gain'],2),sum(v['passed'] for v in g['runs']))
    print('Omitted',list(result['skipped']),'pass',result['passed'])


if __name__=='__main__':
    main(sys.argv[1])
