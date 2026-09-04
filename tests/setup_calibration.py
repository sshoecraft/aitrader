#!/usr/bin/env python3
"""Naming a setup pays it back — the incentive that makes the label worth writing.

    python3 tests/setup_calibration.py

`setup` is optional, and demanding a label would only produce garbage labels. So
the pull has to be endogenous: name one, and the order's own result hands back
how that name has actually resolved for you, plus whatever you already concluded
about it. That costs nothing in the prompt and cannot be skipped.
"""

import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader import memory_db as M, thesis as T   # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def main():
    tmp = tempfile.mkdtemp(prefix="calib_")
    path = os.path.join(tmp, "memory.db")
    real = M.get_db
    M.get_db = lambda p=None, **k: real(path, **k)      # capture() opens its own
    conn = real(path)
    now = "2026-09-10T00:00:00Z"

    print("\na history worth reporting:")
    for i, status in enumerate(("invalidated", "invalidated", "closed",
                                "objective_met", "unfilled")):
        row = M.thesis_add(conn, now, f"SYM{i}", client_tag=f"h{i}", side="buy",
                           setup="five-min breakout",
                           invalidation=T.normalize(1.0, side="buy"))
        M.thesis_resolve(conn, now, row["thesis_id"], status)
    stats = M.setup_stats(conn, "five-min breakout")
    check("five prior calls counted", stats["n"] == 5, str(stats["by_status"]))
    check("unfilled kept as its own bucket", stats["unfilled"] == 1)

    print("\nand a conclusion the agent earned:")
    for i in (1, 2):
        M.decision_write(conn, now, f"d{i}", "NVDA", "buy", now)
        M.decision_resolve(conn, now, f"d{i}", "failed", "invalidation fired")
    ok, why = M.lesson_gate_check(conn, "setup:five-min-breakout", "entry_outcome",
                                  ["d1", "d2"])
    check("the lesson gate is satisfied honestly, not bypassed", ok, str(why))
    M.lesson_create(conn, now, "setup:five-min-breakout",
                    "These break down more often than they run when volume is thin.",
                    "entry_outcome", source_decisions=["d1", "d2"])
    conn.close()

    print("\nnaming the setup on a new order returns both:")
    res = T.capture({"id": "order-1"}, "NVDA", "buy", client_tag="new-1",
                    invalidation=182.10, objective=210.0, setup="Five-Min Breakout")
    th = res["thesis"]
    check("the thesis was recorded", th["recorded"] is True, str(th)[:80])
    check("the label normalized to the SAME key as the history",
          th["setup"] == "five-min-breakout", th["setup"])
    check("its own record comes back", (th.get("setup_record") or {}).get("n") == 6,
          str((th.get("setup_record") or {}).get("by_status")))
    check("including what was concluded about it",
          any("break down more often" in c["text"]
              for c in th.get("what_you_concluded", [])),
          str(th.get("what_you_concluded"))[:70])
    check("the invalidation reads back in plain words",
          th["wrong_if"] == "price <= 182.1", th["wrong_if"])

    print("\nNOT naming one hands back the vocabulary already in use:")
    res2 = T.capture({"id": "order-2"}, "AMD", "buy", client_tag="new-2",
                     invalidation=90.0)
    th2 = res2["thesis"]
    check("no setup record is invented", "setup_record" not in th2)
    check("prior keys are offered instead",
          any(k["setup"] == "five-min-breakout" for k in
              th2.get("setup_keys_you_have_used", [])),
          str(th2.get("setup_keys_you_have_used"))[:70])

    print("\nomitting the invalidation surfaces it, and never refuses the order:")
    res3 = T.capture({"id": "order-3"}, "TSLA", "buy", client_tag="new-3")
    check("nothing recorded", res3["thesis"]["recorded"] is False)
    check("the order result survives untouched", res3["id"] == "order-3")
    nxt = res3["thesis"].get("next", "")
    check("one POSITIVE line naming the field with a bare value",
          "invalidation" in nxt and "182.10" in nxt, nxt[:70])
    check("and no negative example to template off",
          not any(w in nxt.lower() for w in ("don't", "do not", "never", "wrong:")),
          nxt[:70])

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
