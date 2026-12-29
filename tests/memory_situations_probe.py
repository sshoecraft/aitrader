"""The trader's records at an entry, on the live record, read-only.

Run in the instance's image with its home mounted (the transcripts, broker.db,
control.db and the situations state are read there, never written):

    docker --context colima-ib run --rm -i --network host -v "$HOME/smallcaps:/home/aitrader" \
        smallcaps:latest python3 - [--at TRIP_ID] < tests/memory_situations_probe.py

It counts the current trader's records from every trade that closed before
--at's entry, as the service had them then, has the service observe the last
quote of the stock the trader read before writing the entry, as the hook
would, and prints the records the gate holds the entry with. It passes when
they hold the trader's
record for the way --at was entered. The case it was written for:
FRVO-20261216165001, entered on a break by a control task when that record
stood at 10 trades, 2 won, -$1,835.92, which no read had ever shown it.
"""

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from datetime import timedelta

from aitrader.broker import config as broker_config
from aitrader.memory import config, transcript
from aitrader.memory.experiences import Transcripts, moment, symbol_of
from aitrader.memory.situations import Situations


def readonly(path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def last_quote(root, symbol, before):
    """The answer of the trader's last quote naming the stock before a moment,
    as the hook was handed it."""
    found = None
    for folder in os.listdir(root):
        for name in os.listdir(os.path.join(root, folder)):
            if not name.endswith(".jsonl"):
                continue
            rows = transcript.read(os.path.join(root, folder, name))
            for row in rows:
                if row.get("type") != "assistant" or not row.get("timestamp"):
                    continue
                at = moment(row["timestamp"])
                if at > before:
                    continue
                for item in (row.get("message") or {}).get("content") or []:
                    if not (isinstance(item, dict) and item.get("type") == "tool_use"
                            and (item.get("name") or "").endswith("broker__quote")):
                        continue
                    contracts = (item.get("input") or {}).get("contracts") or []
                    if symbol not in [symbol_of({"contract": c}) for c in contracts]:
                        continue
                    i = transcript.result_index(rows, item.get("id"))
                    if i is None:
                        continue
                    result = next(c for c in rows[i]["message"]["content"]
                                  if isinstance(c, dict) and c.get("tool_use_id") == item.get("id"))
                    if found is None or at > found[0]:
                        found = (at, result.get("content"))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--at", default="FRVO-20261216165001")
    args = ap.parse_args()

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
    target = next((t for t in trips if t["id"] == args.at), None)
    if target is None:
        print(f"FAIL  no closed trade {args.at}")
        return 1
    at = moment(target["opened"])
    earlier = []
    for t in trips:
        if moment(t["closed"]) >= at:
            continue
        t["features"] = features.get(t["id"]) or sits.app.entry_features(t, tasks, sits.no_bars)
        t["trader"] = sits.app.trader_at(moment(t["opened"]))
        earlier.append(t)
    sits.records = sits.app.records(earlier)
    trader = sits.app.trader_at(at)
    how = sits.app.entry_features(target, tasks, sits.no_bars).get("entry")
    rec = sits.records.get((trader, "entry", how))
    if not how or not rec:
        print(f"FAIL  no record of {trader}'s trades entered {how!r} before {args.at}'s entry")
        return 1
    expected = sits.app.line(trader, "entry", how, rec)
    print(f"{len(earlier)} trades closed before {args.at}'s entry; its entry was {how!r}:\n  {expected}\n")

    root = os.path.expanduser("~/.claude/projects")
    exp = Transcripts(root)
    exp.refresh()
    call = exp.entry_call(target["symbol"], at)
    decided = call[0] if call else at
    quote = last_quote(root, target["symbol"], decided - timedelta(seconds=1))
    if quote is None:
        print(f"FAIL  no quote of {target['symbol']} read before {decided:%H:%M:%S} UTC")
        return 1
    print(f"the last read of {target['symbol']} before the entry: a quote at {quote[0]:%Y-%m-%d %H:%M:%S} UTC\n")
    sits.observe(None, quote[1], at=quote[0])
    block = sits.lines([target["symbol"]], at=decided)
    print("the gate's records at the entry:\n" + (block or "  (nothing)") + "\n")
    ok = expected in block
    print(f"{'PASS' if ok else 'FAIL'}  the record of how {args.at} was entered is in front of the trader at its entry")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
