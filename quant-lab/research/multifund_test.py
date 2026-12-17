#!/usr/bin/env python3
"""Addendum 3: the $50 RSI(2) rule on 13 funds with 4 slots (RESEARCH ONLY, not paper-traded)."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from long_history import load  # noqa: E402
from quantlab.cash import CashRules, run, metrics  # noqa: E402
from quantlab.strategies import rsi  # noqa: E402

UNIVERSE = ["SPY", "QQQ", "IWM", "DIA", "XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
SLOTS, COST, START = 4, 0.0002, 50.0
PERIODS = {"dev 2005-2019": ("2005-01-01", "2019-12-31"), "check 2020-2026": ("2020-01-01", None),
           "all 2005-2026": ("2005-01-01", None)}


def panel():
    frames = {s: load(s) for s in UNIVERSE}
    close = pd.DataFrame({s: f.close for s, f in frames.items()}).sort_index()
    up = close > close.rolling(200, min_periods=200).mean()
    r2 = close.apply(lambda c: rsi(c.dropna(), 2)).reindex(close.index)
    return close, up, r2


def run_multi(close, up, r2, start, end):
    idx = close.loc[start:end].index
    cash, held, trades, eq = START, {}, [], []
    for t in idx:
        px = close.loc[t]
        for s in list(held):                                   # exits first
            if pd.notna(px[s]) and r2.at[t, s] > 70:
                sh, et, ep, spent = held.pop(s)
                proceeds = sh * px[s] * (1 - COST)
                cash += proceeds
                trades.append({"sym": s, "entry_time": et, "exit_time": t, "pnl": proceeds - spent})
        equity = cash + sum(h[0] * px[s] for s, h in held.items() if pd.notna(px[s]))
        free = SLOTS - len(held)
        if free > 0:
            cand = [s for s in UNIVERSE if s not in held and pd.notna(px[s]) and bool(up.at[t, s])
                    and r2.at[t, s] < 10]
            for s in sorted(cand, key=lambda s: r2.at[t, s])[:free]:
                spend = min(equity / SLOTS, cash)
                if spend < 1:
                    break
                held[s] = (spend * (1 - COST) / px[s], t, px[s], spend)
                cash -= spend
        eq.append(cash + sum(h[0] * px[s] for s, h in held.items() if pd.notna(px[s])))
    return pd.DataFrame(trades), pd.Series(eq, index=idx)


def main():
    close, up, r2 = panel()
    print("first date per fund:", {s: str(close[s].first_valid_index().date()) for s in UNIVERSE})
    qqq = load("QQQ")
    out = {}
    for name, (a, b) in PERIODS.items():
        t, e = run_multi(close, up, r2, a, b)
        out[f"{name}|13 funds x4"] = m = metrics(e, t)
        m["by_fund"] = t.groupby("sym").pnl.agg(["count", "sum"]).round(2).to_dict("index") if len(t) else {}
        tq, eq, _ = run(qqq, CashRules(overnight=False, rsi2=True, cost_side=COST), a, b)
        out[f"{name}|QQQ only"] = metrics(eq, tq)
    (ROOT / "research" / "multifund.json").write_text(json.dumps(out, indent=1, default=str))
    cols = ["final", "cagr_pct", "max_dd_pct", "worst_year_pct", "losing_years", "years", "sharpe",
            "trades_per_year", "win_pct", "invested_pct"]
    print(f"{'':34s} " + " ".join(f"{c[:9]:>9s}" for c in cols))
    for k, m in out.items():
        print(f"{k:34s} " + " ".join(f"{str(m.get(c, '')):>9s}" for c in cols))
    print("\nP/L by fund, all 2005-2026:", out["all 2005-2026|13 funds x4"]["by_fund"])


if __name__ == "__main__":
    main()
