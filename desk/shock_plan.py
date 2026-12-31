"""Second research hypothesis, recorded after the 20% result. Does not modify any live trial."""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import sys
import requests
import pandas as pd
from desk import defense_plan as p
from desk.defense_plan import digest,once,load,encode

PLAN = p.BASE/'reports/shock-plan.json'
ROOT = p.ROOT/'shock'
MANIFEST = ROOT/'inputs.json'
RESULT = p.BASE/'reports/shock-results.json'
PAIRS = ('IJH','IJR','VPL','VGK','ACWI')
GOLD = 'IAU'
START = '2008-07-01'
DATES = ('2021-11-24','2021-11-25','2021-11-26','2021-11-29')
CANDIDATE = 'Shock defense'
RULE = 'Change the core to 70/30. Use V8.1 protection only when the original entry conditions also coincide with a one-day fall of three or more prior 63-day daily return standard deviations or a 20% drawdown. Same 40/40/20 defense, 50/21 recovery, cooldown, costs, discretionary drift test and exits.'


def signals(close):
    if not close.index.is_monotonic_increasing or close.index.has_duplicates or not (close>0).all():
        raise ValueError('Invalid closes')
    ret = close.pct_change()
    vol = ret.rolling(63).std().shift(1)
    top = close.rolling(126).max()
    ma = close.rolling(200).mean()
    recovery = close.rolling(50).mean()
    defend,resume = False,-100
    out = []
    for i,(v,change,risk,high,trend,fast) in enumerate(zip(close,ret,vol,top,ma,recovery)):
        if i>=199:
            if defend:
                if v>fast and v>close.iloc[i-21]:
                    defend,resume = False,i
            elif (v<trend and v<=.88*high and v<close.iloc[i-21]
                  and (i-resume>=21 or v<=.78*high)
                  and (v<=.80*high or (change<0 and change<=-3*risk))):
                defend = True
        out.append(bool(defend))
    return out


def design():
    p.check()
    return dict(first=digest(p.RESULT),engine=digest(Path(__file__)),rule=RULE,
        pairs=list(PAIRS),gold=GOLD,start=START,stop=p.STOP,
        coverage='Same external rules, applied over the requested dates. 220 sessions per full year. Latest complete blocks back to the first possible warmup. No retuning or substitutes.',
        tests='Use every prior comparison including offset. Primary, offset and first US pairs are development. Separately check previously unscored Indian pairs using archived NSE prices at suspected split errors and five additional US-listed equity symbols with IAU. No future dates claimed.',
        correction='Retain original failed coverage tests. Separate supplementary replay only. Require matching exchange data, price and volume unit conversion and surrounding closes on Dec 19-20 2019 gold and Nov 25-26 2021 BSLNIFTY. Do not infer missing prices.',
        decision=load(p.PLAN)['design']['decision'])


def freeze():
    once(PLAN,encode(dict(stamp=p.ist_now().isoformat(),design=design())))


def check():
    if load(PLAN)['design']!=design():
        raise ValueError('Study plan mismatch')


def collect():
    import yfinance as yf
    check()
    if MANIFEST.exists():
        raise ValueError('Inputs already recorded')
    files = {}
    for day in DATES:
        token = pd.Timestamp(day).strftime('%d%b%Y').upper()
        name = 'cm'+token+'bhav.csv.zip'
        url = 'https://archives.nseindia.com/content/historical/EQUITIES/2021/NOV/'+name
        file = ROOT/name
        try:
            if not file.exists():
                r = requests.get(url,timeout=15,allow_redirects=False)
                r.raise_for_status()
                with ZipFile(BytesIO(r.content)) as z:
                    if z.namelist()!=[name[:-4]]:
                        raise ValueError('Unexpected report')
                once(file,r.content)
            files[day] = dict(name=name,url=url,sha=digest(file))
            print(day,'archived',flush=True)
        except Exception as exc:
            files[day] = dict(error=type(exc).__name__)
            print(day,files[day],flush=True)
    for s in (*PAIRS,GOLD):
        file = ROOT/(s+'.csv')
        try:
            if not file.exists():
                f = yf.Ticker(s).history(start=START,end=p.STOP,auto_adjust=False,timeout=18,actions=True)
                if f.empty:
                    raise ValueError('Unavailable')
                if f.index.tz is not None:
                    f.index = f.index.tz_localize(None)
                f.index.name='Date'
                once(file,f[p.COLUMNS].to_csv().encode())
            files[s] = dict(name=file.name,sha=digest(file))
            print(s,len(pd.read_csv(file)),flush=True)
        except Exception as exc:
            files[s] = dict(error=type(exc).__name__)
            print(s,files[s],flush=True)
    once(MANIFEST,encode(dict(stamp=p.ist_now().isoformat(),plan=digest(PLAN),files=files)))


if __name__=='__main__':
    {'freeze':freeze,'collect':collect}[sys.argv[1]]()
