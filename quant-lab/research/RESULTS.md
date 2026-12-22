# Research results: reducing risk of loss

Protocol: `research/PLAN.md` (committed before each test ran). R = $300.
Hourly sample: Aug 2024 – Dec 2026. Long-history sample: daily QQQ / GLD 2005 – 2026.

> Numbers corrected on 2026-12-17: an earlier version dropped trades that closed on Sunday evenings from the daily series. Conclusions unchanged.

## 1. Where v1 loses
* **Costs vs stop size:** gold ORB (M5) uses tight stops, so it sizes up to ~3.4 contracts and pays 0.05 R/trade in costs on a negative gross edge.
* **Clustering:** 20 days of −3 R or worse. Several sleeves lose on the same day.
* High-volatility regimes looked worse (later shown **not** to hold over 20 years).

## 2. Portfolio overlays (`research/run_research.py`, `research/results.json`)
| | max DD (R) | worst month (R) | P(losing year) | passes? |
|---|---|---|---|---|
| v1 | −57.9 | −12.6 | 65% | baseline |
| C1 cost cap 4% | −47.8 | −13.7 | 60% | no (worse in 2nd half) |
| C2 model momentum | −45.5 | −12.0 | 82% | no (picks models just before they fade) |
| C3 daily loss −2R | −58.3 | −12.6 | 68% | no |
| C4 DD throttle | −34.8 | −7.9 | 68% | no (smaller losses, same odds of losing) |
| C5 vol filter | −54.9 | −12.5 | 66% | no |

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
| net | −25.9 R (−$7.8k) | +3.4 R (+$1.0k) |
| max drawdown | −57.9 R (−$17.4k) | **−8.9 R (−$2.7k)** |
| worst month | −12.6 R | **−4.3 R** |
| daily CVaR 95% | −2.5 R | **−1.0 R** |
| P(losing year), bootstrap | 65% | **43%** |

v2 cuts the size of possible losses by ~85% and makes a losing year less likely.
It is **not** proven profitable: about break-even over 2.4 years, with a losing
second half on just 49 trades. The hourly numbers above were seen before v2 was
chosen, so they are not out-of-sample. The 20-year test is the evidence for v2;
the paper account is the test.

## 4b. A hidden sizing filter (found while checking v2)
At $300 risk, a trade is skipped when one MNQ with a 2-ATR stop costs more than $300.
As NQ rose to ~27,000, that happened to **67-96% of v2's signals each quarter in 2026**.
The backtest was quietly trading only calm markets, which probably also explains the
"low volatility is better" pattern in section 1.

| v2 rules at | trades | net R | max DD | P(losing year) | 2nd-half net R |
|---|---|---|---|---|---|
| $300 | 250 | +3.4 | −8.9 R (−$2.7k) | 43% | −7.5 (49 trades) |
| $450 | 404 | +17.6 | −11.6 R (−$5.2k) | 28% | −4.0 |
| $600 | 476 | +5.9 | −15.1 R (−$9.1k) | 42% | −13.4 |
| $900 | 493 | +14.6 | −13.6 R (−$12.2k) | 32% | −9.5 |

There's no consistent pattern across budgets, and the second half lost money at every
size. Picking the "best" budget here would be data-mining.

## 5. What is being tested now
Two paper accounts, same engine, append-only ledgers:
* `paper/`: v1, live since 2026-12-17 08:00 ET
* `paper/v2/`: v2 at $300, live since 2026-12-17 08:00 ET (created 08:52; its first tradable bar closes at 09:00)
* `paper/v2x/`: v2 rules at $900 risk so nearly every signal trades (compare in R)

Paper money only. Each account's ledger is append-only and replays from bars,
so running `python quant.py paper step` once a day catches every bar since the last run.

## Ideas *not* yet tested (would each need a new pre-registered entry)
* Trade the daily-horizon versions that passed (they need wider stops than $300 risk allows on MNQ: ~1 daily ATR ≈ $800 per micro contract).
* Add more uncorrelated markets with long histories (e.g. ES, bonds) rather than more rules on the same two.

## 6. $50 cash account (PLAN Addendum 2), 2026-12-17
Fractional QQQ shares, no leverage, no shorting; daily bars 2005 → 2026; `research/cash50_test.py` → `research/cash50.json`.

| QQQ, 2 bp/side | 2005-19 final ($50 start) | max drop | worst year | losing years | 2020-26 CAGR | 2020-26 max drop |
|---|---|---|---|---|---|---|
| O overnight | $49.92 | −16.8% | −10.4% | 7/15 | +5.9% | −12.2% |
| **R RSI(2)** | **$92.10** | **−13.3%** | −8.9% | 4/15 | +6.5% | −11.0% |
| O+R | $83.20 | −20.1% | −13.7% | 6/15 | +8.1% | −16.7% |
| buy & hold | $269.07 | −53.6% | −41.9% | 2/15 | +16.9% | −35.6% |

* Selection rule (fixed in advance) picks **R**: profitable in 2005-19 at stress cost, smallest drawdown.
  Full span: $50 → $142.65 (+4.9%/yr), worst drop −13.3%, 8.4 trades/yr, 72% winners, in the market ~17% of days.
* The overnight rule's edge is roughly the size of its costs: it makes money at 1 bp/side and loses at 2 bp.
  With fractional shares (no closing-auction orders) the 2 bp case is the realistic one, so O was dropped.
* GLD versions were weaker than QQQ in every row (check only, not traded).
* Honest scale: at +5%/yr, $50 earns about $2.50 a year. The point of the $50 account is to prove the
  rules and the plumbing live, not to make money; the profit scales only with the money put in, and so do the losses.
* Paper account `paper/cash50/` live from the close of 2026-12-17, rules frozen; page `reports/cash50.html`.

## 7. More funds, same rule (PLAN Addendum 3), 2026-12-17. Research only
13 funds (SPY QQQ IWM DIA + 9 sector SPDRs), 4 slots of 1/4 equity, 2 bp/side; `research/multifund_test.py` → `research/multifund.json`.

| $50 start | 2005-19 final | CAGR | max drop | worst year | losing yrs | trades/yr | 2020-26 CAGR | 2020-26 max drop |
|---|---|---|---|---|---|---|---|---|
| 13 funds ×4 | $95.87 | +4.4% | **−16.5%** | −7.3% | 3/15 | 59 | +6.9% | −11.3% |
| QQQ only (live rule) | $92.10 | +4.2% | **−13.3%** | −8.9% | 4/15 | 8.5 | +6.5% | −11.0% |

* **Fails the adoption rule:** about 7× more trades and slightly more return, but a *bigger* worst drop in
  2005-19 (−16.5% vs −13.3%). The rule needed both a smaller drop and a higher return. Not adopted.
* Every fund except XLB made money with this rule over 2005-26, so the dip-buying pattern is broad, but
  splitting $50 four ways mostly multiplied trades and costs, not profit.
* The "invested %" column in the JSON counts position-days across 4 slots, so it can exceed 100%.

## 8. Ideas from a trading clip (PLAN Addendum 4), 2026-12-21. Research only
`research/clip_ideas_test.py` → `research/clip_ideas.json`. $50, QQQ, 2 bp per side, data to 2026-12-16.

| Rule | 2005-19 trades | mean/trade | CAGR | max drop | 2020-26 trades | mean/trade | CAGR | max drop | verdict |
|---|---|---|---|---|---|---|---|---|---|
| **R (live rule)** | 128 | +0.50% | +4.2% | −13.3% | 56 | +0.81% | +6.5% | −11.0% | baseline |
| R + SMT (QQQ/SPY disagree) | 50 | +0.42% | +1.3% | −19.4% | 20 | +0.69% | +2.0% | −6.5% | fail |
| R + Hurst < 0.5 | 112 | +0.46% | +3.3% | −13.3% | 51 | +0.75% | +5.4% | −11.0% | fail |
| R + Fibonacci zone | 25 | +0.84% | +1.4% | −8.1% | 8 | +0.69% | +0.8% | −9.0% | fail |
| Z-score −2 → 0 | 45 | +1.26% | +3.7% | −11.9% | 20 | +0.57% | +1.5% | −22.4% | fail |
| Kalman innovation −2 | 28 | +1.76% | +3.3% | −10.1% | 12 | −0.53% | −1.1% | −23.5% | fail |

* Against 1,000 random filters keeping the same share of buy days, SMT beat 13%, Hurst 14%, Fibonacci 69%
  (99% needed). None picks better trades than chance.
* Z-score and Kalman had more profit per trade and smaller drops in 2005-19, then got worse in 2020-26 with
  drops about twice the live rule's: adopting them on the first period alone would have been a mistake.
* These are single daily-bar definitions of ours. They do not rule out other versions or intraday use.
* Gamma exposure was not tested: no historical option open-interest data.
* Live rule unchanged.

**Operations note, 2026-12-21:** the two weekday tasks (15:44 and 17:23 ET) now run in the main session. The earlier
versions started fresh sessions that could not push, so the $50 account's saved state (budget, halt flag) was not kept.

## 9. Ideas from three YouTube lessons (PLAN Addendum 5), 2026-12-21. Research only
`research/lessons_test.py` → `research/lessons.json`. Data to 2026-12-16. None passes.

**(a) Daily QQQ, $50, long only, 2 bp per side**

| Rule | 2005-19 trades | mean/trade | CAGR | max drop | beats random | 2020-26 trades | mean/trade | CAGR | max drop |
|---|---|---|---|---|---|---|---|---|---|
| **R (live rule)** | 128 | +0.50% | +4.2% | −13.3% | n/a | 56 | +0.81% | +6.5% | −11.0% |
| SWEEP | 137 | −0.22% | −2.8% | −57.9% | 1% | 68 | −0.21% | −3.2% | −33.6% |
| FVG | 91 | +0.21% | +1.1% | −10.5% | 60% | 51 | +0.02% | −0.1% | −14.5% |
| OB | 67 | −0.16% | −0.8% | −17.4% | 10% | 38 | +0.31% | +1.4% | −15.2% |
| AR1 | 723 | +0.08% | +3.2% | −32.0% | 76% | 452 | +0.30% | +20.0% | −16.6% |

**(b) Hourly NQ + GC, long and short, R units** (halves split 2025-10-12)

| Rule | trades | mean R | first half | second half | beats coin flip | verdict |
|---|---|---|---|---|---|---|
| SWEEP | 1,869 | −0.13 | −0.15 | −0.11 | 1% | fail |
| FVG | 416 | +0.07 | +0.02 | +0.12 | 95% | fail (99% needed) |
| OB | 320 | −0.03 | −0.04 | −0.02 | 28% | fail |
| VALUE | 531 | −0.10 | −0.06 | −0.14 | 11% | fail |

* SWEEP, the core "smart money" idea, did worse than random entries on both data sets.
* FVG was the only pattern positive in both hourly halves; it missed the bar we set.
* AR1 failed on 2005-19 (lower CAGR, drop more than twice R's). Its 2020-26 gain was checked for look-ahead and is
  real, but 2020 alone made +86%; without its 10 best days it falls to 11%/yr, and buy & hold made 17%/yr
  (max drop −35.6%). That look was made after the result, so it is a description, not evidence.
* Our definitions, one version each. Tick-based order flow (delta, absorption) was not testable.
* **The live rule by the quant video's yardsticks** (2005-2026, 184 trades): expected value +0.59% per trade
  (bootstrap 95% range +0.28% to +0.88%), 72% winners, average win +1.58%, average loss −1.98%, worst trade −10.5%, Sharpe 0.57.

## 10. Quarterly theory, Hawkes, and a cost check (PLAN Addendum 6), 2026-12-21. Research only
`research/quarters_test.py` → `research/quarters.json`. Data to 2026-12-16.

* **CLOCK: contradicted.** "Q1 expands → Q2 chops" needs a negative link; it is strongly positive: rank correlation
  NQ +0.49, GC +0.37, ES +0.53, positive in both halves of all three (1,133 pooled NQ+GC days, p far below 0.01, wrong sign).
  After a big Q1, NQ's Q2 was about 1.3x its usual size; after a small Q1, 0.8x. Quiet follows quiet, wild follows wild.
* **QSMT: fail.** 686 trades, mean −0.16 R (halves −0.08, −0.24); coin-flip direction −0.11 R; beats 14% of coin flips.
* **HAWKES filter: fail.** Mean trade +0.49% against R's +0.50% in 2005-19 (beats 22% of random filters), +0.69% against
  +0.81% in 2020-26, and CAGR falls from 4.9% to 2.7%. The underlying effect is real: after a big day, another
  follows within 5 days 46% of the time against 26% usually. It tells you risk is up, not direction.
* **Cost check on R** ($50 start, 2005-2026): final $142.65 at 2 bp per side, $127.73 at 5, $106.25 at 10, $73.50 at 20,
  $35.13 at 40. Break-even about 30 bp per side, so the edge has room over the 2 bp we assume.

## 11. The "regime-switching bot" clip against our rules (PLAN Addendum 7), 2026-12-21
`research/regime_test.py` → `research/regime.json`. QQQ, $50, 2 bp per side, data to 2026-12-16.

| System | 2005-19 CAGR | max drop | 2020-26 CAGR | max drop | sized to R's risk: CAGR 05-19 / 20-26 | timing beats random shifts | verdict |
|---|---|---|---|---|---|---|---|
| **R (live rule)** | +4.2% | −13.3% | +6.5% | −11.0% | n/a | n/a | baseline |
| SWITCH (the video) | +6.8% | −16.5% | +15.2% | −15.8% | +5.5% / +12.1% (80% invested) | 41% | **fail**: 3 of 4 marks |
| MIX (theirs + ours) | +6.2% | −20.7% | +17.4% | −14.8% | +4.0% / +10.8% (62%) | 33% | fail |
| SELFTUNE ("fixes itself") | +5.2% | −17.5% | +8.6% | −23.5% | +4.1% / +6.8% (76%) | 91% | fail |
| HOLD (the market) | +11.8% | −53.6% | +17.1% | −35.6% | n/a | n/a | n/a |

* **SWITCH is the closest any idea has come.** At equal risk it beat R in both periods. It failed because its choice of days
  was no better than random shifts of the same positions: in 2005-19 its gain came from being invested 61% of the time
  instead of 16%, not from telling good days from bad. Not adopted.
* **SELFTUNE** changed settings 51 times in 242 months and its worst drop in 2020-26 was twice R's.
* **"Refuse to trade unless it beats the market":** over 6 back-to-back periods R beat buy and hold on return 0 of 6, on
  Sharpe 3 of 6, on max drop 6 of 6. By that rule the video's own bot (2 of 6) would not trade either. R is a
  low-loss rule, not a market-beating one.
* **Kill switch: ours stays at $40.** Neither stop fired on R in 2005-2026. In 10,000 resamples of R's trades, −15% from
  the peak stopped a healthy account 22% of the time within 5 years (limit was 10%); $40 did so 2% of the time.
* **Taken from the video:** the nightly review, as read-only `review.py` (halt, unconfirmed sale, missed order step, unsaved
  records, a trade worse than the backtest's worst). It reports and never changes a rule.
* Already in place before the video: paper first, a kill switch checked before every order, cash when QQQ is below its
  200-day average. The video's CRASH label applied at the 2026-12-16 and 2026-12-21 closes, and the account was in cash.

## 12. The midterm-election claim (PLAN Addendum 9), 2026-12-21. Description only
`research/midterm_check.py` → `research/midterm.json`. S&P 500 price only, 1950 to 2026-12-21.

| | cases | higher after 252 days | mean | median worst dip | deepest dip |
|---|---|---|---|---|---|
| after midterms | 19 | 100% | +14.6% | −2.1% | −16.4% (2018) |
| all other start days | 19,094 (overlapping) | 75% | +9.4% | −5.3% | −52.6% |

* **The claim is true.** Both halves agree (1950-1986: 10 of 10; 1990-2022: 9 of 9). Random start days, one per 4-year
  block, are all positive about 0.2% of the time, but that overstates the evidence: the pattern was picked after seeing the history.
* 3 of the 19 fell 13% or more below the starting price on the way (1974, 2002, 2018).
* 2026 so far: 32 sessions, −4.4%, and −10.3% at the lowest close, deeper than 16 of the 19 past cases.
* QQQ held for those 12 months, 5 cases: +16.2%, +7.4%, +13.2%, +14.6%, +43.7%; the live rule over the same dates: +2.5%, −3.1%,
  +5.0%, +3.8%, −1.0%.
* Live rule unchanged, as fixed in advance.
