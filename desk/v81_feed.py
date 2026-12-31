"""Read-only NSE inputs for the two-ETF comparison. Nothing feeds the paper book."""
from hashlib import sha256
import requests
import pandas as pd

from desk import v77 as v
from desk.v77_sources import FILES, once
from desk.v81 import ASSETS

IDS = dict(zip(ASSETS,('INF204KB14I2','INF204KB17I5')))


def verify(raw, day):
    # Check both CSV layouts independently, including delivered versus traded units.
    frame = v.feed.parse(raw['primary'],day)
    secondary = v.v76.cash_file(raw['daily'],day,IDS)
    delivery = v.v76.delivery_file(raw['delivery'],day,IDS)
    independent = v.independent(raw,day,IDS)
    bars = []
    for s,code in IDS.items():
        values,prev = v.fw.checked(frame,s,code)
        row = [prev,*values.tolist()]
        if (independent[s]!=(row,True) or secondary[s]['prices']!=row[:5]
                or not secondary[s]['volume']==row[5]==delivery[s]['volume']
                or secondary[s]['delivery']!=delivery[s]['delivery']):
            raise ValueError('NSE reports disagree for '+s)
        bars.append(row)
    return bars


def download(url):
    with requests.get(url,timeout=15,allow_redirects=False,stream=True) as response:
        if response.status_code!=200 or response.url!=url:
            raise ValueError('NSE report unavailable. Will retry.')
        body = bytearray()
        for piece in response.iter_content(65536):
            body.extend(piece)
            if len(body)>8000000:
                raise ValueError('Oversized NSE file.')
    return bytes(body)


def fetch(day, folder, online=False):
    raw,paths,refs = {},{},{}
    for key,template in FILES.items():
        url = template.format(day)
        name = url.rsplit('/',1)[1]
        p = paths[key] = folder/'raw'/name
        if p.exists() or not online:
            raw[key] = p.read_bytes()
        elif (v.ROOT/'raw'/name).exists():
            raw[key] = v.blob(day,key)[0]
        else:
            raw[key] = download(url)
        refs[key] = dict(url=url,sha256=sha256(raw[key]).hexdigest())
    bars = verify(raw,day)
    if online:
        for key,path in paths.items():
            once(path,raw[key])
    return bars,refs


def warmup():
    # Only close and volume enter the initial signal. Resolve the two known holes
    # using the same two exchange rows as the verified December 24 trial.
    frames = v.fw.load(v.fw.RAW)
    state = v.initial()
    dates = pd.DatetimeIndex([])
    pair = []
    for s in ASSETS:
        f = frames[s].loc['2026-01-16':'2026-12-24'].copy()
        for day,pos in [('2026-12-18',-5),('2026-12-21',-4)]:
            if pd.Timestamp(day) in f.index:
                raise ValueError('Unexpected warm-up row.')
            f.loc[pd.Timestamp(day)] = state['history'][s][pos]
        f.sort_index(inplace=True)
        if (len(f)!=231 or f.index.has_duplicates or (f.index.diff().days[1:]>7).any()
                or (f.Volume<=0).any() or (f.Close<=0).any() or f.isna().any().any()
                or (len(dates) and not dates.equals(f.index))):
            raise ValueError('Unexpected signal history.')
        dates = f.index
        pair.append([[0,*r] for r in f.values.tolist()])
    rows = [list(r) for r in zip(*pair)]
    day = pd.Timestamp('2026-12-28')
    bars = verify(v.inputs(day)[0],day)
    if any(round(rows[-1][j][4],2)!=bar[0] for j,bar in enumerate(bars)):
        raise ValueError('Incorrect warm-up anchor.')
    return rows+[bars]
