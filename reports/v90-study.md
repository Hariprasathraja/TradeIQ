# V9.0 portfolio study · 30 December 2026

**Decision — continue paper testing.** The combined model finished ahead of NIFTYBEES with a smaller peak-to-trough loss. It missed both improvement targets and did not reliably beat a simpler mix of the same assets. V9.0 does not change the existing trade cards or send orders.

Open [Recommendations → Individual stocks](http://127.0.0.1:8505/?study=recommendations&asset=stocks) and expand **V9.0 · Company fundamentals and portfolio test**. Use **Backtest** for historical comparisons, **Company scores** for the dated research snapshot and **Forward check** for actual progress.

## What happened to ₹1,00,000

From 1 January 2024 to 30 December 2026. Each portfolio started in cash. Returns are cumulative after estimated trading and liquidation costs. The worst fall is the largest decline from an earlier peak using daily closing values. A smaller percentage means a shallower fall.

| Portfolio | Ending amount | Return | Worst fall | Return if trading costs doubled |
|---|---:|---:|---:|---:|
| V9.0 combined | ₹1,27,085 | +27.09% | 12.50% | +21.76% |
| Buy and hold NIFTYBEES | ₹1,18,481 | +18.48% | 15.21% | +18.33% |
| Buy and hold 85% NIFTYBEES, 10% GOLDBEES, 5% cash | ₹1,24,430 | +24.43% | 13.47% | +24.27% |
| Same mix reviewed monthly | ₹1,24,971 | +24.97% | 12.26% | +24.73% |

V9.0 earned **2.50 percentage points more per year** than NIFTYBEES, short of 3 points. Its worst fall was **17.83% smaller** in relative terms, short of 20%. Against the passive mix those figures were 0.76 points and 7.16%.

### What added value

- The monthly mix without individual stocks finished ₹6,490 ahead of NIFTYBEES. Adding the stock strategy improved that by ₹2,114, with a slightly deeper fall. This is a comparison between portfolios. Trade sizes, fees and timing change together.
- Of 36 stock positions, 18 beat buying the ETF for the same dates and budget. The three largest wins accounted for ₹3,761 of the ₹3,989 sum of paired differences. For intraday stops the ETF close is a proxy. Using its opening price instead reduces the sum to ₹2,659. These individual comparisons overlap and cannot be added to portfolio returns.
- The same inputs without model forecasts returned 26.13% with a 12.52% worst fall. Elastic Net returned 29.39% in isolation. Picking it now because it won this test would introduce hindsight.
- The combined model's four highest forecasts averaged 4.38% above the ETF across 24 evaluated months with active forecasts. Their actual average was 1.16% before costs. Position sizing uses risk limits. Forecast percentages should not be treated as likely profits.

### Separate calendar tests

Each row restarts from ₹1,00,000 and closes all positions at the end. The rows therefore do not compound to the continuous result.

| Period | V9.0 | NIFTYBEES | Passive mix |
|---|---:|---:|---:|
| 2024 | +12.94% | +9.58% | +10.02% |
| 2025 | +15.07% | +11.48% | +16.63% |
| 2026 through 30 December | −2.70% | −3.57% | −3.90% |

In 2025 the passive mix also had the smaller fall (5.90% versus 6.44%). At double costs V9.0 lagged NIFTYBEES in 2024 (8.35% versus 9.43%). Doubling costs changes which trades qualify. The stricter security-ID test returned 27.08% for the full period, but lost 3.66% in 2026 through the cutoff versus a 3.57% loss for NIFTYBEES.

The [registered test](v90-plan.json) required gains, actual stock entries, higher returns and smaller falls against both buy-and-hold benchmarks over the full window and each complete year, under both cost assumptions. **The test failed.** Only two years were complete. Earlier strategies also used these dates and this 32-stock watchlist. Survivorship bias and repeated testing can inflate apparent performance. The newly gathered financial reports add information to this study. The historical market period is familiar.

## How V9.0 works

1. Use five consecutive quarterly reports that were public **before** each decision date. Rank financial quality (25%), profit and sales growth (20%), momentum (20%), downside resilience (15%), valuation (10%) and forecast (10%). Valuation uses reported share capital and the exchange price at quarter end. The return-on-equity estimate uses trailing profit and the latest positive equity figure.
2. Train Ridge, Elastic Net, LightGBM and CatBoost on earlier months, leaving the latest return interval out. Average only models with a positive average ranking correlation and a top-four gross advantage above the estimated switching cost over 4 to 12 earlier months. If none qualify, skip new stock purchases.
3. Target 65% NIFTYBEES, up to 20% stocks across four sectors, 10% GOLDBEES and 5% cash. Unused stock capital stays in NIFTYBEES. Actual average holdings were 77.54%, 6.63%, 10.25% and 5.58% respectively.
4. Use whole units, next-open fills, a 5% stock entry limit, an estimated 0.5% risk limit per stock before gaps and costs, and a trailing stop 3.5 times the average true range. Limit purchases by recent liquidity. Wait 42 sessions after selling a stock before considering it again. Market gaps can cause larger losses.
5. Apply delivery charges, estimated 0.05% slippage per side, zero brokerage and ₹15.34 per sell debit. Include stamp duty, exchange and regulatory charges, GST and security-specific transaction taxes. V9.0 incurred ₹1,780 across 127 orders. Estimated charges follow the project's [delivery assumptions](../risk/charges.py) and [ETF model](../desk/v52.py). See [Zerodha charges](https://zerodha.com/charges/) and [ETF tax treatment](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/stt-etfs). Broker rounding, future fee changes, actual fills and historical rate changes can differ. Personal taxes, account fees and cash interest are excluded.

### Data quality

The study checked 1,017 candidate original filings from [NSE financial results](https://www.nseindia.in/companies-listing/corporate-filings-financial-results) and [NSE integrated filings](https://www.nseindia.in/companies-listing/corporate-integrated-filing). Eight were unavailable and 15 failed validation. Of the 994 accepted records, 238 older filings relied on issuer and ticker matches. The stricter test excludes those 238. At the cutoff, 26 of 32 companies had enough valid data. The dashboard lists exclusions and links to company filings.

Quarter-end valuations use unadjusted NSE exchange closes. Historical portfolio simulations use adjusted daily price histories, which can differ from actual quoted trade prices and unit counts around corporate actions. The missing 18 December 2026 gold bar was recovered from a verified exchange archive.

## Fresh paper evidence

The [forward protocol](v90-forward.json) was registered on 30 December 2026. **No monthly outcomes were available then.** Keep the dashboard running with paper reviews enabled after 5 PM IST on trading days, especially at the scheduled month ends.

- First forecast on 31 December 2026 after the verified stock close. The first comparison is due on 29 January 2027.
- Subsequent scheduled closes fall on 26 February, 31 March, 30 April, 31 May and 30 June 2027.
- Each forecast is saved before the next session. Each comparison starts with a separate ₹1 lakh balance, includes sale costs at the end, and requires consecutive verified month ends. Missed forecasts are skipped. These six short tests differ from managing one continuous portfolio.
- Six observations alone cannot establish consistent profitability. V9.0 has no automatic promotion or brokerage access. The existing V7.0 and frozen V8.1 records remain separate.

## Evidence and replay

The [results](v90-results.json), [forecasts](v90-forecasts.csv), [orders](v90-trades.csv), [daily balances](v90-daily.csv) and [paired trades](v90-pairs.csv) retain both filing tests and both cost settings. Filter the CSVs by Standard, Ensemble and scale 1 for the main result where applicable.

The existing Windows Python 3.14 environment uses [base package versions](../requirements-lock.txt) and [additional model packages](../requirements-v90.txt) stored separately under `data/private/v90-models`. The archived filings and prices must be retained. From the project directory, replay with `.venv\Scripts\python.exe -B -m desk.v90_study run`. The replay checks the files against their registered fingerprints and compares every saved ledger and summary with the recalculation. A mismatch stops the replay.
