"""Nightly review: each problem is reported, a healthy account is all clear."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from review import problems  # noqa: E402


def test_all_clear():
    assert problems({"budget": 50.0}, {"2026-12-21"}, "2026-12-21", [0.01, -0.02], "") == []


def test_each_problem_is_reported():
    st = {"budget": 39.0, "halted": "below $40", "alert": "sell rejected", "pending_sell": "o1"}
    found = " | ".join(problems(st, set(), "2026-12-21", [-0.12], "1 unpushed commit(s)"))
    for word in ("HALTED", "ALERT", "not been confirmed", "no order step", "GitHub", "lost 12.0%"):
        assert word in found
