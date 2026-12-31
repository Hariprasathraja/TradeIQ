"""Exchange closes for quarter-end valuations and separate gold price history."""
from io import BytesIO
from zipfile import ZipFile
import pandas as pd
from desk import v90_source as src
from desk.vol_study import WATCH
from desk.v52_data import frames

GOLD=src.RAW/'gold.csv'
CLOSES=src.RAW/'closes.json'


def exchange(day):
    legacy=day<pd.Timestamp('2024-07-01')
    if legacy:
        url=f'https://archives.nseindia.com/content/historical/EQUITIES/{day:%Y}/{day:%b}/cm{day:%d%b%Y}bhav.csv.zip'.replace(day.strftime('%b'),day.strftime('%b').upper())
    else:
        url=f'https://archives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'
    path=src.DIR/'exchange'/url.split('/')[-1]
    data=src.fetch(url,path)
    with ZipFile(BytesIO(data)) as z:
        if len(z.infolist())!=1 or z.infolist()[0].file_size>50000000:
            raise ValueError('Unexpected exchange archive.')
        a=pd.read_csv(z.open(z.namelist()[0]),low_memory=False)
    if legacy:
        a=a.rename(columns=dict(TIMESTAMP='TradDt',SYMBOL='TckrSymb',SERIES='SctySrs',CLOSE='ClsPric',TOTTRDQTY='TtlTradgVol'))
    if not (pd.to_datetime(a.TradDt,format='%d-%b-%Y' if legacy else '%Y-%m-%d')==day).all():
        raise ValueError('Quarter price date mismatch')
    a=a[(a.SctySrs=='EQ')&(a.ClsPric>0)&(a.TtlTradgVol>0)&a.TckrSymb.isin([n[:-3] for n in src.SYMBOLS])]
    if a.TckrSymb.duplicated().any():
        raise ValueError('Ambiguous exchange records.')
    return dict(day=str(day.date()),source=url,sha=src.digest(path),
                quotes={r.TckrSymb+'.NS':[r.ISIN,float(r.ClsPric)] for r in a.itertuples()})


def collect():
    import yfinance as yf
    if not GOLD.exists():
        data=yf.Ticker('GOLDBEES.NS').history(start='2016-12-30',end='2026-12-31',auto_adjust=True,timeout=30)
        data.index=data.index.tz_localize(None)
        if str(data.index[-1].date())!=src.ASOF:
            raise ValueError('Gold history incomplete')
        data[['Open','High','Low','Close','Volume']].to_csv(GOLD,mode='x')
    if not CLOSES.exists():
        dates=frames(WATCH)['NIFTYBEES.NS'].index
        records={}
        for end in pd.date_range('2018-03-31','2026-09-30',freq='QE'):
            day=dates[dates<=end][-1]
            if (end-day).days>6:
                raise ValueError('No matching trading session')
            try:
                records[str(end.date())]=exchange(day)
            except Exception as e:
                print(end,str(e)[:160],flush=True)
        print('Exchange quarters',len(records))
        if len(records)==35:
            src.exclusive(CLOSES,records)


if __name__=='__main__':
    collect()
