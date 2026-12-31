# ETF core and selective stocks

**30 December 2026 · Research decision**  
Keep the current paper accounts unchanged. The new strategy improved returns over the previous volatility strategy in all three groups, but **zero of three** beat their ETF while also reducing the worst fall. Only one group bought stocks. This is too little evidence to use it for real trades.

## Results on ₹1,00,000

Each row starts with cash. Returns are cumulative after estimated costs and final sales. A fall is the largest percentage decline from a previous high in daily account value. The 85% ETF target is a minimum allocation objective at purchase. Unused stock money goes to the ETF.

| Test | Period through 30 Nov 2026 | ETF | Stock entries | Ending value | Strategy return / fall | ETF return / fall | Previous volatility return / fall |
|---|---|---|---:|---:|---:|---:|---:|
| D | Jan 2024 onward | BSLNIFTY | 8 | ₹1,19,877 | +19.88% / 15.95% | +19.52% / 15.40% | +14.65% / 17.19% |
| E | Jan 2025 onward | BSLNIFTY | 0 | ₹1,11,060 | +11.06% / 15.06% | +11.06% / 15.06% | +3.78% / 17.44% |
| F | Jan 2026 onward | IDFNIFTYET | 0 | ₹97,631 | −2.37% / 15.38% | −2.37% / 15.38% | −5.13% / 11.34% |

D's extra ₹357 came with a 0.55 percentage point larger fall. Average stock exposure was just 2.37% in D, zero in E and F. Average ETF weights were 97.38%, 99.69% and 98.29% respectively. Actual positions can drift or be limited by liquidity and cash.

- **Turnover fell.** D had 32 transactions and ₹503 of costs versus 114 transactions and ₹1,739 under the previous strategy. Holding its ETF cost ₹149.
- **The advantage was fragile.** Two of eight stock positions made money. In a separate diagnostic, omitting INDNIPPON reduced D to +17.99%. Omitting JUBLPHARMA instead reduced it to +18.24%. Each fell below +19.52% for the ETF. These are historical examples only.
- **Doubling costs** reduced D to +19.55% versus +19.36% for its ETF. D still had a larger fall. E and F again matched their ETFs at +10.91% and −2.51%. Removing purchase volume limits also produced no full-period success. Small rounding and cash reinvestment differences can arise even without stock trades.
- **Other passive benchmarks** also mattered. The passive 85/15 mix earned +19.72%, +8.09% and −4.01%. In D its fall was smaller at 15.59%. Equal stock allocations earned +36.95%, −12.95% and −11.19%, with falls of 29.13%, 22.73% and 21.16%. Dividing a small account across expensive stocks leaves idle cash. D's passive mix left about ₹5,035 uninvested.

## Why stock picks were rare

| Group | Quarterly reviews | Top-five observations | Passed all initial checks | Also cleared forecast cost hurdle | Actual stock buys |
|---|---:|---:|---:|---:|---:|
| D | 12 | 60 | 16 | 14 | 8 |
| E | 8 | 40 | 5 | 1 | 0 |
| F | 4 | 20 | 0 | 0 | 0 |

The same company can appear in several reviews. Passing an initial screen does not ensure a purchase. The strategy also considers current holdings, sectors, cooldowns, price gaps, risk, liquidity and affordability. In E the one candidate that passed the cost check was PGHL on 1 July 2025. One share at about ₹5,624 exceeded the prior close's 5% budget of ₹5,378. In F the market condition alone ruled out 15 of 20 observations. The other five failed one or more company checks.

## Annual checks

These tests start over each January. None of the three complete group-years both beat the ETF and reduced the worst fall. F is one partial year and is counted only once in the full test table.

| Group | Period | Strategy return / fall | ETF return / fall |
|---|---|---:|---:|
| D | 2024 | +7.55% / 10.86% | +6.61% / 10.58% |
| D | 2025 | +11.20% / 9.73% | +10.80% / 9.63% |
| E | 2025 | +10.80% / 9.63% | +10.80% / 9.63% |
| D | Jan–Nov 2026 | −1.38% / 15.28% | −0.60% / 15.13% |
| E | Jan–Nov 2026 | −0.60% / 15.13% | −0.60% / 15.13% |
| F | Jan–Nov 2026 | −2.37% / 15.38% | −2.37% / 15.38% |

**Separate replay.** On the familiar watchlist from January 2020 through 30 December 2026, the strategy returned +126.74% with a 34.00% fall, versus +121.34% and 36.29% for NIFTYBEES. Only this one of seven reused full histories achieved both aims against the ETF at standard costs. It is excluded from the new tests.

## What was actually new

The [strategy and selection protocol](index-core-plan.json) was recorded before the new download. The project inventory found no matching daily price histories for the 96 selected stock tickers over their scored periods. The periods overlap. D and E used some previously seen BSLNIFTY data. Only F had new daily histories by ticker for both the stocks and ETF. It covers eleven months, with no individual stock purchases. None of these tests is a new live market cycle.

Adjusted daily Yahoo Finance histories were available for 131 stock candidates and four of seven requested ETF tickers, including the fallback. UTINIFTETF and NAVINIFTY were unavailable. NIFTYIETF did not supply enough usable rows for the archive. The preset coverage and trading-volume rules determined ETF choice. The stock groups retained 711/717, 470/471 and 223/223 dates respectively. Missing dates were excluded without invented prices. Stops during omitted dates could be missed. Present listings, historical coverage, filtering out extreme price jumps and revised data can bias returns. Historical prices were not independently reconciled bar by bar with NSE.

## Rules and assumptions

- Retain the ETF through market declines. Screen at the first eligible open of each quarter using information through the previous close. Up to three stocks from different sectors can receive up to 5% each at entry. Total stock purchases are capped by the remaining 15% budget. Trim substantial drift at quarterly reviews when the stock allocation exceeds 18%.
- Apply the existing model's eligibility checks and require a top-five rank. Both the absolute and relative expected returns must clear the estimated cost of switching between a stock and the ETF and back. For a ₹5,000 ticket this was 1.06% at standard costs. Retain positive-trend incumbents in the top twelve. Size for up to 0.5% estimated stop risk per stock. Use a trailing stop at 3.5 times the average true range and a 42-session cooldown after exit. Price gaps can cause larger losses.
- Require whole units. Limit purchases to 1% of prior liquidity with an uncapped sensitivity test. Fills at opening prices, immediate reuse of proceeds and unrestricted exits can be optimistic. Model zero delivery brokerage, 0.05% impact per side, depository charges, exchange and regulatory charges, GST, stamp duty and securities transaction tax. See [Zerodha charges](https://zerodha.com/charges/) and [equity ETF tax treatment](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/stt-etfs). Actual costs can vary. Personal income tax, account overhead and cash interest are excluded.
- The study required positive net returns, higher returns and smaller falls than all three passive portfolios in every full period and complete year, at standard and double charges. A full test also needed stock purchases. No parameters were retuned after viewing the results.

**Next research priority.** Measure stock selection separately from ETF performance on future dates. Track how many candidates are affordable and the result of each position against the ETF for the same dates. Keep the risk limits in place. More activity alone is no reason to relax them.

## Reproduce

From the V5 folder run `.venv\Scripts\python.exe -B -m desk.index_study` and `.venv\Scripts\python.exe -B -m desk.index_diagnostic`. Both use the saved local data. The study compares daily balances, trades and summary results with the archive.

[Results](index-core-results.json) · [Diagnostic](index-core-diagnostic.json) · [Trades](index-core-trades.csv) · [Daily balances](index-core-daily.csv)
