# Research plan: reduce risk of loss (pre-registered)

Written and committed **before** any candidate below was tested. Parameters are
fixed here and will not be searched. Anything not on this list that gets tried
later must be reported as exploratory.

## What risk management can and cannot do
Overlays change *how much* is at risk and *when*. They cannot create an edge
the signals don't have. A rule that improves drawdown by trading less counts as
a success only if it doesn't do so merely by switching the system off.

## Baseline
v1: 8 sleeves (`quantlab/strategies.py`), $300 risk per trade, costs as in
`instruments.py`. Data: Yahoo hourly NQ=F / GC=F, Aug 2024 – Dec 2026.

## Candidates (fixed parameters)
| id | rule | rationale |
|---|---|---|
| C1 cost cap | Skip a trade if its expected round-trip cost (2 × commission + entry slip + stop slip) is more than 4% of its dollar risk | Tight stops force big size, and costs scale with size (diagnosis: M5 pays 0.05 R/trade) |
| C2 model momentum | On the 1st of each month, a model is ON only if its trades closed in the prior 126 business days have mean R > 0 and n ≥ 15; OFF models keep being simulated ("shadow") so they can come back | Drop models that stop working, using only past data |
| C3 daily loss limit | No new entries for the rest of the ET day once that day's closed trades total ≤ −2 R | Losses cluster (20 days ≤ −3 R) |
| C4 drawdown throttle | When equity is > 10 R below its running peak, size = floor(qty / 2) (0 = skip) until a new peak | Classic DD control: smaller bets while the system is cold |
| C5 volatility filter | Skip entries when the instrument's 20-day mean hourly range is above the 75th percentile of its own trailing 250-day history (needs ≥ 60 days) | Diagnosis showed worse results in high-vol regimes. **Data-mined hypothesis**: must also pass the long-history check |
| C6 combined | C1 + C2 + C3 + C4 (+ C5 only if C5 passes on its own) | |

## Evaluation
* Metrics, in R units ($300): net, mean R/trade, max drawdown, worst month,
  daily CVaR 95%, and P(12 months losing) by a 20-day block bootstrap of daily P&L (5,000 runs).
* **Acceptance rule** (fixed): a candidate is adopted only if it improves
  *both* max drawdown and P(losing 12 months) versus v1 in *both* halves of the
  sample (split at the midpoint), and keeps ≥ 40% of v1's trades.
* **Long-history check** (C5 and the model families): daily QQQ / GLD since 2005,
  overnight (close→next open) and 50/20-day Donchian versions, with and without
  the volatility filter. A pattern that only exists in 2024–26 is not adopted.
* Whatever passes becomes **v2**. v1 and v2 are then paper-traded side by side.
  The paper record, not this backtest, is the real test.

## Addendum 1: long-history family test (written after the overlay results, before this test ran)
Overlay results (`research/results.json`): no candidate met the acceptance rule. C4 cut
max drawdown ~40% but not the chance of a losing year. Overlays can't fix a missing
edge, so the next question is which **signal families** have a durable edge.

* Data: Yahoo daily QQQ (Nasdaq-100) and GLD (gold), 2005-01 → 2026-12, never used before.
* Families, daily versions of M2-M4 / M6-M8 (ORB needs intraday data and can't be tested here):
  overnight drift (close→next open when close > SMA200, no Friday entries),
  Donchian 50/20 long/short close-to-close, RSI(2) 10/90 with SMA200 trend, exit 70/30.
* Costs: 2 bp per round trip for QQQ, 3 bp for GLD, charged on every entry/exit.
* **Pass rule (fixed):** net mean return per trade > 0 with t > 2.0 over the full span, AND
  positive net P&L in at least 3 of the 4 blocks 2005-10, 2011-15, 2016-20, 2021-26.
* C5 volatility filter is re-tested here: it passes only if it improves Sharpe in ≥ 3 of 4 blocks.
* v2 = only the hourly sleeves whose family passes on BOTH markets' long history, or on the
  matching market (QQQ→NQ sleeve, GLD→GC sleeve). Same $300 risk per trade.
