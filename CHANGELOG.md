# TradeIQ project history

[Read the user guide](README.md) · [Explore the study files](reports/) · [Earlier dashboard instructions](README-legacy.md)

This is a retrospective of the studies available in December 2026. Versions identify research questions as well as changes to the dashboard. A newer number does not automatically replace an earlier paper account. The first Git import collects the existing project in one snapshot. The links below point to the original study records.

## V9.2 · Adaptive equity, gold and cash

**31 December 2026** · [Findings](reports/v92-study.md) · [Plan](reports/v92-plan.json) · [Results](reports/v92-results.json) · [Forward protocol](reports/v92-forward.json)

- Added monthly equity, gold and cash targets to both Recommendations views. The original practice cards and frozen studies retain their own rules.
- Limited individual stocks to strong equity conditions with a positive record against matching ETF trades at normal and double costs.
- Compared 2024–26 portfolios and replayed ETF allocation from 2020. The strategy missed the performance targets. The Axis fund check failed on a price gap, and the separate exploratory calculation remains excluded from validation.
- Registered a dashboard-only month-end comparison with V9.0 and V9.1. The first decision uses the December 31 close, and January 29 is the first scheduled outcome.

## V9.1 · Forecast accuracy and trading costs

**30 December 2026** · [Findings](reports/v91-study.md) · [Plan](reports/v91-plan.json) · [Data exception](reports/v91-data-check.json) · [Results](reports/v91-results.json) · [Forward protocol](reports/v91-forward.json)

- Reduced forecast magnitudes when earlier predictions overstated the advantage over the ETF. Added prior-month rank confirmation for new purchases.
- Tested each change separately and together. Compared forecast errors with a simple prediction that a stock matches the ETF.
- Added the **Results**, **Consistency** and **Forward check** views under Individual stocks. Registered paired monthly paper comparisons with V9.0.
- Reduced estimated trading costs by 65%. The main test earned less than V9.0 and the monthly ETF mix. The simpler forecast still had the smallest absolute error. V9.1 remains a separate paper study.

## V9.0 · Company fundamentals

**30 December 2026** · [Findings](reports/v90-study.md) · [Plan](reports/v90-plan.json) · [Results](reports/v90-results.json) · [Forward protocol](reports/v90-forward.json)

- Added time-stamped NSE financial reports, quarter-end valuation data and a check using exact security identifiers. Of 32 companies, 26 met the data requirements at the cutoff.
- Combined financial health, growth, momentum, downside behavior and valuation with four forecasting models. Model training uses earlier periods only.
- Compared NIFTYBEES, gold, cash and selected stocks under normal and doubled cost assumptions. Added company-level filing links and separate monthly paper observations.
- The historical portfolio beat holding NIFTYBEES but fell short of the return and drawdown targets. V9.0 remains frozen for comparison.

## Recommendations and individual stocks

The Recommendations page separates ETF plans from individual-stock practice trades. The cards explain when a setup expires, how many units the budget permits, the possible exit levels and how a price gap could increase losses.

| Study | Question |
| --- | --- |
| [Individual stock scanner](reports/stock-validation.md) | Did the entry, stop and exit rules beat passive investing in other stock histories? |
| [Hybrid core](reports/core-stock.md) | Did adding individual stocks improve an index portfolio? |
| [Fully invested strategy](reports/adaptive-study.md) | How much performance was lost while waiting in cash? |
| [Volatility adjustment](reports/volatility-study.md) | Did smaller positions during turbulent periods reduce losses? |
| [Index core](reports/index-core-study.md) and [matched trades](reports/relative-picks-study.md) | Did each stock beat buying the ETF with the same money over the same dates? |

## V8.1 and V8.0 · Equity, gold and recovery

- [V8.1](reports/v81.md) froze the slower recovery rules for prospective observation. The December 29 close initialized the signal. [Why the rules stay frozen](reports/shock-forward.md) explains the separation from later experiments.
- [V8.0](reports/v80.md) compared equity exposure and gold allocations. The Nifty strategy was profitable in five two-year periods and beat holding equity in two. See also [the eight-trial review](reports/defense-comparison.md).

## V7 · Portfolio choices and data reliability

| Versions | Changes |
| --- | --- |
| [7.9](reports/v79.md) | Tested changes in equity ETF exposure under different market conditions. |
| [7.8](reports/v78.md), [7.7](reports/v77.md), [7.6](reports/v76.md) | Investigated missing prices, exchange volume discrepancies and delayed closes. The [recovery guide](reports/feed-recovery.md) explains how separate verified sessions are handled. |
| [7.5](reports/v75.md), [7.4](reports/v74.md), [7.3](reports/v73.md) | Tested replacing holdings, protection from losses, liquidity and momentum. |
| [7.2](reports/v72.md), [7.1](reports/v71.md), [7.0](reports/v70.md) | Compared stock screens with passive allocations and created the separate allocation trial. Read the [verified-volume rule](reports/v70-verified-volume.md) before changing data handling. |

## V6 · Diversification and execution

- [6.9](reports/v69.md), [6.8](reports/v68.md) and [6.7](reports/v67.md) studied stock selection, recovery after losses, market verification and holding periods.
- [6.6](reports/v66.md), [6.5](reports/v65.md) and [6.4](reports/v64.md) compared quarterly rebalancing, equal weights and fixed allocations.
- [6.3](reports/v63.md), [6.2](reports/v62.md) and [6.1](reports/v61.md) tested gold, lower stock turnover and execution assumptions.
- [6.0](reports/v60.md) launched separate portfolios alongside V5.2 so experiments could be compared without replacing earlier decisions.

## V5 · Decision assistant and portfolio desk

- [5.9](reports/v59.md), [5.8](reports/v58.md), [5.7](reports/v57.md) and [5.6](reports/v56.md) tested combining index exposure with stock selection, diversification and recovery.
- [5.5](reports/v55.md), [5.4](reports/v54.md) and [5.3](reports/v53.md) studied market regimes, trading volume, adaptive exposure and drawdown controls.
- [5.2](reports/v52.md) added the portfolio desk with a separate ETF and stock budget. The [paper trial](reports/forward-validation.md) retained its original settings.
- [5.1](reports/v51.md) and [5.0](reports/decision-v5.md) developed the decision desk, ranked watchlist, risk limits and paper-account records.

## V4 and V3 · Earlier research tools

[V4.1](reports/ridge-blend.md) combined adaptive ridge and downside resilience after [V4 testing](reports/v4-validation.md) found that none of the three strategies passed both eight-year comparisons. The earlier V3 tools include the single-stock scanner, historical simulations, position sizing, paper replay and local journal. The [archived guide](README-legacy.md) describes their workflows.

Some original reports reference private observations or local server pages. These files stay on the machine that collected them. The repository includes the research code, plans and selected outputs so readers can examine the evidence without access to the original account.
