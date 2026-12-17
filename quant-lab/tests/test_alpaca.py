"""Alpaca connector safeguards, against a fake Alpaca (no network)."""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import alpaca_bridge as ab  # noqa: E402


class FakeAlpaca:
    def __init__(self, position=None, open_orders=()):
        self.position, self.open_orders, self.sent = position, list(open_orders), []

    def __call__(self, method, path, body=None):
        if path == "/v2/clock":
            close = datetime.now(ab.ET) + timedelta(minutes=10)
            return {"is_open": True, "next_close": close.isoformat()}
        if path.startswith("/v2/orders?status=open"):
            return self.open_orders
        if path == "/v2/positions":
            return [self.position] if self.position else []
        if path == "/v2/account":
            return {"cash": "100000"}
        if method in ("POST", "DELETE"):
            self.sent.append((method, path, body))
            return {"id": "o1", "status": "accepted"}
        if path.startswith("/v2/orders/"):
            return {"status": "filled", "filled_qty": "0.07", "filled_avg_price": "600"}
        raise AssertionError(path)


def setup(tmp, monkey_state, fake, sig):
    ab.DIR, ab.STATE, ab.LOG = tmp, tmp / "state.json", tmp / "orders.csv"
    ab.STATE.write_text(json.dumps(monkey_state))
    ab._req = fake
    ab.live_signal = lambda: sig


SIG = {"date": "x", "price": 600.0, "rsi2": 50.0, "above_sma200": True, "buy": False, "sell": False}


def test_buy_uses_budget_only(tmp_path):
    f = FakeAlpaca()
    setup(tmp_path, {"budget": 50.0}, f, dict(SIG, buy=True, rsi2=5.0))
    ab.cmd_sync(dry=False)
    (m, path, body), = f.sent
    assert m == "POST" and body["notional"] == "50.0" and body["symbol"] == "QQQ"


def test_no_duplicate_order(tmp_path):
    f = FakeAlpaca(open_orders=[{"id": "x"}])
    setup(tmp_path, {"budget": 50.0}, f, dict(SIG, buy=True, rsi2=5.0))
    ab.cmd_sync(dry=False)
    assert f.sent == []


def test_kill_switch_sells_and_halts(tmp_path):
    f = FakeAlpaca(position={"symbol": "QQQ", "qty": "0.07", "market_value": "39.00"})
    setup(tmp_path, {"budget": 50.0}, f, SIG)          # no sell signal, but value < $40
    ab.cmd_sync(dry=False)
    assert f.sent and f.sent[0][0] == "DELETE"
    st = json.loads(ab.STATE.read_text())
    assert "halted" in st
    f.sent.clear()
    ab.cmd_sync(dry=False)                               # halted: nothing more is sent
    assert f.sent == []


def test_budget_follows_real_fill(tmp_path):
    f = FakeAlpaca(position={"symbol": "QQQ", "qty": "0.07", "market_value": "45.00"})
    setup(tmp_path, {"budget": 50.0}, f, dict(SIG, sell=True, rsi2=80.0))
    ab.cmd_sync(dry=False)
    st = ab.settle_pending(json.loads(ab.STATE.read_text()))
    assert st["budget"] == 42.0 and "pending_sell" not in st      # 0.07 * 600 from the fill
