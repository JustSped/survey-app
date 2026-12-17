# quant-lab: automated NQ + gold, backtest → paper trading

A small, honest version of the kind of "quant system" dashboard shown in a
TikTok about "QUANTIS" (automated Nasdaq + gold futures). That video never
shows its rules, so this one uses its own **original, fully disclosed** rules.

## What's inside

| Piece | File |
|---|---|
| Hourly NQ=F / GC=F bars from Yahoo Finance, cached and merged | `quantlab/data.py` |
| 8 sleeves = 4 classic models × 2 markets (M1–M4 MNQ, M5–M8 MGC) | `quantlab/strategies.py` |
| Bar-by-bar execution with commission, slippage and pessimistic fills | `quantlab/engine.py` |
| Stats: Sharpe/Sortino, t-stat, Kelly, Monte Carlo, ACF, correlations, probabilistic Sharpe | `quantlab/stats.py` |
| Paper trading on live bars with the same engine | `quantlab/paper.py` |
| Dashboard (single self-contained HTML file) | `web/dashboard.html` → `reports/dashboard.html` |

### Models (parameters fixed before seeing any data, never tuned)
1. **Opening-range breakout.** The first session hour sets the range (NQ 09:00 ET, gold 08:00 ET). Trade the first close outside it, stop at mid-range, 2R target, flat by the end of the session.
2. **RSI(2) pullback.** RSI(2) < 10 buys and > 90 sells, in the direction of the 200-bar SMA. Exit when RSI crosses back through 70/30. 2 ATR stop.
3. **Donchian trend.** Enter on a 50-bar breakout, exit on the opposite 20-bar channel, 2.5 ATR stop.
4. **Overnight drift.** In an uptrend, buy into the session close and exit before the next open. No Friday entries.

### Execution assumptions
- Micro contracts: MNQ $2/pt, MGC $10/pt.
- Size = floor($300 ÷ stop distance in $). A trade that can't be sized is skipped.
- $0.85 commission per side. 1 tick slippage on market fills, 2 ticks on stop fills, none on limit targets.
- A signal fills at the next bar's open. If a bar hits both the stop and the target, it counts as a stop. A gap through the stop fills at the open.

### Integrity checks
- `tests/test_engine.py` covers the fill rules. It also includes a **no-look-ahead test**: cutting off the future must not change past trades.
- On a synthetic random walk the system is flat (−0.004 R/trade). A random walk has no edge, so flat is the expected result.
- **Placebo test:** the same entry times, stops and exits, but with a coin-flip direction, run 100 times. The real system has to beat that pile to claim it has an edge.

## Run it

```bash
pip install -r requirements.txt
python quant.py backtest              # downloads ~2 years of hourly bars, writes reports/dashboard.html
python quant.py backtest --synthetic  # offline pipeline test on random data
python quant.py paper init            # start a paper account now ($300 risk/trade)
python quant.py paper step            # update it (run hourly, e.g. from cron)
python quant.py paper loop --every 300
python tests/test_engine.py
```

Paper state lives in `paper/` (`state.json` holds the go-live time, `equity_log.csv` the hourly marks).
The ledger is recomputed from bars each step. Only bars that **closed after go-live** may open positions.

**This is research software, not financial advice.** Yahoo continuous-contract data
has roll gaps and no tick detail. Hourly bars hide intrabar order, and live fills will differ.
