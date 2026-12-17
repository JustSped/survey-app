#!/usr/bin/env python3
"""quant-lab command line.

  python quant.py backtest [--synthetic] [--no-refresh]   full backtest + dashboard
  python quant.py paper init                               start a paper account now
  python quant.py paper step                               update the paper account once
  python quant.py paper loop --every 300                   keep updating (Ctrl-C to stop)
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd

from quantlab import data, paper, report
from quantlab.engine import run_all
from quantlab.instruments import INSTRUMENTS
from quantlab.strategies import build_sleeves

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "reports" / "dashboard.html"


def load_frames(synthetic: bool, refresh: bool) -> tuple[dict, str]:
    if synthetic:
        return ({"NQ": data.synthetic("NQ", seed=7, start_price=20000),
                 "GC": data.synthetic("GC", seed=11, start_price=2600, daily_vol=0.010)},
                "SYNTHETIC random walk (pipeline test only, no edge exists)")
    frames = {k: data.completed_bars(data.load(k, i.yahoo, refresh=refresh)) for k, i in INSTRUMENTS.items()}
    return frames, "Yahoo Finance hourly bars, continuous front-month NQ=F / GC=F"


def build(frames, source, risk, paper_block=None, out=OUT):
    sleeves = build_sleeves(frames, INSTRUMENTS)
    trades, open_ = run_all(sleeves, frames, risk)
    start = max(df.index[0] for df in frames.values()) + pd.Timedelta(days=10)  # indicator warm-up
    end = min(df.index[-1] for df in frames.values())
    trades = trades[trades["entry_time"] >= start].reset_index(drop=True)
    split = start + (end - start) * 0.6
    meta = {"source": source, "start": start.isoformat(), "end": end.isoformat(), "split": split.isoformat(),
            "risk": risk, "generated": pd.Timestamp.now(tz=data.ET).isoformat(),
            "bars": {k: len(v) for k, v in frames.items()},
            "costs": "micro contracts (MNQ $2/pt, MGC $10/pt); $0.85/side commission; 1 tick slippage per market fill; "
                     "stop-before-target on ambiguous bars; gap-through stops fill at the open"}
    payload = report.build_payload(trades, open_, sleeves, meta, paper_block)
    payload["placebo"] = placebo(sleeves, frames, risk, start, payload["all"]["summary"])
    report.write_html(payload, out)
    s = payload["all"]["summary"]
    print(f"[{source}] {s.get('n', 0)} trades  net ${s.get('net', 0):,.0f}  win {s.get('win_rate', 0) or 0:.1%}  "
          f"PF {s.get('profit_factor') or 0:.2f}  Sharpe {s.get('sharpe') or 0:.2f}  maxDD ${s.get('max_dd', 0):,.0f}  "
          f"t={s.get('t_stat') or 0:.2f}")
    for part in ("dev", "holdout"):
        ps = payload[part]["summary"]
        print(f"   {part:8s} {ps.get('n', 0):4d} trades  net ${ps.get('net', 0):>9,.0f}  Sharpe {ps.get('sharpe') or 0:5.2f}")
    print(f"dashboard -> {out}")
    return payload


def placebo(sleeves, frames, risk, start, summ, runs: int = 100) -> dict:
    """Same signal times, stops, targets and exits, but coin-flip direction.
    If the real system cannot beat this, its direction calls carry no edge."""
    import numpy as np
    rng = np.random.default_rng(12345)
    mean_r, net = [], []
    for _ in range(runs):
        t, _ = run_all(sleeves, frames, risk, side_rng=rng)
        t = t[t["entry_time"] >= start]
        mean_r.append(float(t["r"].mean()) if len(t) else 0.0)
        net.append(float(t["pnl"].sum()) if len(t) else 0.0)
    real = summ.get("mu_r") or 0.0
    pct = float(np.mean(np.array(mean_r) < real))
    print(f"   placebo: real mean R {real:+.3f} beats {pct:.0%} of {runs} coin-flip runs "
          f"(placebo median {np.median(mean_r):+.3f})")
    return {"runs": runs, "mean_r": mean_r, "net": net, "real_mean_r": real, "percentile": pct}


def paper_step(risk_default: float, refresh: bool = True):
    state = paper.load_state() or paper.init(risk_default)
    frames, source = load_frames(False, refresh)
    sleeves = build_sleeves(frames, INSTRUMENTS)
    block = paper.evaluate(sleeves, frames, state)
    print(f"{pd.Timestamp.now(tz=data.ET):%Y-%m-%d %H:%M} paper since {state['go_live'][:16]}: "
          f"closed {block['summary'].get('n', 0)}  realized ${block['realized']:,.2f}  "
          f"open {len(block['open'])} (${block['unrealized']:,.2f})  last bar {block['last_bar'][:16]}")
    build(frames, source, state["risk"], block)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backtest")
    b.add_argument("--synthetic", action="store_true")
    b.add_argument("--no-refresh", action="store_true")
    b.add_argument("--risk", type=float, default=300.0)
    p = sub.add_parser("paper")
    p.add_argument("action", choices=["init", "step", "loop"])
    p.add_argument("--every", type=int, default=300)
    p.add_argument("--risk", type=float, default=300.0)
    p.add_argument("--no-refresh", action="store_true")
    a = ap.parse_args()

    if a.cmd == "backtest":
        frames, source = load_frames(a.synthetic, not a.no_refresh)
        st = None if a.synthetic else paper.load_state()
        block = None
        if st:
            block = paper.evaluate(build_sleeves(frames, INSTRUMENTS), frames, st)
        out = ROOT / "reports" / ("synthetic.html" if a.synthetic else "dashboard.html")
        build(frames, source, a.risk, block, out)
    elif a.action == "init":
        st = paper.init(a.risk)
        print(f"paper account live from {st['go_live']} with ${a.risk:.0f} risk per trade")
        paper_step(a.risk)
    elif a.action == "step":
        paper_step(a.risk, not a.no_refresh)
    else:
        while True:
            try:
                paper_step(a.risk)
            except Exception as e:  # keep the loop alive through network blips
                print("step failed:", e)
            time.sleep(a.every)


if __name__ == "__main__":
    main()
