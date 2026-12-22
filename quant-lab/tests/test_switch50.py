"""switch50: starts in cash at $50, never rewrites a recorded day, and cannot reach a broker."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import switch50  # noqa: E402
from cash50 import daily  # noqa: E402


def test_replay_starts_fresh_and_adds_up():
    df = daily(refresh=False)
    df = df[df.index <= "2026-12-16"]
    rows = switch50.replay(df, "2023-06-01")
    assert rows[0]["date"] == "2023-06-01" and rows[0]["holds_qqq"] == 1        # an uptrend: it buys at the first close
    assert float(rows[0]["equity"]) == 49.99                                    # $50 less one 2 bp cost, no earlier gains
    c = df.close
    grew = c["2023-06-02"] / c["2023-06-01"]
    assert float(rows[1]["equity"]) == pytest.approx(50 * (1 - 0.0002) * grew, abs=0.02)
    cut = switch50.replay(df[df.index <= "2025-01-31"], "2023-06-01")
    assert cut == rows[:len(cut)]                                               # later data never changes earlier days


def test_recorded_days_are_kept():
    a = {"date": "2026-12-22", "holds_qqq": 0, "equity": "50.00"}
    b = {"date": "2026-12-23", "holds_qqq": 1, "equity": "49.99"}
    assert switch50.merge([a], [a, b]) == ([b], [])
    assert switch50.merge([dict(a, equity="51.00")], [a, b]) == ([b], ["2026-12-22"])


def test_no_broker_code():
    src = (ROOT / "switch50.py").read_text()
    assert "alpaca_bridge" not in src and "urllib" not in src and "http" not in src
