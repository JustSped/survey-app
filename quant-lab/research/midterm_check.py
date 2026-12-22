#!/usr/bin/env python3
"""Addendum 9: is the year after a US midterm election really always up? (DESCRIPTION ONLY)"""
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from long_history import load  # noqa: E402
from regime_test import net, systems  # noqa: E402

CACHE, N = ROOT / "data" / "GSPC_1d.csv", 252


def sp500():
    if not CACHE.exists():
        url = "https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?interval=1d&period1=-631152000&period2=1797984000"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
            res = json.loads(r.read())["chart"]["result"][0]
        idx = (pd.Timestamp("1970-01-01") + pd.to_timedelta(res["timestamp"], unit="s") - pd.Timedelta(hours=5)).normalize()
        s = pd.Series(res["indicators"]["quote"][0]["close"], index=idx, name="close").dropna()
        s[~s.index.duplicated()].rename_axis("date").to_csv(CACHE)
    return pd.read_csv(CACHE, index_col=0, parse_dates=True).close


def election_day(y):
    d = pd.Timestamp(y, 11, 1)
    monday = d + pd.Timedelta(days=(0 - d.dayofweek) % 7)
    return monday + pd.Timedelta(days=1)


def main():
    c = sp500()
    x = c.to_numpy()
    print("S&P rows", len(c), c.index[0].date(), c.index[-1].date(), "largest gap", c.index.to_series().diff().max().days, "days")
    fwd = np.full(len(x), np.nan)
    fwd[:-N] = x[N:] / x[:-N] - 1
    dip = np.array([x[i:i + N + 1].min() / x[i] - 1 if i + N < len(x) else np.nan for i in range(len(x))])
    years = range(1950, 2023, 4)
    at = np.array([int(c.index.searchsorted(election_day(y), side="right")) for y in years])
    mid = np.zeros(len(x), bool)
    mid[at] = True
    rest = ~mid & ~np.isnan(fwd)
    out = {"cases": {str(c.index[i].date()): [round(100 * fwd[i], 1), round(100 * dip[i], 1)] for i in at}}
    for nm, m in (("after midterms", at), ("1950-1986", at[:10]), ("1990-2022", at[10:]), ("all other windows", np.flatnonzero(rest))):
        out[nm] = {"n": len(m), "positive_pct": 100 * float((fwd[m] > 0).mean()), "mean_pct": 100 * float(fwd[m].mean()),
                   "median_worst_dip_pct": 100 * float(np.median(dip[m])), "deepest_dip_pct": 100 * float(dip[m].min())}
    rng = np.random.default_rng(5)
    blocks = [np.arange(a, min(a + 4 * N, len(x) - N)) for a in at]
    draws = np.array([rng.choice(b, 20000) for b in blocks])
    out["chance_all_19_positive_pct"] = 100 * float((fwd[draws] > 0).all(axis=0).mean())
    i = int(c.index.searchsorted(election_day(2026), side="right"))
    out["2026_so_far"] = {"start": str(c.index[i].date()), "sessions": len(x) - 1 - i, "return_pct": 100 * (x[-1] / x[i] - 1), "dip_pct": 100 * (x[i:].min() / x[i] - 1)}
    q = load("QQQ").loc[:"2026-12-16"]
    ret = q.close.pct_change().fillna(0).to_numpy()
    r = net(systems(q)[0]["R"], ret)
    out["QQQ"] = {}
    for y in (2006, 2010, 2014, 2018, 2022):
        a = int(q.index.searchsorted(election_day(y), side="right"))
        p = np.cumprod(1 + ret[a + 1:a + 1 + N])
        out["QQQ"][y] = {"hold_pct": round(100 * (p[-1] - 1), 1), "hold_worst_dip_pct": round(100 * min(0, p.min() - 1), 1),
                         "live_rule_pct": round(100 * (np.prod(1 + r[a + 1:a + 1 + N]) - 1), 1)}
    (ROOT / "research" / "midterm.json").write_text(json.dumps(out, indent=1, default=lambda v: v.item()))
    for k, v in out.items():
        print(k, {a: round(b, 2) if isinstance(b, float) else b for a, b in v.items()} if isinstance(v, dict) else round(v, 3))


if __name__ == "__main__":
    main()
