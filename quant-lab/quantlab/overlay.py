"""Portfolio risk overlays (research/PLAN.md, C1-C5).

Input is the full v1 trade list (every sleeve simulated independently). The
overlay walks entries in time order and decides, using only information that
existed at each entry, whether to take the trade and at what size.
Simplification: a skipped trade does not free its sleeve to take a different
trade during that time. That is conservative for filters, since it never
invents trades.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .instruments import INSTRUMENTS

BY_CONTRACT = {i.contract: i for i in INSTRUMENTS.values()}


@dataclass(frozen=True)
class OverlayConfig:
    cost_cap: float | None = None          # C1: max expected cost / risk
    momentum: bool = False                 # C2
    mom_days: int = 126
    mom_min_n: int = 15
    daily_loss_R: float | None = None      # C3: e.g. 2.0
    dd_throttle_R: float | None = None     # C4: e.g. 10.0
    vol_cap_pct: float | None = None       # C5: e.g. 0.75
    R: float = 300.0

    def label(self) -> str:
        parts = []
        if self.cost_cap: parts.append(f"C1 cost≤{self.cost_cap:.0%}")
        if self.momentum: parts.append("C2 momentum")
        if self.daily_loss_R: parts.append(f"C3 day−{self.daily_loss_R:g}R")
        if self.dd_throttle_R: parts.append(f"C4 DD>{self.dd_throttle_R:g}R→½")
        if self.vol_cap_pct: parts.append(f"C5 vol<p{int(self.vol_cap_pct * 100)}")
        return " + ".join(parts) or "v1 (no overlay)"


def expected_cost(t: pd.DataFrame) -> pd.Series:
    """Round-trip cost knowable before entry: commissions + entry slip + stop slip."""
    out = []
    for c, q in zip(t["symbol"], t["qty"]):
        i = BY_CONTRACT[c]
        out.append(q * (2 * i.commission + (i.slip() + i.stop_slip()) * i.point_value))
    return pd.Series(out, index=t.index, dtype=float)


def vol_percentile(frames: dict[str, pd.DataFrame], window_days: int = 250, min_days: int = 60) -> dict[str, pd.Series]:
    """Per instrument and date: percentile of the 20-day mean hourly range
    within its own trailing `window_days`, known at the *prior* day's close."""
    out = {}
    for k, df in frames.items():
        rng = (df["high"] - df["low"]).groupby(df.index.date).mean()
        rng.index = pd.to_datetime(rng.index)
        m20 = rng.rolling(20, min_periods=20).mean()
        pct = m20.rolling(window_days, min_periods=min_days).apply(lambda w: (w[:-1] < w[-1]).mean(), raw=True)
        out[INSTRUMENTS[k].contract] = pct.shift(1)  # causal: yesterday's value
    return out


def apply(trades: pd.DataFrame, cfg: OverlayConfig, frames=None, start=None) -> pd.DataFrame:
    """Return the trades actually taken, with `scale` and adjusted `pnl_adj`."""
    t = trades.sort_values(["entry_time", "model"], kind="stable").reset_index(drop=True).copy()
    ok = pd.Series(True, index=t.index)

    if cfg.cost_cap is not None:                                    # C1
        ok &= expected_cost(t) / t["risk_usd"] <= cfg.cost_cap

    if cfg.vol_cap_pct is not None:                                 # C5
        vp = vol_percentile(frames)
        d = pd.to_datetime(t["entry_time"].dt.date)
        pct = pd.Series([vp[s].get(x, np.nan) for s, x in zip(t["symbol"], d)], index=t.index)
        ok &= ~(pct > cfg.vol_cap_pct)

    if cfg.momentum:                                                # C2
        shadow = t[ok]  # what each model would trade, before portfolio rules
        on = []
        for model, et in zip(t["model"], t["entry_time"]):
            m0 = et.normalize().replace(day=1)
            lo = m0 - pd.offsets.BDay(cfg.mom_days)
            h = shadow[(shadow["model"] == model) & (shadow["exit_time"] < m0) & (shadow["exit_time"] >= lo)]
            on.append(len(h) >= cfg.mom_min_n and h["r"].mean() > 0)
        ok &= pd.Series(on, index=t.index)

    if start is not None:
        ok &= t["entry_time"] >= pd.Timestamp(start)

    # C3 / C4 need the portfolio's own realised P&L, in time order.
    scale = np.zeros(len(t))
    pending: list[tuple] = []          # (exit_time, seq, pnl)
    equity, peak, seq = 0.0, 0.0, 0
    day_pnl: dict = {}
    for i in t.index[ok.to_numpy()]:
        et = t.at[i, "entry_time"]
        while pending and pending[0][0] <= et:
            xt, _, p = heapq.heappop(pending)
            equity += p
            peak = max(peak, equity)
            day_pnl[xt.date()] = day_pnl.get(xt.date(), 0.0) + p
        if cfg.daily_loss_R is not None and day_pnl.get(et.date(), 0.0) <= -cfg.daily_loss_R * cfg.R:
            continue
        q = int(t.at[i, "qty"])
        s = 1.0
        if cfg.dd_throttle_R is not None and peak - equity > cfg.dd_throttle_R * cfg.R:
            s = math.floor(q / 2) / q
            if s == 0:
                continue
        scale[i] = s
        heapq.heappush(pending, (t.at[i, "exit_time"], seq, t.at[i, "pnl"] * s))
        seq += 1

    t["scale"] = scale
    taken = t[t["scale"] > 0].copy()
    taken["pnl_adj"] = taken["pnl"] * taken["scale"]
    return taken.sort_values("exit_time", kind="stable").reset_index(drop=True)


# ---------- risk metrics (R units) ----------
def metrics(taken: pd.DataFrame, start, end, R: float = 300.0, n_boot: int = 5000, seed: int = 7) -> dict:
    days = pd.bdate_range(pd.Timestamp(start).tz_localize(None).normalize(), pd.Timestamp(end).tz_localize(None).normalize())
    if len(taken):
        from .stats import session_date
        d = taken.groupby(session_date(taken["exit_time"]))["pnl_adj"].sum() / R
        d = d.reindex(days, fill_value=0.0)
    else:
        d = pd.Series(0.0, index=days)
    eq = d.cumsum()
    dd = eq - eq.cummax().clip(lower=0)
    monthly = d.groupby(d.index.to_period("M")).sum()
    worst5 = np.sort(d.to_numpy())[: max(1, int(len(d) * 0.05))]
    # 20-day block bootstrap of 252-day years
    rng = np.random.default_rng(seed)
    arr, B, Y = d.to_numpy(), 20, 252
    if len(arr) > B:
        starts = rng.integers(0, len(arr) - B, size=(n_boot, math.ceil(Y / B)))
        years = arr[(starts[..., None] + np.arange(B)).reshape(n_boot, -1)[:, :Y]].sum(axis=1)
        p_lose = float((years < 0).mean())
        med_year = float(np.median(years))
    else:
        p_lose, med_year = float("nan"), float("nan")
    sd = d.std(ddof=1)
    return {
        "n": int(len(taken)), "net_R": float(d.sum()), "mean_R": float(taken["pnl_adj"].mean() / R) if len(taken) else 0.0,
        "max_dd_R": float(dd.min()), "worst_month_R": float(monthly.min()), "cvar95_day_R": float(worst5.mean()),
        "p_lose_year": p_lose, "median_year_R": med_year,
        "sharpe": float(math.sqrt(252) * d.mean() / sd) if sd > 0 else 0.0,
        "green_months": int((monthly > 0).sum()), "months": int(len(monthly)),
    }
