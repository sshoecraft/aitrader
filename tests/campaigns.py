#!/usr/bin/env python3
"""Campaigns — the layer above one cycle.

    python3 tests/campaigns.py

The property under test is not that a campaign persists. An inherited THEME
persisted too, and ran this book into one complex for three weeks. It is that a
campaign carries a failure condition code checks every cycle, so it is re-won on
current numbers automatically and dies on its own terms when it is not.
"""

import json
import os
import subprocess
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


def counter(key, op, target):
    return {"kind": "counter", "params": {"key": key, "op": op, "target": target,
                                          "source": "world"}}


def main():
    tmp = tempfile.mkdtemp(prefix="campaigns_")
    db = os.path.join(tmp, "memory.db")
    conn = M.get_db(db)
    now = "2026-09-10T00:00:00Z"

    print("\na goal that cannot be shown wrong is refused:")
    try:
        M.campaign_open(conn, now, "get rich", failure=None)
        check("no failure condition -> refused", False)
    except ValueError as exc:
        check("no failure condition -> refused", True, str(exc)[:52])

    print("\na campaign is re-won on current numbers, every check:")
    camp = M.campaign_open(
        conn, now, "Cut energy under 20% of equity",
        failure=counter("energy_pct", ">=", 45),
        success=counter("energy_pct", "<=", 20),
        intent="one driver wearing five tickers stops out as one loss",
        horizon_utc="2026-09-19T20:00:00Z")
    cid = camp["campaign_id"]

    out = T.check_campaigns(conn, now)
    check("with no counter yet it is unreadable, not 'fine'",
          len(out["cannot_evaluate"]) == 1, str(out)[:90])
    check("and it stays open", M.campaign_get(conn, cid)["status"] == "open")

    M.campaign_progress(conn, now, cid, "energy_pct", value=38.0)
    out = T.check_campaigns(conn, now)
    check("at 38% it is open, with its numbers attached", len(out["open"]) == 1)
    check("the block says what would end it",
          out["open"][0]["fails_when"] == "energy_pct >= 45",
          str(out["open"][0].get("fails_when")))

    M.campaign_progress(conn, now, cid, "energy_pct", value=18.5)
    out = T.check_campaigns(conn, now)
    check("crossing its own success number ends it", len(out["succeeded"]) == 1)
    check("status recorded", M.campaign_get(conn, cid)["status"] == "succeeded")
    check("a resolved campaign stops being checked", T.check_campaigns(conn, now)["checked"] == 0)

    print("\nthe failure condition fires on its own, unprompted:")
    bad = M.campaign_open(conn, now, "Press the energy complex",
                          failure=counter("energy_pct", ">=", 45))
    M.campaign_progress(conn, now, bad["campaign_id"], "energy_pct", value=61.0)
    out = T.check_campaigns(conn, now)
    check("abandoned by its own number", len(out["failed"]) == 1, str(out["failed"])[:80])
    check("with the arithmetic that did it",
          "61.0 >= 45" in (out["failed"][0]["detail"] or ""), out["failed"][0]["detail"])

    print("\nfailure beats success, and both beat the horizon:")
    both = M.campaign_open(conn, now, "Ambiguous",
                           failure=counter("x", ">=", 1), success=counter("x", ">=", 1),
                           horizon_utc="2026-01-01T00:00:00Z")
    M.campaign_progress(conn, now, both["campaign_id"], "x", value=5)
    out = T.check_campaigns(conn, now)
    check("resolved as failed, not succeeded or expired", len(out["failed"]) == 1, str(out)[:90])

    stale = M.campaign_open(conn, now, "Ran out of time",
                            failure=counter("y", ">=", 99))
    M.campaign_progress(conn, now, stale["campaign_id"], "y", value=0)
    M.campaign_resolve(conn, now, stale["campaign_id"], "open")   # no-op, still open
    conn.execute("UPDATE campaigns SET horizon_utc = ? WHERE campaign_id = ?",
                 ("2026-09-01T00:00:00Z", stale["campaign_id"]))
    out = T.check_campaigns(conn, now)
    check("a live goal past its own horizon expires", len(out["expired"]) == 1, str(out)[:90])

    print("\ncounters fold in from the theses filed under it — code counts:")
    exp = M.campaign_open(
        conn, now, "Take three of this setup and measure it",
        failure=counter("theses_invalidated", ">=", 3),
        success=counter("theses_total", ">=", 3))
    ecid = exp["campaign_id"]
    for i in range(2):
        M.thesis_add(conn, now, f"SYM{i}", client_tag=f"e{i}", side="buy",
                     campaign_id=ecid, setup="five-min breakout",
                     invalidation=T.normalize(1.0, side="buy"))
    check("two theses -> still short of the goal", len(T.check_campaigns(conn, now)["open"]) >= 1)
    M.thesis_add(conn, now, "SYM2", client_tag="e2", side="buy", campaign_id=ecid,
                 setup="five-min breakout", invalidation=T.normalize(1.0, side="buy"))
    out = T.check_campaigns(conn, now)
    check("the third one completes it with no agent bookkeeping",
          any(c["campaign_id"] == ecid for c in out["succeeded"]), str(out["succeeded"])[:90])
    counts = M.campaign_thesis_counts(conn, ecid)
    check("thesis counts are per-campaign", counts.get("open") == 3, str(counts))

    print("\nprogress deltas never coerce a float to an int:")
    p = M.campaign_open(conn, now, "Accumulate", failure=counter("z", ">=", 999))
    M.campaign_progress(conn, now, p["campaign_id"], "size", delta=1.5)
    M.campaign_progress(conn, now, p["campaign_id"], "size", delta=2.25)
    got = json.loads(M.campaign_get(conn, p["campaign_id"])["progress_json"])["size"]
    check("1.5 + 2.25 == 3.75", got == 3.75, str(got))

    conn.close()

    print("\nthe session-start block leads with the plan:")
    db2 = os.path.join(tmp, "m2.db")
    c2 = M.get_db(db2)
    c = M.campaign_open(c2, now, "Cut energy under 20% of equity",
                        failure=counter("energy_pct", ">=", 45),
                        success=counter("energy_pct", "<=", 20),
                        horizon_utc="2026-09-19T20:00:00Z")
    M.campaign_progress(c2, now, c["campaign_id"], "energy_pct", value=38.0)
    M.thesis_add(c2, now, "XOM", client_tag="x1", side="sell",
                 campaign_id=c["campaign_id"],
                 invalidation=T.normalize(130.0, side="sell"))
    c2.close()
    r = subprocess.run([sys.executable, os.path.join(REPO, "bin", "aitrader-state"),
                        "--db", db2], capture_output=True, text=True)
    out = r.stdout
    check("no stderr", not r.stderr.strip(), r.stderr.strip()[:120])
    check("WORKING TOWARD appears before OPEN THESES",
          "WORKING TOWARD" in out and out.index("WORKING TOWARD") < out.index("OPEN THESES"))
    check("the goal, its abandon number and its progress all appear",
          "Cut energy" in out and "abandon if energy_pct >= 45" in out and "energy_pct=38.0" in out)
    check("still small enough to pay every session start", len(out) < 1600, f"{len(out)} chars")

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
