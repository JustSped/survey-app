#!/usr/bin/env python3
"""$50 cash account: fractional QQQ shares, no leverage (research/PLAN.md, Addendum 2).

Frozen rules (chosen by the pre-registered selection rule): RSI(2) on QQQ, long only.
  buy at the close when close > 200-day average and RSI(2) < 10; sell at the close when RSI(2) > 70.

  python cash50.py backtest          # rebuild reports/cash50.html from history
  python cash50.py paper init        # start a $50 paper account from today's close (refuses to overwrite)
  python cash50.py paper step        # replay completed daily bars since go-live, update ledger + page
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "research"))
from long_history import load  # noqa: E402
from quantlab.cash import CashRules, run, buy_hold, metrics  # noqa: E402
from quantlab.data import _fetch_yahoo  # noqa: E402

ET = ZoneInfo("America/New_York")
SYM = "QQQ"
RULES = dict(overnight=False, rsi2=True, cost_side=0.0002, start_cash=50.0)   # frozen; 2 bp per side
ACCT = ROOT / "paper" / "cash50"
PAGE = ROOT / "reports" / "cash50.html"


def daily(refresh=True, now=None):
    """Daily QQQ bars, completed days only. Settled history in the cache never changes."""
    df = load(SYM)
    if refresh:
        fresh = _fetch_yahoo(SYM, "1d", "1mo")
        fresh.index = fresh.index.tz_localize(None).normalize()
        settled = df[df.index < df.index.max() - pd.Timedelta(days=5)]
        df = pd.concat([settled, fresh[["open", "high", "low", "close", "volume"]]])
        df = df[~df.index.duplicated(keep="first")].sort_index()
        df.to_csv(ROOT / "data" / f"{SYM}_1d.csv")
    now = now or datetime.now(ET)
    today = pd.Timestamp(now.date())
    if now.hour * 60 + now.minute < 16 * 60 + 15:      # today's bar is still forming
        df = df[df.index < today]
    return df


def series(e: pd.Series, step=1):
    e = e.iloc[::step] if step > 1 else e
    return [[str(i.date()), round(float(v), 2)] for i, v in e.items()]


def build_page(df, paper=None):
    t, e, _ = run(df, CashRules(**RULES), "2005-01-01")
    bh = buy_hold(df, "2005-01-01", None, RULES["cost_side"])
    m, mb = metrics(e, t), metrics(bh)
    data = {
        "rules": "RSI(2) on QQQ, long only: buy at the close when QQQ is above its 200-day average and RSI(2) < 10; "
                 "sell at the close when RSI(2) > 70. Fractional shares, no leverage, 2 bp cost per side.",
        "bt": {"strategy": series(e, 5), "buyhold": series(bh, 5), "m": m, "mb": mb},
        "paper": paper,
        "updated": datetime.now(ET).strftime("%Y-%m-%d %H:%M ET"),
    }
    html = (ROOT / "web" / "cash50.html").read_text().replace("/*__DATA__*/null", json.dumps(data))
    PAGE.parent.mkdir(exist_ok=True)
    PAGE.write_text(html)
    return m, mb


def paper_block(df, state):
    t, e, pos = run(df, CashRules(**RULES), state["go_live"])
    eq = float(e.iloc[-1]) if len(e) else RULES["start_cash"]
    trades = [] if t.empty else [
        {k: (str(v.date()) if isinstance(v, pd.Timestamp) else (round(v, 4) if isinstance(v, float) else v))
         for k, v in r.items()} for r in t.to_dict("records")]
    return {"go_live": state["go_live"], "start": RULES["start_cash"], "equity": round(eq, 2),
            "pnl": round(eq - RULES["start_cash"], 2), "trades": trades, "open": pos,
            "curve": series(e) if len(e) else [], "last_bar": str(df.index[-1].date()),
            "last_close": round(float(df.close.iat[-1]), 2)}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backtest"); b.add_argument("--no-refresh", action="store_true")
    p = sub.add_parser("paper"); p.add_argument("action", choices=["init", "step"])
    p.add_argument("--no-refresh", action="store_true")
    a = ap.parse_args()
    df = daily(refresh=not a.no_refresh)
    if a.cmd == "backtest":
        m, mb = build_page(df, None)
        print(json.dumps({"strategy": m, "buy&hold": mb}, indent=1))
        return
    ACCT.mkdir(parents=True, exist_ok=True)
    sf = ACCT / "state.json"
    if a.action == "init":
        if sf.exists():
            sys.exit(f"{sf} exists; refusing to overwrite the paper record")
        today = datetime.now(ET).date()
        sf.write_text(json.dumps({"go_live": str(today), "rules": RULES, "symbol": SYM,
                                  "created": datetime.now(ET).isoformat(timespec="seconds")}, indent=1))
        print(f"$50 paper account live from the close of {today}")
    state = json.loads(sf.read_text())
    blk = paper_block(df, state)
    pd.DataFrame(blk["trades"]).to_csv(ACCT / "trades.csv", index=False)
    pd.DataFrame(blk["curve"], columns=["date", "equity"]).to_csv(ACCT / "equity_log.csv", index=False)
    build_page(df, blk)
    pos = blk["open"]
    print(f"cash50 {blk['last_bar']}: equity ${blk['equity']:.2f} ({blk['pnl']:+.2f}) · trades {len(blk['trades'])} · "
          + (f"holding {pos['shares']:.5f} QQQ since {pos['entry_time']} (${pos['value']:.2f})" if pos else "in cash"))


if __name__ == "__main__":
    main()
