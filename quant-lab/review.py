#!/usr/bin/env python3
"""Nightly review of the $50 account. READ-ONLY: it reports problems, it never trades, tunes or edits anything.

The idea came from a video about a bot that reviews and "fixes itself" every night. We kept the review and dropped
the self-fixing, because re-tuning itself did not beat the fixed rule (research/RESULTS.md, section 11).

  python review.py      # run after the daily update has been pushed
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from alpaca_bridge import KILL_LEVEL, LOG, STATE  # noqa: E402
from cash50 import ACCT, daily, paper_block  # noqa: E402
from quantlab.strategies import rsi  # noqa: E402
from regime_test import regimes  # noqa: E402

BACKTEST = {"win_pct": 72, "mean_pct": 0.59, "worst_pct": -10.5}   # live rule, 2005-2026, 184 trades


def problems(state: dict, logged_days: set, last_day: str, trade_returns: list, unsaved: str) -> list[str]:
    """Everything a person should look at. Empty list = all clear."""
    out = []
    if state.get("halted"):
        out.append(f"HALTED: {state['halted']}")
    if state.get("alert"):
        out.append(f"ALERT: {state['alert']}")
    if state.get("pending_sell"):
        out.append("a sell order has not been confirmed as filled")
    if last_day not in logged_days:
        out.append(f"no order step was recorded for {last_day}")
    if unsaved:
        out.append(f"not saved to GitHub: {unsaved}")
    if trade_returns and 100 * min(trade_returns) < BACKTEST["worst_pct"]:
        out.append(f"a trade lost {-100 * min(trade_returns):.1f}%, worse than any in the backtest ({-BACKTEST["worst_pct"]}%)")
    return out


def unsaved_work() -> str:
    def git(*a):
        return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, timeout=60)
    branch = git("branch", "--show-current").stdout.strip()
    if git("fetch", "-q", "origin", branch).returncode:
        return "could not reach GitHub to check"
    notes = []
    if git("status", "--porcelain", "--", ".").stdout.strip():
        notes.append("uncommitted changes")
    ahead = git("rev-list", "--count", f"origin/{branch}..HEAD").stdout.strip()
    if ahead != "0":
        notes.append(f"{ahead or '?'} unpushed commit(s)")
    return ", ".join(notes)


def main():
    df = daily(refresh=False)
    last = str(df.index[-1].date())
    c = df.close
    avg = c.rolling(200).mean().iat[-1]
    st = json.loads(STATE.read_text())
    days = {r["time_et"][:10] for r in csv.DictReader(LOG.open())} if LOG.exists() else set()
    model = paper_block(df, json.loads((ACCT / "state.json").read_text()))
    rets = [t["ret"] for t in model["trades"]]
    found = problems(st, days, last, rets, unsaved_work())
    print("review: " + ("ALL CLEAR" if not found else "LOOK AT THIS: " + "; ".join(found)))
    print(f"market on {last}: {regimes(c)[-1]} (information only) · QQQ {100 * (c.iat[-1] / avg - 1):+.1f}% from its 200-day "
          f"average, buys only above it · RSI(2) {rsi(c, 2).iat[-1]:.0f}, buys below 10")
    print(f"money ${model['equity']:.2f} · stops and halts below ${KILL_LEVEL:.0f}")
    if rets:
        print(f"trades so far {len(rets)}: {100 * sum(r > 0 for r in rets) / len(rets):.0f}% winners, average "
              f"{100 * sum(rets) / len(rets):+.2f}% (backtest {BACKTEST['win_pct']}% and {BACKTEST['mean_pct']:+.2f}%)")
    else:
        print("no trades yet, so there is nothing to compare with the backtest")


if __name__ == "__main__":
    main()
