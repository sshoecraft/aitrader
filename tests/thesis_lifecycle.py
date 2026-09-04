#!/usr/bin/env python3
"""The load-bearing test: a written invalidation must survive a process restart
and still fire.

If a commitment cannot outlive the session that made it, none of the rest of
this matters — the agent relays to a fresh session whenever context fills, and
restarts on every reboot and deploy. So this does not merely close and reopen a
connection: it writes the thesis here, then evaluates it from a **separate
python3 interpreter**, which is what actually happens in production.

    python3 tests/thesis_lifecycle.py

Builds its own temp memory.db. Never touches live data.
"""

import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aitrader import memory_db as M, thesis as T   # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


# Run in a FRESH interpreter: reopen the db, evaluate, resolve if breached.
CHILD = r'''
import sys, json
sys.path.insert(0, {repo!r})
from aitrader import memory_db as M, thesis as T
conn = M.get_db({path!r})
rows = M.theses_open(conn)
out = []
for row in rows:
    cond = json.loads(row["invalidation_json"])
    res = T.evaluate(cond, {world!r})
    M.thesis_note_eval(conn, "NOW", row["thesis_id"], res.state, res.detail)
    if res.state == T.MET:
        M.thesis_resolve(conn, "NOW", row["thesis_id"], "invalidated",
                         resolution=res.detail,
                         price={world!r}.get("price"),
                         bar_t={world!r}.get("now"))
    out.append({{"tag": row["client_tag"], "state": res.state,
                 "setup": row["setup"], "detail": res.detail}})
print(json.dumps(out))
'''


def in_fresh_process(path, world):
    src = CHILD.format(repo=REPO, path=path, world=world)
    proc = subprocess.run([sys.executable, "-c", src], capture_output=True, text=True)
    if proc.returncode != 0:
        return {"error": proc.stderr.strip()[-400:]}
    import json
    return json.loads(proc.stdout)


def main():
    tmp = tempfile.mkdtemp(prefix="thesis_life_")
    path = os.path.join(tmp, "memory.db")
    conn = M.get_db(path)

    print("\nthe agent places an order and commits to where it is wrong:")
    cond = T.normalize(182.10, side="buy")
    row = M.thesis_add(conn, "2026-09-03T14:00:00Z", "NVDA",
                       client_tag="entry_nvda_20260903_1", side="buy",
                       setup="Ascending Triangle / 5m", timeframe="5Min",
                       invalidation=cond,
                       objective=T.normalize(210.0, side="buy", objective=True),
                       structure={"lows": [["2026-09-02T15:00:00Z", 183.4],
                                           ["2026-09-03T13:30:00Z", 186.2]]})
    check("thesis stored", row is not None and row["status"] == "open")
    check("setup normalized mechanically", row["setup"] == "ascending-triangle-5m",
          row["setup"])
    check("opened event written", any(e["kind"] == "opened"
                                      for e in M.thesis_events_for(conn, row["thesis_id"])))

    print("\nidempotent on client_tag (a relaunched agent re-placing its own order):")
    again = M.thesis_add(conn, "2026-09-03T14:05:00Z", "NVDA",
                         client_tag="entry_nvda_20260903_1", side="buy")
    check("same row returned, not a duplicate", again["thesis_id"] == row["thesis_id"])
    check("still exactly one open thesis", len(M.theses_open(conn)) == 1)

    # Everything below runs with THIS process's handle closed.
    conn.close()

    print("\nprice still above the level, evaluated in a FRESH interpreter:")
    out = in_fresh_process(path, {"price": 188.40, "now": "2026-09-03T15:00:00Z"})
    check("child process ran", isinstance(out, list), str(out)[:200])
    if isinstance(out, list):
        check("thesis survived the restart", len(out) == 1)
        check("read back its own setup", out[0]["setup"] == "ascending-triangle-5m")
        check("not invalidated at 188.40", out[0]["state"] == T.UNMET, out[0]["state"])

    print("\nfeed outage — a missing price must NOT read as invalidated:")
    out = in_fresh_process(path, {"now": "2026-09-03T15:30:00Z"})
    if isinstance(out, list) and out:
        check("cannot_evaluate, not met", out[0]["state"] == T.CANNOT_EVALUATE,
              out[0]["state"])
    conn = M.get_db(path)
    check("still open after the outage", len(M.theses_open(conn)) == 1)
    check("the failed read is recorded, not silently dropped",
          M.theses_open(conn)[0]["last_eval_state"] == T.CANNOT_EVALUATE)
    conn.close()

    print("\nprice breaks the level, in another fresh interpreter:")
    out = in_fresh_process(path, {"price": 181.05, "now": "2026-09-03T16:00:00Z"})
    if isinstance(out, list) and out:
        check("invalidation fired after a restart", out[0]["state"] == T.MET,
              out[0]["state"])

    conn = M.get_db(path)
    row = M.thesis_get(conn, client_tag="entry_nvda_20260903_1")
    check("status is invalidated", row["status"] == "invalidated", row["status"])
    check("no longer open", len(M.theses_open(conn)) == 0)
    events = M.thesis_events_for(conn, row["thesis_id"])
    fired = [e for e in events if e["kind"] == "invalidated"]
    check("an invalidated event exists", len(fired) == 1, str(len(fired)))
    check("it recorded the price that caused it", fired and fired[0]["price"] == 181.05,
          str(fired[0]["price"]) if fired else "-")

    print("\nre-running the same bar must not double-fire:")
    M.thesis_event_add(conn, row["thesis_id"], "NOW", "invalidated",
                       price=181.05, bar_t="2026-09-03T16:00:00Z")
    again_events = [e for e in M.thesis_events_for(conn, row["thesis_id"])
                    if e["kind"] == "invalidated"]
    check("still one invalidated event", len(again_events) == 1, str(len(again_events)))

    print("\na resolved thesis cannot be re-resolved:")
    M.thesis_resolve(conn, "NOW", row["thesis_id"], "closed", resolution="should not apply")
    check("status unchanged",
          M.thesis_get(conn, thesis_id=row["thesis_id"])["status"] == "invalidated")

    print("\nan order that never filled is its own bucket, never hidden:")
    dud = M.thesis_add(conn, "NOW", "WIF", client_tag="entry_wif_1", side="buy",
                       setup="ascending triangle / 5m",
                       invalidation=T.normalize(1.0, side="buy"))
    M.thesis_resolve(conn, "NOW", dud["thesis_id"], "unfilled",
                     resolution="order cancelled without a fill")
    stats = M.setup_stats(conn, "ASCENDING-TRIANGLE / 5M")
    check("both theses grouped under one normalized key", stats["n"] == 2, str(stats))
    check("unfilled counted separately", stats["unfilled"] == 1, str(stats["by_status"]))
    check("invalidated counted separately", stats["invalidated"] == 1)

    print("\nthe agent's own vocabulary is handed back:")
    keys = M.setup_keys(conn)
    check("setup key listed with a count",
          any(k["setup"] == "ascending-triangle-5m" and k["n"] == 2 for k in keys),
          str([dict(k) for k in keys]))
    check("an unknown setup returns no stats rather than a fabricated zero",
          M.setup_stats(conn, "never-used")["n"] == 0)

    conn.close()
    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    print(f"temp dir: {tmp}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
