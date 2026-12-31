# TradeIQ

**A local research and paper-trading dashboard for Indian stocks and exchange-traded funds.**

TradeIQ helps you answer three questions before a simulated trade. Which securities meet the rules? How much could the position lose? Would the strategy have done better than simply holding an index fund after costs?

The app runs on your computer using Python and Streamlit. It can read market data, calculate practice entries and exits, and record simulated trades. **It cannot send orders to a broker.** Some earlier tools also let you record your own fills manually.

[Quick start](#quick-start) · [Dashboard guide](#dashboard-guide) · [Latest results](#latest-results) · [Project history](CHANGELOG.md) · [Earlier user guide](README-legacy.md)

## What to know first

- **Current research is V9.2.** The portfolio desk still says V5.2 because that is the original paper account. Later studies run alongside it. Each study keeps its own rules, dates and evidence.
- **Consistent profitability remains unproven.** V9.2 adjusted the balance between equity, gold and cash. It beat holding NIFTYBEES in the main historical test but earned less and suffered a larger fall than the monthly ETF mix. All three V9 studies remain paper experiments.
- **This repository contains code and research results.** Raw price archives, downloaded financial statements, personal records, credentials and running paper accounts stay on the original machine. A clone can run the demo and inspect the results. It cannot resume the original trials on its own.

## Permission to make changes

[Hariprasathraja](https://github.com/Hariprasathraja) owns this repository and reviews changes to every file, including the [ownership rules](.github/CODEOWNERS).

1. Before making changes, [open an issue](https://github.com/Hariprasathraja/TradeIQ/issues/new) outlining what you want to change and why. Wait for the owner's permission.
2. If approved, work in a fork and submit a pull request with the issue link and a description of your tests. Leave credentials, local records and private data out of both issues and pull requests.
3. The owner decides which changes enter `main`. New commits after approval require fresh review.

This project is publicly viewable. GitHub permits viewing and forking under its [Terms of Service](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service). No open-source license is granted. Please request permission from the owner for modification or redistribution beyond the rights provided by GitHub's terms or applicable law.

## Quick start

### New installation on Windows

Use Git, PowerShell and Python. The following commands target the Python 3.14 environment used for this project.

```powershell
git clone https://github.com/Hariprasathraja/TradeIQ.git
Set-Location TradeIQ
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -X utf8 demo_cli.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_core.py
```

The command-line demo uses synthetic prices. It prints a signal, the checks behind it and an example backtest. The 13 core tests use generated or temporary inputs. These steps work without a brokerage account, a market feed or an AI service.

### Open the dashboard

Run `start.bat` from the project folder or double-click it in Explorer. Open [TradeIQ on this computer](http://127.0.0.1:8505/) if the browser does not open automatically. Links beginning with `127.0.0.1` only work on the machine running the app.

On a fresh clone, **Portfolio desk** can show “Complete price data required”. Choose **Market overview** in the sidebar and set **Market data → Offline demo** to explore synthetic prices. Try **Watchlist scanner** or **Backtest** next. For a private CSV, choose **Import CSV** and use daily columns `Date, Open, High, Low, Close, Volume` with dates in `YYYY-MM-DD` format.

On the original installation, open [Recommendations](http://127.0.0.1:8505/?study=recommendations) to review the latest verified paper plan. Check the displayed session date before reading any quantities. Keep the existing installation and its local data in place when updating.

> The older `setup.bat` runs the entire test suite, including tests that require the original data archives. Use the commands above for a new clone.

## Dashboard guide

| Where to go | What you can learn |
| --- | --- |
| [Recommendations → ETFs](http://127.0.0.1:8505/?study=recommendations) | Review the index and gold funds, when to wait, and example amounts after estimated costs. |
| [Recommendations → Individual stocks](http://127.0.0.1:8505/?study=recommendations&asset=stocks) | See the 32-stock practice scan, possible entry range, share count, stop, target, expiry and estimated loss. Expand V9.0 for company scores, V9.1 for forecast accuracy or V9.2 for adaptive allocation. |
| Portfolio desk | Review account settings, current exposures, paper balances, data checks and earlier studies. |
| Decision desk and Trading assistant | Explore the earlier decision rules, watchlists, evidence and simulations. |
| Market overview, Watchlist scanner and AI research | Inspect market history, technical checks, model estimates and earlier examples. |
| Trade planner and Trade journal | Work through a position size or record a manual trade. The journal is local. |
| Backtest, Strategy lab, Paper replay and Paper portfolio | Compare rules on past prices and rehearse decisions with simulated holdings. |

**How to read a practice plan.** Start with the date and action. A suggested entry range is conditional on the verified opening price. Skip an expired plan or an opening outside its range. A stop is the planned exit level. A price gap can cause a larger loss. The budget calculator is separate from the registered paper accounts.

**How to read a research score.** A high rank means a company scored better than peers under the study rules. It gives no probability of profit. The V9 research panels do not replace the stock scanner's practice cards.

## Latest results

The [V9.2 study](reports/v92-study.md) compared portfolios starting with ₹1,00,000 from 1 January 2024 through 30 December 2026. Returns are cumulative after estimated trading and final sale costs. The worst fall, also called maximum drawdown, is the largest decline from a previous daily high.

| Portfolio | Net return | Worst fall | Estimated costs | Return at double costs |
| --- | ---: | ---: | ---: | ---: |
| Buy and hold NIFTYBEES | +18.48% | 15.21% | ₹149 | +18.33% |
| Buy and hold ETF mix | +24.43% | 13.47% | ₹161 | +24.27% |
| Monthly ETF mix | +24.97% | 12.26% | ₹237 | +24.73% |
| V9.0 | +27.09% | 12.50% | ₹1,780 | +21.76% |
| V9.1 | +24.56% | 12.29% | ₹618 | +23.31% |
| V9.2 | +19.62% | 12.81% | ₹444 | +19.29% |

The ETF mixes start with 85% NIFTYBEES, 10% GOLDBEES and 5% cash. One holds after purchase. The other reviews those weights monthly. The cost model includes estimated slippage, transaction taxes, exchange fees, GST, stamp duty and sell-side depository charges. Personal taxes, account overhead and interest on cash are excluded. See [cost assumptions](risk/charges.py) and the [V9.0 study](reports/v90-study.md).

**V9.2 finished ₹5,355 behind the monthly ETF mix.** It beat NIFTYBEES with a smaller fall in 22 of 23 overlapping one-year periods and beat the monthly mix on both measures in 12. Five periods lost money. No individual stocks qualified in the main test. A separate Axis fund check failed price validation. The [study report](reports/v92-study.md) explains the omitted session and the separate exploratory result.

[V9.1](reports/v91-study.md) cut 127 orders to 42. It beat NIFTYBEES with a shallower fall in all 23 usable rolling years, yet lost money in three. Against the monthly ETF mix it tied 13 times and trailed ten times. Adjacent windows share 11 months, and a missing session ruled out one planned start. Earlier research used the same dates and watchlist. These comparisons cannot establish performance on fresh data.

### What the models do

1. **V9.0** uses company filings published before the decision date. The score combines quality (25%), earnings and sales growth (20%), momentum (20%), downside resilience (15%), valuation (10%) and forecasts (10%).
2. Ridge, Elastic Net, LightGBM and CatBoost estimate how stocks might perform relative to NIFTYBEES. The study combines qualifying models based on earlier results. It can skip new purchases when none qualify.
3. **V9.1** reduces forecasts using performance over earlier completed months. New stock purchases also require a prior top-ten rank. All nine stock buys in the main historical test occurred in 2024.
4. **V9.2** reviews NIFTYBEES and GOLDBEES monthly. Equity targets range from 50% to 85%, gold from 10% to 25%, and the rest stays in cash. Stocks may replace up to 10% of total capital inside the equity allocation if earlier matched trades beat the ETF at both normal and doubled costs. Open **Recommendations → V9.2 → Forward check** to see the latest paper targets.
5. The simulator uses whole units, next-open entry rules, position and liquidity limits, trading costs and stops. It compares each strategy against simpler portfolios.

## Paper trials and data checks

| Trial | Purpose |
| --- | --- |
| [V5.2](reports/v52.md) and [V6.0](reports/v60.md) | Original portfolio account and separate comparison portfolios. |
| [V7.0](reports/v70.md) | Separate allocation trial with stock and ETF checks. |
| [V8.1](reports/v81.md) | Frozen test of slower recovery in the equity and gold strategy. |
| [Individual stocks](reports/stock-validation.md) | Separate paper record for the stock scanner. |
| [V9.0](reports/v90-forward.json), [V9.1](reports/v91-forward.json) and [V9.2](reports/v92-forward.json) | Matched month-end decisions with separate performance records. |

Freezing a study preserves its rules so future results can be judged fairly. Changing the page does not switch the active account. A new experiment does not retroactively change previous decisions.

**On the original machine**, leave the dashboard server running, paper reviews enabled and the computer awake and online after 5 PM IST on trading days. Reviews run inside the dashboard. There is no Windows scheduled task. The V9 trials plan six monthly comparisons from the 31 December 2026 forecast through 30 June 2027. Each starts with a separate ₹1 lakh balance. The first comparison is due 29 January 2027. Missed forecasts are skipped. Check **Forward check** for actual progress.

Yahoo adjusted histories and NSE exchange records can disagree or arrive late. The dashboard checks the relevant dates, prices, volumes and security identities. Only specific verified gaps qualify for recovery. If a close is pending, inspect [the feed recovery guide](reports/feed-recovery.md) and keep the dated evidence intact.

## Project map

| Location | Responsibility |
| --- | --- |
| [main.py](main.py) and [dashboard/](dashboard/) | Streamlit entry point, navigation and charts. |
| [desk/](desk/) | Portfolio rules, recommendation cards, research studies, evidence checks and paper monitors. |
| [data/](data/) and [database/](database/) | Market readers, filings, local storage and recordkeeping. |
| [strategies/](strategies/), [risk/](risk/) and [backtesting/](backtesting/) | Indicators, entry and exit rules, quantities, fees and historical simulations. |
| [agents/](agents/), [intelligence/](intelligence/), [autonomous/](autonomous/) and [paper_trading/](paper_trading/) | Earlier AI tools, portfolio research and replay components. |
| [reports/](reports/) and [tests/](tests/) | Study plans, results, selected simulation exports and automated checks. |

The optional [Kite reader](data/broker.py) uses `KITE_API_KEY` and `KITE_ACCESS_TOKEN` from the local environment for read-only data. Earlier research tools can use a local Ollama model. Neither is required for the offline demo.

## Reproduction and maintenance

The full suite and frozen studies depend on the original matching files under `data/private/`. The [V9 model package list](requirements-v90.txt) describes the additional isolated libraries for model training. Restore authorized archives from a separate backup before attempting a replay. An ordinary fetch of today's data cannot recreate an earlier snapshot.

```powershell
# Original research environment only
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
.\.venv\Scripts\python.exe -B -m desk.v90_study run
.\.venv\Scripts\python.exe -B -m desk.v91_study run
.\.venv\Scripts\python.exe -B -m desk.v92_study run
```

The December 2026 V9.2 release passed 544 tests in the original environment. These tests check software behavior. Historical and paper gains do not guarantee future returns.

- Back up the database files and private archive separately with the server stopped. Git stores the source and reviewed research artifacts. It does not back up account history.
- Keep credentials, logs, brokerage records and private price archives off GitHub. Review `git status` and `git diff --cached` before every push. New research exports are ignored by default.
- Preserve frozen source files, line endings and registered hashes. Create a separate study for rule changes. If verification fails, investigate the mismatched input before resuming.
- Some historical reports link to local receipts, private files or dashboard URLs. Those references require the original installation.

For a guide to the many version numbers, see [Project history](CHANGELOG.md). The [archived guide](README-legacy.md) retains the earlier workflow descriptions and setup notes.
