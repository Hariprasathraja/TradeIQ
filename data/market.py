"""Daily OHLCV sources. Synthetic demo data never represents an actual stock."""
import hashlib
import re
from io import BytesIO
import numpy as np
import pandas as pd

COLUMNS = ['Open', 'High', 'Low', 'Close', 'Volume']
INDICES = {'^NSEI': 'NIFTY 50', '^BSESN': 'SENSEX', '^NSEBANK': 'NIFTY Bank'}
ZONE = 'Asia/Kolkata'


def ticker(value):
    symbol = value.strip().upper()
    if '.' not in symbol:
        symbol += '.NS'
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9&.\-]{0,23}\.(NS|BO)', symbol):
        raise ValueError('Enter an Indian equity such as RELIANCE.NS or 500325.BO.')
    return symbol


def universe(raw, limit=20):
    symbols = list(dict.fromkeys(ticker(s) for s in re.split(r'[,\s]+', raw) if s))
    if not 1 <= len(symbols) <= limit:
        raise ValueError(f'Enter 1–{limit} distinct tickers.')
    return symbols


def ist_now():
    return pd.Timestamp.now(tz=ZONE)


def cutoff(now=None):
    """Exclusive daily cutoff. Allow a buffer for closing data on normal weekdays."""
    local = ist_now() if now is None else pd.Timestamp(now)
    if local.tzinfo:
        local = local.tz_convert(ZONE).tz_localize(None)
    include = local.weekday() < 5 and local.hour >= 17
    return local.normalize() + pd.Timedelta(days=int(include))


def behind(last, now=None):
    # Weekday approximation deliberately errs on the side of caution on holidays.
    expected = cutoff(now) - pd.offsets.BDay(1)
    return pd.Timestamp(last).normalize() < expected

def normalize(frame):
    frame = frame.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = frame.columns.get_level_values(0)
    if not set(COLUMNS).issubset(frame.columns) or frame.columns.duplicated().any():
        raise ValueError('Expected one symbol with OHLCV columns.')
    frame = frame[COLUMNS].apply(pd.to_numeric, errors='coerce')
    frame.index = pd.to_datetime(frame.index, errors='coerce')
    if frame.index.tz is not None:
        frame.index = frame.index.tz_localize(None)
    frame.index = frame.index.normalize()
    frame = frame.loc[~frame.index.isna()].sort_index()
    frame = frame.loc[~frame.index.duplicated(keep='last')].replace([np.inf, -np.inf], np.nan).dropna()
    valid = ((frame[['Open','High','Low','Close']] > 0).all(axis=1) &
             (frame.High >= frame[['Open','Low','Close']].max(axis=1)) &
             (frame.Low <= frame[['Open','High','Close']].min(axis=1)) & (frame.Volume >= 0))
    frame = frame.loc[valid]
    if len(frame) < 60:
        raise ValueError('Need at least 60 valid daily candles.')
    return frame

def demo_data(symbol, days=420):
    seed = int(hashlib.sha256(symbol.encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    t = np.arange(days)
    close = (150 + seed % 600) * np.exp(np.cumsum(.0005 + .005*np.sin(t/21) + rng.normal(0,.012,days)))
    op = np.r_[close[0], close[:-1]] * np.exp(rng.normal(0,.003,days))
    high = np.maximum(op,close)*(1+rng.uniform(.002,.02,days))
    low = np.minimum(op,close)*(1-rng.uniform(.002,.02,days))
    return normalize(pd.DataFrame(dict(Open=op,High=high,Low=low,Close=close,Volume=rng.integers(100000,1500000,days)),index=pd.bdate_range(end='2025-12-31',periods=days)))

def completed(raw, now=None):
    frame = normalize(raw)
    frame = frame.loc[frame.index < cutoff(now)]
    if len(frame) < 60:
        raise ValueError('Need 60 completed candles before the daily cutoff.')
    return frame


def from_csv(content, now=None):
    if len(content) > 4_000_000:
        raise ValueError('Upload a daily CSV under 4 MB.')
    frame = pd.read_csv(BytesIO(content))
    frame.columns = frame.columns.str.strip().str.title()
    if set(frame.columns) != {'Date', *COLUMNS} or frame.columns.duplicated().any():
        raise ValueError('Expected Date, Open, High, Low, Close, Volume for one symbol.')
    dates = pd.to_datetime(frame.pop('Date'), format='%Y-%m-%d')
    if dates.isna().any() or dates.duplicated().any():
        raise ValueError('Every row must have a unique date in YYYY-MM-DD format.')
    frame.index = dates
    if len(normalize(frame)) != len(frame):
        raise ValueError('Invalid OHLCV row. Check prices, volume and missing values.')
    return completed(frame, now)


def historical_many(symbols, period='2y', now=None):
    """One provider batch. Never substitute one symbol or a synthetic series for another."""
    import yfinance as yf
    names = list(dict.fromkeys(s if s in INDICES else ticker(s) for s in symbols))
    if not names or period not in ('1y', '2y', '5y', '10y'):
        raise ValueError('Invalid symbols or period.')
    stamp = ist_now() if now is None else now
    raw = yf.download(names, period=period, interval='1d', auto_adjust=True, progress=False,
                      group_by='ticker', threads=min(4, len(names)), multi_level_index=True, timeout=12)
    frames, errors = {}, {}
    for name in names:
        try:
            if raw is None or raw.empty:
                raise ValueError('No provider response. Check your connection or retry later.')
            if isinstance(raw.columns, pd.MultiIndex):
                single = raw[name]
            elif len(names) == 1:
                single = raw
            else:
                raise ValueError('Missing ticker labels in response.')
            frames[name] = completed(single, stamp)
        except (KeyError, ValueError, TypeError) as exc:
            errors[name] = f'{name} unavailable. {exc}'
    return frames, errors


def historical(symbol, period='2y'):
    name = ticker(symbol)
    frames, errors = historical_many([name], period)
    if name in errors:
        raise ValueError(errors[name])
    return frames[name]


def intraday(symbol):
    """Unadjusted reference bars for display only, never used by the daily engines."""
    import yfinance as yf
    raw = yf.Ticker(ticker(symbol)).history(period='5d', interval='5m', auto_adjust=False,
                                           actions=False, timeout=12)
    if raw.empty or raw.index.tz is None:
        raise ValueError('No timestamped intraday data returned.')
    raw = raw[COLUMNS].tz_convert(ZONE).sort_index()
    raw = raw.loc[~raw.index.duplicated(keep='last')].replace([np.inf, -np.inf], np.nan).dropna()
    raw = raw.loc[(raw.index + pd.Timedelta(minutes=5) <= ist_now()) &
                  (raw.Low > 0) & (raw.Volume >= 0) &
                  (raw.High >= raw[['Open', 'Close', 'Low']].max(axis=1)) &
                  (raw.Low <= raw[['Open', 'Close']].min(axis=1))]
    if raw.empty:
        raise ValueError('No complete five-minute bars available.')
    return raw.loc[raw.index.date == raw.index[-1].date()]

def research_context(symbol):
    """Optional current provider snapshot, never used in historical simulation."""
    import yfinance as yf
    ticker = yf.Ticker(symbol)
    result = {'fundamentals': {}, 'headlines': [], 'errors': []}
    try:
        info = ticker.info or {}
        for key in ['marketCap','trailingPE','forwardPE','priceToBook','revenueGrowth','profitMargins','debtToEquity','freeCashflow','totalRevenue','currency']:
            val = info.get(key)
            if isinstance(val,(int,float,str)) and not isinstance(val,bool):
                if not isinstance(val,float) or np.isfinite(val): result['fundamentals'][key] = val
    except Exception as exc:
        result['errors'].append(f'Fundamentals unavailable: {type(exc).__name__}')
    try:
        for article in (ticker.news or [])[:8]:
            c = article.get('content') or article
            title = c.get('title')
            url = (c.get('canonicalUrl') or {}).get('url') or c.get('link','')
            if title:
                result['headlines'].append({'title':str(title)[:500], 'date':str(c.get('pubDate') or c.get('providerPublishTime') or ''), 'url':str(url)})
    except Exception as exc:
        result['errors'].append(f'News unavailable: {type(exc).__name__}')
    return result
