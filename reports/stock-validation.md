# Individual stock scanner review

30 December 2026 · Paper research · ₹1,00,000 starting balance

**Decision — Keep the scanner in paper testing.** It reduced drawdowns in all five annual comparisons and had higher returns in two. In each of those two years it lost money. In zero years did it make a profit while also outperforming with a smaller drawdown.

## Fresh stock histories

Five years from 1 January 2008 through 31 December 2012, 1,210 common sessions. Returns are cumulative after estimated trading costs. Drawdown measures the worst drop from a previous daily portfolio high, starting with initial cash.

| Portfolio | Return | Worst drop | Trading costs | Ending value |
|---|---:|---:|---:|---:|
| Scanner, one group at a time | +1.73% | 3.70% | ₹1,412 | ₹1,01,733 |
| Scanner, allow additional positions | +6.70% | 5.75% | ₹3,637 | ₹1,06,699 |
| Buy and hold the same 32 stocks | +69.42% | 58.78% | ₹910 | ₹1,69,422 |

The scanner plans each group assuming no holdings. The primary simulation therefore waited for every position to close before taking another group. It held no shares at 475 closes and invested just 3.94% of equity on average. Of 46 completed trades, 19 earned money. Costs absorbed about 45% of the ₹3,145 gross gain. The alternative allowed new positions within the same risk limits and averaged 9.47% invested. Low exposure explains much of the protection and limits participation in rallies.

| Separate annual tests | Scanner | Hold 32 stocks | Scanner worst drop | Holding worst drop |
|---|---:|---:|---:|---:|
| 2008 | −0.67% | −50.55% | 0.67% | 57.87% |
| 2009 | +3.88% | +114.72% | 1.28% | 19.21% |
| 2010 | +0.35% | +39.74% | 2.44% | 13.14% |
| 2011 | −1.24% | −23.32% | 1.39% | 24.56% |
| 2012 | −0.56% | +57.18% | 1.99% | 7.41% |

Each year restarts from cash and liquidates at its final close. Do not compound the annual rows to recreate the continuous five-year test. With doubled costs the main strategy returned +0.32% versus +68.47% for the stock basket.

For the separate 2009–2011 comparison, the scanner gained 2.92% and fell up to 2.91%. NIFTYBEES gained 53.39% and fell up to 27.26%. The fund lacked 2008 coverage and a positive-volume final 2012 quote. Its history overlaps earlier work.

## Scope and limitations

- Before collection, the project recorded the rules, candidate order, prior price inventory and cost assumptions in [the plan](stock-validation-plan.json). The selected companies were already known. Their 2005–2012 historical bars were absent from the inventoried stock files. This is a historical transfer test with survivor and coverage bias. A second independent basket had only 27 qualifying companies out of 32 required.
- The current 32-stock watchlist has already been studied. A separate replay of 2020 through 29 December 2026 on those stocks returned +11.30% versus +373.48% holding those stocks and +122.39% holding NIFTYBEES. These reused results cannot validate future performance.
- Prices are adjusted Yahoo Finance NSE daily bars. Whole adjusted units may differ from historical tradable sizes. Seventeen incomplete test dates were omitted, so some exit timing and daily extremes may be missed. Four unusually large close changes above 35% in absolute value occurred in the 2005–2007 training data, including ABB in June 2007. Corporate-action adjustments may affect signals. None crossed that threshold in the test period.
- The model uses earlier completed outcomes only. It enters at a qualifying next open. A gap past an exit fills at the open. An ambiguous day counts the stop before the target. Remaining positions exit after 42 sessions or at test end. Actual executions, circuit limits and liquidity cannot be recovered from daily OHLC bars.
- Both controls buy whole units at the first open with idle cash left over. The basket starts in equal rupee sleeves. Delivery assumptions include zero brokerage, 0.05% adverse price impact each side, securities transaction tax, exchange and regulatory charges, investor protection charge, GST, stamp duty and ₹15.34 sale depository charge. See [Zerodha charges](https://zerodha.com/charges/). This applies a common cost model across years. Personal income tax, overhead and cash yield are excluded. The stress test charges the scanner twice its original fees on the same trades and re-sizes passive purchases to cover doubled charges.
- The [forward trial](stock-forward.json) begins with the first new verified market close. Keep the dashboard server running and the PC awake after 5 PM IST. No live orders are sent. Results are available in Recommendations → Individual stocks → Stock backtest and forward paper results.

[Full calculations](stock-validation-results.json) · [Full-period trades](stock-validation-trades.csv) · [Daily portfolios](stock-validation-daily.csv)

To reproduce from the pinned local inputs, run `.\\.venv\\Scripts\\python.exe -B -m desk.stock_study` in the V5 folder.
