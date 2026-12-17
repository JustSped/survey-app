"""Market data: Yahoo Finance hourly bars for continuous futures, cached to CSV.

The cache is merged on every fetch, so a paper-trading run that lasts longer
than Yahoo's look-back window still keeps every bar it has ever seen.
"""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ET = "America/New_York"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={iv}&range={rng}&includePrePost=true"


def _fetch_yahoo(symbol: str, interval: str = "1h", rng: str = "730d") -> pd.DataFrame:
    url = YAHOO.format(sym=urllib.request.quote(symbol), iv=interval, rng=rng)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (quantlab research)"})
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                payload = json.load(r)
            break
        except Exception as e:  # network hiccup or 429
            last = e
            time.sleep(2 ** attempt)
    else:
        raise RuntimeError(f"Yahoo fetch failed for {symbol}: {last}")
    res = payload["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame(
        {k: q[k] for k in ("open", "high", "low", "close", "volume")},
        index=pd.to_datetime(res["timestamp"], unit="s", utc=True),
    )
    df = df.dropna(subset=["open", "high", "low", "close"])
    # Yahoo appends a live snapshot stamped at the current minute (e.g. 08:19:18);
    # only keep real hourly bars that start on the hour.
    if interval == "1h":
        df = df[(df.index.minute == 0) & (df.index.second == 0)]
    df.index = df.index.tz_convert(ET)
    df.index.name = "time"
    return df


def load(key: str, symbol: str, refresh: bool = True, rng: str = "730d") -> pd.DataFrame:
    """Return hourly bars (ET index), merging any fresh download into the cache."""
    DATA_DIR.mkdir(exist_ok=True)
    path = DATA_DIR / f"{key}_1h.csv"
    cached = None
    if path.exists():
        cached = pd.read_csv(path, index_col=0)
        cached.index = pd.to_datetime(cached.index, utc=True).tz_convert(ET)
    if refresh:
        fresh = _fetch_yahoo(symbol, "1h", rng)
        if cached is None:
            df = fresh
        else:
            # History is immutable: Yahoo serves slightly different versions of
            # the same past bars on different requests (1-tick differences, a
            # few missing bars), so the first copy we saw wins. Only the last
            # few hours (bars that may still have been forming) are replaced.
            settled = cached[cached.index < cached.index.max() - pd.Timedelta(hours=3)]
            df = pd.concat([settled, fresh])
            df = df[~df.index.duplicated(keep="first")]
        df = df.sort_index()
        df.to_csv(path)
    else:
        if cached is None:
            raise FileNotFoundError(path)
        df = cached
    return df


def completed_bars(df: pd.DataFrame, now: pd.Timestamp | None = None) -> pd.DataFrame:
    """Drop the bar still forming: a 1h bar is final one hour after it starts."""
    now = now or pd.Timestamp.now(tz=ET)
    return df[df.index + pd.Timedelta(hours=1) <= now]


def synthetic(key: str, days: int = 500, seed: int = 7, start_price: float = 20000.0,
              daily_vol: float = 0.013, steps: int = 12) -> pd.DataFrame:
    """Random-walk hourly bars with a futures-like session (no 17:00 ET bar, no
    weekends). Used only for offline tests: it has no edge by construction."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01", periods=days * 24, freq="h", tz=ET)
    idx = idx[(idx.dayofweek < 5) & (idx.hour != 17)]
    # build each hour from an intra-hour path (default 5-minute steps) so wicks are realistic
    sv = daily_vol / np.sqrt(23 * steps)
    path = start_price * np.exp(np.cumsum(rng.normal(0, sv, len(idx) * steps))).reshape(len(idx), steps)
    close = path[:, -1]
    open_ = np.r_[start_price, close[:-1]]
    high = np.maximum(path.max(axis=1), open_)
    low = np.minimum(path.min(axis=1), open_)
    df = pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                       "volume": 1000}, index=idx)
    df.index.name = "time"
    return df
