# Did the stock picks beat their ETF?

**Decision on 30 December 2026 — keep the revised selector in paper research.** The one stock picked in the primary new test lost ₹270.48 more than the ETF on the same dates. The evidence is too limited to establish consistent outperformance or smaller losses. Existing paper accounts, practice recommendations and V8.1 remain unchanged.

## New market histories

The [rules and stock candidates](relative-picks-plan.json) were registered before downloading the test data. Group G had 32 stocks and all 223 common sessions from January through November 2026. The inventory found no matching daily stock or NIFTY1 histories for those scored dates. Earlier studies used the same market period with other instruments, so this is one historical period, with no completed independent forward trades yet.

| ₹1 lakh from 1 Jan to 30 Nov 2026 | Cumulative return | Worst fall | Stock entries |
|---|---:|---:|---:|
| Revised stock selection | −0.37% | 14.85% | 1 |
| Previous quarterly selection | −0.02% | 14.83% | 0 |
| Hold NIFTY1 | −0.05% | 14.81% | 0 |
| Passive 85% ETF and 15% stocks | +0.46% | 14.96% | — |
| Hold all 32 stocks | +11.56% | 19.42% | — |

**The only trade was SMSPHARMA.** On 11 May the model invested ₹2,885.69 including modeled entry costs. A trailing stop ended the trade on 25 May. The stock lost ₹373.65. Spending the same starting amount on ten ETF units and leaving ₹150.31 in cash lost ₹103.17. The ETF closing price is a proxy because the daily bars cannot show the ETF price when the stop triggered. Using the opening price instead leaves the stock ₹249.69 behind. At double costs no stock qualified for purchase and both the revised portfolio and ETF returned approximately −0.18%.

The second predeclared group, H, had only 30 qualifying names for a 32-stock model. **The original test is incomplete.** A separate exploratory run included six unused candidates from G in the selection pool. The resulting portfolios had no overlapping stocks. It retained 222 sessions and omitted 15 October. It made no individual stock purchase, so it provides no additional evidence on stock selection. Whole units and reinvesting small residual cash can produce different returns even with no stock entries.

## Previous trades on identical dates

For the previous quarterly strategy, group D bought eight stocks between January 2024 and November 2026. Two beat the ETF. Amounts below include modeled costs. A positive difference means the stock did better.

| Stock | Bought | Sold | Stock P&L | ETF P&L | Difference |
|---|---|---|---:|---:|---:|
| SADBHAV | 1 Jan 2024 | 18 Jan 2024 | −₹248 | −₹192 | −₹56 |
| FMGOETZE | 1 Jul 2024 | 4 Oct 2024 | −₹317 | +₹47 | −₹364 |
| JUBLPHARMA | 1 Jul 2024 | 25 Oct 2024 | +₹1,534 | −₹85 | +₹1,619 |
| HARRMALAYA | 1 Jan 2025 | 10 Jan 2025 | −₹467 | −₹62 | −₹405 |
| INDNIPPON | 1 Jul 2025 | 7 Nov 2025 | +₹1,168 | +₹8 | +₹1,160 |
| BALMLAWRIE | 1 Oct 2025 | 7 Nov 2025 | −₹486 | +₹245 | −₹731 |
| ASHIANA | 1 Jul 2026 | 11 Sep 2026 | −₹561 | −₹89 | −₹472 |
| JAGRAN | 1 Jul 2026 | 1 Oct 2026 | −₹367 | −₹125 | −₹242 |

Using unrounded values the eight differences totaled **+₹508.20**, or **+₹206.53** with opening prices for intraday stops. The gain over holding the ETF for the full account was ₹357.41. The account includes additional ETF switches, cash, timing and compounding. Standalone trade differences cannot be added to the passive return to reconstruct the portfolio.

In the same reused D period the revised model beat the ETF on 13 of 31 stock trades. Its matched difference was only +₹19.03 and changed to −₹852.94 under the opening-price check. Portfolio charges rose from ₹503 to ₹1,360. The revised portfolio earned 17.53% compared with 19.88% previously and 19.52% for holding the ETF.

On the previously studied watchlist from 1 January 2020 through 30 December 2026, the revised portfolio returned 135.41% with a 35.55% worst fall. Holding NIFTYBEES returned 121.34% with a 36.29% fall. Only 63 of 128 stock trades beat their ETF. That favorable portfolio replay relies on familiar data and cannot establish performance on new dates.

## How the test works

- The model estimates the stock's 42-session return minus the ETF return using ridge regression on non-overlapping historical periods. Each training outcome ends before the signal. It checks 63- and 126-session relative performance, longer trends, affordability, volatility and liquidity. It ranks predicted gains remaining after estimated switching costs relative to typical price movement.
- Review every 21 sessions, with up to three stocks in separate sectors. The entry limits remain 15% combined, 5% per stock and 0.5% of the account at risk per stop. Entry uses the next open with a gap check. Exit at a trailing stop of 3.5 average true ranges or the 42nd close. A gap through the stop exits at the open. Actual losses can exceed the estimate.
- Each comparison uses the same starting debit, whole ETF units, unused cash, the same dates, and independent purchase and sale fees. Opening exits use the ETF open. Closing exits use the ETF close. Intraday stop comparisons use the close and show a separate open sensitivity. Market impact, liquidity and the order of intraday events cannot be reconstructed exactly from daily bars.
- The project models delivery costs, statutory charges, zero brokerage, depository charges and 0.05% impact per side. Personal taxes, account overhead and interest on cash are excluded. Actual costs can vary. See [Zerodha charges](https://zerodha.com/charges/) and [ETF tax treatment](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/stt-etfs). Yahoo adjusted histories, current listing filters and coverage checks introduce revision and selection risk.

## Independent forward record

The [forward registration](relative-forward.json) uses 30 December 2026 as the baseline. The first new verified stock close after 5 PM IST can create a signal. Only a later open can fill it. The dashboard checks the existing stock trial's verified data, stores its own linked receipts, and skips missed decision dates. It cannot send orders. Keep the dashboard server running and the PC awake. No Windows scheduled task was installed.

Open **Recommendations → Individual stocks → 85% ETF core** for the forward record, historical groups, selection methods and doubled costs. The report separates historical tests from new paper results.

[Matched stock and ETF trades](relative-picks-pairs.csv) · [Account results](relative-picks-results.json) · [Daily balances](relative-picks-daily.csv) · [Transactions](relative-picks-trades.csv)

Run `.venv\Scripts\python.exe -B -m desk.relative_study` from the V5 project to replay the historical comparison against saved records.
