# December 31, 2026 · Trading assistant decision

[Open the year-end panel](http://127.0.0.1:8505/?study=v81) · [Replay results](year-end-history.json) · [Frozen plan](v81-plan.json) · [Daily reviews](feed-recovery.md)

**Keep V8.1 in paper trading.** It reduced drawdown much more often than it beat equity buy-and-hold. The frozen rule requires both. Nine historical trials did not establish consistent outperformance, and the December deadline allows at most two new scored sessions.

## What is ready by year end

The dashboard runs V7.0 and V8.1 together, retries delayed files, and records actual review times. The December 29 V8.1 close established the initial signal. December 30 and 31 can show whether the simulated orders fill, what charges the model deducts and how the two closing values compare with the benchmarks. The dashboard updates the report from saved evidence. The download includes the plan digest, V7.0 results, V8.1 observations and historical tests. Reviews posted in January cannot earn December deadline credit. A late review in December retains its late flag.

These two dates cannot satisfy the five-session fill check or the 21-session performance checkpoint. The first locked comparison is scheduled for January 28, 2027. No automatic promotion, broker connection or change to the strategy is part of the December release.

## Historical evidence available now

Across both normal and doubled modeled costs, 8 of 9 complete periods passed the initial fill requirements. All 8 valid periods finished profitable. V8.1 reduced maximum drawdown in 7 and beat NIFTYBEES with less drawdown in 3. Only 1 cleared the final 252-session test against **all three** benchmarks. None cleared all four checkpoints. The passive 85/15 portfolio sometimes held the same positions, and a tie fails the registered rule.

The table gives **net return / maximum drawdown** at normal modeled costs. Each row starts with ₹100,000 per portfolio. The [full evidence](year-end-history.json) includes both cost settings at 21, 63, 126 and 252 sessions.

| First scored day | Last day | V8.1 | NIFTYBEES | Passive 70/30 | Passive 85/15 |
|---|---|---:|---:|---:|---:|
| 2016-10-27 | 2017-11-01 | +17.24% / 8.57% | +21.00% / 8.45% | +13.57% / 8.79% | +17.24% / 8.57% |
| 2017-11-02 | 2018-11-07 | +2.25% / 10.15% | +2.77% / 13.99% | +4.14% / 8.49% | +3.42% / 11.28% |
| 2018-11-09 | 2019-11-22 | +13.44% / 7.07% | +14.09% / 10.48% | +15.52% / 5.05% | +14.76% / 7.16% |
| 2019-11-25 | 2020-11-24 | +20.90% / 23.12% | +8.15% / 36.29% | +14.35% / 25.57% | +11.24% / 30.77% |
| 2020-11-25 | 2021-12-02 | Invalid fills | Invalid comparison | Invalid comparison | Invalid comparison |
| 2021-12-03 | 2022-12-07 | +3.73% / 13.79% | +6.94% / 15.71% | +8.04% / 10.35% | +7.49% / 12.48% |
| 2022-12-08 | 2023-12-14 | +24.78% / 6.13% | +26.77% / 8.08% | +22.91% / 4.31% | +24.78% / 6.13% |
| 2023-12-15 | 2024-12-24 | +14.27% / 8.74% | +13.09% / 10.49% | +15.49% / 7.72% | +14.27% / 8.74% |
| 2024-12-26 | 2025-12-31 | +24.76% / 4.93% | +13.73% / 8.06% | +32.45% / 4.40% | +23.05% / 5.34% |

The invalid period started on November 25, 2020. The archived equity opening price was ₹154.74 after a ₹139.38 close. The base equity benchmark filled 645 of 717 requested units, below the 90% requirement. The doubled-cost V8.1 portfolio filled 548 of 609 equity units, also below 90%. That trial remains in the evidence as a failure.

## Method and limits

The [replay](../desk/year_end_history.py) takes the latest complete 252-session block ending December 31, 2025 and works backwards through all full blocks with enough warmup. Each starts with the preceding 232 closes and a separate signal day. Scored dates never overlap. Indicator histories can overlap earlier periods. Each trial uses the locked V8.1 daily execution and decision code. It simulates next-open fills, whole units, participation limits, fees, slippage, impact and staged exits. It excludes personal income tax, cash yield and actual broker fills.

The stored V8.0 Indian ETF archive and its existing corrections were used previously in strategy research. The prior close comes from the preceding archived row. The simulation assumes timely inputs and cannot test real publication delays. This is retrospective evidence, and it adds zero observations to the forward ledger. None of the reported frequencies is a prediction of future profits.
