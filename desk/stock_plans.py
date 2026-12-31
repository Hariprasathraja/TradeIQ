"""Independent, read-only NSE watchlist. No order queue and no simulated fills."""
from hashlib import sha256
import numpy as np
import pandas as pd

from desk import v52_forward as source, v67_feed as feed
from desk.engine import Limits, decide, new
from desk.v51 import EntryView, HORIZON, RANK
from data.market import ZONE


def archive_path(day):
    return feed.DIR / f'BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'


def exchange_check(panel, day):
    """Read only the pinned NSE file collected by existing dashboard monitors."""
    path = archive_path(day)
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != path.with_suffix('.sha256').read_text().strip():
        raise ValueError('Exchange archive changed.')
    frame = feed.parse(raw, day)
    differences = 0
    for j, symbol in enumerate(panel.names):
        _, _, bar = feed.official(frame, symbol)
        observed = [x[-1, j] for x in (panel.o, panel.h, panel.l, panel.c)]
        if not np.allclose(observed, bar[:4], rtol=0, atol=.005) or panel.v[-1, j] <= 0:
            raise ValueError('Price mismatch or missing volume.')
        differences += int(panel.v[-1, j] != bar[4])
    return differences


def verified(day, book):
    if not book or book['last'] != str(day.date()) or not source.DAILY.exists():
        raise ValueError('Daily review pending.')
    source.forward_evidence.verify(book)
    if book['halted'] or book['sat']['halted']:
        raise ValueError('Account paused.')
    market = source.snapshot()
    if (market.p.dates[-1] != day or market.p.names != list(source.UNIVERSE)
            or source.version(market) != book['version']
            or market.data_id != book['observations'][-1]['data']):
        raise ValueError('Stock review and prices disagree.')
    return market, exchange_check(market.p, day)


def screen(market, budget):
    """Size one hypothetical all-cash basket using the daily selection variant."""
    cfg = Limits(capital=budget)
    state = new(cfg)
    i = len(market.p.dates) - 1
    regime = market.p.regime(i)
    rows = decide(EntryView(market.model, RANK, state), i, state, cfg.costs(), commit=False)
    for row in rows:
        row.pop('scenario', None)  # Never expose the unfiltered what-if price levels.
    plans = [row['plan'] for row in rows if row['plan']]
    return dict(rows=rows, regime=regime, budget=budget,
                per_stock=cfg.risk * (.5 if regime == 'Defensive' else 1),
                amount=sum(p['basis'] for p in plans), loss=sum(p['loss'] for p in plans))


def timed(scan, day, stamp):
    now = pd.Timestamp(stamp).tz_convert(ZONE)
    if feed.latest(now) != day:
        raise ValueError('Waiting for the latest close.')
    sessions = feed.dates_between(day, day + pd.Timedelta(days=95))
    if sessions[0] != day or (sessions[1] - day).days > 5:
        raise ValueError('Check the trading calendar.')
    cutoff = sessions[1].tz_localize(ZONE) + pd.Timedelta(hours=9)
    # Pre-open cutoff is deliberately earlier than regular trading. Never roll a plan forward.
    expired = now >= cutoff
    return dict(scan, day=day, entry=sessions[1], exit=sessions[HORIZON], expired=expired,
                active=[] if expired else [r['plan'] for r in scan['rows'] if r['plan']])
