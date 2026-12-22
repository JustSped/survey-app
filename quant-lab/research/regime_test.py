#!/usr/bin/env python3
"""Addendum 7: the video's regime-switching bot against our live rule, plus the kill-switch choice (RESEARCH ONLY)."""
import json
import sys
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from clip_ideas_test import simulate  # noqa: E402
from long_history import load  # noqa: E402
from quantlab.strategies import rsi  # noqa: E402

COST, END = 0.0002, "2026-12-16"
DEV, CHECK, ALL = ("2005-01-01", "2019-12-31"), ("2020-01-01", END), ("2005-01-01", END)


def latch(enter, leave):
    """1 after an enter bar until a leave bar (decided at that bar's close)."""
    out, on = np.zeros(len(enter), bool), False
    for i in range(len(enter)):
        if on and leave[i]:
            on = False
        if not on and enter[i]:
            on = True
        out[i] = on
    return out


def r_position(c, r2, entry=10, exit_=70, trend=200):
    return latch(((c > c.rolling(trend).mean()) & (r2 < entry)).to_numpy(), (r2 > exit_).to_numpy())


def regimes(c):
    v = c.pct_change().rolling(20).std()
    high = v > v.shift(1).rolling(252).quantile(0.8)
    s50, s200 = c.rolling(50).mean(), c.rolling(200).mean()
    reg = pd.Series("RANGING", index=c.index)
    reg[~high & (c > s50) & (s50 > s200)] = "CALM"
    reg[high & (c >= s200)] = "VOLATILE"
    reg[high & (c < s200)] = "CRASH"
    return reg.to_numpy()


def systems(q):
    c, r2 = q.close, rsi(q.close, 2)
    reg, base = regimes(c), r_position(c, r2)
    brk = latch((c > q.high.rolling(20).max().shift(1)).to_numpy(), (c < q.low.rolling(10).min().shift(1)).to_numpy())
    pos = {"R": base, "HOLD": np.ones(len(c), bool)}
    pos["SWITCH"] = np.select([reg == "CALM", reg == "RANGING", reg == "VOLATILE"], [True, base, brk], False).astype(bool)
    pos["MIX"] = np.where(reg == "CALM", True, base).astype(bool)
    # self-tuning: monthly re-pick on the past 504 days only
    ret = c.pct_change().fillna(0).to_numpy()
    combos = [(10, 70, 200)] + [x for x in product((5, 10, 15, 20), (60, 70, 80), (100, 150, 200, 250)) if x != (10, 70, 200)]
    allp = np.array([r_position(c, r2, *x) for x in combos])
    lr = np.array([np.log1p(net(p, ret)) for p in allp]).cumsum(axis=1)
    month = c.index.to_period("M")
    pick, picks, tuned = 0, [], np.zeros(len(c), bool)
    for i in range(len(c)):
        if i >= 200 + 504 and month[i] != month[i - 1]:
            score = lr[:, i] - lr[:, i - 504]
            pick = int(np.argmax(score.round(12)))
            picks.append(combos[pick])
        tuned[i] = allp[pick, i]
    pos["SELFTUNE"] = tuned
    return pos, reg, picks


def net(pos, ret, f=1.0):
    """Daily net returns: yesterday's close sets today's position; cost on each change."""
    p = pos.astype(float)
    held = np.r_[0.0, p[:-1]]
    turn = np.abs(np.diff(np.r_[0.0, p]))
    return f * (held * ret - turn * COST)


def stats(r, idx):
    e = np.cumprod(1 + r)
    yrs = (idx[-1] - idx[0]).days / 365.25
    return {"cagr_pct": 100 * (e[-1] ** (1 / yrs) - 1), "max_dd_pct": 100 * float((e / np.maximum.accumulate(np.r_[1.0, e])[1:] - 1).min()),
            "sharpe": float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else 0.0, "final_50": 50 * float(e[-1])}


def main():
    q = load("QQQ").loc[:END]
    idx, ret = q.index, q.close.pct_change().fillna(0).to_numpy()
    pos, reg, picks = systems(q)
    for cut in (1500, 3000, 4500):      # no look-ahead
        t, treg, _ = systems(q.iloc[:cut])
        assert (treg == reg[:cut]).all() and all((t[k] == pos[k][:cut]).all() for k in pos)

    def span(p):
        return slice(int(idx.searchsorted(pd.Timestamp(p[0]))), int(idx.searchsorted(pd.Timestamp(p[1]), side="right")))

    dev, chk, al = span(DEV), span(CHECK), span(ALL)
    daily = {k: net(p, ret) for k, p in pos.items()}
    out = {"systems": {}, "folds": {}, "regimes": {}}
    base = {n: stats(daily["R"][s], idx[s]) for n, s in (("dev", dev), ("check", chk), ("all", al))}
    rng = np.random.default_rng(11)
    for k, r in daily.items():
        m = {n: stats(r[s], idx[s]) for n, s in (("dev", dev), ("check", chk), ("all", al))}
        m["invested_pct"] = 100 * float(pos[k][al].mean())
        m["switches_per_year"] = float(np.abs(np.diff(pos[k][al].astype(int))).sum() / 21.95)
        if k not in ("R", "HOLD"):
            lo, hi = 0.0, 1.0
            for _ in range(50):
                f = (lo + hi) / 2
                lo, hi = (f, hi) if stats(f * r[dev], idx[dev])["max_dd_pct"] > base["dev"]["max_dd_pct"] else (lo, f)
            m["f"] = lo
            m["dev_eq"], m["check_eq"] = stats(lo * r[dev], idx[dev]), stats(lo * r[chk], idx[chk])
            p, x = pos[k][dev][:-1], ret[dev][1:]
            sh = np.array([x[np.roll(p, s)].mean() for s in rng.integers(20, len(p) - 20, 1000)])
            m["beats_shift_pct"] = 100 * float((sh < x[p].mean()).mean())
            m["passes"] = bool(m["dev_eq"]["cagr_pct"] > base["dev"]["cagr_pct"] and m["check_eq"]["cagr_pct"] > base["check"]["cagr_pct"]
                               and m["check_eq"]["max_dd_pct"] >= base["check"]["max_dd_pct"] - 2 and m["beats_shift_pct"] >= 95)
        out["systems"][k] = m
    folds = np.array_split(np.arange(al.start, al.stop), 6)
    out["fold_dates"] = [f"{idx[f[0]].date()}..{idx[f[-1]].date()}" for f in folds]
    for k, r in daily.items():
        rows = [stats(r[f], idx[f]) for f in folds]
        hold = [stats(daily["HOLD"][f], idx[f]) for f in folds]
        out["folds"][k] = {"cagr_pct": [round(a["cagr_pct"], 1) for a in rows], "max_dd_pct": [round(a["max_dd_pct"], 1) for a in rows],
                           "beats_return": sum(a["cagr_pct"] > b["cagr_pct"] for a, b in zip(rows, hold)),
                           "beats_sharpe": sum(a["sharpe"] > b["sharpe"] for a, b in zip(rows, hold)),
                           "beats_drop": sum(a["max_dd_pct"] > b["max_dd_pct"] for a, b in zip(rows, hold))}
    fwd = np.r_[ret[1:], np.nan]
    for g in ("CALM", "RANGING", "VOLATILE", "CRASH"):
        x = fwd[al][reg[al] == g]
        x = x[~np.isnan(x)]
        out["regimes"][g] = {"days_pct": 100 * float((reg[al] == g).mean()), "next_day_mean_pct": 100 * float(x.mean()), "next_day_sd_pct": 100 * float(x.std())}
    out["regime_last"] = [str(idx[-1].date()), str(reg[-1])]
    out["selftune_picks"] = {"months": len(picks), "different_settings_used": len(set(picks)),
                             "changes": int(sum(a != b for a, b in zip(picks, picks[1:])))}

    # kill switch: value path at daily closes, and trade-by-trade resampling
    e = 50 * np.cumprod(1 + daily["R"][al])
    c = q.close
    r2 = rsi(c, 2)
    tr, _ = simulate(c.to_numpy(float), ((c > c.rolling(200).mean()) & (r2 < 10)).to_numpy(), (r2 > 70).to_numpy(), al.start, al.stop)
    px = c.to_numpy(float)
    # each trade as (return at exit, worst close on the way)
    pairs = np.array([(t[2], px[t[0]:t[1] + 1].min() / px[t[0]] - 1) for t in tr])
    n5 = round(len(tr) / 21.95 * 5)
    hit = {"ours_40": 0, "peak_15": 0}
    for _ in range(10000):
        v = peak = 50.0
        a = b = False
        for x, low in pairs[rng.integers(0, len(pairs), n5)]:
            w = v * (1 + low)
            a |= w < 40
            b |= w < 0.85 * peak
            v *= 1 + x
            peak = max(peak, v)
        hit["ours_40"] += a
        hit["peak_15"] += b
    out["kill"] = {"min_value_from_50": float(e.min()), "fired_40": bool((e < 40).any()),
                   "worst_from_peak_pct": 100 * float((e / np.maximum.accumulate(np.r_[50, e])[1:] - 1).min()),
                   "fired_peak_15": bool((e < 0.85 * np.maximum.accumulate(np.r_[50, e])[1:]).any()),
                   "trades_in_5y": n5, "false_stop_5y_pct": {k: v / 100 for k, v in hit.items()}}
    k = out["kill"]
    k["adopt_peak_15"] = bool(not k["fired_peak_15"] and k["false_stop_5y_pct"]["peak_15"] < 10)
    (ROOT / "research" / "regime.json").write_text(json.dumps(out, indent=1, default=lambda x: x.item()))

    def show(d):
        return {a: (round(b, 2) if isinstance(b, float) else show(b) if isinstance(b, dict) else b) for a, b in d.items()}
    for sec, v in out.items():
        print("\n" + sec)
        for a, b in (v.items() if isinstance(v, dict) else [("", v)]):
            print(f"  {a:10s}", show(b) if isinstance(b, dict) else b)


if __name__ == "__main__":
    main()
