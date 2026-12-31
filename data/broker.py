"""Read-only Kite Connect quotes and historical day candles. No account or order APIs."""
import math
import os
import pandas as pd
import requests
from data.market import completed, ist_now, ticker


def configured():
    return all(os.environ.get(k) for k in ('KITE_API_KEY','KITE_ACCESS_TOKEN'))


def _get(path, params):
    if not configured():
        raise ValueError('Kite session not configured for this server.')
    token = os.environ['KITE_API_KEY']+':'+os.environ['KITE_ACCESS_TOKEN']
    try:
        response = requests.get('https://api.kite.trade'+path,params=params,
                                headers={'Authorization':'token '+token,'X-Kite-Version':'3'},
                                allow_redirects=False,timeout=12)
        if response.status_code == 200:
            obj = response.json()
            if isinstance(obj,dict) and obj.get('status') == 'success':
                return obj['data']
    except (requests.RequestException,ValueError,KeyError):
        pass
    raise ValueError('Kite data unavailable. Check the session and data subscription locally.')


def market_check(symbol, now=None):
    name = ticker(symbol)
    if not name.endswith('.NS'):
        raise ValueError('Use an NSE listing for this check.')
    key = 'NSE:'+name[:-3]
    stamp = ist_now() if now is None else pd.Timestamp(now)
    if stamp.tzinfo:
        stamp = stamp.tz_convert('Asia/Kolkata').tz_localize(None)
    try:
        q = _get('/quote',{'i':key})[key]
        token = int(q['instrument_token'])
        quote = pd.Timestamp(q['timestamp'])
        if quote.tzinfo:
            quote = quote.tz_convert('Asia/Kolkata').tz_localize(None)
        price = float(q['last_price'])
        if pd.isna(quote) or quote>stamp or not math.isfinite(price) or price<=0 or token<=0:
            raise ValueError('Invalid quote or exchange timestamp.')
        params = {'from':str((stamp-pd.Timedelta(days=540)).date()),'to':str(stamp.date())}
        candles = _get(f'/instruments/historical/{token}/day',params)['candles']
        frame = pd.DataFrame([x[:6] for x in candles],columns=['Date','Open','High','Low','Close','Volume'])
        frame.index = pd.to_datetime(frame.pop('Date'),utc=True).dt.tz_convert('Asia/Kolkata')
        history = completed(frame,stamp)
        depth = q.get('depth') or {}
        def top(side):
            levels = depth.get(side) or []
            return float(levels[0]['price']) if levels else 0.
        bid, ask = top('buy'), top('sell')
        return dict(symbol=name,price=price,time=str(quote),age_min=(stamp-quote).total_seconds()/60,
                    spread_bps=10000*(ask-bid)/price if 0<bid<=ask else None,history=history)
    except (KeyError,TypeError,IndexError,OverflowError):
        raise ValueError('Broker response incomplete. No price assumed.') from None
