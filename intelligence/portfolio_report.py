"""Dated portfolio comparison for both existing stock lists. No orders or state changes."""
import argparse
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
import json
import sqlite3

from backtesting.rotation import Costs
from config import ROOT, WATCHLIST, ADDITIONAL, EXPANDED
from data.market import from_csv, ist_now
from data.snapshot import PATH, quotes
from intelligence.portfolio import validate
from risk.manager import Settings
from strategies.rotation import Panel, ROTATIONS, SLOTS

GROUPS = {'Starter 10': WATCHLIST, 'Additional 15': ADDITIONAL}


def build(frames, retrieved):
    cfg = Settings()
    all_data = Panel(frames)
    if set(all_data.symbols)!=set(EXPANDED):
        raise ValueError('Both stock lists are required.')
    out = dict(version='3.2',retrieved=retrieved,settings=asdict(cfg),costs=asdict(Costs.for_settings(cfg)),
               slots=SLOTS,groups=GROUPS,histories={k:sha256(f.to_csv().encode()).hexdigest() for k,f in frames.items()},
               comparisons={})
    for group,symbols in GROUPS.items():
        market = Panel({s:frames[s] for s in symbols})
        out['comparisons'][group] = {s:validate(market,cfg,s) for s in ROTATIONS}
    return out


def render(report):
    results = report['comparisons']
    first = next(iter(next(iter(results.values())).values()))
    c, latest = first['continuous'], first['blocks'][-1]
    total = sum(len(group) for group in results.values())
    passed = sum(row['passed'] for group in results.values() for row in group.values())
    lines = [
        '# Portfolio review · TradeIQ V3.2', '',
        f"Yahoo Finance adjusted daily histories retrieved {report['retrieved']}. Each simulation starts with ₹100,000.", '',
        f"**{passed} of {total} strategy and universe combinations passed all research checks.** These are historical simulations. The latest dates overlap previously examined data. The second list tests other stocks over the same markets and dates.", '',
        f"## Continuous test · {c['start']} to {c['end']}", '',
        'Total returns cover 2,016 sessions. Annualized returns use elapsed calendar days. The cash-scaled comparison invests the strategy’s average exposure in a passive, equal-weight basket at inception. It uses hindsight. Whole-share rounding can reduce the amount invested. Cash earns no interest.', '',
        '| List | Strategy | Net | Annualized | At double costs | Cash-scaled basket | Full basket | Max drawdown | Avg invested | Trades | Modeled costs |',
        '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for group, strategies in results.items():
        for name,r in strategies.items():
            v = r['continuous']
            lines.append(f"| {group} | {name} | {v['net_pct']:+.2f}% | {v['annualized_pct']:+.2f}% | {r['stress']['net_pct']:+.2f}% | {v['matched_pct']:+.2f}% | {v['passive_pct']:+.2f}% | {v['max_dd_pct']:.2f}% | {v['exposure_pct']:.2f}% | {v['trades']} | ₹{v['costs']:,.0f} |")
    lines += ['',f"## Latest separate test · {latest['start']} to {latest['end']}",'',
              'Each 504-session block resets cash and holdings. The continuous test above includes these sessions. Their results are not independent.', '',
              '| List | Strategy | Net | Double costs | Cash-scaled basket | Drawdown | Trades | Result |',
              '|---|---|---:|---:|---:|---:|---:|---|']
    for group, strategies in results.items():
        for name,r in strategies.items():
            v = r['blocks'][-1]
            verdict = 'Research pass' if r['passed'] else 'Paper only'
            lines.append(f"| {group} | {name} | {v['net_pct']:+.2f}% | {v['stress_pct']:+.2f}% | {v['matched_pct']:+.2f}% | {v['max_dd_pct']:.2f}% | {v['trades']} | {verdict} |")
    lines.extend(['','## Requirements that were not met',''])
    for group, strategies in results.items():
        for name,r in strategies.items():
            failures = [reason for reason,ok in r['checks'].items() if not ok]
            lines.append(f"- **{group} · {name}** — " + '. '.join(failures or ['No failed checks']) + '.')
    lines.extend(['','## Test assumptions','',
        'The first 252 bars or more warm up the indicators. New positions are ranked at the first trading close of a week. Modeled orders wait for the next open. Protective stops can be triggered on the entry day. Each test liquidates all remaining positions at the final close. There is no leverage, no interest and no reinvestment of outside cash.', '',
        'The simulation limits new trades to 0.5% initial risk and 20% allocation per stock, four holdings, a 2% original-capital risk budget across positions and a 10% drawdown halt. Large gaps can exceed these limits. Entry and exit each include 15 bps estimated charges and 5 bps slippage, with an additional ₹15 per sale. The stress run doubles all three costs and recomputes sizes and fills.', '',
        'The two lists are fixed from the project’s existing watchlists. Present-day membership, corporate actions, delistings, stale observations and price revisions can distort historical results. No broker fill record validates these estimates. The score is a research filter and does not measure the probability of future profit.', '',
        '## Priorities before relying on the agent','',
        '1. Keep the rules frozen and collect forward paper fills, rejections, realized costs and missed sessions. Compare against a passive reference over identical dates.',
        '2. Reconcile slippage and fees against contract notes by trade size. Add point-in-time constituents, delisted stocks and an exchange session calendar.',
        '3. Evaluate any lower-turnover alternative on new dates and a separate universe with the same risk budget. Retain cash as a valid outcome.'])
    return '\n'.join(lines)+'\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--snapshot',action='store_true',help='Use the existing local ten-year Yahoo snapshot.')
    args = parser.parse_args()
    if args.snapshot:
        with closing(sqlite3.connect(PATH)) as db:
            rows = db.execute("SELECT symbol,fetched,data FROM prices WHERE period='10y'").fetchall()
        frames = {s:from_csv(blob) for s,_,blob in rows if s in EXPANDED}
        retrieved = ', '.join(sorted({stamp for s,stamp,_ in rows if s in EXPANDED}))
    else:
        frames,errors,saved,retrieved = quotes(EXPANDED,'10y')
        if errors or saved:
            raise RuntimeError('Incomplete fresh history. Retry later or use --snapshot for a labeled cached study.')
    report = build(frames,retrieved)
    report['cached'] = args.snapshot
    path = ROOT/'reports'/f'portfolio-{ist_now():%Y-%m-%d-%H%M%S}'
    path.parent.mkdir(exist_ok=True)
    path.with_suffix('.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    path.with_suffix('.md').write_text(render(report),encoding='utf-8')
    print(path.with_suffix('.md'))


if __name__ == '__main__':
    main()
