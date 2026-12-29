"""The trader's experience: each closed trade in its own words, recalled by situation.

A trader learns from what happened to it: it set a stop, said why, and saw
what the price did. Facts by ticker (writer.py) bring a trade back only when
the same stock is read again, and the record by situation (situations.py)
counts outcomes but cannot say why one was lost. Neither carried NWGL's
lesson to SKIL: on 2026-12-15 at 19:50 UTC the trader wrote, after a stop
inside the noise, "on a name swinging 0.4 in 3 seconds a 5% stop is inside
the noise"; on 2026-12-16 at 14:55, in the same session, never compacted, it
set a stop inside swings it had just measured on SKIL and lost $468. The
lesson was in its context, 19 hours back, and nothing brought it forward
(the owner, 2026-12-16: "we need experience, we need memory, we need to
learn").

So for every closed trade this writes one experience: the situation it was
entered in, what the trader wrote about the stock before the entry, the
entry, its first stop, the exit and the P&L, and what the trader wrote after
it closed (its notes included). Its words come from its own transcript; the
numbers from the broker's fills and the control plane's tasks. It is kept
attributed to the agent, in a store of its own, so a search there returns
only experiences.

When the trader reads a stock, the store is searched with the situation that
stock is in now and the trader's own recent words about it, not with the
ticker: a halting no-news runner swinging wildly brings back the last such
trade, whatever its symbol. `present` is the recent part of the session, not
all of it, so an experience shown hours ago comes back when it bears again.

Needs the app's situations module (trips, features, words): no situations,
no experiences.
"""

import glob
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone

log = logging.getLogger("aitrader.memory")

#: How long before an entry the trader's words about the stock are its reasons.
BEFORE = timedelta(minutes=20)
#: An entry task can be armed long before it fires.
ARMED_UP_TO = timedelta(hours=8)
#: A call the opening fill names by its order_ref is the entry if it was made
#: within this long before the fill: a GTC order can rest for days.
TAGGED_UP_TO = timedelta(days=14)
#: After a close, its review is what the trader writes until its next entry,
#: or this long when it makes none.
AFTER = timedelta(minutes=30)
#: A note headed with the stock is its trade's lesson however late in this time
#: it is saved, until the stock is entered again: both WYY trades of 2026-12-22
#: lost theirs, saved 79 and 122 minutes after they closed.
NOTE_UP_TO = timedelta(days=3)
#: The most of the trader's words kept: what it saw before the entry, what it
#: wrote after the close when it saved no note, and its note's lesson. The
#: second has room for the narration that comes in with its resolutions: at 350,
#: "I'm confirming the rest is out and looking for a cause" cut the end off
#: XRX-20261228191055's lesson.
SAW_MAX = 350
AFTER_MAX = 450
LESSON_MAX = 600
#: Words in the form of a ticker that name no stock. One missing here only ends
#: early what is kept of a message; a stock taken for a plain word would put
#: what was said of it in another's trade.
ABBREVIATIONS = frozenset(
    "ET EST EDT UTC AM PM US USA UK EU USD AI FDA SEC CEO CFO IPO ETF NYSE IBKR CPI FOMC GDP HOD LOD ATH VWAP EMA SMA RSI "
    "ATR EPS LMT STP MKT GTC RTH SSR OK".split())
#: The transcript text, from its end, that counts as what the trader has in
#: front of it now; an experience shown before that is shown again.
RECENT_ROWS = 80
#: The trader's recent words about a stock that go in the search, and how far
#: back they are read: what it said about SKIL came 12-22 minutes before it
#: entered, past the last 80 rows.
CUE_WORDS = 1200
CUE_WINDOW = timedelta(minutes=30)
#: Items kept from one transcript record.
ITEM_MAX = 4000
#: The calls that open a trade. A bracket is one: the futures trader opened
#: M6E (2026-11-23) and others with place_bracket_order, and with it missing
#: their entries were never found and no experience was written for them.
ENTRY_TOOLS = ("enter", "place_order", "place_bracket_order")
#: The shape of an experience's text. When it changes, every experience is
#: written again under its key, which replaces the old one. 4: hindsight,
#: the trader's words at the hold, stop moves made with its own orders.
FORMAT = 4
#: The most of what the trader wrote at a hold kept in an experience.
HOLD_WORDS_MAX = 400
#: How an experience gives them. The gate looks for this sentence in the texts it
#: shows, to print one quote once at a hold.
SAID_AT_HOLD = "At the hold before it you wrote: \"{}\""

#: How the trader moved its stop by hand during a trade, the decision the
#: record of stop moves is kept by: raised while the stop was still under
#: the entry (FRVO-20261216165001: into the chop, shaken out at 16.24 and the
#: stock back at 16.33 two minutes later), raised to the entry or past it, or
#: never moved by hand (a trail the control plane moves is not a hand move).
STOP_UNDER = "raised the stop while it was still under the entry"
STOP_TO_ENTRY = "raised the stop to the entry or past it, never while under it"
STOP_LEFT = "never moved the stop by hand"
#: A trip with no stop memory can read: neither a control task's nor one of
#: the trader's own stop orders. Saying "never moved" of it was false: the
#: futures trader moved its stops with place_order on most of 16 trades and
#: was shown "never moved the stop by hand: 16, 10 won".
STOP_UNKNOWN = "had no stop memory could read"


def opening_action(trip):
    return "BUY" if trip["side"] == "long" else "SELL"


def closing_action(trip):
    return "SELL" if trip["side"] == "long" else "BUY"


def stops_in(trip, manages):
    """The stops set during a trip, oldest first: [(time, stop)]. `manages` is
    [(time, symbol, stop, action)]: the trader's manage tasks (action None,
    the closing side by what a manage is) and its own stop orders and stop
    changes (action the order's side; only the closing side is a stop)."""
    opened, closed = moment(trip["opened"]), moment(trip["closed"])
    out = []
    for at, symbol, stop, *rest in manages:
        action = rest[0] if rest else None
        if symbol == trip["symbol"] and opened <= at <= closed and stop is not None \
                and (action is None or str(action).upper() == closing_action(trip)):
            out.append((at, stop))
    return sorted(out, key=lambda m: m[0])


def first_set(trip, manages):
    """The first stop the trader set during a trip, when no task gave one."""
    stops = stops_in(trip, manages)
    return stops[0][1] if stops else None


def stop_moves(trip, manages, first=None):
    """The stops the trader moved by hand during a trip: [(time, stop)]. A stop
    set where the stop already was is no move: the manage that set OCC's first
    stop at its entry (2026-12-17 13:45) was listed as one, and its experience
    said it moved the stop by hand and never did."""
    moves, current = [], first
    for at, stop in stops_in(trip, manages):
        if current is not None and abs(stop - current) <= 1e-9:
            continue
        if current is None:
            current = stop          # the first stop the trader's own orders set
            continue
        moves.append((at, stop))
        current = stop
    return moves


def stop_decision(trip, first, moves):
    """Which of the stop decisions a trip made."""
    if first is None and not moves:
        return STOP_UNKNOWN
    side = 1 if trip["side"] == "long" else -1
    entry = trip["entry"]
    raised = [s for _, s in moves if first is None or (s - first) * side > 1e-9]
    if any((entry - s) * side > 1e-9 for s in raised):
        return STOP_UNDER
    if raised:
        return STOP_TO_ENTRY
    return STOP_LEFT


def moment(text):
    at = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def short(name):
    return str(name or "").rsplit("__", 1)[-1]


def named_at(text, symbol):
    """Where a text first names the stock, or None."""
    found = re.search(rf"(?<![A-Za-z0-9]){re.escape(symbol)}(?![A-Za-z0-9])", text or "")
    return found.start() if found else None


def names(text, symbol):
    return named_at(text, symbol) is not None


def owners_rule(note, traded):
    """Whether a note records the owner's rule, not what a trade taught: it is
    tagged so, or it is of type feedback and its headline names no traded
    stock. The type alone does not tell: the trader saved its own lesson on
    FRVO's stop (2026-12-16) as feedback, under a headline that names FRVO."""
    return "owner-rule" in (note.get("tags") or ()) \
        or (note.get("type") == "feedback" and headline_stock(note, traded) is None)


def closeness(note, symbol, traded):
    """How closely a note that names the stock is about its trade, by its
    headline (its description, and its name, written in small letters): 3 when
    one of them names the stock and no other of the `traded` stocks; 2 when
    one names it before any other, or neither names a traded stock; 1 when the
    stock comes after another there, as in a note for several trades; 0 when
    only other stocks are there and the body names this one in passing, or the
    note is the owner's rule. 3 is apart from 2 because a note on three losses
    that listed AIIO first (2026-12-23) took the place of AIIO's own."""
    if owners_rule(note, traded):
        return 0
    first = mine = other = False
    for headline in (str(note.get("description") or ""), str(note.get("name") or "").upper()):
        at = named_at(headline, symbol)
        rest = [p for p in (named_at(headline, s) for s in traded if s != symbol) if p is not None]
        if at is not None and not rest:
            return 3
        first = first or (at is not None and all(at <= p for p in rest))
        mine, other = mine or at is not None, other or bool(rest)
    return 2 if first else 1 if mine else 0 if other else 2


def headed(note, symbol, traded):
    """Whether a note's headline itself names the stock, before any other of
    the `traded` stocks. closeness() is also 2 for a headline that names no
    traded stock, and a stock just entered is not one until its trade closes."""
    named = names(str(note.get("description") or ""), symbol) or names(str(note.get("name") or "").upper(), symbol)
    return named and closeness(note, symbol, traded) >= 2


def in_passing(note, symbol):
    """What a note not about this stock's trade says of it: the lines that name
    it, whole, since a bullet's last sentence often does not; of a line too
    long to show, the sentences that do."""
    text = "\n".join(str(note.get(k) or "") for k in ("description", "body"))
    lines = [line.strip() for line in text.splitlines() if names(line, symbol)]
    return " ".join(line if len(line) <= LESSON_MAX else about(line, symbol) for line in lines)


def headline_stock(note, traded):
    """The traded stock a note's headline names first."""
    for headline in (str(note.get("description") or ""), str(note.get("name") or "").upper()):
        found = sorted((at, s) for s in traded if (at := named_at(headline, s)) is not None)
        if found:
            return found[0][1]
    return None


def sentences(text):
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", text or "") if p.strip()]


def about(text, symbol, without=()):
    """The sentences of a text that name the stock. A message names several
    stocks and narrates its waits and scans; only what it says about this
    one is what the trader saw in it. without: sentences to leave out."""
    return " ".join(p for p in sentences(text) if names(p, symbol) and p not in without)


def names_another(text, symbol, traded=()):
    """Whether a text names a stock other than this one: one of the `traded`,
    or any word in the form of a ticker, since most stocks the trader writes
    about it never trades."""
    return any(w != symbol and (w in traded or (re.fullmatch(r"[A-Z]{2,5}", w) and w not in ABBREVIATIONS))
               for w in re.findall(r"[A-Za-z0-9]+", text))


def about_closed(text, symbol, traded=()):
    """What a text written after a close says of the stock: the sentences that
    name it, and those that follow one, up to a sentence that names another
    stock. What the trader resolved from DRTS's loss (2026-12-28) stood in the
    sentence after the one with the ticker. One that names both is kept, but
    what follows it can be about the other: after "... the $880 I lost on DRTS"
    came the order for AREC."""
    kept, follows = [], False
    for sentence in sentences(text):
        named = names(sentence, symbol)
        follows = (named or follows) and not names_another(sentence, symbol, traded)
        if named or follows:
            kept.append(sentence)
    return " ".join(kept)


def gives_result(text, pnl):
    """Whether a text gives a trade's P&L in dollars, as near as words do."""
    said = (float(n.replace(",", "")) for n in re.findall(r"\$\s?(\d[\d,]*(?:\.\d+)?)", text))
    return any(abs(n - abs(pnl)) <= 1.0 for n in said)


def lesson(note):
    """A note's lesson and whether it was found by its heading: from its "Why"
    on when it has one, else from its "How to apply" or its "Lesson" (the
    observation before them repeats the trade's numbers; SKIL's note has no
    "Why", and cut from its start the lesson never made it in), else all of
    it. OCC's note of 2026-12-17 put its numbers first and "Lesson:" last, and
    kept from its start it was cut at "- S..." before the trail lesson the
    trader then acted on."""
    at = re.search(r"\*\*Why|\bWhy:", note) or re.search(r"\*\*How to apply|\bHow to apply:", note) \
        or re.search(r"\*\*Lessons?\b|\bLessons?:", note)
    return (note[at.start():], True) if at else (note, False)


def symbol_of(tool_input, resolve=None):
    """The symbol a call names, as the trips name it. `resolve(contract)` maps
    a contract the call gives only by id or local symbol (a control task's
    {"instrument_id": 1470}; a future's "MESH27") to the trips' symbol."""
    c = (tool_input or {}).get("contract") or {}
    if not isinstance(c, dict):
        return ""
    if resolve is not None and (c.get("instrument_id") is not None or not c.get("symbol")):
        try:
            found = resolve(c)
        except Exception:          # noqa: BLE001 -- unresolved: the call's own words stand
            found = None
        if found:
            return str(found).upper()
    return str(c.get("symbol") or c.get("local_symbol") or "").upper()


def clip(text, size, keep="end"):
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= size:
        return text
    return "..." + text[-size:] if keep == "end" else text[:size] + "..."


def hold_quote(words):
    """What the trader wrote at a hold, as it is quoted to it."""
    return clip(words, HOLD_WORDS_MAX, keep="start")


def quoted_whole(words):
    """The sentences of what the trader wrote at a hold that its quote gives
    whole: the end of a long text is cut from it."""
    quote = hold_quote(words)
    return {s for s in sentences(words) if " ".join(s.split()) in quote}


class Transcripts:
    """Every assistant item of the trader's sessions, read incrementally:
    (time, "text", text) and (time, "tool", name, input). Its thinking is its
    text too: it often judges a closed trade only there, and SPPL's lesson of
    2026-12-28 was shown at the next entry as "You wrote nothing about it"."""

    def __init__(self, root, resolve=None):
        self.root = root
        self.resolve = resolve
        self.offsets = {}
        self.items = []

    def refresh(self):
        added = False
        for path in sorted(glob.glob(os.path.join(self.root, "*", "*.jsonl"))):
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            start = self.offsets.get(path, 0)
            if size <= start:
                continue
            with open(path, "rb") as fh:
                fh.seek(start)
                data = fh.read(size - start)
            end = data.rfind(b"\n")
            if end < 0:
                continue
            self.offsets[path] = start + end + 1
            for line in data[:end].splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("type") != "assistant" or not row.get("timestamp"):
                    continue
                at = moment(row["timestamp"])
                for item in (row.get("message") or {}).get("content") or []:
                    if not isinstance(item, dict):
                        continue
                    if item.get("type") in ("text", "thinking") and item.get(item["type"]):
                        self.items.append((at, "text", item[item["type"]][:ITEM_MAX]))
                        added = True
                    elif item.get("type") == "tool_use":
                        self.items.append((at, "tool", short(item.get("name")), item.get("input") or {}))
                        added = True
        if added:
            self.items.sort(key=lambda i: i[0])

    def entry_call(self, symbol, opened, action=None, refs=()):
        """The trader's order or entry task that opened the trip: the call
        whose order_ref the opening fill carries, else its last call on the
        stock on the opening side before the fill. Any order on the stock
        took the reason from the protective stop placed after a futures entry
        ("MNQ short protective stop" for "tech lower highs, crypto crash")."""
        found, tagged = None, None
        refs = {r for r in refs if r}
        for item in self.items:
            if item[0] > opened + timedelta(seconds=5):
                break
            if item[1] != "tool" or item[2] not in ENTRY_TOOLS or symbol_of(item[3], self.resolve) != symbol:
                continue
            # The call whose order_ref the opening fill carries is the entry
            # however long it rested: futures' GTC sell-stops filled 9 h (6J,
            # 2026-12-02) and 15 h (M6E, 2026-11-30) after they were placed.
            if item[3].get("order_ref") in refs and item[0] >= opened - TAGGED_UP_TO:
                tagged = item
                continue
            if item[0] < opened - ARMED_UP_TO:
                continue
            side = str(item[3].get("action") or "").upper()
            if action and side and side != action:
                continue
            found = item
        return tagged or found

    def stop_orders(self, order_of=None):
        """The stops the trader set with its own orders: [(time, symbol, stop,
        action)], from its place_order calls with a stop price and its
        modify_order calls that set one (`order_of(input)` -> (symbol,
        action) names the order a modify changes). A control task's stops are
        its manage tasks, counted apart."""
        out = []
        for item in self.items:
            if item[1] != "tool":
                continue
            args = item[3] if isinstance(item[3], dict) else {}
            stop = args.get("stop_price") if args.get("stop_price") is not None else args.get("trail_stop_price")
            if stop is None:
                continue
            if item[2] == "place_order":
                if str(args.get("order_ref") or "").startswith("cp:"):
                    continue
                out.append((item[0], symbol_of(args, self.resolve), float(stop),
                            str(args.get("action") or "").upper() or None))
            elif item[2] == "modify_order" and order_of is not None:
                try:
                    found = order_of(args)
                except Exception:          # noqa: BLE001 -- an order not found is no stop memory can read
                    found = None
                if found:
                    out.append((item[0], str(found[0]).upper(), float(stop), found[1]))
        return out

    def next_entry(self, after, symbol=None):
        """The trader's first entry call after a time, on `symbol` when given."""
        return next((i for i in self.items if i[0] > after and i[1] == "tool" and i[2] in ENTRY_TOOLS
                     and (symbol is None or symbol_of(i[3], self.resolve) == symbol)), None)

    def said(self, symbol, start, end, notes=True, traded=(), headed_until=None, without=()):
        """What the trader wrote naming the stock in [start, end]: its text, and
        with `notes`, for the time after a close, what its text goes on to say
        (about_closed) and the notes it saved. A note is a lesson about a trade
        that has closed: before an entry, one naming the stock is about another
        trade (TRUG's note named NWGL in passing, 6 minutes before NWGL's).
        The notes come after the text, the one most about the stock's trade
        last, and of equals the latest: the latest alone gave JUNS's trade of
        2026-12-18 the note on CABO's, which named JUNS in passing 24 minutes
        after JUNS's own. `traded`: the symbols of every trade.
        headed_until: past `end` and up to here, only the notes headed with
        the stock are read.
        without: sentences left out of its text when `notes` is off."""
        out, saved = [], []
        last = max(end, headed_until or end)
        for item in self.items:
            if item[0] < start:
                continue
            if item[0] > last:
                break
            if item[0] > end and not (item[1] == "tool" and item[2] == "memory_write"
                                      and headed(item[3], symbol, traded)):
                continue
            if item[1] == "text" and names(item[2], symbol):
                words = about_closed(item[2], symbol, traded) if notes else about(item[2], symbol, without)
                if words:
                    out.append(words)
            elif notes and item[1] == "tool" and item[2] == "memory_write":
                # A note it saved is its lesson: kept whole.
                note = " ".join(str(item[3].get(k) or "") for k in ("description", "body"))
                if names(note, symbol):
                    # The closest note comes last, and is kept whole.
                    rank = closeness(item[3], symbol, traded)
                    # One about another trade is not this one's lesson: UAMY's
                    # win was shown XRX's "Why it lost" at five holds. Nor is the
                    # owner's rule: "Be flat in every small cap by 16:00 ET" was
                    # shown as the lesson of UAMY's next win at two.
                    subject = "the owner's rule" if owners_rule(item[3], traded) else headline_stock(item[3], traded)
                    saved.append((rank, f"(your note) {note}" if rank else
                                  f"(in passing) {subject}: {in_passing(item[3], symbol)}"))
        return out + [note for _, note in sorted(saved, key=lambda s: s[0])]


class Experiences:
    def __init__(self, app, transcripts_root, state_path, resolve=None, order_of=None):
        """resolve(contract) -> the trips' symbol for a contract a call names by
        id or local symbol; order_of(modify_order input) -> (symbol, action)
        of the order a stop change changes. Both optional."""
        self.app = app
        self.transcripts = Transcripts(transcripts_root, resolve)
        self.order_of = order_of
        self.unwritten = set()   # trips already logged as having no words found
        self.moved = set()       # the trips whose stop the trader moved by hand
        self.stops = {}          # stop decision -> {n, won, pnl}, the current trader's
        self.state_path = state_path
        self.state = {"written": {}, "format": FORMAT}
        if os.path.exists(state_path):
            with open(state_path, encoding="utf-8") as fh:
                kept = json.load(fh)
            if kept.get("format") == FORMAT:      # written in another shape: all written again
                self.state.update(kept)

    def save(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.state, fh)
        os.replace(tmp, self.state_path)

    def situation_words(self, features):
        order = ("phase", "gap", "run", "price", "entry", "stop")
        words = getattr(self.app, "WORDS", {})
        known = [f for f in order if f in features and f in words]
        known += sorted(f for f in features if f in words and f not in order)
        return ", ".join(words[f].format(features[f]) for f in known)

    def all_stops(self, manages):
        """The manage tasks and the trader's own stop orders, together."""
        return list(manages) + self.transcripts.stop_orders(self.order_of)

    @staticmethod
    def task_stop(trip, tasks):
        return next((tasks[i]["exits"]["stop_loss"] for i in trip["tasks"]
                     if i in tasks and tasks[i].get("kind") == "enter"
                     and (tasks[i].get("exits") or {}).get("stop_loss") is not None), None)

    def first_stop(self, trip, tasks, call, stops=()):
        """The trip's first stop: its enter task's, else the entry call's, else
        the first stop the trader's own orders set while it was open."""
        stop = self.task_stop(trip, tasks)
        if stop is None and call is not None:
            stop = call[3].get("stop_loss")
        if stop is None:
            stop = first_set(trip, stops)
        return stop

    def hindsight_line(self, trip, stop, seen):
        """What the price did, measured by code from the broker's bars: the
        best and worst while held, the 30 minutes after the exit, and the
        widest 1-minute range in the 30 minutes before the entry against the
        first stop. Facts, not a verdict; none when the bars were not got."""
        if not seen:
            return ""
        side = 1 if trip["side"] == "long" else -1
        entry, exit_ = trip["entry"], trip["exit"]
        parts = []
        if seen.get("best") is not None and seen.get("worst") is not None:
            best = (seen["best"] - entry) / entry * 100 * side
            worst = (seen["worst"] - entry) / entry * 100 * side
            parts.append(f"while held it went to {seen['best']:.4g} at best ({best:+.1f}% for you) and "
                         f"{seen['worst']:.4g} at worst ({worst:+.1f}%)")
        if seen.get("after_high") is not None and seen.get("after_low") is not None:
            up = (seen["after_high"] - exit_) / exit_ * 100
            down = (seen["after_low"] - exit_) / exit_ * 100
            parts.append(f"in the {seen.get('after_minutes', 30)} minutes after your exit at {exit_:.4g} it traded "
                         f"{seen['after_low']:.4g} to {seen['after_high']:.4g} ({down:+.1f}% to {up:+.1f}%)")
        if seen.get("mixed_seconds"):
            # A bar a fill falls in does not tell a price before it from one after it.
            size = seen["mixed_seconds"]
            size = f"{size // 60} minutes" if size > 60 else f"{size} seconds"
            parts.append(f"for up to {size} at your entry and at your exit only your own prices are counted")
        if seen.get("swing_pct") is not None:
            swing = f"the widest 1-minute range in the 30 minutes before your entry was {seen['swing_pct']:.1f}%"
            if stop is not None:
                swing = f"your first stop was {abs(entry - stop) / entry * 100:.1f}% away and " + swing
            parts.append(swing)
        return ("Hindsight: " + "; ".join(parts) + ".") if parts else ""

    @staticmethod
    def hold_before(trip, holds, since):
        """What the trader wrote at its last hold on the stock before the trip
        opened (an enter call held by its memory), after `since`."""
        opened = moment(trip["opened"])
        found = None
        for h in holds or ():
            at = moment(h["at"])
            if h.get("symbol") == trip["symbol"] and h.get("tool") == "enter" and h.get("words") \
                    and at <= opened + timedelta(seconds=5) and at >= opened - ARMED_UP_TO \
                    and (since is None or at > since):
                if found is None or at > moment(found["at"]):
                    found = h
        return found

    def text(self, trip, features, tasks, now, manages=(), previous=None, holds=(), decided_at=None,
             traded=(), following=None):
        """The experience of one closed trip, or None while its review may still
        be coming, or when the trader's own words about it are not found.

        previous: when the trader's last trip in the same stock closed; what
        it wrote before that is about that trip, not this one (OCC's second
        trade read OCC's first trade's trail as what it saw).
        decided_at: an entry being decided now, held at the gate: it ends the
        review window as an entry made does, so the trip just closed is in
        front of the decision it bears on.
        traded: the symbols of every trade, which tell whose note is whose.
        following: when the trader's next trip in the same stock closed. A note
        headed with the stock and saved after it serves this trip too when it
        has none of its own: one note was written for both WYY trades."""
        opened, closed = moment(trip["opened"]), moment(trip["closed"])
        nxt = self.transcripts.next_entry(closed)
        end_at = nxt[0] if nxt else None
        if decided_at is not None and decided_at > closed and (end_at is None or decided_at < end_at):
            end_at = decided_at
        review_end = min(end_at, closed + AFTER) if end_at else closed + AFTER
        if end_at is None and now < closed + AFTER:
            return None
        sym = trip["symbol"]
        call = self.transcripts.entry_call(sym, opened, opening_action(trip), trip.get("entry_refs") or ())
        start = (call[0] if call else opened) - BEFORE
        if previous is not None and previous > start:
            start = previous
        entered = call[0] if call else opened
        before = self.transcripts.said(sym, start, entered, notes=False)
        # The trader writes its notes when it is free: XE closed 2026-12-21 at
        # 14:28 UTC, SANA was entered at 14:37, and XE's note, saved at 14:52,
        # was lost. An entry on another stock ends what it wrote in passing,
        # not a note headed with this one; an entry on this one ends both.
        again = self.transcripts.next_entry(closed, sym)
        headed_until = min(again[0], closed + NOTE_UP_TO) if again else closed + NOTE_UP_TO
        after = self.transcripts.said(sym, closed, review_end, traded=traded, headed_until=headed_until)
        if call is None and not before:
            if trip["id"] not in self.unwritten:
                # Once per trip per run, or a miss is silent (futures' 6J and
                # M6E stayed unwritten with nothing logged).
                self.unwritten.add(trip["id"])
                log.info("experience %s not written: no entry call on %s found (refs %s) and none of your words "
                         "named it in the %d min before its entry", trip["id"], sym,
                         sorted(r for r in trip.get("entry_refs") or () if r) or "none",
                         int(BEFORE.total_seconds() // 60))
            return None
        stops = self.all_stops(manages)
        stop = self.first_stop(trip, tasks, call, stops)
        # Short, and about the trade: every experience reads alike to the
        # embedder (cosines 0.76-0.80 against SKIL's cue), so narration
        # buries what differs, and a long one leaves room for three in a block.
        result = f"{'+' if trip['pnl'] >= 0 else '-'}${abs(trip['pnl']):,.2f} ({trip['pct']:+.1f}% of cost)"
        head = f"{sym} {opened:%Y-%m-%d %H:%M} UTC: {trip['side']} {trip['qty']:g} at {trip['entry']:.4g}"
        if stop is not None:
            head += f", first stop {stop:g} ({abs(trip['entry'] - stop):.4g} away, " \
                    f"{abs(trip['entry'] - stop) / trip['entry'] * 100:.1f}%)"
        head += f", out at {trip['exit']:.4g} by {', '.join(trip['how'])} at {closed:%H:%M}, {result}"
        reason = (call[3].get("reason") if call is not None else None)
        lines = [head + (f" (\"{reason}\")." if reason else ".")]
        moves = stop_moves(trip, stops, stop)
        if moves:
            side = 1 if trip["side"] == "long" else -1
            said = ", ".join(f"to {s:g} at {at:%H:%M}" + (" (under the entry)" if (trip["entry"] - s) * side > 1e-9
                                                          else "")
                             for at, s in moves)
            lines.append(f"You moved the stop by hand: {said}; you {stop_decision(trip, stop, moves)}.")
        hold = self.hold_before(trip, holds, previous)
        if hold:
            lines.append(SAID_AT_HOLD.format(hold_quote(hold["words"])))
            # The trader answers a hold before the call that goes through, so the
            # answer is in what it wrote before the entry too: given twice, it
            # pushed what the trader had seen of the stock out of SAW_MAX.
            before = self.transcripts.said(sym, start, entered, notes=False, without=quoted_whole(hold["words"]))
        if before:
            lines.append(f"What you saw: \"{clip(' / '.join(before), SAW_MAX)}\"")
        hindsight = self.hindsight_line(trip, stop, trip.get("hindsight"))
        if hindsight:
            lines.append(hindsight)
        notes = [n for n in after if n.startswith("(your note)")]
        passing = [n for n in after if n.startswith("(in passing)")]
        after = [n for n in after if n not in passing]
        when = "after it"
        if not notes and following is not None:
            later = self.transcripts.next_entry(following, sym)
            until = min(later[0], following + NOTE_UP_TO) if later else following + NOTE_UP_TO
            # Only one that gives this trade's own result: NWGL's $468 win was
            # given the lesson of the $492 loss after it.
            notes = [n for n in self.transcripts.said(sym, following, following, traded=traded, headed_until=until)
                     if n.startswith("(your note)") and gives_result(n, trip["pnl"])]
            when = f"after your next trade in {sym}"
        if notes:
            # Without a heading the lesson is where a note ends, after the
            # numbers it repeats: kept from its end.
            words, headed = lesson(notes[-1])
            lines.append(f"Your lesson {when}: \"{clip(words, LESSON_MAX, keep='start' if headed else 'end')}\"")
        if after and (not notes or when != "after it"):
            lines.append(f"After it you wrote: \"{clip(' / '.join(after), AFTER_MAX, keep='start')}\"")
        elif not notes and not passing:
            lines.append("You wrote nothing about it afterwards.")
        if passing and not notes:
            other, _, words = passing[-1].removeprefix("(in passing) ").partition(": ")
            lines.append(f"In your note on {other} you wrote of it in passing: "
                         f"\"{clip(words, LESSON_MAX, keep='start')}\"")
        situation = self.situation_words(features)
        if situation:
            lines.append(f"Situation: {situation}.")
        return " ".join(lines)

    def refresh(self, store, trips, features, tasks, now=None, manages=(), holds=(), decided_at=None, counted=None):
        """Write the experience of every closed trip of the current trader, and
        count its record by how it moved its stop. An experience already
        written is written again under its key when its text has changed: its
        hindsight arrived, or the shape changed. How many it wrote.

        manages: [(time, symbol, stop)] of the trader's manage tasks.
        holds: the gate's holds, with what the trader wrote at each.
        counted: the ids of the trips its stop-move record counts (every one
        when None). A trip before [memory] count_from is written, not counted:
        given only the counted ones, two older experiences kept a note cut
        before its lesson for good (LIDR-20261216153716, NWGL-20261216175445)."""
        now = now or datetime.now(timezone.utc)
        self.transcripts.refresh()
        current = self.app.trader_at(now)
        stops_all = self.all_stops(manages)
        stops, moved = {}, set()
        for trip in trips:
            if stop_moves(trip, stops_all, self.task_stop(trip, tasks)):
                moved.add(trip["id"])
            if self.app.trader_at(moment(trip["opened"])) != current or (counted is not None
                                                                         and trip["id"] not in counted):
                continue
            first = self.task_stop(trip, tasks)
            if first is None:
                first = first_set(trip, stops_all)
            rec = stops.setdefault(stop_decision(trip, first, stop_moves(trip, stops_all, first)),
                                   {"n": 0, "won": 0, "pnl": 0.0})
            rec["n"] += 1
            rec["won"] += trip["pnl"] > 0
            rec["pnl"] = round(rec["pnl"] + trip["pnl"], 2)
        self.stops, self.moved = stops, moved
        written = 0
        changed = self.state.get("format") != FORMAT
        self.state["format"] = FORMAT
        traded = {t["symbol"] for t in trips}
        last_close, following, newer = {}, {}, {}
        for trip in sorted(trips, key=lambda t: t["opened"], reverse=True):
            following[trip["id"]] = newer.get(trip["symbol"])
            newer[trip["symbol"]] = moment(trip["closed"])
        for trip in sorted(trips, key=lambda t: t["opened"]):
            previous = last_close.get(trip["symbol"])
            last_close[trip["symbol"]] = max(previous, moment(trip["closed"])) if previous else moment(trip["closed"])
            if self.app.trader_at(moment(trip["opened"])) != current:
                continue
            # A trip once found without words is tried again on every pass:
            # what finds its words can change (trips opened with a bracket
            # were missed until 2.27.4), and trying again is a scan in memory.
            have = self.state["written"].get(trip["id"], "") or ""
            text = self.text(trip, features.get(trip["id"]) or {}, tasks, now, manages, previous=previous,
                             holds=holds, decided_at=decided_at, traded=traded, following=following[trip["id"]])
            if text is None:
                if not have and now - moment(trip["closed"]) > timedelta(days=2):
                    self.state["written"][trip["id"]] = None
                    changed = True
                continue
            if text == have:
                continue
            try:
                store.remember(text, kind="event", key=f"experience:{trip['id']}", attribution="agent",
                               source="experiences", observed_at=moment(trip["closed"]).timestamp())
            except ValueError as exc:                             # aimemory refuses text holding a credential
                log.warning("experience %s not kept: %s", trip["id"], exc)
            self.state["written"][trip["id"]] = text
            written += 1
        if written or changed:
            self.save()
        return written

    def cue(self, symbol, features, texts):
        """What to search with: the trader's own latest words about the stock
        (its texts, newest last), then the situation the stock is in now."""
        mine = [about(t, symbol) for t in texts if names(t, symbol)]
        words = clip(" ".join(mine), CUE_WORDS)
        situation = self.situation_words(features)
        return f"{symbol}: {words} {situation + '.' if situation else ''}".strip()


def own_texts(rows, window=CUE_WINDOW):
    """The trader's own text and thinking in the transcript's last `window` of
    time, oldest first. What it works out about a stock just found is in its
    thinking: at TKLF's hold (2026-12-18) its text said only that the stock
    led the scans, and the search had nothing else to go on."""
    stamped = [r for r in rows if r.get("timestamp")]
    if not stamped:
        return []
    since = moment(stamped[-1]["timestamp"]) - window
    out = []
    for row in stamped:
        if row.get("type") != "assistant" or moment(row["timestamp"]) < since:
            continue
        for item in (row.get("message") or {}).get("content") or []:
            if not isinstance(item, dict):
                continue
            said = item.get("text") if item.get("type") == "text" else \
                item.get("thinking") if item.get("type") == "thinking" else None
            if said:
                out.append(said)
    return out


def number(value):
    """A call's price as a number, or None. The hook sees a call as the model
    wrote it, before the tool's own types: a price can come as text."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def call_words(args):
    """An entry call in words, for the search: its side, order, stop distance
    and the reason the trader gave it, as an experience words them."""
    side = {"BUY": "long", "SELL": "short"}.get(str(args.get("action") or "").upper(), "")
    price = number(args.get("limit_price")) or number(args.get("stop_price"))
    stop = number(args.get("stop_loss"))
    out = " ".join(str(p) for p in (side, args.get("order_type") or "", f"at {price:.10g}" if price else "") if p)
    if price and stop:
        out += f", first stop {stop:.10g} ({abs(price - stop):.4g} away, {abs(price - stop) / price * 100:.1f}%)"
    if args.get("reason"):
        out += f" (\"{args['reason']}\")"
    return out.strip()
