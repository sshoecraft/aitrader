"""aitrader-memory: the one process that opens an instance's memory store.

    POST /gate       {tool_name, tool_input, session_id, transcript_path, tool_use_id}
                     -> {"hold": true, "text": "<the trader's memory of the decision>"}
                        or {"hold": false}: an enter or manage call about to be made
    POST /context    {tool_name, tool_input, tool_response, ...}: a quote or bars
                     read, observed for the gate; -> {"context": ""}, always
    POST /utterance  {prompt, session_id}: what the owner typed, kept verbatim
    POST /review     one verdict of the app's review loop, or a list: kept once,
                     attributed to the reviewer, shown under the trade it judged
    POST /pass       a stock the trader turned down (or bought), judged and
                     measured by the app's daily audit, or a list: kept by id
    POST /passes/like {symbol, features, said, measure} -> {"text"}: its record
                     with stocks like this one, for whatever tells it of one
    GET  /health     the store, the writer's cursors, labels waiting

What runs here (docs/memory.md):
  - the writer: every few seconds, broker.db and control.db read from their
    cursors into the store (writer.py);
  - situations, where the app defines them ([memory] situations): the
    trader's record of closed trades in each situation, kept in the store as
    keyed facts (situations.py), and each stock's situation now, as its
    reads tell it;
  - experiences: each closed trade in the trader's own words, a store of
    their own (experiences.py);
  - the gate: the one place memory speaks. The trader's first enter or
    manage call on a stock is held with its memory of that decision; a
    manage call that only covers unprotected shares is not (uncovered());
  - the labeller: once the trader has moved on from a hold (its next wait,
    or ten calls), its reply read from the transcript and handed to
    `reply()` with `present` = the transcript before the hold, the hold
    left out.

A hook is a new process every time and aimemory's embedder takes seconds to
load, which is why this is a service. It reads the broker's and the control
plane's databases and never calls either. Procedures are off: a stored
winning tool sequence would be a strategy written by code.
"""

import json
import logging
import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from aitrader import __version__
from aitrader.broker import config as broker_config
from aitrader.memory import config, experiences, passes, transcript
from aitrader.memory.experiences import Experiences, call_words, moment, number, own_texts
from aitrader.memory.facts import bought
from aitrader.memory.situations import QUOTE_FRESH, Situations, dicts_of
from aitrader.memory.writer import Writer, readonly

log = logging.getLogger("aitrader.memory")

app = FastAPI(title="aitrader-memory", version=__version__)
IDENTITY = "trader"
WRITE_EVERY_SEC = 5.0
LABEL_EVERY_SEC = 60.0
LABEL_GIVE_UP_SEC = 6 * 3600
SITUATIONS_EVERY_SEC = 30.0

ROOT = None          # the MemorySystem opened in main
LOCAL = threading.local()
WRITER = None
BROKER_DB = None
PENDING_PATH = None
PENDING = []
PENDING_LOCK = threading.Lock()
SITUATIONS = None
EXPERIENCES = None
EXPERIENCE_ROOT = None   # the store of experiences, a file of its own
REVIEW_ROOT = None       # the store of the review loop's verdicts, a file of its own
EXPERIENCES_EVERY_SEC = 60.0
#: One writer of experiences at a time: the experiences thread, or the gate
#: writing a trip that closed minutes before the decision it bears on.
EXPERIENCES_LOCK = threading.Lock()
#: How long the gate waits for that lock before it holds without writing.
GATE_WRITE_WAIT_SEC = 1.5
HOLDS = []               # every hold, with what the trader wrote at it (holds.json)
HOLDS_PATH = None
HOLDS_LOCK = threading.Lock()
LET_THROUGH_PATH = None  # each manage call not held because it covers unprotected shares (let_through.jsonl)
REVIEWS = {}             # key -> one verdict of the review loop (reviews.json)
REVIEWS_PATH = None
REVIEWS_LOCK = threading.Lock()
PASSES = {}              # id -> one stock turned down or bought, judged (passes.json)
PASSES_PATH = None
PASSES_LOCK = threading.Lock()
#: A background job that has failed this many passes running is not passing
#: trouble: /health says so (experiences: 5 minutes, situations: 2.5).
UNHEALTHY_PASSES = 5
FAILED_PASSES = {}       # a background job -> its failed passes since one worked
STATUS = {"writer_error": None, "labeller_error": None, "situations_error": None, "experiences_error": None,
          "gate_error": None, "labelled": 0, "experience_blocks": 0, "gate_holds": 0,
          "gate_let_through": 0}
CONTROL_DB = None


def memory():
    """This thread's handle (a SQLite connection belongs to its thread)."""
    handle = getattr(LOCAL, "handle", None)
    if handle is None:
        handle = LOCAL.handle = ROOT.for_thread()
    return handle


def experience_memory():
    """This thread's handle on the store of experiences."""
    handle = getattr(LOCAL, "experience", None)
    if handle is None:
        handle = LOCAL.experience = EXPERIENCE_ROOT.for_thread()
    return handle


def review_memory():
    """This thread's handle on the store of reviews."""
    handle = getattr(LOCAL, "review", None)
    if handle is None:
        handle = LOCAL.review = REVIEW_ROOT.for_thread()
    return handle


def clock():
    """Now. A probe replaying a past decision sets it to that moment."""
    return datetime.now(timezone.utc)


def save_json(path, value):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(value, fh)
    os.replace(tmp, path)


# -- what happened to the trader in a stock (the main store) -------------------

def cue(row):
    names = [row["symbol"], row["local_symbol"]]
    return " ".join(dict.fromkeys(n for n in names if n))


# The owner's words name no stock and still go in every block.
MENTION_EXEMPT = ("utterance",)


def recall(handle, row, episode=None, present="", record=True):
    """The main store's memories of one instrument: only memories that name
    it. Searched by its names alone, the block filled with other stocks'
    trades (a NETG read got EHGO, TRUG, RETO and TWG). aimemory (0.18.0)
    drops a candidate that does not name the stock before the request is
    recorded. An outage names no stock and is dropped too: it is about the
    connection, not the stock."""
    names = [n for n in (row["symbol"], row["local_symbol"]) if n]
    return handle.context(cue(row), episode=episode, present=present, record=record,
                          mentions=list(dict.fromkeys(names)), mention_exempt_kinds=MENTION_EXEMPT)


# -- a read: observed, nothing shown ---------------------------------------------
#
# A block at every read was memory beside the trader: 33 in 90 minutes on
# 2026-12-16, none named, and a read is not a decision (it reads dozens of
# stocks to enter one). Memory speaks only at the gate. A read is still what
# tells the stock's situation now (its price, its gap), so it is observed
# for the gate's next hold on that stock.

@app.post("/context")
async def context(request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body must be JSON"}, 400)
    from starlette.concurrency import run_in_threadpool
    if SITUATIONS is not None:
        await run_in_threadpool(SITUATIONS.observe, body.get("tool_input"), body.get("tool_response"))
    return {"context": ""}


# -- the gate: memory in the path of the trader's decisions -------------------
#
# Beside the trader, memory guessed when it was deciding (a watch fired, an
# entry armed, a position held) and missed whenever it decided another way:
# its closest past trade reached it after the fill on SKIL and on FRVO
# (2026-12-16), and a block among a session's reads is one more thing to read
# past (33 in 90 minutes that day, none named). Every entry and every stop
# change goes through an enter or a manage call, so memory stands there. The
# hook holds the call once (PreToolUse) and hands back how that decision has
# gone for the trader and the closest of its own past trades. The call made
# again goes through. Nothing is decided here: the trader sends it again as
# it was, changed, or not at all.

#: The decisions held, by the control tool that makes them: what each decides.
GATED = {"enter": "entry", "manage": "stop change"}
#: After a hold, the same decision on the same stock in the same session goes
#: through for this long: the call made again, and a replacement soon after.
GATE_PASS_SEC = 600
HELD = {}                # (session, symbol, tool) -> when it was held
HELD_LOCK = threading.Lock()


def instrument_of(contract):
    """The broker instrument a control call names: by its id, else by symbol
    (of the sec_type it gives, a stock when it gives none); None when the
    broker has not seen it."""
    if not isinstance(contract, dict) or not BROKER_DB or not os.path.exists(BROKER_DB):
        return None
    with readonly(BROKER_DB) as db:
        if isinstance(contract.get("instrument_id"), int):
            return db.execute("SELECT id, symbol, local_symbol, sec_type FROM instruments WHERE id = ?",
                              (contract["instrument_id"],)).fetchone()
        symbol = str(contract.get("symbol") or "").upper()
        local = str(contract.get("local_symbol") or "").upper()
        if not symbol and local:
            return db.execute("SELECT id, symbol, local_symbol, sec_type FROM instruments "
                              "WHERE upper(local_symbol) = ? ORDER BY id DESC", (local,)).fetchone()
        if not symbol:
            return None
        rows = db.execute("SELECT id, symbol, local_symbol, sec_type FROM instruments WHERE upper(symbol) = ? "
                          "ORDER BY id DESC", (symbol,)).fetchall()
    sec_type = str(contract.get("sec_type") or contract.get("secType") or "STK").upper()
    typed = [r for r in rows if str(r["sec_type"]).upper() == sec_type]
    return (typed or rows or [None])[0]


def symbol_of_contract(contract):
    """The trips' symbol for a contract a call names by id or local symbol."""
    row = instrument_of(contract)
    return row["symbol"] if row else None


ORDERS_SEEN = {}         # (perm_id or order_id) -> (symbol, action)


def order_of(args):
    """The instrument and side of the order a modify_order call changes, from
    the broker's record of orders."""
    perm, oid = args.get("perm_id"), args.get("order_id")
    key = ("perm", str(perm)) if perm not in (None, "") else ("id", str(oid)) if oid not in (None, "") else None
    if key is None or not BROKER_DB or not os.path.exists(BROKER_DB):
        return None
    if key in ORDERS_SEEN:
        return ORDERS_SEEN[key]
    column = "perm_id" if key[0] == "perm" else "order_id"
    with readonly(BROKER_DB) as db:
        row = db.execute(f"SELECT o.action, i.symbol FROM orders o JOIN instruments i ON i.id = o.instrument_id "
                         f"WHERE o.{column} = ? ORDER BY o.id DESC", (key[1],)).fetchone()
    found = (row["symbol"], str(row["action"] or "").upper() or None) if row else None
    if found:
        ORDERS_SEEN[key] = found
    return found


def record_line(label, rec):
    few = f" (only {rec['n']}: too few to be a finding)" if rec["n"] < 10 else ""
    return (f"- {label}: {rec['n']}, {rec['won']} won, net {'+' if rec['pnl'] >= 0 else '-'}"
            f"${abs(rec['pnl']):,.2f}{few}")


def stop_counts(symbol):
    """How moving its stop by hand has gone for the trader."""
    recs = sorted(EXPERIENCES.stops.items(), key=lambda kv: -kv[1]["n"])
    if not recs:
        return ""
    return (f"How moving your stop by hand has gone for you (closed trades):\n"
            + "\n".join(record_line(label, rec) for label, rec in recs))


#: The newest of the trader's trades in the stock shown at a hold, each in its
#: own words; all of them are counted.
STOCK_TRADES_SHOWN = 5
#: Its trades in other stocks closest to the decision, by search. One was too
#: few: the trades read alike to the embedder (cosines 0.73-0.83), and at
#: SKIL's entry the one shown was LIDR's, not NWGL's, whose lesson bore on it.
OTHER_TRADES_SHOWN = 3


def signed(pnl):
    return f"{'+' if pnl >= 0 else '-'}${abs(pnl):,.2f}"


def trip_line(trip, written):
    """A closed trade the trader's words are not kept for: its numbers."""
    opened = moment(trip["opened"])
    why = ("no words of yours about it were found" if trip["id"] in written
           else "its experience is not written yet")
    return (f"{trip['symbol']} {opened:%Y-%m-%d %H:%M} UTC: {trip['side']} {trip['qty']:g} at {trip['entry']:.4g}, "
            f"out at {trip['exit']:.4g} by {', '.join(trip['how'])}, {signed(trip['pnl'])} "
            f"({trip['pct']:+.1f}% of cost) ({why}).")


def trip_by_id():
    return {t["id"]: t for t in (SITUATIONS.all_trips if SITUATIONS is not None else [])}


def written_text(trip, printed):
    """A trip as the trader is shown it: its experience in its own words, or
    its numbers where none are kept."""
    written = EXPERIENCES.state["written"]
    return quoted_once(written.get(trip["id"]) or trip_line(trip, written), printed)


# -- what came after a past trade: its review and the history of its lesson -------
#
# A lesson that only accumulates teaches the wrong thing sooner or later: OCC's
# second trade (2026-12-17) re-entered the same leg against NWGL's lesson,
# misread it, made +$779.89, and wrote "re-entering the same name after a
# winning exit is fine". So each past trade the trader is shown carries how it
# has fared since: the review loop's verdict on it (labelled as the
# reviewer's, never as the trader's words), and each later decision it was
# shown at, what the trader wrote there and how that trade went. Code counts;
# the trader revises, in its own words, and memory keeps that as its next
# experience.

def reviews_of(trade_id):
    with REVIEWS_LOCK:
        return sorted((r for r in REVIEWS.values() if r.get("trade") == trade_id), key=lambda r: str(r.get("at")))


class Printed:
    """What one hold has printed in full: a review or the trader's own words
    said again point to the first. WYY's hold of 2026-12-22 held one verdict
    five times, under five past trades last shown at the same decision."""

    def __init__(self):
        self.reviews = set()     # the verdicts printed, by review_key
        self.quotes = set()      # the trader's words at a hold, as hold_quote gives them


def quoted_once(text, printed):
    """Experiences about to be shown, with what the trader wrote at a hold left
    out where this hold has quoted it already. A history line can come first:
    at NUCL's hold of 2026-12-24 15:16 UTC it quoted XRX's entry hold, and XRX's
    experience, found by the search, quoted it again."""
    with HOLDS_LOCK:
        quotes = {experiences.hold_quote(h["words"]) for h in HOLDS if h.get("words")}
    above = "At the hold before it you wrote what is quoted above."
    for quote in quotes:
        said = experiences.SAID_AT_HOLD.format(quote)
        before, found, rest = text.partition(said)
        if found:
            text = before + (above if quote in printed.quotes else said) + rest.replace(said, above)
            printed.quotes.add(quote)
    return text


def review_line(r, above=False):
    """One verdict of the review loop, as the trader reads it. A lesson it quotes
    is printed whole: cut at 160 characters, XRX's of 2026-12-22 lost the end of
    its rule at two holds."""
    verdict = "its verdict is above" if above else r.get("verdict") or "no verdict given"
    parts = [f"{r.get('decision') or 'decision'}: {verdict}"]
    lessons = [f"{lsn.get('from')} \"{' '.join(str(lsn.get('lesson') or '').split())}\": {lsn.get('outcome')}"
               for lsn in r.get("lessons") or [] if isinstance(lsn, dict)]
    if lessons:
        parts.append("your lessons that applied: " + "; ".join(lessons))
    if r.get("repeated"):
        parts.append(f"a mistake you had already written down: {r['repeated']}")
    if r.get("contradicts"):
        parts.append(f"it shows wrong: {r['contradicts']}")
    return ". ".join(parts)


def trade_after(hold):
    """The trade a held call led to: for an entry, the stock's next trip opened
    within the hours an armed entry can wait; for a stop change, the trip it
    was made in."""
    at = moment(hold["at"])
    trips = [t for t in (SITUATIONS.all_trips if SITUATIONS is not None else []) if t["symbol"] == hold["symbol"]]
    if hold.get("tool") == "manage":
        return next((t for t in trips if moment(t["opened"]) <= at <= moment(t["closed"])), None)
    later = [t for t in trips if at - timedelta(seconds=5) <= moment(t["opened"]) <= at + experiences.ARMED_UP_TO]
    return min(later, key=lambda t: t["opened"]) if later else None


def lesson_outcomes(trade_id, after_id):
    """What the reviews of trade `after_id` say of the lessons drawn from
    `trade_id`: [outcome]."""
    out = []
    for r in reviews_of(after_id):
        for lsn in r.get("lessons") or []:
            if isinstance(lsn, dict) and trade_id in str(lsn.get("from") or ""):
                out.append(str(lsn.get("outcome") or ""))
    return out


def review_of_hold(hold, trade_id):
    """The verdict on the decision a hold stood before, None when that decision
    has none. A trade is entered once; its stop is changed many times, so a
    stop change's verdict is the one on the call the hold let through. The
    newest verdict of the trade was quoted instead: UAMY's entry of 2026-12-22
    was shown with the review of its last stop change."""
    at = moment(hold["at"])
    near = []
    for r in reviews_of(trade_id):
        if not r.get("verdict") or r.get("decision") not in (hold["tool"], GATED[hold["tool"]]):
            continue
        try:
            after = (moment(r["at"]) - at).total_seconds()
        except (KeyError, TypeError, ValueError):
            after = None         # no time given: only an entry's can be told without one
        if hold["tool"] == "manage" and (after is None or not -60 <= after <= GATE_PASS_SEC):
            continue
        near.append((abs(after) if after is not None else float("inf"), len(near), r))
    return min(near)[2] if near else None


def history_lines(trip, printed=None):
    """How a past trade has fared since it was written: the later decisions it
    was shown at. A later trade counts once, however many of its decisions it
    was shown at: CSBR's +$1,242.41 was counted at its entry and again at its
    stop change (2026-12-22)."""
    printed = printed or Printed()
    with HOLDS_LOCK:
        shown = [h for h in HOLDS if trip["id"] in (h.get("shown") or []) and h.get("done")]
    if not shown:
        return []
    other = [h for h in shown if h["symbol"] != trip["symbol"]]
    named = sum(1 for h in other if experiences.names(h.get("words") or "", trip["symbol"]))
    counts = {"followed": [0, 0.0], "against": [0, 0.0]}
    said = {"followed": 0, "broke": 0, "misread": 0, "not shown": 0}
    last, last_after, seen = None, None, set()
    for h in shown:
        after = trade_after(h)
        if after is None:
            continue
        last, last_after = h, after
        if after["id"] in seen:
            continue
        seen.add(after["id"])
        outcomes = lesson_outcomes(trip["id"], after["id"])
        for o in outcomes:
            if o in said:
                said[o] += 1
        if "followed" in outcomes:
            counts["followed"][0] += 1
            counts["followed"][1] += after["pnl"]
        elif any(o in ("broke", "misread") for o in outcomes):
            counts["against"][0] += 1
            counts["against"][1] += after["pnl"]
    line = f"Since it, it was in front of you at {len(shown)} of your decisions"
    if other:
        line += f"; at those on other stocks you named {trip['symbol']} at {named} of {len(other)}"
    if any(said.values()):
        line += (f". The reviews of those decisions say: followed {said['followed']}, broke {said['broke']}, "
                 f"misread {said['misread']}")
    if counts["followed"][0] or counts["against"][0]:
        line += (f". Where you followed it: {counts['followed'][0]} trades, net {signed(counts['followed'][1])}; "
                 f"where you went against it: {counts['against'][0]}, net {signed(counts['against'][1])}")
    lines = [line + "."]
    h, after = (last, last_after) if last else (shown[-1], None)
    text = f"The last time, before your {h['tool']} on {h['symbol']} at {moment(h['at']):%Y-%m-%d %H:%M} UTC, "
    quote = experiences.hold_quote(h.get("words"))
    if quote and quote in printed.quotes:
        text += "you wrote what is quoted above"
    else:
        text += f"you wrote: \"{quote}\""
        printed.quotes.add(quote)
    if after is not None:
        text += f"; that trade ({after['id']}): {signed(after['pnl'])}"
        judged = review_of_hold(h, after["id"])
        if judged and review_key(judged) in printed.reviews:
            text += f"; the review of that {GATED[h['tool']]} is above"
        elif judged:
            text += f"; the review of that {GATED[h['tool']]}: {judged['verdict']}"
            printed.reviews.add(review_key(judged))
    lines.append(text + ".")
    return lines


def came_after(trip, printed=None):
    """The review of a past trade and how it has fared since: lines under it."""
    printed = printed or Printed()
    reviews = reviews_of(trip["id"])
    # A history above this trade may have printed one of its verdicts.
    out = [f"  The review of it (the review loop's verdict, not your words): "
           f"{review_line(r, review_key(r) in printed.reviews)}." for r in reviews]
    printed.reviews.update(review_key(r) for r in reviews)
    out += [f"  {line}" for line in history_lines(trip, printed)]
    return out


def shown_trade(trip, printed=None):
    printed = printed or Printed()
    return "\n".join([f"- {written_text(trip, printed)}"] + came_after(trip, printed))


def stock_history(symbol, printed=None):
    """The trader's closed trades in this stock, counted, and the newest in its
    own words, each with what came after it; with the texts and ids shown. A
    search for the closest past trade need not return the same stock (SKIL was
    traded three times on 2026-12-16, at -$936.23 in all), so the stock's own
    trades are shown, not searched."""
    current = SITUATIONS.app.trader_at(clock())
    trips = sorted((t for t in SITUATIONS.trips if t["symbol"] == symbol and t.get("trader") == current),
                   key=lambda t: t["opened"], reverse=True)
    if not trips:
        return "", [], []
    written = EXPERIENCES.state["written"]
    lines, texts, ids = [], [], []
    for t in trips[:STOCK_TRADES_SHOWN]:
        if written.get(t["id"]):
            texts.append(written[t["id"]])
        lines.append(shown_trade(t, printed))
        ids.append(t["id"])
    won = sum(t["pnl"] > 0 for t in trips)
    newest = f"; the newest {STOCK_TRADES_SHOWN}" if len(trips) > STOCK_TRADES_SHOWN else ""
    return (f"Your closed trades in {symbol} (counted from your fills): {len(trips)}, {won} won, net "
            f"{signed(round(sum(t['pnl'] for t in trips), 2))}{newest}:\n" + "\n".join(lines)), texts, ids


#: Past trades shown because their situation at the entry matches the stock's
#: now, beside those found by search: recall by the embedder alone separates
#: the trader's trades weakly (cosines 0.73-0.83).
SITUATION_TRADES_SHOWN = 2


def like_now(symbol, feats, exclude):
    """The trader's other past trades, each with the features it shares with
    the stock now: [(how many, opened, trip, which)]. Trades before count_from
    are among them: this recalls, it counts nothing."""
    current = SITUATIONS.app.trader_at(clock())
    out = []
    for t in SITUATIONS.all_trips:
        if t["symbol"] == symbol or t["id"] in exclude or t.get("trader") != current:
            continue
        have = t.get("features") or {}
        same = [k for k in feats if k in have and have[k] == feats[k]]
        out.append((len(same), t["opened"], t, same))
    return out


def moved_trades(symbol, feats, exclude, printed=None):
    """Up to OTHER_TRADES_SHOWN of the trader's other past trades whose stop it
    moved by hand, the ones entered most like this first, the newest among
    equals. By search alone 12 of the 15 shown at its stop changes had a stop
    it never moved (to 2026-12-22)."""
    moved = [row for row in like_now(symbol, feats, exclude) if row[2]["id"] in EXPERIENCES.moved]
    chosen = [t for _, _, t, _ in sorted(moved, key=lambda s: (s[0], s[1]), reverse=True)[:OTHER_TRADES_SHOWN]]
    if not chosen:
        return "", []
    return ("Your past trades in other stocks whose stop you moved by hand, those entered most like this one first:\n"
            + "\n".join(shown_trade(t, printed) for t in chosen)), [t["id"] for t in chosen]


def situation_trades(symbol, feats, exclude, printed=None):
    """Up to SITUATION_TRADES_SHOWN of the trader's other past trades whose
    entry matched the most of what is known of the stock now: only features
    known both now and for the trade are compared, and at least
    min(2, those known now) must match. Newest first among equals. Generic:
    the features are whatever the app's reads and its entry call tell. Trades
    before count_from are among them: this recalls, it counts nothing.

    What each shares is said under it, not once over them all: two trades can
    share different features. XTND's hold (2026-12-24) named "priced $2-5"
    over an XRX trade bought at 1.52."""
    if not feats:
        return "", []
    need = min(2, len(feats))
    scored = [row for row in like_now(symbol, feats, exclude) if row[0] >= need]
    if not scored:
        return "", []
    scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
    chosen = scored[:SITUATION_TRADES_SHOWN]
    words = getattr(SITUATIONS.app, "WORDS", {})
    printed = printed or Printed()
    lines = []
    for _, _, t, same in chosen:
        said = ", ".join(words[k].format(feats[k]) if k in words else f"{k} {feats[k]}" for k in sorted(same))
        lines += [f"- {written_text(t, printed)}", f"  It shares with {symbol} now: {said}."] + came_after(t, printed)
    return (f"Your past trades in other stocks that come closest to being entered in the situation {symbol} is in now, "
            f"each with what it shares:\n" + "\n".join(lines)), [t["id"] for _, _, t, _ in chosen]


#: What the main store holds of a stock that the hold shows nowhere else: the
#: broker's refusals, the control plane's reports, the owner's words. Fills,
#: closed trades and situation records are shown above, counted from the fills.
OTHER_KINDS = ("The broker rejected", "Control plane")


def stock_events(row, episode):
    block = recall(memory(), row, episode=episode, record=False)
    # The owner's words that do not name the stock are not about it: "scan
    # again" was shown as what memory held about TKLF (2026-12-18).
    names = [n for n in (row["symbol"], row["local_symbol"]) if n]
    about, general = [], []
    for m in (block.memories if block else []):
        if m.kind in MENTION_EXEMPT:
            named = any(experiences.names(m.text, n) for n in names)
            (about if named else general).append(f"- The owner said: \"{m.text}\"")
        elif m.text.startswith(OTHER_KINDS):
            about.append(f"- {m.text}")
    parts = []
    if about:
        parts.append(f"What else your memory holds about {row['symbol']}:\n" + "\n".join(about))
    if general:
        parts.append("What the owner has said to you before, not about this stock:\n" + "\n".join(general))
    return "\n\n".join(parts)


def gate_text(tool, symbol, blocks):
    what = GATED[tool]
    return (f"Held once by your memory: this {tool} call on {symbol} was not sent. Your memory of this {what}:\n\n"
            f"{blocks}\n\n"
            f"Before you call {tool} on {symbol} again:\n"
            f"1. Write, in one or two sentences, which of these records or past trades applies to this {what}, "
            f"and what happened in it.\n"
            f"2. Call {tool} again: as it was, changed, or not at all. For the next {GATE_PASS_SEC // 60} minutes "
            f"{'an' if tool[0] in 'aeiou' else 'a'} {tool} call on {symbol} goes straight through.")


def left_out_text(trips):
    """The closed trades a hold's counts are without, named: counts that miss
    the newest result must not read as whole."""
    return "Closed, but not in the counts below: the broker has not given the result yet.\n" + "\n".join(
        f"- {t['symbol']}: {t['side']} {t['qty']:g} at {t['entry']:.4g}, opened {moment(t['opened']):%Y-%m-%d %H:%M} "
        f"UTC, closed {moment(t['closed']):%Y-%m-%d %H:%M} UTC at {t['exit']:.4g}" for t in trips)


def write_experiences(decided_at=None, wait=None):
    """Write every experience due: on the experiences thread, and at a hold,
    where the trip that closed minutes ago is due at once (the held entry ends
    its review window). At a hold the lock is waited for briefly; a hold
    never waits long for a writer."""
    if SITUATIONS is None or EXPERIENCES is None or not SITUATIONS.all_trips:
        return 0
    if not EXPERIENCES_LOCK.acquire(timeout=-1 if wait is None else wait):
        return 0
    try:
        with HOLDS_LOCK:
            holds = [dict(h) for h in HOLDS]
        trips = SITUATIONS.all_trips
        return EXPERIENCES.refresh(experience_memory(), trips, {t["id"]: t["features"] for t in trips},
                                   SITUATIONS.trip_tasks, now=clock(), manages=manages(), holds=holds,
                                   decided_at=decided_at, counted={t["id"] for t in SITUATIONS.trips})
    finally:
        EXPERIENCES_LOCK.release()


def manages():
    """The trader's manage tasks: (when written, symbol, stop)."""
    if not CONTROL_DB or not os.path.exists(CONTROL_DB):
        return []
    with readonly(CONTROL_DB) as db:
        out = []
        for created, body in db.execute("SELECT created, body FROM tasks WHERE kind = 'manage'"):
            b = json.loads(body)
            symbol = str((b.get("contract_shown") or {}).get("symbol") or "").upper()
            out.append((moment(created), symbol, (b.get("exits") or {}).get("stop_loss")))
        return out


def call_features(tool, args, symbol, instrument_id=None):
    """What the enter call itself tells of its situation, where the app says:
    the side, how it enters. No read can tell them. The app is given the call
    with "quote_now", the stock's last quote if it was read within
    QUOTE_FRESH: whether a limit rests or takes is told only against it. Two
    months of a future share a symbol, so a quote of another instrument than
    the one entered is left out."""
    named = getattr(SITUATIONS.app, "features_of_call", None)
    if tool != "enter" or named is None:
        return {}
    try:
        quote, when, quoted = SITUATIONS.quotes.get(symbol, (None, None, None))
        same = None in (quoted, instrument_id) or quoted == instrument_id
        if quote and same and clock() - when <= QUOTE_FRESH:
            args = {**args, "quote_now": quote}
        return dict(named(args) or {})
    except Exception:          # noqa: BLE001 -- the call's features unknown: the reads' stand
        log.exception("features_of_call failed")
        return {}


#: The broker's recorder reads the account every 30 s. When three of its reads
#: are missed, what is held and what rests is not known.
ACCOUNT_FRESH_SEC = 90
#: An order in one of these no longer rests; Alpaca's replaced order is a new one.
ORDER_ENDED = ("Filled", "Cancelled", "ApiCancelled", "Inactive", "Replaced")


def held_and_stops(instrument_id):
    """(position, [its stop orders resting at the broker]) from broker.db;
    (None, []) when not known. The recorder's last read can be 30 s old and miss
    the very fill that needs covering, so what the action log has had since is
    added: each fill, and each order as an event or a call's answer gave it
    (a stop only moved in price raises no event)."""
    with readonly(BROKER_DB) as db:
        live = {r["kind"]: r for r in db.execute("SELECT * FROM live_state WHERE kind IN ('positions', 'orders')")}
        if len(live) < 2 or any(r["error"] or not r["recorded_at"] or
                                abs((clock() - moment(r["recorded_at"])).total_seconds()) > ACCOUNT_FRESH_SEC
                                for r in live.values()):
            return None, []
        read_at = live["positions"]["recorded_at"]
        since = db.execute("SELECT ts, kind, result FROM actions WHERE ts > ? AND changes_account = 1 "
                           "AND kind IN ('fill', 'order_status', 'call') AND result IS NOT NULL ORDER BY id",
                           (min(read_at, live["orders"]["recorded_at"]),)).fetchall()

    def named(row):
        return (row.get("contract") or {}).get("instrument_id") == instrument_id

    position = sum(float(p.get("position") or 0) for p in json.loads(live["positions"]["data"]) if named(p))
    orders = {str(o.get("perm_id")): o for o in json.loads(live["orders"]["data"]) if named(o)}
    for row in since:
        result = json.loads(row["result"])
        if row["kind"] != "fill":
            for o in dicts_of(result, lambda d: d.get("perm_id") and d.get("order_type"), []):
                if named(o):
                    orders[str(o["perm_id"])] = o
        elif row["ts"] > read_at and named(result):
            position += float(result.get("shares") or 0) * (1 if bought(result.get("side")) else -1)
    closing = "SELL" if position > 0 else "BUY"
    return round(position, 8), [o for o in orders.values() if o.get("action") == closing
                                and str(o.get("order_type")).startswith(("STP", "TRAIL"))
                                and o.get("status") not in ORDER_ENDED]


def uncovered(args, row):
    """Why a manage call is not a stop change but cover for shares that have
    none, or None: the position has no stop at the broker, or the stop asked for
    is the one resting there, for less than is held. NUAI, 2026-12-23: 3,200
    shares waited out a hold with no stop, the call asking only that the stop
    under the other 274 cover them too."""
    asked = number(args.get("stop_loss"))
    if row is None or (asked is None and number(args.get("trail")) is None):
        return None                     # it puts no stop in force
    position, stops = held_and_stops(row["id"])
    if not position:
        return None
    if not stops:
        return f"{position:g} held with no stop at the broker"
    covered = sum(float(o.get("quantity") or 0) - float(o.get("filled") or 0) for o in stops)
    prices = [number(o.get("stop_price")) for o in stops]
    if asked is None or any(p is None or abs(p - asked) > 1e-9 for p in prices) or covered > abs(position) - 1e-9:
        return None
    return f"the stop asked for, {asked:g}, is the one at the broker, which covers {covered:g} of {position:g} held"


def record_let_through(body, symbol, why):
    """Kept apart from the holds, which count the decisions memory was shown
    at. Without it a call let through on purpose reads as a gate that was down."""
    STATUS["gate_let_through"] += 1
    log.info("manage on %s let through: %s", symbol, why)
    with open(LET_THROUGH_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"tool_use_id": body.get("tool_use_id"), "session": body.get("session_id") or "",
                             "symbol": symbol, "tool": "manage", "at": clock().isoformat(), "why": why}) + "\n")


def gate_for(body):
    """{"hold": true, "text": ...} when this enter or manage call is to be held
    and shown the trader's memory of the decision; {"hold": false} to let it
    through."""
    tool = transcript.tool_name_short(body.get("tool_name"))
    if tool not in GATED or SITUATIONS is None or EXPERIENCES is None:
        return {"hold": False}
    args = body.get("tool_input") or {}
    contract = args.get("contract") if isinstance(args.get("contract"), dict) else {}
    row = instrument_of(contract)
    symbol = str((row["symbol"] if row else None) or contract.get("symbol") or "").upper()
    if not symbol:
        return {"hold": False}
    session = body.get("session_id") or ""
    now = time.time()
    with HELD_LOCK:
        for key in [k for k, at in HELD.items() if now - at > GATE_PASS_SEC]:
            del HELD[key]
        if (session, symbol, tool) in HELD:
            return {"hold": False}
    if tool == "manage":
        try:
            why = uncovered(args, row)
        except Exception as exc:      # noqa: BLE001 -- the account not read: held, as any stop change
            why = None
            STATUS["gate_error"] = f"{type(exc).__name__}: {exc}"
            log.exception("reading the account at the gate failed")
        if why:
            record_let_through(body, symbol, why)
            return {"hold": False}
    # A trade that closed seconds ago is in this hold's counts, or named as
    # missing from them.
    left_out = []
    try:
        left_out = SITUATIONS.recount()
    except Exception as exc:          # noqa: BLE001 -- the hold goes on with the last count
        STATUS["situations_error"] = f"{type(exc).__name__}: {exc}"
        log.exception("counting the closed trades at the gate failed")
    # The trip that closed minutes ago is due now: this held call ends its
    # review window, and without it a re-entry saw "not written yet".
    try:
        write_experiences(decided_at=clock(), wait=GATE_WRITE_WAIT_SEC)
    except Exception as exc:          # noqa: BLE001 -- the hold goes on with what is written
        STATUS["experiences_error"] = f"{type(exc).__name__}: {exc}"
        log.exception("writing experiences at the gate failed")
    path = body.get("transcript_path") or ""
    rows = transcript.read(path) if path else []
    episode = WRITER.episode(row["id"]) if row else None
    printed = Printed()
    history, shown, ids = stock_history(symbol, printed)
    counts = SITUATIONS.lines([symbol]) if tool == "enter" else stop_counts(symbol)
    parts = [history, counts] if tool == "enter" else [counts, history]
    if tool == "enter":
        parts.insert(1, passes.stock_text(kept_passes(), symbol))
    feats, when = SITUATIONS.now.get(symbol, ({}, None))
    feats = dict(feats) if when is not None else {}
    feats.update(call_features(tool, args, symbol, row["id"] if row else None))
    choose = situation_trades if tool == "enter" else moved_trades
    matched, matched_ids = choose(symbol, feats, set(ids), printed)
    if matched:
        parts.append(matched)
        ids += matched_ids
        shown += [EXPERIENCES.state["written"][i] for i in matched_ids if EXPERIENCES.state["written"].get(i)]
    cue = EXPERIENCES.cue(symbol, feats, own_texts(rows))
    if tool == "enter":
        cue = f"{call_words(args)}. {cue}"
    if tool == "manage":
        cue = f"Holding {symbol} and moving the stop by hand. {cue}"
    # Its trades in this stock, and those in its situation, are shown above;
    # the search brings the others: at a stop change, what the trades with a
    # moved stop leave of the number.
    room = OTHER_TRADES_SHOWN - (len(matched_ids) if tool == "manage" else 0)
    block = experience_memory().context(cue, per_read_max=room, episode=episode,
                                        present="\n".join(shown)) if room > 0 else None
    recalled = {}
    if block:
        parts.append(f"The closest of your other past trades, in your own words:\n{quoted_once(block.text, printed)}")
        STATUS["experience_blocks"] += 1
        trips = trip_by_id()
        recalled = {int(m.id): str(m.key).split(":", 1)[1] for m in block.memories
                    if str(getattr(m, "key", "") or "").startswith("experience:")}
        found = list(recalled.values())
        after = []
        for tid in found:
            ids.append(tid)
            if tid in trips:
                lines = came_after(trips[tid], printed)
                if lines:
                    after.append(f"- {tid}:\n" + "\n".join(lines))
        if after:
            parts.append("What came after those trades:\n" + "\n".join(after))
    parts.append(stock_events(row or {"symbol": symbol, "local_symbol": None}, episode))
    parts = [p for p in parts if p]
    if not parts:
        return {"hold": False}
    if left_out:
        parts.insert(0, left_out_text(left_out))
    with HELD_LOCK:
        HELD[(session, symbol, tool)] = now
    text = gate_text(tool, symbol, "\n\n".join(parts))
    STATUS["gate_holds"] += 1
    if path and body.get("tool_use_id"):
        with HOLDS_LOCK:
            HOLDS.append({"tool_use_id": body["tool_use_id"], "session": session, "symbol": symbol, "tool": tool,
                          "at": clock().isoformat(), "transcript": path,
                          "shown": list(dict.fromkeys(ids)), "words": None, "done": False})
            save_json(HOLDS_PATH, HOLDS)
    if block and block.request_id and path and body.get("tool_use_id"):
        with PENDING_LOCK:
            PENDING.append({"request_id": block.request_id, "transcript": path, "store": "experience",
                            "tool_use_id": body["tool_use_id"], "block": text, "at": time.time(),
                            "symbol": symbol, "recalled": recalled})
            save_pending()
    return {"hold": True, "text": text}


@app.post("/gate")
async def gate(request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body must be JSON"}, 400)
    from starlette.concurrency import run_in_threadpool

    def safe():
        try:
            return gate_for(body)
        except Exception as exc:          # noqa: BLE001 -- a fault here lets the call through
            STATUS["gate_error"] = f"{type(exc).__name__}: {exc}"
            log.exception("gate failed")
            return {"hold": False}
    return await run_in_threadpool(safe)


# -- the review loop's verdicts -----------------------------------------------
#
# The owner, 2026-12-17: the review's judgment reaches the trader's memory.
# The review loop judges each decision against what was known and against the
# trader's own earlier lessons; until now its verdicts stayed in its reports,
# and the trader learned only from its own reading of a trade (OCC's second,
# a misread lesson that paid). Each verdict is kept in a store of its own,
# attributed to the reviewer ("external"), and shown under the trade it
# judged, labelled as the review's, never as the trader's words.

REVIEW_FIELDS = ("trade", "decision", "at", "verdict", "lessons", "repeated", "contradicts")


def review_key(r):
    return f"review:{r['trade']}:{r.get('decision') or ''}:{r.get('at') or ''}"


def keep_review(r):
    """Keep one verdict; False when it is already kept as it is."""
    r = {k: r.get(k) for k in REVIEW_FIELDS}
    key = review_key(r)
    with REVIEWS_LOCK:
        if REVIEWS.get(key) == r:
            return False
    text = f"Review of {r['trade']} by the review loop, not the trader: {review_line(r)}."
    try:
        review_memory().remember(text, kind="event", key=key, attribution="external", source="review")
    except ValueError as exc:          # aimemory refuses text holding a credential
        log.warning("review %s not kept in the store: %s", key, exc)
    with REVIEWS_LOCK:
        REVIEWS[key] = r
        save_json(REVIEWS_PATH, REVIEWS)
    return True


@app.post("/review")
async def review(request: Request):
    """One verdict of the review loop, or a list of them: {"trade", "decision",
    "at", "verdict", "lessons": [{"from", "lesson", "outcome"}], "repeated",
    "contradicts"}. Idempotent: a verdict kept as it is writes nothing."""
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body must be JSON"}, 400)
    items = body if isinstance(body, list) else [body]
    if REVIEW_ROOT is None:
        return JSONResponse({"error": "no review store: this instance has no situations"}, 409)
    bad = [i for i, r in enumerate(items) if not isinstance(r, dict) or not r.get("trade")]
    if bad:
        return JSONResponse({"error": f"items {bad} have no trade"}, 400)
    from starlette.concurrency import run_in_threadpool
    kept = await run_in_threadpool(lambda: sum(keep_review(r) for r in items))
    return {"kept": kept, "received": len(items)}


# -- what the trader turned down -------------------------------------------------
#
# Until 2026-12-18 only its trades taught it: on 12-17 it passed on XPON,
# SKIL and TMCR as "no news, a pattern that has lost for me", they ran 56 to
# 69%, and nothing kept that. An audit by the app judges each pass on what was
# known, then measures it; passes.py counts and words it. A pass is made where
# no enter call is, so the gate cannot show it: what tells the trader of a
# stock (the app's alert) asks /passes/like and carries the answer.

def kept_passes():
    with PASSES_LOCK:
        return list(PASSES.values())


def keep_pass(p):
    """Keep one; False when it is already kept as it is."""
    p = {k: p.get(k) for k in passes.FIELDS}
    p["symbol"] = str(p["symbol"]).upper()
    with PASSES_LOCK:
        if PASSES.get(p["id"]) == p:
            return False
    if not p.get("bought"):
        try:
            review_memory().remember(f"The trader passed on {passes.pass_line(p)}", kind="event", key=f"pass:{p['id']}",
                                     attribution="external", source="review")
        except ValueError as exc:          # aimemory refuses text holding a credential
            log.warning("pass %s not kept in the store: %s", p["id"], exc)
    with PASSES_LOCK:
        PASSES[p["id"]] = p
        save_json(PASSES_PATH, PASSES)
    return True


@app.post("/pass")
async def keep_passes(request: Request):
    """One pass (or buy) of the daily audit, or a list: passes.FIELDS.
    Idempotent by id: one kept as it is writes nothing."""
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body must be JSON"}, 400)
    items = body if isinstance(body, list) else [body]
    if REVIEW_ROOT is None:
        return JSONResponse({"error": "no review store: this instance has no situations"}, 409)
    bad = {i: why for i, p in enumerate(items) if (why := passes.wrong_with(p))}
    if bad:
        return JSONResponse({"error": f"items refused: {bad}"}, 400)
    from starlette.concurrency import run_in_threadpool
    kept = await run_in_threadpool(lambda: sum(keep_pass(p) for p in items))
    return {"kept": kept, "received": len(items)}


def counted_trades():
    """The closed trades the trader's record counts, as a hold counts them;
    None where no situations are kept or none is counted yet."""
    if SITUATIONS is None or not SITUATIONS.trips:
        return None
    current = SITUATIONS.app.trader_at(clock())
    return [t for t in SITUATIONS.trips if t.get("trader") == current]


@app.post("/passes/like")
async def passes_like(request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body must be JSON"}, 400)
    return {"text": passes.like_text(kept_passes(), str(body.get("symbol") or "").upper(), body.get("features") or {},
                                     str(body.get("said") or ""), str(body.get("measure") or ""),
                                     counted_trades())}


#: A prompt the harness wrote, not a person: a background task's notice, a
#: hook's or a command's output, another session's message, an interrupt.
#: Kept as the owner's words, a compaction agent's task notification was shown
#: as "The owner said" at every hold (MEI's 2026-12-17 19:45 UTC, cycle 29).
MACHINE_PROMPT = re.compile(r"^\s*(<(task-notification|system-reminder|command-name|command-message|command-args|"
                            r"local-command-stdout|local-command-caveat|cross-session-message|"
                            r"user-prompt-submit-hook)\b|\[Request interrupted)")


def owner_typed(text):
    """Whether a prompt is something a person typed, with a word in it: "."
    was shown at three holds as what the owner had said (2026-12-18)."""
    return any(ch.isalnum() for ch in text) and text.lower() not in ("begin", "continue") and not MACHINE_PROMPT.match(text)


def drop_machine_utterances(handle):
    """Retire the utterances already kept that a person never typed. Revoked,
    not erased: the row stays, out of every block. How many."""
    rows = handle.store.db.execute("SELECT id, text FROM memories WHERE kind = 'utterance' AND status = 'live' "
                                   "AND user_id = ?", (IDENTITY,)).fetchall()
    dropped = 0
    for mid, text in rows:
        if not owner_typed(str(text).strip()):
            dropped += bool(handle.revoke(mid))
    return dropped


@app.post("/utterance")
async def utterance(request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body must be JSON"}, 400)
    text = str(body.get("prompt") or "").strip()
    if not owner_typed(text):
        return {"kept": False}
    from starlette.concurrency import run_in_threadpool
    await run_in_threadpool(lambda: memory().remember(text, kind="utterance", attribution="user",
                                                      source=f"session:{body.get('session_id') or ''}"))
    return {"kept": True}


@app.get("/health")
def health():
    with PENDING_LOCK:
        waiting = len(PENDING)
    return {"version": __version__, "healthy": healthy(), "cursors": WRITER.state["cursors"],
            "written": WRITER.written, "labels_waiting": waiting,
            "labelled": STATUS["labelled"], "writer_error": STATUS["writer_error"],
            "labeller_error": STATUS["labeller_error"],
            "situations": (len(SITUATIONS.records) if SITUATIONS is not None else None),
            "situations_error": STATUS["situations_error"],
            "experiences": (sum(1 for v in EXPERIENCES.state["written"].values() if v)
                            if EXPERIENCES is not None else None),
            "experience_blocks": STATUS["experience_blocks"], "experiences_error": STATUS["experiences_error"],
            "gate_holds": STATUS["gate_holds"], "gate_let_through": STATUS["gate_let_through"],
            "gate_error": STATUS["gate_error"],
            "holds_kept": len(HOLDS), "holds_with_words": sum(1 for h in HOLDS if h.get("words")),
            "reviews": len(REVIEWS), "passes": len(PASSES),
            "hindsight": (len(SITUATIONS.state.get("hindsight") or {}) if SITUATIONS is not None else None)}


# -- the labeller -----------------------------------------------------------

def save_pending():
    tmp = PENDING_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(PENDING, fh)
    os.replace(tmp, PENDING_PATH)


def named_trades(recalled, symbol, words):
    """(used, unused) of the memories a hold recalled, by whether the trader's
    words at it name the trade's stock; both empty when they name none. A trade
    in the held stock is left out: its ticker is written anyway."""
    used, unused = [], []
    for mid, trade in (recalled or {}).items():
        stock = trade.rsplit("-", 1)[0]
        if stock != symbol:
            (used if experiences.names(words, stock) else unused).append(int(mid))
    return (used, unused) if used else ([], [])


def label_once():
    with PENDING_LOCK:
        items = list(PENDING)
    done = []
    for item in items:
        rows = transcript.read(item["transcript"])
        at = transcript.result_index(rows, item["tool_use_id"])
        old = time.time() - item["at"] > LABEL_GIVE_UP_SEC
        if at is None:
            if old:
                done.append(item)
            continue
        text, args, complete = transcript.reply_span(rows, at)
        if not complete and not old:
            continue
        present = transcript.text(rows[:at + 1]).replace(item["block"], "")
        store = experience_memory() if item.get("store") == "experience" else memory()
        store.reply(item["request_id"], text, present=present, tool_args=args)
        # The trader answers most holds in its thinking and names a trade by its
        # ticker, which reply() cannot read as use: 115 labels, none "used".
        words, _, _ = transcript.reply_span(rows, at, thinking=True)
        used, unused = named_trades(item.get("recalled"), item.get("symbol"), words)
        if used:
            store.feedback(item["request_id"], used=used, unused=unused)
        STATUS["labelled"] += 1
        done.append(item)
    if done:
        with PENDING_LOCK:
            PENDING[:] = [p for p in PENDING if p not in done]
            save_pending()


def hold_words_once():
    """What the trader wrote after each hold, once it has moved on (its next
    wait, or ten calls): kept with the hold, for the experience of the trade
    the call led to and for the history of each past trade it was shown."""
    with HOLDS_LOCK:
        waiting = [h for h in HOLDS if not h.get("done")]
    if not waiting:
        return
    changed = False
    for h in waiting:
        rows = transcript.read(h["transcript"])
        at = transcript.result_index(rows, h["tool_use_id"])
        old = time.time() - moment(h["at"]).timestamp() > LABEL_GIVE_UP_SEC
        if at is None:
            if old:
                h["done"] = changed = True
            continue
        text, args, complete = transcript.reply_span(rows, at, thinking=True)
        if not complete and not old:
            continue
        h["words"] = text.strip() or None
        h["done"] = changed = True
    if changed:
        with HOLDS_LOCK:
            save_json(HOLDS_PATH, HOLDS)


def label_and_keep():
    label_once()
    hold_words_once()


def attempt(name, job):
    """One pass of a background job; what failed is in /health, and the next
    pass tries again."""
    try:
        job()
        STATUS[f"{name}_error"] = None
        FAILED_PASSES[name] = 0
    except Exception as exc:          # noqa: BLE001 -- reported in /health, retried next pass
        STATUS[f"{name}_error"] = f"{type(exc).__name__}: {exc}"
        FAILED_PASSES[name] = FAILED_PASSES.get(name, 0) + 1
        log.exception("%s failed", name)


def healthy():
    """False while the writer is failing, or the situations or experiences have
    failed UNHEALTHY_PASSES times running: one failure clears itself on the
    next pass. The labeller is left out, since it asks a model outside."""
    return STATUS["writer_error"] is None and all(
        FAILED_PASSES.get(name, 0) < UNHEALTHY_PASSES for name in ("situations", "experiences"))


def loop(name, every, job):
    while True:
        attempt(name, job)
        time.sleep(every)


def main():
    global ROOT, WRITER, BROKER_DB, PENDING_PATH, SITUATIONS, EXPERIENCES, EXPERIENCE_ROOT, CONTROL_DB
    global REVIEW_ROOT, HOLDS_PATH, LET_THROUGH_PATH, REVIEWS_PATH, PASSES_PATH
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("aitrader").setLevel(logging.INFO)
    cfg = config.load()
    if cfg["memory"] is None:
        log.error("not starting: %s", broker_config.absent("memory"))
        sys.exit(2)
    # A stored winning tool sequence would be a playbook chosen by
    # survivorship: off, before aimemory reads its config.
    os.environ["AIMEM_PROCEDURES"] = "0"
    import uvicorn
    from aimemory import MemorySystem

    m = cfg["memory"]
    os.makedirs(m["state_dir"], exist_ok=True)
    ROOT = MemorySystem.open(config.db_path(m), identity=IDENTITY)
    dropped = drop_machine_utterances(ROOT)
    if dropped:
        log.info("retired %d utterances the harness wrote, not the owner", dropped)
    BROKER_DB = broker_config.db_path(cfg["broker"])
    CONTROL_DB = cfg["control_db"]
    WRITER = Writer(None, BROKER_DB, cfg["control_db"], config.state_path(m))
    PENDING_PATH = os.path.join(m["state_dir"], "labels.json")
    if os.path.exists(PENDING_PATH):
        with open(PENDING_PATH, encoding="utf-8") as fh:
            PENDING.extend(json.load(fh))

    def write():
        WRITER.poll()

    def writer_thread():
        WRITER.memory = memory()
        loop("writer", WRITE_EVERY_SEC, write)

    threading.Thread(target=writer_thread, name="writer", daemon=True).start()
    HOLDS_PATH = os.path.join(m["state_dir"], "holds.json")
    if os.path.exists(HOLDS_PATH):
        with open(HOLDS_PATH, encoding="utf-8") as fh:
            HOLDS.extend(json.load(fh))
    LET_THROUGH_PATH = os.path.join(m["state_dir"], "let_through.jsonl")
    REVIEWS_PATH = os.path.join(m["state_dir"], "reviews.json")
    if os.path.exists(REVIEWS_PATH):
        with open(REVIEWS_PATH, encoding="utf-8") as fh:
            REVIEWS.update(json.load(fh))
    PASSES_PATH = os.path.join(m["state_dir"], "passes.json")
    if os.path.exists(PASSES_PATH):
        with open(PASSES_PATH, encoding="utf-8") as fh:
            PASSES.update(json.load(fh))
    threading.Thread(target=loop, args=("labeller", LABEL_EVERY_SEC, label_and_keep), name="labeller",
                     daemon=True).start()
    if m["situations"]:
        SITUATIONS = Situations(m["situations"], BROKER_DB, cfg["control_db"],
                                (cfg["broker"]["backend"].get("roles") or {}).get("trader"),
                                broker_config.base_url(cfg["broker"]),
                                os.path.join(m["state_dir"], "situations.json"), config.db_path(m),
                                count_from=m["count_from"])
        threading.Thread(target=loop, args=("situations", SITUATIONS_EVERY_SEC,
                                             lambda: SITUATIONS.refresh(memory())),
                         name="situations", daemon=True).start()
        EXPERIENCE_ROOT = ROOT.for_identity("experience", database=os.path.join(m["state_dir"], "experience.db"))
        REVIEW_ROOT = ROOT.for_identity("review", database=os.path.join(m["state_dir"], "review.db"))
        EXPERIENCES = Experiences(SITUATIONS.app, os.path.expanduser("~/.claude/projects"),
                                  os.path.join(m["state_dir"], "experiences.json"),
                                  resolve=symbol_of_contract, order_of=order_of)
        threading.Thread(target=loop, args=("experiences", EXPERIENCES_EVERY_SEC, write_experiences),
                         name="experiences", daemon=True).start()
    host, port = config.listen_address(m)
    log.info("aitrader-memory %s: %s, broker.db %s, control.db %s, listening on %s:%d", __version__,
             config.db_path(m), BROKER_DB, cfg["control_db"], host, port)
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning")
    finally:
        ROOT.close()


if __name__ == "__main__":
    main()
