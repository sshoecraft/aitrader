"""The gate at the trader's decisions, on the live record, read-only.

Run in the instance's image with its home mounted (the transcripts, broker.db,
control.db, the situations state and the stores are read there, never
written):

    docker --context colima-ib run --rm -i --network host -v "$HOME/smallcaps:/home/aitrader:ro" \
        smallcaps:latest python3 - < tests/memory_decisions_probe.py

For a moment the trader decided, it rebuilds what the memory service had then,
under the instance's own [memory] count_from:
  - the closed trades counted (opened at or after count_from, closed before
    the moment): their records, its stop-move counts, its trades in a stock;
  - the store of experiences as the service has it: every trade written in
    the trader's own words as it closed, counted or not (count_from stops
    the counting, not the recall);
  - the main store, from a snapshot of the live one;
  - its reads of the stock before, observed.
Then it hands the gate the enter (or manage) call the trader made, as the
hook would. Two moments:

    FRVO, task 395, 2026-12-16 19:39:02 UTC: the first minute after
        count_from (19:38). Nothing counted yet: no record, no FRVO trade
        counted. The call is still held, with the trader's past trades in
        its own words, its FRVO trade of that morning among those recalled.
        Made again it goes through; another session's is held again; a
        flatten never is. Its manage call (task 396) is held too.
    OCC, task 408, 2026-12-17 13:37:25 UTC: its re-entry, 26 s after its
        first OCC trade closed (+$361.91). The hold counts the trades since
        count_from: its OCC trade (1, 1 won, +$361.91), and all of them. That
        first trade is in its own words at the hold (written at the hold,
        since the held entry ends its review window), its stop line does not
        contradict itself, and the hold is kept with what the trader wrote
        after it and the past trades it showed. With PROBE_REVIEW set to a
        review loop verdict (JSON, from a cycle's report), the verdict is kept
        once, and shown under the trade it judged at the next hold.
"""

import json
import os
import sqlite3
import sys
import tempfile

from aimemory import MemorySystem

from aitrader.broker import config as broker_config
from aitrader.memory import config, service, transcript
from aitrader.memory.experiences import Experiences, moment
from aitrader.memory.situations import Situations

FAILED = 0


def check(label, ok, detail=""):
    global FAILED
    FAILED += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"\n      {detail}" if detail and not ok else ""))


def calls(short_names, symbol):
    """(timestamp, tool name, input, answer, tool_use_id, transcript path) of
    every call of these tools naming the stock, over every transcript of the
    trader, oldest first."""
    root = os.path.expanduser("~/.claude/projects")
    out = []
    for folder in os.listdir(root):
        for name in os.listdir(os.path.join(root, folder)):
            if not name.endswith(".jsonl"):
                continue
            path = os.path.join(root, folder, name)
            uses = {}
            for r in transcript.read(path):
                for item in (r.get("message") or {}).get("content") or []:
                    if not isinstance(item, dict):
                        continue
                    if item.get("type") == "tool_use" and transcript.tool_name_short(item.get("name")) in short_names \
                            and symbol in json.dumps(item.get("input") or {}):
                        uses[item["id"]] = (r.get("timestamp") or "", item["name"], item.get("input") or {})
                    elif item.get("type") == "tool_result" and item.get("tool_use_id") in uses:
                        at, tool, args = uses.pop(item["tool_use_id"])
                        out.append((at, tool, args, item.get("content"), item["tool_use_id"], path))
    return sorted(out, key=lambda c: c[0])


def task_call(symbol, short, task):
    return next((c for c in calls({short}, symbol) if f'"task": {task}' in json.dumps(c[3])
                 or f'\\"task\\": {task}' in json.dumps(c[3])), None)


def hook_body(call, session):
    at, tool, args, answer, use_id, path = call
    return {"tool_name": tool, "tool_input": args, "session_id": session, "transcript_path": path,
            "tool_use_id": use_id}


class Record:
    """The live record, read once."""

    def __init__(self):
        self.cfg = config.load()
        self.m = self.cfg["memory"]
        self.broker_db = broker_config.db_path(self.cfg["broker"])
        self.trader_id = (self.cfg["broker"]["backend"].get("roles") or {}).get("trader")
        with open(os.path.join(self.m["state_dir"], "situations.json"), encoding="utf-8") as fh:
            self.features = json.load(fh)["features"]
        with sqlite3.connect(f"file:{self.broker_db}?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            self.fills = [dict(r) for r in db.execute(
                "SELECT symbol, side, qty, price, fill_time, order_ref, commission, realized_pnl "
                "FROM account_fills WHERE client_id = ? ORDER BY fill_time, exec_id", (self.trader_id,))]
        with sqlite3.connect(f"file:{self.cfg['control_db']}?mode=ro", uri=True) as db:
            self.manages = []
            for created, body in db.execute("SELECT created, body FROM tasks WHERE kind = 'manage'"):
                b = json.loads(body)
                self.manages.append((moment(created), str((b.get("contract_shown") or {}).get("symbol") or "").upper(),
                                     (b.get("exits") or {}).get("stop_loss")))


def service_at(rec, at, symbol):
    """The memory service as it stood at `at`, its reads of `symbol` observed."""
    work = tempfile.mkdtemp()
    service.BROKER_DB, service.CONTROL_DB = rec.broker_db, rec.cfg["control_db"]
    service.PENDING_PATH = os.path.join(work, "labels.json")
    service.WRITER = type("Writer", (), {"state": {"positions": {}}, "episode": lambda self, i: None})()
    service.HELD.clear()
    service.HOLDS.clear()
    service.REVIEWS.clear()
    service.HOLDS_PATH = os.path.join(work, "holds.json")
    service.REVIEWS_PATH = os.path.join(work, "reviews.json")
    service.clock = lambda: at
    service.LOCAL.review = MemorySystem.open(os.path.join(work, "review.db"), identity="review")
    sits = Situations(rec.m["situations"], rec.broker_db, rec.cfg["control_db"], rec.trader_id, "",
                      os.path.join(work, "situations.json"), "", count_from=rec.m["count_from"])
    closed = [t for t in sits.app.trips(rec.fills) if moment(t["closed"]) < at]
    for t in closed:
        t["features"] = rec.features.get(t["id"]) or {}
        t["trader"] = sits.app.trader_at(moment(t["opened"]))
    counted = sits.counted(closed)
    sits.records, sits.trips = sits.app.records(counted), counted
    current = sits.app.trader_at(at)
    sits.all_trips = [t for t in closed if t["trader"] == current]
    tasks = sits.tasks({i for t in closed for i in t["tasks"]})
    store = MemorySystem.open(os.path.join(work, "experience.db"), identity="experience")
    exp = Experiences(sits.app, os.path.expanduser("~/.claude/projects"), os.path.join(work, "experiences.json"))
    # As the service built it: every trade written as it closed, counted or
    # not; then its stop-move counts, from the counted trades alone.
    exp.refresh(store, closed, rec.features, tasks, now=at, manages=rec.manages)
    exp.refresh(store, counted, rec.features, tasks, now=at, manages=rec.manages)
    service.SITUATIONS, service.EXPERIENCES = sits, exp
    service.LOCAL.experience = store
    main = os.path.join(work, "memory.db")
    with sqlite3.connect(f"file:{config.db_path(rec.m)}?mode=ro", uri=True) as src, sqlite3.connect(main) as dst:
        src.backup(dst)
    service.LOCAL.handle = MemorySystem.open(main, identity=service.IDENTITY)
    day = at.strftime("%Y-%m-%d")
    for when, tool, args, answer, _, _ in calls({"quote", "bars"}, symbol):
        if when.startswith(day) and moment(when) < at:
            sits.observe(args, answer, at=moment(when))
    return sits, counted, store


def close(store):
    store.close()
    service.LOCAL.handle.close()
    service.LOCAL.review.close()


def main():
    """Each case loads its own embedder: run one per process where memory is
    short (`python3 - frvo`, `python3 - occ`); both by default."""
    cases = sys.argv[1:] or ["frvo", "occ", "tklf"]
    rec = Record()
    print(f"count_from: {rec.m['count_from']}")
    check("the instance sets count_from", rec.m["count_from"] is not None)
    if "frvo" in cases:
        frvo(rec)
    if "occ" in cases:
        occ(rec)
    if "tklf" in cases:
        tklf(rec)
    if "ser" in cases:
        ser(rec)
    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


def frvo(rec):
    """FRVO, the first minute after count_from."""
    enter, manage = task_call("FRVO", "enter", 395), task_call("FRVO", "manage", 396)
    if enter is None or manage is None:
        check("the FRVO enter call of task 395 and manage call of task 396 are in the transcripts", False)
        return
    sits, counted, store = service_at(rec, moment(enter[0]), "FRVO")
    feats = sits.now.get("FRVO", ({}, None))[0]
    check("the reads before the entry told FRVO's price and gap", {"price", "gap"} <= set(feats), feats)
    held = service.gate_for(hook_body(enter, "probe"))
    text = held.get("text") or ""
    print(f"\n=== the gate on FRVO task 395 ({enter[0]}), {len(counted)} trades counted:\n{text}\n")
    check("the enter call is held", held.get("hold") is True, held)
    check("nothing before count_from is counted: no FRVO trade, no record",
          len(counted) == 0 and "Your closed trades in FRVO" not in text and "closed trades in all" not in text,
          [t["id"] for t in counted])
    check("its past trades in its own words still reach it", "The closest of your other past trades" in text)
    print(f"      its FRVO trade of that morning (16:50 UTC) is "
          f"{'among those recalled' if 'FRVO 2026-12-16 16:50 UTC' in text else 'not among those recalled'}")
    check("with the steps before calling again", "Before you call enter on FRVO again:\n1. " in text)
    check("the call made again goes through", service.gate_for(hook_body(enter, "probe")) == {"hold": False})
    check("another session's call is held again", service.gate_for(hook_body(enter, "other")).get("hold") is True)
    flatten = dict(hook_body(enter, "third"), tool_name="mcp__control__flatten")
    check("a flatten call is never held", service.gate_for(flatten) == {"hold": False})
    held = service.gate_for(hook_body(manage, "probe"))
    print(f"\n=== the gate on FRVO task 396 ({manage[0]}):\n{held.get('text')}\n")
    check("the manage call is held", held.get("hold") is True, held)
    close(store)


def occ(rec):
    """OCC, its re-entry the next morning."""
    enter = task_call("OCC", "enter", 408)
    if enter is None:
        check("the OCC enter call of task 408 is in the transcripts", False)
        return
    sits, counted, store = service_at(rec, moment(enter[0]), "OCC")
    held = service.gate_for(hook_body(enter, "probe"))
    text = held.get("text") or ""
    print(f"\n=== the gate on OCC task 408 ({enter[0]}), {len(counted)} trades counted "
          f"({', '.join(t['id'] for t in counted)}):\n{text}\n")
    occ = [t for t in counted if t["symbol"] == "OCC"]
    check("the enter call is held", held.get("hold") is True, held)
    check(f"with its {len(occ)} OCC trade(s) since count_from, counted",
          f"Your closed trades in OCC (counted from your fills): {len(occ)}, "
          f"{sum(t['pnl'] > 0 for t in occ)} won, net +${sum(t['pnl'] for t in occ):,.2f}" in text, occ)
    check(f"with all {len(counted)} trades since count_from, and none before",
          f"closed trades in all: {len(counted)}," in text)
    first = "OCC-20261217130938"
    check(f"{first}, closed 26 s before, is in its own words at the hold, not 'not written yet'",
          bool(service.EXPERIENCES.state["written"].get(first)) and "its experience is not written yet" not in text)
    check("no stop line contradicts itself",
          not any("You moved the stop by hand" in t and "you never moved the stop by hand" in t
                  for t in service.EXPERIENCES.state["written"].values() if t))
    print(f"      the situation-matched trades: "
          f"{'shown' if 'entered in the situation OCC is in now' in text else 'none matched'}")
    hold = service.HOLDS[-1] if service.HOLDS else {}
    check(f"the hold is kept with the trades it showed, {first} among them", first in (hold.get("shown") or []),
          hold)
    # Task 408's call is the one made again after the hold; the live hold was
    # the enter call just before it, and what the trader wrote follows that one.
    held = [c for c in calls({"enter"}, "OCC")
            if c[0] < enter[0] and "Held once by your memory" in json.dumps(c[3])]
    if held and hold:
        hold["tool_use_id"], hold["transcript"] = held[-1][4], held[-1][5]
    service.hold_words_once()
    print(f"      what the trader wrote after the hold: {(hold.get('words') or '')[:300]!r}")
    check("what the trader wrote after the hold is kept with it", bool(hold.get("words")), hold)
    review = os.environ.get("PROBE_REVIEW")
    if review:
        r = json.loads(review)
        check("a review loop verdict is kept", service.keep_review(r) is True)
        check("kept again as it is, it writes nothing", service.keep_review(r) is False)
        again = service.gate_for(hook_body(enter, "after-review")).get("text") or ""
        under = f"The review of it (the review loop's verdict, not your words): {r.get('decision')}: {r.get('verdict')}"
        print(f"\n=== the gate on OCC task 408 again, with the review of {r['trade']} kept:\n{again}\n")
        check(f"the verdict is shown under {r['trade']}, as the review's", under in again)
    close(store)


def tklf(rec):
    """TKLF, 2026-12-18 12:22:26 UTC, a limit with its stop 6.7% away: neither
    OCC trade, entered the same way, was shown, and the search had one line
    about the stock to go on (cycle 31)."""
    enter = next((c for c in calls({"enter"}, "TKLF") if c[0].startswith("2026-12-18T12:22:26")), None)
    if enter is None:
        check("the TKLF enter call held at 12:22:26 is in the transcripts", False)
        return
    sits, counted, store = service_at(rec, moment(enter[0]), "TKLF")
    text = service.gate_for(hook_body(enter, "probe")).get("text") or ""
    print(f"\n=== the gate on TKLF ({enter[0]}):\n{text}\n")
    feats = service.call_features("enter", enter[2], "TKLF")
    print(f"      the call's own features: {feats}; the quote: {sits.quotes.get('TKLF')}")
    check("the call tells its stop's distance", feats.get("stop") == "6-10%", feats)
    matched = text.split("entered in the situation TKLF is in now", 1)
    check("past trades in the same situation are shown", len(matched) == 2)
    check("an OCC trade is among what is shown", "OCC 2026-12-17" in text)
    print(f"      SKIL's last-hour-swing lesson (12-16 19:10) is {'shown' if 'SKIL 2026-12-16 19:10' in text else 'not shown'}")
    check("the owner's general words are not said to be about TKLF",
          "The owner said" not in text.split("What else your memory holds about TKLF", 1)[-1].split("What the owner has said", 1)[0]
          if "What else your memory holds about TKLF" in text else True)
    close(store)


def ser(rec):
    """SER, 2026-12-18 08:45:32 UTC, bought on news the trader had watched fail
    twice hours before (cycle 32). Measures, asserts nothing: which past
    trades the search brings when the cue reaches back 30 minutes, and 12
    hours; LIDR 12-16 15:37's stale-news lesson is the one that bore on it."""
    from datetime import timedelta
    from aitrader.memory import experiences
    enter = next((c for c in calls({"enter"}, "SER") if c[0].startswith("2026-12-18T08:45")), None)
    if enter is None:
        check("the SER enter call held at 08:45 is in the transcripts", False)
        return
    sits, counted, store = service_at(rec, moment(enter[0]), "SER")
    rows = [r for r in transcript.read(enter[5]) if (r.get("timestamp") or "") <= enter[0]]
    feats = dict(sits.now.get("SER", ({}, None))[0])
    feats.update(service.call_features("enter", enter[2], "SER"))
    for hours in (0.5, 12):
        words = experiences.own_texts(rows, timedelta(hours=hours))
        cue = f"{experiences.call_words(enter[2])}. {service.EXPERIENCES.cue('SER', feats, words)}"
        block = store.context(cue, per_read_max=8, record=False)
        found = [str(m.key).split(":", 1)[-1] for m in block.memories] if block else []
        print(f"\n=== SER, a cue reaching back {hours} h ({len(cue)} characters):\n{cue}\n      brings: {found}")
    close(store)


if __name__ == "__main__":
    sys.exit(main())
