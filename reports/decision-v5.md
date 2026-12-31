# TradeIQ V5 decision desk · 15 December 2026

**Verdict — failed the historical comparison.** The default rules trailed the passive portfolio in all three windows. The shortest run had only one completed trade. Average end-of-day exposure never reached 3% in these runs, so low drawdown largely reflects cash holdings. This build supports decision review and paper research. It has no order submission function.

## Results with ₹100,000 starting capital

All rows end on 15 December 2026. Returns are cumulative. DD is the maximum decline in marked V5 equity from its running peak, including starting capital. The baseline uses the same risk controls without the estimated-return cost filter.

| Start | Sessions | Baseline net | V5 net | Passive net | V5 DD | Mean exposure | V5 exits | V5 costs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 Dec 2025 | 252 | −4.60% | −0.16% | +1.80% | 0.40% | 0.33% | 1 | ₹45.49 |
| 21 Nov 2023 | 756 | −3.89% | +3.34% | +46.92% | 1.77% | 2.21% | 38 | ₹1,280.52 |
| 9 Nov 2021 | 1,260 | −1.56% | +5.25% | +139.47% | 1.77% | 2.76% | 76 | ₹2,605.64 |

| Sessions | Double-cost V5 | Double-cost passive | V5 exits |
|---|---:|---:|---:|
| 252 | 0.00% | +1.17% | 0 |
| 756 | 0.00% | +46.19% | 0 |
| 1,260 | +0.14% | +138.55% | 1 |

Doubled slippage and charges change the stock selection and size. The short runs with zero exits stayed in cash. [Full results, curves, assumptions and simulated fills](decision-v5.json) include both comparisons. The earlier exploratory decision-baseline.json used an older version of the opening risk checks.

## Separate test on 32 additional stocks

I fixed the [stock list, model fingerprint and criteria](decision-holdout-plan.json) before retrieving the additional prices. These names are absent from the saved earlier studies. I kept the original thresholds and used earlier bars of each new stock to fit the rolling model. The dates overlap the original study and the selection uses present-day survivors. This tests transfer to other stocks. It cannot substitute for a future trial.

| Sessions | V5 net | Passive net | V5 DD | Passive DD | Mean V5 exposure | V5 exits | V5 costs |
|---|---:|---:|---:|---:|---:|---:|---:|
| 252 | −0.40% | +2.48% | 0.48% | 8.80% | 0.64% | 4 | ₹148.50 |
| 756 | −1.16% | +27.75% | 2.52% | 19.39% | 1.07% | 18 | ₹622.00 |
| 1,260 | −1.54% | +80.21% | 2.58% | 21.71% | 1.37% | 39 | ₹1,320.91 |

At double costs V5 stayed in cash for all three runs. Passive gained 1.97%, 27.17% and 79.38%, respectively. [Full second-basket results](decision-holdout.json) cover 2,470 aligned sessions from the same starting date, with one excluded date including warmup. Run `.\.venv\Scripts\python.exe -m desk.holdout verify` from the project directory to verify the saved inputs and results. The stock holdout is now used. Any further strategy changes require new validation.

## What the evidence covers

- Yahoo adjusted daily OHLCV for 32 handpicked NSE stocks from the two V4.1 baskets. There are 2,470 aligned sessions starting 15 December 2016. One date was excluded across the entire panel including warmup. Using current survivors introduces selection bias.
- Rolling robust ridge predicts ten-session return relative to the group. Training labels end before each decision. The newest features use the completed close. The score blends the regression with a preference for lower downside variation. A stock can outperform a falling market while still losing money.
- Daily breadth and basket drawdown determine exposure and the mix of model scores. A qualifying stock must also cover modeled round-trip costs in its estimated relative return. This filter was introduced after seeing baseline results. The same dates were reused. Overlapping windows and the adaptive model do not supply independent unseen evidence.
- Each simulation starts with cash. Passive invests equal budgets in whole shares at the first open, leaves residual cash idle, and never rebalances. V5 buys only eligible next opens inside its band. The last session is for liquidation, with no new entries. Open gaps use the opening price. Intraday touches use stop first if both boundaries are reached. Marked daily drawdown may miss intraday losses.
- Each side assumes 5 bps slippage, zero brokerage, and modeled delivery levies, including GST and a ₹15.34 depository charge on sale. See [cost implementation](../risk/charges.py) and [rate reference](https://zerodha.com/charges/). These are assumptions across the full history. Adjusted prices, same-day sales, real spreads, partial fills, tariff changes, individual taxes and opportunity cost can all change realized performance.
- Passing the historical screen requires a positive net return and excess return, at least 20 closed trades, and no drawdown halt in every window under both cost assumptions. Passing would still require independent validation.

## Forward evidence

The first paper observation freezes settings, rules and universe and records a timestamp and panel fingerprint. Decisions reserve the next session only. A missed review cannot create retroactive entries. Existing reservations and holdings use observed bars during catch-up. A missing common date may be indistinguishable from a holiday. Check the event log after gaps.

Keep the model fixed during the trial. Review after 252 follow-up closes and at least 20 exits. Compare estimated liquidation values after costs, coverage, turnover, exposure, drawdown and the passive result. Missed observations, a halt, a loss or failure to beat passive fail the forward check. A successful sample would need replication across markets and independent periods. Avoid tuning the rules against the trial while counting it as unseen.

The saved input is `data/private/desk/initial.csv.gz`. The report contains SHA-256 identifiers for the aligned panel and decision code. Run this from the project folder in PowerShell to reproduce the original report in memory even after refreshing prices.

```powershell
.\.venv\Scripts\python.exe -c "from desk.service import CACHE,load; from desk.evaluation import study,Limits; r=study(load(CACHE/'initial.csv.gz'),Limits()); print([(x['sessions'],x['normal']['net'],x['normal']['passive']) for x in r['runs']])"
```
