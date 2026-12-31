# V5 strategy review · 15 December 2026

**Keep the current paper rules. Reject the tested trend adjustment.** The diagnostic replay reproduced the original V5 results for both baskets across 252, 756 and 1,260 sessions. Both baskets were already studied before this experiment. None of these comparisons is a fresh forward test.

## What helps

The assistant sizes whole shares after costs, checks risk at the next opening price and records skipped orders. It distinguishes paper reservations from hypothetical plans. Its cost filter kept the 1,260-session loss on the separate basket to 1.54%. Disabling just that threshold produced a 9.90% loss after charges. The existing rules have a role in rejecting low-margin trades.

## What fails

Returns below are cumulative over 1,260 sessions ending 15 December 2026. Each portfolio started with ₹100,000. V5's average exposure is the arithmetic mean of the fraction invested at each close, including flat days.

| Basket and rules | Net | Passive | Max drawdown | Avg exposure | Exits | Before costs | Costs |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original · V5 | +5.25% | +139.47% | 1.77% | 2.76% | 76 | ₹7,857 | ₹2,606 |
| Original · Trend test | −1.72% | +139.47% | 7.27% | 9.57% | 260 | ₹7,310 | ₹9,031 |
| Separate · V5 | −1.54% | +80.21% | 2.58% | 1.37% | 39 | −₹218 | ₹1,321 |
| Separate · Trend test | −9.72% | +80.21% | 9.98% | 10.76% | 280 | ₹138 | ₹9,858 |

- **Cash dominates.** On the separate basket, V5 held shares at the close on 224 of 618 eligible review days that started in the Trend regime. Passive drawdown reached 21.71%. V5's 2.58% decline reflects much lower invested capital. This does not establish superior stock selection.
- **The result depends on the basket.** Net profit per completed trade averaged ₹69.09 in the original basket and −₹39.46 in the separate basket. Even before modeled costs the separate basket lost ₹218 on the same fills. Lower fees alone would not fix that sample.
- **Selection is restrictive.** Of 5,834 separate-basket stock observations that passed all signal checks, 4,066 failed the cost hurdle, 1,709 were blocked for other reasons, and 59 became reservations. Twenty missed the opening band. A stock may qualify on multiple days.
- **The exit rule deserves testing.** The ten-session time limit ended 27 of 39 trades on the separate basket. Ten hit stops and two exited on market risk. None reached its target. A longer holding period might cut costs but also increases the time exposed to losses.
- **Consistency is missing.** Resetting to cash every 252 sessions produced five non-overlapping windows per basket on the same dates. V5 beat passive in zero original windows and one separate window. The one win was a 0.18% return against −1.55% passive.

## What changed in the test

The frozen V5 estimate measures ten-session performance relative to peers. For the experiment only, the cost gate also included a market growth estimate when the model identified a Trend. It took the lower of trailing 63- and 126-session average daily log returns on the equal-weight basket and compounded that rate over ten sessions if positive. The model still required a positive relative estimate. Ranking, portfolio limits, orders and exit rules were unchanged.

The trend adjustment lost to V5 in all six overlapping basket and horizon comparisons at base costs. Double-cost stress produced −5.06% and −9.99% in the two longest runs. The current paper desk uses the original estimate.

## Next experiment

Test whether a lower-turnover exit can improve net results. Keep the current entry rules and portfolio limits fixed. Compare net profit per trade, trade count, time invested, slippage sensitivity and drawdown. Evaluate any surviving change on a new, locked sample before changing the paper desk. Record real forward decisions separately because these dates and the survivor baskets are already known.

Open **Evidence → Strategy review** for the interactive breakdown. Run `.\.venv\Scripts\python.exe -m desk.review` to rebuild the [research export](decision-review.json) using the two archived inputs. This reads no broker credentials and writes no paper orders. See the [original study](decision-v5.md) for execution assumptions and limitations.
