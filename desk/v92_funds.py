"""Resolve the registered Axis funds by ISIN after their July 2026 ticker changes."""
from pathlib import Path
import pandas as pd
import numpy as np
from desk import v92_study as s

ALIASES = {'AXISNIFTY.NS': ('NIFTYAXIS.NS','INF846K01W98'),
           'AXISGOLD.NS': ('GOLDAXIS.NS','INF846K01W80')}
MANIFEST = s.REPORTS / 'v92-funds.json'


def check():
    changes = pd.read_csv(s.CACHE / 'v64' / 'symbolchange.csv')
    historic = pd.read_csv(s.CACHE / 'v66' / 'cm26JUN2024bhav.csv').set_index('SYMBOL')
    date = pd.Timestamp(s.END)
    path = s.fw.archive_path(date)
    if s.digest(path) != path.with_suffix('.sha256').read_text().strip():
        raise ValueError('Archive fingerprint mismatch')
    final = s.fw.f.feed.parse(path.read_bytes(), date)
    for old, (new, isin) in ALIASES.items():
        rows = changes[(changes['OLD SYMBOL']==old[:-3]) & (changes['NEW SYMBOL']==new[:-3])]
        if (list(rows['EFFECTIVE DATE']) != ['03-JUL-2026'] or
            historic.loc[old[:-3], 'ISIN'] != isin or final.loc[new[:-3], 'ISIN'] != isin):
            raise ValueError('Different instrument.')
    return final


def collect():
    import yfinance as yf
    s.locked()
    final = check()
    info = dict(plan=s.digest(s.PLAN), loader=s.digest(Path(__file__)), instruments={},
        correction='The plan used former symbols. These are the same two securities. '
                   'Prior studies used NIFTYAXIS under its new name. Treat this as a different '
                   'fund pair on overlapping dates, not an unseen market period.')
    for symbol in s.FUNDS:
        ticker, isin = ALIASES[symbol]
        path = s.FOLDER / (symbol+'.csv')
        if not path.exists():
            x = yf.Ticker(ticker).history(start='2017-01-01', end='2026-12-31',
                                        auto_adjust=True, timeout=30)
            if x.empty:
                raise ValueError('Missing data for '+ticker)
            x.index=x.index.tz_localize(None)
            if not x.index.is_unique or not x.index.is_monotonic_increasing:
                raise ValueError('Date order')
            if abs(x.loc[s.END,'Close'] - final.loc[ticker[:-3],'ClsPric']) > .005:
                raise ValueError('Unverified final close')
            s.once(path, x[['Open','Close','Volume']].to_csv(lineterminator='\n').encode())
        x = pd.read_csv(path,index_col=0,parse_dates=True)
        if str(x.index[-1].date()) != s.END or not np.isclose(x.Close.iloc[-1],final.loc[ticker[:-3],'ClsPric'],atol=.005,rtol=0):
            raise ValueError('Unexpected last session')
        info['instruments'][symbol] = dict(ticker=ticker,isin=isin,sha=s.digest(path),rows=len(x))
        print(ticker,len(x),x.index[0],x.index[-1])
    s.once(MANIFEST,s.encode(info))
    print('Manifest',s.digest(MANIFEST))


if __name__=='__main__':
    collect()
