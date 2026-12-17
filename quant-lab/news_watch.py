#!/usr/bin/env python3
"""Live market-news watcher for the markets quant-lab trades (Nasdaq, gold).

Prints one line per NEW headline (Yahoo Finance news feed), filtering out
company press-release wires and off-topic gold-miner announcements, plus a
line whenever a paper account opens or closes a trade. Headlines never change
any trading decision: the strategy rules are frozen.

  python news_watch.py              # watch forever, poll every 90 s
  python news_watch.py --once       # print the current headlines and exit
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FEEDS = {"NASDAQ": (("^IXIC", "QQQ", "NQ=F"), None),
         "GOLD": (("GC=F", "GLD"), re.compile(r"gold|bullion|precious|\bfed\b|federal reserve|rate|dollar|inflation|treasur|yield|silver", re.I))}
WIRES = re.compile(r"globenewswire|newsfile|pr newswire|business wire|accesswire|access newswire|investorshub|mining technology", re.I)
MINER_PR = re.compile(r"drill|project|appoints|engages|acquisition|mine\b|exploration|results from", re.I)
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York")


def fetch(q):
    u = "https://query1.finance.yahoo.com/v1/finance/search?" + urllib.parse.urlencode({"q": q, "newsCount": 15, "quotesCount": 0})
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
        return json.load(r).get("news", [])


def headlines():
    out, seen = [], set()
    for label, (queries, topic) in FEEDS.items():
        for q in queries:
            try:
                items = fetch(q)
            except Exception as e:
                print(f"[news] fetch failed for {q}: {e}", file=sys.stderr)
                continue
            for n in items:
                if n["uuid"] in seen or WIRES.search(n.get("publisher", "")):
                    continue
                if topic and (not topic.search(n["title"]) or MINER_PR.search(n["title"])):
                    continue
                seen.add(n["uuid"])
                out.append((label, n))
    return sorted(out, key=lambda x: x[1]["providerPublishTime"])


def fmt(label, n):
    t = dt.datetime.fromtimestamp(n["providerPublishTime"], ET).strftime("%H:%M ET")
    return f"[{label}] {t} · {n['publisher']} · {n['title']}"


def paper_events(state):
    """New lines in any paper account's append-only ledger, plus open-position changes."""
    out = []
    for f in sorted((ROOT / "paper").rglob("trades.csv")):
        lines = f.read_text().splitlines()[1:]
        k = str(f)
        for line in lines[state.get(k, len(lines)):]:
            c = line.split(",")
            out.append(f"[PAPER {f.parent.name if f.parent.name != 'paper' else 'v1'}] closed {c[0]} {c[1]}: {c[-6]} -> P&L ${c[-5]}")
        state[k] = len(lines)
    for j in sorted((ROOT / "reports").glob("dashboard*.json")):
        try:
            p = json.loads(j.read_text()).get("paper") or {}
        except Exception:
            continue
        key = "open:" + j.name
        ids = sorted(f"{o['model']} {'LONG' if o['side'] > 0 else 'SHORT'} {o['qty']} {o['symbol']} @ {o['entry']}" for o in p.get("open", []))
        prev = state.get(key)
        if prev is not None:
            for o in set(ids) - set(prev):
                out.append(f"[PAPER {p.get('system', j.stem)}] opened {o}")
        state[key] = ids
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--every", type=int, default=90)
    ap.add_argument("--quiet-start", action="store_true", help="don't print the current backlog, only new items")
    a = ap.parse_args()
    shown, pstate = set(), {}
    first = True
    while True:
        for label, n in headlines():
            if n["uuid"] in shown:
                continue
            shown.add(n["uuid"])
            if not (first and a.quiet_start):
                print(fmt(label, n), flush=True)
        for line in paper_events(pstate):
            if not first:
                print(line, flush=True)
        first = False
        if a.once:
            return
        time.sleep(a.every)


if __name__ == "__main__":
    main()
