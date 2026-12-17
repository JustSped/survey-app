"""Turns trades into the JSON the dashboard draws, and writes the HTML file."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from . import stats

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "web" / "dashboard.html"

# What the TikTok ("QUANTIS v3.3", @arc.light2) claims, for side-by-side context.
VIDEO_CLAIMS = {
    "net": 91129, "win_rate": 0.691, "profit_factor": 2.46, "max_dd": -2015,
    "trades_per_week": 7.1, "sharpe": 2.89, "green_months": "22/22", "kelly": 0.139,
    "t_stat": 7.8, "p": 0.576, "b": 0.97, "mu_r": 0.136,
}


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if not math.isfinite(f) else round(f, 6)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (pd.Timestamp,)):
        return o.isoformat()
    return o


def period_block(trades: pd.DataFrame, start, end) -> dict:
    t = trades[(trades["exit_time"] >= start) & (trades["exit_time"] <= end)] if len(trades) else trades
    daily = stats.daily_pnl(t, start, end)
    if daily.empty:
        return {"summary": {"n": 0}, "dates": [], "equity": [], "dd": [], "daily": [], "monthly": [], "yearly": []}
    eq = daily.cumsum()
    monthly = daily.groupby(daily.index.to_period("M")).sum()
    yearly = daily.groupby(daily.index.year).sum()
    by_inst = {}
    for sym in ("MNQ", "MGC"):
        d = stats.daily_pnl(t[t["symbol"] == sym], start, end)
        by_inst[sym] = d.cumsum().round(2).tolist()
    return {
        "summary": stats.summary(t, daily),
        "start": str(pd.Timestamp(start).date()), "end": str(pd.Timestamp(end).date()),
        "dates": [d.strftime("%Y-%m-%d") for d in daily.index],
        "equity": eq.round(2).tolist(), "dd": stats.drawdown(daily).round(2).tolist(),
        "daily": daily.round(2).tolist(),
        "by_inst": by_inst,
        "monthly": [{"m": str(k), "pnl": round(float(v), 2)} for k, v in monthly.items()],
        "yearly": [{"y": int(k), "pnl": round(float(v), 2)} for k, v in yearly.items()],
    }


def build_payload(trades, open_pos, sleeves, meta, paper=None) -> dict:
    start, end = pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"])
    split = pd.Timestamp(meta["split"])
    payload = {"meta": meta, "video": VIDEO_CLAIMS}
    payload["all"] = period_block(trades, start, end)
    payload["dev"] = period_block(trades, start, split)
    payload["holdout"] = period_block(trades, split, end)

    # per model table + correlation of model daily P&L
    models, cols = [], {}
    for sl in sleeves:
        t = trades[trades["model"] == sl.model_id]
        d = stats.daily_pnl(t, start, end) if len(t) else pd.Series(0.0, index=pd.bdate_range(start.tz_localize(None), end.tz_localize(None)))
        cols[sl.model_id] = d
        s = stats.summary(t, d) if len(t) else {"n": 0}
        models.append({"id": sl.model_id, "name": sl.name, "notes": sl.notes, "contract": sl.inst.contract,
                       "n": s.get("n", 0), "win_rate": s.get("win_rate"), "net": s.get("net", 0.0),
                       "pf": s.get("profit_factor"), "mu_r": s.get("mu_r"), "t": s.get("t_stat")})
    payload["models"] = models
    m = pd.DataFrame(cols).fillna(0)
    corr = m.corr().fillna(0)
    payload["corr"] = {"ids": list(corr.columns), "m": corr.round(3).to_numpy().tolist(),
                       "mean_off": float(corr.to_numpy()[~np.eye(len(corr), dtype=bool)].mean()) if len(corr) > 1 else 0}

    # diagnostics on the full period
    s = payload["all"]["summary"]
    daily = stats.daily_pnl(trades, start, end)
    if s.get("n", 0) > 1:
        pnl = trades["pnl"].to_numpy()
        per_year = s["trades_per_week"] * 52
        payload["mc"] = stats.monte_carlo(pnl, int(round(per_year)))
        payload["kelly"] = stats.kelly_surface(s["b"] if s["b"] == s["b"] and s["b"] > 0 else 1.0)
        dr = (daily[daily != 0] / meta["risk"])
        grid = np.linspace(min(-4, dr.min() - 0.5), max(6, dr.max() + 0.5), 120)
        hist, edges = np.histogram(dr, bins=np.arange(math.floor(grid[0]), math.ceil(grid[-1]) + 0.5, 0.5))
        payload["kde"] = {"x": grid.round(3).tolist(), "y": stats.kde(dr.to_numpy(), grid).round(5).tolist(),
                          "hist": hist.tolist(), "edges": edges.round(2).tolist(), "mu": float(dr.mean())}
        payload["acf"] = stats.acf(daily)
        payload["psr"] = {"vs0": stats.probabilistic_sharpe(daily, 0.0), "vs1": stats.probabilistic_sharpe(daily, 1.0)}
        # daily P&L histogram ($)
        nz = daily[daily != 0]
        h, e = np.histogram(nz, bins=24)
        payload["daily_hist"] = {"counts": h.tolist(), "edges": e.round(1).tolist()}

    recent = trades.tail(250).copy()
    for c in ("entry_time", "exit_time"):
        recent[c] = recent[c].dt.strftime("%Y-%m-%d %H:%M")
    payload["trades"] = recent.to_dict("records")[::-1]
    payload["open"] = open_pos
    payload["paper"] = paper
    return _clean(payload)


def write_html(payload: dict, out: Path) -> Path:
    html = TEMPLATE.read_text()
    blob = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html.replace("/*__DATA__*/null", blob))
    (out.with_suffix(".json")).write_text(json.dumps(payload, indent=1, allow_nan=False))
    return out
