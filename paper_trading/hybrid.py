"""Timestamped paper decisions and a separate one-session quote replay."""
from copy import deepcopy
import json
import numpy as np
import pandas as pd

from autonomous.store import PortfolioStore
from config import ROOT
from data.hybrid_quotes import local, synchronized
from data.market import cutoff, historical_many, ist_now
from data.v4 import Market
from intelligence.hybrid import CAPITAL, BASKETS
from intelligence.hybrid_run import FILES, PLAN, RESULT, digest
from risk.charges import Delivery
from strategies.hybrid import HybridRank, HybridBook, PORTFOLIOS, HYBRID
from strategies.v4 import PASSIVE


def store():
    return PortfolioStore(ROOT/'database'/'hybrid-forward.db')


def frozen_market(key):
    hashes = json.loads(RESULT.read_text(encoding='utf8'))['prices']
    if any(digest(FILES[s])!=hashes[s] for s in BASKETS[key]):
        raise ValueError('Saved history has changed.')
    return Market.fixed({s:pd.read_csv(FILES[s],index_col='Date',parse_dates=True)
                         for s in BASKETS[key]},BASKETS[key])


def observe(m,stamp,previous=None):
    stamp = local(stamp)
    day = m.dates[-1]
    current = str(stamp.date())
    if day>=cutoff(stamp) or (stamp.date()-day.date()).days>3:
        raise ValueError('Incomplete or stale daily history.')
    if previous is None:
        state = dict(opened=stamp.isoformat(),names=m.names,plan=digest(PLAN),reviews=[],history=[],
                     books={s:HybridBook(CAPITAL,[0]*len(m.names)).snapshot() for s in PORTFOLIOS})
        first = len(m.dates)
    else:
        if day.date()!=stamp.date() or previous['names']!=m.names or previous['plan']!=digest(PLAN):
            raise ValueError('Need a fresh same-day close and unchanged universe and protocol.')
        state = deepcopy(previous)
        if state['last']==current:
            return state
        prior = pd.Timestamp(state['last'])
        if prior not in m.dates or day<prior:
            raise ValueError('Missing previous close.')
        pos = m.dates.get_loc(prior)
        # Maintain a consistent adjusted unit across dividend and split revisions.
        factor = np.array(state['mark']) / m.close[pos]
        m = deepcopy(m)
        m.open *= factor
        m.close *= factor
        m.price = m.close
        first = pos+1
    books = {k:HybridBook(**x) for k,x in state['books'].items()}
    for i in range(first,len(m.dates)):
        session = str(m.dates[i].date())
        if session<=state['opened'][:10]:
            continue
        values = dict(date=session)
        for rule,book in books.items():
            book.session(m,i,Delivery())
            values[rule] = book.nav(m.close[i])
        state['history'].append(values)
    elapsed = len(state['history'])
    rank = HybridRank(m)
    for rule,book in books.items():
        if book.pending is not None:
            continue
        due = min(book.next_review,book.next_risk) if rule==HYBRID else book.next_review
        if elapsed<due:
            continue
        book.decide(rank,len(m.dates)-1,rule,elapsed)
        state['reviews'].append(dict(rule=rule,observed=stamp.isoformat(),data_through=str(day.date()),
                                     delayed_by=elapsed-due,defensive=book.defensive_mode,
                                     selected=[m.names[j] for j in (book.pending or [])]))
    state.update(books={s:b.snapshot() for s,b in books.items()},last=str(day.date()),mark=m.close[-1].tolist())
    return state


def update(key,db=None):
    db = db or store()
    rev, state = db.read(key)
    frames,errors = historical_many(list(BASKETS[key]),'10y')
    if errors:
        raise ValueError('Missing fresh prices. No portfolio changes made.')
    m = Market.fixed(frames,BASKETS[key])
    if state:
        prior = pd.Timestamp(state['last'])
        if any(not f.loc[prior:].index.equals(m.dates[m.dates>=prior]) for f in frames.values()):
            raise ValueError('Missing trading sessions. Paper update paused.')
    new = observe(m,ist_now(),state)
    if state!=new:
        db.save(key,rev,new)
    return new


def preview(snap,m,now):
    """Start from cash at the displayed opening reference. Never post to the forward ledger."""
    if not synchronized(snap,now):
        raise ValueError('Quotes are not current and synchronized.')
    date = local(now).tz_localize(None).normalize()
    idx = m.dates.searchsorted(date)-1
    if idx<505 or (date-m.dates[idx]).days>5:
        raise ValueError('Missing signal history before this session.')
    prices = pd.DataFrame(snap['rows']).set_index('symbol').loc[m.names]
    opens = pd.DataFrame([prices.opening.to_numpy()],index=[date],columns=m.names)
    closes = pd.DataFrame([prices.price.to_numpy()],index=[date],columns=m.names)
    day = Market(opens,closes,BASKETS[snap['key']])
    rank = HybridRank(m)
    results = []
    for rule in PORTFOLIOS:
        b = HybridBook(CAPITAL,[0]*len(m.names))
        b.decide(rank,idx,rule,0)
        selected = [m.names[j] for j in b.pending]
        b.session(day,0,Delivery())
        marked = b.nav(day.close[0])
        b.liquidate(day,0,Delivery())
        results.append(dict(rule=rule,selected=selected,defensive=b.defensive_mode,mark=marked,
                            net=b.cash-CAPITAL,costs=sum(f['charges'] for f in b.fills)))
    return dict(signal=str(m.dates[idx].date()),session=str(date.date()),results=results)


if __name__=='__main__':
    from data.hybrid_quotes import archive_path
    db = store()
    for key in BASKETS:
        snap = json.loads(archive_path(key).read_text(encoding='utf8'))
        market = frozen_market(key)
        replay = preview(snap,market,snap['retrieved'])
        print(key,[(x['rule'],round(x['net'],2)) for x in replay['results']])
        if db.read(key)[1] is None:
            observed = observe(market,ist_now())
            db.save(key,None,observed)
            print('Paper observation',observed['opened'],observed['last'])
