#!/usr/bin/env python3
"""Run the pre-registered $50 cash-account test (research/PLAN.md, Addendum 2)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from long_history import load  # noqa: E402
from quantlab.cash import CashRules, run, buy_hold, metrics  # noqa: E402

PERIODS = {"dev 2005-2019": ("2005-01-01", "2019-12-31"), "check 2020-2026": ("2020-01-01", None),
           "all 2005-2026": ("2005-01-01", None)}
CANDS = {"O": dict(overnight=True, rsi2=False), "R": dict(overnight=False, rsi2=True),
         "O+R": dict(overnight=True, rsi2=True)}


def main():
    out = {}
    for sym in ("QQQ", "GLD"):
        df = load(sym)
        for cost in (0.0001, 0.0002):
            for pname, (a, b) in PERIODS.items():
                for cname, kw in CANDS.items():
                    t, e, _ = run(df, CashRules(cost_side=cost, **kw), a, b)
                    out[f"{sym}|{cost*1e4:.0f}bp|{pname}|{cname}"] = metrics(e, t)
                bh = buy_hold(df, a, b, cost)
                out[f"{sym}|{cost*1e4:.0f}bp|{pname}|buy&hold"] = metrics(bh)
    (ROOT / "research" / "cash50.json").write_text(json.dumps(out, indent=1))
    cols = ["final", "cagr_pct", "max_dd_pct", "worst_year_pct", "losing_years", "years", "sharpe",
            "trades_per_year", "win_pct", "invested_pct"]
    print(f"{'key':45s} " + " ".join(f"{c[:9]:>9s}" for c in cols))
    for k, m in out.items():
        print(f"{k:45s} " + " ".join(f"{str(m.get(c, '')):>9s}" for c in cols))


if __name__ == "__main__":
    main()
