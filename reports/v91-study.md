# V9.1 · Does trading less help?

30 December 2026 · [Open Individual stocks in TradeIQ](http://127.0.0.1:8505/?study=recommendations&asset=stocks)

**Keep V9.1 in paper research.** It saved ₹1,162 in trading costs compared with V9.0. On the same ₹1 lakh, its ending balance was ₹2,523 lower. The monthly ETF mix earned ₹409 more than V9.1 and had a slightly smaller fall. The evidence favours keeping that simple comparison visible throughout the new trial.

## What changed

- **Forecast calibration.** Estimate how much of the model's predicted stock advantage over NIFTYBEES materialized in earlier months. Reduce all forecasts by the same factor between zero and one. Use up to 12 prior active months with at least four required. A return period ending on the decision date cannot enter that day's calculation.
- **Confirmation.** A positive forecast can support a new purchase only when the company was in V9.0's top ten at the previous monthly review. This changes the forecast portion of the ranking and the test against switching costs. Negative forecasts still affect the ranking.
- **Same trading rules.** V9.1 uses the existing monthly allocation, stock limits, whole units, next-opening prices, liquidity limits, stop rules, cooldown and closing sale charges. Capital unused for individual stocks stays in NIFTYBEES. The combined strategy was declared before testing. Each change was tested separately for comparison.

## Where the money went

From 1 January 2024 through 30 December 2026. Each account started with ₹1,00,000. Returns are total gains after modeled trading and liquidation costs. Worst fall is the largest decline from a prior peak based on daily closing values. A smaller fall is preferable.

| Portfolio | Return | Worst fall | Orders | Costs | Return at double costs |
|---|---:|---:|---:|---:|---:|
| V9.1 | +24.56% | 12.29% | 42 | ₹618 | +23.31% |
| V9.0 | +27.09% | 12.50% | 127 | ₹1,780 | +21.76% |
| Hold NIFTYBEES | +18.48% | 15.21% | 2 | ₹149 | +18.33% |
| Monthly ETF mix | +24.97% | 12.26% | 12 | ₹237 | +24.73% |
| Buy and hold ETF mix | +24.43% | 13.47% | 4 | ₹161 | +24.27% |
| Calibration alone | +25.01% | 12.28% | 37 | ₹566 | +23.91% |
| Confirmation alone | +25.78% | 12.52% | 122 | ₹1,714 | +23.93% |

The ETF mixes start with 85% NIFTYBEES, 10% GOLDBEES and 5% cash. One reviews those weights monthly with a tolerance. The other holds after purchase. At double costs the model recomputes trade eligibility and position sizes.

V9.1 finished ₹6,081 ahead of holding NIFTYBEES. Its annualized advantage of 1.78 percentage points and 19.22% smaller relative drawdown fell short of the 3-point and 20% targets. Against the passive ETF mix the cumulative advantage narrowed to ₹133.

**Stock selection contributed little.** Stocks averaged 1.55% of V9.1 assets. All nine buys occurred between June and October 2024. Three beat an ETF purchase with the same starting budget and holding dates. Their combined comparison across all nine trades was +₹121 using the ETF close for intraday stop exits, and −₹106 using its open. These are approximate comparisons of individual trades and cannot be added to portfolio returns.

## How consistent was it?

Each row starts from cash. Returns for separate periods do not compound to the continuous total.

| Period | V9.1 | V9.0 | Hold NIFTYBEES | Monthly ETF mix | V9.1 stock buys |
|---|---:|---:|---:|---:|---:|
| 2024 | +10.02% | +12.94% | +9.58% | +10.03% | 9 |
| 2025 | +16.06% | +15.07% | +11.48% | +16.06% | 0 |
| 2026 through 30 December | −3.08% | −2.70% | −3.57% | −3.08% | 0 |

At double costs V9.1 earned 8.73% in 2024 against 9.43% for NIFTYBEES. In the additional test requiring exact security IDs, V9.1 earned 25.33% with a 12.31% fall over the full period, compared with V9.0's 27.08% return and 12.29% fall.

### 23 overlapping one-year comparisons

At standard costs V9.1 earned more and fell less than NIFTYBEES in all 23 windows. **It still lost money in three**, with a worst loss of 7.37% from 3 November 2025 to 30 October 2026. It beat V9.0 on both measures 11 times. It tied the monthly ETF mix on return 13 times and trailed it in the other ten.

Adjacent windows share 11 months of data. They are highly dependent. One of 24 planned starts crossed a missing session at the beginning of November 2024. The first run stopped at that point, and a [documented exclusion](v91-data-check.json) was recorded before results. All portfolios omit that start. The main windows remain unchanged. The shared historical panel contains five gaps in daily coverage across the main period. The simulator skips new decisions across those gaps and cannot observe missing intraday price moves. Forecast calibration omits affected intervals.

### Forecast accuracy

Across 491 company forecasts in 17 comparable active months after warm-up, average absolute error fell by 5.6%. Each month has equal weight. The forecast measures how much the stock will gain or lose relative to NIFTYBEES over the next month.

| Prediction | Average error in percentage points |
|---|---:|
| V9.0 | 6.66 |
| V9.1 after calibration | 6.29 |
| Assume the stock matches NIFTYBEES | 6.12 |

The four highest V9.0 forecasts averaged +3.92 percentage points relative to NIFTYBEES in those months. Resizing lowered that to +1.50 points. The actual average was −0.65 points before costs. This subset excludes warm-up, incomplete intervals and months without a forecast. The error test is separate from the confirmation rule. The simple zero-advantage prediction still had the lowest error.

## What happens next

The [paired forward check](v91-forward.json) is registered for the same dates as V9.0. Keep dashboard paper reviews enabled after 5 PM IST on trading days. It waits for the verified V9.0 record before saving a separate V9.1 forecast. The first scheduled forecast is 31 December 2026. The first comparison is due 29 January 2027, followed by 26 February, 31 March, 30 April, 31 May and 30 June.

Each month starts with a new ₹1 lakh paper account. Each comparison requires two consecutive saved closes. Missed forecasts are skipped. An initial historical update is excluded from the prospective results. Six comparisons are planned and zero were complete at registration. There is no automatic promotion or broker connection.

The dates and current 32-company watchlist were already studied. The results may reflect survivor selection and repeated testing. This is historical evidence only. Actual trading costs, gaps and fill prices may differ. The [V9.0 data and fee description](v90-study.md) applies, including estimated 0.05% slippage per side, delivery costs, stamp duty, GST, transaction taxes and sell-side depository charges. Personal taxes, interest and account overhead are excluded. See [Zerodha charges](https://zerodha.com/charges/) and [ETF tax treatment](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/stt-etfs).

## Audit files

[Original plan](v91-plan.json) · [Results](v91-results.json) · [Forecast inputs and decisions](v91-signals.csv) · [Forecast errors](v91-calibration.csv) · [Daily balances](v91-daily.csv) · [Orders](v91-trades.csv) · [Stock comparisons](v91-pairs.csv) · [Rolling results](v91-rolling.csv)

For the main portfolio use Standard, V9.1 and scenario 1 where applicable. From the project directory run `.venv\Scripts\python.exe -B -m desk.v91_study run` to reproduce the study. The replay verifies all 20 V9.0 baseline scenarios and checks each saved file against the newly calculated output.
