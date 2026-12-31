# Volatility-adjusted adaptive strategy

**Decision on 30 December 2026 — keep this strategy in research.** It trailed the index ETF and had a deeper maximum loss in all three full tests. The existing paper accounts and recommendation rules remain unchanged.

## What happened to ₹1 lakh?

Returns below are cumulative after estimated trading costs and the final sale. A fall measures the largest decline from a previous high in daily account value, including starting cash. A smaller percentage is better.

| Stock group | Test period | Adjusted ending value | Adjusted return / fall | Previous adaptive return / fall | NIFTYAXIS hold return / fall |
|---|---|---:|---:|---:|---:|
| A | Jan 2024 – Nov 2026 | ₹1,12,643 | +12.64% / 20.52% | +15.46% / 20.05% | +22.90% / 15.48% |
| B | Jan 2024 – Nov 2026 | ₹1,07,456 | +7.46% / 20.08% | +9.90% / 19.73% | +22.90% / 15.48% |
| C | Jan 2025 – Nov 2026 | ₹1,00,706 | +0.71% / 16.82% | +0.72% / 17.12% | +10.68% / 15.30% |

Across five complete group-years, the adjustment made money five times and fell less than the ETF five times. It beat the ETF only once, in group A in 2024. The five tests cover just two calendar years and reset to cash each January. A continuous account can carry an unrecovered loss across years. For example, group A's worst fall ran from 27 September 2024 to 8 October 2026.

| Separate annual tests | Adjusted return / fall | ETF return / fall |
|---|---:|---:|
| A · 2024 | +11.54% / 10.12% | +9.89% / 10.79% |
| B · 2024 | +5.16% / 10.69% | +9.89% / 10.79% |
| A · 2025 | +5.17% / 5.48% | +10.43% / 7.80% |
| B · 2025 | +6.71% / 4.87% | +10.43% / 7.80% |
| C · 2025 | +3.27% / 6.28% | +10.43% / 7.80% |
| A · Jan–Nov 2026 | −5.95% / 18.79% | −0.53% / 15.36% |
| B · Jan–Nov 2026 | −6.30% / 18.94% | −0.53% / 15.36% |
| C · Jan–Nov 2026 | −3.19% / 16.65% | −0.53% / 15.36% |

## Why it fell behind

A separate diagnostic disabled stock purchases to isolate the timing decisions. These are comparisons of whole portfolios, so the differences include the effects of costs and changes in available cash.

| ETF-only portfolio | Jan 2024 – Nov 2026 | Jan 2025 – Nov 2026 |
|---|---:|---:|
| Hold continuously after staged entry | +22.90% | +10.68% |
| Use the existing defensive rule | +13.17% | +1.79% |
| Also scale exposure with volatility | +10.22% | +0.96% |

The strategy targeted only 40% exposure for 156 sessions. From the first defensive open on 14 January 2025 to the recovery open on 21 April, the ETF rose 5.00%. From 16 March to 4 August 2026 it rose 9.52%. These are ETF price changes between opens, before trading costs. The strategy missed part of both recoveries. Adding stocks helped group A relative to the adjusted ETF-only run and hurt groups B and C.

Trading costs also mattered. The adjusted portfolios spent roughly ₹3,218, ₹2,448 and ₹1,375 respectively, versus ₹151, ₹151 and ₹145 for ETF holding. Even adding the active costs back to the same trades would leave all three behind the ETF. At double costs, adjusted returns were +9.48%, +5.01% and −0.72%. Removing the purchase volume cap also produced zero full-period wins against the ETF.

Against a passive mix of 70% ETF and 30% stocks, none of the three adjusted portfolios earned more with smaller losses. Against equal stock allocations, only C did both at standard costs, and none did at double costs.

**Next experiment.** Keep most of the index exposure through recoveries and test whether a smaller, separately tracked stock allocation contributes enough to justify its costs. Reserve new dates before evaluating it. Repeatedly tuning to these same recoveries would overstate confidence.

## Method and limits

- The [protocol](volatility-plan.json) locked the rules and stock candidates before downloading prices. The project archive had no matching daily histories for the scored dates of these 96 stocks or the selected ETF. Market periods were familiar and some exchange snapshots had been seen. The groups share the same ETF and overlapping dates. This is historical research with new symbol histories, with no independent forward validation.
- Each group used 32 different stocks from 48 candidates. Prior turnover and available industry records defined the lists. Current listing records and filtering on later coverage and large price jumps introduce survivorship and selection bias. Adjusted Yahoo Finance histories can be revised. The study did not independently reconcile every historical bar against NSE.
- A and B used 713 of 717 sessions and C used 468 of 471. The initial run blocked C because of a zero-volume ETF bar on 1 November 2024. The aligned run dropped that warmup date for all instruments in C. No prices were filled. A and B results were identical across runs. Omitted dates can hide stops or losses.
- The ETF's annualized volatility estimate blends 20-day and 60-day daily return variances with weights of 70% and 30%. The invested target is 15% divided by estimated volatility, constrained to 40–100%. After initialization it normally moves at most 10 percentage points daily. The existing severe decline rule immediately targets 40% and exits stocks. Actual exposure can differ due to small trade limits, gaps and whole units. This targets exposure using ETF risk and provides no guaranteed loss limit.
- Previous stock selection, risk sizing, trailing stops and cooldowns remain. Decisions use prior closes. Opening prices determine simulated fills and affordability. Simultaneous fills and full sales may be optimistic. Buys are capped at 1% of lagged liquidity with a separate uncapped test. Delivery estimates use zero brokerage, 0.05% impact per side, exchange and regulatory fees, GST, stamp duty, securities transaction tax and ₹15.34 per sale for depository costs. See [Zerodha charges](https://zerodha.com/charges/) and [ETF tax treatment](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/stt-etfs). Actual charges and execution can vary. The model applies a common delivery schedule across dates and omits personal income tax, account overhead and interest on cash.
- The separate replay of the existing watchlist from January 2020 through 30 December 2026 returned +99.62% with a 21.22% fall versus +121.34% and 36.29% for NIFTYBEES. This reused history does not count toward the new tests.

## Reproduction

From the V5 directory run `.venv\Scripts\python.exe -B -m desk.vol_study` and then `.venv\Scripts\python.exe -B -m desk.vol_diagnostic`. Both read saved histories. The main replay checks the archived inputs and compares the results and ledgers with the saved copies.

[Full results](volatility-aligned-results.json) · [Daily balances](volatility-aligned-daily.csv) · [Simulated trades](volatility-aligned-trades.csv) · [Timing diagnostic](volatility-diagnostic.json) · [Initial run](volatility-results.json)
