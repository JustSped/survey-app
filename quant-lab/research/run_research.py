#!/usr/bin/env python3
"""Evaluate the pre-registered overlays (research/PLAN.md) on the hourly data."""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from quantlab import data, overlay  # noqa: E402
from quantlab.engine import run_all  # noqa: E402
from quantlab.instruments import INSTRUMENTS  # noqa: E402
from quantlab.strategies import build_sleeves  # noqa: E402

OC = overlay.OverlayConfig
CANDIDATES = {
    "v1": OC(),
    "C1": OC(cost_cap=0.04),
    "C2": OC(momentum=True),
    "C3": OC(daily_loss_R=2.0),
    "C4": OC(dd_throttle_R=10.0),
    "C5": OC(vol_cap_pct=0.75),
}


def main():
    frames = {k: data.completed_bars(data.load(k, i.yahoo, refresh=False)) for k, i in INSTRUMENTS.items()}
    trades, _ = run_all(build_sleeves(frames, INSTRUMENTS), frames)
    start = max(df.index[0] for df in frames.values()) + pd.Timedelta(days=10)
    end = min(df.index[-1] for df in frames.values())
    mid = start + (end - start) / 2
    trades = trades[trades["entry_time"] >= start]

    def evaluate(cfg):
        taken = overlay.apply(trades, cfg, frames)
        h1 = taken[taken["exit_time"] < mid]
        h2 = taken[taken["exit_time"] >= mid]
        return {"full": overlay.metrics(taken, start, end), "h1": overlay.metrics(h1, start, mid),
                "h2": overlay.metrics(h2, mid, end), "label": cfg.label()}, taken

    res = {k: evaluate(c)[0] for k, c in CANDIDATES.items()}
    base = res["v1"]

    def passes(r):
        better = all(r[h]["max_dd_R"] > base[h]["max_dd_R"] and r[h]["p_lose_year"] < base[h]["p_lose_year"] for h in ("h1", "h2"))
        enough = r["full"]["n"] >= 0.4 * base["full"]["n"]
        return better and enough

    adopted = [k for k in ("C1", "C2", "C3", "C4") if passes(res[k])]
    c5_hourly = passes(res["C5"])
    combo = OC(cost_cap=0.04 if "C1" in adopted else None, momentum="C2" in adopted,
               daily_loss_R=2.0 if "C3" in adopted else None, dd_throttle_R=10.0 if "C4" in adopted else None)
    res["C6"] = evaluate(combo)[0]
    for k in res:
        res[k]["passes"] = passes(res[k]) if k != "v1" else None
    out = {"start": str(start), "mid": str(mid), "end": str(end), "results": res,
           "adopted": adopted, "c5_passes_hourly": c5_hourly, "combo": combo.__dict__}
    (ROOT / "research" / "results.json").write_text(json.dumps(out, indent=1, default=str))

    cols = ["n", "net_R", "mean_R", "max_dd_R", "worst_month_R", "cvar95_day_R", "p_lose_year", "sharpe"]
    for part in ("full", "h1", "h2"):
        df = pd.DataFrame({k: v[part] for k, v in res.items()}).T[cols]
        print(f"\n== {part} ==")
        print(df.astype(float).round(3).to_string())
    print("\npasses acceptance:", {k: v["passes"] for k, v in res.items() if k != "v1"})
    print("adopted (C1-C4):", adopted, "| C5 passes on hourly:", c5_hourly, "(still needs long-history check)")


if __name__ == "__main__":
    main()
