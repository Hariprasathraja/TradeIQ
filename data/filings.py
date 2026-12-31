"""Current issuer disclosures and upcoming meetings, kept out of historical rankings."""
from concurrent.futures import ThreadPoolExecutor
import re
from urllib.parse import urlsplit
import pandas as pd
import requests
from data.market import ist_now, ticker

FEEDS = {'Filings':'corporate-announcements', 'Meetings':'event-calendar'}
HOSTS = {'www.nseindia.com','www.nseindia.in','nsearchives.nseindia.in','nsearchives.nseindia.com'}
TAGS = {
    'Earnings':r'financial results?|quarterly results?|\bresults?\b|earning',
    'Capital action':r'dividend|bonus|split|buyback|buy.back|allotment|rights issue',
    'Governance':r'resignation|auditor|fraud|penalty|litigation|default|regulatory action',
    'Business update':r'acquisition|merger|demerger|contract|order received',
}


def official(url):
    try:
        parsed = urlsplit(url or '')
        return bool(parsed.scheme=='https' and parsed.netloc.lower() in HOSTS and parsed.path.startswith('/')
                    and not re.search(r'[\s\\]',url))
    except (ValueError,TypeError):
        return False


def disclosures(symbol, feed, items, now):
    rows = []
    for item in items:
        if not isinstance(item,dict) or item.get('symbol') != symbol:
            continue
        meeting = feed=='Meetings'
        if meeting:
            raw, subject, text = item.get('date'), item.get('purpose'), item.get('bm_desc')
        else:
            raw = item.get('exchdisstime') or item.get('an_dt')
            subject, text = item.get('desc'), item.get('attchmntText')
        day = pd.to_datetime(raw,format='mixed',dayfirst=True,errors='coerce')
        if pd.isna(day) or not (subject or text):
            continue
        if day.tzinfo:
            day = day.tz_convert('Asia/Kolkata').tz_localize(None)
        if meeting and day < now.normalize() or not meeting and day > now:
            continue
        body = ' · '.join(str(x).strip() for x in (subject,text) if x)
        tags = [tag for tag,pattern in TAGS.items() if re.search(pattern,body,re.I)]
        attachment = item.get('attchmntFile')
        rows.append({'Date IST':day,'Type':', '.join(tags) or 'Other','Disclosure':body[:750],
                     'NSE file':attachment if official(attachment) else None})
    return sorted(rows,key=lambda x:x['Date IST'],reverse=feed=='Filings')


def exchange(symbol):
    name = ticker(symbol)
    if not name.endswith('.NS'):
        raise ValueError('NSE disclosures require an NSE ticker.')
    now = ist_now().tz_localize(None)
    def fetch(feed):
        try:
            response = requests.get('https://www.nseindia.com/api/'+FEEDS[feed],
                                    params={'index':'equities','symbol':name[:-3]},
                                    headers={'User-Agent':'TradeIQ/4 local research','Accept':'application/json'},
                                    timeout=15)
            if not official(response.url) or response.status_code != 200:
                return None
            items = response.json()
            if not isinstance(items,list):
                return None
            return disclosures(name[:-3],feed,items,now)
        except (requests.RequestException,TypeError,ValueError):
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = dict(zip(FEEDS,pool.map(fetch,FEEDS)))
    result['checked'] = now
    return result


def income(symbol):
    """Provider fundamentals are indicative. Compare matching fiscal quarters only."""
    import yfinance as yf
    frame = yf.Ticker(ticker(symbol)).quarterly_income_stmt
    if frame.empty:
        raise ValueError('No quarterly statement available.')
    frame = frame.sort_index(axis=1,ascending=False)
    frame = frame.loc[:,frame.columns <= ist_now().tz_localize(None)]
    latest = frame.columns[0]
    year = next((t for t in frame.columns if 355 <= (latest-t).days <= 375),None)
    rows = []
    for k in ('Total Revenue','Operating Income','Net Income','Diluted EPS'):
        if k not in frame.index:
            continue
        new = frame.loc[k,latest]
        old = frame.loc[k,year] if year is not None else None
        if pd.isna(new):
            continue
        growth = 100*(new/old-1) if pd.notna(old) and old>0 else None
        rows.append({'Statement item':k,'Latest':new,'Prior year':old,'YoY %':growth})
    if not rows:
        raise ValueError('No usable statement items.')
    return latest, year, rows
