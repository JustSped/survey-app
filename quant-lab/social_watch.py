#!/usr/bin/env python3
"""Live social-media pulse for Nasdaq and gold from StockTwits (free public API).

Two kinds of output lines, built to keep a chat readable:
  [ALERT]  a new post from a big account (>= --alert-followers) that mentions something
           newsworthy (Fed, CPI, earnings, tariffs, halts, 'breaking', ...), the moment it appears
  [PULSE]  every --pulse minutes per market: post count, bullish/bearish split
           (self-tagged by authors), and the two most-followed posts

Posts are opinions, not facts, and never change a trading decision here
(the strategy rules are frozen).

  python social_watch.py                 # run forever
  python social_watch.py --once          # one poll + one pulse, then exit
"""
import argparse
import html
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
MARKETS = {"NASDAQ": ("QQQ", "NQ_F"), "GOLD": ("GLD", "GC_F")}
URL = "https://api.stocktwits.com/api/2/streams/symbol/{sym}.json"
# Promotions (signal sellers, chat-room ads) and ticker-only posts carry no information.
import re
SPAM = re.compile(r"discord|telegram|join (us|my|our|now)|subscribe|notif|nofitcat|link in bio|free trial|dm me|"
                  r"sign ?up|whatsapp|win rate|weeks? profitable|weeks in profit|alerts? service|#pivotgroup|our (plays|picks|alerts|trades|wires?|signals|calls)|premarket .{0,10}wires?|enjoying our", re.I)

NEWS = re.compile(r"\bbreaking\b|\bjust in\b|\bfed\b|fomc|powell|rate (cut|hike)|\bcpi\b|\bppi\b|inflation|"
                  r"jobs report|payrolls|\bnfp\b|unemployment|\bgdp\b|earnings|guidance|\beps\b|revenue|tariff|"
                  r"sanction|halt(ed)?\b|circuit breaker|downgrade|upgrade|(?-i:\bSEC\b|\bDOJ\b)|antitrust|lawsuit|"
                  r"testimony|treasury|yields?\b|central bank|war\b|strike[sd]?\b|ceasefire|default", re.I)


def is_news(body: str) -> bool:
    return bool(NEWS.search(body))


def is_noise(body: str) -> bool:
    text = re.sub(r"\$[A-Za-z_.]+|https?://\S+|#\S+", "", body).strip()
    return bool(SPAM.search(body)) or len(text) < 15


def fetch(sym, since=None):
    url = URL.format(sym=sym) + (f"?since={since}" if since else "")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (quant-lab research)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r).get("messages", [])


def parse(m):
    user = m.get("user") or {}
    sent = ((m.get("entities") or {}).get("sentiment") or {}) or {}
    t = datetime.strptime(m["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(ET)
    body = " ".join(html.unescape(str(m.get("body", ""))).split())
    return {"id": m["id"], "time": t, "user": user.get("username", "?"),
            "followers": int(user.get("followers") or 0), "sentiment": sent.get("basic"),
            "body": body[:220] + ("…" if len(body) > 220 else "")}


def line(kind, market, p):
    tag = f" [{p['sentiment']}]" if p["sentiment"] else ""
    return f"[{kind} {market}] {p['time']:%H:%M} ET @{p['user']} ({p['followers']:,} followers){tag}: {p['body']}"


def pulse(market, posts, minutes):
    if not posts:
        return f"[PULSE {market}] last {minutes} min: no new posts"
    bull = sum(p["sentiment"] == "Bullish" for p in posts)
    bear = sum(p["sentiment"] == "Bearish" for p in posts)
    tagged = bull + bear
    mood = f"{bull} bullish / {bear} bearish" + (f" ({100 * bull / tagged:.0f}% bull)" if tagged else "")
    top = sorted(posts, key=lambda p: -p["followers"])[:2]
    head = f"[PULSE {market}] last {minutes} min: {len(posts)} posts, {mood}"
    return "\n".join([head] + ["   " + line("top", market, p)[len(f'[top {market}] '):] for p in top])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=int, default=120, help="seconds between polls (4 symbols; stay under ~200 req/h)")
    ap.add_argument("--pulse", type=int, default=10, help="minutes between pulse summaries")
    ap.add_argument("--alert-followers", type=int, default=10_000)
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()

    since = {}                     # symbol -> newest message id seen
    seen = set()
    bucket = {m: [] for m in MARKETS}
    first = True
    last_pulse = time.time()
    while True:
        for market, syms in MARKETS.items():
            for sym in syms:
                try:
                    msgs = fetch(sym, since.get(sym))
                except Exception as e:
                    print(f"[social] fetch failed for {sym}: {e}", file=sys.stderr, flush=True)
                    continue
                for m in msgs:
                    since[sym] = max(since.get(sym, 0), m["id"])
                    if m["id"] in seen:
                        continue
                    seen.add(m["id"])
                    p = parse(m)
                    if is_noise(p["body"]):
                        continue
                    if first and not a.once:
                        continue   # don't replay the backlog on start
                    bucket[market].append(p)
                    if p["followers"] >= a.alert_followers and is_news(p["body"]):
                        print(line("ALERT", market, p), flush=True)
        first = False
        if a.once or time.time() - last_pulse >= a.pulse * 60:
            for market in MARKETS:
                print(pulse(market, bucket[market], a.pulse), flush=True)
                bucket[market] = []
            last_pulse = time.time()
            if a.once:
                return
        time.sleep(a.every)


if __name__ == "__main__":
    main()
