#!/usr/bin/env python3
"""The control plane's parts that need no broker.

    python3 tests/control_offline.py
    bash scripts/run-in-image tests/control_offline.py

The conditions and facts are checked on the market's own ticks: a recording
of the broker daemon's stream (tests/data/ticks-*.jsonl, IBKR paper, written
by tests/control_record.py) is replayed through them, and every answer is
compared with the same quantity worked out here directly from the recording.

What it checks:
  - the condition grammar: what it reads, and what it refuses with a reason
  - three values: a term whose fact is not known is neither true nor false,
    and one false term decides a conjunction whatever else is unknown
  - an unknown price never satisfies a condition: no quote yet, the feed
    lost, a halt, delayed data
  - on the recording: last, bid, ask and spread at every tick; the first
    tick at which a condition holds; volume over a window against the
    recording's own volume column; a window with too little history
  - the premarket range from bars, and that ticks after the open leave it
  - a task's checks when it is set, and the task in plain words
  - times: "HH:MM ET" and ISO-8601
  - the order tags the plane puts on its orders, and reads back

What only a broker can check (tests/control_paper.py, on a paper Gateway):
orders, fills, the stop, targets, trail, flatten, restart, a feed outage.
"""

import glob
import json
import os
import sys
from datetime import datetime
from unittest.mock import Mock
from zoneinfo import ZoneInfo

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.control import ControlError, conditions, tasks, tools  # noqa: E402
from aitrader.control.facts import Book, premarket_range  # noqa: E402
from aitrader.control.plane import Plane, signed, tag, tag_of  # noqa: E402

FAILED = 0
ET = ZoneInfo("America/New_York")


def check(label, ok, detail=""):
    global FAILED
    if not ok:
        FAILED += 1
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   {detail}" if detail else ""))


def refused(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except (ControlError, TypeError) as exc:
        return str(exc)
    return None


def recording():
    paths = sorted(glob.glob(os.path.join(REPO, "tests", "data", "ticks-*.jsonl")))
    if not paths:
        return None, None, []
    with open(paths[-1]) as f:
        rows = [json.loads(line) for line in f if line.strip()]
    return paths[-1], rows[0], [r for r in rows if r.get("kind") == "tick"]


def grammar():
    print("\nthe condition grammar:")
    t = conditions.parse("last >= 4.10")
    check("fact, operator, number", t.left.fact == "last" and t.op == ">=" and t.right == 4.10 and t.left.alias is None)
    t = conditions.parse("  spread<=0.03 ")
    check("spaces are not needed", t.left.fact == "spread" and t.op == "<=" and t.right == 0.03)
    t = conditions.parse("volume_60s >= 200000")
    check("a volume window in seconds", t.left.fact == "volume_window" and t.left.window == 60)
    check("and in minutes", conditions.parse("volume_5m > 1").left.window == 300)
    t = conditions.parse("last > vwap")
    check("a fact on the right", isinstance(t.right, conditions.Ref) and t.right.fact == "vwap")
    t = conditions.parse("SPY.last >= 600")
    check("another contract's fact by alias", t.left.alias == "SPY" and t.left.fact == "last")
    t = conditions.parse("BRK.B.last < 500.5")
    check("an alias with a dot in it", t.left.alias == "BRK.B" and t.left.fact == "last" and t.right == 500.5)
    for text in ("price above 4", "rsi >= 70", "last == 4", "last >= four", "last >=", ">= 4", "last >= 4 and bid > 1",
                 "volume_0s > 1", "volume_2h > 1", "last >= nan", "last => 4", "4 >= last"):
        why = refused(conditions.parse, text)
        check(f"refused: {text!r}", why is not None, why or "it was read")
    check("refused: a condition that is not text", refused(conditions.parse, 4.1) is not None)
    check("refused: when given as one string", refused(conditions.parse_all, "last >= 4") is not None)


def three_values():
    print("\nthree values:")
    known = {"last": (5.0, None), "bid": (4.99, None), "ask": (None, "the feed has sent no ask")}

    def read(ref):
        return known[ref.fact]
    terms = conditions.parse_all
    check("every term holds", conditions.all_hold(terms(["last >= 4", "bid < 5"]), read)[0] is True)
    check("one term does not", conditions.all_hold(terms(["last >= 4", "bid > 5"]), read)[0] is False)
    verdict, details = conditions.all_hold(terms(["last >= 4", "ask < 6"]), read)
    check("a term whose fact is not known leaves it unknown, with the reason",
          verdict is None and "the feed has sent no ask" in " ".join(details), str(details))
    check("one false term decides it, whatever else is unknown",
          conditions.all_hold(terms(["last >= 9", "ask < 6"]), read)[0] is False)
    check("no conditions at all hold", conditions.all_hold([], read)[0] is True)
    check("an unknown fact on the right is unknown too",
          conditions.evaluate(conditions.parse("last > ask"), read)[0] is None)


def never_from_nothing(ticks):
    print("\nan unknown price never satisfies a condition:")
    low = conditions.parse("last <= 1000000000")        # true of any price there is

    def verdict(book, now=None):
        return conditions.evaluate(low, lambda ref: book.read(ref.fact, ref.window, now))
    book = Book(1)
    v, d = verdict(book)
    check("no quote yet", v is None, d)
    first = next(t for t in ticks if t["instrument_id"] == 1)
    book.on_tick(first)
    check("with a quote it is evaluated", verdict(book)[0] is True)
    book.lose("the broker daemon's stream is down: test")
    v, d = verdict(book)
    check("the feed lost: the last price seen is not used", v is None and "stream is down" in d, d)
    book.on_tick(first)
    check("a tick makes it readable again", verdict(book)[0] is True)
    book.on_tick({**first, "halted": True})
    v, d = verdict(book)
    check("halted", v is None and "halted" in d, d)
    book = Book(1)
    book.on_tick({**first, "data": "delayed"})
    v, d = verdict(book)
    check("delayed data", v is None and "delayed" in d, d)
    book = Book(1)
    book.on_tick({k: v for k, v in first.items() if k not in ("bid", "ask")})
    check("no bid and ask: spread is not known, and is not zero", book.read("spread")[0] is None, str(book.read("spread")))
    book = Book(1)
    book.on_tick({k: v for k, v in first.items() if k != "vwap"})
    check("a feed with no VWAP says so", book.read("vwap") == (None, "this broker's feed carries no VWAP"))


def replay(path, meta, ticks):
    print(f"\nthe recording ({os.path.basename(path)}: {len(ticks)} ticks, {meta['instruments']}):")
    books = {}
    wrong = {"last": 0, "bid": 0, "ask": 0, "spread": 0}
    for t in ticks:
        book = books.setdefault(t["instrument_id"], Book(t["instrument_id"]))
        book.on_tick(t)
        for fact in ("last", "bid", "ask"):
            wrong[fact] += book.read(fact)[0] != t[fact]
        wrong["spread"] += abs(book.read("spread")[0] - (t["ask"] - t["bid"])) > 1e-9
    check("last, bid, ask and spread are the tick's at every tick", not any(wrong.values()), str(wrong))

    for iid, symbol in sorted((int(k), v) for k, v in meta["instruments"].items()):
        mine = [t for t in ticks if t["instrument_id"] == iid]
        if len(mine) < 20:
            continue
        # A level the recording crosses: the highest last seen in its second half.
        level = max(t["last"] for t in mine[len(mine) // 2:])
        term = conditions.parse(f"last >= {level!r}")
        direct = next(i for i, t in enumerate(mine) if t["last"] >= level)
        book, found = Book(iid), None
        for i, t in enumerate(mine):
            book.on_tick(t)
            if conditions.evaluate(term, lambda ref: book.read(ref.fact, ref.window, t["received"]))[0]:
                found = i
                break
        check(f"{symbol}: \"last >= {level!r}\" first holds at the tick where the recording first shows it",
              found == direct, f"tick {found} of {len(mine)}, {mine[direct]['received'] - mine[0]['received']:.1f} s in")

        window = 30
        book, checked, off, early, backwards = Book(iid), 0, 0, 0, 0
        check(f"{symbol}: a window no task asked to be kept is not known",
              book.read("volume_window", window, mine[0]["received"])[0] is None)
        book.need_window(window)
        for t in mine:
            book.on_tick(t)
            now = t["received"]
            value, why = book.read("volume_window", window, now)
            if now - mine[0]["received"] < window:
                early += value is not None
                continue
            # Directly: the volume at the last tick at or before now - window.
            then = [x["volume"] for x in mine if x["received"] <= now - window]
            checked += 1
            want = t["volume"] - then[-1]
            # IBKR's count steps backwards now and then; a window that would
            # come out negative is not known, never a negative volume.
            backwards += want < 0
            off += (value is not None) if want < 0 else (value != want)
        check(f"{symbol}: volume_{window}s is, to the tick, the recording's volume now minus its volume "
              f"{window} s before", checked > 0 and off == 0,
              f"{checked} ticks checked, {off} off, {backwards} where the feed's count had gone backwards")
        check(f"{symbol}: before {window} s of history the window is not known", early == 0, f"{early} answered early")
        check(f"{symbol}: no more history is kept than the window needs",
              book.volumes[1][0] > mine[-1]["received"] - window if len(book.volumes) > 1 else True,
              f"{len(book.volumes)} samples for {len(mine)} ticks")


def premarket(ticks):
    print("\nthe premarket range:")
    first = ticks[0]
    opens = first["received"] + 10
    # Bars shaped as the daemon gives them, at the recording's own prices.
    quote = {"high": first["ask"], "low": first["bid"]}
    bars = [{"epoch": opens - 3600, "high": quote["high"], "low": quote["low"]},
            {"epoch": opens - 60, "high": quote["high"] + 1, "low": quote["low"] - 1},
            {"epoch": opens, "high": quote["high"] + 50, "low": quote["low"] - 50},
            {"epoch": opens - 7200 - 1, "high": quote["high"] + 90, "low": quote["low"] - 90}]
    high, low = premarket_range(bars, opens - 7200, opens)
    check("only bars from the session's start up to the regular open count",
          high == quote["high"] + 1 and low == quote["low"] - 1, f"{high} {low}")
    check("no bars: no range", premarket_range([], opens - 7200, opens) == (None, None))
    book = Book(first["instrument_id"])
    book.on_tick(first)
    v, why = book.read("premarket_high")
    check("not read yet: not known", v is None and "not known" in why, why)
    book.seed_premarket(high, low, opens)
    check("seeded from the bars", book.read("premarket_high")[0] == high and book.read("premarket_low")[0] == low)
    book.on_tick({**first, "last": high + 2, "received": opens - 1})
    check("a tick before the open extends it", book.read("premarket_high")[0] == high + 2)
    book.on_tick({**first, "last": high + 9, "received": opens + 1})
    check("a tick after the open does not", book.read("premarket_high")[0] == high + 2)
    book.no_premarket("this contract has no session before its regular open")
    check("a contract with no premarket says so", "no session before" in book.read("premarket_low")[1])


def setting_tasks():
    print("\na task when it is set:")
    now = datetime(2026, 11, 27, 7, 0, tzinfo=ET).timestamp()
    spec = {"symbol": "ABCD"}

    def build(kind, **args):
        return tasks.build(kind, tools.bind(kind, {"contract": spec, **args}), now)
    full = dict(when=["last >= 4.10", "volume_60s >= 200000", "spread <= 0.03"], not_before="07:05 ET",
                expires="08:30 ET", action="BUY", quantity=500, order_type="LMT", limit_price=4.12, outside_rth=True,
                stop_loss=3.95, stop_limit_price=3.90, targets=[{"price": 4.40, "quantity": 250}], trail=0.15,
                flatten_at="09:25 ET", flatten_offset=0.05, reason="break of pm high")
    body = build("enter", **full)
    check("the order is kept exactly as written",
          body["order"] == {"action": "BUY", "quantity": 500.0, "order_type": "LMT", "limit_price": 4.12,
                            "stop_price": None, "tif": "DAY", "outside_rth": True}, str(body["order"]))
    x = body["exits"]
    check("the exits are kept exactly as written",
          x["stop_loss"] == 3.95 and x["stop_limit_price"] == 3.90 and x["trail"] == 0.15 and x["outside_rth"]
          and x["targets"] == [{"price": 4.40, "quantity": 250.0, "state": "waiting"}]
          and x["flatten_offset"] == 0.05, str(x))
    check("the window is today in New York",
          datetime.fromtimestamp(body["not_before"], ET).strftime("%H:%M") == "07:05"
          and datetime.fromtimestamp(body["expires"], ET).strftime("%H:%M") == "08:30"
          and datetime.fromtimestamp(x["flatten_at"], ET).strftime("%H:%M") == "09:25")
    text = tasks.describe({**body, "contract_shown": {"symbol": "ABCD"}})
    check("the task in plain words", all(part in text for part in (
        "BUY 500 ABCD LMT limit 4.12", "outside RTH", "last >= 4.10 and volume_60s >= 200000 and spread <= 0.03",
        "from 07:05 ET until 08:30 ET", "stop 3.95 (STP LMT 3.9", "250 at 4.4", "trail 0.15",
        "flatten at 09:25 ET (limit 0.05 through the market)")), text)
    check("a stop-limit with outside_rth is the stop the control plane sends itself when the broker has not",
          tasks.sendable_stop(x) and "sent from here as its limit order" in text, text)
    for label, change in (("a plain stop", {"stop_limit_price": None}),
                          ("a stop-limit without outside_rth", {"outside_rth": False})):
        other = build("enter", **{**full, **change})
        check(f"{label} is reported and never sent from here",
              not tasks.sendable_stop(other["exits"])
              and "reported, not sent" in tasks.describe({**other, "contract_shown": {"symbol": "ABCD"}}),
              tasks.describe({**other, "contract_shown": {"symbol": "ABCD"}}))
    check("nothing is filled in: an enter with no exits has none", build(
        "enter", when=["last >= 4"], expires="08:30 ET", action="BUY", quantity=1, limit_price=4.0)["exits"] is None)

    def no(label, kind, **args):
        why = refused(build, kind, **args)
        check(f"refused: {label}", why is not None, why or "it was accepted")
    base = dict(when=["last >= 4"], expires="08:30 ET", action="BUY", quantity=100, limit_price=4.0)
    no("no expiry", "enter", **{**base, "expires": ""})
    no("an expiry already past", "enter", **{**base, "expires": "06:00 ET"})
    no("not_before after expires", "enter", **{**base, "not_before": "09:00 ET"})
    no("a time that cannot be read", "enter", **{**base, "expires": "soon"})
    no("an action that is neither BUY nor SELL", "enter", **{**base, "action": "LONG"})
    no("no quantity", "enter", **{k: v for k, v in base.items() if k != "quantity"})
    no("a quantity of zero", "enter", **{**base, "quantity": 0})
    no("a LMT with no limit", "enter", **{**base, "limit_price": None})
    no("a STP LMT with no trigger", "enter", **{**base, "order_type": "STP LMT"})
    no("a stop above a long's entry", "enter", **base, stop_loss=4.5)
    no("a stop-limit's limit above its trigger, for a long", "enter", **base, stop_loss=3.9, stop_limit_price=3.95)
    no("stop_limit_price with no stop_loss", "enter", **base, stop_limit_price=3.9)
    no("targets that sell more than the task buys", "enter", **base, targets=[{"price": 4.5, "quantity": 101}])
    no("a target on the stop's side of the stop", "enter", **base, stop_loss=3.9, targets=[{"price": 3.8, "quantity": 1}])
    no("a target with a field it does not have", "enter", **base, targets=[{"price": 4.5, "qty": 1}])
    no("trail_from with no trail", "enter", **base, trail_from=4.5)
    no("flatten_offset with no flatten_at", "enter", **base, flatten_offset=0.05)
    no("a flatten_at already past", "enter", **base, flatten_at="06:00 ET")
    no("an alias the conditions use and others does not name", "enter", **{**base, "when": ["SPY.last >= 600"]})
    no("a watch with nothing to watch", "watch", when=[], expires="08:30 ET")
    no("a manage that holds nothing", "manage", expires="08:30 ET")
    no("a flatten with conditions and no expiry", "flatten", when=["last <= 3.95"])
    no("an argument the tool does not have", "enter", **base, size=5)
    check("a flatten with no conditions needs no expiry",
          build("flatten")["expires"] is None and build("flatten")["close"]["limit_offset"] is None)
    short = build("enter", **{**base, "action": "SELL"}, stop_loss=4.2, targets=[{"price": 3.5, "quantity": 100}])
    check("a short's stop is above its entry and its target below", short["exits"]["stop_loss"] == 4.2)
    check("refused: a short's stop below its entry", refused(build, "enter", **{**base, "action": "SELL"},
                                                             stop_loss=3.9) is not None)

    print("\ntimes:")
    check("ISO-8601 with no offset is UTC",
          tasks.parse_time("2026-11-27T13:30:00", now, "t") == datetime(2026, 11, 27, 13, 30,
                                                                         tzinfo=ZoneInfo("UTC")).timestamp())
    check("ISO-8601 with an offset",
          tasks.parse_time("2026-11-27T08:30:00-05:00", now, "t") == datetime(2026, 11, 27, 8, 30, tzinfo=ET).timestamp())
    check("\"HH:MM:SS ET\"", datetime.fromtimestamp(tasks.parse_time("09:25:30 ET", now, "t"), ET).second == 30)
    summer = datetime(2026, 7, 1, 7, 0, tzinfo=ET).timestamp()
    check("\"HH:MM ET\" follows New York's clock in summer too",
          datetime.fromtimestamp(tasks.parse_time("09:30 ET", summer, "t"), ZoneInfo("UTC")).hour == 13)

    print("\norder tags:")
    check("a tag names its task and step", tag(12, "entry") == "cp:12:entry" and tag_of("cp:12:target2") == (12, "target2"))
    check("anything else is not a tag", tag_of("aitrader") is None and tag_of(None) is None
          and tag_of("cp:x:entry") is None and tag_of("mcl-bo|wrong:<97|exp:20261030") is None)
    check("a fill's sign is its side", signed({"side": "BOT", "shares": 2}) == 2.0
          and signed({"side": "SLD", "shares": 2}) == -2.0)


def closing_executions():
    plane = Plane.__new__(Plane)
    plane.save = Mock()
    plane.report = Mock()
    plane.finish = Mock()
    order = {"perm_id": 205, "quantity": 2, "status": "PreSubmitted", "filled": 0}
    body = {"id": 84, "kind": "enter", "state": "closing", "position": 2,
            "orders": {"close": order},
            "fills": [{"exec_id": "older", "step": "close", "shares": -2,
                       "price": 3.63, "perm_id": 204}]}
    first = {"exec_id": "first", "side": "SLD", "shares": 1, "price": 3.63, "perm_id": "205"}
    plane.apply_fill(body, "close", first)
    check("partial close waits even with executions from an earlier order", not plane.finish.called)
    body["fills"][-1].pop("perm_id")
    plane.apply_fill(body, "close", first)
    check("replay tags a legacy execution without booking it again",
          body["position"] == 1 and body["fills"][-1]["perm_id"] == "205" and not plane.finish.called)
    plane.apply_fill(body, "close", {**first, "exec_id": "second"})
    check("full close settles without a terminal status update",
          plane.finish.call_count == 1 and plane.finish.call_args.args[1] == "done"
          and body["position"] == 0 and order["status"] == "Filled" and order["filled"] == 2)


def main():
    grammar()
    three_values()
    path, meta, ticks = recording()
    if not ticks:
        check("a recording to replay (tests/data/ticks-*.jsonl)", False, "none found")
    else:
        never_from_nothing(ticks)
        replay(path, meta, ticks)
        premarket(ticks)
    setting_tasks()
    closing_executions()
    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
