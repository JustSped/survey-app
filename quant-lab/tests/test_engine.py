"""Run: python -m pytest -q tests   (or: python tests/test_engine.py)"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from quantlab import data, stats  # noqa: E402
from quantlab.engine import run_sleeve, run_all  # noqa: E402
from quantlab.instruments import NQ, INSTRUMENTS  # noqa: E402
from quantlab.strategies import Sleeve, build_sleeves  # noqa: E402


def bars(rows, start="2025-03-03 10:00"):
    idx = pd.date_range(start, periods=len(rows), freq="h", tz=data.ET)
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)


def sleeve(n, long_at=(), stop=10.0, target=np.nan, max_bars=50, exit_long=()):
    le = np.zeros(n, bool); le[list(long_at)] = True
    ex = np.zeros(n, bool); ex[list(exit_long)] = True
    return Sleeve("T", "test", NQ, le, np.zeros(n, bool), np.full(n, stop), np.full(n, target),
                  ex, np.zeros(n, bool), max_bars)


def test_fills_next_open_and_stop_with_costs():
    df = bars([[100, 101, 99, 100], [102, 103, 101, 102], [101, 101, 90, 95]])
    t, open_ = run_sleeve(sleeve(3, long_at=[0], stop=10), df, risk_usd=300)
    assert open_ is None and len(t) == 1
    tr = t[0]
    assert tr.entry == 102 + 0.25                  # next open + 1 tick
    assert tr.qty == 15                            # floor(300 / (10 * $2))
    assert tr.stop == tr.entry - 10
    assert tr.reason == "stop"
    assert tr.exit == tr.stop - 0.5               # stop fill slips 2 ticks
    exp = (tr.exit - tr.entry) * 15 * 2 - 2 * 0.85 * 15
    assert abs(tr.pnl - exp) < 1e-6


def test_stop_wins_when_bar_hits_both():
    df = bars([[100, 100, 100, 100], [100, 100, 100, 100], [100, 130, 80, 100]])
    t, _ = run_sleeve(sleeve(3, long_at=[0], stop=10, target=10), df)
    assert t[0].reason == "stop"


def test_gap_through_stop_fills_at_open():
    df = bars([[100, 100, 100, 100], [100, 101, 99, 100], [80, 82, 78, 81]])
    t, _ = run_sleeve(sleeve(3, long_at=[0], stop=10), df)
    assert t[0].reason == "stop-gap" and t[0].exit == 80 - 0.5


def test_target_is_limit_fill():
    df = bars([[100, 100, 100, 100], [100, 100, 99.5, 100], [100, 125, 99, 120]])
    t, _ = run_sleeve(sleeve(3, long_at=[0], stop=10, target=20), df)
    assert t[0].reason == "target" and t[0].exit == t[0].entry + 20


def test_too_small_risk_skips_trade():
    df = bars([[100, 100, 100, 100]] * 4)
    t, o = run_sleeve(sleeve(4, long_at=[0], stop=500), df, risk_usd=300)  # 500pt * $2 > $300
    assert t == [] and o is None


def test_no_lookahead_truncation_invariance():
    """Trades that closed before bar k must be identical whether or not the
    data after bar k exists. A look-ahead bug would change them."""
    frames = {"NQ": data.synthetic("NQ", days=200, seed=3, start_price=20000),
              "GC": data.synthetic("GC", days=200, seed=4, start_price=2600, daily_vol=0.01)}
    full, _ = run_all(build_sleeves(frames, INSTRUMENTS), frames)
    cut = frames["NQ"].index[len(frames["NQ"]) // 2]
    short = {k: v[v.index <= cut] for k, v in frames.items()}
    part, _ = run_all(build_sleeves(short, INSTRUMENTS), short)
    a = full[full["exit_time"] < cut - pd.Timedelta(hours=1)].reset_index(drop=True)
    b = part[part["exit_time"] < cut - pd.Timedelta(hours=1)].reset_index(drop=True)
    assert len(a) > 50
    pd.testing.assert_frame_equal(a, b)


def test_paper_entries_respect_go_live():
    frames = {"NQ": data.synthetic("NQ", days=120, seed=5, start_price=20000),
              "GC": data.synthetic("GC", days=120, seed=6, start_price=2600, daily_vol=0.01)}
    go = frames["NQ"].index[-300]
    t, _ = run_all(build_sleeves(frames, INSTRUMENTS), frames, entries_from=go)
    assert len(t) and (t["entry_time"] > go).all()


def test_stats_basic():
    idx = pd.to_datetime(["2025-01-02 10:00", "2025-01-03 10:00", "2025-01-06 10:00"]).tz_localize(data.ET)
    tr = pd.DataFrame({"exit_time": idx, "pnl": [100.0, -50.0, 100.0], "r": [1/3, -1/6, 1/3], "costs": [1, 1, 1]})
    d = stats.daily_pnl(tr)
    s = stats.summary(tr, d)
    assert s["net"] == 150 and abs(s["win_rate"] - 2/3) < 1e-9 and s["profit_factor"] == 4
    assert s["max_dd"] == -50


def test_overlay_identity_and_causality():
    from quantlab import overlay
    frames = {"NQ": data.synthetic("NQ", days=300, seed=21, start_price=20000),
              "GC": data.synthetic("GC", days=300, seed=22, start_price=2600, daily_vol=0.01)}
    t, _ = run_all(build_sleeves(frames, INSTRUMENTS), frames)
    base = overlay.apply(t, overlay.OverlayConfig())
    assert len(base) == len(t) and abs(base["pnl_adj"].sum() - t["pnl"].sum()) < 1e-6
    cfg = overlay.OverlayConfig(cost_cap=0.04, momentum=True, daily_loss_R=2, dd_throttle_R=10, vol_cap_pct=0.75)
    full = overlay.apply(t, cfg, frames)
    # causality: decisions on trades entered before the cut must not depend on later data
    cut = frames["NQ"].index[len(frames["NQ"]) * 2 // 3]
    short = {k: v[v.index <= cut] for k, v in frames.items()}
    ts, _ = run_all(build_sleeves(short, INSTRUMENTS), short)
    part = overlay.apply(ts, cfg, short)
    early = lambda x: x[x["exit_time"] < cut - pd.Timedelta(days=1)][["model", "entry_time", "scale"]].reset_index(drop=True)
    pd.testing.assert_frame_equal(early(full), early(part))
    assert 0 < len(full) < len(t)


def test_daily_pnl_keeps_sunday_evening_exits():
    idx = pd.to_datetime(["2025-01-03 10:00", "2025-01-05 19:00", "2025-01-06 17:30"]).tz_localize(data.ET)  # Fri, Sun eve, Mon
    tr = pd.DataFrame({"exit_time": idx, "pnl": [10.0, -5.0, 7.0]})
    d = stats.daily_pnl(tr)
    assert abs(d.sum() - 12.0) < 1e-9
    assert d[pd.Timestamp("2025-01-06")] == 2.0   # Sun 19:00 and Mon 17:30 are both Monday's session




def test_cash_account_rules():
    """$50 cash account: overnight sells at the next open, costs per side, never leveraged."""
    import numpy as np
    import pandas as pd
    from quantlab.cash import CashRules, run
    idx = pd.bdate_range("2020-01-01", periods=260)
    close = pd.Series(np.linspace(100, 200, 260), index=idx)       # steady uptrend: above SMA200
    df = pd.DataFrame({"open": close + 1, "high": close + 2, "low": close - 2, "close": close}, index=idx)
    t, e, _ = run(df, CashRules(overnight=True, rsi2=False, cost_side=0.001), start=idx[250])
    first = t.iloc[0]
    assert first.exit_time == idx[t.index[0] + 0] or first.exit_time > first.entry_time
    # overnight trade: exit is the next day's open
    k = idx.get_loc(first.entry_time)
    assert first.exit_time == idx[k + 1] and abs(first.exit - df.open.iat[k + 1]) < 1e-9
    # cost: buy $50 at close with 0.1%, sell at open with 0.1%
    sh = 50 * (1 - 0.001) / df.close.iat[k]
    assert abs(first.pnl - (sh * df.open.iat[k + 1] * (1 - 0.001) - 50)) < 1e-9
    assert (e > 0).all() and e.iloc[0] <= 50 * 1.05
    # no Friday overnight entries
    assert all(pd.Timestamp(x).dayofweek < 4 for x in t.entry_time)
    # RSI2 never fires in a straight uptrend (RSI stays high), so R alone does nothing
    t2, e2, _ = run(df, CashRules(overnight=False, rsi2=True), start=idx[250])
    assert len(t2) == 0 and abs(e2.iloc[-1] - 50) < 1e-9


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
