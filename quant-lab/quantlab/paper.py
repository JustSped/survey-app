"""Paper trading: the *same* engine and signals as the backtest, run forward on
live bars. Entries are only allowed on bars that closed after go-live, so
nothing the account does could have been fitted to data we had already seen.

Each step: refresh hourly bars (merged into the CSV cache), keep completed
bars only, replay from history (indicator warm-up), and record the account.
Re-running is deterministic, so the ledger is a pure function of the bars.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import stats
from .data import ET
from .engine import run_all

ROOT = Path(__file__).resolve().parent.parent
PAPER_DIR = ROOT / "paper"
STATE = PAPER_DIR / "state.json"
LOG = PAPER_DIR / "equity_log.csv"
LEDGER = PAPER_DIR / "trades.csv"


def init(risk: float, go_live: pd.Timestamp | None = None) -> dict:
    PAPER_DIR.mkdir(exist_ok=True)
    go_live = (go_live or pd.Timestamp.now(tz=ET)).floor("h")
    state = {"go_live": go_live.isoformat(), "risk": risk, "created": pd.Timestamp.now(tz=ET).isoformat()}
    STATE.write_text(json.dumps(state, indent=1))
    for f in (LOG, LEDGER):
        if f.exists():
            f.unlink()
    return state


def load_state() -> dict | None:
    return json.loads(STATE.read_text()) if STATE.exists() else None


def evaluate(sleeves, frames, state: dict, now: pd.Timestamp | None = None) -> dict:
    now = now or pd.Timestamp.now(tz=ET)
    go = pd.Timestamp(state["go_live"])
    computed, open_ = run_all(sleeves, frames, state["risk"], entries_from=go)

    # Append-only ledger: once a trade is booked it is never recomputed, even
    # if a later download fills in a bar Yahoo had dropped (it does drop some).
    ledger = pd.read_csv(LEDGER) if LEDGER.exists() else pd.DataFrame(columns=computed.columns)
    for c in ("entry_time", "exit_time"):
        if len(ledger):
            ledger[c] = pd.to_datetime(ledger[c], utc=True).dt.tz_convert(ET)
    if len(computed):
        cutoff = ledger["exit_time"].max() if len(ledger) else None
        new = computed if cutoff is None else computed[computed["exit_time"] > cutoff]
        if len(new):
            ledger = pd.concat([ledger, new], ignore_index=True) if len(ledger) else new.copy()
            PAPER_DIR.mkdir(exist_ok=True)
            ledger.to_csv(LEDGER, index=False)
    trades = ledger.reset_index(drop=True)
    if len(trades):
        trades["pnl"] = trades["pnl"].astype(float)
        trades["r"] = trades["r"].astype(float)
        trades["costs"] = trades["costs"].astype(float)
    unreal = sum(p["pnl"] for p in open_)
    realized = float(trades["pnl"].sum()) if len(trades) else 0.0
    last_bar = max(df.index[-1] for df in frames.values())
    daily = stats.daily_pnl(trades, go, max(now, go)) if len(trades) else pd.Series(dtype=float)
    summ = stats.summary(trades, daily) if len(trades) else {"n": 0}

    # append a mark-to-market snapshot once per completed bar
    PAPER_DIR.mkdir(exist_ok=True)
    row = {"time": last_bar.isoformat(), "realized": round(realized, 2), "unrealized": round(unreal, 2),
           "equity": round(realized + unreal, 2), "open": len(open_), "closed": int(len(trades))}
    log = pd.read_csv(LOG) if LOG.exists() else pd.DataFrame(columns=list(row))
    if log.empty or log["time"].iloc[-1] != row["time"]:
        log = pd.concat([log, pd.DataFrame([row])], ignore_index=True)
        log.to_csv(LOG, index=False)

    tl = trades.copy()
    for c in ("entry_time", "exit_time"):
        if len(tl):
            tl[c] = tl[c].dt.strftime("%Y-%m-%d %H:%M")
    return {
        "go_live": go.isoformat(), "updated": now.isoformat(), "last_bar": last_bar.isoformat(),
        "realized": realized, "unrealized": unreal, "equity": realized + unreal,
        "summary": summ, "open": open_, "trades": tl.to_dict("records")[::-1],
        "curve": {"t": log["time"].tolist(), "equity": log["equity"].astype(float).tolist()},
        "prices": {k: float(df["close"].iloc[-1]) for k, df in frames.items()},
    }
