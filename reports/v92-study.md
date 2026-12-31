# V9.2 · Adaptive equity, gold and cash

31 December 2026 · [Open Recommendations on this computer](http://127.0.0.1:8505/?study=recommendations)

**Decision — keep this as a separate paper trial.** Reducing the equity allocation limited some declines but missed part of the recovery. The simpler monthly portfolio finished ₹5,355 ahead with a smaller worst fall. V9.2 does not replace the recommendation cards or submit orders.

## Historical results

Each portfolio started with ₹1,00,000 on 1 January 2024. The final sale was on 30 December 2026. Returns are cumulative after estimated trading costs. Worst fall is the largest decline from a previous daily portfolio high.

| Portfolio | Net return | Worst fall | Trading costs | Return at double costs |
| --- | ---: | ---: | ---: | ---: |
| V9.2 | +19.62% | 12.81% | ₹444 | +19.29% |
| V9.1 | +24.56% | 12.29% | ₹618 | +23.31% |
| V9.0 | +27.09% | 12.50% | ₹1,780 | +21.76% |
| Hold NIFTYBEES | +18.48% | 15.21% | ₹149 | +18.33% |
| Hold the ETF mix | +24.43% | 13.47% | ₹161 | +24.27% |
| Monthly ETF mix | +24.97% | 12.26% | ₹237 | +24.73% |

Both ETF mixes start with 85% NIFTYBEES, 10% GOLDBEES and 5% cash. One holds its units after purchase. The other reviews the weights monthly with a tolerance. The [registered test](v92-plan.json) required profitable outperformance and smaller falls across both cost levels and all complete years. It also required at least 3 percentage points more per year and a 20% smaller relative decline against equity over the full period. The main comparison achieved **0.34 points and 15.79%**.

### What changed the result

V9.2 ended March 2026 ₹2,174 ahead of the monthly mix. It then targeted 50% equity from April through November. Cash rose to 40% for August through November as gold weakened. By the November close, V9.2 was ₹5,086 behind. It returned to 85% equity in December. See [monthly targets](v92-targets.csv) and [daily balances](v92-daily.csv).

| Separate cash restart | V9.2 | Hold NIFTYBEES | Monthly ETF mix |
| --- | ---: | ---: | ---: |
| 2024 | +10.03% | +9.58% | +10.03% |
| 2025 | +18.15% | +11.48% | +16.06% |
| 2026 through 30 December | −8.62% | −3.57% | −3.08% |

V9.2 beat equity with a shallower fall in 22 of 23 rolling one-year periods and the monthly mix in 12 of 23. Five periods lost money. The windows overlap by 11 months and the missing November 2024 opening session excludes one start. These are previously studied dates. The longer allocation-only replay from 2020 returned 109.23% with a 27.47% fall. Holding equity returned 121.34% with a 36.29% fall. The monthly mix returned 127.83% with a 30.90% fall.

### Selection rules

At each month end, each fund earns one point for closing above its 200-session average and another for closing higher than 126 sessions earlier.

| Equity points | Equity target | Gold if both gold checks pass | Gold otherwise |
| --- | ---: | ---: | ---: |
| 2 | 85% | 10% | 10% |
| 1 | 70% | 20% | 10% |
| 0 | 50% | 25% | 10% |

Cash gets the remainder. With two equity points, up to 10% of the total can move from the index ETF to at most two stock sectors. The stock test requires at least eight V9.0 trades closed strictly before the decision date in the last 365 days, from at least three entry months. Each trade is compared with investing the same budget in NIFTYBEES. A majority must beat the ETF using both timing assumptions for intraday stop exits. Total differences must be positive under each assumption. Both normal and doubled cost tests must pass.

The main historical test bought **zero stocks**. The exact-security-ID variant bought two and trailed its ETF-only counterpart at double costs. [Matched trades](v92-matches.csv) therefore contain only the stricter variant. The evidence falls short of a reliable stock advantage.

The model uses the [V9.0 execution and fee assumptions](v90-study.md), including whole units, next-open entries, trailing liquidity limits, stop rules, estimated slippage, regulatory charges, transaction taxes, stamp duty, GST, depository charges and final sale costs. Doubling costs re-evaluates eligibility and quantities. Personal tax, account overhead and cash interest are excluded. Incomplete price histories can miss intraday moves. Live fills and costs can differ.

## Axis fund check

**The registered secondary test failed data validation.** The original plan used the old names AXISNIFTY and AXISGOLD. The [correction record](v92-funds.json) matches NIFTYAXIS and GOLDAXIS to the same security IDs before and after the 3 July 2026 name change. Earlier studies used NIFTYAXIS. The pair tests different funds on overlapping market dates and cannot provide independent market evidence.

The adjusted histories showed implausible one-session price changes on 23 July 2020. The [separate diagnostic](v92-axis-diagnostic.json) omitted that session for both funds without inventing prices. Identifying the outlier used a later observation. This retrospective calculation cannot validate the strategy. From 2020 through the cutoff, adaptive allocation returned 120.41% compared with 143.27% for NIFTYAXIS and 138.95% for the monthly mix. The same portfolio keys are used internally for both sets of funds.

## Forward trial and replay

In **Recommendations → V9.2 → Forward check**, the dashboard reads the existing verified V9.0 and V9.1 evidence and creates a separate month-end decision. The first decision uses the 31 December 2026 close. Only later sessions count toward returns. The first comparison is due on 29 January 2027, with six scheduled periods ending by 30 June. Each uses a separate ₹1 lakh starting balance and includes sale costs. Missed decisions are skipped. Keep dashboard paper reviews running after 5 PM IST. No Windows scheduled task or broker access is required.

[Forward registration](v92-forward.json) · [Full results](v92-results.json) · [Orders](v92-orders.csv) · [Rolling windows](v92-rolling.csv) · [Strategy](../desk/v92_engine.py) · [Tests](../tests/test_v92.py)

For the main historical results, filter by panel 2024-2026, case Standard, method V9.2 and scenario 1. The original data environment can replay the checks below. The fund loader uses the verified current ticker aliases. The raw fund files and live paper receipts stay local.

```powershell
.\.venv\Scripts\python.exe -B -m desk.v92_funds
.\.venv\Scripts\python.exe -B -m desk.v92_study run
.\.venv\Scripts\python.exe -B -m desk.v92_diagnostic
```
