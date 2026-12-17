#!/usr/bin/env python3
"""Alpaca connector for the $50 account. PAPER TRADING ONLY.

Runs the frozen cash50 rule (RSI(2) on QQQ, long only, research/PLAN.md Addendum 2)
against an Alpaca paper account, a few minutes before the close:
  * buy QQQ (fractional, notional $) when QQQ > 200-day average and RSI(2) < 10
  * sell the whole QQQ position when RSI(2) > 70
Only the $50 budget (plus/minus what it has made) is ever traded, whatever the
paper account's balance is. Every decision and order is logged to paper/alpaca/.

  python alpaca_bridge.py status            # account, QQQ position, recent orders
  python alpaca_bridge.py signal            # what the rule says right now (no orders)
  python alpaca_bridge.py sync [--dry-run]  # act on the rule; only 15:45-15:58 ET on market days

Keys: the session's network proxy adds them to requests to paper-api.alpaca.markets
(header APCA-API-SECRET-KEY, and APCA-API-KEY-ID, or the key ID from the
ALPACA_KEY_ID environment variable). The placeholders below are replaced by the proxy.
The live-trading host is deliberately not supported: moving to real money is a separate,
explicit change.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from cash50 import daily, SYM  # noqa: E402
from quantlab.strategies import rsi  # noqa: E402

BASE = "https://paper-api.alpaca.markets"      # paper only; never the live host
assert "paper-api" in BASE
ET = ZoneInfo("America/New_York")
DIR = ROOT / "paper" / "alpaca"
STATE = DIR / "state.json"
LOG = DIR / "orders.csv"
START_BUDGET = 50.0


def _req(method, path, body=None):
    headers = {"APCA-API-KEY-ID": os.environ.get("ALPACA_KEY_ID", "placeholder-key-id"),
               "APCA-API-SECRET-KEY": "placeholder-injected-by-proxy",
               "Content-Type": "application/json", "Accept": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:300]
        raise SystemExit(f"Alpaca {method} {path} -> HTTP {e.code}: {msg}")


def state():
    DIR.mkdir(parents=True, exist_ok=True)
    if STATE.exists():
        return json.loads(STATE.read_text())
    s = {"budget": START_BUDGET, "created": datetime.now(ET).isoformat(timespec="seconds"), "host": BASE}
    STATE.write_text(json.dumps(s, indent=1))
    return s


def save(s):
    STATE.write_text(json.dumps(s, indent=1))


def log(row: dict):
    new = not LOG.exists()
    with LOG.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["time_et", "action", "rsi2", "above_sma200", "price", "notional",
                                          "qty", "order_id", "status", "budget", "note"])
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in w.fieldnames})


def live_signal():
    """RSI(2) and trend using today's live price as the close (decision is made just before the close)."""
    now = datetime.now(ET)
    df = daily(refresh=True, now=now.replace(hour=23, minute=59))   # keep today's forming bar
    r2 = float(rsi(df.close, 2).iat[-1])
    up = bool(df.close.iat[-1] > df.close.rolling(200).mean().iat[-1])
    return {"date": str(df.index[-1].date()), "price": round(float(df.close.iat[-1]), 2), "rsi2": round(r2, 1),
            "above_sma200": up, "buy": up and r2 < 10, "sell": r2 > 70}


def qqq_position():
    for p in _req("GET", "/v2/positions"):
        if p["symbol"] == SYM:
            return p
    return None


def cmd_status():
    a = _req("GET", "/v2/account")
    s = state()
    pos = qqq_position()
    print(f"Alpaca PAPER account {a.get('account_number')} · status {a.get('status')} · "
          f"cash ${float(a['cash']):,.2f} · equity ${float(a['equity']):,.2f}")
    print(f"$50 strategy budget: ${s['budget']:.2f}")
    print(f"QQQ position: {pos['qty']} sh, value ${float(pos['market_value']):.2f}, P/L ${float(pos['unrealized_pl']):+.2f}"
          if pos else "QQQ position: none")
    for o in _req("GET", "/v2/orders?status=all&limit=5&direction=desc"):
        print(f"  {o['submitted_at'][:19]} {o['side']} {o['symbol']} notional={o.get('notional')} qty={o.get('qty')} "
              f"{o['status']} filled_avg={o.get('filled_avg_price')}")


def cmd_sync(dry):
    s = state()
    clock = _req("GET", "/v2/clock")
    now = datetime.now(ET)
    close = datetime.fromisoformat(clock["next_close"]).astimezone(ET)
    mins_left = (close - now).total_seconds() / 60
    if not clock["is_open"] or not (2 <= mins_left <= 15):
        print(f"Not in the pre-close window (market open: {clock['is_open']}, {mins_left:.0f} min to close). Nothing done.")
        return
    sig = live_signal()
    pos = qqq_position()
    row = {"time_et": now.isoformat(timespec="seconds"), "rsi2": sig["rsi2"], "above_sma200": sig["above_sma200"],
           "price": sig["price"], "budget": round(s["budget"], 2)}
    if pos and sig["sell"]:
        value = float(pos["market_value"])
        row.update(action="SELL", qty=pos["qty"], notional=round(value, 2))
        if not dry:
            o = _req("DELETE", f"/v2/positions/{SYM}")
            s["budget"] = round(value, 2)          # budget now = what the position was worth
            save(s)
            row.update(order_id=o.get("id", ""), status=o.get("status", ""), budget=s["budget"])
    elif not pos and sig["buy"]:
        notional = round(min(s["budget"], float(_req("GET", "/v2/account")["cash"])), 2)
        row.update(action="BUY", notional=notional)
        if notional >= 1 and not dry:
            o = _req("POST", "/v2/orders", {"symbol": SYM, "notional": str(notional), "side": "buy",
                                            "type": "market", "time_in_force": "day"})
            row.update(order_id=o.get("id", ""), status=o.get("status", ""))
    else:
        row.update(action="HOLD" if pos else "WAIT")
    row["note"] = "dry run" if dry else ""
    print(json.dumps(row))
    if not dry:
        log(row)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("signal")
    sy = sub.add_parser("sync"); sy.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.cmd == "status":
        cmd_status()
    elif a.cmd == "signal":
        print(json.dumps(live_signal()))
    else:
        cmd_sync(a.dry_run)


if __name__ == "__main__":
    main()
