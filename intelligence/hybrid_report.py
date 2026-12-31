"""Render the signed-off study inputs, returns and a separate intraday demonstration."""
import json
import pandas as pd
from data.hybrid_quotes import archive_path
from intelligence.hybrid_run import PLAN, RESULT, digest
from paper_trading.hybrid import frozen_market, preview
from strategies.v4 import RIDGE, STABLE, PASSIVE
from strategies.hybrid import HYBRID


def export():
    data = json.loads(RESULT.read_text(encoding='utf8'))
    protocol = json.loads(PLAN.read_text(encoding='utf8'))
    if data['plan']!=digest(PLAN):
        raise ValueError('Protocol mismatch.')
    rows = [
        '# TradeIQ V4.1 · Ridge + resilience', '',
        '**Drawdowns improved against Adaptive ridge in both baskets. Consistent outperformance failed.** The blend beat passive in five of twelve reset windows, two on A and three on B. Over the continuous period it trailed buy and hold on A and led on B. Downside resilience alone earned more over the full period on both lists.', '',
        '## Continuous test from 1 January 2016 to 14 December 2026', '',
        'Each portfolio started with ₹100,000. Net returns include modeled costs and liquidation at the final close. Max drawdown is the largest daily close-to-close peak-to-trough decline. Annualized returns use elapsed calendar time.', '',
        '| Basket | Portfolio | Net | Annual | Max drawdown | Double costs | Invested | Orders | Costs |',
        '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for k,r in data['runs'].items():
        for name,m in r['blocks'][0]['metrics'].items():
            rows.append(f"| {k} | {name} | {m['net']:+.2f}% | {m['annual']:+.2f}% | {m['drawdown']:.2f}% | {m['stress']:+.2f}% | {m['exposure']:.1f}% | {m['orders']} | ₹{m['costs']:,.2f} |")
    rows.extend(['','## Reset windows','',
        'The accounts restart in each row. The final window covers a partial year. The two baskets share calendar dates. The twelve comparisons therefore do not represent twelve independent market cycles.', '',
        '| Basket | Start | End | Passive | Ridge | Resilience | Blend | Blend less passive | At double costs |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|'])
    for k,r in data['runs'].items():
        for b in r['blocks'][1:]:
            m = b['metrics']
            results = ' | '.join(f"{m[s]['net']:+.2f}%" for s in (PASSIVE,RIDGE,STABLE,HYBRID))
            diff = [m[HYBRID][v]-m[PASSIVE][v] for v in ('net','stress')]
            rows.append(f"| {k} | {b['start']} | {b['end']} | {results} | {diff[0]:+.2f} pp | {diff[1]:+.2f} pp |")
    rows.extend(['','## Evidence and limits','',
        f"Local protocol locked {protocol['locked_ist']} before downloading the 32 price histories. Both baskets were chosen manually from long-listed survivors. These tickers were outside the preceding research cohorts. The calendar periods overlap earlier research. The sample does not measure delisting losses. All inspected data must now be treated as seen.",'',
        'The model standardizes features within each decision date, fits ridge regression to past 63-session relative returns and downweights large residuals with Huber weights. Labels must mature before each forecast. Downside resilience receives 35% weight, rising to 65% when trailing loss reaches 6% or fewer than half the stocks are above their 200-session average.', '',
        'Each strategy holds up to six names with at most two per sector and a retention buffer. The blend reviews names every 63 sessions. Every five sessions it checks the equal-weight basket’s drawdown from its 126-session peak and market breadth. A 10% loss or at most five stocks above their 200-session average reduces target exposure to 50%. Recovery requires losses of 6% or less and at least nine stocks above average. Review delays and opening gaps can cause additional losses. Cash earns zero.', '',
        'Yahoo Finance adjusted daily prices start in 2012. Orders use the next common opening price, whole adjusted units and a drift band of 20% around target. The benchmark buys all 16 names once in equal initial rupee amounts. The blend and passive basket both pay the [modeled NSE delivery tariff](https://zerodha.com/charges/) with zero brokerage, STT, exchange fees, GST, SEBI, IPFT, stamp duty, ₹15.34 DP per stock sold per day and five basis points of one-way impact. The stress run doubles all charges. Historical tariff changes, individual taxes, subscriptions and actual execution costs remain unknown.', '',
        'Passing requires profits above zero and above passive over the continuous test and all windows, including the doubled-cost runs. Drawdown must beat ridge and be no worse than passive. The existing conservative paired bootstrap uses 2,000 circular 63-session block resamples and the 5% / 3 lower quantile of annual relative return. The common-session coverage rule permits up to 3% excluded dates with no gap over ten calendar days.', ''])
    quotes = []
    for k,r in data['runs'].items():
        failed = ', '.join(s for s,v in r['checks'].items() if not v)
        rows.extend([f"**Basket {k}** · {', '.join(r['names'])}",'',
                     f"Excluded {r['skipped']} dates including training. Annual relative lower bound {r['lower']:+.2f}%. Failed checks include {failed}.",''])
    rows.extend(['## Real quote replay on 15 December 2026','',
        'The following is a retrospective demonstration. It starts from cash with 14 December daily signals, uses Yahoo’s first five-minute opening reference and marks to the last positive-volume bar. The opening interval showed zero reported volume. The bar price can differ from the official close. Values below include assumed delivery charges at entry and hypothetical sale. This is neither a realized fill nor a same-day intraday tariff calculation.', '',
        '| Basket | Bar end IST | Portfolio | Simulated net P&L | Modeled costs |','|---|---|---|---:|---:|'])
    for key in data['runs']:
        snap = json.loads(archive_path(key).read_text(encoding='utf8'))
        q = preview(snap,frozen_market(key),snap['retrieved'])
        for s in snap['rows']:
            quotes.append(dict(basket=key,source=snap['source'],retrieved=snap['retrieved'],**s))
        for s in q['results']:
            rows.append(f"| {key} | {snap['rows'][0]['asof'][11:16]} | {s['rule']} | ₹{s['net']:+,.2f} | ₹{s['costs']:,.2f} |")
    rows.extend(['','The separate forward paper trials were initiated after the session on 15 December. The first eligible fill is at a later trading session’s open. Refresh daily observations after 17:00 IST for each basket. No broker orders are placed.', '',
        '[All 32 price observations](ridge-quotes.csv) · [Protocol](ridge-blend-plan.json) · [Complete results and fill logs](ridge-blend.json)', '',
        f"Result SHA-256 `{digest(RESULT)}`",''])
    pd.DataFrame(quotes).to_csv(RESULT.with_name('ridge-quotes.csv'),index=False)
    RESULT.with_suffix('.md').write_text('\n'.join(rows),encoding='utf8')


if __name__=='__main__':
    export()
