"""Performance statistics, Monte Carlo and the "model diagnostics" panel."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def session_date(ts: pd.Series) -> pd.Series:
    """Futures trading day of an ET timestamp: the session opening at 18:00 ET
    belongs to the next day (so Sunday-evening fills count on Monday)."""
    d = (ts.dt.tz_localize(None) + pd.Timedelta(hours=6)).dt.normalize()
    wd = d.dt.dayofweek
    return d + pd.to_timedelta(((7 - wd) % 7).where(wd >= 5, 0), unit="D")


def daily_pnl(trades: pd.DataFrame, start=None, end=None, col: str = "pnl") -> pd.Series:
    """P&L booked per trading day (exit session, ET); zero on days with no exits."""
    if trades.empty:
        if start is None or end is None:
            return pd.Series(dtype=float)
        days = pd.bdate_range(pd.Timestamp(start).tz_localize(None).normalize(), pd.Timestamp(end).tz_localize(None).normalize())
        return pd.Series(0.0, index=days)
    d = trades.groupby(session_date(trades["exit_time"]))[col].sum()
    start = pd.Timestamp(start).tz_localize(None).normalize() if start is not None else d.index.min()
    end = pd.Timestamp(end).tz_localize(None).normalize() if end is not None else d.index.max()
    days = pd.bdate_range(start, end)
    return d.reindex(days, fill_value=0.0)


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2))


def summary(trades: pd.DataFrame, daily: pd.Series) -> dict:
    n = len(trades)
    if n == 0:
        return {"n": 0}
    pnl, r = trades["pnl"].to_numpy(), trades["r"].to_numpy()
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    eq = daily.cumsum()
    dd = eq - eq.cummax().clip(lower=0)
    weeks = max((daily.index[-1] - daily.index[0]).days / 7, 1e-9)
    mu_d, sd_d = daily.mean(), daily.std(ddof=1)
    downside = daily[daily < 0]
    dsd = math.sqrt((downside ** 2).sum() / max(len(daily), 1))
    mu_r, sd_r = r.mean(), r.std(ddof=1) if n > 1 else float("nan")
    t = mu_r / (sd_r / math.sqrt(n)) if n > 1 and sd_r > 0 else float("nan")
    p_win = len(wins) / n
    avg_w = r[r > 0].mean() if (r > 0).any() else 0.0
    avg_l = -r[r <= 0].mean() if (r <= 0).any() else 0.0
    b = avg_w / avg_l if avg_l > 0 else float("nan")
    kelly = p_win - (1 - p_win) / b if b and b == b and b > 0 else float("nan")
    monthly = daily.groupby(daily.index.to_period("M")).sum()
    traded_days = daily[daily != 0]
    dz = (daily - mu_d) / sd_d if sd_d > 0 else daily * 0
    return {
        "n": n,
        "net": float(pnl.sum()),
        "win_rate": p_win,
        "profit_factor": float(wins.sum() / -losses.sum()) if losses.sum() < 0 else float("inf"),
        "avg_trade": float(pnl.mean()),
        "avg_day": float(traded_days.mean()) if len(traded_days) else 0.0,
        "green_days": float((traded_days > 0).mean()) if len(traded_days) else 0.0,
        "max_dd": float(dd.min()),
        "trades_per_week": n / weeks,
        "sharpe": float(math.sqrt(252) * mu_d / sd_d) if sd_d > 0 else float("nan"),
        "sortino": float(math.sqrt(252) * mu_d / dsd) if dsd > 0 else float("nan"),
        "mu_r": float(mu_r), "sigma_r": float(sd_r), "t_stat": float(t),
        "p_value": float(2 * _norm_sf(abs(t))) if t == t else float("nan"),
        "p": p_win, "b": float(b), "kelly": float(kelly),
        "skew_d": float((dz ** 3).mean()), "exkurt_d": float((dz ** 4).mean() - 3),
        "green_months": int((monthly > 0).sum()), "months": int(len(monthly)),
        "costs": float(trades["costs"].sum()),
    }


def drawdown(daily: pd.Series) -> pd.Series:
    eq = daily.cumsum()
    return eq - eq.cummax().clip(lower=0)


def monte_carlo(pnl: np.ndarray, n_per_year: int, runs: int = 10_000, keep_paths: int = 80,
                seed: int = 1) -> dict:
    """Resample (with replacement) one year of trades `runs` times."""
    rng = np.random.default_rng(seed)
    n_per_year = max(int(n_per_year), 1)
    draws = rng.choice(pnl, size=(runs, n_per_year), replace=True)
    paths = draws.cumsum(axis=1)
    final = paths[:, -1]
    step = max(1, n_per_year // 120)
    cols = np.r_[np.arange(0, n_per_year, step), n_per_year - 1]
    return {
        "n_per_year": n_per_year, "runs": runs,
        "median": float(np.median(final)), "p5": float(np.percentile(final, 5)),
        "p95": float(np.percentile(final, 95)), "p_losing": float((final < 0).mean()),
        "x": cols.tolist(),
        "median_path": np.median(paths[:, cols], axis=0).round(1).tolist(),
        "band5": np.percentile(paths[:, cols], 5, axis=0).round(1).tolist(),
        "band95": np.percentile(paths[:, cols], 95, axis=0).round(1).tolist(),
        "samples": paths[:keep_paths][:, cols].round(1).tolist(),
    }


def kelly_surface(b: float, ps=None, fs=None) -> dict:
    ps = np.linspace(0.40, 0.75, 36) if ps is None else ps
    fs = np.linspace(0.0, 0.40, 41) if fs is None else fs
    P, F = np.meshgrid(ps, fs, indexing="ij")
    with np.errstate(invalid="ignore", divide="ignore"):
        G = P * np.log1p(F * b) + (1 - P) * np.log1p(-F)
    return {"p": ps.round(3).tolist(), "f": fs.round(3).tolist(), "g": np.nan_to_num(G, nan=-1).round(5).tolist()}


def acf(x: pd.Series, lags: int = 20) -> dict:
    v = x.to_numpy(float) - x.mean()
    den = (v ** 2).sum()
    vals = [float((v[k:] * v[:-k]).sum() / den) if den > 0 else 0.0 for k in range(1, lags + 1)]
    return {"lags": list(range(1, lags + 1)), "rho": vals, "band": 1.96 / math.sqrt(max(len(v), 1))}


def kde(x: np.ndarray, grid: np.ndarray) -> np.ndarray:
    x = x[np.isfinite(x)]
    if len(x) < 2:
        return np.zeros_like(grid)
    bw = 1.06 * x.std(ddof=1) * len(x) ** (-1 / 5) or 1.0
    z = (grid[:, None] - x[None, :]) / bw
    return np.exp(-0.5 * z ** 2).sum(axis=1) / (len(x) * bw * math.sqrt(2 * math.pi))


def probabilistic_sharpe(daily: pd.Series, benchmark_sr_annual: float = 0.0) -> float:
    """Bailey & Lopez de Prado PSR: P(true Sharpe > benchmark) given sample
    length, skew and kurtosis of daily returns."""
    n = len(daily)
    sd = daily.std(ddof=1)
    if n < 10 or sd == 0:
        return float("nan")
    sr = daily.mean() / sd
    z = (daily - daily.mean()) / sd
    g3, g4 = (z ** 3).mean(), (z ** 4).mean()
    sr0 = benchmark_sr_annual / math.sqrt(252)
    denom = math.sqrt(max(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2, 1e-12))
    return float(1 - _norm_sf((sr - sr0) * math.sqrt(n - 1) / denom))
