#!/usr/bin/env python3
"""Claude's pick: a $50 buy-and-hold yardstick on the Alpaca PAPER account.

$30 SPY (US large companies) + $20 BND (US bonds), bought once and held. It is the
comparison for the $50 RSI(2) test, so it never trades QQQ (the test's fund).

  python benchmark.py buy      # one time only; refuses if already bought
  python benchmark.py status   # current value vs the $50 put in
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alpaca_bridge as ab  # noqa: E402

MIX = {"SPY": 30.0, "BND": 20.0}
FILE = ab.DIR / "benchmark.json"


def buy():
    if FILE.exists():
        sys.exit(f"already bought on {json.loads(FILE.read_text())['bought']}; refusing to buy again")
    if not ab._req("GET", "/v2/clock")["is_open"]:
        sys.exit("market is closed; try during market hours")
    held = {p["symbol"] for p in ab._req("GET", "/v2/positions")}
    if held & set(MIX):
        sys.exit(f"already holding {held & set(MIX)}; refusing")
    orders = {}
    for sym, usd in MIX.items():
        o = ab._req("POST", "/v2/orders", {"symbol": sym, "notional": str(usd), "side": "buy",
                                          "type": "market", "time_in_force": "day"})
        orders[sym] = o["id"]
        print(f"BUY ${usd:.2f} {sym}: order {o['id']} {o['status']}")
    ab.DIR.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps({"bought": datetime.now(ab.ET).isoformat(timespec="seconds"),
                                "mix": MIX, "orders": orders}, indent=1))


def status():
    if not FILE.exists():
        print("benchmark: not bought yet")
        return
    info = json.loads(FILE.read_text())
    pos = {p["symbol"]: p for p in ab._req("GET", "/v2/positions")}
    total, parts = 0.0, []
    for sym, oid in info["orders"].items():
        o = ab._req("GET", f"/v2/orders/{oid}")
        p = pos.get(sym)
        # value only the shares this benchmark bought, in case another sleeve ever holds the same fund
        qty = float(o.get("filled_qty") or 0)
        price = float(p["current_price"]) if p else float(o.get("filled_avg_price") or 0)
        total += qty * price
        parts.append(f"{sym} {qty:.5f} sh @ fill ${float(o.get('filled_avg_price') or 0):.2f} ({o['status']})")
    put_in = sum(info["mix"].values())
    print(f"benchmark ${total:.2f} ({total - put_in:+.2f}, {100 * (total / put_in - 1):+.2f}%) · " + " · ".join(parts))


if __name__ == "__main__":
    {"buy": buy, "status": status}[sys.argv[1] if len(sys.argv) > 1 else "status"]()
