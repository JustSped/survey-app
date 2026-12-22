#!/usr/bin/env python3
"""Addendum 5: ICT, order-flow and quant-intro ideas from three YouTube lessons (RESEARCH ONLY)."""
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from clip_ideas_test import simulate  # noqa: E402
from long_history import load  # noqa: E402
from quantlab import data  # noqa: E402
from quantlab.cash import metrics  # noqa: E402
from quantlab.engine import run_sleeve  # noqa: E402
from quantlab.instruments import INSTRUMENTS  # noqa: E402
from quantlab.strategies import Sleeve, atr, rsi  # noqa: E402

COST, START, END, N_RANDOM, HOLD, RISK = 0.0002, 50.0, "2026-12-16", 1000, 20, 3000.0
DEV, CHECK, ALL = ("2005-01-01", "2019-12-31"), ("2020-01-01", END), ("2005-01-01", END)


# ---------- patterns: (entry, stop price, target price or nan -> 2x stop), long side ----------
def sweep(df):
    h, l, c = df.high, df.low, df.close
    s = l.rolling(20).min().shift(3)
    top = h.rolling(20).max().shift(3)
    low3 = l.rolling(3).min()
    first = (l < s) | (c.shift(1) <= s)
    e = (low3 < s) & (c > s) & first & (top > c)
    return e.to_numpy(), low3.to_numpy(), top.to_numpy()


def gap_retest(df, block):
    h, l, c, a = (x.to_numpy(float) for x in (df.high, df.low, df.close, atr(df)))
    n = len(c)
    e, stop = np.zeros(n, bool), np.full(n, np.nan)
    for k in range(22, n):
        if not (l[k] - h[k - 2] >= 0.25 * a[k] and l[k] > h[k - 2] and c[k] > h[k - 21:k - 1].max()):
            continue
        level = h[k - 2] if block else l[k]
        floor = l[k - 2] if block else h[k - 2]
        for j in range(k + 1, min(k + 21, n)):
            if l[j] <= level:
                if c[j] > level:
                    st = min(floor, l[j])
                    stop[j] = min(st, stop[j]) if e[j] else st
                    e[j] = True
                break
    return e, stop, np.full(n, np.nan)


PATTERNS = {"SWEEP": sweep, "FVG": lambda d: gap_retest(d, False), "OB": lambda d: gap_retest(d, True)}


def mirror(df):
    return pd.DataFrame({"open": -df.open, "high": -df.low, "low": -df.high, "close": -df.close,
                         "volume": df.volume}, index=df.index)


def distances(df, pat, side):
    """Entries plus stop and target distances from the signal close, for one side."""
    d = df if side > 0 else mirror(df)
    e, stop, tgt = pat(d)
    c, a = d.close.to_numpy(float), atr(df).to_numpy()
    sd = np.maximum(c - stop, 0.5 * a)
    td = np.where(np.isfinite(tgt), tgt - c, 2 * sd)
    return e & np.isfinite(sd) & (td > 0), sd, td


def value_area(bars, step):
    lo, hi = np.floor(bars.low.min() / step), np.ceil(bars.high.max() / step)
    hist = np.zeros(int(hi - lo) + 1)
    for b in bars.itertuples():
        i, j = int(b.low // step - lo), int(b.high // step - lo)
        hist[i:j + 1] += b.volume / (j - i + 1)
    if hist.sum() <= 0:
        return np.nan, np.nan
    i = j = int(hist.argmax())
    got, need = hist[i], 0.68 * hist.sum()
    while got < need:
        dn, up = hist[i - 1] if i else -1.0, hist[j + 1] if j + 1 < len(hist) else -1.0
        if up >= dn:
            j += 1
            got += up
        else:
            i -= 1
            got += dn
    return (lo + i) * step, (lo + j + 1) * step


def value(df, inst):
    n = len(df)
    le, se, sd, td = np.zeros(n, bool), np.zeros(n, bool), np.full(n, np.nan), np.full(n, np.nan)
    a, hrs = atr(df).to_numpy(), df.index.hour
    pos = np.arange(n)[(hrs >= inst.open_hour) & (hrs <= inst.flat_hour)]
    prev = None
    for _, idx in pd.Series(pos).groupby(df.index[pos].date):
        idx = idx.to_numpy()
        day = df.iloc[idx]
        if prev is not None and np.isfinite(prev[0]):
            val, vah = prev
            lo, hi, pc = np.inf, -np.inf, None
            for i, b in zip(idx, day.itertuples()):
                lo, hi = min(lo, b.low), max(hi, b.high)
                ok = hrs[i] <= inst.flat_hour - 2 and val < b.close < vah
                if ok and lo < val and (b.low < val or pc <= val):
                    le[i], sd[i], td[i] = True, max(b.close - lo, 0.5 * a[i]), vah - b.close
                elif ok and hi > vah and (b.high > vah or pc >= vah):
                    se[i], sd[i], td[i] = True, max(hi - b.close, 0.5 * a[i]), b.close - val
                pc = b.close
        prev = value_area(day, 5.0 if inst.key == "NQ" else 1.0)
    return le, se, sd, td


# ---------- (a) daily QQQ, long only ----------
def exit_of(o, h, l, c, i, sd, td, last):
    """Enter at close i; return (exit bar, net return)."""
    stop, tgt = c[i] - sd, c[i] + td
    j_end = min(i + HOLD, last)
    for j in range(i + 1, j_end + 1):
        if o[j] <= stop:
            px = o[j]
        elif l[j] <= stop:
            px = stop
        elif h[j] >= tgt:
            px = max(o[j], tgt)
        elif j == j_end:
            px = c[j]
        else:
            continue
        return j, px / c[i] * (1 - COST) ** 2 - 1
    return None


def daily(df, e, sd, td, lo, hi):
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    cash, i, trades, eq = START, lo, [], np.empty(hi - lo)
    while i < hi:
        x = exit_of(o, h, l, c, i, sd[i], td[i], hi - 1) if e[i] else None
        eq[i - lo] = cash
        if x is None:
            i += 1
            continue
        j, r = x
        eq[i - lo:j - lo] = cash * (1 - COST) * c[i:j] / c[i]
        cash *= 1 + r
        eq[j - lo] = cash
        trades.append((i, j, r))
        i = j if j > i else i + 1
        if i == j and not e[j]:
            i += 1
    return trades, eq


def summarize(q, trades, eq, lo, hi):
    m = metrics(pd.Series(eq, q.index[lo:hi]))
    r = np.array([t[2] for t in trades])
    return {"trades": len(r), "mean_pct": 100 * r.mean() if len(r) else 0.0, "win_pct": 100 * (r > 0).mean() if len(r) else 0.0,
            **{k: m[k] for k in ("final", "cagr_pct", "max_dd_pct")}}


def ar1(q):
    r = np.log(q.close).diff()
    x, y = r.shift(1), r
    ok = x.notna() & y.notna()
    n = ok.cumsum()
    xx, yy = x.where(ok, 0), y.where(ok, 0)
    sx, sy, sxy, sxx = xx.cumsum(), yy.cumsum(), (xx * yy).cumsum(), (xx * xx).cumsum()
    w = (n * sxy - sx * sy) / (n * sxx - sx ** 2)
    pred = (sy - w * sx) / n + w * r
    return ((n >= 250) & (pred > 2 * COST)).to_numpy(), w


# ---------- (b) hourly futures ----------
def hourly_sleeve(df, inst, name):
    n = len(df)
    if name == "VALUE":
        le, se, sd, td = value(df, inst)
        flat, one = inst.flat_hour, True
    else:
        le, sl, tl = distances(df, PATTERNS[name], 1)
        se, ss, ts = distances(df, PATTERNS[name], -1)
        both = le & se
        liquid = ~np.isin(df.index.hour, [16, 17, 18, 19, 20])
        le, se = le & liquid & ~both, se & liquid & ~both
        sd, td = np.where(le, sl, ss), np.where(le, tl, ts)
        flat, one = None, False
    none = np.zeros(n, bool)
    return Sleeve(name, name, inst, le, se, sd, td, none, none, max_bars=HOLD, flat_hour=flat, one_per_day=one)


def _placebo(args):
    name, seed0, n = args
    out = []
    for s in range(seed0, seed0 + n):
        rs = []
        for key, sl, df in JOBS[name]:
            rng = np.random.default_rng([s, len(key), ord(key[0])])
            rs += [t.r for t in run_sleeve(sl, df, RISK, side_rng=rng)[0]]
        out.append(float(np.mean(rs)))
    return out


JOBS = {}


def main():
    out = {"daily": {}, "hourly": {}}
    q = load("QQQ").loc[:END]
    c = q.close
    px = c.to_numpy(float)
    o, h, l = (q[k].to_numpy(float) for k in ("open", "high", "low"))

    def span(p):
        return int(q.index.searchsorted(pd.Timestamp(p[0]))), int(q.index.searchsorted(pd.Timestamp(p[1]), side="right"))

    r2 = rsi(c, 2)
    base_in, base_out = ((c > c.rolling(200).mean()) & (r2 < 10)).to_numpy(), (r2 > 70).to_numpy()
    sig = {k: distances(q, f, 1) for k, f in PATTERNS.items()}
    hold, w = ar1(q)
    # no look-ahead: signals on truncated history must equal the full-history ones
    for cut in (1500, 3000, 4500):
        t = q.iloc[:cut]
        for k, f in PATTERNS.items():
            e, sd, td = distances(t, f, 1)
            assert (e == sig[k][0][:cut]).all() and np.allclose(sd[e], sig[k][1][:cut][e])
        assert (ar1(t)[0] == hold[:cut]).all()

    for pname, p in (("dev", DEV), ("check", CHECK), ("all", ALL)):
        lo, hi = span(p)
        tr, eq = simulate(px, base_in, base_out, lo, hi)
        out["daily"][f"R (live rule)|{pname}"] = summarize(q, tr, eq, lo, hi)
        if pname == "all":
            r = np.array([t[2] for t in tr])
            rng = np.random.default_rng(1)
            bs = rng.choice(r, (10000, len(r))).mean(axis=1)
            d = np.diff(eq) / eq[:-1]
            out["R_yardsticks"] = {"ev_pct": 100 * r.mean(), "win_pct": 100 * (r > 0).mean(),
                                   "avg_win_pct": 100 * r[r > 0].mean(), "avg_loss_pct": 100 * r[r <= 0].mean(),
                                   "worst_trade_pct": 100 * r.min(), "ev_ci95_pct": [100 * x for x in np.percentile(bs, [2.5, 97.5])],
                                   "sharpe": float(d.mean() / d.std() * np.sqrt(252))}
        for k, (e, sd, td) in sig.items():
            tr, eq = daily(q, e, sd, td, lo, hi)
            m = out["daily"][f"{k}|{pname}"] = summarize(q, tr, eq, lo, hi)
            if pname == "dev" and tr:
                rng = np.random.default_rng(7)
                sp, tp = (np.array([x[i] / px[i] for i, _, _ in tr]) for x in (sd, td))
                means = []
                for _ in range(N_RANDOM):
                    days = rng.integers(lo, hi - HOLD - 1, len(tr))
                    means.append(100 * np.mean([exit_of(o, h, l, px, i, a * px[i], b * px[i], hi - 1)[1]
                                                for i, a, b in zip(days, sp, tp)]))
                m["beats_random_pct"] = 100 * float(np.mean(np.array(means) < m["mean_pct"]))
                m["random_mean_pct"] = float(np.mean(means))
        tr, eq = simulate(px, hold, ~hold, lo, hi)
        m = out["daily"][f"AR1|{pname}"] = summarize(q, tr, eq, lo, hi)
        m["days_held"], m["weight_end"] = int(hold[lo:hi].sum()), float(w.iloc[hi - 1])
        if pname == "dev":
            rng = np.random.default_rng(7)
            nxt = 100 * (px[lo + 1:hi] / px[lo:hi - 1] - 1)
            held = hold[lo:hi - 1]
            means = [rng.choice(nxt, held.sum(), replace=False).mean() for _ in range(N_RANDOM)] if held.any() else [0]
            m["mean_day_pct"], m["random_mean_pct"] = float(nxt[held].mean()) if held.any() else 0.0, float(np.mean(means))
            m["beats_random_pct"] = 100 * float(np.mean(np.array(means) < m["mean_day_pct"]))
    b = out["daily"]["R (live rule)|dev"]
    for k in [*PATTERNS, "AR1"]:
        d = out["daily"][f"{k}|dev"]
        d["passes"] = bool(d["trades"] >= 40 and d["cagr_pct"] > b["cagr_pct"] and d["max_dd_pct"] > b["max_dd_pct"]
                           and d.get("beats_random_pct", 0) >= 99 and out["daily"][f"{k}|check"]["final"] > START)

    frames = {}
    for key, inst in INSTRUMENTS.items():
        f = data.completed_bars(data.load(key, inst.yahoo, refresh=False))
        frames[key] = f[f.index < pd.Timestamp("2026-12-17", tz=f.index.tz)]
    t0 = max(f.index[0] for f in frames.values()) + pd.Timedelta(days=10)
    t1 = min(f.index[-1] for f in frames.values())
    mid = t0 + (t1 - t0) / 2
    out["hourly_span"] = [str(t0), str(mid), str(t1)]
    names = [*PATTERNS, "VALUE"]
    for name in names:
        JOBS[name] = [(k, hourly_sleeve(f, INSTRUMENTS[k], name), f) for k, f in frames.items()]
        for k, sl, f in JOBS[name]:   # look-ahead check
            t = hourly_sleeve(f.iloc[:9000], INSTRUMENTS[k], name)
            assert (t.long_entry == sl.long_entry[:9000]).all() and (t.short_entry == sl.short_entry[:9000]).all()
    with Pool() as pool:
        chunk = 25
        tasks = [(n, s, chunk) for n in names for s in range(0, N_RANDOM, chunk)]
        res = pool.map(_placebo, tasks, chunksize=1)
    for name in names:
        rows = [(k, pd.Timestamp(t.entry_time), t.r) for k, sl, f in JOBS[name] for t in run_sleeve(sl, f, RISK)[0]]
        r = np.array([x[2] for x in rows])
        first = np.array([x[1] < mid for x in rows])
        pl = np.concatenate([x for t, x in zip(tasks, res) if t[0] == name])
        m = {"trades": len(r), "mean_R": r.mean(), "total_R": r.sum(), "win_pct": 100 * (r > 0).mean(),
             "h1_n": int(first.sum()), "h1_mean_R": r[first].mean(), "h2_n": int((~first).sum()), "h2_mean_R": r[~first].mean(),
             "NQ_mean_R": np.mean([x[2] for x in rows if x[0] == "NQ"]), "GC_mean_R": np.mean([x[2] for x in rows if x[0] == "GC"]),
             "coinflip_mean_R": pl.mean(), "beats_coinflip_pct": 100 * float((pl < r.mean()).mean())}
        m["passes"] = bool(min(m["h1_n"], m["h2_n"]) >= 40 and m["h1_mean_R"] > 0 and m["h2_mean_R"] > 0
                           and m["beats_coinflip_pct"] >= 99)
        out["hourly"][name] = {k: v if isinstance(v, (bool, int)) else float(v) for k, v in m.items()}
    (ROOT / "research" / "lessons.json").write_text(json.dumps(out, indent=1))
    for part in ("daily", "hourly"):
        for k, m in out[part].items():
            print(f"{k:20s}", " ".join(f"{a}={v:.3f}" if isinstance(v, float) else f"{a}={v}" for a, v in m.items()))
    print(out["R_yardsticks"], out["hourly_span"])


if __name__ == "__main__":
    main()
