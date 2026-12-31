# Why V8.1 stays frozen

[Open the comparison](http://127.0.0.1:8505/?study=v81) · [Original V8.1 plan](v81-plan.json) · [Shock Defense registration](shock-forward.json) · [Historical study](defense-comparison.md)

V8.1 keeps reading verified market prices and simulating orders. The freeze fixes the strategy, fees, execution rules, benchmarks and scoring criteria chosen before the first signal. If the rules changed after seeing a weak result, the record would combine two different strategies. Preserving the original record makes it possible to measure whether a change actually helped.

## What changed on December 30, 2026

Shock Defense is the leading research candidate. Its historical score improved to six wins in eight valid original periods, but passive 70/30 also won six. Seven periods produced the same results as passive 70/30. The only additional benefit came during the crash period. The new comparison tests whether the extra rules add value on subsequent market observations.

The read-only comparison was registered at 10:36 IST, after the market had opened. It uses the December 30 verified close for the first signal. It gives no credit for the December 30 open. Five simulated portfolios each start with ₹100,000 on the same date. They use the same ETF prices and modeled trading costs.

| Record | Signal | Earliest simulated entry | Scheduled 21st close |
|---|---|---|---|
| Original V8.1 | December 29, 2026 | December 30 | January 28, 2027 |
| Shock Defense and matched controls | December 30, 2026 | December 31 | January 29, 2027 |

The second row uses Shock Defense, a separate calculation of the V8.1 rules, NIFTYBEES buy-and-hold, passive 70/30 and passive 85/15. It does not reset or modify the original V8.1 record. The comparison replays the saved NSE observations and stops at 21 scored sessions. Estimated exit costs reduce reported values. Its timing checks use the source observation timestamps. It is a research calculation, with no separate order submission or account.

Results require valid fills, timely data, positive net return, higher net return and a smaller maximum drawdown than each of the four alternatives at normal and doubled modeled costs. Ties fail the strict test. If the defensive trigger never fires, Shock Defense may match the passive 70/30 portfolio. A single window cannot prove consistent profitability. No result switches strategies automatically.

## Daily operation

Keep the PC awake, online and the dashboard server running after 5 PM IST until the close is verified. Leave paper reviews enabled. If the dashboard server has stopped, open [start.bat](../start.bat) and visit the [comparison page](http://127.0.0.1:8505/?study=v81). The dashboard reads the same verified inputs for the new comparison, without adding a scheduled task. The comparison panel includes an evidence download. Only one scored Shock Defense session is possible before the end of 2026.
