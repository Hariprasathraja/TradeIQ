# Daily paper reviews and missing quotes

[Open the dashboard](http://127.0.0.1:8505/?study=v81) · [Frozen plan](v81-plan.json) · [Volume policy](v70-verified-volume.md)

## What to keep running

Keep the dashboard server running, the computer awake and the internet connected after 5 PM IST on trading days until both closes are recorded. Leave the V7.0 review switch enabled. One dashboard handles both trials. Opening another study changes only the display. No Windows scheduled task or live orders are involved.

| Screen | Purpose |
| --- | --- |
| V8.1 | Frozen comparison of equity and gold strategies. The December 29, 2026 close sets the first signal. Scoring starts with the next session. |
| V7.0 | Separate allocation trial including stocks. Its own account, costs, benchmarks and start date stay independent. |
| V7.6 and V7.7 | Quote reconciliation and a 21-session data availability study. |
| V5.2 and V6.0 | Original desk and earlier shadow portfolios. |
| Other studies | Research history, including failed tests. These results do not count as new forward sessions. |

## December 29, 2026 change

The existing 15-minute reviews remain active. The dashboard now retries pending inputs after 1, 2, 4 and then 5 minutes between attempts. Network requests add time. A fresh V7.0 audit can be rechecked for missing exchange files before downloading another two-year Yahoo history. Each trial keeps its own retry timing and publication lock. The retry calls the original V8.1 observer, which retains its frozen checks, recorded times and sequence.

For V7.0 only, an absent NIFTYBEES or GOLDBEES row in the saved provider sample can use the actual NSE row. A missing previous reference can use the prior verified ledger row. The review must match the current ledger and the same evening. Both NSE price reports must agree on prices including the previous close, all three reports must agree on traded units and both delivery totals must match. The symbol, security identifier, date and previous ledger close must agree. All three publications come from the same exchange. Existing provider prices still undergo adjustment checks. A missing stock price, conflicting price, unverified corporate event or incomplete evidence blocks recovery.

The original attempt remains intact. The ledger records the actual review time, recovered rows, report hashes, any volume corrections and the link to the original attempt. Recovery replays before posting, checks for intervening updates and reads the posted record back. Late dates keep their late flag. See **Market data checks** for pending inputs and recovery exports.

## Verification

- The archived December sample lacked both ETFs on December 18 and 21. Recovery reproduced the four missing rows and verified the December 22 transition. On the later Yahoo recheck, December 21 had returned while December 18 was still absent.
- In a temporary V7.0 ledger, withholding both December 29 ETF rows reproduced the same holdings, market history, performance and simulated fills as the verified close. In a separate V8.1 test, an unavailable report left the ledger empty. The retry recorded exactly one initial signal once evidence was available.
- The live December 28 and 29 V7.0 entries and December 29 V8.1 entry replayed unchanged. Their shared date matched across the exchange archives. Historical repairs and simulated delays do not count as new paper observations.
- Future publication delays and outages remain possible. A pending review waits for evidence. The dashboard cannot run while the PC sleeps or the server is stopped.
