"""Bar-by-bar execution simulator, shared by the backtest and the paper trader.

Fill rules (deliberately pessimistic):
  * a signal on bar t's close fills at bar t+1's open, plus slippage
  * a bar that touches both stop and target counts as a stop
  * a bar that opens through the stop fills at its open (gap risk)
  * every fill pays commission and `slip_ticks` adverse ticks
  * size = floor($risk / (stop distance x point value)); 0 contracts = no trade
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

from .strategies import Sleeve


@dataclass
class Trade:
    model: str
    sleeve: str
    symbol: str
    side: int
    qty: int
    entry_time: str
    entry: float
    stop: float
    target: float | None
    exit_time: str | None = None
    exit: float | None = None
    reason: str = ""
    risk_usd: float = 0.0
    pnl: float = 0.0          # net of costs
    costs: float = 0.0
    r: float = 0.0            # pnl / risk_usd
    bars: int = 0

    def to_dict(self):
        return asdict(self)


def run_sleeve(sl: Sleeve, df: pd.DataFrame, risk_usd: float = 300.0,
               entries_from: pd.Timestamp | None = None,
               side_rng: np.random.Generator | None = None) -> tuple[list[Trade], Trade | None]:
    """Simulate one sleeve. Returns (closed trades, open trade or None).
    `entries_from` blocks new entries before a timestamp (paper go-live).
    `side_rng` (placebo test) replaces each signal's direction with a coin flip,
    keeping the timing, stops, targets and exits."""
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    times = df.index
    hours = times.hour
    dates = times.date
    inst = sl.inst
    pv, slip, comm = inst.point_value, inst.slip(), inst.commission
    sslip = inst.stop_slip()
    allowed = np.ones(len(df), bool) if entries_from is None else (times >= entries_from)

    trades: list[Trade] = []
    pos: Trade | None = None
    pending: tuple[int, float, float] | None = None   # side, stop_dist, target_dist
    last_entry_date = None

    def close_pos(i, price, reason):
        nonlocal pos
        fill = price - pos.side * (sslip if reason.startswith("stop") else slip)
        gross = (fill - pos.entry) * pos.side * pos.qty * pv
        pos.costs = round(2 * comm * pos.qty + (slip + (sslip if reason.startswith("stop") else 0 if reason == "target" else slip)) * pos.qty * pv, 2)  # info only: slippage is already in the fill prices
        pos.pnl = round(gross - 2 * comm * pos.qty, 2)
        pos.exit, pos.exit_time, pos.reason = round(fill, 4), times[i].isoformat(), reason
        pos.r = round(pos.pnl / pos.risk_usd, 4) if pos.risk_usd else 0.0
        trades.append(pos)
        pos = None

    for i in range(len(df)):
        # 1) fill a pending entry at this bar's open
        if pending is not None and pos is None:
            side, sd, td = pending
            pending = None
            fill = o[i] + side * slip
            qty = math.floor(risk_usd / (sd * pv)) if sd > 0 else 0
            if qty >= 1:
                stop = fill - side * sd
                target = fill + side * td if np.isfinite(td) else None
                pos = Trade(sl.model_id, sl.name, inst.contract, side, qty, times[i].isoformat(),
                            round(fill, 4), round(stop, 4), None if target is None else round(target, 4),
                            risk_usd=round(sd * pv * qty + 2 * comm * qty + slip * pv * qty, 2))
                last_entry_date = dates[i]
                fresh = True
            else:
                fresh = False
        else:
            fresh = False

        # 2) intrabar stop / target
        if pos is not None:
            s = pos.side
            if not fresh and (o[i] - pos.stop) * s <= 0:
                close_pos(i, o[i], "stop-gap")
            elif (l[i] <= pos.stop if s > 0 else h[i] >= pos.stop):
                close_pos(i, pos.stop, "stop")
            elif pos.target is not None and (h[i] >= pos.target if s > 0 else l[i] <= pos.target):
                close_pos(i, pos.target + s * slip, "target")  # limit order: no slippage

        # 3) end-of-bar exits
        if pos is not None:
            pos.bars += 1
            ex = sl.exit_long[i] if pos.side > 0 else sl.exit_short[i]
            if ex:
                close_pos(i, c[i], "signal")
            elif sl.flat_hour is not None and hours[i] == sl.flat_hour and not fresh:
                close_pos(i, c[i], "time")
            elif pos.bars >= sl.max_bars:
                close_pos(i, c[i], "max-bars")

        # 4) new signal -> fill next bar
        if pos is None and pending is None and allowed[i] and i + 1 <= len(df):
            side = 1 if sl.long_entry[i] else (-1 if sl.short_entry[i] else 0)
            if side and sl.one_per_day and last_entry_date == dates[i]:
                side = 0
            if side and side_rng is not None:
                side = 1 if side_rng.random() < 0.5 else -1
            if side and np.isfinite(sl.stop_dist[i]) and sl.stop_dist[i] > 0:
                pending = (side, float(sl.stop_dist[i]), float(sl.target_dist[i]))

    if pos is not None:  # mark to market at the last close
        pos.exit = round(c[-1], 4)
        pos.pnl = round((c[-1] - pos.entry) * pos.side * pos.qty * pv - comm * pos.qty, 2)
        pos.r = round(pos.pnl / pos.risk_usd, 4) if pos.risk_usd else 0.0
        pos.reason = "open"
    return trades, pos


def run_all(sleeves: list[Sleeve], frames: dict[str, pd.DataFrame], risk_usd: float = 300.0,
            entries_from=None, side_rng=None) -> tuple[pd.DataFrame, list[dict]]:
    closed, open_ = [], []
    for sl in sleeves:
        t, p = run_sleeve(sl, frames[sl.inst.key], risk_usd, entries_from, side_rng)
        closed += [x.to_dict() for x in t]
        if p is not None:
            open_.append(p.to_dict())
    cols = list(Trade.__dataclass_fields__)
    tdf = pd.DataFrame(closed, columns=cols)
    if len(tdf):
        tdf["exit_time"] = pd.to_datetime(tdf["exit_time"], utc=True).dt.tz_convert("America/New_York")
        tdf["entry_time"] = pd.to_datetime(tdf["entry_time"], utc=True).dt.tz_convert("America/New_York")
        tdf = tdf.sort_values(["exit_time", "model", "entry_time"], kind="stable").reset_index(drop=True)
    return tdf, open_
