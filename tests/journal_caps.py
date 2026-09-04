#!/usr/bin/env python3
"""`journal_read` must not be able to blow up the call that reads it.

    python3 tests/journal_caps.py

A journal body is the agent's own prose and has no natural size. On itrader a
`journal_read(limit=20)` returned **97,861 characters across 165 lines** and the
call was REFUSED — so at the top of the cycle, the step where the agent recovers
what it was thinking and waiting for, it got an error and no journal at all.

This is the same failure class as `get_bars`' 80-calendar-day default, which
killed a session: a tool whose output size is set by data rather than by a cap.

Exercises the capping directly, with no MCP server and no model.
"""

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def load_cap_entries():
    """Import the helper without starting the MCP server."""
    import importlib
    mod = importlib.import_module("aitrader.mcp.journal_server")
    return mod


def main():
    mod = load_cap_entries()
    cap_entries, BODY_CAP, TOTAL_CAP = mod.cap_entries, mod.BODY_CAP, mod.TOTAL_CAP

    print("\nthe real shape of the failure — 20 page-length reconcile entries:")
    big = [{"id": i, "ts": "2026-09-04T00:00:00Z", "kind": "reconcile",
            "symbol": None, "body": "x" * 4900, "tags": None} for i in range(20)]
    raw_total = sum(len(e["body"]) for e in big)
    kept, notice = cap_entries(big)
    out_total = sum(len(e["body"]) for e in kept)
    check("the uncapped payload really is ~98k", raw_total > 90000, f"{raw_total}")
    check("capped output fits the total budget", out_total <= TOTAL_CAP,
          f"{out_total} <= {TOTAL_CAP}")
    check("a notice is returned, never silent truncation", bool(notice))
    check("the notice says how to read one in full", "limit=1" in (notice or ""))

    print("\ntruncation is stated on the entry, not hidden:")
    cut = [e for e in kept if e.get("truncated")]
    check("truncated entries are flagged", bool(cut), f"{len(cut)} of {len(kept)}")
    check("and carry their real length",
          all(e.get("full_length") == 4900 for e in cut))
    check("no body exceeds the per-entry cap",
          all(len(e["body"]) <= BODY_CAP for e in kept),
          str(max(len(e["body"]) for e in kept)))

    print("\nnewest-first is preserved — the recent entries are the ones kept:")
    check("the first entry survived", kept and kept[0]["id"] == 0)
    check("ids stay in the order they arrived",
          [e["id"] for e in kept] == sorted(e["id"] for e in kept))

    print("\nsmall results are untouched — no cost when there is nothing to cap:")
    small = [{"id": 1, "body": "short note", "kind": "note"}]
    kept2, notice2 = cap_entries(small)
    check("body unchanged", kept2[0]["body"] == "short note")
    check("no truncated flag invented", "truncated" not in kept2[0])
    check("no notice when nothing was dropped", notice2 is None)

    print("\nedges:")
    kept3, notice3 = cap_entries([])
    check("empty input is empty output", kept3 == [] and notice3 is None)
    kept4, _ = cap_entries([{"id": 1, "kind": "note"}])
    check("a row with no body does not crash", kept4[0]["id"] == 1)
    kept5, _ = cap_entries([{"id": 1, "body": None}])
    check("a NULL body does not crash", kept5[0]["id"] == 1)

    print("\nthe caller does not get its input mutated:")
    original = {"id": 9, "body": "y" * 5000, "kind": "reconcile"}
    cap_entries([original])
    check("the source row still holds its full body", len(original["body"]) == 5000)

    print("\nboth readers are capped, not just one:")
    src = open(os.path.join(REPO, "aitrader/mcp/journal_server.py"),
               encoding="utf-8").read()
    check("journal_read caps", src.count("cap_entries(entries)") >= 2,
          f"{src.count('cap_entries(entries)')} call sites")
    check("the default limit came down from 50",
          "def journal_read(limit: int = 20" in src)
    check("journal_search default too",
          "def journal_search(query: str, limit: int = 20" in src)

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
