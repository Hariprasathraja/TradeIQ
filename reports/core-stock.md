# Hybrid ETF and stock test

30 December 2026 · Research only · ₹1,00,000 starting amount per simulation

**Decision — Leave the existing paper strategies unchanged.** Over three full periods the hybrid reduced the worst fall but earned less than each adequately funded passive alternative. It was profitable in 12 of 17 annual simulations. The sole annual return win over the index ETF came in 2015 when the hybrid lost 2.23% and holding the ETF lost 3.71%.

## Cumulative net return and worst fall

Each cell shows return / largest peak-to-trough decline. These figures use the supplemental comparison that spreads passive purchases across sessions if necessary.

| Sample | Hybrid | Hold index fund | Hold 32 stocks | Hold 70% fund and 30% stocks |
|---|---:|---:|---:|---:|
| 2019–2025 | +93.36% / 16.62% | +158.79% / 34.20% | +99.19% / 65.69% | +136.34% / 37.32% |
| 2017–2021 | +48.36% / 19.44% | +110.64% / 34.19% | +94.72% / 72.52% | +104.05% / 40.46% |
| 2014–2018 | +33.73% / 15.49% | +82.11% / 21.70% | +144.27% / 34.98% | +99.02% / 21.67% |

Each calendar-year run starts over from cash. The samples cover 12 distinct calendar years and three separate 32-stock lists. Overlapping periods share market conditions. SBINIFTY50 is the fund in the two later groups. NIFTY1 is the fund in the earliest group.

| Benchmark | Higher returns | Lower drawdowns | Profit and both advantages |
|---|---:|---:|---:|
| Index ETF | 1/17 | 14/17 | 0/17 |
| Stock basket | 5/17 | 17/17 | 3/17 |
| Passive 70/30 | 5/17 | 15/17 | 3/17 |

## What happened

The rules target 70% ETF and allow up to five stock positions of 6% each. New positions require positive relative forecasts, adequate turnover and positive stock and sector trends. Stocks outside the top 12 or losing trend support are removed at a review. Stocks have a trailing stop three average true ranges below price and a 20-session re-entry delay. The core cuts to 40% and exits stocks below 97% of the 200-day moving average. Normal allocation resumes above 103%. Monthly selection, a five-point core tolerance and retained positions limit turnover. Close signals use later opens. Stops can execute at worse opening prices.

The portfolio held much less stock than its 30% ceiling. Stock exposure averaged 1.97%, 8.61% and 11.10% in the table order. Average idle cash was approximately 32%, 35% and 31%. The newest group had zero stock entries in the separate 2019 and 2020 tests. An additional diagnostic disabling all stock entries while retaining the same ETF rules returned 82.04%, 51.16% and 41.56%. The stock component helped only the newest group.

### Why the first comparison could mislead

The original purchase cap of 1% of trailing median volume restricted the first ETF purchase. A one-time purchase left the benchmark mostly in cash in two groups. The registered ETF returns were +74.97%, +2.24% and +1.60%. The registered study failed its overall criterion.

The independent audit retained those results and retried incomplete passive orders at subsequent opens. ETF purchases finished over 3, 51 and 31 sessions. Removing the purchase cap on both sides also left the hybrid behind the ETF in all full periods. Doubling charges with staged purchases produced +88.24%, +46.39% and +29.15% for the hybrid against +158.39%, +110.36% and +81.88% for the ETF. Neither audit changes the stock signals used by the original test.

### Data and cost limits

The rules, sample choices and criteria were saved before downloading prices. Adjusted Yahoo Finance NSE daily histories for the selected symbols during these test windows were absent from the project's indexed prior price archives. Isolated cross-sectional price snapshots, related indices and market dates overlap past work. This is historical evidence. Current listing, full-period data availability and large price change filters introduce survivor and selection bias. Three dates were omitted from the newest test. No missing prices were invented.

The model includes an estimated 0.05% impact per side, zero brokerage on delivery, stamp duty, exchange and regulatory charges, GST, securities transaction tax and ₹15.34 per sale for the depository. See [Zerodha charges](https://zerodha.com/charges/) and [equity ETF tax treatment](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/stt-etfs). It uses common rates throughout, whole adjusted share units and terminal sales. Personal taxes, account overhead, interest on cash and exact historical execution conditions are excluded. Actual slippage and full exits on thinly traded days remain uncertain.

## December 30 close

The existing V7.0 and V8.1 trials recorded the session. The separate stock trial saved its first verified close at 17:22 IST with two conditional paper entries for December 31. AUROPHARMA and MARICO belong to the existing stock scanner. No new hybrid positions were authorized or placed.

[Protocol](core-stock-plan.json) · [Original results](core-stock-results.json) · [Benchmark audit](core-stock-audit.json) · [Trades](core-stock-trades.csv) · [Daily values](core-stock-daily.csv)

To reproduce the saved results offline in the V5 folder use the project's Python environment with `python -m desk.core_study` and `python -m desk.core_audit`.
