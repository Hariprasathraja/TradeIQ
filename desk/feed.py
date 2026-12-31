"""Snapshot of all 32 names with optional quote-level guidance and no execution."""
from data.hybrid_quotes import fetch,local,synchronized,YAHOO
from data.market import ist_now
from intelligence.hybrid import BASKETS


def snapshot(source=YAHOO):
    groups = [fetch(key,source) for key in BASKETS]
    return dict(groups=groups,requested=ist_now().isoformat(),source=source)


def signals(book,scan,rows,now,ready=True):
    by_name = {r['symbol']:r for r in rows}
    live = (ready and now.weekday()<5 and 555<=now.hour*60+now.minute<930 and
            len(scan['groups'])==len(BASKETS) and {g['key'] for g in scan['groups']}==set(BASKETS) and
            all(synchronized(g,now) for g in scan['groups']))
    quotes = [r for g in scan['groups'] for r in g['rows']]
    if quotes:
        times = [local(q['asof']) for q in quotes]
        live = live and (max(times)-min(times)).total_seconds()<=300
    pending = {q['symbol']:q for q in book['pending']}
    result = []
    for q in quotes:
        sym = q['symbol']
        msg = by_name[sym]['status']
        if not live:
            msg = 'Snapshot only'
        elif sym in book['holdings']:
            h = book['holdings'][sym]
            if book.get('exit_all') or h.get('exit_next'):
                msg = 'Exit scheduled'
            elif q['price']<=h['stop']:
                msg = 'Below stop'
            elif 'target' in h and q['price']>=h['target']:
                msg = 'Above target'
            else:
                msg = 'Holding'
        elif sym in pending:
            h = pending[sym]
            msg = 'Open in band' if h['low']<=q['opening']<=h['high'] else 'Outside band'
        result.append({'Stock':sym,'As of IST':local(q['asof']).strftime('%d %b %Y %H:%M:%S'),
                       'Last ₹':q['price'],'Open ₹':q['opening'],'Move %':q['change'],'Observation':msg})
    return result,live


if __name__=='__main__':
    from desk.service import CACHE
    import json
    scan = snapshot()
    if all(synchronized(g,ist_now()) for g in scan['groups']):
        (CACHE/'quotes.json').write_text(json.dumps(scan,allow_nan=False),encoding='utf8')
        print('Saved',scan['requested'],sum(len(g['rows']) for g in scan['groups']))
    else:
        print('Incomplete snapshot')
