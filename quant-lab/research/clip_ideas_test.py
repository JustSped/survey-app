#!/usr/bin/env python3
"""Addendum 4: do the ideas named in the clip improve the $50 RSI(2) rule? (RESEARCH ONLY)"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from long_history import load  # noqa: E402
from quantlab.cash import CashRules, metrics, run  # noqa: E402
from quantlab.strategies import rsi  # noqa: E402

COST, START, END, N_RANDOM = 0.0002, 50.0, "2026-12-16", 1000
DEV, CHECK, ALL = ("2005-01-01", "2019-12-31"), ("2020-01-01", END), ("2005-01-01", END)


def simulate(close, enter, leave, lo, hi):
    """Close-to-close, all in or all out. Returns [(entry i, exit i, return)] and the equity array."""
    cash, sh, ei, spent, trades = START, 0.0, None, 0.0, []
    eq = np.empty(hi - lo)
    for i in range(lo, hi):
        c = close[i]
        if ei is not None and leave[i]:
            cash = sh * c * (1 - COST)
            trades.append((ei, i, cash / spent - 1))
            sh, ei = 0.0, None
        if ei is None and enter[i]:
            spent, ei = cash, i
            sh, cash = cash * (1 - COST) / c, 0.0
        eq[i - lo] = cash + sh * c
    return trades, eq


def hurst(close, n=250, lags=range(2, 21)):
    lp = np.log(close)
    x = np.log(np.array(list(lags)))
    ys = np.column_stack([np.log(lp.diff(k).rolling(n).std().to_numpy()) for k in lags])
    xc = x - x.mean()
    return pd.Series((ys - ys.mean(axis=1, keepdims=True)) @ xc / (xc @ xc), index=close.index)


def fib_zone(df, n=60):
    out = np.zeros(len(df), bool)
    h, l, c = df.high.to_numpy(), df.low.to_numpy(), df.close.to_numpy()
    for i in range(n - 1, len(df)):
        a = i - n + 1
        j = a + int(np.argmax(h[a:i + 1]))
        top, bot = h[j], l[a:j + 1].min()
        if top > bot:
            out[i] = 0.618 <= (top - c[i]) / (top - bot) <= 0.786
    return out


def kalman(close, q_over_r=0.01):
    z = np.log(close.to_numpy())
    x, p = z[0], 1.0
    level, innov = np.empty(len(z)), np.empty(len(z))
    for i, obs in enumerate(z):
        p += q_over_r
        innov[i] = obs - x
        k = p / (p + 1.0)
        x += k * innov[i]
        p *= 1 - k
        level[i] = x
    return pd.Series(level, close.index), pd.Series(innov, close.index)


def main():
    q, s = load("QQQ").loc[:END], load("SPY").loc[:END]
    assert q.index.equals(s.index), "QQQ and SPY calendars differ"
    c = q.close
    up = (c > c.rolling(200).mean()).to_numpy()
    r2 = rsi(c, 2)
    base_in, base_out = up & (r2 < 10).to_numpy(), (r2 > 70).to_numpy()
    newlow = lambda d: (d.low < d.low.rolling(10).min().shift(1)).to_numpy()
    filters = {"SMT": newlow(q) ^ newlow(s), "HURST": (hurst(c) < 0.5).to_numpy(), "FIB": fib_zone(q)}
    z = (c - c.rolling(20).mean()) / c.rolling(20).std()
    level, innov = kalman(c)
    zi = innov / innov.rolling(60).std().shift(1)
    rules = {"R (live rule)": (base_in, base_out)}
    rules.update({k: (base_in & f, base_out) for k, f in filters.items()})
    rules["ZSCORE"] = (up & (z < -2).to_numpy(), (z > 0).to_numpy())
    rules["KALMAN"] = (up & (zi < -2).to_numpy(), (np.log(c) > level).to_numpy())
    px = c.to_numpy()

    def span(p):
        return int(q.index.searchsorted(pd.Timestamp(p[0]))), int(q.index.searchsorted(pd.Timestamp(p[1]), side="right"))

    # the generic loop must reproduce the live engine exactly
    _, ref, _ = run(q, CashRules(overnight=False, rsi2=True, cost_side=COST), *ALL)
    _, mine = simulate(px, base_in, base_out, *span(ALL))
    assert np.allclose(ref.to_numpy(), mine), "loop does not reproduce the live rule"

    out = {}
    for name, (en, ex) in rules.items():
        for pname, p in (("dev", DEV), ("check", CHECK), ("all", ALL)):
            lo, hi = span(p)
            tr, eq = simulate(px, en, ex, lo, hi)
            m = metrics(pd.Series(eq, q.index[lo:hi]))
            r = np.array([t[2] for t in tr])
            out[f"{name}|{pname}"] = {"trades": len(r), "mean_pct": 100 * r.mean() if len(r) else 0.0,
                                      "win_pct": 100 * (r > 0).mean() if len(r) else 0.0,
                                      **{k: m[k] for k in ("final", "cagr_pct", "max_dd_pct", "worst_year_pct")}}
    rng = np.random.default_rng(12345)
    lo, hi = span(DEV)
    elig = np.flatnonzero(base_in[lo:hi]) + lo
    for name, f in filters.items():
        share, means = f[elig].mean(), []
        for _ in range(N_RANDOM):
            tr, _ = simulate(px, base_in & (rng.random(len(px)) < share), base_out, lo, hi)
            means.append(100 * np.mean([t[2] for t in tr]) if tr else 0.0)
        d, k = out[f"{name}|dev"], out[f"{name}|check"]
        d["share_of_buy_days"] = float(share)
        d["beats_random_pct"] = 100 * float(np.mean(np.array(means) < d["mean_pct"]))
        d["passes"] = bool(d["trades"] >= 40 and d["max_dd_pct"] > out["R (live rule)|dev"]["max_dd_pct"]
                           and d["beats_random_pct"] >= 99 and k["mean_pct"] > out["R (live rule)|check"]["mean_pct"])
    for name in ("ZSCORE", "KALMAN"):
        d, b = out[f"{name}|dev"], out["R (live rule)|dev"]
        d["passes"] = bool(d["cagr_pct"] > b["cagr_pct"] and d["max_dd_pct"] > b["max_dd_pct"]
                           and out[f"{name}|check"]["final"] > START)
    (ROOT / "research" / "clip_ideas.json").write_text(json.dumps(out, indent=1))
    for k, m in out.items():
        print(f"{k:22s}", " ".join(f"{a}={v:.2f}" if isinstance(v, float) else f"{a}={v}" for a, v in m.items()))


if __name__ == "__main__":
    main()
