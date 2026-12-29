#!/usr/bin/env python3
"""The memory writer on an instance's recorded data, end to end, offline.

    python3 tests/memory_offline.py [HOME ...]        (default: ~/smallcaps ~/aitrader)

For each instance home: its broker.db (and control.db, if it has one) is
copied, read-only, through SQLite's backup API into a temporary directory,
and the writer (aitrader/memory/writer.py) runs over the copy into a real
aimemory store (lexical retrieval: no embedder is loaded, so no model is
downloaded). Nothing in the home is written. Checked:

  - every fill became one memory; every trade that went back to flat became
    a closed-trade memory, and each with a realized P&L an outcome;
  - a second pass writes nothing (the cursors resume), and a new Writer on
    the same state file writes nothing either (a restart);
  - no memory's text holds an order tag or reason the trader wrote, an
    account-looking id, or the words paper, demo or live;
  - a block comes back for a contract the instance traded, searched by its
    own names, and the service's block for it holds only memories that name
    it (or the owner's words);
  - the labeller's reader finds a broker read's result in the instance's
    newest transcript and the trader's reply span after it.
"""

import glob
import json
import os
import re
import sqlite3
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
os.environ["AIMEM_PROCEDURES"] = "0"

from aimemory import MemorySystem  # noqa: E402

from aitrader.memory import service, transcript  # noqa: E402
from aitrader.memory.writer import Writer  # noqa: E402

FAILED = []
FORBIDDEN = re.compile(r"\b(paper|demo|live)\b|\bDU\d{5,}|\bU\d{6,}", re.IGNORECASE)


def check(label, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {label}{('   ' + str(detail)[:300]) if detail != '' else ''}", flush=True)
    if not ok:
        FAILED.append(label)


def snapshot(src, dst):
    with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as a, sqlite3.connect(dst) as b:
        a.backup(b)


def one(home):
    home = os.path.expanduser(home)
    name = os.path.basename(home)
    print(f"\n== {name}")
    work = tempfile.mkdtemp(prefix=f"memory-offline-{name}-")
    broker_db = os.path.join(work, "broker.db")
    snapshot(os.path.join(home, ".local/state/aitrader/broker/broker.db"), broker_db)
    control_src = os.path.join(home, ".local/state/aitrader/control/control.db")
    control_db = None
    if os.path.exists(control_src):
        control_db = os.path.join(work, "control.db")
        snapshot(control_src, control_db)
    mem = MemorySystem.open(os.path.join(work, "memory.db"), identity="trader", with_embedder=False,
                            background=False)
    state = os.path.join(work, "writer.json")
    w = Writer(mem, broker_db, control_db, state)
    wrote = w.poll()
    with sqlite3.connect(broker_db) as db:
        n_fills = db.execute("SELECT COUNT(*) FROM account_fills").fetchone()[0]
        # What the trader wrote: its tags and reasons. The control plane's own
        # tags (cp:<task>:<step>) are code's, not the trader's.
        refs = {r[0] for r in db.execute("SELECT DISTINCT order_ref FROM account_fills WHERE order_ref <> ''")}
        refs |= {r[0] for r in db.execute("SELECT DISTINCT reason FROM orders WHERE reason <> ''")}
        refs = {r for r in refs if not r.startswith("cp:")}
    texts = [m.text for m in mem.all()]
    fills = [t for t in texts if t.startswith(("Bought ", "Sold "))]
    trades = [t for t in texts if t.startswith("Closed a ")]
    with sqlite3.connect(os.path.join(work, "memory.db")) as db:
        outcomes = db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0]
    print(f"wrote {wrote}: {len(fills)} fills, {len(trades)} closed trades, {outcomes} outcomes, "
          f"{len(texts)} live memories in all")
    check("one memory per fill", len(fills) == n_fills, f"{len(fills)} of {n_fills}")
    # A trade that came out at $0 is given no outcome: counted here, so that every other must have one.
    outcomes += sum(1 for t in trades if "; realized +0.00 USD " in t)
    check("an outcome per closed trade with a realized P&L",
          outcomes == sum(1 for t in trades if "realized" in t), f"{outcomes} outcomes")
    check("a second pass writes nothing", w.poll() == 0)
    check("a restart (new Writer, same state) writes nothing", Writer(mem, broker_db, control_db, state).poll() == 0)
    leaked = [t for t in texts if any(r and len(r) > 3 and r in t for r in refs)]
    check("no order tag or reason the trader wrote in any memory", not leaked, leaked[:3])
    bad = [t for t in texts if FORBIDDEN.search(t)]
    check("no paper/demo/live word or account-looking id in any memory", not bad, bad[:3])
    for kind, prefix in (("fill", ("Bought", "Sold")), ("trade", ("Closed",)), ("record", ()),
                         ("rejected", ("The broker rejected",)), ("outage", ("The broker connection", "The broker (")),
                         ("control", ("Control plane",))):
        sample = [t for t in texts if t.startswith(prefix)] if prefix else [t for t in texts if ": " in t
                                                                              and "trades closed since" in t]
        if sample:
            print(f"  {kind:<9} {sample[-1]}")
    if trades:
        symbol = trades[-1].split(" of ", 1)[1].split()[1].rstrip(":,.")
        block = mem.context(symbol, present="")
        check(f"a block comes back for {symbol}", bool(block) and symbol in block.text,
              block.text[:300] if block else None)
        # The service's block holds only memories that name the stock (or the
        # owner's words). Searched by the name alone, it held other stocks'.
        row = {"symbol": symbol, "local_symbol": symbol}
        named = re.compile(rf"\b{re.escape(symbol)}\b", re.IGNORECASE)
        unfiltered = mem.context(service.cue(row), present="", record=False)
        others = [m.text for m in (unfiltered.memories if unfiltered else []) if not named.search(m.text)]
        print(f"  searched by {symbol} alone: {len(others)} memories that do not name it")
        block = service.recall(mem, row)
        strays = [m.text for m in (block.memories if block else [])
                  if not named.search(m.text) and m.kind not in service.MENTION_EXEMPT]
        check(f"the service's block for {symbol} holds only memories that name it", bool(block) and not strays,
              strays[:3] if block else None)
    newest = sorted(glob.glob(os.path.join(home, ".claude/projects/*/*.jsonl")), key=os.path.getmtime)
    for path in reversed(newest[-5:]):
        rows = transcript.read(path)
        reads = [(i, item["id"]) for i, r in enumerate(rows) if r.get("type") == "assistant"
                 for item in (r.get("message") or {}).get("content") or []
                 if isinstance(item, dict) and item.get("type") == "tool_use"
                 and transcript.tool_name_short(item.get("name")) in ("bars", "quote", "contract_details")]
        if not reads:
            continue
        _, use_id = reads[len(reads) // 2]
        at = transcript.result_index(rows, use_id)
        text, args, complete = transcript.reply_span(rows, at) if at is not None else ("", [], False)
        check(f"labeller reads a reply span in {os.path.basename(path)}", at is not None and complete,
              {"result_at": at, "calls": len(args), "text_chars": len(text),
               "present_chars": len(transcript.text(rows[:(at or 0) + 1]))})
        break
    mem.close()


def main():
    homes = sys.argv[1:] or ["~/smallcaps", "~/aitrader"]
    for home in homes:
        one(home)
    print(f"\n{'ALL PASS' if not FAILED else 'FAILED: ' + ', '.join(FAILED)}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
