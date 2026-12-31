# TradeIQ V4  |  Can the strategies beat buy and hold?

**0 of 3 strategies passed both eight-year tests. Keep the models in paper research.**

Adaptive ridge finished ahead in six of eight two-year windows, including a window where both portfolios lost money. It lagged the full early benchmark and suffered a deeper peak-to-trough loss in both periods. Downside resilience won every early window, then lagged in three of four later windows. The results do not establish a consistently profitable strategy.

Rules, code hashes, symbols, costs and rejection criteria were saved locally on 14 December 2026 at 21:38:14 IST before downloading prices. This is a local record, without external timestamp certification. The first test predates the V3 data. The later period uses different tickers over dates partly examined in V3. Both are retrospective. The two periods are now research data and should not be reused as unseen tests.

## Continuous results

Each portfolio starts with ₹100,000. Net and stress columns show cumulative returns. Excess is the difference in percentage points from the same basket bought once. Drawdown shows the worst daily peak-to-trough fall. Costs include estimated execution impact.

| Period | Portfolio | Net | Annualized | Excess | Double costs | Drawdown | 2y wins | Orders | Costs |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2008–2015 | Buy and hold | +243.52% | +16.69% | +0.00 | +242.38% | 46.56% | — | 24 | ₹879 |
| 2008–2015 | Sector leaders | +79.05% | +7.56% | -164.47 | +73.25% | 60.67% | 1/4 | 104 | ₹3,222 |
| 2008–2015 | Downside resilience | +304.46% | +19.09% | +60.95 | +300.42% | 37.38% | 4/4 | 45 | ₹2,009 |
| 2008–2015 | Adaptive ridge | +221.85% | +15.74% | -21.67 | +216.56% | 53.82% | 3/4 | 91 | ₹4,074 |
| 2018–2025 | Buy and hold | +156.33% | +12.49% | +0.00 | +155.60% | 40.17% | — | 24 | ₹735 |
| 2018–2025 | Sector leaders | +187.64% | +14.12% | +31.30 | +177.30% | 35.68% | 2/4 | 109 | ₹4,441 |
| 2018–2025 | Downside resilience | +155.18% | +12.43% | -1.15 | +155.24% | 42.02% | 1/4 | 42 | ₹1,467 |
| 2018–2025 | Adaptive ridge | +253.85% | +17.12% | +97.51 | +245.31% | 43.04% | 3/4 | 110 | ₹4,692 |

## Separate two-year windows

Every row restarts each account from cash. These windows overlap the continuous tests above. Do not add them to obtain continuous portfolio returns. Each cell gives the normal result followed by the doubled-cost result.

| Sessions | Buy and hold | Sector leaders | Downside resilience | Adaptive ridge |
|---|---:|---:|---:|---:|
| 2008-01-01 to 2009-12-31 | +30.71% / +30.10% | -17.97% / -18.99% | +36.78% / +36.15% | +39.72% / +38.26% |
| 2010-01-04 to 2011-12-30 | +5.70% / +5.15% | -11.96% / -12.87% | +11.16% / +10.69% | +20.06% / +18.77% |
| 2012-01-02 to 2013-12-31 | +32.38% / +31.64% | +51.21% / +50.22% | +45.90% / +44.51% | +37.65% / +36.25% |
| 2014-01-01 to 2015-12-31 | +55.58% / +54.98% | +39.30% / +37.75% | +67.86% / +66.83% | +47.46% / +46.07% |
| 2018-01-01 to 2019-12-31 | -13.38% / -13.86% | -15.49% / -16.36% | -10.93% / -11.47% | -5.28% / -6.19% |
| 2020-01-01 to 2021-12-31 | +40.96% / +40.42% | +40.67% / +39.35% | +30.43% / +29.45% | +76.84% / +74.62% |
| 2022-01-03 to 2023-12-29 | +69.33% / +68.63% | +72.49% / +68.36% | +58.41% / +57.80% | +43.48% / +41.52% |
| 2024-01-01 to 2025-12-31 | +35.89% / +35.36% | +36.32% / +34.66% | +24.24% / +23.61% | +43.86% / +43.97% |

## Why the models failed

The locked rule requires positive profit and excess return in every full test and window, at ordinary and doubled costs. Full-period drawdown must be no worse than passive. At most 3% of sessions may be excluded. The lower confidence bound on annual relative performance must exceed zero.

The uncertainty check resamples paired daily log-return differences in 63-session circular blocks. It uses 2,000 draws, a 252-session year and a one-sided 5% threshold divided by three candidates. Bounds assume the observed periods are informative about future conditions. They cannot correct selection bias, missing securities or changing market regimes.

| Start | Portfolio | Annual relative lower bound | Failed checks |
|---|---|---:|---|
| 2008 | Sector leaders | -14.98% | Net profit in all periods, Beat passive in all periods, Double costs, profitable and ahead, Drawdown no worse than passive, Positive bootstrap lower bound |
| 2008 | Downside resilience | -3.93% | Positive bootstrap lower bound |
| 2008 | Adaptive ridge | -9.24% | Beat passive in all periods, Double costs, profitable and ahead, Drawdown no worse than passive, Positive bootstrap lower bound |
| 2018 | Sector leaders | -5.66% | Net profit in all periods, Beat passive in all periods, Double costs, profitable and ahead, Positive bootstrap lower bound |
| 2018 | Downside resilience | -7.02% | Net profit in all periods, Beat passive in all periods, Double costs, profitable and ahead, Drawdown no worse than passive, Positive bootstrap lower bound |
| 2018 | Adaptive ridge | -1.55% | Net profit in all periods, Beat passive in all periods, Double costs, profitable and ahead, Drawdown no worse than passive, Positive bootstrap lower bound |

## Additional stock holdout · strict test rejected

After the main study, a [separate plan](stock-holdout-plan.json) fixed 12 new stocks before downloading their prices. The sample used ordinary equity issuers observed in November 2014 and November 2017. Within the six most populous industries excluding Diversified, it took two eligible issuers per industry by a deterministic hash of the 2017 ISIN, excluding earlier project names. No stocks were replaced.

Only 454 common training sessions were available against the required 505. Yahoo repeated a price at zero volume for Firstsource for over two years. The strict test failed before performance was evaluated. The separate [coverage diagnostic](stock-coverage.json) discards that issuer’s stale prefix, uses its valid history from 27 Feb 2017 and requires the usual feature warmup. The passive basket includes all 12 at inception. There were 6 changes in membership flags during the test. The trading rules and charges stayed fixed. The dates overlap the later primary test.

FSL.NS · GODREJCP.NS · TECHM.NS · BBTC.NS · CARERATING.NS · LICHSGFIN.NS · PRESTIGE.NS · KOTAKBANK.NS · OMAXE.NS · UCOBANK.NS · LUPIN.NS · WOCKPHARMA.NS

| 2018–2025 diagnostic | Net | Double costs | Drawdown | 2y wins |
|---|---:|---:|---:|---:|
| Buy and hold | +171.08% | +170.03% | 47.40% | — |
| Sector leaders | +132.08% | +131.36% | 48.54% | 3/4 |
| Downside resilience | +151.71% | +139.96% | 38.74% | 4/4 |
| Adaptive ridge | +115.91% | +106.60% | 49.16% | 3/4 |

All three lagged continuous buy and hold. Downside resilience led in all four reset windows. Resetting the basket to equal weights every two years changes the benchmark. A continuous passive portfolio keeps its weight drift.

## Trade rules

- **Sector leaders** reviews every 63 sessions. It blends six- and twelve-month momentum excluding the last month, with a 50% weight on sector strength, 35% on stock strength and a 15% volatility penalty.
- **Downside resilience** reviews every 126 sessions. It puts 55% weight on low downside deviation, 20% on low volatility and 25% on longer-term momentum.
- **Adaptive ridge** retrains every 63 sessions on trailing data. It uses two lagged momentum signals, recent return, volatility, downside deviation, distance to the yearly high and distance to the 200-session average. Features are standardized within each date. Training labels use subsequent 63-session open-to-open returns relative to the cohort, clipped before centering. Only labels ending before the decision day enter training. Training dates are spaced 21 sessions apart over up to 1,260 sessions. Overlapping labels are dependent.
- The three rules have six target holdings, a maximum of two per sector and no leverage. Incumbents may remain in the top eight. Holdings within 20% of target size are left unchanged. No stop-loss or capital guarantee applies.
- Rankings use completed closes. The simulator converts notional targets to whole adjusted units at the following open, with sales first. It liquidates at the final close. The passive portfolio allocates equal amounts once across all initial members and holds until liquidation. Residual cash earns zero. Opening print fills are approximations.

## Cost model and data limitations

The [Zerodha delivery schedule](https://zerodha.com/charges/) informed the assumptions. The model applies 0.1% STT on each side, 0.00307% NSE charges, ₹10 SEBI and ₹0.01 IPFT per crore, 18% GST on eligible fees, 0.015% buy-side stamp duty and ₹15.34 inclusive DP charges per sold security per day. Brokerage is zero. Modeled slippage is five basis points per side. Doubling fees and slippage also changes whole-unit sizing, so some stress runs can improve slightly.

The same schedule is applied to all years. It omits historical tariff changes, contract-note rounding, investor-specific taxes, account or data subscriptions, and actual spread, auction availability, liquidity and order impact beyond the flat estimate. Verify fees against contract notes. These are estimates after modeled trading costs.

Prices come from Yahoo Finance via yfinance. The adjusted series approximate reinvestment and can be revised. Adjusted units can differ from historically tradable shares. A common calendar drops dates with incomplete prices or zero volume. The early dataset excluded 14 dates and the extended dataset excluded 20 dates, both including training. The later run can use older data for training but no future labels.

**Fixed research basket** · CIPLA.NS, DRREDDY.NS, BANKBARODA.NS, PNB.NS, TATASTEEL.NS, HINDALCO.NS, BPCL.NS, IOC.NS, M&M.NS, HEROMOTOCO.NS, DABUR.NS, BRITANNIA.NS.

Monthly [reconstructed Nifty 500 membership](https://github.com/prathmeshgupta/nifty-pit-universe) was joined by its stated availability date. All twelve preselected securities were continuously represented. This is a survivor-selected subset with fixed sectors. The benchmark represents these twelve securities only.

A separate coverage check against [NSE delisting notices](https://www.nseindia.com/static/list/list-of-companies-proposed-to-be-delisted) found 460 dated records, including 86 distinct ISINs previously present in the membership file and delisted by end-2025. 0 matched this test basket. An identifier match does not establish how much shareholders received. A market-wide test needs historical prices, corporate actions and settlement values for removed and delisted names.

## Forward validation and reproduction

The forward ledger stores selections before future opens. Compare the same books over subsequent dates, including losing periods, costs and delayed reviews. Avoid replacing a rule with a past winner. Additional tuning requires a fresh evaluation sample.

Use the [locked protocol](v4-protocol.json) and [full results with daily equity and itemized fills](v4-validation.json). Run the verification command in the project README against the private snapshots.

- Protocol SHA-256 `2c0c22bc5235422322e2c6d3e8a8be7af565110ff614044f24e8b762a37fc291`
- Result SHA-256 `05e8920151af4daf50cc1015649f73f15862c857843bc4b2f869d3dca39cd40d`
- NSE workbook SHA-256 `a602f34a535f1f0acd7f26f2791ae9b6f1e512e72f57826ae0085c2c7427bc33`
