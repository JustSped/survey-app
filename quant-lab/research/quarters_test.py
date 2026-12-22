#!/usr/bin/env python3
"""Addendum 6: quarterly theory, sequential SMT, a Hawkes filter, and a cost check on the live rule (RESEARCH ONLY)."""
import json
import math
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from clip_ideas_test import simulate  # noqa: E402
from lessons_test import ALL, CHECK, COST, DEV, END, HOLD, N_RANDOM, RISK, START, summarize  # noqa: E402
from long_history import load  # noqa: E402
from quantlab import data  # noqa: E402
from quantlab.engine import run_sleeve  # noqa: E402
from quantlab.instruments import INSTRUMENTS  # noqa: E402
from quantlab.strategies import Sleeve, atr, rsi  # noqa: E402


def quarter_ids(idx):
    """Trading day (starts 18:00 ET) and quarter 0-3 for each hourly bar."""
    wall = idx.tz_localize(None) + pd.Timedelta(hours=6)
    return wall.normalize(), np.asarray(wall.hour // 6)


def quarters(df):
    day, qn = quarter_ids(df.index)
    g = df.groupby([day, qn])
    t = pd.DataFrame({"high": g.high.max(), "low": g.low.min(), "bars": g.close.count()})
    t.index.names = ["day", "q"]
    return t


def spearman(a, b):
    r = float(pd.Series(a).rank().corr(pd.Series(b).rank()))
    n = len(a)
    z = r * math.sqrt(n - 1)
    return r, n, math.erfc(abs(z) / math.sqrt(2))


def clock(df):
    t = quarters(df)
    rng = (t.high - t.low).where(t.bars >= 5).unstack("q")
    norm = rng / rng.rolling(20, min_periods=15).median().shift(1)
    return norm[[0, 1]].dropna()


def qsmt(nq, es):
    both = nq.index.intersection(es.index)
    n, e = nq.loc[both], es.loc[both]
    day, qn = quarter_ids(both)
    key = pd.Series(day.astype("int64") * 10 + qn, index=both)
    kid = pd.factorize(key)[0]
    out = {}
    for side in (1, -1):
        def prep(d):
            ext = d.low if side > 0 else -d.high
            sofar = ext.groupby(kid).cummin()
            prev = pd.Series(ext.groupby(kid).min().shift(1).reindex(kid).to_numpy(), index=both)
            return sofar, prev
        ns, npv = prep(n)
        es_, epv = prep(e)
        close = side * n.close
        cond = ((ns < npv) ^ (es_ < epv)) & npv.notna() & epv.notna() & (close > npv)
        first = cond & (cond.groupby(kid).cumsum() == 1)
        out[side] = (first.reindex(nq.index, fill_value=False).to_numpy(), (close - ns).reindex(nq.index).to_numpy())
    a = atr(nq).to_numpy()
    liquid = ~np.isin(nq.index.hour, [16, 17, 18, 19, 20])
    le, se = out[1][0] & liquid, out[-1][0] & liquid
    le, se = le & ~se, se & ~le
    sd = np.maximum(np.where(le, out[1][1], out[-1][1]), 0.5 * a)
    none = np.zeros(len(nq), bool)
    return Sleeve("QSMT", "QSMT", INSTRUMENTS["NQ"], le, se, sd, 2 * sd, none, none, max_bars=HOLD)


JOB = []


def _placebo(args):
    s0, n = args
    sl, df = JOB
    return [float(np.mean([t.r for t in run_sleeve(sl, df, RISK, side_rng=np.random.default_rng(s))[0]])) for s in range(s0, s0 + n)]


def hawkes(close):
    r = close.pct_change()
    ev = (r.abs() > 2 * r.rolling(60).std().shift(1)).to_numpy()
    x, d = np.zeros(len(ev)), 0.5 ** (1 / 5)
    for i in range(len(ev)):
        x[i] = (x[i - 1] * d if i else 0.0) + ev[i]
    return ev, x


def main():
    out = {}
    frames = {}
    for k, y in (("NQ", "NQ=F"), ("GC", "GC=F"), ("ES", "ES=F")):
        f = data.completed_bars(data.load(k, y, refresh=(k == "ES")))
        frames[k] = f[f.index < pd.Timestamp("2026-12-17", tz=f.index.tz)]
        print(k, len(frames[k]), frames[k].index[0], frames[k].index[-1])
    start = max(f.index[0] for f in frames.values()) + pd.Timedelta(days=10)
    end = min(f.index[-1] for f in frames.values())
    mid = start + (end - start) / 2

    parts = {k: clock(frames[k]) for k in ("NQ", "GC", "ES")}
    m0 = mid.tz_localize(None)
    res = {}
    for k, t in parts.items():
        for nm, s in (("full", t), ("h1", t[t.index < m0]), ("h2", t[t.index >= m0])):
            r, n, p = spearman(s[0], s[1])
            res[f"{k}|{nm}"] = {"rank_corr": r, "days": n, "p": p}
        hi = t[0] > t[0].quantile(2 / 3)
        lo = t[0] < t[0].quantile(1 / 3)
        res[f"{k}|full"].update(q2_after_big_q1=float(t[1][hi].median()), q2_after_small_q1=float(t[1][lo].median()))
    r, n, p = spearman(*(np.concatenate([parts[k][i].rank(pct=True) for k in ("NQ", "GC")]) for i in (0, 1)))
    res["pooled NQ+GC"] = {"rank_corr": r, "days": n, "p": p}
    res["supported"] = bool(p < 0.01 and r < 0 and all(res[f"{k}|{h}"]["rank_corr"] < 0 for k in ("NQ", "GC") for h in ("h1", "h2")))
    out["CLOCK"] = res

    nq, es = frames["NQ"], frames["ES"]
    sl = qsmt(nq, es)
    cut = nq.index[9000]
    t = qsmt(nq[nq.index < cut], es[es.index < cut])
    assert (t.long_entry == sl.long_entry[:9000]).all() and (t.short_entry == sl.short_entry[:9000]).all(), "look-ahead"
    JOB[:] = [sl, nq]
    with Pool() as pool:
        pl = np.concatenate(pool.map(_placebo, [(s, 25) for s in range(0, N_RANDOM, 25)], chunksize=1))
    tr = run_sleeve(sl, nq, RISK)[0]
    r = np.array([x.r for x in tr])
    h1 = np.array([pd.Timestamp(x.entry_time) < mid for x in tr])
    m = {"trades": len(r), "mean_R": float(r.mean()), "total_R": float(r.sum()), "win_pct": float(100 * (r > 0).mean()),
         "h1_n": int(h1.sum()), "h1_mean_R": float(r[h1].mean()), "h2_n": int((~h1).sum()), "h2_mean_R": float(r[~h1].mean()),
         "long_mean_R": float(np.mean([x.r for x in tr if x.side > 0])), "short_mean_R": float(np.mean([x.r for x in tr if x.side < 0])),
         "coinflip_mean_R": float(pl.mean()), "beats_coinflip_pct": float(100 * (pl < r.mean()).mean())}
    m["passes"] = bool(min(m["h1_n"], m["h2_n"]) >= 40 and m["h1_mean_R"] > 0 and m["h2_mean_R"] > 0 and m["beats_coinflip_pct"] >= 99)
    out["QSMT"] = m

    q = load("QQQ").loc[:END]
    c, px = q.close, q.close.to_numpy(float)
    r2 = rsi(c, 2)
    base_in, base_out = ((c > c.rolling(200).mean()) & (r2 < 10)).to_numpy(), (r2 > 70).to_numpy()
    ev, x = hawkes(c)
    calm = x < 0.5

    def span(p):
        return int(q.index.searchsorted(pd.Timestamp(p[0]))), int(q.index.searchsorted(pd.Timestamp(p[1]), side="right"))

    H = out["HAWKES"] = {}
    for pn, p_ in (("dev", DEV), ("check", CHECK), ("all", ALL)):
        lo, hi = span(p_)
        for nm, en in (("R", base_in), ("HAWKES", base_in & calm)):
            H[f"{nm}|{pn}"] = summarize(q, *simulate(px, en, base_out, lo, hi), lo, hi)
    lo, hi = span(DEV)
    share = calm[lo:hi][base_in[lo:hi]].mean()
    rng = np.random.default_rng(12345)
    means = [100 * np.mean([t[2] for t in simulate(px, base_in & (rng.random(len(px)) < share), base_out, lo, hi)[0]] or [0]) for _ in range(N_RANDOM)]
    d = H["HAWKES|dev"]
    d["share_of_buy_days"], d["beats_random_pct"] = float(share), float(100 * np.mean(np.array(means) < d["mean_pct"]))
    d["passes"] = bool(d["trades"] >= 40 and d["max_dd_pct"] > H["R|dev"]["max_dd_pct"] and d["beats_random_pct"] >= 99
                       and H["HAWKES|check"]["mean_pct"] > H["R|check"]["mean_pct"])
    lo, hi = span(ALL)
    nxt = np.array([ev[i + 1:i + 6].any() for i in range(lo, hi - 5)])
    e = ev[lo:hi - 5]
    H["clustering"] = {"events": int(e.sum()), "chance_after_event_pct": float(100 * nxt[e].mean()), "usual_chance_pct": float(100 * nxt.mean())}

    gross = []
    out["COSTS"] = {}
    g = globals()["simulate"].__globals__
    for bp in (0, 2, 5, 10, 20, 40):
        g["COST"] = bp / 1e4
        tr, eq = simulate(px, base_in, base_out, lo, hi)
        g["COST"] = COST
        out["COSTS"][f"{bp}bp"] = summarize(q, tr, eq, lo, hi)
        if bp == 0:
            gross = np.array([t[2] for t in tr])
    # per-side cost at which the compounded result is exactly zero
    out["COSTS"]["break_even_bp_per_side"] = float(1e4 * (1 - math.exp(-np.log1p(gross).mean() / 2)))
    assert START == 50.0
    (ROOT / "research" / "quarters.json").write_text(json.dumps(out, indent=1))
    for sec, v in out.items():
        print(f"\n{sec}")
        for k, m in v.items():
            print(f"  {k:24s}", {a: round(b, 4) if isinstance(b, float) else b for a, b in m.items()} if isinstance(m, dict) else m)


if __name__ == "__main__":
    main()
