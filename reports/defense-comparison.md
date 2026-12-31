# Why the strategy beat equity in three of eight trials

December 29, 2026 · [Open dashboard](http://127.0.0.1:8505/?study=v81) · [Year-end baseline](year-end-decision.md) · [Full results](shock-results.json)

**Decision — keep V8.1 frozen and the challenger in research.** A 70% equity, 30% gold portfolio with selective crash protection improved the historical score to 6/8. Passive 70/30 also scored 6/8. The active rule added value during one crash in this sample. The tests do not demonstrate dependable outperformance or justify live trading.

## Where the five misses came from

Every original valid period made money. A win requires positive net return, higher net return than buying and holding NIFTYBEES and lower maximum drawdown under both normal and doubled modeled costs. All eight valid periods are shown. The ninth failed the fill checks. The first two numeric columns add to the third before rounding.

| Start | Passive 85/15 minus equity, pp | V8.1 minus 85/15, pp | V8.1 minus equity, pp | Defensive sessions | Additional fees vs 85/15 |
|---|---:|---:|---:|---:|---:|
| 2016-10-27 | −3.76 | 0.00 | −3.76 | 0 | ₹0 |
| 2017-11-02 | +0.65 | −1.17 | −0.52 | 18 | ₹91 |
| 2018-11-09 | +0.67 | −1.32 | −0.65 | 7 | ₹75 |
| 2019-11-25 | +3.09 | +9.66 | +12.75 | 50 | ₹217 |
| 2021-12-03 | +0.55 | −3.76 | −3.21 | 53 | ₹365 |
| 2022-12-08 | −2.00 | 0.00 | −2.00 | 0 | ₹0 |
| 2023-12-15 | +1.18 | 0.00 | +1.18 | 0 | ₹0 |
| 2024-12-26 | +9.31 | +1.71 | +11.03 | 37 | ₹208 |

These are paired comparisons at normal cost. Each starts with ₹100,000. A percentage point equals ₹1,000. The 85/15 comparison includes differences in allocation, execution and costs. The second column of differences isolates the net effect of active decisions versus holding the same initial mix.

- The gold allocation and its execution costs explain the 2016 and 2022 starts. The active strategy matched the passive 85/15 portfolio exactly.
- During the 2017, 2018 and 2021 starts, reallocating to defense erased a small passive lead. These decisions reduced returns by 1.17, 1.32 and 3.76 points. Extra fees alone explain only about 0.09, 0.08 and 0.36 points. The two adjacent 2018 windows include the same selloff across a reset boundary.
- Disabling protection entirely would sacrifice its strongest contribution. The 2019–20 crash period gained 9.66 points from the active decisions versus passive 85/15. In the final period, the passive mix already accounted for 9.31 of the 11.03 points over equity.

## Two changes tested separately

1. [Deeper decline rule](defense-plan.json). Wait for a 20% decline from the 126-session high instead of 12%. Leave all other settings intact. [First study results](defense-results.json).
2. [Shock defense](shock-plan.json). Start at 70% equity and 30% gold. Require the V8.1 selloff and trend conditions plus either a one-day loss of at least three standard deviations measured over the preceding 63 daily returns or a drawdown of at least 20%. Move to 40% equity, 40% gold and 20% cash. Keep the original recovery, cooldown, exceptional decline, turnover and execution rules. This rule was specified after seeing the first study. It is a research candidate.

| Original eight valid periods | Wins | Mean net return | Mean net at double costs | Worst drawdown | Fills | Total modeled charges |
|---|---:|---:|---:|---:|---:|---:|
| V8.1 | 3 | 15.17% | 14.58% | 23.12% | 116 | ₹4,563 |
| Deeper decline | 6 | 14.63% | 14.14% | 29.32% | 100 | ₹3,783 |
| Shock defense | 6 | 16.65% | 16.17% | 20.22% | 100 | ₹3,709 |
| Passive 70/30 | 6 | 15.81% | 15.35% | 25.57% | 96 | ₹3,574 |
| Passive 85/15 | 6 | 14.53% | 14.07% | 30.77% | 96 | ₹3,607 |

Returns are arithmetic means across 252-session resets. Drawdown, fills and charges use normal costs. Charges are summed across the eight independent account resets. Shock defense matched passive 70/30 in seven valid periods. It gained 6.74 percentage points versus passive 70/30 in the crash period. The equity win count improved because of allocation. Protection improved the crash outcome. Each active strategy cleared all three passive controls at the final checkpoint in at most one period. None passed all four checkpoints in any original period.

## Sensitivity to markets and starting dates

Wins over the corresponding equity ETF at normal and doubled costs. A common denominator requires valid executions for all compared portfolios.

| Historical sample | V8.1 | Deeper decline | Shock defense | Passive 70/30 | Profitable shock defense |
|---|---:|---:|---:|---:|---:|
| Original dates | 3/8 | 6/8 | 6/8 | 6/8 | 8/8 |
| Starts shifted back 126 sessions | 2/9 | 2/9 | 3/9 | 2/9 | 9/9 |
| Initial US-listed pairs | 9/18 | 8/18 | 10/18 | 10/18 | 14/18 |
| Supplementary Indian pairs | 6/8 | 6/8 | 7/8 | 7/8 | 8/8 |
| Additional US-listed pairs | 21/80 | 14/80 | 23/80 | 21/80 | 58/80 |

The additional US sample includes five funds over the same 16 periods. Its 80 outcomes share dates and defensive assets. Shock defense made money in 58 of 80 at both costs, versus 59 for V8.1. It earned an average 9.27% at normal costs versus 9.69% for passive 70/30. Its worst individual net loss was 17.79% at normal costs. A shifted start erased much of the original improvement. Do not combine these rows into a single probability of success.

Requiring success under all five execution settings, including next-close fills, next-close with double charges and a tighter 0.25% volume limit, produced 6/8 original wins and 20/79 additional US wins for shock defense. Only one supplementary Indian period remained feasible under the tighter volume cap. The Indian result is especially sensitive to liquidity.

## Evidence and exclusions

Both studies used the existing daily engine as the control. All original portfolios, modeled charges, net returns and drawdowns at 21, 63, 126 and 252 sessions were checked against the frozen archive. Orders use prior closing data, whole adjusted units, constrained cash, a participation cap, expiry, exit estimates and final liquidation. Normal execution uses the next open. Indian costs include modeled charges, slippage and impact. US tests use the existing dollar proxy, $10,000 starting capital and zero-yield residual cash. Actual fills, personal taxes, foreign exchange costs and precise historical spreads are excluded.

The first test used ITOT, VEA and VWO paired with GLDM. The second used IJH, IJR, VPL, VGK and ACWI paired with IAU. The additional symbols were specified before their evaluation, but market dates overlap earlier research. These are historical transfer checks. No future prices were generated or counted in either live paper ledger.

The first study rejected all three supplementary Indian pairs. Yahoo returned no UTINIFTETF.NS data. That omission remains. The supplementary study separately checked the [December 19](https://archives.nseindia.com/content/historical/EQUITIES/2019/DEC/cm19DEC2019bhav.csv.zip) and [December 20](https://archives.nseindia.com/content/historical/EQUITIES/2019/DEC/cm20DEC2019bhav.csv.zip) 2019 GOLDBEES unit mismatch and the [November 25](https://archives.nseindia.com/content/historical/EQUITIES/2021/NOV/cm25NOV2021bhav.csv.zip) and [November 26](https://archives.nseindia.com/content/historical/EQUITIES/2021/NOV/cm26NOV2021bhav.csv.zip) 2021 BSLNIFTY mismatch against NSE archives, adjacent prices and traded quantities. It retained the Yahoo inputs unmodified. Four of twelve resulting periods failed fill checks. BSLNIFTY contributed two valid periods, and NIFTY1 contributed six. [Input inventory](../data/private/desk/year-end-comparison/inputs.json) · [Additional records](../data/private/desk/year-end-comparison/shock/inputs.json)

To reproduce both reports offline in the project directory, run these commands.

```powershell
.\.venv\Scripts\python.exe -B -m desk.defense_study verify
.\.venv\Scripts\python.exe -B -m desk.shock_study verify
```
