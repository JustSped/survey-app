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

## Addendum 2: $50 cash account (written 2026-12-17, before any of these tests ran)
The user wants a **$50** account. Micro futures can't be traded at that size (one MNQ stop is
$300–900 of risk), so this is a **cash account in fractional ETF shares: no leverage, no
shorting**, so the most it can ever lose is the $50 itself.

* Instrument: QQQ (only market whose families passed Addendum 1). GLD is run as a check only.
* Data: Yahoo daily bars 2005-01 → 2026-12 (same file as Addendum 1).
* Candidates (rules fixed, from the Addendum 1 families that passed; long-only versions):
  * **O** overnight: buy at the close when close > SMA200 and it's Mon–Thu, sell at next open.
  * **R** RSI(2): buy at the close when close > SMA200 and RSI(2) < 10, sell at the close when RSI(2) > 70.
  * **O+R**: R when it signals (held close-to-close), otherwise O. Never more than 100% invested.
  * Benchmarks: buy-and-hold QQQ; cash.
* Costs per side: **1 bp** (base: spread + SEC fee) and **2 bp** (stress: fractional shares can't
  use closing-auction orders, so the fill is a market order a minute before the close). No commission.
* Metrics on $50: final value, CAGR, max drawdown %, worst calendar year %, losing years,
  time invested %, trades per year.
* **Selection rule (fixed):** pick by the 2005–2019 period only. Among candidates that make money
  there at the 2 bp stress cost, take the one with the smallest max drawdown. 2020–2026 is reported
  as a check; it was already seen in aggregate in Addendum 1, so it is not a clean holdout.
* The chosen rules are frozen and paper-traded forward from the next close, starting at $50.
  The forward paper record decides whether this is ever worth real money.

### Operating safeguards for the $50 account (added 2026-12-17; operational, not a rule change)
The user asked to run the $50 account as if it were real money. The trading rule is unchanged; these only
limit damage if something breaks: no new order while one is open; the budget follows Alpaca's real fills;
if the account value falls below **$40** (−20%, beyond the −13% backtest worst drop) the position is sold and
trading halts until a person reviews it; a daily read-only check compares Alpaca with the model.

## Addendum 3: more funds, same rule (written 2026-12-17, before this test ran). RESEARCH ONLY.
The user wants more trades, but only **after the $50 QQQ account has a stable forward record**. Nothing from
this test is paper-traded until then.
* Universe (fixed): SPY, QQQ, IWM, DIA and the nine original sector SPDRs XLB, XLE, XLF, XLI, XLK, XLP, XLU, XLV, XLY.
* Rule: unchanged R (long only; buy at the close when close > SMA200 and RSI(2) < 10; sell at the close when RSI(2) > 70).
* Portfolio: $50 cash, fractional shares, no leverage. **4 slots**: each new position gets 1/4 of current equity
  (or all remaining cash if less). If more funds signal than free slots, take the lowest RSI(2) first.
* Costs: 2 bp per side (stress level from Addendum 2).
* Compare with QQQ-only R on the same metrics, same periods (dev 2005-2019, check 2020-2026).
* **Adoption rule (fixed):** the multi-fund version is a candidate only if, in 2005-2019, it has a smaller max
  drawdown AND a higher CAGR than QQQ-only R, AND it makes money in 2020-2026. Even then it waits for the $50 record.

## Addendum 4: ideas from a TikTok clip (written 2026-12-21, before any of these tests ran). RESEARCH ONLY.
Source: a 14 s clip (@zyrotradezz) naming gamma exposure, SMT divergence, mean reversion, Fibonacci, Hurst
exponent and Kalman filter, then one winning NQ trade. It gives no rules or track record, so the definitions
below are ours: one fixed version each, no tuning. The live $50 rule stays frozen whatever happens here.

Data: daily QQQ and SPY, 2005-01-01 to 2026-12-16, 2 bp per side, $50, long only. Baseline = live rule R.

**Filters** (take R's buy only if the condition also holds at that close; R's exit unchanged):
* **SMT**: exactly one of QQQ / SPY made a low today below its own prior 10-day low (they disagree).
* **HURST**: 250-day Hurst exponent < 0.5 (slope of log std of k-day log-price changes on log k, k = 2..20).
* **FIB**: close is inside the 0.618-0.786 retracement of the move from the 60-day-window swing low (the lowest
  low before the high) to the 60-day high.

**Replacements** (different entry/exit, still only when close > SMA200):
* **ZSCORE**: buy when (close - SMA20) / SD20 < -2; sell when it is > 0.
* **KALMAN**: local-level filter on log price, q/r = 0.01; buy when the innovation is < -2 of its own trailing
  60-day std (prior days only); sell when close > the filtered level.

**Not testable:** gamma exposure needs historical option open interest by strike, which we do not have.

**Pass rule (fixed).**
* Filter: in 2005-2019 at least 40 trades, smaller max drawdown than R, and mean return per trade above
  the 99th percentile of 1,000 random filters that pass the same share of R's buy days (99% because several ideas
  are tested at once); and in 2020-2026 a mean return per trade above R's.
* Replacement: in 2005-2019 higher CAGR and smaller max drawdown than R; and it makes money in 2020-2026.
* A pass earns a separate paper account, not a change to the live rule.
* Caveat: this history has been used in earlier addenda, so even a pass is weak evidence until paper-traded.

## Addendum 5: ideas from three YouTube lessons (written 2026-12-21, before any of these tests ran). RESEARCH ONLY.
Sources, read as full transcripts: "Learn Every ICT Concept in 17 Minutes" (Pro Trading School), "Introduction to
Quantitative Trading" (MemLabs), "The Only Orderflow Guide You'll Ever Need" (Fabervaale ENG). One fixed version each,
no tuning. Where a video gives no number, ours is marked (ours). The live $50 rule stays frozen whatever happens.

**Patterns** (long version; shorts mirror it). ATR = ATR(14). Stop distance is at least 0.5 ATR (ours); time stop 20 bars (ours).
* **SWEEP** (ICT liquidity grab / power of three): support S = lowest low of bars t-22..t-3 (ours); the low of bars t-2..t
  went below S; bar t is the first close back above S. Stop = low of t-2..t. Target = highest high of bars t-22..t-3.
* **FVG** (fair value gap): low[k] > high[k-2], gap >= 0.25 ATR (ours), and close[k] above the highest high of bars
  k-21..k-2 (break of structure). First bar within 20 (ours) to touch low[k]: enter if it closes above low[k], else void.
  Stop = lower of gap bottom and that bar's low. Target = 2x stop (ours).
* **OB** (order block): same gap and break; block = candle k-2. First bar within 20 to touch high[k-2]: enter if it
  closes above high[k-2], else void. Stop = lower of low[k-2] and that bar's low. Target = 2x stop (ours).
* **VALUE** (order flow: failed auction back into value): value area = 68% of the previous cash session's volume around the
  busiest price, built from hourly bars with volume spread evenly over each bar's range (an approximation). In today's
  cash session price trades below the value-area low, then an hourly bar closes back inside: buy, stop = session low so
  far, target = value-area high, flat at the session end, one trade per day. Hourly only.
* **AR1** (quant intro): regress QQQ's daily log return on the previous day's, refit daily on all past data (at least 250
  days). Hold for the next day when the prediction is above 0.04% (the round-trip cost). Daily only.

**Where.** (a) Daily QQQ, $50, long only, 2 bp per side, entry at the signal close, stop checked before target, gaps fill
at the open; dev 2005-2019, check 2020-2026-12-16. (b) Hourly NQ and GC together, long and short, the existing engine (fill
at next open, commissions, slippage), entries outside 16-20 ET, results in R, risk budget $3,000 so size never skips a
trade; two halves of 2024-08 to 2026-12-16.

**Pass rule (fixed).**
* (a) 2005-2019: at least 40 trades, higher CAGR and smaller max drawdown than the live rule R, and mean return per trade
  above the 99th percentile of 1,000 random runs (same number of trades on random days with the same stop and
  target distances; for AR1 the same number of random days held). 2020-2026: makes money.
* (b) at least 40 trades and positive mean R in both halves, and full-sample mean R above the 99th percentile of 1,000 runs with
  the same signals but coin-flip direction.
* A pass earns a separate paper account, not a change to the live rule.

**Not testable here:** delta, absorption, exhaustion, big-trade filters and order-book pressure need tick or order-book
data, which we do not have.

**Also report (not a test):** the quant video's yardsticks for R itself: expected value per trade, average win and
loss, Sharpe ratio, and a bootstrap 95% range for the mean trade.

## Addendum 6: "quarterly theory" clip and three paper pages (written 2026-12-21, before any of these tests ran). RESEARCH ONLY.
Sources: a 25 s clip (@apollommxm; on-screen text only, audio not heard) and an image showing one page each of: SPDE models for limit
order book dynamics, an introduction to the Hawkes process, and Daniels et al. 2003 (Phys. Rev. Lett. 90). One fixed
version each, no tuning. (ours) marks our own choices. Data end 2026-12-16. The live $50 rule stays frozen.

**Quarterly theory** (day from 18:00 ET: Q1 18-24, Q2 0-6, Q3 6-12, Q4 12-17), hourly NQ, GC and ES since 2024-08.
* **CLOCK** ("Q1 expands -> Q2 chops; Q1 chops -> Q2 expands"): each quarter's high-low range divided by the median range of the
  same quarter over the previous 20 days (ours). The claim needs a NEGATIVE rank correlation between Q1 and Q2 of the
  same day. Supported if it is negative in both halves for both NQ and GC and the pooled full-sample p < 0.01.
* **QSMT** ("one takes the low, one doesn't, price turns from there"), traded on NQ against ES: in a quarter, exactly one of NQ and
  ES has traded below its previous quarter's low so far, and NQ's hourly close is above NQ's previous-quarter low.
  Buy NQ at the first such bar of the quarter; shorts mirror it. Stop = NQ's low of the quarter so far (at least 0.5 ATR), target 2x stop,
  time stop 20 bars, entries outside 16-20 ET (ours). Same engine and pass rule as Addendum 5(b).

**Hawkes process** (events make more events likely, then the effect fades):
* **HAWKES** filter on the live rule R: an event is a daily QQQ move larger than 2x its trailing 60-day standard deviation (prior days);
  excitation = sum over past events, today included, of exp(-age x ln2/5), a 5-day half-life. Take R's buy only if excitation < 0.5 (ours).
  Pass rule: the filter rule of Addendum 4.
* Also report whether big moves really cluster (chance of another within 5 days after one, against the usual chance).

**Daniels et al.** is about where spreads and price impact come from, not when to trade. We use it as a prompt for a cost check on R:
result at 2, 5, 10, 20 and 40 bp per side, and the break-even cost. Reported, not a pass/fail test.

**SPDE order-book model:** needs full order-book data, not testable here.

**Count of ideas:** with Addenda 4 and 5 this makes 13 ideas tested against the same history, so one could reach the
99th percentile by luck about 1 time in 8. A lone pass must be read with that in mind.

## Addendum 7: a "regime-switching trading agent" clip against our own rules (written 2026-12-21, before these tests ran)
Source: a 39 s clip (@nicksaraev.daily; on-screen text only, audio not heard) promoting a prompt that builds a bot. We have
not seen the prompt. Its claims: detect CALM / RANGING / VOLATILE / CRASH and switch strategy; stop at −15%; check a kill
switch before every order; walk-forward backtest in 6 folds and refuse to trade unless it beats the market; nightly
review that "fixes itself"; paper first. The user asked to combine its rules with ours and cross-check both.

**Regimes** at each QQQ close (all thresholds ours, one fixed version). vol = 20-day standard deviation of returns; high vol =
in the top 20% of the previous 252 days.
CRASH: close < SMA200 and high vol. VOLATILE: close >= SMA200 and high vol. CALM: not high vol and close > SMA50 > SMA200. RANGING: the rest.

**Systems** (QQQ, $50, long or cash, 2 bp per side, a day's position is set at the prior close):
* **R**: the live rule. **HOLD**: buy and hold ("the market").
* **SWITCH** (the video): CALM = hold; RANGING = R's position; VOLATILE = breakout (in above the prior 20-day high, out below the
  prior 10-day low); CRASH = cash (this account cannot short or hedge).
* **MIX** (theirs + ours): CALM = hold; every other regime = R's position (R never buys below SMA200).
* **SELFTUNE** (the "fixes itself" claim): on the first trading day of each month re-pick R's settings from 48 combinations (entry RSI
  5/10/15/20, exit 60/70/80, trend 100/150/200/250 days) by highest return over the previous 504 days; ties keep R's own.

**Pass rule: better than R at equal risk.** Scale the system down (keep part in cash, fixed fraction f <= 1) so its 2005-2019 max drop
equals R's. Pass if, at that f, its CAGR beats R's in 2005-2019 AND in 2020-2026, its 2020-2026 max drop is no more than 2 points worse
than R's, and in 2005-2019 its mean return per invested day is above the 95th percentile of 1,000 random circular shifts of its own positions.
A pass earns a separate paper account; it does not replace the live rule.

**The video's own gate**, applied to every system including R: 6 equal back-to-back periods of 2005-2026; report how many beat HOLD on
total return, on Sharpe ratio and on max drop.

**Kill switch.** Compare ours (stop at $40, −20% from the start) with −15% from the account's highest value. Report whether each would
have fired on R in 2005-2026, and the chance of a false stop within 5 years (10,000 resamples of R's trades).
Decision rule: adopt −15% from the peak if it never fired on R in the backtest and its 5-year false-stop chance is
under 10%. This is an operating safeguard, not a signal change; it can only stop trading earlier, and it is decided before
the account's first QQQ trade.

## Addendum 8: SWITCH on the watch list (written 2026-12-21, before its first day)
SWITCH failed Addendum 7. The user asked to follow it anyway as a separate pretend account. New data is the fairest test, so
this is a watch, not an adoption.
* Account `switch50`: $50, QQQ, simulated in this repository only. No Alpaca orders; `switch50.py` has no order code.
* Rules: exactly SWITCH from Addendum 7 (`research/regime_test.py`), whole account in or out, 2 bp per side. FROZEN.
* Live from the close of 2026-12-22, starting in cash. Its position each day is what the rule says at that close.
* **When it is judged:** not before 2027-12-22, and then only as evidence. It is compared with cash50 over the same dates, both as it
  ran and scaled to 80% invested (the equal-risk size from Addendum 7). About one year of data cannot prove an edge.
* It can replace the live rule only by the user's decision, after a new pre-registered test. Good months do not count as a pass.

## Addendum 9: the midterm-election claim (written 2026-12-21, before the numbers were run). DESCRIPTION ONLY.
Source: an 18 s montage (@stoicresearch; on-screen text only, audio not heard). It gives no trading rule. Its one checkable claim:
the S&P 500 was higher 12 months after every US midterm election since 1950.
* Data: S&P 500 daily closes, price only. Start = first close after election day (first Tuesday after the first Monday of November,
  1950-2022 every 4 years, 19 cases); end = 252 trading days later.
* Report: share positive, mean, worst fall below the starting price on the way, against every other 12-month window; how often
  19 windows, one drawn at random from each 4-year block, are all positive; the same for 1950-1986 and 1990-2022.
* On QQQ since 2004 (5 cases only): holding for those 12 months against the live rule over the same dates.
* **No result here can change the live rule.** 19 cases is too few, and only 5 fall inside our QQQ data. The claim was also picked
  by its author after seeing the history.
