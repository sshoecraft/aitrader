#!/usr/bin/env python3
"""What the gate reads from a held enter call, broker-free.

    python3 tests/memory_gate_offline.py

The call is TKLF's of 2026-12-18 12:22:26 UTC, as its transcript has it. The
hook sees a call before the tool's types are applied, so the same call with
its prices as text must read the same: an error here lets the entry through
without its memory.
"""

import gc
import json
import logging
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone

from aitrader.memory import service
from aitrader.memory.experiences import call_words
from aitrader.memory.experiences import Experiences
from aitrader.memory.writer import readonly

FAILED = 0
CALL = {"contract": {"symbol": "TKLF"}, "when": ["bid >= 2.7"], "action": "BUY", "quantity": 1500,
        "order_type": "LMT", "limit_price": 2.83, "stop_loss": 2.64, "reason": "TKLF 1H earnings PB LMT"}


def check(label, ok, detail=""):
    global FAILED
    FAILED += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"\n      {detail}" if not ok else ""))


class Seen:
    """What call_features reads of the situations: the app and the quotes."""

    def __init__(self, quotes):
        self.quotes = quotes
        self.app = type("App", (), {"features_of_call": staticmethod(lambda a: {"quoted": "quote_now" in a})})


#: The two notes of 2026-12-18 as the trader saved them, their middles left
#: out: JUNS's own, and 24 minutes later CABO's, which names JUNS in passing.
JUNS_NOTE = ("2026-12-18T17:55:56Z", {
    "name": "juns-midday-lower-highs-runner-pullback-fails",
    "description": "12/18 JUNS (+320% day runner): 350 @4.205 LMT at 11:51 midday after lower highs 4.59/4.56",
    "body": "JUNS 2026-12-18: long 350 at 4.205.\nWhy: midday pullback in a stale mega-runner making lower highs is "
            "distribution, not a base."})
CABO_NOTE = ("2026-12-18T18:19:58Z", {
    "name": "cabo-midday-retest-stop-under-obvious-hl-swept",
    "description": "12/18 CABO (no-news +63% squeeze): 600 @4.02 on 4.00 retest at 12:08; peaked 4.20, faded",
    "body": "CABO 2026-12-18: long 600 at 4.02.\nSame day JUNS lost the same way.\nHow to apply: A stop a few cents "
            "under a visible HL is where the flush stops out."})
#: One note for several trades, as KYNB's and NWGL's of 2026-12-15 share one.
SHARED_NOTE = ("2026-12-18T17:58:00Z", {
    "name": "midday-extended-grinder-entries-fail",
    "description": "midday: HOD breakouts in thin grinders (CABO, JUNS) lost",
    "body": "Why: the breakout volume was thin."})


def kept_texts(*notes, entries=(), again=None):
    """{trade id: its experience} for JUNS's and CABO's trades
    of 2026-12-18, when the trader saved `notes` after JUNS's closed and made
    `entries`, [(time, symbol)], besides the two trades' own. `again`: when a
    second trade in JUNS was opened and closed."""
    trips = [{"id": f"{symbol}-1", "symbol": symbol, "side": "long", "qty": qty, "opened": opened, "closed": closed,
              "entry": entry, "exit": out, "how": ["stop"], "pnl": pnl, "pct": -10.0, "tasks": []}
             for symbol, qty, opened, closed, entry, out, pnl in (
                 ("JUNS", 350, "2026-12-18T16:51:47Z", "2026-12-18T17:55:10Z", 4.205, 3.53, -240.0),
                 ("CABO", 600, "2026-12-18T17:08:53Z", "2026-12-18T18:19:20Z", 4.02, 3.72, -185.0))]
    if again:
        trips.append({**trips[0], "id": "JUNS-2", "opened": again[0], "closed": again[1]})
    calls = [(t["opened"], "enter", {"contract": {"symbol": t["symbol"]}, "action": "BUY"}) for t in trips]
    calls += [(at, "enter", {"contract": {"symbol": symbol}, "action": "BUY"}) for at, symbol in entries]
    calls += [(at, "memory_write", note) for at, note in notes]
    app = type("App", (), {"trader_at": staticmethod(lambda at: "the trader")})
    store = type("Store", (), {"remember": lambda self, text, **kept: None})()
    with tempfile.TemporaryDirectory() as root:
        os.mkdir(os.path.join(root, "project"))
        with open(os.path.join(root, "project", "session.jsonl"), "w", encoding="utf-8") as fh:
            for at, tool, given in calls:
                fh.write(json.dumps({"type": "assistant", "timestamp": at, "message": {"content": [
                    {"type": "tool_use", "name": f"mcp__x__{tool}", "input": given}]}}) + "\n")
        kept = Experiences(app, root, os.path.join(root, "experiences.json"))
        kept.refresh(store, trips, {}, {}, now=datetime(2026, 12, 18, 23, tzinfo=timezone.utc))
    return {t["id"]: kept.state["written"][t["id"]] for t in trips}


def lessons(*notes, entries=()):
    """{symbol: the lesson its experience carries}; see kept_texts."""
    return {trade.split("-")[0]: text.partition("Your lesson after it: ")[2]
            for trade, text in kept_texts(*notes, entries=entries).items()}


def lesson_checks():
    """A closed trade's experience carries the note written about that trade."""
    juns, cabo, shared = "stale mega-runner", "visible HL", "breakout volume was thin"
    got = lessons(JUNS_NOTE, CABO_NOTE)
    check("a trade keeps its own note when a later one names it in passing", juns in got["JUNS"], got)
    check("and the later note is the other trade's", cabo in got["CABO"], got)
    got = lessons(SHARED_NOTE)
    check("a note for several trades serves one it does not name first", shared in got["JUNS"], got)
    got = lessons(JUNS_NOTE, SHARED_NOTE)
    check("but not before the trade's own note", juns in got["JUNS"], got)
    got = lessons(SHARED_NOTE, CABO_NOTE)
    check("and before a note that names it in passing", shared in got["JUNS"], got)
    got = kept_texts(CABO_NOTE)
    check("a note that names it in passing is not its lesson: only what it says of it is shown, as that",
          "Your lesson" not in got["JUNS-1"] and cabo not in got["JUNS-1"]
          and 'In your note on CABO you wrote of it in passing: "Same day JUNS lost the same way."' in got["JUNS-1"], got)
    bullet = ("2026-12-18T18:19:58Z", {**CABO_NOTE[1], "body": "Why: the flush.\n- Contrast: JUNS held. Real news paid."})
    got = kept_texts(bullet)
    check("the whole of a line that names it", '"- Contrast: JUNS held. Real news paid."' in got["JUNS-1"], got)
    later = ("2026-12-18T18:05:00Z", {**JUNS_NOTE[1], "body": "JUNS again.\nWhy: the second writing."})
    got = lessons(JUNS_NOTE, later, CABO_NOTE)
    check("of several about the trade the last is kept", "the second writing" in got["JUNS"], got)
    general = ("2026-12-18T18:05:00Z", {"name": "stop-limit-cushion", "description": "a stop limit's cushion",
                                        "body": "Seen on JUNS.\nWhy: the cushion was wide enough."})
    got = lessons(general, CABO_NOTE)
    check("a note whose headline names no traded stock is about the one its body names",
          "cushion was wide" in got["JUNS"], got)
    # The note saved 2026-12-22 20:44 UTC, two minutes after UAMY closed, its
    # middle left out and UAMY written as JUNS.
    rule = {"name": "owner-rule-no-overnight-small-caps-flat-by-close", "type": "feedback",
            "description": "Owner rule from 2026-12-22, every day: no small caps held overnight; be flat by the 16:00 ET "
                           "close and open nothing that would be held past it",
            "body": "The owner, 2026-12-22: no small caps overnight.\n\n**How to apply:**\n- Be flat in every small cap by "
                    "16:00 ET each trading day.\n\n**What happened that day:** another client (id 80) sold all 2,000 JUNS "
                    "at market at 15:42 ET.",
            "tags": ["owner-rule", "overnight", "flatten", "close"]}
    for label, note in (("the owner's rule", rule), ("one known by its type alone", {**rule, "tags": []}),
                        ("one known by its tag alone", {**rule, "type": "project"}),
                        ("one whose headline names the stock", {**rule, "description": "Owner rule after JUNS: be flat"})):
        got = kept_texts(("2026-12-18T17:57:00Z", note))["JUNS-1"]
        check(f"{label} is not a trade's lesson: what it says of the trade is shown as said in passing",
              "Your lesson" not in got and "Be flat in every" not in got
              and "In your note on the owner's rule you wrote of it in passing: " in got
              and "sold all 2,000 JUNS at market at 15:42 ET." in got, got)
    got = kept_texts(JUNS_NOTE, ("2026-12-18T17:57:00Z", rule))["JUNS-1"]
    check("nor does it take the place of the trade's own note", juns in got and "owner's rule" not in got, got)
    got = lessons(("2026-12-18T17:57:00Z", {**JUNS_NOTE[1], "type": "feedback"}))
    check("the trader's own note on the trade is its lesson when saved as feedback too", juns in got["JUNS"], got)
    # As with XE on 2026-12-21: closed 14:28 UTC, SANA entered 14:37, XE's note
    # saved 14:52. SANA has no closed trade yet, so `traded` does not name it.
    sana = [("2026-12-18T17:55:30Z", "SANA")]
    got = lessons(JUNS_NOTE, entries=sana)
    check("a trade keeps its own note saved after an entry on another stock", juns in got["JUNS"], got)
    got = lessons(JUNS_NOTE, CABO_NOTE, entries=sana)
    check("and not a later one that names it in passing", juns in got["JUNS"], got)
    for label, note in (("another trade's note", CABO_NOTE), ("a note for several trades", SHARED_NOTE),
                        ("a note whose headline does not name it", general)):
        got = lessons(note, entries=sana)
        check(f"after an entry on another stock, {label} is not its lesson", got["JUNS"] == "", got)
    got = lessons(JUNS_NOTE, entries=sana + [("2026-12-18T17:55:40Z", "JUNS")])
    check("nor is a note saved after the stock itself was entered again", got["JUNS"] == "", got)
    late = ("2026-12-18T19:57:00Z", {**JUNS_NOTE[1], "body": "JUNS lost -$240 and again.\n" + JUNS_NOTE[1]["body"]})
    got = lessons(late, entries=sana)
    check("one saved two hours after the close is", juns in got["JUNS"], got)
    got = kept_texts(late, again=("2026-12-18T18:30:00Z", "2026-12-18T19:00:00Z"))
    check("one note after two trades in the stock is the second's lesson, and the first's when it has none",
          "Your lesson after it: " in got["JUNS-2"] and juns in got["JUNS-1"]
          and "Your lesson after your next trade in JUNS: " in got["JUNS-1"], got)
    other = ("2026-12-18T19:57:00Z", JUNS_NOTE[1])
    got = kept_texts(other, again=("2026-12-18T18:30:00Z", "2026-12-18T19:00:00Z"))
    check("but not one that does not give the first's result", juns not in got["JUNS-1"] and juns in got["JUNS-2"], got)
    own = ("2026-12-18T18:00:00Z", {**JUNS_NOTE[1], "body": "Why: its own."})
    got = kept_texts(own, late, again=("2026-12-18T18:30:00Z", "2026-12-18T19:00:00Z"))
    check("not when it has its own", "its own." in got["JUNS-1"] and juns not in got["JUNS-1"], got)
    got = kept_texts(("2026-12-18T18:45:00Z", JUNS_NOTE[1]), again=("2026-12-18T18:30:00Z", "2026-12-18T19:00:00Z"))
    check("one saved while the second is open is not the first's", juns not in got["JUNS-1"], got)


def lesson_kept_from_a_later_list():
    """AIIO, 2026-12-23: the note on it, saved as it closed, gave way two hours
    later to one on three trades whose headline names it first. The notes'
    names and times are the trader's; their texts are shortened."""
    trips = [{"id": f"{symbol}-1", "symbol": symbol, "side": "long", "qty": 100, "opened": opened, "closed": closed,
              "entry": 9.7, "exit": 9.0, "how": ["stop"], "pnl": -70.0, "pct": -7.2, "tasks": []}
             for symbol, opened, closed in (("AIIO", "2026-12-23T11:12:55Z", "2026-12-23T11:14:00Z"),
                                            ("HTCR", "2026-12-23T11:52:41Z", "2026-12-23T11:58:00Z"),
                                            ("NUAI", "2026-12-23T13:11:06Z", "2026-12-23T13:15:00Z"))]
    own = {"name": "aiio-thin-low-float-news-spike-first-pullback-flushed",
           "description": "12/23 AIIO: the first pullback of a thin news spike flushed",
           "body": "Why it lost: the higher lows were inside one spike."}
    several = {"name": "premarket-resting-bids-fill-only-when-buyers-gone-three-losses",
               "description": "12/23 premarket: 3 resting pullback bids on fresh spikes (AIIO, HTCR, NUAI) all filled into "
                              "the drop and stopped",
               "body": "**NUAI trade:** stopped.\nWhy: the bids filled as buyers left."}
    app = type("App", (), {"trader_at": staticmethod(lambda at: "the trader")})
    store = type("Store", (), {"remember": lambda self, text, **kept: None})()

    def told(*notes):
        calls = [(t["opened"], "enter", {"contract": {"symbol": t["symbol"]}, "action": "BUY"}) for t in trips]
        calls += [(at, "memory_write", note) for at, note in notes]
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, "project"))
            with open(os.path.join(root, "project", "session.jsonl"), "w", encoding="utf-8") as fh:
                for at, tool, given in calls:
                    fh.write(json.dumps({"type": "assistant", "timestamp": at, "message": {"content": [
                        {"type": "tool_use", "name": f"mcp__x__{tool}", "input": given}]}}) + "\n")
            kept = Experiences(app, root, os.path.join(root, "experiences.json"))
            kept.refresh(store, trips, {}, {}, now=datetime(2026, 12, 23, 14, tzinfo=timezone.utc))
        return {t["symbol"]: kept.state["written"][t["id"]].partition("Your lesson after it: ")[2] for t in trips}

    first, last = "2026-12-23T11:14:24Z", "2026-12-23T13:17:00Z"
    got = told((first, own), (last, several))
    check("a trade keeps its own note when a later one for several trades names it first",
          "inside one spike" in got["AIIO"] and "buyers left" not in got["AIIO"], got)
    check("and the later one is the lesson of the trade that has no other", "buyers left" in got["NUAI"], got)
    got = told((first, {**own, "description": "12/23 AIIO, then HTCR: thin news spikes flushed"}), (last, several))
    check("a note whose name names only the stock is its own, whatever its description lists",
          "inside one spike" in got["AIIO"], got)
    got = told((last, several))
    check("with no note of its own, the one for several trades that names it first is its lesson",
          "buyers left" in got["AIIO"], got)
    got = told((first, own), ("2026-12-23T11:30:00Z", {**own, "body": "Why: the second writing."}), (last, several))
    check("of several of its own the last is kept", "the second writing" in got["AIIO"], got)


def lessons_in_thinking():
    """SPPL, 2026-12-28: its only lesson was in the trader's thinking, and the
    hold on RFL two minutes later said it had written nothing."""
    lesson = ("The SPPL trade is closed at a $908 loss: I entered too early, two minutes into a pullback, and the stop "
              "was placed correctly.")
    other = "RFL just hit a new high at 1.14, up 29%, and I'm checking its quote, bars and news."
    trip = {"id": "SPPL-1", "symbol": "SPPL", "side": "long", "qty": 4000, "opened": "2026-12-28T12:02:44Z",
            "closed": "2026-12-28T12:04:48Z", "entry": 3.09, "exit": 2.863, "how": ["close"], "pnl": -908.11, "pct": -7.3,
            "tasks": []}
    app = type("App", (), {"trader_at": staticmethod(lambda at: "the trader")})
    store = type("Store", (), {"remember": lambda self, text, **kept: None})()

    def told(*thoughts):
        rows = [("2026-12-28T12:02:43Z", {"type": "tool_use", "name": "mcp__control__enter", "input": {
            "contract": {"symbol": "SPPL"}, "action": "BUY"}})]
        rows += [(at, {"type": "thinking", "thinking": words}) for at, words in thoughts]
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, "project"))
            with open(os.path.join(root, "project", "session.jsonl"), "w", encoding="utf-8") as fh:
                for at, item in rows:
                    fh.write(json.dumps({"type": "assistant", "timestamp": at, "message": {"content": [item]}}) + "\n")
            kept = Experiences(app, root, os.path.join(root, "experiences.json"))
            kept.refresh(store, [trip], {}, {}, now=datetime(2026, 12, 28, 12, 7, 23, tzinfo=timezone.utc),
                         decided_at=datetime(2026, 12, 28, 12, 7, 23, tzinfo=timezone.utc))
        return kept.state["written"]["SPPL-1"]

    text = told(("2026-12-28T12:04:58Z", ""), ("2026-12-28T12:04:58Z", f"{lesson} {other}"))
    check("a lesson written only in its thinking is shown at the next entry",
          f'After it you wrote: "{lesson}"' in text and "You wrote nothing" not in text, text)
    check("and only what it says of that stock", "RFL" not in text, text)
    text = told(("2026-12-28T12:02:24Z", "SPPL ran on a 06:10 release and is now pulling back."),
                ("2026-12-28T12:03:30Z", "SPPL is holding 3.04."))
    check("what it thought before the entry is what it saw", 'What you saw: "SPPL ran on a 06:10 release' in text, text)
    check("and what it thought before the close is no lesson of it", "You wrote nothing about it afterwards." in text, text)


def resolutions_after_a_close():
    """DRTS, CLRB and NUCL, 2026-12-24 and 28: what the trader resolved stood in
    the sentence after the one that names the stock, and was dropped. The words
    on DRTS, CLRB, NUCL, AREC and XRX are the trader's, whole; those on JUNS and
    SPPL are its own shortened or put together; the times are made up."""
    app = type("App", (), {"trader_at": staticmethod(lambda at: "the trader")})
    store = type("Store", (), {"remember": lambda self, text, **kept: None})()

    def told(symbol, *after, before=(), others=()):
        """The experience of a trade in `symbol`, with what was written before
        its entry and after its close. An older text of it is kept already, in
        today's format. `others`: stocks traded besides."""
        trips = [{"id": f"{s}-1", "symbol": s, "side": "long", "qty": 100, "opened": f"2026-12-28T{opened}:00Z",
                  "closed": f"2026-12-28T{closed}:00Z", "entry": 2.0, "exit": 1.9, "how": ["stop"], "pnl": -10.0,
                  "pct": -5.0, "tasks": []}
                 for s, opened, closed in [(symbol, "14:00", "14:30")] + [(s, "10:00", "10:30") for s in others]]
        rows = [(t["opened"], {"type": "tool_use", "name": "mcp__control__enter", "input": {
            "contract": {"symbol": t["symbol"]}, "action": "BUY"}}) for t in trips]
        rows += [(f"2026-12-28T{minute}:00Z", {"type": "thinking", "thinking": words + "\n\n"})
                 for start, said in ((50, before), (91, after))
                 for minute, words in ((f"{13 + (start + n) // 60}:{(start + n) % 60:02d}", w) for n, w in enumerate(said))]
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, "project"))
            with open(os.path.join(root, "project", "session.jsonl"), "w", encoding="utf-8") as fh:
                for at, item in rows:
                    fh.write(json.dumps({"type": "assistant", "timestamp": at, "message": {"content": [item]}}) + "\n")
            path = os.path.join(root, "experiences.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"written": {f"{symbol}-1": "as it was written before"}, "format": 4}, fh)
            kept = Experiences(app, root, path)
            kept.refresh(store, trips, {}, {}, now=datetime(2026, 12, 28, 20, tzinfo=timezone.utc))
        return kept.state["written"][f"{symbol}-1"]

    def quoted(text, start="After it you wrote: "):
        return text.partition(f'{start}"')[2].removesuffix(" You wrote nothing about it afterwards.").removesuffix('"')

    drts = ("DRTS was flushed through the stop, with 1,276 shares sold at 13.28. I'm confirming the rest and reading what "
            "happened.",
            "DRTS is closed at about -$880, leaving the day at -$3,258 (-5.0%) after a stop filled into a thin book. I'm "
            "halving risk per trade, trading only liquid names with tight spreads, and holding off until 10:30 ET.")
    text = told("DRTS", *drts)
    check("what the trader resolved in the sentence after the one that names the stock is kept with the trade",
          quoted(text) == " / ".join(drts), text)
    check("in an experience written before too, its format unchanged", "as it was written before" not in text, text)
    text = told("DRTS", *drts, "AREC is forming higher lows on heavy volume, and rare-earth names are recovering, though "
                "it's 15 minutes early for my 10:30 rule and I'm risking only about $270 against the $880 I lost on DRTS. "
                "I'm setting a small buy order at 1.99 or lower with a stop at 1.89.")
    check("later narration does not cut it off", quoted(text).startswith(" / ".join(drts) + " / AREC is forming"), text)
    clrb = ("CLRB closed at a $560 loss, putting the day at -$2,378 (-3.7%) after three straight premarket momentum losses. "
            "I'm opening no more trades before the regular session and will only watch and take notes until 08:02 ET.")
    gaps = ("Premarket gap-ups are fading: FRSX fell from 7.08 to 5.09, RFL and CLRB are red, and only CRML is still up. I'm "
            "checking POM, ETS, AIOS and UUUU next.")
    text = told("CLRB", clrb, gaps)
    check("CLRB's", quoted(text) == f"{clrb} / {gaps.partition(' I')[0]}", text)
    nucl = ("NUCL's trailing stop triggered: 2,230 sold at 3.30, with 1,770 still filling. I'm checking the rest gets out.",
            "NUCL's position closed for a $200 gain, but a normal dip from 3.41 tripped a stop that was too tight. If I "
            "re-enter, I'll put the stop under a real swing low and wait for a break of the 3.43 high.")
    text = told("NUCL", *nucl)
    check("and NUCL's", quoted(text) == " / ".join(nucl), text)
    xrx = ("XRX dropped straight from 1.85 to 1.78 in under 40 seconds, and the stop is filling at 1.78. I'm confirming the "
           "rest is out and looking for a cause.",
           "XRX closed at a roughly $350 loss because the dip entry fired into a selling burst and my \"ask at or below "
           "1.85\" trigger buys whatever price does, so I'll wait for the low to hold and turn up before buying. The day is "
           "down about $4,150 (-6.4%), and I'm holding CRML at 3.62 with a 3.54 stop until 14:40 ET.")
    text = told("XRX", *xrx)
    check("a lesson kept whole before is not cut off by the narration let in before it",
          quoted(text).endswith("and turn up before buying."), text)

    juns = "JUNS has faded to $3.78, so the trail got me out well."
    text = told("JUNS", f"{juns} JDZG is making a new push at $2.02, up 36%, so I'm reading its tape. It's 08:31 ET.")
    check("a sentence on another stock, never traded, ends it, and what follows that one is not taken up again",
          quoted(text) == juns, text)
    text = told("JUNS", f"{juns} M6E is making a new push. It's 08:31 ET.", others=("M6E",))
    check("so does one on a traded one whose name has a digit", quoted(text) == juns, text)
    both = ("JDZG resembles the JUNS setup, but its $2.32 high is too close to the $2.12 entry for the risk, so I'll wait for "
            "a break above $2.32 toward $2.81.")
    text = told("JUNS", f"{both} It's 08:33 ET, and I'm waiting until 09:00 ET.")
    check("after a sentence that names both, what follows can be about the other: it is left out", quoted(text) == both, text)
    sppl = "SPPL ran on a 06:10 AI-platform release, and is now pulling back."
    more = "I'm checking whether it holds above the 2.92 swing low."
    text = told("SPPL", f"SPPL is out. The AI news and the FDA filing at 06:10 EST moved it. {more}")
    check("an abbreviation is no stock", quoted(text).endswith(more), text)
    text = told("SPPL", before=(f"{sppl} {more}",))
    check("what it saw before an entry is still only what names the stock",
          quoted(text, "What you saw: ") == sppl, text)
    cue = Experiences(app, "", "").cue("SPPL", {}, [f"{sppl} {more}"])
    check("and so is what the search goes by", cue == f"SPPL: {sppl}", cue)


def prior_close_of_reads():
    """CLRB, 2026-12-28: a daily read without regular hours put its after-hours
    close, 1.11, in the place of the quote's prior close, 1.20."""
    from aitrader.memory.situations import Situations
    at = datetime(2026, 12, 28, 12, 21, 54, tzinfo=timezone.utc)
    contract = {"symbol": "CLRB"}

    def answer(close):
        return {"contract": contract, "bars": [{"time": "2026-12-24", "close": close}, {"time": "2026-12-28", "close": 1.31}]}

    def prior(*reads):
        """The prior close the last read's quote carries."""
        seen = object.__new__(Situations)
        seen.prior, seen.quotes, seen.now, seen.read_features, last = {}, {}, {}, set(), []
        seen.app = type("App", (), {"features_now": staticmethod(lambda _, quotes, when: last.append(quotes) or {})})
        for given, got in reads:
            seen.observe(given, got, at)
        return last[-1][-1]["prior_close"]

    quote = ({}, {"contract": contract, "last": 1.309, "prior_close": 1.20})
    daily, regular = ({"bar_size": "1 day"}, answer(1.11)), ({"bar_size": "1 day", "use_rth": True}, answer(1.19))
    check("a daily read without regular hours leaves the quote's prior close", prior(quote, daily) == 1.20)
    check("and alone gives none", prior(daily) is None, prior(daily))
    check("one for regular hours gives it", prior(regular) == 1.19, prior(regular))
    check("given as text too", prior(({"use_rth": "true"}, answer(1.19))) == 1.19)
    check("but not over a quote's", prior(quote, regular) == 1.20, prior(quote, regular))
    check("and a quote's replaces it", prior(regular, quote, daily) == 1.20, prior(regular, quote, daily))


def hindsight_between_the_fills():
    """JUNS and NUCL, 2026-12-24: prices from before the entry and after the
    exit, in the same minutes, were told as "while held". The times of JUNS's
    entry and NUCL's exit and the prices that were wrong are that day's; the
    other times and prices are made up."""
    from types import ModuleType
    from aitrader.memory import situations
    from aitrader.memory.experiences import moment

    def at(clock):
        return moment(f"2026-12-24T{clock}Z")

    def trade(symbol, opened, closed, entry, out):
        return {"id": f"{symbol}-1", "symbol": symbol, "side": "long", "entry": entry, "exit": out,
                "opened": at(opened).isoformat(), "closed": at(closed).isoformat()}

    def bars_of(prints, asked, refuse=False):
        """Situations.bars() over prints [(clock, price)], made into bars as a broker does."""
        def bars(contract, start, end, name):
            asked.append(name)
            count, unit = name.split()
            seconds = int(count) * (1 if unit.startswith("sec") else 60)
            if refuse and seconds < 60:
                raise OSError("nothing under 1 minute")
            found = {}
            for clock, price in prints:
                found.setdefault(at(clock).timestamp() // seconds * seconds, []).append(price)
            rows = [(datetime.fromtimestamp(t, timezone.utc), p) for t, p in sorted(found.items())]
            return [{"time": t.isoformat(), "high": max(p), "low": min(p)} for t, p in rows if start <= t <= end]
        return bars

    juns = trade("JUNS", "13:00:06.518", "13:12:20.4", 3.69, 4.07)
    juns_prints = [("12:45:10", 3.5), ("12:45:40", 3.57), ("13:00:02", 3.60), ("13:00:07", 3.68), ("13:00:15", 3.65),
                   ("13:05:00", 4.2), ("13:12:05", 4.1), ("13:12:22", 4.07), ("13:12:40", 4.3), ("13:20:00", 4.0)]
    nucl = trade("NUCL", "15:17:26.2", "15:30:27.149", 3.27, 3.31)
    nucl_prints = [("15:17:03", 3.15), ("15:17:40", 3.28), ("15:18:20", 3.1813), ("15:25:00", 3.45), ("15:30:10", 3.33),
                   ("15:30:26", 3.30), ("15:30:52", 3.10), ("15:31:30", 3.135), ("15:40:00", 3.2)]
    app = ModuleType("hindsight_app")
    app.moment = moment
    sys.modules["hindsight_app"] = app
    now = at("20:00:00")
    try:
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "situations.json")

            def started():
                return situations.Situations("hindsight_app", None, None, 31, "", path, os.path.join(root, "memory.db"))

            def measured(trip, prints, passes=1, refuse=False):
                """(what is kept of a trade after each pass, the line it gives, the bars asked for)"""
                one, asked, kept = started(), [], []
                one.bars = bars_of(prints, asked, refuse)
                for turn in range(passes):
                    one.look_back(trip, now)
                    kept.append(one.state["hindsight"].get(trip["id"]))
                return kept, Experiences.hindsight_line(None, trip, 3.13, kept[-1]), asked

            (got,), line, asked = measured(nucl, nucl_prints)
            check("what traded after the exit, in its minute, is not the worst while held",
                  got["worst"] == 3.1813 and got["best"] == 3.45, got)
            check("it is in the 30 minutes after", got["after_low"] == 3.10 and got["after_high"] == 3.2, got)
            check("the line gives both", "3.45 at best" in line and "3.181 at worst" in line and "traded 3.1 to 3.2" in line,
                  line)
            check("and says what it leaves out",
                  "for up to 5 seconds at your entry and at your exit only your own prices are counted" in line, line)
            check("one request more reads both minutes", asked == ["1 min", "5 secs"], asked)
            (got,), line, asked = measured(juns, juns_prints)
            check("nor is what traded before the entry, in its minute", got["worst"] == 3.65 and got["best"] == 4.2, got)
            check("the rest of the exit's minute is in the time after", got["after_high"] == 4.3 and got["after_low"] == 4.0,
                  got)
            check("the widest minute before the entry is as it was", got["swing_pct"] == 2.0, got)
            (got,), line, asked = measured({**nucl, "side": "short"}, nucl_prints)
            check("a short's best is the lowest while held", got["best"] == 3.1813 and got["worst"] == 3.45, got)
            late = {**nucl, "closed": at("16:30:27.149").isoformat()}
            (got,), line, asked = measured(late, nucl_prints + [("16:30:10", 3.02), ("16:30:50", 2.9)])
            check("a longer trade's two minutes are read apart", asked == ["1 min", "5 secs", "5 secs"]
                  and got["worst"] == 3.02 and got["after_low"] == 2.9, (got, asked))

            few, asked = started(), []
            few.bars = bars_of(nucl_prints, asked)
            few.asked = [now] * (few.budget_left(now) - 1)
            few.look_back(nucl, now)
            check("nothing is asked past the budget, and no try is lost", asked == []
                  and few.state["hindsight_tries"] == {}, (asked, few.state))

            kept, line, asked = measured(nucl, nucl_prints, passes=situations.GIVE_UP, refuse=True)
            check("without 5-second bars it is tried again, then measured from the 1-minute ones",
                  kept[:-1] == [None] * (situations.GIVE_UP - 1) and kept[-1] is not None, kept)
            check("which leave out the whole minutes of the fills",
                  (kept[-1]["worst"], kept[-1]["best"], kept[-1]["after_low"]) == (3.1813, 3.45, 3.135), kept)
            check("and the line says so", "for up to 60 seconds at your entry" in line, line)
            brief = trade("JUNS", "13:00:06.5", "13:00:40.2", 3.69, 3.66)
            kept, line, asked = measured(brief, juns_prints, passes=situations.GIVE_UP, refuse=True)
            check("a trade inside one minute then has its own two prices",
                  (kept[-1]["best"], kept[-1]["worst"]) == (3.69, 3.66), kept)
            check("a trade no bar covers has none", measured(nucl, juns_prints[:2])[0] == [None])

            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"hindsight": {"JUNS-1": {"best": 4.2, "worst": 3.6}}, "hindsight_tries": {"NUCL-1": 3}}, fh)
            old = started()
            check("what was measured the old way is measured again",
                  old.state["hindsight"] == {} and old.state["hindsight_tries"] == {}, old.state)
            old.bars = bars_of(juns_prints, [])
            old.look_back(juns, now)
            old.save()
            again = started().state["hindsight"]
            check("and what was measured this way is kept", again.get("JUNS-1", {}).get("worst") == 3.65, again)
    finally:
        del sys.modules["hindsight_app"]


def told_at_a_hold():
    """What the gate shows, and what a hold's words label, on trades of its own."""
    def trade(symbol, day, pnl, **features):
        return {"id": f"{symbol}-{day}", "symbol": symbol, "side": "long", "qty": 100, "entry": 2.0, "exit": 2.1,
                "opened": f"2026-12-{day}T14:00:00Z", "closed": f"2026-12-{day}T15:00:00Z", "how": ["stop"], "pnl": pnl,
                "pct": 5.0, "trader": "t", "features": features}
    trips = [trade("OCC", 14, 300.0, gap="a"), trade("SER", 15, -240.0, gap="a"), trade("WYY", 22, -424.0, gap="b"),
             trade("FRVO", 16, -90.0, gap="b"), trade("LAES", 18, -117.0, gap="a")]
    kept = {n: getattr(service, n) for n in ("SITUATIONS", "EXPERIENCES", "HOLDS", "REVIEWS")}
    service.SITUATIONS = type("S", (), {"all_trips": trips, "trips": trips, "state": {}, "app": type(
        "App", (), {"trader_at": staticmethod(lambda at: "t"), "WORDS": {}})})()
    service.EXPERIENCES = type("X", (), {"state": {"written": {}}, "moved": {"FRVO-16", "OCC-14"}})()
    service.HOLDS = [{"symbol": "WYY", "tool": "enter", "at": "2026-12-22T13:59:00+00:00", "done": True,
                      "words": "OCC fits the setup", "shown": ["OCC-14", "SER-15", "LAES-18"]}]
    service.REVIEWS = {"r": {"trade": "WYY-22", "decision": "entry", "at": "1", "verdict": "A bad decision that lost."}}
    try:
        for first in ("WYY-22", "OCC-14"):
            printed = service.Printed()
            order = sorted(trips, key=lambda t: t["id"] != first)
            text = "\n".join(service.shown_trade(t, printed) for t in order)
            check(f"a verdict and the words at a hold are printed once, {first} shown first",
                  text.count("A bad decision that lost.") == 1 and text.count("OCC fits the setup") == 1, text)
            check("and pointed to after that", text.count("you wrote what is quoted above") == 2
                  and "that trade (WYY-22): -$424.00; the review of that entry is above" in text, text)
        # CSBR, 2026-12-21, and UAMY, 2026-12-22: one trade, held at its entry and at a stop change.
        def held(tool, at):
            return {"symbol": "WYY", "tool": tool, "at": f"2026-12-22T{at}+00:00", "done": True, "words": "OCC",
                    "shown": ["OCC-14"]}

        def verdict(decision, at, text):
            return {"trade": "WYY-22", "decision": decision, "at": f"2026-12-22T{at}Z", "verdict": text,
                    "lessons": [{"from": "OCC-14", "lesson": "x", "outcome": "followed"}] if decision == "enter" else []}
        service.REVIEWS = {n: r for n, r in enumerate((
            verdict("enter", "13:59:10", "The entry was sound."), verdict("manage", "14:20:05", "The first raise was early."),
            verdict("manage", "14:50:05", "The second raise was late.")))}
        occ = trips[0]
        for holds, wanted in (([held("enter", "13:59:00")], "the review of that entry: The entry was sound."),
                              ([held("enter", "13:59:00"), held("manage", "14:20:00")],
                               "the review of that stop change: The first raise was early.")):
            service.HOLDS = holds
            text = "\n".join(service.history_lines(occ))
            check(f"after {len(holds)} holds the verdict quoted is the one on that decision",
                  wanted in text and text.count(" raise was ") == len(holds) - 1, text)
            check("and the trade counts once", "followed 1, broke 0" in text
                  and "Where you followed it: 1 trades, net -$424.00" in text, text)
        service.HOLDS = [held("manage", "14:35:00")]
        text = "\n".join(service.history_lines(occ))
        check("a stop change with no verdict of its own quotes none", "the review of" not in text, text)
        service.HOLDS = [held("enter", "13:59:00")]
        printed = service.Printed()
        text = service.shown_trade(occ, printed) + "\n" + service.shown_trade(trips[2], printed)
        check("a trade's other verdicts are still printed after one was quoted", all(
            text.count(v) == 1 for v in ("The entry was sound.", "The first raise was early.", "The second raise was late.")),
              text)
        # The lesson UAMY-20261222183737's review quoted, cut at "just above t..." at two holds of 2026-12-23.
        quoted = ("when a second push fails at the first push's high, raise the stop to entry or under the last higher low "
                  "at once, or sell half there. Put trail_from just above the first high, not 5% above it.")
        service.HOLDS = []
        service.REVIEWS = {"r": {"trade": "WYY-22", "decision": "manage", "at": "1", "verdict": "Late.", "lessons": [
            {"from": "XRX-20261222131134", "lesson": quoted, "outcome": "followed"},
            {"from": "OCC-14", "outcome": "broke"}]}}
        text = service.shown_trade(trips[2])
        check("a lesson a review quotes is printed whole", f'XRX-20261222131134 "{quoted}": followed' in text, text)
        check("and one it gives no words for prints none", 'OCC-14 "": broke' in text, text)
        text, ids = service.moved_trades("UAMY", {"gap": "a"}, set())
        check("a stop change is shown the trades whose stop was moved, the most alike first", ids == ["OCC-14", "FRVO-16"],
              ids)
        text, ids = service.situation_trades("UAMY", {"gap": "a"}, set())
        check("an entry those entered alike, moved or not", ids == ["LAES-18", "SER-15"], ids)
        check("nothing known of the stock, none by situation", service.situation_trades("UAMY", {}, set()) == ("", []))
        # NUCL's hold of 2026-12-24 16:11 UTC: one heading gave both trades what only one of them had.
        service.SITUATIONS.all_trips = [
            trade("JUNS", 23, -528.0, phase="premarket", price="$2-5", stop="3-6%"),
            trade("XRX", 24, -660.0, phase="in the morning session", price="under $2", stop="3-6%")]
        service.SITUATIONS.app.WORDS = {"phase": "opened {}", "price": "priced {}"}
        service.HOLDS = []
        service.REVIEWS = {"r": {"trade": "XRX-24", "decision": "enter", "at": "1", "verdict": "Late."}}
        text, ids = service.situation_trades(
            "NUCL", {"phase": "in the morning session", "price": "$2-5", "stop": "3-6%"}, set())
        check("two trades that share different features are both shown", ids == ["XRX-24", "JUNS-23"], ids)
        heading, *lines = text.split("\n")
        check("the heading names no feature", not any(w in heading for w in ("opened", "priced", "stop")), heading)
        check("under each trade is what it shares, and only that", len(lines) == 5
              and "XRX" in lines[0] and lines[1] == "  It shares with NUCL now: opened in the morning session, stop 3-6%."
              and "JUNS" in lines[3] and lines[4] == "  It shares with NUCL now: priced $2-5, stop 3-6%.", text)
        check("and its review still follows it", len(lines) == 5 and "Late." in lines[2], text)
    finally:
        for name, was in kept.items():
            setattr(service, name, was)
    recalled = {"60": "OCC-14", "151": "SER-15", "7": "CGEM-1"}
    got = service.named_trades(recalled, "CGEM", "SER is the one this looks like; CGEM itself is fresh")
    check("a trade named at the hold is used, the others not, the held stock's left out", got == ([151], [60]), got)
    check("none named says nothing", service.named_trades(recalled, "CGEM", "CGEM looks good") == ([], []))


def quoted_once_at_a_hold():
    """2026-12-24: 11 of 24 holds quoted the trader's words twice, in the
    experience of the trade a hold led to and in the history of one shown at it.
    The trades, words and times are that day's, the experiences shortened."""
    juns_said = ("I'm keeping this JUNS flag-break setup despite this morning's win, since its weaknesses still apply, but "
                 "cutting the size to 2,200 shares. Checking the tape first.\n\n\nThe flag is still intact, so I'm sending "
                 "it at the smaller size.")
    xrx_said = ("I'm leaving XRX's order unchanged and won't chase it, since it only fills at $1.26 while the stock already "
                "runs to $1.33 without it.")
    juns_quote = " ".join(juns_said.split())

    def trade(symbol, opened, closed, pnl, **features):
        return {"id": f"{symbol}-{opened}", "symbol": symbol, "side": "long", "qty": 100, "entry": 2.0, "exit": 2.1,
                "opened": f"2026-12-24T{opened}:00Z", "closed": f"2026-12-24T{closed}:00Z", "how": ["stop"], "pnl": pnl,
                "pct": 5.0, "trader": "t", "features": features}

    def held(symbol, at, words, *shown):
        return {"symbol": symbol, "tool": "enter", "at": f"2026-12-24T{at}+00:00", "done": True, "words": words,
                "shown": list(shown)}

    trips = [trade("JUNS", "13:00", "13:12", 1330.0), trade("JUNS", "13:48", "13:58", -528.0, price="$2-5", stop="3-6%"),
             trade("XRX", "14:46", "15:12", 0.0)]
    written = {"JUNS-13:00": "JUNS 2026-12-24 13:00 UTC: long 3500 at 3.69. Situation: a.",
               "JUNS-13:48": "JUNS 2026-12-24 13:48 UTC: long 2200 at 4.4. At the hold before it you wrote: "
                             f"\"{juns_quote}\" Situation: b.",
               "XRX-14:46": "XRX 2026-12-24 14:46 UTC: long 11000 at 1.44. At the hold before it you wrote: "
                            f"\"{xrx_said}\" Situation: c."}
    juns_hold = held("JUNS", "13:47:28", juns_said, "JUNS-13:00")
    xrx_hold = held("XRX", "14:32:56", xrx_said, "JUNS-13:48")
    kept = {n: getattr(service, n) for n in ("SITUATIONS", "EXPERIENCES", "HOLDS", "REVIEWS", "BROKER_DB", "CONTROL_DB")}
    app = type("App", (), {"trader_at": staticmethod(lambda at: "t"), "WORDS": {}})
    service.EXPERIENCES = type("X", (), {
        "state": {"written": written}, "moved": set(), "stops": {}, "cue": lambda self, *a: "a cue",
        "refresh": lambda self, *a, **k: 0})()
    service.BROKER_DB = service.CONTROL_DB = None
    service.REVIEWS = {}
    service.LOCAL.handle = type("Store", (), {"context": lambda self, *a, **k: None})()

    def told(tool, symbol, holds, found, **now):
        """The text of a hold where the search finds the trades `found`."""
        service.HOLDS = holds
        service.SITUATIONS = type("S", (), {
            "all_trips": trips, "trips": trips, "now": {symbol: (now, "read")} if now else {}, "quotes": {}, "app": app,
            "state": {"features": {}}, "trip_tasks": {}, "lines": lambda self, symbols: ""})()
        service.SITUATIONS.recount = lambda: []
        block = type("Block", (), {"text": "\n".join(f"- {written[i]}" for i in found), "request_id": None, "memories": [
            type("Memory", (), {"id": n, "key": f"experience:{i}"})() for n, i in enumerate(found)]})()
        service.LOCAL.experience = type("Store", (), {"context": lambda self, *a, **k: block})()
        service.HELD.clear()
        return service.gate_for({"tool_name": f"mcp__control__{tool}", "session_id": "s", "tool_use_id": "toolu_1",
                                 "tool_input": {"contract": {"symbol": symbol}, "stop_loss": 2.56}})["text"]

    juns_last = "The last time, before your enter on JUNS at 2026-12-24 13:47 UTC, you wrote what is quoted above; that trade"
    xrx_last = "The last time, before your enter on XRX at 2026-12-24 14:32 UTC, you wrote"
    try:
        text = told("manage", "RGP", [juns_hold], ["JUNS-13:48", "JUNS-13:00"])
        check("14:15: words a trade's experience quotes are not quoted again by the history under it",
              text.count(juns_quote) == 1 and juns_last in text, text)
        text = told("enter", "XRX", [juns_hold, xrx_hold], ["JUNS-13:48"])
        check("15:22: nor under another trade", text.count(xrx_said) == 1 and f"{xrx_last} what is quoted above" in text,
              text)
        text = told("enter", "NUCL", [juns_hold, xrx_hold], ["XRX-14:46"], price="$2-5", stop="3-6%")
        check("15:16: words a history quoted first are not quoted again by the experience the search finds",
              text.count(xrx_said) == 1 and f"{xrx_last}: \"{xrx_said}\"" in text
              and "at 1.44. At the hold before it you wrote what is quoted above. Situation: c." in text, text)
        check("and words said once stay whole", text.count(juns_quote) == 1, text)
        both = [held(symbol, "15:28:30", "One reply for both.") for symbol in ("JUNS", "XRX")]
        service.HOLDS = both
        said = 'At the hold before it you wrote: "One reply for both."'
        text = service.quoted_once(f"{said}\n{said}", service.Printed())
        check("one reply to two holds, in one text, is quoted once",
              text == f"{said}\nAt the hold before it you wrote what is quoted above.", text)
        silent = [held(symbol, "15:28:30", None, "JUNS-13:00") for symbol in ("JUNS", "XRX")]
        printed, texts = service.Printed(), []
        for hold in silent:
            service.HOLDS = [hold]
            texts.append(service.history_lines(trips[0], printed)[-1])
        check("a hold nothing was written at points to no other's words", not any("above" in t for t in texts), texts)
    finally:
        for name, was in kept.items():
            setattr(service, name, was)
        del service.LOCAL.handle, service.LOCAL.experience
        service.HELD.clear()


def hold_words_apart_from_what_it_saw():
    """XTND's entry of 2026-12-24, as 13 of the 18 holds of 2026-12-28 showed
    past trades: what the trader wrote at the hold stood again at the end of
    what it saw. The words on XTND and RGP and the longer ones on BIOA are the
    trader's, XTND's first sentence with its start made up; the other words
    and the times of all are made up."""
    app = type("App", (), {"trader_at": staticmethod(lambda at: "the trader")})
    store = type("Store", (), {"remember": lambda self, text, **kept: None})()

    def told(symbol, seen, answer, held=True):
        """The experience of a trade whose enter was held at 15:56:30 and went
        through at 15:57:20. `seen`: the messages before the hold; `answer`:
        those after it."""
        trip = {"id": f"{symbol}-1", "symbol": symbol, "side": "long", "qty": 100, "opened": "2026-12-24T15:57:27Z",
                "closed": "2026-12-24T16:40:00Z", "entry": 2.92, "exit": 3.07, "how": ["stop"], "pnl": 15.0, "pct": 5.1,
                "tasks": []}
        call = {"type": "tool_use", "name": "mcp__control__enter", "input": {
            "contract": {"symbol": symbol}, "action": "BUY"}}
        rows = [(f"2026-12-24T15:{50 + n}:00Z", {"type": "thinking", "thinking": w}) for n, w in enumerate(seen)]
        rows.append(("2026-12-24T15:56:30Z", call))
        rows += [(f"2026-12-24T15:56:{40 + n}Z", {"type": "thinking", "thinking": w}) for n, w in enumerate(answer)]
        rows.append(("2026-12-24T15:57:20Z", call))
        holds = [{"symbol": symbol, "tool": "enter", "at": "2026-12-24T15:56:30+00:00", "done": True,
                  "words": "\n".join(answer)}] if held else []
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, "project"))
            with open(os.path.join(root, "project", "session.jsonl"), "w", encoding="utf-8") as fh:
                for at, item in rows:
                    fh.write(json.dumps({"type": "assistant", "timestamp": at, "message": {"content": [item]}}) + "\n")
            kept = Experiences(app, root, os.path.join(root, "experiences.json"))
            kept.refresh(store, [trip], {}, {}, now=datetime(2026, 12, 24, 20, tzinfo=timezone.utc), holds=holds)
        return kept.state["written"][trip["id"]]

    def saw(text):
        return text.partition('What you saw: "')[2].partition('" You wrote nothing')[0]

    first = "XTND, a steady climber, is at a high of 2.97 with a one-cent spread."
    plan = ("I'm buying XTND on a pullback to 2.92 rather than chasing the burst at 2.97, with a stop at 2.81, 5,500 shares "
            "risking $605, and a trail starting at 3.03.")
    answer = ("I bought XRX's \"retest\" at a range top and lost $660, so for XTND I'll only buy on a dip to 2.92 with the stop "
              "at 2.81, keeping risk near $600.")
    text = told("XTND", (first, plan), (answer,))
    check("the words at the hold before a trade are not given again as what it saw",
          text.count(answer) == 1 and f'At the hold before it you wrote: "{answer}"' in text, text)
    check("and what it had seen has the room they took", saw(text) == f"{first} / {plan}", text)
    text = told("XTND", (first, plan), (answer,), held=False)
    check("with no such quote they stay in what it saw", text.count(answer) == 1 and saw(text).endswith(answer), text)
    text = told("XTND", (), (answer,))
    check("where it wrote nothing else, there is no line of what it saw",
          text.count(answer) == 1 and "What you saw" not in text, text)
    rgp = "RGP fits the setup: a dip bought near its average with a stop below the base, and it earned $1,200."
    bioa = "BIOA has the same structure but no news today, so I'm trimming to 2,500 shares, about $600 at risk."
    high = "BIOA made a new high at $5.37, up 9%."
    text = told("BIOA", (high,), (f"{rgp}  {bioa}", "Sending it."))
    check("nor is one sentence of a longer answer", text.count(bioa) == 1 and saw(text) == high, text)
    text = told("BIOA", ("BIOA has news.",), ("I don't think BIOA has news.",))
    check("a sentence that only stands inside one of the answer's is kept", saw(text) == "BIOA has news.", text)
    late = "BIOA is still at its high."
    text = told("BIOA", (high,), (" ".join([rgp] * 5), late))
    check("so is one the quote's own cut left out", saw(text) == f"{high} / {late}", text)


def files_closed():
    """Every read of the instance's databases closes them, with the collector
    off: it hid the leak on a quiet service (futures, 2026-12-23)."""
    kept = service.BROKER_DB, service.CONTROL_DB
    with tempfile.TemporaryDirectory() as root:
        broker, control = os.path.join(root, "broker.db"), os.path.join(root, "control.db")
        conn = sqlite3.connect(broker)
        conn.executescript("CREATE TABLE instruments (id INTEGER, symbol TEXT, local_symbol TEXT, sec_type TEXT);"
                           "INSERT INTO instruments VALUES (7, 'TKLF', 'TKLF', 'STK');")
        conn.close()
        conn = sqlite3.connect(control)
        conn.executescript("CREATE TABLE tasks (kind TEXT, created TEXT, body TEXT);")
        conn.close()
        service.BROKER_DB, service.CONTROL_DB = broker, control

        def failing():
            try:
                with readonly(broker) as db:
                    db.execute("SELECT * FROM no_such_table")
            except sqlite3.OperationalError:
                return

        gc.disable()
        try:
            for label, read in (("a read that returns from its block", lambda: service.instrument_of({"instrument_id": 7})),
                                ("a read of the control plane's tasks", service.manages),
                                ("a read that fails", failing)):
                before = len(os.listdir("/dev/fd"))
                for turn in range(20):
                    read()
                after = len(os.listdir("/dev/fd"))
                check(f"{label} leaves no file open", after <= before, f"{before} open before 20 reads, {after} after")
            check("and still finds the instrument", service.instrument_of({"symbol": "TKLF"})["id"] == 7)
        finally:
            gc.enable()
            service.BROKER_DB, service.CONTROL_DB = kept


def health_counts():
    """/health: one failed pass is not unhealthy, a job that stays down is."""
    def broken():
        raise OSError(24, "Too many open files")

    logging.disable(logging.CRITICAL)
    try:
        service.attempt("experiences", broken)
        check("one failed pass leaves the service healthy, and its error shown",
              service.healthy() and "Too many open files" in service.STATUS["experiences_error"])
        for turn in range(service.UNHEALTHY_PASSES - 1):
            service.attempt("experiences", broken)
        check("a job failing pass after pass is unhealthy", not service.healthy())
        service.attempt("experiences", lambda: None)
        check("and healthy again once it works", service.healthy() and service.STATUS["experiences_error"] is None)
        for turn in range(service.UNHEALTHY_PASSES):
            service.attempt("labeller", broken)
        check("the labeller failing does not count", service.healthy())
        service.attempt("labeller", lambda: None)
        service.attempt("writer", broken)
        check("the writer failing once does, as before", not service.healthy())
        service.attempt("writer", lambda: None)
    finally:
        logging.disable(logging.NOTSET)


def closed_by_another():
    """UAMY, 2026-12-22: bought by the trader, sold from the dashboard."""
    from aitrader.broker import db
    from aitrader.memory.fills import trader_fills
    rows = [("UAMY", "BOT", 2000, 2.67, 31, "1", 0.0), ("UAMY", "SLD", 1500, 2.91, 80, "2", 300.0),
            ("UAMY", "SLD", 1000, 2.91, 80, "2", 200.0), ("UAMY", "BOT", 500, 2.8, 31, "3", 0.0),
            ("UAMY", "SLD", 500, 2.9, 31, "4", 50.0), ("SPY", "BOT", 1, 600.0, 94, "5", 0.0),
            ("SPY", "SLD", 1, 601.0, 94, "6", 1.0), ("KLXE", "BOT", 10, 1.1, 31, "7", 0.0),
            ("KLXE", "SLD", 10, 1.2, 31, "8", None)]
    with tempfile.TemporaryDirectory() as root:
        conn = db.connect(os.path.join(root, "broker.db"))
        for n, (symbol, side, qty, price, client, perm, pnl) in enumerate(rows):
            conn.execute("INSERT INTO account_fills (exec_id, instrument_id, symbol, side, qty, price, fill_time, client_id, "
                         "perm_id, realized_pnl, commission, synced_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (str(n), {"UAMY": 1, "SPY": 2, "KLXE": 3}[symbol], symbol, side, qty, price,
                          f"2026-12-22T18:0{n}:00+00:00", client, perm, pnl, 1.0, "x"))
        db.order_upsert(conn, "ibkr", "8", reason="manual sell from the dashboard")
        got = trader_fills(conn, 31)
        first = [(f["symbol"], f["qty"], f["realized_pnl"], bool(f.get("closed_elsewhere"))) for f in got]
        check("another client's sale closes the trader's position, up to what it held",
              first[:3] == [("UAMY", 2000, 0.0, False), ("UAMY", 1500, 300.0, True), ("UAMY", 500, 100.0, True)], first)
        check("its next trade in the stock is whole, and another client's own trades are not its",
              first[3:5] == [("UAMY", 500, 0.0, False), ("UAMY", 500, 50.0, False)] and "SPY" not in str(first), first)
        check("the owner's Sell sent as the trader's reads as the owner's, its P&L not known yet",
              first[5:] == [("KLXE", 10, 0.0, False), ("KLXE", 10, None, True)], first)
        check("no trader, no fills", trader_fills(conn, None) == [])
        # A stock given a new id at IBKR: PMAX, 2026-12-22.
        stock = {"sec_type": "STK", "symbol": "PMAX", "currency": "USD"}
        one = db.instrument_id(conn, "ibkr", "873827377", stock)
        check("two ids of one stock are one instrument", db.instrument_id(conn, "ibkr", "955435730", stock) == one)
        check("which is asked for by the newest", db.native_id(conn, "ibkr", one) == "955435730", db.native_id(conn, "ibkr", one))
        conn.close()


def results_that_come_later():
    """BIOA, 2026-12-24: each closing fill's P&L reached account_fills after the
    writer had read the fill, and no closed trade was ever given its result."""
    os.environ["AIMEM_PROCEDURES"] = "0"
    from aimemory import MemorySystem
    from aitrader.broker import db
    from aitrader.memory.writer import Writer

    with tempfile.TemporaryDirectory() as root:
        path = os.path.join(root, "broker.db")
        conn = db.connect(path)
        ids = {s: db.instrument_id(conn, "alpaca", s, {"sec_type": "STK", "symbol": s, "currency": "USD"})
               for s in ("XRX", "BIOA", "NUCL")}

        def fill(exec_id, symbol, side, qty, price, minute, pnl=None):
            db.account_fill_upsert(conn, exec_id, symbol, side, qty, price, f"2026-12-24T15:{minute:02d}:00+00:00",
                                   instrument_id=ids[symbol], realized_pnl=pnl)

        def store(name):
            return MemorySystem.open(os.path.join(root, name), identity="trader", with_embedder=False, background=False)

        def outcomes(name):
            with readonly(os.path.join(root, name)) as rows:
                return [tuple(r) for r in rows.execute("SELECT episode_id, result FROM outcomes ORDER BY id")]

        def lines(memory, start):
            return [m.text for m in memory.all() if m.text.startswith(start)]

        memory, state = store("memory.db"), os.path.join(root, "writer.json")
        writer = Writer(memory, path, None, state)
        fill("x1", "XRX", "buy", 100, 1.51, 0)
        fill("x2", "XRX", "sell", 60, 1.49, 1)
        fill("x3", "XRX", "sell", 40, 1.49, 2)
        writer.poll()
        bare = lines(memory, "Closed a ")
        check("a trade closed before its P&L is known is kept, without a result",
              len(bare) == 1 and "realized" not in bare[0] and not outcomes("memory.db"), bare)
        check("and waited for", writer.poll() == 0)
        fill("x4", "XRX", "buy", 100, 1.5, 3)
        fill("x5", "XRX", "sell", 100, 1.6, 4, pnl=10.0)
        writer.poll()
        fill("x2", "XRX", "sell", 60, 1.49, 1, pnl=-1.2)
        check("part of its P&L is not its result", writer.poll() == 0 and len(outcomes("memory.db")) == 1,
              outcomes("memory.db"))
        fill("x3", "XRX", "sell", 40, 1.49, 2, pnl=-0.8)
        # As after a restart: what is waited for is in the state file.
        writer = Writer(memory, path, None, state)
        writer.poll()
        told = lines(memory, "Closed a ")
        check("the P&L that comes later is in the trade's one line", len(told) == 2 and bare[0] not in told
              and bare[0][:-1] + "; realized -2.00 USD net of commissions." in told, told)
        episode = f"trade:{ids['XRX']}:"
        check("and gives its outcome", outcomes("memory.db") == [(episode + "2", "success"), (episode + "1", "failure")],
              outcomes("memory.db"))
        check("the stock's record counts both, whichever result came first", lines(memory, "XRX: ")
              == ["XRX: 2 trades closed since 2026-12-24, 1 with a gain, 1 with a loss, net realized +8.00 USD."],
              lines(memory, "XRX: "))
        check("nothing is counted twice", writer.poll() == 0 and Writer(memory, path, None, state).poll() == 0
              and len(outcomes("memory.db")) == 2, outcomes("memory.db"))
        memory.close()

    # The state and the store as 2.34.8 left them: BIOA closed and given no
    # result, NUCL half sold.
    with tempfile.TemporaryDirectory() as root:
        path, state = os.path.join(root, "broker.db"), os.path.join(root, "writer.json")
        conn = db.connect(path)
        ids = {s: db.instrument_id(conn, "alpaca", s, {"sec_type": "STK", "symbol": s, "currency": "USD"})
               for s in ("BIOA", "NUCL")}
        fill("b1", "BIOA", "buy", 2500, 5.26, 17)
        fill("b2", "BIOA", "sell", 2500, 5.23, 55, pnl=-75.0)
        fill("n1", "NUCL", "buy", 100, 3.0, 56)
        fill("n2", "NUCL", "sell", 50, 3.1, 57, pnl=5.0)
        bioa, nucl = str(ids["BIOA"]), str(ids["NUCL"])
        with open(state, "w", encoding="utf-8") as fh:
            json.dump({"cursors": {"fills": 4, "actions": 0, "reports": 0}, "closed": {bioa: 1}, "records": {},
                       "positions": {bioa: {"qty": 0.0}, nucl: {
                           "qty": 50.0, "side": 1, "n": 1, "symbol": "NUCL", "root": "NUCL",
                           "opened_at": "2026-12-24T15:56:00+00:00", "entry_qty": 100.0, "entry_value": 300.0,
                           "exit_qty": 50.0, "exit_value": 155.0, "realized": 0.0, "realized_known": False}},
                       "down": {}, "rejected": {}, "order_fills": {}}, fh)
        memory = store("memory.db")
        bare = ("Closed a long of 2500 BIOA: opened 2026-12-24 15:17 UTC at 5.26, closed 2026-12-24 15:55 UTC at 5.23, "
                "held 38 min")
        memory.remember(bare + ".", kind="event", attribution="observed", source=f"broker:trade:{bioa}:1",
                        observed_at=datetime(2026, 12, 24, 15, 55, tzinfo=timezone.utc).timestamp())
        writer = Writer(memory, path, None, state)
        writer.poll()
        check("a trade kept without its result before is given it, in its one line",
              lines(memory, "Closed a ") == [bare + "; realized -75.00 USD net of commissions."], lines(memory, "Closed a "))
        check("with its outcome and the stock's record", outcomes("memory.db") == [(f"trade:{bioa}:1", "failure")]
              and len(lines(memory, "BIOA: 1 trades closed")) == 1, (outcomes("memory.db"), lines(memory, "BIOA")))
        fill("n3", "NUCL", "sell", 50, 3.2, 58, pnl=10.0)
        writer.poll()
        check("one half closed then has the P&L of every fill that closed it",
              any(t.endswith("realized +15.00 USD net of commissions.") for t in lines(memory, "Closed a long of 100 NUCL")),
              lines(memory, "Closed a "))
        check("and is not told again by a restart", Writer(memory, path, None, state).poll() == 0)
        memory.close()


def closed_at_nothing():
    """XRX and EOSE, 2026-12-24: each closed at $0.00, and each was kept as a loss
    in the stock's record and as a failure."""
    os.environ["AIMEM_PROCEDURES"] = "0"
    from aimemory import MemorySystem
    from aitrader.broker import db
    from aitrader.memory.writer import Writer

    with tempfile.TemporaryDirectory() as root:
        path, state = os.path.join(root, "broker.db"), os.path.join(root, "writer.json")
        conn = db.connect(path)
        ids = {s: db.instrument_id(conn, "alpaca", s, {"sec_type": "STK", "symbol": s, "currency": "USD"})
               for s in ("XRX", "EOSE")}
        memory = MemorySystem.open(os.path.join(root, "memory.db"), identity="trader", with_embedder=False, background=False)

        def fill(exec_id, symbol, side, qty, price, minute, pnl=None):
            db.account_fill_upsert(conn, exec_id, symbol, side, qty, price, f"2026-12-24T15:{minute:02d}:00+00:00",
                                   instrument_id=ids[symbol], realized_pnl=pnl)

        def outcomes():
            with readonly(os.path.join(root, "memory.db")) as rows:
                return [tuple(r) for r in rows.execute("SELECT episode_id, result FROM outcomes ORDER BY id")]

        def record(symbol):
            return [m.text for m in memory.all() if m.text.startswith(f"{symbol}: ")]

        def kept():
            with open(state, encoding="utf-8") as fh:
                return json.load(fh)

        fill("x1", "XRX", "buy", 100, 1.51, 0)
        fill("x2", "XRX", "sell", 100, 1.51, 1, pnl=0.0)
        Writer(memory, path, None, state).poll()
        check("a trade that came out at $0 is given no outcome", outcomes() == [], outcomes())
        check("and is neither a gain nor a loss in the stock's record", record("XRX")
              == ["XRX: 1 trades closed since 2026-12-24, 0 with a gain, 0 with a loss, 1 with neither, net realized +0.00 USD."],
              record("XRX"))
        # 0.1 + 0.2 - 0.3 is 5.6e-17 in binary.
        fill("e1", "EOSE", "buy", 300, 5.0, 2)
        for n, pnl in enumerate((0.1, 0.2, -0.3)):
            fill(f"e{n + 2}", "EOSE", "sell", 100, 5.0, 3 + n, pnl=pnl)
        Writer(memory, path, None, state).poll()
        check("nor is one whose fills add up to $0", outcomes() == [] and record("EOSE")
              == ["EOSE: 1 trades closed since 2026-12-24, 0 with a gain, 0 with a loss, 1 with neither, net realized +0.00 USD."],
              (outcomes(), record("EOSE")))
        fill("x3", "XRX", "buy", 1, 1.51, 10)
        fill("x4", "XRX", "sell", 1, 1.50, 11, pnl=-0.01)
        Writer(memory, path, None, state).poll()
        check("a cent lost is a loss", outcomes() == [(f"trade:{ids['XRX']}:2", "failure")] and record("XRX")
              == ["XRX: 2 trades closed since 2026-12-24, 0 with a gain, 1 with a loss, 1 with neither, net realized -0.01 USD."],
              (outcomes(), record("XRX")))

        # The state as 2.34.18 left it: XRX's two trades counted as losses, and
        # a third closed at $0 whose result comes with the first pass.
        fill("x5", "XRX", "buy", 100, 1.52, 20)
        fill("x6", "XRX", "sell", 100, 1.52, 21)
        Writer(memory, path, None, state).poll()
        old = kept()
        check("the third trade waits for its result", len(old["waiting"]) == 1, old["waiting"])
        for rec in old["records"].values():
            rec.pop("even", None)
        old["records"]["XRX"].update(gains=0, losses=2)
        old["records"]["EOSE"].update(gains=1, losses=0)
        with open(state, "w", encoding="utf-8") as fh:
            json.dump(old, fh)
        writer = Writer(memory, path, None, state)
        writer.poll()
        check("a record kept before is counted again, once", record("XRX")
              == ["XRX: 2 trades closed since 2026-12-24, 0 with a gain, 1 with a loss, 1 with neither, net realized -0.01 USD."]
              and record("EOSE") == ["EOSE: 1 trades closed since 2026-12-24, 0 with a gain, 0 with a loss, 1 with neither, "
                                     "net realized +0.00 USD."], (record("XRX"), record("EOSE")))
        check("which moves no position", all(kept()[n] == old[n] for n in ("positions", "closed", "waiting", "cursors")), kept())
        fill("x6", "XRX", "sell", 100, 1.52, 21, pnl=0.0)
        with open(state, "w", encoding="utf-8") as fh:
            json.dump(old, fh)
        Writer(memory, path, None, state).poll()
        check("and a trade still waiting then is counted once, by its result", record("XRX")
              == ["XRX: 3 trades closed since 2026-12-24, 0 with a gain, 1 with a loss, 2 with neither, net realized -0.01 USD."],
              record("XRX"))
        check("a restart writes nothing", Writer(memory, path, None, state).poll() == 0 and len(outcomes()) == 1, outcomes())
        memory.close()
        conn.close()


def closed_seconds_before_a_hold():
    """MDXG, 2026-12-23: held for its entry 65 s after NUAI closed, and for a stop
    change 50 s after CRML did, each counted without the trade just closed."""
    try:
        import aitrader_smallcaps.situations      # noqa: F401
    except ImportError:
        return                           # the base alone: no app says what a trade is
    from aitrader.broker import db
    from aitrader.memory.situations import Situations
    kept = {n: getattr(service, n) for n in ("SITUATIONS", "EXPERIENCES", "WRITER", "BROKER_DB", "CONTROL_DB", "HOLDS",
                                             "REVIEWS")}
    ids = {"SER": 1, "NUAI": 2, "CRML": 3, "WYY": 4}
    with tempfile.TemporaryDirectory() as root:
        path = os.path.join(root, "broker.db")
        conn = db.connect(path)

        def fill(symbol, side, price, at, pnl=None):
            db.account_fill_upsert(conn, f"{symbol}-{side}", symbol, side, 1000, price, f"2026-12-23T{at}+00:00",
                                   instrument_id=ids[symbol], client_id=31, realized_pnl=pnl)

        def held(tool):
            service.HELD.clear()
            return service.gate_for({"tool_name": f"mcp__control__{tool}", "session_id": "s", "tool_use_id": "toolu_1",
                                     "tool_input": {"contract": {"symbol": "MDXG"}, "stop_loss": 5.5}})["text"]

        store = type("Store", (), {"context": lambda self, *a, **k: None, "remember": lambda self, *a, **k: None})()
        service.LOCAL.handle = service.LOCAL.experience = store
        service.BROKER_DB, service.CONTROL_DB, service.HOLDS, service.REVIEWS = path, None, [], {}
        service.WRITER = type("W", (), {"episode": lambda self, iid: None})()
        service.SITUATIONS = seen = Situations("aitrader_smallcaps.situations", path, None, 31, "",
                                               os.path.join(root, "situations.json"), os.path.join(root, "memory.db"))
        service.EXPERIENCES = Experiences(seen.app, root, os.path.join(root, "experiences.json"))
        try:
            fill("SER", "buy", 3.0, "13:30:00", 0.0)
            fill("SER", "sell", 2.9, "13:50:00", -100.0)
            fill("NUAI", "buy", 7.0, "13:56:23", 0.0)
            seen.bars = lambda *a: []
            seen.refresh(store)
            text = held("enter")
            check("a trade still open is in no count, and not named", "in all: 1, 0 won, net -$100.00" in text
                  and "NUAI" not in text, text)
            fill("NUAI", "sell", 5.9, "14:48:02")
            text = held("enter")
            check("one closed whose P&L has not come is named at the hold, and not counted",
                  "Closed, but not in the counts below: the broker has not given the result yet.\n- NUAI: long 1000 at 7, "
                  "opened 2026-12-23 13:56 UTC, closed 2026-12-23 14:48 UTC at 5.9" in text
                  and "in all: 1, 0 won, net -$100.00" in text, text)
            fill("NUAI", "sell", 5.9, "14:48:02", -1105.07)
            text = held("enter")
            check("one closed seconds before an entry's hold is in its counts", "in all: 2, 0 won, net -$1,205.07" in text
                  and "not in the counts" not in text, text)
            fill("CRML", "buy", 3.0, "14:33:11", 0.0)
            fill("CRML", "sell", 2.7, "15:08:32", -300.34)
            text = held("manage")
            check("and one before a stop change's hold in those", ": 3, 0 won, net -$1,505.41" in text, text)

            # The situations thread read the fills, and waits for bars while a trade closes and a hold counts it.
            during = []

            def slow(*args):
                fill("WYY", "buy", 2.0, "15:20:00", 0.0)
                fill("WYY", "sell", 2.1, "15:30:00", 100.0)
                during.append(held("enter"))
                return []
            seen.bars = slow
            seen.refresh(store)
            for label, text in (("a hold does not wait for a count that waits for bars", during[0]),
                                ("whose older fills do not take the trade out again", held("enter"))):
                check(label, "in all: 4, 1 won, net -$1,405.41" in text, text)
            seen.bars = lambda *a: []
            seen.refresh(store)
            check("the store is given the same count", seen.state["written"].get("situation:opus:all=", "").startswith(
                "Opus's closed trades in all: 4, 1 won, net -$1,405.41"), seen.state["written"])
        finally:
            conn.close()
            for name, was in kept.items():
                setattr(service, name, was)
            del service.LOCAL.handle, service.LOCAL.experience
            service.HELD.clear()


def covering_unprotected_shares():
    """NUAI, 2026-12-23: 274 shares under a stop at 5.74, 3,200 more bought by an
    entry without exits. The manage call that asked for 5.74 under all of them
    was held, and the 3,200 had no stop meanwhile."""
    from aitrader.broker import db
    kept = {n: getattr(service, n) for n in ("SITUATIONS", "EXPERIENCES", "WRITER", "BROKER_DB", "LET_THROUGH_PATH")}
    app = type("App", (), {"trader_at": staticmethod(lambda at: "t")})
    service.SITUATIONS = type("S", (), {"all_trips": [], "trips": [], "now": {}, "quotes": {}, "app": app,
                                        "lines": lambda self, symbols: "its records"})()
    service.SITUATIONS.recount = lambda: []
    service.EXPERIENCES = type("X", (), {"state": {"written": {}}, "moved": set(), "cue": lambda self, *a: "a cue",
                                         "stops": {"never moved": {"n": 1, "won": 0, "pnl": -1.0}}})()
    service.WRITER = type("W", (), {"episode": lambda self, iid: "trade:1:1"})()
    service.LOCAL.handle = service.LOCAL.experience = type("Store", (), {"context": lambda self, *a, **k: None})()
    nuai = {"symbol": "NUAI", "sec_type": "STK", "currency": "USD"}
    contract = {**nuai, "instrument_id": 1}

    def stop(quantity=274, price=5.74, perm="671835435", **more):
        return {"perm_id": perm, "contract": contract, "action": "SELL", "quantity": quantity, "filled": 0.0,
                "order_type": "STP LMT", "stop_price": price, "status": "PreSubmitted", **more}

    def fill(shares, side="BOT"):
        return "fill", {"exec_id": str(shares), "contract": contract, "side": side, "shares": shares}

    def asked(orders, *since, tool="manage", held=274, age=0, error=None, then=None, **args):
        """Whether the gate holds a call, and what it recorded of letting it
        through. `orders`, `held`: the recorder's last read, `age` s ago;
        `since`: what the action log got after it; `then`: a second call."""
        with tempfile.TemporaryDirectory() as root:
            service.BROKER_DB = os.path.join(root, "broker.db")
            service.LET_THROUGH_PATH = os.path.join(root, "let_through.jsonl")
            conn = db.connect(service.BROKER_DB)
            db.instrument_id(conn, "ibkr", "1", nuai)
            db.live_set(conn, "positions", [{"contract": contract, "position": held}])
            db.live_set(conn, "orders", orders)
            if age:
                conn.execute("UPDATE live_state SET recorded_at = ?",
                             ((datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat(),))
            if error:
                db.live_error(conn, "positions", error)
            for kind, result in since:
                db.action_write(conn, kind, changes_account=True, result=result)
            conn.close()
            service.HELD.clear()
            answers = [service.gate_for({"tool_name": f"mcp__control__{tool}", "session_id": "s",
                                         "tool_use_id": "toolu_1", "tool_input": {"contract": {"symbol": "NUAI"}, **given}})
                       for given in (args, then) if given is not None]
            holds = [a["hold"] for a in answers]
            told = []
            if os.path.exists(service.LET_THROUGH_PATH):
                with open(service.LET_THROUGH_PATH, encoding="utf-8") as fh:
                    told = [json.loads(line) for line in fh]
        return holds if then else holds[0], told

    added = fill(1200), fill(2000)
    try:
        got, told = asked([stop()], *added, stop_loss=5.74)
        check("the stop in force put under shares bought since the last read goes through at once", got is False, got)
        check("and is recorded with the call and why", len(told) == 1 and told[0]["tool_use_id"] == "toolu_1"
              and told[0]["symbol"] == "NUAI" and "covers 274 of 3474 held" in told[0]["why"], told)
        check("its price as text too", asked([stop()], *added, stop_loss="5.74")[0] is False)
        got, told = asked([stop()], *added, stop_loss=5.74, then={"stop_loss": 5.9})
        check("the next call, which moves the stop, is held", got == [False, True], got)
        got, told = asked([], *added, held=0, stop_loss=5.5)
        check("a position with no stop at the broker is covered at once", got is False and len(told) == 1, (got, told))
        check("by a trail too", asked([], trail=0.2)[0] is False)
        ended = "order_status", {"order": stop(status="Cancelled")}
        check("a stop cancelled since the last read covers nothing", asked([stop()], ended, stop_loss=5.5)[0] is False)
        others = [stop(perm="2", action="BUY"), stop(perm="3", order_type="LMT", stop_price=None)]
        check("neither a buy stop nor a target covers a long", asked(others, stop_loss=5.5)[0] is False)
        check("a short is covered by a buy stop, in part", asked([stop(action="BUY")], held=-300, stop_loss=5.74)[0] is False)
        check("what a stop has sold already it no longer covers", asked([stop(filled=100.0)], stop_loss=5.74)[0] is False)
        for label, orders, since, given in (
                ("a new stop price on a covered position", [stop()], (), {"stop_loss": 5.9}),
                ("the same price on a covered position", [stop()], (), {"stop_loss": 5.74}),
                ("a new price while part has no stop", [stop()], added, {"stop_loss": 5.9}),
                ("two stops, one at another price", [stop(), stop(price=5.5, perm="2")], added, {"stop_loss": 5.74}),
                ("targets alone, which cover nothing", [], (), {"targets": [{"price": 7, "quantity": 274}]}),
                ("a trail alone where a stop rests", [stop()], added, {"trail": 0.2}),
                ("a stop placed since the last read", [], (("call", stop()),), {"stop_loss": 5.5}),
                ("a stop moved since the last read", [stop()], (*added, ("call", stop(price=5.9))), {"stop_loss": 5.74}),
                ("the uncovered shares sold since", [stop()], (fill(200, "SLD"),), {"held": 474, "stop_loss": 5.74}),
                ("nothing held", [], (), {"held": 0, "stop_loss": 5.74}),
                ("the account last read too long ago", [], (), {"age": 600, "stop_loss": 5.74}),
                ("the account's last read failed", [], (), {"error": "not connected", "stop_loss": 5.74}),
                ("an entry", [], (), {"tool": "enter", "stop_loss": 5.74})):
            got, told = asked(orders, *since, **given)
            check(f"held as before: {label}", got is True and told == [], (got, told))
        logging.disable(logging.CRITICAL)
        got, told = asked([], ("fill", ["not a fill"]), stop_loss=5.74)
        check("held as before: the account could not be read", got is True and service.STATUS["gate_error"], got)
    finally:
        logging.disable(logging.NOTSET)
        service.STATUS["gate_error"] = None
        for name, was in kept.items():
            setattr(service, name, was)
        del service.LOCAL.handle, service.LOCAL.experience
        service.HELD.clear()


def main():
    words = call_words(CALL)
    check("a call in words", words == 'long LMT at 2.83, first stop 2.64 (0.19 away, 6.7%) ("TKLF 1H earnings PB LMT")',
          words)
    text = {**CALL, "limit_price": "2.83", "stop_loss": "2.64"}
    check("its prices as text read the same", call_words(text) == words, call_words(text))
    check("a price that is no number is left out", call_words({**CALL, "limit_price": "market"})
          == 'long LMT ("TKLF 1H earnings PB LMT")', call_words({**CALL, "limit_price": "market"}))
    whole = call_words({"action": "SELL", "order_type": "STP", "stop_price": 26591.25})
    check("an index price is whole", whole == "short STP at 26591.25", whole)
    now = datetime.now(timezone.utc)
    quote = {"bid": 2.87, "ask": 2.89, "last": 2.88}
    for label, held, wanted in (("the same instrument's quote is given", (quote, now, 7), True),
                                ("another instrument's quote is not", (quote, now, 8), False),
                                ("a quote that names no instrument is given", (quote, now, None), True),
                                ("an old quote is not", (quote, now - timedelta(minutes=16), 7), False)):
        service.SITUATIONS = Seen({"TKLF": held})
        got = service.call_features("enter", CALL, "TKLF", 7)
        check(label, got == {"quoted": wanted}, got)
    try:
        from aitrader_smallcaps.situations import features_of_call
    except ImportError:
        features_of_call = None          # the base alone: the app's own reading is not here
    if features_of_call:
        want = {"entry": "with a limit, by a control task", "stop": "6-10%"}
        for label, call in (("the small-cap app reads the call", CALL), ("and the same with text prices", text)):
            got = features_of_call({**call, "quote_now": quote})
            check(label, got == want, got)
    lesson_checks()
    lesson_kept_from_a_later_list()
    lessons_in_thinking()
    resolutions_after_a_close()
    prior_close_of_reads()
    hindsight_between_the_fills()
    told_at_a_hold()
    quoted_once_at_a_hold()
    hold_words_apart_from_what_it_saw()
    closed_by_another()
    results_that_come_later()
    closed_at_nothing()
    closed_seconds_before_a_hold()
    covering_unprotected_shares()
    files_closed()
    health_counts()
    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
