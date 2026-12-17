"""Small cash account: long-only fractional ETF shares on daily bars (research/PLAN.md, Addendum 2).

No leverage and no shorting, so the account can never lose more than its cash.
Decisions are made at a day's close with that day's data; overnight trades are
sold at the next day's open.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .strategies import rsi


@dataclass
class CashRules:
    overnight: bool = True      # O: buy close (close > SMA200, Mon-Thu), sell next open
    rsi2: bool = True           # R: buy close (close > SMA200, RSI2 < 10), sell close when RSI2 > 70
    cost_side: float = 0.0001   # fraction of notional per buy or sell
    start_cash: float = 50.0


def signals(df: pd.DataFrame) -> pd.DataFrame:
    s = pd.DataFrame(index=df.index)
    s["up"] = df.close > df.close.rolling(200).mean()
    s["rsi2"] = rsi(df.close, 2)
    s["dow"] = df.index.dayofweek
    return s


def run(df: pd.DataFrame, rules: CashRules, start=None, end=None):
    """Replay the rules. Returns (trades DataFrame, daily equity Series, open position or None).

    Indicators use all of df (warm-up); trading starts at the first close >= start."""
    sig = signals(df)
    idx = df.index
    first = 0 if start is None else int(idx.searchsorted(pd.Timestamp(start)))
    last = len(idx) if end is None else int(idx.searchsorted(pd.Timestamp(end), side="right"))
    cash, sh, mode, entry = rules.start_cash, 0.0, None, None
    c = rules.cost_side
    trades, eq = [], []

    def sell(price, when, why):
        nonlocal cash, sh, mode, entry
        proceeds = sh * price * (1 - c)
        trades.append({"rule": mode, "entry_time": entry[0], "entry": entry[1], "exit_time": when,
                       "exit": price, "reason": why, "shares": sh, "cost_usd": entry[2] + sh * price * c,
                       "pnl": proceeds - entry[3], "ret": proceeds / entry[3] - 1})
        cash, sh, mode, entry = cash + proceeds, 0.0, None, None

    for i in range(first, last):
        t, o, cl = idx[i], df.open.iat[i], df.close.iat[i]
        if mode == "O":                      # overnight: out at the open
            sell(o, t, "open")
        up, r2, dow = sig.up.iat[i], sig.rsi2.iat[i], sig.dow.iat[i]
        if mode == "R" and r2 > 70:
            if rules.overnight and up and dow < 4:
                mode = "O"                   # hand over to the overnight rule without trading
            else:
                sell(cl, t, "rsi>70")
        if mode is None and cash > 1:
            want = "R" if (rules.rsi2 and up and r2 < 10) else ("O" if (rules.overnight and up and dow < 4) else None)
            if want:
                spend = cash
                sh = spend * (1 - c) / cl
                entry = (t, cl, spend * c, spend)
                cash, mode = 0.0, want
        eq.append(cash + sh * cl)
    equity = pd.Series(eq, index=idx[first:last], name="equity")
    open_pos = None
    if mode:
        open_pos = {"rule": mode, "entry_time": str(entry[0].date()), "entry": entry[1], "shares": sh,
                    "value": sh * df.close.iat[last - 1]}
    return pd.DataFrame(trades), equity, open_pos


def buy_hold(df, start=None, end=None, cost_side=0.0001, start_cash=50.0):
    d = df.close.loc[start:end]
    return start_cash * (1 - cost_side) * d / d.iloc[0]


def metrics(equity: pd.Series, trades: pd.DataFrame | None = None) -> dict:
    e = equity.dropna()
    yrs = max((e.index[-1] - e.index[0]).days / 365.25, 1e-9)
    dd = e / e.cummax() - 1
    yearly = e.groupby(e.index.year).last() / e.groupby(e.index.year).first().shift(-1).fillna(np.nan)
    # calendar-year return using prior year's last value (first year from its own start)
    last_by_year = e.groupby(e.index.year).last()
    prev = last_by_year.shift(1)
    prev.iloc[0] = e.iloc[0]
    yearly = last_by_year / prev - 1
    daily = e.pct_change().dropna()
    out = {
        "start": str(e.index[0].date()), "end": str(e.index[-1].date()),
        "final": round(float(e.iloc[-1]), 2), "cagr_pct": round(100 * ((e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1), 2),
        "max_dd_pct": round(100 * float(dd.min()), 1), "worst_year_pct": round(100 * float(yearly.min()), 1),
        "losing_years": int((yearly < 0).sum()), "years": int(len(yearly)),
        "sharpe": round(float(daily.mean() / daily.std() * np.sqrt(252)) if daily.std() > 0 else 0.0, 2),
        "yearly_pct": {int(k): round(100 * float(v), 1) for k, v in yearly.items()},
    }
    if trades is not None:
        n = len(trades)
        out["trades"] = n
        out["trades_per_year"] = round(n / yrs, 1)
        out["win_pct"] = round(100 * float((trades.pnl > 0).mean()), 1) if n else 0.0
        days_in = 0
        if n:
            days_in = sum(max(1, np.busday_count(a.date(), b.date())) for a, b in zip(trades.entry_time, trades.exit_time))
        out["invested_pct"] = round(100 * days_in / max(len(e), 1), 1)
    return out
