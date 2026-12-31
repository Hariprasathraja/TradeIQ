"""Write-once V7.9 plan, adjusted daily inputs, analysis and offline verification."""
from hashlib import sha256
from pathlib import Path
import json
import sys
import pandas as pd
from data.market import ist_now
from desk import v79 as e
from desk.v77_sources import once,ROOT as PRIOR

ROOT = PRIOR.parent/'v79'
BASE = Path(__file__).resolve().parents[1]
PLAN,MANIFEST,REPORT,SEAL = [BASE/'reports'/('v79-'+k+'.json') for k in ('plan','inputs','results','receipt')]
CODE = ('desk/v79.py','desk/v79_study.py','desk/v55.py','desk/v54.py','desk/v53.py','desk/v52.py','risk/charges.py')
FIELDS = ['Open','Close','Adj Close','Volume']


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def store(path,data):
    once(path,json.dumps(data,sort_keys=True,allow_nan=False,separators=(',',':')).encode())


def load(path):
    return json.loads(path.read_bytes())


def protocol():
    return dict(version='7.9',code={k:digest(BASE/k) for k in CODE},
        samples={k:list(v) for k,v in e.SAMPLES.items()},books=list(e.BOOKS),
        settings={k:list(v) for k,v in e.MODES.items()},
        inputs='Yahoo Finance split-normalized open and close, adjusted close and volume. Use adjusted units with turnover-preserving volume. No imputation. The two Indian panels are reported separately.',
        periods='Pre-2005 windows outside earlier documented study dates. 2016-25 Nifty is reused and descriptive. Each two-calendar-year reset starts with cash and past signals only.',
        method='Equity ETF and zero-interest cash. Close-based 50/200 trend, 63-session momentum and peak loss, 21-session downside risk. Review every fifth session and on a state change. Require 8 percentage points of drift and a monthly downside move larger than twice estimated round-trip costs. Initial entry exempt.',
        execution='USD 10000 or INR 100000. Whole adjusted units, prior-close orders, 20-session trailing median participation, five-session expiry. Sell in the final five sessions. Net daily marks include modeled exit cost. Residual holdings invalidate the comparison.',
        decision='Require positive net return, higher net return and strictly lower maximum drawdown versus the full ETF in every two-year window and full run across all five settings. Missing history blocks a pass. No automatic promotion.')


def locked():
    plan = load(PLAN)
    if plan['protocol']!=protocol():
        raise ValueError('Strategy or protocol differs from its pre-download lock.')
    return plan


def path(k):
    return ROOT/(k.replace(' ','-')+'.csv')


def collect():
    import yfinance as yf
    locked()
    if MANIFEST.exists():
        raise ValueError('Input inventory already sealed.')
    docs = {}
    for k,(s,region,warm,first,last) in e.SAMPLES.items():
        target = path(k)
        if not target.exists():
            from yfinance.exceptions import YFPricesMissingError
            try:
                df = yf.Ticker(s).history(start=f'{warm}-01-01',end=f'{last+1}-01-01',
                             auto_adjust=False,actions=True,raise_errors=True,timeout=25)
            except YFPricesMissingError:
                if k!='Nifty early':
                    raise
                df = pd.DataFrame(index=pd.DatetimeIndex([]),columns=FIELDS)
            if df.empty and k!='Nifty early':
                raise ValueError('Provider returned an empty panel. '+k)
            if df.index.tz is not None:
                df.index = df.index.tz_localize(None)
            df.index.name = 'Date'
            once(target,df[FIELDS].to_csv().encode())
        frame = pd.read_csv(target)
        docs[k] = dict(sha=digest(target),rows=len(frame),start=None if frame.empty else frame.Date.iloc[0],
                       end=None if frame.empty else frame.Date.iloc[-1],url='https://finance.yahoo.com/quote/'+s+'/history/')
        print(k,len(frame),docs[k]['start'],docs[k]['end'],flush=True)
    store(MANIFEST,dict(plan=digest(PLAN),captured=ist_now().isoformat(),panels=docs))


def verify_inputs():
    locked()
    docs = load(MANIFEST)
    if docs['plan']!=digest(PLAN) or set(docs['panels'])!=set(e.SAMPLES):
        raise ValueError('Incorrect input inventory.')
    for k,d in docs['panels'].items():
        if digest(path(k))!=d['sha']:
            raise ValueError('Changed panel. '+k)


def compute():
    verify_inputs()
    panels = {}
    for k,(symbol,region,warm,first,last) in e.SAMPLES.items():
        frame = pd.read_csv(path(k),index_col='Date',parse_dates=['Date'])
        if frame.empty:
            panels[k] = dict(error="No provider records for the specified period.",passed=False)
            continue
        if list(frame.columns)!=FIELDS or not frame.index.year.isin(range(warm,last+1)).all():
            raise ValueError('Unexpected prices. '+k)
        try:
            e.Market(frame,region).bounds(first,last)
        except ValueError as exc:
            panels[k] = dict(error=str(exc),passed=False)
            continue
        panels[k] = e.evaluate(frame,region,first,last)
    return dict(panels=panels,passed=all(x['passed'] for x in panels.values()))


def receipt():
    return {p.name:digest(p) for p in (PLAN,MANIFEST,REPORT)}


def read():
    verify_inputs()
    if receipt()!=load(SEAL):
        raise ValueError('V7.9 study files changed.')
    return load(REPORT)


def summary(data):
    for k,p in data['panels'].items():
        if 'error' in p:
            print(k,p)
            continue
        for label,run in p['scenarios'].items():
            f = run['full']
            counts = [e.compare(x) for x in run['windows'].values()]
            print(k,label,[(a,round(100*b['net'],2),round(100*b['dd'],2),b['valid']) for a,b in f.items()][:2],
                  {a:sum(c[a] for c in counts) for a in counts[0]})


if __name__=='__main__':
    cmd, = sys.argv[1:]
    if cmd=='lock':
        store(PLAN,dict(protocol=protocol(),time=ist_now().isoformat()))
        print(digest(PLAN))
    elif cmd=='collect':
        collect()
    elif cmd=='run':
        store(REPORT,compute())
        store(SEAL,receipt())
        summary(read())
    elif cmd=='verify':
        result = read()
        if compute()!=result:
            raise ValueError('Offline reproduction failed.')
        summary(result)
    else:
        raise ValueError('Use lock, collect, run or verify.')
