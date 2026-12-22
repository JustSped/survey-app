#!/usr/bin/env python3
"""Pretend $50 account that follows the video's regime-switching rule (research/PLAN.md, Addendum 8). WATCH ONLY.

Simulation on daily QQQ closes. It has no connection to Alpaca and cannot place an order.
The rule failed its test (Addendum 7); it is tracked on new data to see whether that was the right call.

  python switch50.py init     # start the account (refuses to overwrite)
  python switch50.py step     # add completed days to paper/switch50/daily.csv and print one line
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from cash50 import ET, daily  # noqa: E402
from regime_test import net, systems  # noqa: E402

ACCT = ROOT / "paper" / "switch50"
START, GO_LIVE = 50.0, "2026-12-22"
FIELDS = ["date", "close", "regime", "holds_qqq", "equity"]


def replay(df: pd.DataFrame, go_live: str) -> list[dict]:
    """One row per completed day since go-live. Starts in cash; the first decision is at the go-live close."""
    pos, reg, _ = systems(df)
    live = np.asarray(df.index >= pd.Timestamp(go_live))
    p = pos["SWITCH"] & live
    equity = START * np.cumprod(1 + net(p, df.close.pct_change().fillna(0).to_numpy()))
    return [{"date": str(df.index[i].date()), "close": f"{df.close.iat[i]:.2f}", "regime": str(reg[i]),
             "holds_qqq": int(p[i]), "equity": f"{equity[i]:.2f}"} for i in np.flatnonzero(live)]


def merge(old: list[dict], new: list[dict]) -> tuple[list[dict], list[str]]:
    """Recorded days are never rewritten. Returns (rows to add, recorded dates the replay now disagrees with)."""
    by_date = {r["date"]: r for r in new}
    changed = [r["date"] for r in old if r["date"] in by_date
               and (int(r["holds_qqq"]) != by_date[r["date"]]["holds_qqq"]
                    or abs(float(r["equity"]) - float(by_date[r["date"]]["equity"])) > 0.02)]
    last = old[-1]["date"] if old else ""
    return [r for r in new if r["date"] > last], changed


def step():
    go = json.loads((ACCT / "state.json").read_text())["go_live"]
    f = ACCT / "daily.csv"
    old = list(csv.DictReader(f.open())) if f.exists() else []
    add, changed = merge(old, replay(daily(refresh=True), go))
    if add:
        with f.open("a", newline="") as out:
            w = csv.DictWriter(out, fieldnames=FIELDS)
            if not old:
                w.writeheader()
            w.writerows(add)
    rows = old + add
    if not rows:
        print(f"switch50: $50.00, not started (first decision at the {go} close)")
        return
    r = rows[-1]
    flips = sum(int(a["holds_qqq"]) != int(b["holds_qqq"]) for a, b in zip([{"holds_qqq": 0}] + rows, rows))
    print(f"switch50 {r['date']}: equity ${float(r['equity']):.2f} ({float(r['equity']) - START:+.2f}) · market {r['regime']} · "
          f"{'holds QQQ' if int(r['holds_qqq']) else 'in cash'} · buys and sells so far {flips}"
          + (f" · CHECK: replay differs from the record on {', '.join(changed)}" if changed else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["init", "step"])
    if ap.parse_args().action == "step":
        return step()
    ACCT.mkdir(parents=True, exist_ok=True)
    sf = ACCT / "state.json"
    if sf.exists():
        sys.exit(f"{sf} exists; refusing to overwrite the record")
    sf.write_text(json.dumps({"go_live": GO_LIVE, "start": START, "rule": "SWITCH, PLAN Addendum 7", "orders": "none, simulated only",
                              "created": datetime.now(ET).isoformat(timespec="seconds")}, indent=1) + "\n")
    print(f"pretend $50 account starts at the {GO_LIVE} close")


if __name__ == "__main__":
    main()
