"""Persist decisions before their eligible session. Never invent intervening decisions."""
from copy import deepcopy
from dataclasses import asdict

import numpy as np
import pandas as pd
from autonomous.store import PortfolioStore
from backtesting.v4 import Book
from config import ROOT
from data.market import behind, cutoff, historical_many, ist_now
from data.v4 import Market, SECTORS
from risk.charges import Delivery
from strategies.v4 import Ranking, PASSIVE, RULES

KEY = 'fixed-12-v4'
BOOKS = (PASSIVE,*RULES)


def store():
    return PortfolioStore(ROOT/'database'/'v4-forward.db')


def forward(frames, observed, state=None, capital=100000., costs=Delivery()):
    stamp = pd.Timestamp(observed)
    if stamp.tzinfo:
        stamp = stamp.tz_convert('Asia/Kolkata').tz_localize(None)
    m = Market.fixed(frames)
    day = m.dates[-1]
    if day >= cutoff(stamp) or behind(day,stamp) or day.date() != stamp.date():
        raise ValueError('Observe after 17:00 IST on a trading day with all 12 completed bars.')
    if state:
        state = deepcopy(state)
        if state['names'] != m.names:
            raise ValueError('Changed universe. Forward update paused.')
        prior = pd.Timestamp(state['last'])
        if day == prior:
            return state
        if prior not in m.dates or day < prior:
            raise ValueError('Previous mark unavailable. Forward update paused.')
        pos = m.dates.get_loc(prior)
        if any(not x.loc[prior:day].index.equals(m.dates[pos:]) for x in frames.values()):
            raise ValueError('A symbol is missing a traded session. Forward update paused.')
        # Keep the same adjusted units across historical dividend/split restatements.
        factor = np.asarray(state['mark']) / m.close[pos]
        m.open = m.open * factor
        m.close = m.close * factor
        m.price = m.close
        costs = Delivery(**state['costs'])
        start = pos+1
    else:
        state = dict(names=m.names, opened=stamp.isoformat(), capital=capital, costs=asdict(costs),
                     books={rule:Book(capital,[0]*len(m.names)).snapshot() for rule in BOOKS},
                     history=[], reviews=[], delayed=0)
        start = len(m.dates)
    rank = Ranking(m)
    books = {key:Book(**data) for key,data in state['books'].items()}
    for i in range(start,len(m.dates)):
        row = dict(date=str(m.dates[i].date()))
        for rule, book in books.items():
            book.session(m,i,costs)
            row[rule] = book.nav(m.close[i])
        state['history'].append(row)
    elapsed = len(state['history'])
    for rule, book in books.items():
        if elapsed < book.next_review:
            continue
        late = elapsed - book.next_review
        state['delayed'] += int(late > 0)
        book.decide(rank,len(m.dates)-1,rule,elapsed)
        state['reviews'].append(dict(rule=rule,observed=stamp.isoformat(),late_sessions=late,
                                     selected=[m.names[j] for j in book.pending]))
    state.update(last=str(day.date()),mark=m.close[-1].tolist(),
                 books={rule:book.snapshot() for rule,book in books.items()})
    return state


def update(storage=None):
    db = storage or store()
    rev, current = db.read(KEY)
    frames, errors = historical_many(list(SECTORS),'10y')
    if errors:
        raise ValueError('Fresh history unavailable for '+', '.join(errors))
    updated = forward(frames,ist_now(),current)
    if updated != current:
        db.save(KEY,rev,updated)
    return updated


def performance(state):
    rows = []
    for rule, data in state['books'].items():
        nav = np.array([state['capital']]+[x[rule] for x in state['history']])
        passive = state['history'][-1][PASSIVE] if state['history'] else state['capital']
        rows.append({'Portfolio':rule, 'Value ₹':nav[-1], 'Net %':100*(nav[-1]/nav[0]-1),
                     'Excess pp':100*(nav[-1]-passive)/nav[0],
                     'Max drawdown %':100*(1-nav/np.maximum.accumulate(nav)).max(),
                     'Costs ₹':sum(f['charges'] for f in data['fills']),
                     'Review in sessions':None if rule==PASSIVE else data['next_review']-len(state['history'])})
    return pd.DataFrame(rows)
