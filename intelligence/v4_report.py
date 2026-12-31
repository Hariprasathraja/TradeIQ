"""Human-readable rendering of the locked V4 comparison and post-test coverage audit."""
from datetime import datetime
import json
from data.delistings import SOURCE, PATH, notices, coverage
from intelligence.v4_run import LOCK, RESULT, PIT, check, digest
from intelligence.coverage_check import DIAGNOSTIC
from strategies.v4 import RULES, PASSIVE


def render():
    check()
    locked = json.loads(LOCK.read_text(encoding='utf8'))
    report = json.loads(RESULT.read_text(encoding='utf8'))
    if report['protocol'] != digest(LOCK):
        raise ValueError('The report refers to a different protocol.')
    audit = coverage(PIT,notices())
    runs = report['runs']
    when = datetime.fromisoformat(locked['locked_ist'])
    lines = [
        '# TradeIQ V4  |  Can the strategies beat buy and hold?', '',
        f"**{len(report['passed'])} of 3 strategies passed both eight-year tests. Keep the models in paper research.**", '',
        'Adaptive ridge finished ahead in six of eight two-year windows, including a window where both portfolios lost money. It lagged the full early benchmark and suffered a deeper peak-to-trough loss in both periods. Downside resilience won every early window, then lagged in three of four later windows. The results do not establish a consistently profitable strategy.', '',
        f'Rules, code hashes, symbols, costs and rejection criteria were saved locally on {when:%d %B %Y at %H:%M:%S} IST before downloading prices. This is a local record, without external timestamp certification. The first test predates the V3 data. The later period uses different tickers over dates partly examined in V3. Both are retrospective. The two periods are now research data and should not be reused as unseen tests.', '',
        '## Continuous results', '',
        'Each portfolio starts with ₹100,000. Net and stress columns show cumulative returns. Excess is the difference in percentage points from the same basket bought once. Drawdown shows the worst daily peak-to-trough fall. Costs include estimated execution impact.', '',
        '| Period | Portfolio | Net | Annualized | Excess | Double costs | Drawdown | 2y wins | Orders | Costs |',
        '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for r in runs:
        for s,m in r['blocks'][0]['metrics'].items():
            wins = str(r['decisions'][s]['wins'])+'/4' if s!=PASSIVE else '—'
            lines.append(f"| {r['year']}–{r['year']+7} | {s} | {m['net']:+.2f}% | {m['annual']:+.2f}% | {m['excess']:+.2f} | {m['stress']:+.2f}% | {m['drawdown']:.2f}% | {wins} | {m['orders']} | ₹{m['costs']:,.0f} |")
    lines.extend(['','## Separate two-year windows','',
                  'Every row restarts each account from cash. These windows overlap the continuous tests above. Do not add them to obtain continuous portfolio returns. Each cell gives the normal result followed by the doubled-cost result.', '',
                  '| Sessions | '+ ' | '.join([PASSIVE,*RULES])+' |','|---|---:|---:|---:|---:|'])
    for run in runs:
        for period in run['blocks'][1:]:
            results = [f"{x['net']:+.2f}% / {x['stress']:+.2f}%" for x in period['metrics'].values()]
            lines.append(f"| {period['start']} to {period['end']} | "+' | '.join(results)+' |')
    lines.extend(['','## Why the models failed','',
                  'The locked rule requires positive profit and excess return in every full test and window, at ordinary and doubled costs. Full-period drawdown must be no worse than passive. At most 3% of sessions may be excluded. The lower confidence bound on annual relative performance must exceed zero.', '',
                  'The uncertainty check resamples paired daily log-return differences in 63-session circular blocks. It uses 2,000 draws, a 252-session year and a one-sided 5% threshold divided by three candidates. Bounds assume the observed periods are informative about future conditions. They cannot correct selection bias, missing securities or changing market regimes.', '',
                  '| Start | Portfolio | Annual relative lower bound | Failed checks |','|---|---|---:|---|'])
    for run in runs:
        for s,d in run['decisions'].items():
            failed = [k for k,v in d['checks'].items() if not v]
            lines.append(f"| {run['year']} | {s} | {d['lower']:+.2f}% | {', '.join(failed)} |")
    if DIAGNOSTIC.exists():
        more = json.loads(DIAGNOSTIC.read_text(encoding='utf8'))
        detail = more['results']
        lines.extend(['','## Additional stock holdout · strict test rejected','',
            'After the main study, a [separate plan](stock-holdout-plan.json) fixed 12 new stocks before downloading their prices. The sample used ordinary equity issuers observed in November 2014 and November 2017. Within the six most populous industries excluding Diversified, it took two eligible issuers per industry by a deterministic hash of the 2017 ISIN, excluding earlier project names. No stocks were replaced.', '',
            f"Only {more['strict_prior_days']} common training sessions were available against the required 505. Yahoo repeated a price at zero volume for Firstsource for over two years. The strict test failed before performance was evaluated. The separate [coverage diagnostic](stock-coverage.json) discards that issuer’s stale prefix, uses its valid history from 27 Feb 2017 and requires the usual feature warmup. The passive basket includes all 12 at inception. There were {more['membership_changes']} changes in membership flags during the test. The trading rules and charges stayed fixed. The dates overlap the later primary test.", '',
            ' · '.join(detail['names']), '',
            '| 2018–2025 diagnostic | Net | Double costs | Drawdown | 2y wins |','|---|---:|---:|---:|---:|'])
        for s,m in detail['blocks'][0]['metrics'].items():
            wins = str(detail['decisions'][s]['wins'])+'/4' if s!=PASSIVE else '—'
            lines.append(f"| {s} | {m['net']:+.2f}% | {m['stress']:+.2f}% | {m['drawdown']:.2f}% | {wins} |")
        lines.extend(['','All three lagged continuous buy and hold. Downside resilience led in all four reset windows. Resetting the basket to equal weights every two years changes the benchmark. A continuous passive portfolio keeps its weight drift.'])
    lines.extend(['','## Trade rules','',
        '- **Sector leaders** reviews every 63 sessions. It blends six- and twelve-month momentum excluding the last month, with a 50% weight on sector strength, 35% on stock strength and a 15% volatility penalty.',
        '- **Downside resilience** reviews every 126 sessions. It puts 55% weight on low downside deviation, 20% on low volatility and 25% on longer-term momentum.',
        '- **Adaptive ridge** retrains every 63 sessions on trailing data. It uses two lagged momentum signals, recent return, volatility, downside deviation, distance to the yearly high and distance to the 200-session average. Features are standardized within each date. Training labels use subsequent 63-session open-to-open returns relative to the cohort, clipped before centering. Only labels ending before the decision day enter training. Training dates are spaced 21 sessions apart over up to 1,260 sessions. Overlapping labels are dependent.',
        '- The three rules have six target holdings, a maximum of two per sector and no leverage. Incumbents may remain in the top eight. Holdings within 20% of target size are left unchanged. No stop-loss or capital guarantee applies.',
        '- Rankings use completed closes. The simulator converts notional targets to whole adjusted units at the following open, with sales first. It liquidates at the final close. The passive portfolio allocates equal amounts once across all initial members and holds until liquidation. Residual cash earns zero. Opening print fills are approximations.', '',
        '## Cost model and data limitations','',
        'The [Zerodha delivery schedule](https://zerodha.com/charges/) informed the assumptions. The model applies 0.1% STT on each side, 0.00307% NSE charges, ₹10 SEBI and ₹0.01 IPFT per crore, 18% GST on eligible fees, 0.015% buy-side stamp duty and ₹15.34 inclusive DP charges per sold security per day. Brokerage is zero. Modeled slippage is five basis points per side. Doubling fees and slippage also changes whole-unit sizing, so some stress runs can improve slightly.', '',
        'The same schedule is applied to all years. It omits historical tariff changes, contract-note rounding, investor-specific taxes, account or data subscriptions, and actual spread, auction availability, liquidity and order impact beyond the flat estimate. Verify fees against contract notes. These are estimates after modeled trading costs.', '',
        'Prices come from Yahoo Finance via yfinance. The adjusted series approximate reinvestment and can be revised. Adjusted units can differ from historically tradable shares. A common calendar drops dates with incomplete prices or zero volume. The early dataset excluded '+str(runs[0]['skipped'])+' dates and the extended dataset excluded '+str(runs[1]['skipped'])+' dates, both including training. The later run can use older data for training but no future labels.', '',
        '**Fixed research basket** · '+', '.join(runs[0]['names'])+'.', '',
        'Monthly [reconstructed Nifty 500 membership](https://github.com/prathmeshgupta/nifty-pit-universe) was joined by its stated availability date. All twelve preselected securities were continuously represented. This is a survivor-selected subset with fixed sectors. The benchmark represents these twelve securities only.', '',
        f"A separate coverage check against [NSE delisting notices]({SOURCE}) found {audit['notices']} dated records, including {audit['former_members']} distinct ISINs previously present in the membership file and delisted by end-2025. {audit['fixed_matches']} matched this test basket. An identifier match does not establish how much shareholders received. A market-wide test needs historical prices, corporate actions and settlement values for removed and delisted names.", '',
        '## Forward validation and reproduction','',
        'The forward ledger stores selections before future opens. Compare the same books over subsequent dates, including losing periods, costs and delayed reviews. Avoid replacing a rule with a past winner. Additional tuning requires a fresh evaluation sample.', '',
        'Use the [locked protocol](v4-protocol.json) and [full results with daily equity and itemized fills](v4-validation.json). Run the verification command in the project README against the private snapshots.', '',
        f"- Protocol SHA-256 `{digest(LOCK)}`",f"- Result SHA-256 `{digest(RESULT)}`",f"- NSE workbook SHA-256 `{digest(PATH)}`",''])
    return '\n'.join(lines)


if __name__ == '__main__':
    RESULT.with_suffix('.md').write_text(render(),encoding='utf8')
