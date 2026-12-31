"""Additional 2009 D price-only diagnostic. Keep all original exclusions intact."""
import json
import sys
from desk.v66_archive import PLAN,RECEIPT,ROOT,raw_prices,read as archive
from desk.v66_study import align,replay,digest,exclusive,audit

OUT = ROOT/'reports/v66-splits.json'
SEAL = ROOT/'reports/v66-splits-receipt.json'
EVENTS = {'M&M.NS':('2010-03-29',2),'STER.NS':('2010-06-21',4)}


def original_units(frame,day,factor):
    result = frame.copy().astype(float)
    if day not in frame.index or factor<=1:
        raise ValueError('Missing ex-date or invalid share factor.')
    prior = frame.loc[:day].iloc[-2].Close
    if not .75<frame.loc[day,'Open']*factor/prior<1.25:
        raise ValueError('Unexpected split ratio.')
    result.loc[day:,['Open','High','Low','Close']] *= factor
    result.loc[day:,'Volume'] /= factor
    return result


def compute():
    previous = archive()['panels']['2009 D']
    if set(previous['issues'])!=set(EVENTS):
        raise ValueError('Unexpected exclusions.')
    members = [x for x in json.loads(PLAN.read_text())['protocol']['members']['2009'] if x['basket']=='D']
    data = raw_prices('2009',members,'2011-09-30')
    for s,(day,factor) in EVENTS.items():
        data[s] = original_units(data[s],day,factor)
    t,p = align(data,members,'2011-09-30')
    if not t:
        raise ValueError(str(p))
    return dict(**p,**replay(t,20),eligible=False,events=EVENTS)


def receipt():
    return {p.name:digest(p) for p in (ROOT/'desk/v66_splits.py',OUT,RECEIPT)}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('Split evidence changed.')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    body = json.dumps(compute(),allow_nan=False,default=audit.encode)
    if sys.argv[1]=='run':
        with OUT.open('x',encoding='utf8') as f:
            f.write(body)
        exclusive(SEAL,receipt())
    if read()!=json.loads(body):
        raise ValueError('Split replay differs.')
    print('Verified 2009 split diagnostic.')
