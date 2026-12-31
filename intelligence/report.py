"""Generate a reproducible, dated starter-universe review without using a portfolio."""
from dataclasses import asdict
import json
from config import ROOT, WATCHLIST
from data.market import historical_many, ist_now
from intelligence.lab import experiment
from risk.manager import Settings


def render(report):
    results = report['results']
    passed = sum(r['research_gate'] for r in results.values())
    n = sum(len(r['selected']) for r in results.values())
    lines = [
        '# Strategy lab V4 · Indian equity starter watchlist', '',
        f"Generated {report['retrieved']} from Yahoo Finance adjusted daily prices via yfinance.", '',
        f"**{passed} of {len(results)} stocks passed the research gate.** The lab evaluated {n} chronological test windows across the watchlist. Each row shows only the last 126-session holdout.", '',
        'The selection process can choose cash. A positive return alone does not qualify a strategy, and passing the gate would not demonstrate future profitability.', '',
        '| Symbol | Holdout dates | Selected | Net return | Buy and hold | Max drawdown | Trades closed | Gate |',
        '|---|---|---|---:|---:|---:|---:|---|',
    ]
    for symbol,r in results.items():
        h = r['holdout']
        gate = 'Pass' if r['research_gate'] else 'Abstain'
        lines.append(f"| {symbol} | {h['start']} to {h['end']} | {h['strategy']} | {h['return_pct']:+.2f}% | {h['buy_hold_pct']:+.2f}% | {h['max_drawdown_pct']:.2f}% | {h['closed_trades']} | {gate} |")
    lines.extend(['','## Reasons for abstaining',''])
    for symbol,r in results.items():
        if r['failed_checks']:
            lines.append(f"- **{symbol}** — " + '. '.join(r['failed_checks']) + '.')
    lines.extend(['','## Reading the results','',
        'The lab compares two single-stock strategies using five years of history. It selects using only the prior 252 sessions and tests on the next 126. Each window begins with ₹100,000 and no holdings. The final holdout stays out of its own training set.', '',
        'Training must qualify at normal and double costs. Ranking penalizes drawdowns and small samples. The gate requires two earlier active windows, six closed trades in total and positive sums of independent returns at both cost levels. The holdout needs three closed trades, a profit factor above one, positive returns and no remaining positions at both cost levels.', '',
        'The simulation uses a 0.5% risk budget, 20% allocation limit, two ATR stop distance, 2× gross reward multiple and 10% drawdown halt. It assumes 10 basis points in fees and five in slippage on each side. Trades use the next open. Gaps can lead to larger losses.', '',
        'Buy and hold deploys as much initial capital as whole shares allow, then sells at the final close with costs. The strategy marks remaining holdings at close without exit costs. The two methods carry different exposure. These independent results cannot be added as portfolio returns.', '',
        'Prices may be revised, and the present-day watchlist introduces selection bias. Repeated tuning after seeing these outcomes weakens the holdout test. No trades were placed.'])
    return '\n'.join(lines)+'\n'


def main():
    cfg = Settings()
    frames, errors = historical_many(WATCHLIST,'5y')
    if errors:
        raise RuntimeError(f'Incomplete price history. {errors}')
    stamp = ist_now()
    report = dict(retrieved=stamp.strftime('%d %b %Y, %H:%M IST'),settings=asdict(cfg),
                  train=252,test=126,minimum=3,optimize=False,
                  results={s:experiment(frames[s],cfg) for s in WATCHLIST})
    directory = ROOT/'reports'
    directory.mkdir(exist_ok=True)
    path = directory / f'strategy-lab-{stamp:%Y-%m-%d-%H%M%S}'
    path.with_suffix('.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    path.with_suffix('.md').write_text(render(report),encoding='utf-8')
    print(path.with_suffix('.md'))


if __name__ == '__main__':
    main()
