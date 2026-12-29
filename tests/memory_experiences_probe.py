"""The trader's experience at its decisions, on the live record, read-only.

Run in the instance's image with its home mounted (the transcripts, broker.db,
control.db and the situations state are read there, never written):

    docker --context colima-ib run --rm -i --network host -v "$HOME/smallcaps:/home/aitrader" \
        smallcaps:latest python3 - < tests/memory_experiences_probe.py

For each case it rebuilds what the memory service had at a moment the trader
decided (the trades closed before it, their experiences and counts, in a
throwaway store) and prints what the gate would hold its call with then:
the count of how that decision has gone, and the one closest past trade.

    FRVO-20261216165001, 16:57:25 UTC, holding: a second before it raised its
        stop to 16.24, under the entry, into the chop; shaken out, the stock
        back at 16.33 two minutes later. The block must hold the count of
        stops raised while under the entry.
    SKIL-20261216145515, at its entry: 19 hours after it wrote down NWGL's
        lesson (a stop inside the noise). The block must hold the count of
        its entries by how it entered.

The closest past trade each time is printed and named, not asserted: recall
separates the trader's trades weakly (cosines 0.73-0.83), and which one comes
first is what this shows.
"""

import json
import os
import sqlite3
import sys
import tempfile
from datetime import timedelta

from aimemory import MemorySystem

from aitrader.broker import config as broker_config
from aitrader.memory import config, service, transcript
from aitrader.memory.experiences import STOP_UNDER, Experiences, moment, own_texts
from aitrader.memory.situations import Situations

FAILED = 0


def check(label, ok, detail=""):
    global FAILED
    FAILED += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"\n      {detail}" if detail and not ok else ""))


def readonly(path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def rows_before(at):
    """The transcript rows of the session that was running at `at`, up to it."""
    root = os.path.expanduser("~/.claude/projects")
    best = []
    for folder in os.listdir(root):
        for name in os.listdir(os.path.join(root, folder)):
            if not name.endswith(".jsonl"):
                continue
            rows = transcript.read(os.path.join(root, folder, name))
            stamped = [r for r in rows if r.get("timestamp")]
            if stamped and moment(stamped[0]["timestamp"]) <= at <= moment(stamped[-1]["timestamp"]):
                best = [r for r in rows if not r.get("timestamp") or moment(r["timestamp"]) <= at]
    return best


def case(name, trips, features, tasks, manages, sits, at, symbol, kind):
    """What the gate would show at `at` on an enter or manage call on `symbol`."""
    print(f"\n=== {name}: {kind} on {symbol} at {at:%Y-%m-%d %H:%M:%S} UTC")
    app = sits.app
    earlier = [dict(t) for t in trips if moment(t["closed"]) < at]
    for t in earlier:
        t["features"] = features.get(t["id"]) or {}
        t["trader"] = app.trader_at(moment(t["opened"]))
    work = tempfile.mkdtemp()
    store = MemorySystem.open(os.path.join(work, "experience.db"), identity="experience")
    exp = Experiences(app, os.path.expanduser("~/.claude/projects"), os.path.join(work, "experiences.json"))
    exp.refresh(store, earlier, features, tasks, now=at, manages=manages)
    sits.records = app.records(earlier)
    # What a quote of the stock tells, as one before the entry would have.
    sits.read_features = {"phase", "price", "gap"}
    service.EXPERIENCES, service.SITUATIONS = exp, sits
    counts = (service.stop_counts(symbol) if kind == "manage"
              else sits.lines([symbol], at=at))
    rows = rows_before(at)
    trip = next((t for t in trips if t["symbol"] == symbol and moment(t["opened"]) <= at + timedelta(minutes=1)
                 and moment(t["closed"]) >= at - timedelta(minutes=1)), None)
    feats = {k: v for k, v in (features.get(trip["id"]) if trip else {}).items() if k in ("phase", "gap", "price")}
    cue = exp.cue(symbol, feats, own_texts(rows))
    if kind == "manage":
        cue = f"Holding {symbol} and moving the stop by hand. {cue}"
    block = store.context(cue, per_read_max=1)
    print(counts)
    print("\nThe closest of your own past trades:\n" + (block.text if block else "  (none)"))
    store.close()
    return counts, (block.text if block else "")


def main():
    cfg = config.load()
    m = cfg["memory"]
    trader_id = (cfg["broker"]["backend"].get("roles") or {}).get("trader")
    broker_db = broker_config.db_path(cfg["broker"])
    sits = Situations(m["situations"], broker_db, cfg["control_db"], trader_id, "",
                      os.path.join(tempfile.mkdtemp(), "situations.json"), "")
    with open(os.path.join(m["state_dir"], "situations.json"), encoding="utf-8") as fh:
        features = json.load(fh)["features"]
    with readonly(broker_db) as db:
        fills = [dict(r) for r in db.execute(
            "SELECT symbol, side, qty, price, fill_time, order_ref, commission, realized_pnl "
            "FROM account_fills WHERE client_id = ? ORDER BY fill_time, exec_id", (trader_id,))]
    trips = sits.app.trips(fills)
    tasks = sits.tasks({i for t in trips for i in t["tasks"]})
    with readonly(cfg["control_db"]) as db:
        manages = []
        for row in db.execute("SELECT created, body FROM tasks WHERE kind = 'manage'"):
            b = json.loads(row["body"])
            manages.append((moment(row["created"]), str((b.get("contract_shown") or {}).get("symbol") or "").upper(),
                            (b.get("exits") or {}).get("stop_loss")))

    frvo = moment("2026-12-16T16:57:25+00:00")
    counts, closest = case("FRVO's stop raise", trips, features, tasks, manages, sits, frvo, "FRVO", "manage")
    check("FRVO: the count of stops raised while under the entry is in front of it", STOP_UNDER in counts, counts)
    print(f"      the closest trade {'is one where it raised a stop under the entry' if 'under the entry' in closest else 'is not about a stop raised under the entry'}")

    skil = next(t for t in trips if t["id"] == "SKIL-20261216145515")
    counts, closest = case("SKIL's entry", trips, features, tasks, manages, sits,
                           moment(skil["opened"]) - timedelta(seconds=80), "SKIL", "enter")
    check("SKIL: its entries by how it entered are in front of it", "closed trades entered" in counts, counts)
    print(f"      the closest trade {'is NWGL-20261215195007' if 'NWGL 2026-12-15 19:50' in closest else 'is not NWGL-20261215195007'}")
    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
