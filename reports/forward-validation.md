# V5.2 forward paper trial

The [historical screen](v52.md) failed. This trial measures future decisions under the same rules. A successful result in one year would still be limited evidence. No real orders or brokerage credentials are involved.

## Opening record

Recorded on 16 December 2026 at 18:21 IST using Yahoo Finance adjusted daily bars for NIFTYBEES and 32 NSE stocks. The input panel passed the app's completeness, price and volume checks. Prices are from a single provider and have no independent exchange certification.

| Item | Opening state |
|---|---|
| Account | ₹100,000 simulated cash, zero units, zero fills |
| ETF | ₹80,000 budget reserved for NIFTYBEES at the next observed open, subject to costs and whole-unit rounding |
| ETF signal | ₹293.26 close, ₹273.03 trailing 200-session average |
| Stocks | ₹20,000 budget, defensive regime, no stock reservations between weekly reviews |
| Stock risk | 0.5% sizing risk and 15% weight cap within the stock allocation |
| Halt | 10% drawdown trigger, latched. Exit prices can exceed the intended loss threshold |
| Costs | 5 basis points impact per side, zero brokerage assumption, ₹15.34 debit fee on sales plus modeled levies. Actual charges, execution and personal taxes can differ |

The [opening receipt and all 32 forecasts](forward-opening.json) preserve the first decision. The input snapshot is in `data/private/desk/trial-open-2026-12-16.csv.gz`. The original receipt is `123d83f12522f0090d93098b1b948c38f0e34316b8ae33b3efe7512842fc60e2`. Local hashes can detect accidental changes. They do not provide independent proof of timing.

## How to follow the trial

Open [Portfolio desk](http://127.0.0.1:8505/) and choose **Validation** to check progress or export the journal. Use **Paper account** for reservations, fills and the review worker's latest status. Reload to see changes. If the server has stopped, open `start.bat` and visit Portfolio desk. Enabled reviews resume on that page. **Stop auto review** saves the off setting for this trial.

Keep the PC awake and the local server running. The worker checks every 15 minutes after 17:00 IST on weekdays for a complete same-day close. This is an in-app worker without a Windows scheduled task. A missed review cannot be backdated. The next valid update can process pre-existing orders, mandatory exits and intervening portfolio marks. Missing entry decisions stay missing. A failed check pauses updates. Check the worker message and preserve the account if an integrity check fails.

## Fixed review criteria

- Session zero saved the decision. The next completed session supplies opening prices for simulated execution and benchmark purchases. No returns are reported until then.
- At sessions 21, 63, 126 and 252, compare net portfolio value after modeled sale costs with buy-and-hold NIFTYBEES, the starting 32-stock basket and identical ETF trades with the stock budget kept in cash. The third comparison measures the contribution of the stock allocation conditional on the actual ETF path.
- Four consecutive 63-session periods compare percentage changes in net values without resetting positions. The final screen requires a positive net result, a lead over all three comparisons, at least three ETF wins, no halts, 20 or more completed stock exits and no missing reviews. These are project criteria chosen before the first forward return. They do not establish statistical significance or trigger live trading.
- Separately, score non-overlapping sets of original top-eight forecasts from the next open to close 42. Compare their equal-weight gross returns with all 32 and track mean absolute prediction error. This diagnostic omits costs and ignores trade eligibility. It does not count as portfolio profit.
