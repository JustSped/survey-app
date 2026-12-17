# Research results: reducing risk of loss

Protocol: `research/PLAN.md` (committed before each test ran). R = $300.
Hourly sample: Aug 2024 – Dec 2026. Long-history sample: daily QQQ / GLD 2005 – 2026.

## 1. Where v1 loses
* **Costs vs stop size:** gold ORB (M5) uses tight stops, so it sizes up to ~3.4 contracts and pays 0.05 R/trade in costs on a negative gross edge.
* **Clustering:** 20 days of −3 R or worse. Several sleeves lose on the same day.
* High-volatility regimes looked worse (later shown **not** to hold over 20 years).

## 2. Portfolio overlays (`research/run_research.py`, `research/results.json`)
| | max DD (R) | worst month (R) | P(losing year) | passes? |
|---|---|---|---|---|
| v1 | −57.9 | −13.3 | 67% | baseline |
| C1 cost cap 4% | −47.8 | −13.7 | 63% | no (worse in 2nd half) |
| C2 model momentum | −44.3 | −12.0 | 86% | no (picks models just before they fade) |
| C3 daily loss −2R | −57.3 | −13.4 | 70% | no |
| C4 DD throttle | −34.8 | −7.9 | 68% | no (smaller losses, same odds of losing) |
| C5 vol filter | −54.9 | −13.3 | 68% | no |

**Lesson:** overlays change the *size* of losses, not their *likelihood*. When the
signals have no edge, the chance of a losing year stays high whatever the overlay.

## 3. 20-year family test (`research/long_history.py`, `research/long_history.json`)
| family | QQQ | GLD |
|---|---|---|
| overnight drift (trend-filtered) | **pass**: 3.3 bp/trade, t = 3.27, + in 4/4 blocks | fail: t = 1.73, −26% in 2011-15 |
| RSI(2) pullback | **pass**: 50 bp/trade, t = 2.86, + in 4/4 blocks | fail: t = 1.19 |
| Donchian 50/20 | fail: t = 0.80 | fail: t = 0.50 |
| C5 vol filter | improves 0-2 of 4 blocks: **rejected** | improves 1-3 of 4: rejected |

Gold overnight drift (M8) was the best sleeve in the 2-year hourly sample
(t = 2.3) but has a weak 20-year record. That is what a short-sample fluke looks like.

## 4. v2 = M2 (NQ RSI(2) pullback) + M4 (NQ overnight drift)
| hourly sample | v1 | v2 |
|---|---|---|
| trades | 1,547 | 250 |
| net | −29.5 R (−$8.8k) | +2.0 R (+$0.6k) |
| max drawdown | −57.9 R | **−8.2 R** |
| worst month | −13.3 R | **−4.3 R** |
| daily CVaR 95% | −2.6 R | **−1.1 R** |
| P(losing year), bootstrap | 67% | **46%** |

v2 cuts the size of possible losses by ~85% and makes a losing year less likely.
It is **not** proven profitable: about break-even over 2.4 years, with a losing
second half on just 49 trades. The hourly numbers above were seen before v2 was
chosen, so they are not out-of-sample. The 20-year test is the evidence for v2;
the paper account is the test.

## 5. What is being tested now
Two paper accounts, same engine, append-only ledgers:
* `paper/`: v1, live since 2026-12-17 08:00 ET
* `paper/v2/`: v2, live since 2026-12-17 09:00 ET

## Ideas *not* yet tested (would each need a new pre-registered entry)
* Trade the daily-horizon versions that passed (they need wider stops than $300 risk allows on MNQ: ~1 daily ATR ≈ $800 per micro contract).
* Add more uncorrelated markets with long histories (e.g. ES, bonds) rather than more rules on the same two.
