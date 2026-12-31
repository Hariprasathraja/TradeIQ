# TradeIQ V5.2 · Portfolio desk

**Current paper trials** · [Frozen V8.1](http://127.0.0.1:8505/?study=v81) and [V7.0 allocation](http://127.0.0.1:8505/?study=v70) share one dashboard. [How automatic retries work and why the studies are separate](reports/feed-recovery.md).

**V6.0 shadow portfolios** are running alongside the original V5.2 trial. [Open the forward comparison](http://127.0.0.1:8505/?shadow=1) or [read the launch record](reports/v60.md). The dashboard compares the V5.9 Indian portfolios with NIFTYBEES and a passive 70/30 mix over 252 sessions. Reviews run inside the dashboard only.

Open [the portfolio desk](http://127.0.0.1:8505/) or double-click `start.bat`. This is the default landing page. The earlier Decision desk and research tools remain available in the sidebar.

**Historical validation failed.** The 10% halt took V5.2 out of the market early in all four long simulations. [Read the assessment](reports/v52.md) and [inspect the complete results](reports/v52-results.json). This is an experimental decision assistant with simulated orders only.

1. **Overview** shows the NIFTYBEES trend, the ETF position, stock ranks and proposed paper changes. Use Refresh market data for updated Yahoo daily bars.
2. **Settings** sets capital, stock position risk, drawdown limits and cost assumptions. The initial 80% ETF and 20% stock budgets are separate. The minimum initial amount is ₹50,000 so the stock model has at least ₹10,000.
3. **Paper account** records a fresh same-day close after 17:00 IST. Starting the book locks its settings. Optional auto review runs on this machine while the server is active. A halt remains latched. No broker orders can be sent.
4. **Validation** tracks the [forward trial started on 16 December 2026](reports/forward-validation.md). This account has locked settings. Reopening the portfolio desk resumes enabled reviews. Use **Paper account → Stop auto review** to turn them off. No Windows task is installed.
5. **Results** includes four baskets, base and double costs, independent reset periods and a separate sensitivity check. Reproduce with `.\.venv\Scripts\python.exe -m desk.v52_data verify`.
6. **Results → V5.3 drawdown research** compares ETF rotation, daily risk cuts and two passive portfolios. [Read the findings and reproduce the study](reports/v53.md). The new rules failed the consistency screen and remain isolated from the active trial.
7. **Results → V5.4 adaptive exposure** compares monthly equity targets with V5.3 and passive portfolios, with new historical ETF pairs, cost stress, volatility scaling and liquidity checks. [Read the V5.4 assessment](reports/v54.md). V5.2 continues to control the paper account.
8. **Results → V5.5 market regimes** adds volume-limited fills, persistent risk states, uptrend checks and a full-size benchmark audit. [Read the V5.5 findings](reports/v55.md). This is a historical research view only.

9. **Results → V5.6 diversified equity** compares risk controls with stock selection alone, equal initial investments in the same stocks and a broad ETF. Inspect shorter holding periods and cost stresses in the [V5.6 study](reports/v56.md). The dashboard remains the only automatic paper reviewer.

10. **Results → V5.7 recovery** tests slower defensive sales and daily re-entry checks on new stock baskets. Compare turnover, drawdown, recovery periods and passive returns in the [V5.7 report](reports/v57.md). The paper account continues to use V5.2.

11. **Results → V5.8 stock selection** compares financial quality, downside resilience and momentum with passive benchmarks, including an equal basket sized to similar initial risk. See the [V5.8 study](reports/v58.md) for coverage, timing and limitations. V5.2 remains in charge of paper reviews.

12. **Results → V5.9 index and stocks** tests a passive 70% index position and 30% annual stock selection with pre-trade liquidity limits. Inspect the holdings, exit checks, financial coverage and [study report](reports/v59.md). V5.2 still controls the dashboard-only paper account.

## V5.1 · Trading decision assistant

Open [TradeIQ](http://127.0.0.1:8505/) and select **Decision desk → V5.1**. The original **Today**, **Market pulse**, **Paper account**, and **Evidence** tabs retain the V5 rules. The V5.1 tab has a separate paper strategy and no broker order access.

**V5.1 did not pass its historical test.** On the third basket it returned 7.19% over 1,260 sessions compared with 1.47% for V5 and 94.61% for passive. See the [V5.1 evaluation](reports/v51.md), [locked protocol](reports/v51-protocol.json) and [simulation export](reports/v51-study.json).

1. **Watchlist** shows the 42-session forecasts, weekly trend, sector strength and individual checks. Review entries at the first close of the trading week and exits daily. A trailing stop can rise after the close and first applies on the following bar.
2. **Results** compares V5, dynamic exits alone, selection alone, weekly restrictions alone and combined V5.1. Inspect costs, trades, drawdowns, reset periods and the full historical journal.
3. **Forward book** uses the desk limits shown at first recording and locks them for this paper account. Start manually after a fresh same-day close or choose V5.1 auto review. Auto review ends when the server stops. This account uses its own key in the same local SQLite file as V5. It does not import old trades or start automatically.
4. **Quotes** monitors only the V5.1 book with the same read-only quote providers. Market observations do not generate fills.

Verify the study using `.\.venv\Scripts\python.exe -m desk.v51_study verify`. The bundled third-basket data are in `data/private/desk/v51-third.csv.gz`. Preserve this file and the other two archives for reproducibility.

## V5 baseline

Open [the local decision desk](http://127.0.0.1:8505) or run `start.bat` in this folder. V5 uses its own Python environment and databases. The earlier tools remain in the sidebar. The V5 desk is for long-only Indian equity research and simulated decisions. It cannot submit orders.

**The V5 strategy failed its historical comparison.** The [evaluation](reports/decision-v5.md) covers the three overlapping windows, doubled costs, assumptions and forward protocol. The latest 252 sessions lost 0.16% net versus a 1.80% passive gain, with just one closed trade. Low exposure limits what can be inferred about drawdowns.

**Separate stock test** in Evidence shows the [frozen protocol](reports/decision-holdout-plan.json) and [results](reports/decision-holdout.json) for another 32 stocks. All three windows trailed buy and hold. The dates overlap the development test. Run `.\.venv\Scripts\python.exe -m desk.holdout verify` with the supplied archive to reproduce every reported fill and equity value.

**Evidence → Strategy review** shows how exposure, fees, skipped entries and exits affected both 32-stock studies. The [assessment](reports/decision-review.md) covers five non-overlapping periods and a rejected test of adding market growth to the cost check. Under **Today → What blocked entries?**, inspect the current checks. Historical research does not alter the paper account.

## Daily workflow

1. **Today** opens the saved 32-stock NSE scan. Refresh daily histories after 17:00 IST. Check the date and regime, then select a row to review the model estimate, failed checks and a 90-session chart. A what-if scenario does not reserve capital. The sidebar's single-stock settings do not control V5.
2. **Limits** sets starting cash, risk, position size, drawdown halt and trading cost assumptions. Defaults are ₹100,000, 0.5% risk per setup, 15% per position and a 10% halt. The model limits aggregate risk to 2%, permits at most five holdings and one per sector, and rejects correlations of 0.80 or more. Risk controls apply at entry. Gaps can cause larger losses. Session settings become permanent for this paper book at first observation.
3. **Evidence** compares the same decisions with equal-budget buy and hold. Use **Run historical comparison** to update the view after data or settings change. Export the results before closing the tab. The supplied report only displays for matching market data, settings and rules.
4. **Paper account** starts with no positions. Choose **Start paper book** after a fresh same-day close, then **Record close** after each new close. Alternatively choose **Start auto review** to check every 15 minutes after 17:00 IST on weekdays. This can create the first book with the current settings. Auto review ends when stopped or the local server exits. Keep the computer awake and online. No scheduler is installed. Use **Reload account** to see new observations.
5. **Market pulse** fetches five-minute Yahoo observations or optional read-only Kite quotes. Use **Refresh 32 prices** or enable minute polling while this page is open during regular sessions. The supplied after-hours file is a dated snapshot. Delays and provider gaps are possible. Only synchronized observations and an up-to-date daily scan permit level alerts. The monitor never records a fill.

## Decisions and recordkeeping

Trend markets give 65% weight to robust ridge and cap invested capital at 75%. Defensive markets give 70% weight to downside resilience, halve entry risk and cap exposure at 40%. Risk-off decisions schedule existing positions to exit at the next open. A drawdown halt remains latched. A qualifying plan must pass the rank, trend, volatility, liquidity, cost, position and risk checks. The ten-session forecast measures relative return. It cannot predict the exact path to a stop or target.

The local SQLite file `database/decision.db` stores timestamps, decisions, skipped orders, positions, costs, marks and benchmark performance. The paper account estimates liquidation values for both portfolios alongside marked values. A rules change pauses the book. Back up the database and export the audit trail before any upgrade. Retain `data/private/desk/initial.csv.gz` to reproduce the first study. A successful refresh writes `daily.csv.gz` separately. Keep broker secrets outside project files.

Run `.\.venv\Scripts\python.exe -m unittest discover -s tests` from this directory to test the app. The supplied environment was installed from `requirements-lock.txt`. The setup script uses compatible ranges in `requirements.txt` for a fresh installation.

## Earlier research tools · V4.1

A local Windows dashboard for Indian equity research, manual trade tracking and long-only paper trading. The optional broker interface only reads market data. The app cannot place orders.

**No candidate consistently beat buy and hold.** See the [V4 report](reports/v4-validation.md) for the two eight-year runs, eight shorter windows, a second basket with incomplete warmup, transaction costs and drawdowns. Historical results cannot establish future profitability.

## Ridge + resilience

**Trading assistant → Ridge blend** opens the [V4.1 evaluation](reports/ridge-blend.md) on 32 additional stocks. The blend reduced drawdown compared with Adaptive ridge on both baskets and beat passive in 5 of 12 reset windows. The [locked rules](reports/ridge-blend-plan.json) and [simulation logs](reports/ridge-blend.json) are separate from V4. Stocks are handpicked survivors and test dates overlap earlier studies. Further changes require another holdout.

**Trading assistant → Live prices** shows 16 time-stamped quotes per basket. Use **Refresh prices** to get the latest snapshot or turn on minute polling during the [regular NSE session](https://www.nseindia.com/market-data/market-timings). Yahoo five-minute intervals can be delayed. The first interval may have zero reported volume. A quote replay requires all 16 recent, synchronized marks. A stale saved snapshot remains labeled. Kite is an optional read-only source. [The 15 December 2026 observations](reports/ridge-quotes.csv) include retrieval and bar-end timestamps.

The quote replay starts a new simulated account from the previous session’s signals and the displayed opening references each day. It subtracts modeled delivery charges on both sides even though a real intraday transaction has different charges. The separate **Forward trial** section stores actual decision timestamps in `database/hybrid-forward.db`. Use **Update completed day** after 17:00 IST for each basket. Refreshing quotes never generates fills. Forward trials first permit a fill after the decision day, skip retroactive reviews, and mark held positions before exit fees. No background worker is started.

To reproduce the holdout and quote report using this workspace’s saved private inputs, run the following commands.

```powershell
.\.venv\Scripts\python.exe -m intelligence.hybrid_run verify
.\.venv\Scripts\python.exe -m intelligence.hybrid_report
```

## Start on Windows

Open [the dashboard](http://127.0.0.1:8505) if the server is running. Otherwise double-click `start.bat` in the project folder. For a fresh installation, install Python 3.11–3.14 and run `setup.bat` first. The setup script creates a virtual environment, installs required packages and runs the tests.

```powershell
Set-Location 'D:\AI-Trading-Intelligence-v5'
.\setup.bat
.\start.bat
```

The server listens on 127.0.0.1 only. Leave its terminal open during use. If port 8505 is in use, check whether the dashboard is already running. For a separate instance use a different port and avoid running two workers against the same portfolio.

## First session

Open **Trading assistant** with Yahoo historical selected. The saved V4 results load locally. The sidebar's single-stock controls do not alter the frozen test or the forward comparison.

- **Validation** compares Sector leaders, Downside resilience and Adaptive ridge with buying the same starting basket once. Inspect both date ranges, drawdowns, costs and the two-year windows. The last selector opens a separate stock sample that failed the strict history requirement.
- **Forward paper** compares the three portfolios and benchmark with ₹100,000 each. The first close records decisions. Use **Record latest close** after 17:00 IST on trading days. The optional 15-minute check runs only while this view remains open. It processes completed sessions and pending simulated orders. Missed reviews wait until a fresh observation. No new account, real order or unattended scheduler is needed.
- **Market checks** reads [NSE filings](https://www.nseindia.com/companies-listing/corporate-filings-announcements), the [event calendar](https://www.nseindia.com/companies-listing/corporate-filings-event-calendar) and Yahoo quarterly figures on demand. Review the original attachment before acting. Tags are keyword matches and feed gaps can hide events. These data never feed historical signals. Set `KITE_API_KEY` and `KITE_ACCESS_TOKEN` in the local server environment before startup to enable optional [Kite quotes](https://kite.trade/docs/connect/v3/market-quotes/) and [daily candles](https://kite.trade/docs/connect/v3/historical/). Use a valid session with access to both endpoints. Do not paste credentials into the dashboard or store them in project files.
- **Custom test** reruns a saved basket with different charges or accepts a full point-in-time panel from a data vendor. Results are exploratory and do not affect the original report. The default [delivery fee reference](https://zerodha.com/charges/) is a single tariff applied across years. Use the trade journal to reconcile charges. The simulation cannot reproduce actual auction fills, historical fee changes, personal taxes or all liquidity costs.

### Historical panel format

Provide a CSV up to 100 MB with one row per symbol per trading day. Include at least 505 prior sessions and eight calendar years, with six eligible names across three or more sectors on each review. The importer uses NSE symbols, one stable sector per stock and a consistent price adjustment basis. Set Member to 1 only when membership was known and effective at that day's close. Include zero flags before listing, after removal and after final settlement. Keep recording prices after index removal. Leave prices empty before listing and from the day of terminal cash settlement. Settlement is net cash per adjusted unit, including zero for a complete loss. Validate issuer changes and mergers outside the app. Never guess a payout from a delisting notice.

```csv
Date,Symbol,Sector,Open,Close,Member,Settlement
2017-01-02,ABC.NS,Metals,100,105,1,
2017-01-03,ABC.NS,Metals,104,98,0,
2017-01-04,ABC.NS,Metals,,,0,92
```

### Single-stock tools

1. Open **Market overview**. Choose a ticker under **Workspace** or click a watchlist row. **Edit** saves up to 20 tickers locally. Bare symbols default to NSE. BSE codes use `.BO`. The control at the top left expands the sidebar on narrow screens.
2. Check the source and date. **1D** shows delayed five-minute bars from the latest available session and checks for updates every minute. Longer ranges show daily candles. Use **Refresh** to clear in-memory market data. **Price history & data quality** includes the retrieval time and a CSV download.
3. **Watchlist scanner** ranks stocks by the fraction of rules passed. Click a row to open its chart. Passing all rules only identifies a research candidate. The scanner has no historical profitability requirement.
4. In **AI research**, compare the nearest-neighbour model with its baseline. Review the historical examples and export the walk-forward predictions. The optional Ollama reviewer can identify supporting and opposing evidence.
5. In **Trade planner**, enter available cash and an assumed opening price. Change **Single-stock settings** in the sidebar to match the scenario. Compare the modeled stop loss, target P&L, break-even price and loss from a gap 5% below the stop. The planner allows hypothetical scenarios even when entry rules fail. It does not use cash from your real or paper accounts.
6. Compare the idea with **Backtest**, then inspect **Strategy lab** for out-of-sample results. Examine reasons for abstention, closed trade count, drawdown, exposure and modeled costs before interpreting returns.
7. **Paper replay** reveals frozen history in steps. **Paper portfolio** processes newly observed completed sessions. **Trade journal** is separate and records only completed fills you enter manually. Use **Research history** to inspect the last 100 saved scans, reviews, plans, backtests and replay snapshots.

## V3 portfolio archive

Weekly Momentum rotation and Defensive trend are retired from new paper accounts. Existing books keep their original settings. Offline demo shows the archived comparison with synthetic data. The following rules describe V3 only.

The assistant compares a shared-cash account across at least five stocks. Research requests ten years of adjusted daily data, then requires 2,268 or more aligned sessions. Any mismatch prevents the comparison. Synthetic mode uses separate 2,500-bar demo histories. The single-ticker CSV importer cannot run cross-sectional rankings.

**Momentum rotation** ranks the mean of six- and twelve-month returns divided by annualized one-year volatility. Both returns must be positive. The combination of return horizons and volatility draws on the [Nifty200 Momentum 30 approach](https://niftyindices.com/indices/equity/strategy-indices/nifty200-momentum-30-index-static). TradeIQ uses its own universe, rank, weights, stops and execution.

**Defensive trend** puts stocks with lower 63-session realized volatility first. The six-month return must be positive. Both systems use the same execution and risk rules.

- Review at the first observed trading close of the week. Only the top four ranks can enter. Keep at least half the list above the 200-session average. A candidate must also be above its own 200-session average, have an intact trend, positive volume and at least ₹1 crore median daily turnover over 20 sessions.
- Reject a 63-session return correlation above 0.80 with an existing holding or higher-ranked reservation. Wait 20 trading sessions after an exit. A failed setup can leave cash unused. The displayed review assumes an empty account. An active paper book also considers its own holdings, realized losses, cooldowns and available cash.
- Size whole shares at the signal close. The next open can reduce the order but cannot increase it. Skip opening gaps larger than one 20-session simple ATR. Check original capital at risk across positions against a 2% equity budget for each new entry. This measure excludes unrealized gains above the protective stop. Prices can gap through stops and exceed the budget.
- Start the protective stop at the larger of three ATR or the configured stop multiple below the modeled fill. Ratchet it upward to at least the close minus four ATR, effective next session. Exit on the next open after two closes below the 100-session average, a weekly rank below eighth place, or a drawdown halt. There is no fixed target. The sidebar reward multiple applies only to single-stock simulations.
- Apply at least 15 basis points in modeled fees per side, the configured slippage and an extra ₹15 per sale. These are illustrative assumptions. Compare them with the [NSE fee and levy schedule](https://www.nseindia.com/static/invest/first-time-investor-sebi-turnover-fees-stt-other-levies) and your contract notes. The stress run doubles all three costs and reruns the full simulation, including sizing. No account-specific tax calculation is included.

**Performance** shows a continuous 2,016-session test and four separate, consecutive 504-session blocks. Each block starts with fresh cash. The continuous simulation overlaps those blocks. Both approaches liquidate open positions at their final close and pay exit costs. The benchmark buys whole shares with equal initial amounts and holds. The cash-scaled reference uses average exposure observed after the test, so it is a hindsight diagnostic. Cash earns zero interest. The two groups of 10 and 15 stocks come from the existing watchlists and share the same dates.

The nine research checks require positive and reasonably frequent earlier performance, no base-case drawdown halt, enough closed trades, positive net performance above the cash-scaled reference in both the continuous and latest tests, a latest profit factor above one with measured losses, and a profitable latest stress test without a halt. Open **Performance → All checks and closed trades** for exact criteria. Even a passing result warrants forward testing. The dates and current stock lists introduce selection bias. Historical performance cannot establish future returns.

The rotation paper worker uses the same daily execution code and requires a fresh observation after 17:00 IST on the signal date. It never recreates missed historical entries. Existing positions continue to be managed on catch-up bars. It tracks an equal-weight passive basket from the first open after the initial scan. The basket includes estimated exit costs. Open paper positions are marked at close before exit costs. The worker uses deterministic rules with no AI override. A failed historical check does not prevent collecting experimental paper results.

Generate a dated report for both lists with the command below. Add `--snapshot` to evaluate the locally cached ten-year histories with their retrieval timestamps.

```powershell
.\.venv\Scripts\python.exe -m intelligence.portfolio_report
```

## Data and freshness

- **Yahoo historical** is the default. The overview requests the watchlist and three indices from Yahoo Finance through yfinance. Daily prices are adjusted. Quotes may be delayed, incomplete, revised or rate-limited. Compare dates and prices with your broker before acting.
- Five-minute bars use unadjusted prices. Their timestamps are bar starts in Indian Standard Time. The chart excludes the still-forming interval and compares the latest bar with the session open. The daily percentage compares closes. Intraday values never enter signals, sizing, model training or simulated fills.
- The app accepts weekday daily bars from 17:00 IST onward. This is an application buffer after [NSE regular trading and closing sessions](https://www.nseindia.com/market-data/market-timings). The weekday check does not model holidays, exceptional trading sessions or provider corrections. A holiday can trigger a conservative warning.
- In-memory daily history has a five-minute lifetime. On a failed fetch the dashboard can show the last successful Yahoo history for that symbol and period, clearly marked. Saved or behind-schedule data blocks current setup ranking and sizing. The paper agent never uses the fallback. Breadth counts only matching dates and excludes unavailable, stale and fallback series.
- **Import CSV** expects one symbol per file under 4 MB. Choose the correct ticker first. Include exactly `Date,Open,High,Low,Close,Volume`, unique YYYY-MM-DD dates and at least 60 completed bars. Use one consistent adjustment convention. The app cannot verify the ticker or adjustment basis. Imported data stays in the active session unless you save a report.
- **Offline demo** uses deterministic synthetic data ending in 2025. It is useful for checking features without an internet connection. It cannot establish performance in real markets.

## Interpreting the AI

The local nearest-neighbour model uses trend, distance from EMA 20 in ATR units, 20-day momentum, RSI, relative volatility and volume. Only examples with known outcomes at the evaluation date can enter training. The model scales features on that training history and selects 20 similar observations with non-overlapping return windows. It requires at least 150 usable training examples after indicator warmup.

Each example enters at the next open and exits at the fifth close after assumed fees and slippage. Its outcome is independent of the strategy's stops and targets. The baseline uses all eligible earlier examples, including overlapping returns. Up to 52 non-overlapping test windows compare the model and baseline using mean squared probability error (Brier score). Lower error is better. A lower score in one sample does not establish a tradable edge.

For optional evidence review, run Ollama locally on its default port 11434 with an installed model. The default model is `qwen2.5:3b`. If needed, install it separately with `ollama pull qwen2.5:3b`. Use `ollama list` to check installed models. Choose a local model for private data. Yahoo fundamentals and headlines are optional current snapshots, excluded from historical simulations. The reviewer selects IDs, and Python validates and renders the original values. News is unverified. Invalid selections get one retry.

## Simulation assumptions

Default examples start at ₹100,000 with 0.5% risk per trade, 20% maximum allocation, a 2 ATR stop, 2× gross reward multiple and a 10% drawdown halt. Fees of 10 basis points and slippage of five basis points apply on each side. These assumptions do not reproduce a particular broker's charges or taxes. Gaps can exceed the risk budget.

Backtests enter at the next open after a close signal. If both stop and target are touched, the simulator takes the stop first, subject to opening gaps. Buy and hold deploys as many whole shares as possible at the first open and liquidates at the final close with costs. Strategy open positions are marked at close without exit costs. Exposure differs. Capital is reset between lab windows. Sharpe uses 252 sessions and a zero risk-free rate. Profit factor is undefined without losses.

**Strategy lab** compares Trend pullback and Momentum. The 20-day breakout and Mean reversion rules remain readable for older saves. The lab uses five years of Yahoo daily data, 1,250 demo bars or the supplied CSV. Each training variant needs a positive return, enough closed trades, profit factor above one and no open position at both base and doubled costs. The two cost inputs are each capped at 100 bps. Ranking subtracts half the larger drawdown from the lower return and multiplies by the smaller closed-trade count divided by that count plus the required minimum. Only positive scores can win. Otherwise the lab selects cash. The optional second parameter set uses 1.5 ATR and 2.5× reward.

The final test window is kept out of its own training selection. The gate requires two earlier active selections, at least twice the configured minimum trades in those windows combined, positive sums of their returns at both cost levels and a qualifying final holdout. The holdout must remain profitable with no open position at stressed costs. It evaluates a selection process, separate from the manually chosen strategy in the paper portfolio. Current-stock selection can introduce survivorship bias. Repeated tuning after viewing results weakens the holdout.

The saved starter report is available in **Strategy lab** under Yahoo historical. To generate a new dated Markdown and JSON report locally with default settings, run the following command.

```powershell
.\.venv\Scripts\python.exe -m intelligence.report
```

## Paper portfolio and manual records

A new paper portfolio starts flat. It always uses Yahoo daily data and requires all tickers to have matching latest dates. The worker checks prior candles for revisions and pauses on inconsistencies. The first scan only queues candidates. Simulated entries require a completed session strictly after the observation date. Entries expire after seven calendar days and gaps over one signal ATR are rejected. The original single-stock rules size from remaining cash. Holdings and pending slots are shared across the portfolio.

The agent starts only on explicit request. The optional review requirement skips unreviewed candidates, including when Ollama is unavailable. Existing paper positions continue to follow numerical exits. Stopping the worker preserves pending entries. Resume by selecting the saved portfolio. Its strategy, symbols, risk settings and position limit are frozen. Review and polling settings can be changed at restart. Closing the server stops all processing.

Enter actual fills in chronological order within the day. Use total charges for each fill. Realized P&L uses moving-average costs in paise, including partial sales. The ledger rejects overselling and inconsistent backdated changes. Void a mistaken record before entering a replacement. Voided rows remain in the database. Optional Yahoo marks use adjusted closes, exclude estimated exit costs and cannot reconcile splits, dividends or other corporate actions. Verify your broker statements independently. This ledger is unsuitable for tax reporting.

## Files and verification

- `database/v4-forward.db` stores the forward comparison. The default check interval is off. Daily observations are saved locally and a repeated same-day observation leaves the book unchanged.
- `data/private/` contains the 24 saved price files, [monthly membership reconstruction](https://github.com/prathmeshgupta/nifty-pit-universe) and the November 2026 [NSE delisting workbook](https://www.nseindia.com/static/list/list-of-companies-proposed-to-be-delisted). These snapshots are excluded from source control. Keep them locally to reproduce the report.
- `reports/v4-protocol.json` records the primary inputs and source hashes. `reports/stock-holdout-plan.json` fixes the second sample. The strict second check rejects a 454-session warmup. `intelligence.coverage_check` reproduces the separately labeled diagnostic. New data or parameter changes require a separate experiment.

- `database/trading.db` contains watchlist preferences, manual fills and research history.
- `database/autonomous.db` stores named paper portfolios. `database/prices.db` stores last successful market histories.
- `reports/` contains dated default lab summaries and underlying results.
- Local SQLite files are unencrypted. Back them up with the server stopped. Keep them out of source control.
- `dashboard/` contains the interface. `data/`, `strategies/`, `risk/`, `backtesting/`, `intelligence/` and `autonomous/` contain the analysis and simulation engines.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m intelligence.v4_run verify
.\.venv\Scripts\python.exe -m intelligence.coverage_check
.\.venv\Scripts\python.exe -m intelligence.v4_report
```

The tests use temporary databases, synthetic histories and mocked network services. Successful tests establish software behavior only. [SEBI's investor guidance](https://investor.sebi.gov.in/spot-any-scam.html) explains why claims of guaranteed returns are a warning sign.
