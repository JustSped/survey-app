#!/usr/bin/env python3
"""Long-history test of the signal families on daily QQQ and GLD (research/PLAN.md, Addendum 1)."""
import json, math, sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from quantlab.data import _fetch_yahoo  # noqa: E402
from quantlab.strategies import rsi  # noqa: E402

COST = {"QQQ": 0.0002, "GLD": 0.0003}        # per round trip
BLOCKS = [("2005", "2010"), ("2011", "2015"), ("2016", "2020"), ("2021", "2026")]


def load(sym):
    path = ROOT / "data" / f"{sym}_1d.csv"
    if path.exists():
        df = pd.read_csv(path, index_col=0, parse_dates=True)
    else:
        # range=max silently returns MONTHLY bars, so ask for explicit dates
        import quantlab.data as qd
        old = qd.YAHOO
        qd.YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={iv}&period1=1072915200&period2=1798761600&x={rng}"
        try:
            df = _fetch_yahoo(sym, "1d", "")
        finally:
            qd.YAHOO = old
        assert df.index.to_series().diff().dt.days.median() <= 3, "not daily data"
        df.index = df.index.tz_localize(None).normalize()
        df.to_csv(path)
    return df[df.index >= "2004-01-01"]


def vol_flag(df):
    """C5 analogue: 20-day realised vol above its trailing 250-day 75th percentile (known at close)."""
    v = np.log(df.close).diff().rolling(20).std()
    pct = v.rolling(250, min_periods=60).apply(lambda w: (w[:-1] < w[-1]).mean(), raw=True)
    return pct > 0.75


def trades_overnight(df, cost):
    up = df.close > df.close.rolling(200).mean()
    sig = up & (df.index.dayofweek < 4)
    r = df.open.shift(-1) / df.close - 1 - cost
    return pd.DataFrame({"ret": r[sig]}).dropna()


def position_returns(df, pos, cost):
    """pos[t] decided at close t, held over t+1 close-to-close. Cost when pos changes."""
    ret = df.close.pct_change().shift(-1)
    pnl = pos * ret - cost / 2 * pos.diff().abs().fillna(pos.abs())
    # group consecutive same-sign holdings into trades
    tid = (pos != pos.shift()).cumsum()
    t = pd.DataFrame({"pnl": pnl, "pos": pos, "tid": tid})
    t = t[t.pos != 0].dropna()
    g = t.groupby("tid").agg(ret=("pnl", "sum"), start=("pnl", lambda x: x.index[0]))
    return g.set_index("start")


def pos_donchian(df):
    hh50, ll50 = df.high.rolling(50).max().shift(), df.low.rolling(50).min().shift()
    hh20, ll20 = df.high.rolling(20).max().shift(), df.low.rolling(20).min().shift()
    pos, p = [], 0
    for c, a, b, x, y in zip(df.close, hh50, ll50, hh20, ll20):
        if p == 0:
            p = 1 if c > a else (-1 if c < b else 0)
        elif p == 1 and c < y:
            p = -1 if c < b else 0
        elif p == -1 and c > x:
            p = 1 if c > a else 0
        pos.append(p)
    return pd.Series(pos, index=df.index, dtype=float)


def pos_rsi2(df):
    r = rsi(df.close, 2)
    up = df.close > df.close.rolling(200).mean()
    pos, p = [], 0
    for rv, u in zip(r, up):
        if p == 0:
            p = 1 if (u and rv < 10) else (-1 if (not u and rv > 90) else 0)
        elif p == 1 and rv > 70:
            p = 0
        elif p == -1 and rv < 30:
            p = 0
        pos.append(p)
    return pd.Series(pos, index=df.index, dtype=float)


def stats(t):
    x = t["ret"]
    n = len(x)
    if n < 3:
        return {"n": n}
    tt = x.mean() / (x.std(ddof=1) / math.sqrt(n))
    blocks = [float(x[(x.index >= a) & (x.index <= f"{b}-12-31")].sum()) for a, b in BLOCKS]
    return {"n": n, "mean_bp": x.mean() * 1e4, "t": tt, "total_pct": x.sum() * 100,
            "blocks_pct": [round(b * 100, 1) for b in blocks], "pos_blocks": sum(b > 0 for b in blocks)}


def main():
    out = {}
    for sym in ("QQQ", "GLD"):
        df = load(sym)
        c = COST[sym]
        hv = vol_flag(df)
        fams = {
            "overnight": trades_overnight(df, c),
            "donchian": position_returns(df, pos_donchian(df), c),
            "rsi2": position_returns(df, pos_rsi2(df), c),
        }
        for name, t in fams.items():
            t = t[t.index >= "2005-01-01"]
            s = stats(t)
            s["passes"] = bool(s.get("t", 0) > 2 and s.get("mean_bp", 0) > 0 and s.get("pos_blocks", 0) >= 3)
            # C5: drop trades that start on a high-vol day
            keep = ~hv.reindex(t.index).fillna(False).astype(bool)
            s5 = stats(t[keep])
            def sharpe_by_block(tt):
                return [tt[(tt.index >= a) & (tt.index <= f"{b}-12-31")]["ret"].sum() for a, b in BLOCKS]
            s["c5"] = s5
            s["c5_improves_blocks"] = int(sum(a > b for a, b in zip(sharpe_by_block(t[keep]), sharpe_by_block(t))))
            out[f"{sym} {name}"] = s
            print(f"{sym} {name:10s} n={s['n']:5d}  mean {s['mean_bp']:6.1f} bp  t={s['t']:5.2f}  "
                  f"blocks% {s['blocks_pct']}  pass={s['passes']}  | C5: mean {s5.get('mean_bp', 0):6.1f} bp t={s5.get('t', 0):5.2f} "
                  f"better in {s['c5_improves_blocks']}/4 blocks")
    (ROOT / "research" / "long_history.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
