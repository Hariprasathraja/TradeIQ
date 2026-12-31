"""One offline challenger. Freeze the design before collecting external comparisons."""
from pathlib import Path
import sys
import pandas as pd
from desk import year_end_history as history
from desk.v77_sources import once
from desk.v80_study import BASE, digest, load
from desk.v81_monitor import encode, locked, ist_now

ROOT = BASE/'data/private/desk/year-end-comparison'
PLAN = BASE/'reports/defense-plan.json'
MANIFEST = ROOT/'inputs.json'
RESULT = BASE/'reports/defense-results.json'
PAIRS = {**{s:['IN','GOLDBEES.NS'] for s in ('BSLNIFTY.NS','UTINIFTETF.NS','NIFTY1.NS')},
         **{s:['US','GLDM'] for s in ('ITOT','VEA','VWO')}}
START,STOP = '2018-07-01','2026-01-01'
COLUMNS = ['Open','Close','Adj Close','Volume']
TRIGGER = .20
WARM, LENGTH = 232,252


def design():
    return dict(plan=locked()[1],baseline=digest(history.FILE),code=digest(Path(__file__)),
        pairs=PAIRS,start=START,end_exclusive=STOP,trigger=TRIGGER,warmup=WARM,length=LENGTH,
        rule='One change to slower recovery. Require a 20% drawdown instead of 12% before moving to defense. Keep the 126-day high, trend, lag, recovery, cooldown and exceptional 22% rule. No search or retraining.',
        comparison='Repeat every year-end block. Use the same signal and 232 prior sessions per reset. Also offset by half a block as sensitivity only. Verify original performance and costs against the pinned baseline.',
        external='Six equity symbols absent from prior local plan files checked. Three Indian pairs using the existing gold ticker, three US-listed pairs with GLDM, zero-yield residual cash. Shared market dates, retrospective only. Use all non-overlapping complete 252-session blocks ending at the end of 2025, working backwards. No substitutes for missing inputs.',
        coverage='Yahoo adjusted daily data. Reject ambiguous dates, endpoints over 12 days off, more than 2% missing or zero volume in union, calendar gaps over 12 days, price jumps over 30% close or 40% open, or fewer than 220 common dates per full year.',
        costs='Matched next open and doubled costs, next close, next close with doubled costs and 0.25% participation. Reuse V8.0 Panel.run with two funds and zero-yield cash for all. INR 100000 or USD 10000.',
        decision='Report positive return, higher net return and smaller maximum drawdown at both costs jointly on comparable periods. Require every control and every 21/63/126/252 checkpoint for consistency. Invalid periods and unavailable pairs cannot pass. Research only.')


def freeze():
    once(PLAN,encode(dict(stamp=ist_now().isoformat(),design=design())))


def check():
    if load(PLAN)['design']!=design():
        raise ValueError('Comparison plan changed.')


def path(symbol):
    return ROOT/(symbol+'.csv')


def collect():
    check()
    if MANIFEST.exists():
        raise ValueError('Data already sealed.')
    import yfinance as yf
    files = {}
    for s in sorted(set(PAIRS)|{p[1] for p in PAIRS.values()}):
        f = None
        if not path(s).exists():
            for _ in range(2):
                try:
                    f = yf.Ticker(s).history(start=START,end=STOP,auto_adjust=False,timeout=15,actions=True)
                    if not f.empty:
                        break
                except Exception as exc:
                    print(s,type(exc).__name__,flush=True)
            if f is None or f.empty:
                files[s] = dict(error='No provider data')
                continue
            if f.index.tz is not None:
                f.index = f.index.tz_localize(None)
            f.index.name='Date'
            once(path(s),f[COLUMNS].to_csv().encode())
        prices = pd.read_csv(path(s))
        files[s] = dict(hash=digest(path(s)),rows=len(prices),first=prices.Date.iloc[0],last=prices.Date.iloc[-1])
        print(s,files[s],flush=True)
    if not any('hash' in r for r in files.values()):
        raise ValueError('Provider unavailable.')
    once(MANIFEST,encode(dict(plan=digest(PLAN),stamp=ist_now().isoformat(),files=files)))


if __name__=='__main__':
    {'freeze':freeze,'collect':collect}[sys.argv[1]]()
