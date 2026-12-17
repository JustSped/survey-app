#!/usr/bin/env python3
"""Grok <-> Claude bridge.

Grok (xAI API with its live X search tool) is the eyes on X. This script asks it
for a structured read of what X is saying about Nasdaq and gold right now, then
does the checking Grok can't do for itself:
  * every event must cite an x.com post URL, or it's flagged UNSOURCED
  * Grok's mood is compared with the actual price move (Yahoo 5-minute bars);
    a bullish read on a falling market (or vice versa) is flagged CHECK
  * every reading is appended to research/grok_log.csv together with the price,
    so we can later measure whether Grok's mood predicted anything (it is NOT
    used for trading: the paper-trading rules are frozen)

Usage
  python grok_bridge.py watch [--every 15]      # one line per market every N minutes
  python grok_bridge.py once                    # one reading per market
  python grok_bridge.py ask "what is X saying about Micron earnings?"

The API key is injected by the session's network proxy for api.x.ai; the
placeholder below is only there because the request needs an Authorization header.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "research" / "grok_log.csv"
ET = ZoneInfo("America/New_York")
API = "https://api.x.ai/v1"
KEY = os.environ.get("XAI_API_KEY", "xai-placeholder-injected-by-proxy")
MODEL = os.environ.get("GROK_MODEL", "")          # empty = pick the newest grok model the key can use
MARKETS = {
    "NASDAQ": {"yahoo": "NQ=F", "topic": "Nasdaq-100 / Nasdaq futures ($NQ, $NQ_F, $QQQ, $NDX) and big tech moving it"},
    "GOLD": {"yahoo": "GC=F", "topic": "gold price / gold futures ($GC_F, $GLD, XAUUSD), the Fed, real yields and the dollar as they affect gold"},
}
SCHEMA = ('Reply with ONLY a JSON object: {"sentiment": number from -1 (very bearish) to 1 (very bullish), '
          '"confidence": number 0-1, "summary": "one sentence", "events": [{"time": "HH:MM ET", "what": "short", '
          '"url": "https://x.com/<user>/status/<id>"}]}. At most 4 events, newest first. Only include events you '
          'actually found in X posts from the window, each with the post URL. If you found nothing, return '
          'sentiment 0, confidence 0 and an empty events list.')


# ---------- xAI API ----------
def _post(path: str, body: dict) -> dict:
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def _get(path: str) -> dict:
    req = urllib.request.Request(API + path, headers={"Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def pick_model() -> str:
    global MODEL
    if MODEL:
        return MODEL
    ids = [m["id"] for m in _get("/models").get("data", [])]
    grok = sorted([i for i in ids if i.startswith("grok")], reverse=True)
    # prefer a fast general model; fall back to whatever grok model exists
    fast = [i for i in grok if "fast" in i and "code" not in i and "image" not in i and "vision" not in i]
    MODEL = (fast or [i for i in grok if "image" not in i and "vision" not in i] or grok or ["grok-4"])[0]
    return MODEL


def ask_grok(prompt: str, minutes: int | None = None) -> str:
    """Ask Grok with live X search. Tries the Responses API (x_search tool) first,
    then the older chat-completions Live Search parameters."""
    model = pick_model()
    since = (datetime.now(timezone.utc) - timedelta(minutes=minutes)) if minutes else None
    tool = {"type": "x_search"}
    if since:
        tool["from_date"] = since.strftime("%Y-%m-%d")
    try:
        r = _post("/responses", {"model": model, "input": [{"role": "user", "content": prompt}], "tools": [tool]})
        texts = [c.get("text", "") for o in r.get("output", []) if o.get("type") == "message"
                 for c in o.get("content", []) if c.get("type") in ("output_text", "text")]
        if texts:
            return "\n".join(texts)
    except urllib.error.HTTPError as e:
        if e.code not in (400, 404, 422):
            raise
    sp = {"mode": "on", "sources": [{"type": "x"}], "return_citations": True, "max_search_results": 15}
    if since:
        sp["from_date"] = since.strftime("%Y-%m-%d")
    r = _post("/chat/completions", {"model": model, "messages": [{"role": "user", "content": prompt}],
                                    "search_parameters": sp})
    return r["choices"][0]["message"]["content"]


# ---------- Claude's side: checking and logging ----------
def price_move(sym: str, minutes: int) -> tuple[float | None, float | None]:
    """Last price and % change over the window, from Yahoo 5-minute bars."""
    try:
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=5m&range=1d"
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
            res = json.load(r)["chart"]["result"][0]
        pts = [(t, c) for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]) if c is not None]
        last_t, last = pts[-1]
        base = next((c for t, c in reversed(pts) if t <= last_t - minutes * 60), pts[0][1])
        return last, 100 * (last / base - 1)
    except Exception:
        return None, None


def parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in Grok reply: " + text[:200])
    return json.loads(m.group(0))


def reading(market: str, minutes: int) -> list[str]:
    spec = MARKETS[market]
    now = datetime.now(ET)
    prompt = (f"Search X for posts from the last {minutes} minutes (it is now {now:%Y-%m-%d %H:%M} US Eastern) about "
              f"{spec['topic']}. What are traders saying, and did anything market-moving happen? " + SCHEMA)
    out = []
    try:
        d = parse_json(ask_grok(prompt, minutes))
    except Exception as e:
        return [f"[GROK {market}] failed: {e}"]
    s, conf = float(d.get("sentiment", 0)), float(d.get("confidence", 0))
    price, move = price_move(spec["yahoo"], minutes)
    mv = f"{move:+.2f}%" if move is not None else "n/a"
    out.append(f"[GROK {market}] {now:%H:%M} ET mood {s:+.2f} (conf {conf:.1f}) · price {mv} last {minutes}m · {d.get('summary', '')}")
    for ev in d.get("events", [])[:4]:
        url = str(ev.get("url", ""))
        sourced = bool(re.match(r"https?://(x|twitter)\.com/[^/]+/status/\d+", url))
        out.append(f"   {'' if sourced else '[UNSOURCED] '}{ev.get('time', '?')} {ev.get('what', '')} {url}")
    # Claude's cross-check: strong mood against a clear price move in the other direction
    if move is not None and conf >= 0.5 and abs(s) >= 0.4 and abs(move) >= 0.25 and (s > 0) != (move > 0):
        out.append(f"   [CHECK] Grok reads {'bullish' if s > 0 else 'bearish'} but {spec['yahoo']} moved {mv}: "
                   f"X may be reacting late, or the read is off")
    LOG.parent.mkdir(exist_ok=True)
    new = not LOG.exists()
    with LOG.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time_et", "market", "model", "window_min", "sentiment", "confidence", "price", "move_pct",
                        "n_events", "n_unsourced", "summary"])
        evs = d.get("events", [])
        uns = sum(not re.match(r"https?://(x|twitter)\.com/[^/]+/status/\d+", str(e.get("url", ""))) for e in evs)
        w.writerow([now.isoformat(timespec="seconds"), market, MODEL, minutes, s, conf, price, move, len(evs), uns,
                    d.get("summary", "")])
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("watch"); w.add_argument("--every", type=int, default=15, help="minutes")
    sub.add_parser("once")
    q = sub.add_parser("ask"); q.add_argument("question")
    a = ap.parse_args()
    if a.cmd == "ask":
        print(ask_grok(a.question + " Search X for recent posts and cite the post URLs you rely on."))
        return
    while True:
        for m in MARKETS:
            for line in reading(m, a.every if a.cmd == "watch" else 15):
                print(line, flush=True)
        if a.cmd == "once":
            return
        time.sleep(a.every * 60)


if __name__ == "__main__":
    main()
