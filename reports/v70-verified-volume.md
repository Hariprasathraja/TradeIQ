# V7.0 · Verified NSE volume

[Dashboard](http://127.0.0.1:8505/?study=v81) · [Review history](http://127.0.0.1:8505/?study=v76) · [December 29 paper record](../data/private/desk/v70/close-2026-12-29.json) · [Original Yahoo attempt](../data/private/desk/v76/20261229T180311608012-9a42c5325852c6ab3cebd569d92f74c5e3fb1bcd8374d15fc6f3469480b0f459.json)

## Decision on December 29, 2026

The local dashboard recorded the December 29 session at 18:07:15 IST. The 18:03 check had found agreement on all 12 adjusted price rows and exact agreement on only five volumes. All three NSE files agreed on all 12 traded quantities. The actual ledger now contains two sessions. December 28 remains late. No additional simulated fills were generated on December 29.

This update supersedes the open December 29 item in the [17:54 review](dec29-feed-review.md). It changes the V7.0 volume acceptance rule during the paper trial. Performance from this point includes the amendment and cannot be described as an uninterrupted test of the original exact-match rule. The trading model, fills, timing rules and cost formulas are unchanged. The [V8.1 plan](v81-plan.json), its [initial signal](../data/private/desk/v81/close-2026-12-29.json) and the separate [V7.7 quote observation](../data/private/desk/v77/forward/2026-12-29.json) are unchanged.

| Instrument | Yahoo traded units | NSE traded units used |
|---|---:|---:|
| NIFTYBEES | 11,546,196 | 11,547,427 |
| GOLDBEES | 20,887,995 | 20,898,881 |
| KAYNES | 1,357,868 | 1,359,067 |
| LLOYDSENGG | 2,798,568 | 2,803,487 |
| AWHCL | 71,463 | 71,563 |
| KDDL | 19,234 | 19,237 |
| DBREALTY | 489,885 | 490,385 |

## Daily operation

Keep the PC awake, online and the dashboard server running after 5 PM IST on trading days. The regular paper review runs every 15 minutes. The [volume monitor](../desk/volume_view.py) checks once per minute for an eligible blocked review, including when an NSE file is still being published. It follows the dashboard paper switch. It does not install a Windows scheduler.

1. Reproduce the original failed review using the preserved Yahoo prices and volume. Only a volume-only conflict can be resolved here.
2. Check identifiers, dates, previous close, OHLC, valid provider volume, adjusted Yahoo prices and the absence of an unexplained adjustment for the entire roster.
3. Verify exact traded quantities across the [NSE final file](https://archives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20261229_F_0000.csv.zip), [cash report](https://archives.nseindia.com/products/content/sec_bhavdata_full_29122026.csv) and [delivery report](https://archives.nseindia.com/archives/equities/mto/MTO_29122026.DAT). Also match delivered units across the latter two and check prices between the first two. These publications share a single exchange source.
4. Use official traded units in an in-memory copy and pass it through the existing engine. Retain the original attempt, the revised field values, timestamps, code checksum and exchange file hashes. Replay offline before posting. Confirm the paper observer and current ledger have not changed.

Missing provider prices, corrections requiring review, inconsistent reports or network failures can still delay posting. The system does not estimate missing data. The provider discrepancy itself remains outside the app's control.

## Verification

A separate date-by-date replay using the stored Yahoo and exchange samples for December 11 through 29 checked 12 market dates. Seven already agreed exactly. December 28 and 29 had volume-only discrepancies and passed under the new volume rule. Three sessions, December 18, 21 and 22, stayed blocked because ETF prices or prior closes were absent. This was an isolated input check. Only December 29 was posted under the new rule. These dates cannot establish a future reliability rate.

The [verification implementation](../desk/verified_volume.py) and [tests](../tests/test_verified_volume.py) reproduce the posted decision. The V7.0 December 29 receipt is `78eafae071c75553243a5c8947cbc81c5aac98dc1fbacf541bd46e4f05e93bf9`. The frozen V8.1 plan checksum is `9c6ad1440488a1163499ef9238be4055c14f94953cdcd0926d1643046bd3fcf0`.

All 445 tests passed. The number of original V7.6 review attempts remained at 16 throughout the [regression run](../test-verified-volume.log).
