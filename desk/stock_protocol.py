"""Registration and provenance for the stock scanner evaluation."""
from pathlib import Path
import json
import hashlib
import pandas as pd
from config import ROOT
from desk.v52_data import GROUPS
from desk.service import CACHE
from data.market import ist_now

DIR = CACHE/'stock-validation'
PLAN = ROOT/'reports'/'stock-validation-plan.json'
RESULT = PLAN.with_name('stock-validation-results.json')
DATA = DIR/'prices.csv.gz'
SEAL = DIR/'inputs.json'
ETF = 'NIFTYBEES.NS'
COLUMNS = ['Open','High','Low','Close','Volume']
FILES = ['desk/stock_plans.py','desk/stock_protocol.py','desk/v51.py','desk/engine.py','desk/model.py',
         'desk/v52.py','strategies/indicators.py','risk/charges.py']


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exclusive(path, value):
    with path.open('x', encoding='utf8') as out:
        json.dump(value, out, allow_nan=False, indent=2)


def register():
    seen = set()
    inventory = {}
    for path in sorted(CACHE.rglob('*.csv.gz')):
        if DIR in path.parents:
            continue
        raw = pd.read_csv(path, usecols=['Symbol','Date'])
        early = sorted(raw.loc[raw.Date<'2013-01-01','Symbol'].unique())
        inventory[str(path.relative_to(ROOT))] = dict(hash=digest(path), early=early)
        seen.update(early)
    for path in (ROOT/'data'/'private').glob('*-*.NS.csv'):
        seen.add(path.name.split('-',1)[1][:-4])
    names = {s:sector for group,basket in GROUPS.items() if group!='Original'
             for s,sector in basket.items() if s not in seen}
    assert len(names)>=40
    DIR.mkdir(exist_ok=True)
    exclusive(PLAN, dict(registered=ist_now().isoformat(), files={f:digest(ROOT/f) for f in FILES},
        candidates=names, inventory=inventory, current=GROUPS['Original'],
        source='Yahoo Finance NSE daily adjusted OHLC and volume, 2005-01-01 through 2012-12-31. No previous bars in the inventoried stock price files. NIFTYBEES benchmark may overlap. Survivors from previously defined baskets. No synthetic fills or performance filtering.',
        panels='In listed order take first 32 with valid and positive volume bars on at least 99.5% of common trading dates from Jan 2005 through 2012. Second disjoint 32 if available from Jan 2007. If short, use 99%, then 98%, then 97%, in that order. Within threshold prefer coverage if union of gaps exceeds 3%. Calendar = dates with at least half the candidates trading. Require >=97% aligned sessions per study, no backfill. Report all omissions. Original watchlist from latest recorded snapshot is a separate reused-data diagnostic.',
        windows='Primary 2008-12 and optional secondary 2010-12, also separate calendar years with cash reset. Current group 2020-25 and incomplete 2026 separately. First trade on first common open in each window with prior close data. Never refit to outcomes.',
        strategy='Daily RANK + decide like stock_plans.screen with Rs 100000. Freeze a new basket only while flat, since UI assumes no holdings. No stacking. Official next open inside band only, skip calendar gaps >5 days or missing scheduled rows. Fixed stop and target, overnight gap at open, stop first if ambiguous, 42 sessions including entry, final close liquidation. Cash earns zero. Also test continuous stock portfolio using identical filters on unreserved capital with existing holdings and 2% aggregate risk.',
        benchmark='Equal cash sleeves for the same 32 names buy at first open, residual cash idle, and separately NIFTYBEES. Whole shares. Net liquidation at final close, daily equity drawdown from starting cash. Same dates, budgets and fee conventions.',
        costs='Existing Delivery and FundCosts, 5 bp impact per side, brokerage zero, taxes, exchange and regulatory fees, GST, stamp duty, DP. Double costs stress on same orders. Personal income tax and account overhead excluded.',
        criterion='Consistent requires profit, higher return and smaller maximum drawdown versus both controls overall and in every complete annual window at both cost levels. Report joint wins and separate counts. No promotion.',
        forward='Dashboard only. First new verified stock close after registration starts flat at 100000, freeze the signal for next open. No late new entries. Separate receipts, flat-only strategy and both controls.'))
    print(len(names),digest(PLAN))


def registered():
    doc=json.loads(PLAN.read_text())
    if doc['files'] != {f:digest(ROOT/f) for f in FILES}:
        raise ValueError('Stock strategy or registration changed.')
    return doc


if __name__=='__main__':
    register()
