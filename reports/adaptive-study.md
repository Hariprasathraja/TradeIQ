# Fully invested adaptive strategy

**Decision — Keep this strategy in research.** It used most spare cash in normal conditions and improved on the previous hybrid's return in all three new stock samples. It also increased the worst decline relative to that hybrid in all three. The strategy did not pass the combined profit, return and drawdown test.

## New stock samples

Starting cash was ₹1,00,000 for each simulation. Percentages show cumulative returns after estimated trading costs. The last two columns show the largest decline from a previous daily high, including the initial cash balance.

| Period | Previous hybrid | Reinvest only | Adaptive | Hold ETF | Adaptive decline | ETF decline |
|---|---:|---:|---:|---:|---:|---:|
| Jul 2016 – Dec 2018 | +26.93% | +29.12% | +33.16% | +33.08% | 12.74% | 14.34% |
| Jul 2019 – Dec 2020 | +12.43% | +15.77% | +20.18% | +19.46% | 20.15% | 34.18% |
| Jul 2022 – Dec 2023 | +44.50% | +45.81% | +48.98% | +39.78% | 13.07% | 9.46% |

The first advantage over the ETF was just 0.08 percentage points. Doubling modeled costs reversed that result to +30.43% versus +32.90%. In the second sample, higher charges kept some stocks from qualifying. Doubling costs on the exact original trades instead gave +19.67%. The third sample produced the largest lead over the ETF and a deeper drawdown. It also trailed the passive 70% ETF and 30% stock portfolio (+70.11%) and the equal stock basket (+155.27%).

### Calendar-year resets

Each year starts with cash. The partial July–December periods are reported separately to avoid counting them as full years.

| Year | Adaptive | Hold ETF | Adaptive decline | ETF decline |
|---|---:|---:|---:|---:|
| 2017 | +32.29% | +27.85% | 5.58% | 4.18% |
| 2018 | +4.84% | +4.52% | 12.75% | 14.33% |
| 2020 | +17.72% | +14.96% | 20.36% | 34.17% |
| 2023 | +26.83% | +20.47% | 8.18% | 6.93% |

The adaptive strategy beat the ETF with a lower drawdown in two of four complete years and all three passive benchmarks in just one, 2018. Doubling charges reduced these counts to one and zero. In the separate second-half tests it returned −3.71% versus −1.26% in 2016, +1.14% versus +3.74% in 2019 and +18.36% versus +15.78% in 2022.

### How new was the evidence?

The [registered plan](adaptive-plan.json) froze the rules before downloading the new histories. The project inventory contained no daily price files for these 96 stock symbols during their scored periods. The primary comparisons use previously available NIFTY1 and SBINIFTY50 prices because the new funds missed the required starting liquidity, data coverage or continuity. Market dates and isolated price snapshots overlap earlier research. Current listings, full-period coverage and large price-change filters can bias the results toward surviving securities.

A supplemental test required both new stock and new ETF histories. Only 2023 with NIFTYAXIS qualified. It returned +27.20% versus +21.50% holding the ETF, with a worse decline of 7.90% versus 6.57%. This overlaps 2023 above and is not a fifth independent year.

## Current watchlist and older research

A separate replay of the dashboard's 32-stock watchlist and NIFTYBEES from 2020 through 30 December 2026 gained 93.07%, versus 90.47% for the previous hybrid and 121.34% for holding NIFTYBEES. Declines were 20.53%, 17.36% and 36.29% respectively. In 2026 alone the adaptive version lost 9.38% versus a 3.57% loss for the ETF, with declines of 19.56% and 14.81%. These are reused historical data. No returns here are live profits.

Across 17 overlapping annual tests on three previously studied baskets, only three combined profit, a lead over the ETF and a lower decline. The adaptive strategy trailed the ETF in each of those three full periods.

## Rules and assumptions

- Retain monthly stock ranking, risk-limited sizing, up to five positions, a 30% stock purchase budget, trailing stops and the 20-session re-entry wait. At each eligible open, use remaining cash for whole ETF units. Intraday sale proceeds become available at the next eligible open.
- Sell stocks and target 40% in the ETF when its close is at least 10% below its 126-session high and more than 3% below its 200-day mean. Resume normal investing on reaching the mean or recovering to within 5% of the high. The reinvest-only comparison retains the earlier defensive switch.
- Average normal-market cash was 0.42%, 0.22% and 0.47% respectively. Whole units, purchase limits and stop timing leave some cash. The strategy does not borrow.
- The baseline caps purchases at 1% of recent median liquidity. Passive orders continue across opens until filled or unable to afford another unit. The dashboard also compares removing that cap on all purchases. Sales assume full liquidity. Adjusted Yahoo Finance daily bars cannot establish exact fills or intraday paths.
- Delivery estimates use zero brokerage, 0.05% price impact per side, STT, exchange fees, regulatory and investor protection charges, GST, stamp duty and a ₹15.34 depository charge on sale. See [Zerodha charges](https://zerodha.com/charges/). This is a uniform cost model. It excludes personal taxes, account overhead and interest on cash. The stress test doubles all modeled charges and reruns selection.

[Results](adaptive-results.json) · [Additional checks](adaptive-checks.json) · [Current watchlist](adaptive-watchlist.json) · [Trades](adaptive-trades.csv) · [Daily history](adaptive-daily.csv)

Replay the registered study and supplemental checks offline from the V5 project environment with `python -m desk.adaptive_study` and `python -m desk.adaptive_checks`.
