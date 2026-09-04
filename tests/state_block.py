#!/usr/bin/env python3
"""bin/aitrader-state — the forward half of the session handoff.

ccloop injects `<run-dir>/.ccloop/state.sh` output into every new session's
prompt. aitrader has never shipped one, so that slot has always been empty and
session-start recovery has been entirely prose.

    python3 tests/state_block.py

Runs the real script as a subprocess against temp stores, because that is how
ccloop runs it.
"""

import json
import os
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader import memory_db as M, thesis as T   # noqa: E402

SCRIPT = os.path.join(REPO, "bin", "aitrader-state")
FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def run(db, *extra):
    return subprocess.run([sys.executable, SCRIPT, "--db", db, *extra],
                          capture_output=True, text=True)


def main():
    tmp = tempfile.mkdtemp(prefix="state_block_")
    db = os.path.join(tmp, "memory.db")
    now = "2026-09-03T16:00:00Z"
    conn = M.get_db(db)

    M.thesis_add(conn, now, "NVDA", client_tag="t1", side="buy",
                 setup="Ascending Triangle / 5m",
                 invalidation=T.normalize(182.10, side="buy"),
                 objective=T.normalize(210.0, side="buy", objective=True))
    M.thesis_add(conn, now, "SOL/USD", client_tag="t2", side="buy",
                 invalidation=T.normalize(120.0, side="buy"),
                 horizon_utc="2026-09-20T00:00:00Z")
    M.thesis_note_eval(conn, now, 2, T.CANNOT_EVALUATE, "no quote")
    M.intention_add(conn, now, "watch the 4.20 break on WIF", "price_through",
                    "4.20", symbol="WIF")
    conn.close()

    print("\nthe block a fresh session wakes up with:")
    r = run(db)
    check("no stderr", not r.stderr.strip(), r.stderr.strip()[:160])
    out = r.stdout
    print("\n".join("    " + ln for ln in out.strip().splitlines()))
    print()
    check("names the open theses", "NVDA" in out and "SOL/USD" in out)
    check("carries the invalidation, not just the symbol", "wrong if price <= 182.1" in out)
    check("carries the objective", "worth price >= 210.0" in out)
    check("carries the normalized setup", "ascending-triangle-5m" in out)
    check("carries the horizon", "2026-09-20" in out)
    check("an unreadable check is surfaced, not swallowed",
          "LAST CHECK COULD NOT READ IT" in out)
    check("the waiting-on intention appears with its level",
          "4.20" in out and "price_through" in out)
    check("it disclaims being an instruction", "not instructions" in out)
    check("it points at re-verification", "thesis_check()" in out)
    check("small enough to pay on every session start", len(out) < 1600, f"{len(out)} chars")

    print("nothing committed -> nothing injected (no empty scaffolding):")
    empty = os.path.join(tmp, "empty.db")
    M.get_db(empty).close()
    r = run(empty)
    check("renders an empty block", r.stdout.strip() == "", repr(r.stdout[:40]))

    print("\na resolved thesis drops out:")
    conn = M.get_db(db)
    M.thesis_resolve(conn, now, 1, "invalidated", resolution="broke 182.10")
    conn.close()
    out = run(db).stdout
    check("NVDA is gone", "NVDA" not in out)
    check("SOL/USD remains", "SOL/USD" in out)

    print("\nit must never break a session start:")
    r = run("/nonexistent/dir/memory.db")
    check("bad path exits 0", r.returncode == 0, str(r.returncode))
    check("bad path prints an empty block", r.stdout.strip() == "")

    print("\n--json for the dashboard:")
    r = run(db, "--json")
    try:
        data = json.loads(r.stdout)
        check("valid JSON with the same facts", "theses" in data and len(data["theses"]) == 1)
    except ValueError as exc:
        check("valid JSON with the same facts", False, str(exc))

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
