# Dashboard review · December 29, 2026

[Forward dashboard](http://127.0.0.1:8505/?study=v81) · [Paper review attempts](http://127.0.0.1:8505/?study=v76) · [NSE verification](http://127.0.0.1:8505/?study=v77)

**December 28 is resolved.** The [corrected Yahoo sample](dec28-verification.json) at 16:21 IST matched the original NSE prices and traded quantities for all 12 instruments. Seven Yahoo volumes had changed since the original check. Fresh copies of all three NSE reports had the original file hashes. The 17:03 dashboard attempt verified the same 12 quotes and encountered a new conflict on December 29.

## Paper trial

The dashboard [posted December 28](../data/private/desk/v70/close-2026-12-28.json) at 17:11:26 IST on December 29. All 18 simulated fills are marked late, including six for the V7.0 portfolio and twelve for its comparisons. The session cannot count as on time. The [original blocked attempt](../data/private/desk/v76/20261229T170303871928-58ef0208ad023aa6cdf344cd72c4e7326ae961340a26aa337899f34e0d452f05.json) remains intact.

The [new dashboard procedure](../desk/prior_sessions.py) checks for a blocked review every minute while the original paper observer is enabled and active on eligible trading evenings. It replays the unchanged V7.0 engine with the actual provider sample and time. It can post consecutive earlier dates that passed before the blocked date. It checks exact provider volume, adjusted prices, three exchange reports and an independent parser. Unresolved adjustments wait for the full review. The procedure stops at a gap, never posts the current day or the failed date, and replays the evidence before publishing. The original 15-minute review continues.

## December 29 at 17:54 IST

V7.0 collected all 12 prices correctly. Seven reported volumes still differed from the exchange. December 29 remains unposted for this trial. It will be checked again while the dashboard server is awake and connected. A later-day recovery will be marked late.

| Instrument | Yahoo minus NSE traded units |
|---|---:|
| NIFTYBEES | −1,231 |
| GOLDBEES | −10,886 |
| KAYNES | −1,199 |
| LLOYDSENGG | −4,919 |
| AWHCL | −100 |
| KDDL | −3 |
| DBREALTY | −500 |

The [V7.7 quote study](../data/private/desk/v77/forward/2026-12-29.json) recorded 12 accepted exchange quotes at 17:34:38 IST. It applies a different volume rule and does not override V7.0.

The [V8.1 initial signal](../data/private/desk/v81/close-2026-12-29.json) was recorded at 17:35:47 IST using the [unchanged plan](v81-plan.json). NIFTYBEES closed at ₹287.34 with 11,547,427 units traded. GOLDBEES closed at ₹102.52 with 20,898,881 units traded. Both previous closes match the December 28 anchor. Zero fills and zero scored sessions are expected on the signal date. The earliest simulated entry is the December 30 open, subject to end-of-day validation.

Fresh copies of the [NSE final report](https://archives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20261229_F_0000.csv.zip), [cash report](https://archives.nseindia.com/products/content/sec_bhavdata_full_29122026.csv) and [delivery report](https://archives.nseindia.com/archives/equities/mto/MTO_29122026.DAT) matched the saved December 29 evidence. The three publications come from the same exchange. The two ETF records agreed across the V7.0 attempt, V7.7 and V8.1. Offline replay reproduced the late posting, V7.0 block, quote study and initial forward observation.

No broker orders, real funds, Windows tasks or changes to V8.1 were involved. Keep the local dashboard server running after 5 PM IST until the evening data has been recorded.

All 437 tests passed, including the prior-session recovery tests and the dashboard tests with populated forward data. See the [regression log](../test-dec29-final.log).
