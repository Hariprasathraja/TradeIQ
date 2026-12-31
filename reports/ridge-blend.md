# TradeIQ V4.1 · Ridge + resilience

**Drawdowns improved against Adaptive ridge in both baskets. Consistent outperformance failed.** The blend beat passive in five of twelve reset windows, two on A and three on B. Over the continuous period it trailed buy and hold on A and led on B. Downside resilience alone earned more over the full period on both lists.

## Continuous test from 1 January 2016 to 14 December 2026

Each portfolio started with ₹100,000. Net returns include modeled costs and liquidation at the final close. Max drawdown is the largest daily close-to-close peak-to-trough decline. Annualized returns use elapsed calendar time.

| Basket | Portfolio | Net | Annual | Max drawdown | Double costs | Invested | Orders | Costs |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| A | Buy and hold | +490.32% | +17.60% | 35.67% | +488.73% | 98.9% | 32 | ₹1,315.96 |
| A | Adaptive ridge | +475.83% | +17.33% | 35.01% | +433.54% | 98.7% | 173 | ₹10,128.88 |
| A | Downside resilience | +447.02% | +16.79% | 29.98% | +436.80% | 97.8% | 85 | ₹5,689.83 |
| A | Ridge + resilience | +228.18% | +11.46% | 32.23% | +211.62% | 87.0% | 311 | ₹12,434.86 |
| B | Buy and hold | +483.15% | +17.47% | 41.93% | +481.85% | 98.1% | 32 | ₹1,300.00 |
| B | Adaptive ridge | +420.92% | +16.27% | 48.64% | +406.67% | 98.2% | 226 | ₹14,384.45 |
| B | Downside resilience | +767.12% | +21.80% | 33.95% | +750.41% | 98.3% | 103 | ₹7,267.39 |
| B | Ridge + resilience | +713.32% | +21.09% | 22.92% | +653.44% | 83.5% | 327 | ₹19,336.65 |

## Reset windows

The accounts restart in each row. The final window covers a partial year. The two baskets share calendar dates. The twelve comparisons therefore do not represent twelve independent market cycles.

| Basket | Start | End | Passive | Ridge | Resilience | Blend | Blend less passive | At double costs |
|---|---|---|---:|---:|---:|---:|---:|---:|
| A | 2016-01-01 | 2017-12-29 | +51.28% | +45.32% | +44.72% | +34.64% | -16.64 pp | -18.37 pp |
| A | 2018-01-01 | 2019-12-31 | -2.79% | +6.61% | +28.66% | +1.88% | +4.67 pp | +3.98 pp |
| A | 2020-01-01 | 2021-12-31 | +107.48% | +133.09% | +46.48% | +70.56% | -36.92 pp | -40.74 pp |
| A | 2022-01-03 | 2023-12-29 | +66.97% | +59.47% | +48.18% | +47.95% | -19.01 pp | -19.96 pp |
| A | 2024-01-01 | 2025-12-31 | +35.28% | +56.83% | +20.42% | +59.35% | +24.08 pp | +22.75 pp |
| A | 2026-01-01 | 2026-12-14 | +3.00% | +10.11% | +7.03% | +0.28% | -2.72 pp | -3.49 pp |
| B | 2016-01-01 | 2017-12-29 | +61.29% | +62.20% | +57.97% | +51.15% | -10.14 pp | -12.40 pp |
| B | 2018-01-01 | 2019-12-31 | -7.93% | -27.54% | -3.13% | -13.02% | -5.09 pp | -6.69 pp |
| B | 2020-01-01 | 2021-12-31 | +114.58% | +90.22% | +108.69% | +120.64% | +6.06 pp | +4.33 pp |
| B | 2022-01-03 | 2023-12-29 | +70.89% | +68.88% | +42.50% | +60.81% | -10.08 pp | -12.74 pp |
| B | 2024-01-01 | 2025-12-31 | +31.32% | +10.54% | +53.47% | +59.34% | +28.02 pp | +26.13 pp |
| B | 2026-01-01 | 2026-12-14 | -1.48% | +21.56% | +21.07% | +5.83% | +7.30 pp | +6.55 pp |

## Evidence and limits

Local protocol locked 2026-12-15T16:07:02.602613+05:30 before downloading the 32 price histories. Both baskets were chosen manually from long-listed survivors. These tickers were outside the preceding research cohorts. The calendar periods overlap earlier research. The sample does not measure delisting losses. All inspected data must now be treated as seen.

The model standardizes features within each decision date, fits ridge regression to past 63-session relative returns and downweights large residuals with Huber weights. Labels must mature before each forecast. Downside resilience receives 35% weight, rising to 65% when trailing loss reaches 6% or fewer than half the stocks are above their 200-session average.

Each strategy holds up to six names with at most two per sector and a retention buffer. The blend reviews names every 63 sessions. Every five sessions it checks the equal-weight basket’s drawdown from its 126-session peak and market breadth. A 10% loss or at most five stocks above their 200-session average reduces target exposure to 50%. Recovery requires losses of 6% or less and at least nine stocks above average. Review delays and opening gaps can cause additional losses. Cash earns zero.

Yahoo Finance adjusted daily prices start in 2012. Orders use the next common opening price, whole adjusted units and a drift band of 20% around target. The benchmark buys all 16 names once in equal initial rupee amounts. The blend and passive basket both pay the [modeled NSE delivery tariff](https://zerodha.com/charges/) with zero brokerage, STT, exchange fees, GST, SEBI, IPFT, stamp duty, ₹15.34 DP per stock sold per day and five basis points of one-way impact. The stress run doubles all charges. Historical tariff changes, individual taxes, subscriptions and actual execution costs remain unknown.

Passing requires profits above zero and above passive over the continuous test and all windows, including the doubled-cost runs. Drawdown must beat ridge and be no worse than passive. The existing conservative paired bootstrap uses 2,000 circular 63-session block resamples and the 5% / 3 lower quantile of annual relative return. The common-session coverage rule permits up to 3% excluded dates with no gap over ten calendar days.

**Basket A** · ASHOKLEY.NS, BAJAJ-AUTO.NS, CANBK.NS, FEDERALBNK.NS, MPHASIS.NS, PERSISTENT.NS, BIOCON.NS, AUROPHARMA.NS, TATAPOWER.NS, NHPC.NS, HAVELLS.NS, BATAINDIA.NS, BHEL.NS, BEL.NS, COLPAL.NS, MARICO.NS

Excluded 5 dates including training. Annual relative lower bound -11.82%. Failed checks include Ahead of passive in every period, Profitable and ahead at double costs, Positive block bootstrap lower bound.

**Basket B** · TVSMOTOR.NS, EICHERMOT.NS, INDIANB.NS, INDUSINDBK.NS, TATAELXSI.NS, SONATSOFTW.NS, GLENMARK.NS, DIVISLAB.NS, JSWENERGY.NS, TORNTPOWER.NS, VOLTAS.NS, BLUESTARCO.NS, BEML.NS, THERMAX.NS, EMAMILTD.NS, BERGEPAINT.NS

Excluded 12 dates including training. Annual relative lower bound -3.68%. Failed checks include Positive net return in every period, Ahead of passive in every period, Profitable and ahead at double costs, Positive block bootstrap lower bound.

## Real quote replay on 15 December 2026

The following is a retrospective demonstration. It starts from cash with 14 December daily signals, uses Yahoo’s first five-minute opening reference and marks to the last positive-volume bar. The opening interval showed zero reported volume. The bar price can differ from the official close. Values below include assumed delivery charges at entry and hypothetical sale. This is neither a realized fill nor a same-day intraday tariff calculation.

| Basket | Bar end IST | Portfolio | Simulated net P&L | Modeled costs |
|---|---|---|---:|---:|
| A | 15:30 | Buy and hold | ₹-190.86 | ₹478.54 |
| A | 15:30 | Adaptive ridge | ₹+304.73 | ₹390.72 |
| A | 15:30 | Downside resilience | ₹-178.09 | ₹406.28 |
| A | 15:30 | Ridge + resilience | ₹+344.80 | ₹394.90 |
| B | 15:30 | Buy and hold | ₹-419.60 | ₹463.91 |
| B | 15:30 | Adaptive ridge | ₹+635.14 | ₹358.81 |
| B | 15:30 | Downside resilience | ₹+68.30 | ₹355.30 |
| B | 15:30 | Ridge + resilience | ₹+635.14 | ₹358.81 |

The separate forward paper trials were initiated after the session on 15 December. The first eligible fill is at a later trading session’s open. Refresh daily observations after 17:00 IST for each basket. No broker orders are placed.

[All 32 price observations](ridge-quotes.csv) · [Protocol](ridge-blend-plan.json) · [Complete results and fill logs](ridge-blend.json)

Result SHA-256 `4e45b3e8ef0ba5f36b7570e57ccf327c818ee3ebf76770203c61abcfbc7ab306`
