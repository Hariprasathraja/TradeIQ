"""Supplementary corporate-action estimates. Never included in primary eligibility."""
import json
import sys
import numpy as np
import pandas as pd
from desk.v65_plan import DIR,ROOT,digest,exclusive,audit,SEAL,COLUMNS
from desk.v65_study import inputs,prepare,replay,read

HISTORY = DIR/'HDFC.csv'
FILES = DIR/'events'
OUT = ROOT/'reports/v65-events.json'
RECEIPT = ROOT/'reports/v65-events-receipt.json'
DIVIDENDS = {'2015-03-25':2,'2015-07-15':13,'2016-03-30':3,'2016-07-15':14,
    '2017-03-09':3,'2017-07-14':15,'2018-03-22':3.5,'2018-07-19':16.5,
    '2019-03-15':3.5,'2019-07-19':17.5,'2020-07-09':21,'2021-05-31':23,
    '2022-05-31':30,'2023-05-16':44}
PRICES = ['Open','High','Low','Close']


def quote(f,symbol,isin):
    rows = f[(f.SYMBOL==symbol)&(f.SERIES=='EQ')]
    if len(rows)!=1 or rows.iloc[0].ISIN!=isin:
        raise ValueError('Exchange identity mismatch for '+symbol)
    r = rows.iloc[0]
    return np.array([r.OPEN,r.HIGH,r.LOW,r.CLOSE,r.TOTTRDQTY],float)


def back_adjust(f,dividends):
    out = f.copy().astype(float)
    for day,value in dividends.items():
        if day not in f.index or value<=0:
            raise ValueError('Dividend date or value is invalid.')
        prior = f.loc[f.index<pd.Timestamp(day),'Close']
        if prior.empty or prior.iloc[-1]<=value:
            raise ValueError('Invalid dividend factor.')
        out.loc[prior.index,PRICES] *= 1-value/prior.iloc[-1]
    return out


def archives():
    f = pd.read_csv(HISTORY,parse_dates=['Date']).set_index('Date').loc['2015-01-01':]
    if set(f.Symbol)!={'HDFC'} or set(f.Series)!={'EQ'} or f.index.has_duplicates:
        raise ValueError('Original history invalid.')
    f = f[COLUMNS].astype(float)
    tail,bank,dhfl,checked = {},{}, {},[]
    for p in sorted(FILES.glob('cm*bhav.csv.zip')):
        day = pd.to_datetime(p.name[2:11],format='%d%b%Y')
        a = pd.read_csv(p,compression='zip',usecols=['TIMESTAMP','SYMBOL','SERIES','ISIN',
                       'OPEN','HIGH','LOW','CLOSE','TOTTRDQTY'])
        if set(a.TIMESTAMP.str.strip().str.upper())!={day.strftime('%d-%b-%Y').upper()}:
            raise ValueError('Wrong archive date.')
        date = str(day.date())
        if date in ('2016-08-24','2021-06-11'):
            dhfl[date] = quote(a,'DHFL','INE202B01012')
        if date=='2021-06-14' and ((a.SYMBOL=='DHFL')&(a.SERIES=='EQ')).any():
            raise ValueError('Unexpected DHFL trading.')
        if date in ('2023-07-12','2023-07-13'):
            bank[date] = quote(a,'HDFCBANK','INE040A01034')[3]
        if date=='2023-07-13':
            if ((a.SYMBOL=='HDFC')&(a.SERIES=='EQ')).any():
                raise ValueError('Unexpected legacy trading.')
            continue
        row = quote(a,'HDFC','INE001A01036')
        if date<='2021-04-30':
            np.testing.assert_allclose(f.loc[day].values,row,rtol=0,atol=1e-7)
            checked.append(date)
        else:
            tail[day] = row
    if len(checked)<4 or not (FILES/'cm14JUN2021bhav.csv.zip').exists():
        raise ValueError('Incomplete event evidence.')
    end = pd.DataFrame.from_dict(tail,orient='index',columns=COLUMNS).sort_index()
    raw = pd.concat([f,end])
    if raw.index.has_duplicates or (raw.index.diff().days>7).any() or str(raw.index[-1].date())!='2023-07-12':
        raise ValueError('HDFC price gap.')
    return raw,bank,dhfl,sorted(checked)


def successor(legacy,bank,official):
    # One old-share equivalent. Preserve the actual price difference over the exchange.
    post = bank.loc['2023-07-13':].copy()
    base = float(official['2023-07-13'])
    adj = float(post.iloc[0].Close)
    if str(post.index[0].date())!='2023-07-13' or not np.isclose(
            adj/bank.loc['2023-07-12','Close'],base/official['2023-07-12'],rtol=1e-5):
        raise ValueError('Successor bridge mismatch.')
    post[PRICES] *= (42/25)*base/adj
    # Provider volumes reflect the later one-for-one bank bonus.
    post['Volume'] /= 2*42/25
    return pd.concat([legacy,post])


def writeoff(open_price,last_price):
    qty = int(3000/open_price)
    return dict(symbol='DHFL',date='2016-08-24',entry=open_price,quantity=qty,
        cost=qty*open_price,last_close=last_price,last_value=qty*last_price,
        suspended='2021-06-14',recovery=0.,loss=-qty*open_price)


def compute():
    read()
    raw,bank,dhfl,checked = archives()
    selected = {}
    for key,data,members,_ in inputs():
        if key not in ('2016 C','2021 C'):
            continue
        recent = key=='2021 C'
        end = '2023-07-12' if recent else '2021-09-30'
        legacy = back_adjust(raw.loc[:end],{k:v for k,v in DIVIDENDS.items() if k<=end})
        series = successor(legacy,data['HDFCBANK.NS'],bank) if recent else legacy
        t,meta = prepare({**data,'HDFC.NS':series},members,key[:4])
        if not t or meta['missing']:
            raise ValueError(str(meta))
        if recent:
            # Entry, resizing and exit orders can occupy up to five days.
            for day in range(253,len(t.m.dates),63):
                possible = t.m.dates[day:day+5]+t.m.dates[day+58:day+63]
                if any('2023-07-13'<=d<'2023-07-17' for d in possible):
                    raise ValueError('Order near merger settlement.')
        selected[key+' reconstructed'] = dict(**meta,**replay(t))
    return dict(diagnostics=selected,verified=checked,records=len(raw),
        last_hdfc=float(raw.iloc[-1].Close),first_claim=float(bank['2023-07-13']*42/25),
        dhfl=writeoff(float(dhfl['2016-08-24'][0]),float(dhfl['2021-06-11'][3])))


def receipt():
    return {p.name:digest(p) for p in [ROOT/'desk/v65_events.py',SEAL,OUT,HISTORY,*sorted(FILES.glob('cm*bhav.csv.zip'))]}


def verified():
    if receipt()!=json.loads(RECEIPT.read_text()):
        raise ValueError('Event reconstruction changed.')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    body = json.dumps(compute(),default=audit.encode,allow_nan=False)
    if sys.argv[1]=='run':
        with OUT.open('x',encoding='utf8') as f:
            f.write(body)
        exclusive(RECEIPT,receipt())
    if verified()!=json.loads(body):
        raise ValueError('Event replay differs.')
    print('Verified merger and delisting diagnostics.')
