"""Timestamped read-only basket quotes. No substitution across dates or sources."""
import math
import pandas as pd

from data.broker import _get
from data.market import ist_now, ZONE
from intelligence.hybrid import BASKETS
from intelligence.v4_run import STORE

YAHOO = 'Yahoo Finance · 5 min'
KITE = 'Kite · quotes'


def local(stamp):
    t = pd.Timestamp(stamp)
    return t.tz_localize(ZONE) if t.tzinfo is None else t.tz_convert(ZONE)


def row(name, stamp, opening, price):
    if not all(math.isfinite(x) and x>0 for x in [price,opening]):
        raise ValueError('Invalid open or last price.')
    return dict(symbol=name,asof=stamp.isoformat(),opening=float(opening),price=float(price),
                change=float(100*(price/opening-1)))


def intraday_row(name,df,now):
    if df.index.tz is None:
        raise ValueError('Intraday bars require an explicit timezone.')
    df = df.tz_convert(ZONE).sort_index().dropna(subset=['Open','Close','Volume'])
    df = df.between_time('09:15','15:25')
    df = df[df.index+pd.Timedelta(minutes=5)<=now]
    if df.empty:
        raise ValueError('No finished bar.')
    today = df[df.index.date==df.index[-1].date()]
    if today.index[0].strftime('%H:%M')!='09:15':
        raise ValueError('Incomplete opening data.')
    # Yahoo often reports zero volume in the first interval. Keep its published
    # open as a reference only and require a positive-volume bar for the mark.
    recent = today[today.Volume>0]
    if recent.empty:
        raise ValueError('No confirmed traded price.')
    return row(name,recent.index[-1]+pd.Timedelta(minutes=5),today.Open.iloc[0],recent.Close.iloc[-1])


def fetch(key,source=YAHOO):
    names = list(BASKETS[key])
    now = ist_now()
    if source==KITE:
        data = _get('/quote',{'i':['NSE:'+s[:-3] for s in names]})
    elif source==YAHOO:
        import yfinance as yf
        data = yf.download(names,period='5d',interval='5m',auto_adjust=False,ignore_tz=False,
                           group_by='ticker',progress=False,threads=4,multi_level_index=True,timeout=15)
    else:
        raise ValueError('Choose a supported source.')
    rows,missing = [],[]
    for s in names:
        try:
            if source==YAHOO:
                r = intraday_row(s,data[s],now)
            else:
                q = data['NSE:'+s[:-3]]
                stamp = local(q.get('last_trade_time') or q['timestamp'])
                if pd.isna(stamp) or stamp>now:
                    raise ValueError('Invalid broker timestamp.')
                r = row(s,stamp,q['ohlc']['open'],q['last_price'])
            rows.append(r)
        except (ValueError,TypeError,KeyError,IndexError):
            missing.append(s)
    if not rows:
        raise ValueError('No valid quotes. Try again during market hours.')
    return dict(key=key,source=source,retrieved=ist_now().isoformat(),rows=rows,missing=missing)


def synchronized(snap,now):
    rows = snap['rows']
    if len(rows)!=len(BASKETS[snap['key']]) or {r['symbol'] for r in rows} != set(BASKETS[snap['key']]):
        return False
    stamps = [local(r['asof']) for r in rows]
    now = local(now)
    if any(t.date()!=now.date() or t>now for t in stamps):
        return False
    end = now.normalize()+pd.Timedelta(hours=15,minutes=30)
    return min(now,end)-min(stamps)<=pd.Timedelta(minutes=15) and max(stamps)-min(stamps)<=pd.Timedelta(minutes=5)


def archive_path(key):
    return STORE/f'blend-quotes-{key}.json'


if __name__=='__main__':
    from intelligence.v4_run import save
    for key in BASKETS:
        snap = fetch(key)
        print(key,len(snap['rows']),snap['missing'],snap['retrieved'],snap['rows'][:2])
        if synchronized(snap,ist_now()):
            save(archive_path(key),snap)
