"""Signal models. Four classic, well-documented model families, each run on
both NQ and GC = eight sleeves (M1..M8).

IMPORTANT: every parameter below was fixed *before* looking at any market data
(textbook defaults: RSI(2) 10/90, Donchian 50/20, ATR(14), SMA(200)). Nothing
here was tuned on the backtest. That is what makes the backtest a fair test.

All indicators are causal: the value at bar t uses bars <= t only, and the
engine fills a signal from bar t at the open of bar t+1.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .instruments import Instrument


@dataclass
class Sleeve:
    model_id: str
    name: str
    inst: Instrument
    long_entry: np.ndarray
    short_entry: np.ndarray
    stop_dist: np.ndarray          # points from fill to protective stop
    target_dist: np.ndarray        # points from fill to target (nan = none)
    exit_long: np.ndarray          # exit at close when True
    exit_short: np.ndarray
    max_bars: int
    flat_hour: int | None = None   # exit at close of the bar starting at this ET hour
    one_per_day: bool = False
    notes: str = ""
    params: dict = field(default_factory=dict)


# ---------- indicators ----------
def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 2) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def _b(s: pd.Series) -> np.ndarray:
    return s.fillna(False).to_numpy(dtype=bool)


def _f(s: pd.Series) -> np.ndarray:
    return s.to_numpy(dtype=float)


# ---------- models ----------
def orb(df: pd.DataFrame, inst: Instrument, mid: str) -> Sleeve:
    """Opening-range breakout: the first hour of the main session sets a range;
    trade the first close outside it, stop at mid-range, target 2x the stop,
    flat by the session's last hour."""
    a = atr(df)
    hour = df.index.hour
    date = df.index.date
    is_or = hour == inst.open_hour
    or_hi = df["high"].where(is_or).groupby(date).transform("max")
    or_lo = df["low"].where(is_or).groupby(date).transform("min")
    window = (hour > inst.open_hour) & (hour <= inst.flat_hour - 2)
    c, pc = df["close"], df["close"].shift()
    long_e = window & (c > or_hi) & (pc <= or_hi)
    short_e = window & (c < or_lo) & (pc >= or_lo)
    stop = np.maximum(0.5 * (or_hi - or_lo), 0.5 * a)
    none = np.zeros(len(df), bool)
    return Sleeve(mid, f"{inst.key} opening-range breakout", inst, _b(long_e), _b(short_e),
                  _f(stop), _f(2 * stop), none, none, max_bars=12, flat_hour=inst.flat_hour,
                  one_per_day=True, notes="OR = first session hour; stop mid-range; 2R target; flat EOD",
                  params={"target_R": 2})


def rsi2(df: pd.DataFrame, inst: Instrument, mid: str) -> Sleeve:
    """Connors-style RSI(2) pullback in the direction of the SMA(200) trend,
    entries only during the main session."""
    a, r = atr(df), rsi(df["close"], 2)
    trend_up = df["close"] > df["close"].rolling(200).mean()
    hour = df.index.hour
    window = (hour >= inst.open_hour) & (hour <= inst.flat_hour - 1)
    long_e = window & trend_up & (r < 10)
    short_e = window & ~trend_up & (r > 90)
    nan = np.full(len(df), np.nan)
    return Sleeve(mid, f"{inst.key} RSI(2) pullback", inst, _b(long_e), _b(short_e),
                  _f(2 * a), nan, _b(r > 70), _b(r < 30), max_bars=10,
                  notes="RSI2<10 long / >90 short with SMA200 trend; exit RSI back through 70/30; 2 ATR stop",
                  params={"rsi": 2, "sma": 200})


def donchian(df: pd.DataFrame, inst: Instrument, mid: str) -> Sleeve:
    """Donchian channel trend breakout: 50-bar breakout entry, 20-bar opposite
    channel exit, 2.5 ATR catastrophe stop."""
    a = atr(df)
    hh50, ll50 = df["high"].rolling(50).max().shift(), df["low"].rolling(50).min().shift()
    hh20, ll20 = df["high"].rolling(20).max().shift(), df["low"].rolling(20).min().shift()
    hour = df.index.hour
    liquid = ~np.isin(hour, [16, 17, 18, 19, 20])
    c = df["close"]
    nan = np.full(len(df), np.nan)
    return Sleeve(mid, f"{inst.key} Donchian trend", inst, _b(liquid & (c > hh50)), _b(liquid & (c < ll50)),
                  _f(2.5 * a), nan, _b(c < ll20), _b(c > hh20), max_bars=120,
                  notes="50-bar breakout in, 20-bar opposite channel out, 2.5 ATR stop",
                  params={"entry": 50, "exit": 20})


def overnight(df: pd.DataFrame, inst: Instrument, mid: str) -> Sleeve:
    """Overnight drift: in an uptrend, buy into the close of the main session
    and exit before the next open. No Friday entries (no weekend gap risk)."""
    a = atr(df)
    trend_up = df["close"] > df["close"].rolling(200).mean()
    hour, dow = df.index.hour, df.index.dayofweek
    long_e = (hour == inst.flat_hour) & (dow < 4) & trend_up
    none = np.zeros(len(df), bool)
    nan = np.full(len(df), np.nan)
    return Sleeve(mid, f"{inst.key} overnight drift", inst, _b(long_e), none,
                  _f(2 * a), nan, none, none, max_bars=30, flat_hour=inst.open_hour - 1,
                  notes="long at session close when above SMA200, out before next open; 2 ATR stop",
                  params={"sma": 200})


MODELS = [orb, rsi2, donchian, overnight]


SYSTEMS = {
    "v1": {"models": None, "title": "automated NQ + gold, 8 models",
           "desc": "All 8 sleeves, parameters fixed in advance (the original system)."},
    "v2": {"models": ["M2", "M4"], "title": "NQ RSI(2) pullback + overnight drift",
           "desc": "Only the sleeves whose model family passed the pre-registered 20-year test "
                   "(research/PLAN.md, Addendum 1): QQQ overnight drift t=3.3, QQQ RSI(2) t=2.9, "
                   "both positive in all four 5-year blocks since 2005."},
    "v2x": {"models": ["M2", "M4"], "title": "v2 rules at $900 risk (takes ~all signals)",
            "desc": "Same rules as v2. At $300 risk, 67-96% of v2 signals in 2026 were skipped because one MNQ "
                    "with a 2-ATR stop exceeds $300. This paper account uses $900 risk so nearly every signal "
                    "trades, which measures the strategy rather than the sizing constraint. Compare in R units."},
}


def build_sleeves(frames: dict[str, pd.DataFrame], insts: dict[str, Instrument], system: str = "v1") -> list[Sleeve]:
    """M1-M4 = NQ, M5-M8 = GC. `system` selects a named subset (see SYSTEMS)."""
    out, k = [], 1
    for key in ("NQ", "GC"):
        for model in MODELS:
            out.append(model(frames[key], insts[key], f"M{k}"))
            k += 1
    keep = SYSTEMS[system]["models"]
    return out if keep is None else [s for s in out if s.model_id in keep]
