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
  - a report the trader has read does not wake it again
  - a condition that cannot be evaluated is reported once for each reason
  - a position another program closes: no stop beside its sale or after it, and
    the stop back when nothing closes it; the owner's Sell through the plane
  - an entry cancelled with its task is not listed as left working, and a
    cancel the broker does not carry out is reported
  - an entry that never fills completely, where the broker takes no stop beside
    it: its rest is cancelled and what was bought gets its stop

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

from aitrader.broker import BrokerError  # noqa: E402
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
    no("protect_from with no protect_stop", "enter", **base, stop_loss=3.8, protect_from=4.2)
    no("protect_stop with no stop_loss", "enter", **base, protect_from=4.2, protect_stop=4.0)
    no("a protect_stop under a long's stop", "enter", **base, stop_loss=3.8, protect_from=4.2, protect_stop=3.7)
    no("a protect_from the stop would be at", "enter", **base, stop_loss=3.8, protect_from=4.0, protect_stop=4.0)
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


def stop_filling():
    """ATPC, task 277, 2026-12-15 12:01 UTC: the stop for 1,500 (STP LMT 1.62,
    limit 1.56, perm_id 2089866524) filled 300, 245 and 410 in one second.
    At each fill the plane sent modify_order with the position as the
    quantity, 1,200 and then 955; IBKR takes the quantity as the order's
    total, filled shares included, so the stop ended Filled at 955 sold and
    545 shares were left with no stop."""
    print("\na stop that is filling:")
    plane = Plane.__new__(Plane)
    plane.save = Mock()
    plane.report = Mock()
    plane.call = Mock()
    plane.place = Mock()
    x = {"stop_loss": 1.62, "stop_limit_price": 1.56, "targets": [{"price": 1.97, "quantity": 900, "state": "waiting"}]}
    stop = {"perm_id": 2089866524, "quantity": 1500.0, "filled": 0.0, "status": "Submitted", "stop_price": 1.62,
            "limit_price": 1.56, "order_type": "STP LMT", "told": True, "moved_at": 0.0}
    body = {"id": 277, "kind": "enter", "state": "holding", "position": 1500.0, "stop": 1.62, "exits": x,
            "orders": {"entry": {"perm_id": 2089866523, "status": "Filled", "filled": 1500.0}, "stop": stop},
            "fills": [{"exec_id": "entry", "step": "entry", "shares": 1500.0, "price": 1.815, "perm_id": 2089866523}]}
    now = 1e9

    def sold(shares, price, perm_id=2089866524, step="stop"):
        body["fills"].append({"exec_id": f"{step}{len(body['fills'])}", "step": step, "shares": -shares,
                              "price": price, "perm_id": perm_id})
        body["position"] -= shares
        if step == "stop":
            stop["filled"] = max(stop["filled"], plane.filled_of(body, "stop"))
        return plane.stop_due(body, x, 1, body["position"], now)

    def change():
        """The tool and arguments the plane last sent, if it sent one."""
        return plane.call.call_args.args[2:] if plane.call.called else None

    sent = sold(300, 1.62)
    check("its first fill: the rest of the stop is the position, nothing is sent",
          not sent and not plane.call.called, f"sent {change()}")
    stop["filled"] = 545.0          # the order's status ahead of the 245 fill
    sent = plane.stop_due(body, x, 1, body["position"], now)
    check("the broker's status ahead of the fills that have arrived: nothing is sent",
          not sent and not plane.call.called, f"sent {change()}")
    sold(245, 1.61)
    sent = sold(410, 1.61)
    check("all three fills: the stop still holds the 545 left, nothing is sent",
          not sent and not plane.call.called and stop["quantity"] - plane.filled_of(body, "stop") == body["position"],
          f"sent {change()}")

    stop.update(quantity=1500.0, filled=0.0)
    body["fills"] = body["fills"][:1]
    body["position"] = 1500.0
    sent = sold(900, 1.97, perm_id=2089866530, step="target1")
    check("a target's fill resizes a stop with nothing filled to the position",
          sent and change()[0] == "modify_order" and change()[1]["quantity"] == 600, f"sent {change()}")
    plane.call.reset_mock()
    stop.update(quantity=600.0, moved_at=now)
    sold(100, 1.62)
    sent = sold(150, 1.97, perm_id=2089866531, step="target2")
    check("a target's fill beside a stop part filled: the order's total is what it filled plus the position",
          sent and change()[1]["quantity"] == 450 and change()[1]["quantity"] - 100 == body["position"],
          f"sent {change()}")


def targets_beside_the_stop():
    """YAAS, task 324, 2026-12-15 17:28:32 UTC: long 2,500 with the stop
    resting for 2,500; the bid reached target 1 (1,250 at 4.80) and the plane
    sent SELL 1,250 LMT 4.80 beside the stop. IBKR refused it, 201 'Available
    Funds are insufficient to cover the change in margin requirements': the
    two sold 3,750 against 2,500 held, and IBKR margins the excess as a short.
    The position went out at 4.70 on the trail, 1,250 x 0.10 short of the
    target. PPCB, task 330, 17:39:05: the same, 1,500 at 5.10 beside a stop
    for 3,000. IBKR's what-if on PPCB at 17:44, long 1,500 (task 332) with
    its stop for 1,500 resting: SELL 1,500 LMT raised initial margin by
    $105,697 and SELL 750 by $53,035, against $39.4k of equity. Task 331
    sold 1,500 at 5.09 at once after its flatten had cancelled the stop."""
    print("\ntargets beside the resting stop:")
    sent = []                       # (tool, step, quantity or args), in the order the plane sent them
    plane = Plane.__new__(Plane)
    plane.save = Mock()
    plane.report = Mock()
    plane.workers = Mock()
    plane.flight = {}
    plane.call = Mock(side_effect=lambda body, step, tool, args: sent.append((tool, step, args)))
    plane.place = Mock(side_effect=lambda body, step, action, quantity, *rest: sent.append(
        ("place_order", step, quantity)))
    bid = [4.80]
    plane.book = Mock(return_value=Mock(read=Mock(side_effect=lambda fact: (bid[0], None))))
    x = {"stop_loss": 4.07, "stop_limit_price": None, "trail": None, "trail_from": None, "flatten_at": None,
         "targets": [{"price": 4.80, "quantity": 1250.0, "state": "waiting"}]}
    stop = {"perm_id": 2089871754, "quantity": 2500.0, "filled": 0.0, "status": "Submitted", "stop_price": 4.07,
            "limit_price": None, "order_type": "STP", "told": True, "moved_at": 0.0}
    body = {"id": 324, "kind": "enter", "state": "holding", "position": 2500.0, "stop": 4.07, "exits": x,
            "instrument_id": 716, "reason": "YAAS HOD break", "contract_shown": {"symbol": "YAAS"},
            "orders": {"entry": {"perm_id": 2089871753, "status": "Filled", "filled": 2500.0}, "stop": stop},
            "fills": [{"exec_id": "entry", "step": "entry", "shares": 2500.0, "price": 4.41,
                       "perm_id": 2089871753}]}
    plane.tasks = {324: body}
    now = 1e9
    plane.clock = lambda: now

    plane.hold(body, now)
    check("YAAS: the bid at target 1 resizes the stop to the 1,250 the target leaves before anything is sold",
          len(sent) == 1 and sent[0][0] == "modify_order" and sent[0][2]["quantity"] == 1250, f"sent {sent}")
    stop.update(quantity=1250.0, moved_at=now)          # the broker's answer to the resize
    sent.clear()
    plane.hold(body, now)
    check("then the target goes out, and stop and target together sell what is held",
          sent == [("place_order", "target1", 1250)] and stop["quantity"] + sent[0][2] == body["position"],
          f"sent {sent}")
    body["orders"]["target1"] = {"perm_id": 2089871755, "status": "Submitted", "quantity": 1250.0, "filled": 0.0}
    x["targets"][0]["state"] = "working"
    plane.apply_fill(body, "target1", {"exec_id": "t1", "side": "SLD", "shares": 1250, "price": 4.80,
                                       "perm_id": 2089871755})
    sent.clear()
    plane.hold(body, now)
    check("its fill leaves the stop for exactly the 1,250 still held: nothing is sent",
          sent == [] and x["targets"][0]["state"] == "done", f"sent {sent}")

    # PPCB, task 332: long 1,500 with its stop for 1,500, the position the
    # what-if priced, and a target for all of it at task 330's 5.10.
    x["targets"] = [{"price": 5.10, "quantity": 1500.0, "state": "waiting"}]
    body.update(id=332, position=1500.0, stop=4.88, instrument_id=1113,
                fills=[{"exec_id": "e", "step": "entry", "shares": 1500.0, "price": 4.735, "perm_id": 2089872366}])
    body["orders"] = {"stop": {**stop, "perm_id": 2089873190, "quantity": 1500.0, "stop_price": 4.88}}
    plane.tasks = {332: body}
    bid[0] = 5.10
    sent.clear()
    plane.hold(body, now)
    check("PPCB: a target for the whole position stands the stop down first, and sells nothing yet",
          sent == [("cancel_order", "park", {"perm_id": 2089873190})], f"sent {sent}")
    plane.after_park(body, {"step": "park"}, {"perm_id": 2089873190, "status": "Cancelled", "quantity": 1500.0,
                                              "filled": 0.0}, None)
    sent.clear()
    plane.hold(body, now)
    check("once the stop is cancelled the target goes out for the 1,500",
          sent == [("place_order", "target1", 1500)], f"sent {sent}")
    body["orders"]["target1"] = {"perm_id": 2089873188, "status": "Submitted", "quantity": 1500.0, "filled": 0.0}
    x["targets"][0]["state"] = "working"
    bid[0] = 5.02
    sent.clear()
    plane.hold(body, now + 1)
    check("a target still out within its life is left alone, and nothing is placed beside it",
          not plane.workers.submit.called and sent == [], f"sent {sent}")
    plane.hold(body, now + 5)
    check("one unfilled 5 s after it was sent is cancelled",
          plane.workers.submit.called and plane.workers.submit.call_args.args[1:] ==
          ("cancel_order", {"perm_id": 2089873188}))
    plane.on_order({"order_ref": "cp:332:target1", "perm_id": 2089873188, "status": "Cancelled"})
    kinds = [c.args[1] for c in plane.report.call_args_list]
    check("its shares go back under a stop placed again for the 1,500, not counted as a stop the broker "
          "cancelled", sent == [("place_order", "stop", 1500)] and "stop_replaced" not in kinds
          and not body["orders"]["stop"].get("replaced") and x["targets"][0]["state"] == "waiting",
          f"sent {sent}; reports {kinds}")
    plane.on_order({"order_ref": "cp:332:stop", "perm_id": 2089873190, "status": "Cancelled"})
    check("a late status of the stop stood down is not taken for the one placed again",
          body["orders"]["stop"].get("status") == "PendingSubmit", str(body["orders"]["stop"]))


def a_gain_is_protected():
    """NUAI, 2026-12-23: 3,474 at 6.093, stop 5.74, a trail from 6.75. The bid
    reached 6.45 and the trade was sold at 5.78."""
    print("\na stop moved once the trade is ahead:")
    now = datetime(2026, 12, 23, 8, 48, tzinfo=ET).timestamp()
    nuai = dict(contract={"symbol": "NUAI"}, when=["last >= 6.05"], expires="09:20 ET", action="BUY", quantity=3474,
                limit_price=6.11, outside_rth=True, stop_loss=5.74, stop_limit_price=5.50, trail=0.45, trail_from=6.75,
                protect_from=6.44, protect_stop=6.10)

    plane_saves = Mock()

    def body_saved(saves):
        return sum(c.args[0]["stop"] == 6.10 for c in saves.call_args_list)

    def plane_of(built, position):
        plane, sent, quote = Plane.__new__(Plane), [], [None]
        plane.save, plane.report, plane.workers, plane.flight = plane_saves, Mock(), Mock(), {}
        plane.call = lambda body, step, tool, args: sent.append((tool, args.get("stop_price"), args.get("limit_price"),
                                                                 args.get("quantity")))
        plane.book = Mock(return_value=Mock(read=Mock(side_effect=lambda fact: (quote[0], None))))
        body = {**built, "id": 1, "state": "holding", "position": position, "stop": built["exits"]["stop_loss"],
                "instrument_id": 7, "contract_shown": {"symbol": "NUAI"},
                "orders": {"entry": {"perm_id": 1, "status": "Filled", "filled": abs(position)},
                           "stop": {"perm_id": 2, "status": "Submitted", "quantity": abs(position), "filled": 0.0,
                                    "stop_price": built["exits"]["stop_loss"], "moved_at": 0.0}},
                "fills": [{"exec_id": "e", "step": "entry", "shares": position, "price": 6.093, "perm_id": 1}]}
        plane.tasks = {1: body}

        def at(price, when):
            """The calls sent at this quote; the broker takes a move."""
            quote[0] = price
            sent.clear()
            plane.hold(body, when)
            for tool, stop, limit, quantity in sent:
                body["orders"]["stop"].update(stop_price=stop, moved_at=when)
            return list(sent)
        return at, body
    built = tasks.build("enter", tools.bind("enter", nuai), now)
    text = tasks.describe({**built, "contract_shown": {"symbol": "NUAI"}})
    check("it is told in plain words", "stop moved to 6.1 once the quote reaches 6.44" in text, text)
    at, body = plane_of(built, 3474.0)
    check("under the price nothing moves", at(6.43, now) == [] and body["stop"] == 5.74)
    check("with no quote nothing moves", at(None, now + 1) == [] and body["stop"] == 5.74)
    saved = body_saved(plane_saves)
    got = at(6.45, now + 2)
    check("the new price is kept before it is sent", body_saved(plane_saves) > saved)
    check("at it the resting stop goes to the entry, its limit as far under it as before",
          got == [("modify_order", 6.10, 5.86, 3474.0)], got)
    check("and does not go back as the price falls", at(6.12, now + 5) == [] and body["stop"] == 6.10)
    at(6.80, now + 8)
    check("a trail takes it further", body["stop"] == 6.35, body["stop"])
    at(6.50, now + 11)
    check("and it is not brought back to the entry", body["stop"] == 6.35, body["stop"])
    short = tasks.build("enter", tools.bind("enter", {**nuai, "action": "SELL", "limit_price": 6.0, "stop_loss": 6.4,
                                                      "stop_limit_price": 6.6, "trail": None, "trail_from": None,
                                                      "protect_from": 5.6, "protect_stop": 6.0}), now)
    at, body = plane_of(short, -3474.0)
    check("a short's moves down", at(5.7, now) == [] and at(5.6, now + 2) == [("modify_order", 6.0, 6.2, 3474.0)])
    old = tasks.build("enter", tools.bind("enter", {**nuai, "protect_from": None, "protect_stop": None}), now)
    for key in ("protect_from", "protect_stop"):
        old["exits"].pop(key)
    at, body = plane_of(old, 3474.0)
    check("a task set before this was there is held as it was", at(6.45, now) == [] and body["stop"] == 5.74
          and "stop moved" not in tasks.describe(body))


def resting_targets():
    """[control] targets = "resting", against a broker that does what
    Ironbeam's demo did on 2026-12-22 (tests/ironbeam_position_exits.py): an
    exit on the position is resized with it and cancelled when it is flat."""
    print("\ntargets resting at the broker:")
    sent, clock, ids = [], [1e9], iter(range(1, 99))
    plane = Plane.__new__(Plane)
    plane.targets_rest = True
    plane.save, plane.report, plane.workers, plane.flight = Mock(), Mock(), Mock(), {}
    plane.orphans, plane.finish = [], Mock()
    plane.clock = lambda: clock[0]
    plane.call = lambda body, step, tool, args: sent.append({"step": step, "tool": tool, "args": args})
    plane.book = Mock(return_value=Mock(read=Mock(return_value=(100.0, None))))

    def task(tid, size, targets, kind="enter", quantity=None):
        x = {"stop_loss": 95.0, "stop_limit_price": None, "trail": None, "trail_from": None, "flatten_at": None,
             "exit_tif": "GTC", "targets": [{"price": p, "quantity": q, "state": "waiting"} for p, q in targets]}
        body = {"id": tid, "kind": kind, "state": "holding", "position": size, "stop": 95.0, "exits": x,
                "instrument_id": 7, "reason": "r", "contract_shown": {"symbol": "MES"},
                "orders": {"entry": {"perm_id": 500 + tid, "status": "Filled" if quantity in (None, size) else
                                     "Submitted", "quantity": quantity or size, "filled": size}},
                "fills": [{"exec_id": f"e{tid}", "step": "entry", "shares": size, "price": 100.0,
                           "perm_id": 500 + tid}]}
        plane.tasks = {tid: body}
        return body

    def answer(body, **more):
        """The broker takes the call just sent."""
        a = sent.pop()
        args = a["args"]
        if a["tool"] == "modify_order":
            held = next(o for o in body["orders"].values() if o.get("perm_id") == args["perm_id"])
            result = {**held, **{k: v for k, v in args.items() if k != "perm_id"}}
        else:
            result = {"perm_id": next(ids), "status": "Submitted", "filled": 0.0, **{k: args.get(k) for k in (
                "quantity", "order_type", "stop_price", "limit_price")}, "linked_exit": bool(args.get("oca_group"))}
        result.update(more)
        getattr(plane, f"after_{a['step'].rstrip('0123456789')}")(body, a, result, None)
        return a

    def step(body):
        sent.clear()
        plane.hold(body, clock[0])
        return [(a["step"], a["tool"], a["args"].get("quantity"), bool(a["args"].get("oca_group"))) for a in sent]

    body = task(1, 1.0, [(110.0, 1.0)])
    check("the stop goes first, linked to the position", step(body) == [("stop", "place_order", 1.0, True)], str(sent))
    answer(body)
    check("then the target, linked, with the market nowhere near it",
          step(body) == [("target1", "place_order", 1.0, True)] and sent[0]["args"]["limit_price"] == 110.0, str(sent))
    answer(body)
    clock[0] += 60
    check("both rest: nothing more is sent, and the target is not cancelled for being unfilled",
          step(body) == [] and not plane.workers.submit.called)

    stop, target = body["orders"]["stop"], body["orders"]["target1"]
    clock[0] += 20000
    for o, name in ((stop, "stop"), (target, "target1")):
        body["orders"][name].update(status="Cancelled", ib_status="EXPIRED")
    check("ended with the session, the stop is placed again", step(body) == [("stop", "place_order", 1.0, True)])
    answer(body)
    step(body)
    check("and the target", step(body) == [("target1", "place_order", 1.0, True)], str(sent))
    answer(body)
    clock[0] += 86400
    body["orders"]["stop"].update(status="Cancelled", ib_status="EXPIRED")
    check("and again at the next session's close", step(body) == [("stop", "place_order", 1.0, True)])
    answer(body)
    for again in (True, False):
        body["orders"]["stop"].update(status="Cancelled", ib_status="CANCELED")
        check("a linked stop cancelled is not placed again at once: the target's fill may be on its way",
              step(body) == [], str(sent))
        clock[0] += 6
        got = step(body)
        check("a stop cancelled any other way is placed again once" if again else "and not a second time",
              got == ([("stop", "place_order", 1.0, True)] if again else []), str(got))
        if again:
            answer(body)

    # MES, 2026-12-22 16:24:04 UTC: the target's cancel came 0.3 s before the
    # stop's fill, and the plane set about placing the target again.
    body = task(8, 1.0, [(110.0, 1.0)])
    step(body); answer(body)
    step(body); answer(body)
    body["orders"]["target1"].update(status="Cancelled", ib_status="CANCELED")
    early = step(body)
    plane.apply_fill(body, "stop", {"exec_id": "s8", "side": "SLD", "shares": 1.0, "price": 95.0,
                                    "perm_id": body["orders"]["stop"]["perm_id"]})
    check("a target cancelled just before the stop's fill is heard is not placed again",
          early == [] and sent == [] and plane.finish.called, f"{early} {sent}")
    plane.tasks = {}

    body = task(9, 1.0, [(110.0, 1.0)])
    step(body)
    a = sent.pop()
    plane.after_stop(body, a, None, "oca_group at Ironbeam closes the whole position: SELL 1 was asked and the "
                                    "position in XCME:MES.H27 is 0")
    check("a stop refused because the account shows no position is not replaced by a plain one",
          sent == [] and step(body) == [], str(sent))
    clock[0] += 11
    check("it is tried again, linked, while the task holds one", step(body) == [("stop", "place_order", 1.0, True)])

    body = task(2, 1.0, [(110.0, 1.0)])
    step(body)
    a = sent.pop()
    plane.after_stop(body, a, None, "400: no")
    check("a linked stop refused is replaced by a plain one at once",
          [(s["step"], s["args"]["quantity"], "oca_group" in s["args"]) for s in sent] == [("stop", 1.0, False)], str(sent))
    answer(body)
    check("and its target is then held here, not rested beside a stop it is not linked to", step(body) == [])

    body = task(3, 3.0, [(110.0, 1.0), (120.0, 2.0)])
    step(body); answer(body)
    first = step(body); answer(body)
    second = step(body); answer(body)
    check("two targets are plain limits that together sell what is held",
          first == [("target1", "place_order", 1.0, False)] and second == [("target2", "place_order", 2.0, False)],
          f"{first} {second}")
    plane.apply_fill(body, "target1", {"exec_id": "t", "side": "SLD", "shares": 1.0, "price": 110.0,
                                       "perm_id": body["orders"]["target1"]["perm_id"]})
    body["orders"]["stop"]["quantity"] = 2.0        # Ironbeam's own resize
    check("one filling leaves the other for the 2 still held, under a stop for 2",
          body["exits"]["targets"][0]["state"] == "done" and step(body) == [], str(sent))

    # The futures trader's: a second stop price and a trail, with a target linked.
    body = task(11, 1.0, [(110.0, 1.0)])
    body["exits"].update(protect_from=104.0, protect_stop=100.0, trail=3.0, trail_from=106.0)
    step(body); answer(body)
    step(body); answer(body)
    quote = plane.book.return_value.read
    quote.return_value = (104.0, None)
    clock[0] += 2
    got = step(body)
    check("a linked stop is moved in place, never cancelled, and the target is left alone",
          got == [("stop", "modify_order", 1.0, False)] and sent[0]["args"]["stop_price"] == 100.0, str(sent))
    answer(body)
    check("and is linked still", body["orders"]["stop"]["linked_exit"] and body["orders"]["target1"]["linked_exit"])
    body = json.loads(json.dumps(body))         # as a restart reads it back
    plane.tasks = {11: body}
    quote.return_value = (101.0, None)
    clock[0] += 20000
    for name in ("stop", "target1"):
        body["orders"][name].update(status="Cancelled", ib_status="EXPIRED")
    check("after a restart and its session's end it is placed again at the price it was moved to",
          step(body) == [("stop", "place_order", 1.0, True)] and sent[0]["args"]["stop_price"] == 100.0, str(sent))
    answer(body)
    step(body)
    step(body); answer(body)
    for price, wanted in ((106.0, 103.0), (102.0, 103.0), (109.0, 106.0)):
        quote.return_value = (price, None)
        clock[0] += 2
        if step(body):
            answer(body)
        check(f"with a trail the better of the two holds, and neither loosens it: {price:g}",
              body["stop"] == wanted == body["orders"]["stop"]["stop_price"], str(body["stop"]))
    quote.return_value = (100.0, None)

    body = task(4, 1.0, [(110.0, 1.0)], quantity=3.0)
    step(body); answer(body)
    check("a target for part of an entry still filling is not linked, or it would grow with the position",
          step(body) == [("target1", "place_order", 1.0, False)], str(sent))

    old = task(5, 1.0, [(110.0, 1.0)])
    step(old); answer(old)
    step(old); answer(old)
    perm = old["orders"]["target1"]["perm_id"]
    new = task(6, 1.0, [(115.0, 1.0)], kind="manage")
    new["orders"], new["stop"] = {}, 97.0
    new["exits"]["stop_loss"] = 97.0
    plane.tasks = {5: old}
    plane.left_working = lambda b: []
    plane.supersede(new)
    plane.tasks = {6: new}
    clock[0] += 2                               # a price move waits its second
    step(new)
    moved = [(a["tool"], a["args"]["perm_id"], a["args"]["stop_price"]) for a in sent]
    check("a manage moves the resting stop in place", moved == [("modify_order", old["orders"]["stop"]["perm_id"], 97.0)],
          str(sent))
    answer(new)
    step(new)
    check("and the resting target", [(a["tool"], a["args"]["perm_id"], a["args"]["limit_price"]) for a in sent]
          == [("modify_order", perm, 115.0)], str(sent))
    answer(new)
    check("then both rest as written", step(new) == [], str(sent))

    body = task(7, 1.0, [(110.0, 1.0)])
    step(body); answer(body)
    step(body)
    a = sent.pop()
    plane.after_target(body, a, None, "the market is closed")
    check("a target refused is not sent again at once", step(body) == [])
    clock[0] += 601
    check("but 10 minutes later", step(body) == [("target1", "place_order", 1.0, True)], str(sent))


def refused_move():
    """LIDR, 2026-12-16 13:03 UTC: task 369's stop rested at the broker, STP
    LMT 1.14 for 4,000 (perm_id 1533160164, PreSubmitted). Manage task 370 moved
    it to 1.155; IBKR refused the change, 201 'Invalid Price' (a sub-penny price
    over $1), and the order stayed working at 1.14. The plane marked the stop
    Refused and reported THE POSITION HAS NO STOP. Manage 371 adopted that mark
    and never sent its valid 1.16, so the trader cancelled it and placed a
    second stop: two 4,000-share sell stops at the broker for 2.5 s."""
    print("\na refused move of a working stop:")
    plane = Plane.__new__(Plane)
    plane.save = Mock()
    plane.report = Mock()
    plane.call = Mock()
    plane.place = Mock()
    plane.clock = lambda: 1e9
    x = {"stop_loss": 1.155, "stop_limit_price": 1.12, "targets": []}
    stop = {"perm_id": 1533160164, "quantity": 4000.0, "filled": 0.0, "status": "PreSubmitted", "stop_price": 1.14,
            "limit_price": 1.11, "order_type": "STP LMT", "told": True, "moved_at": 0.0}
    body = {"id": 370, "kind": "manage", "state": "holding", "position": 4000.0, "stop": 1.155, "exits": x,
            "contract_shown": {"symbol": "LIDR"}, "orders": {"stop": stop},
            "fills": [{"exec_id": "entry", "step": "entry", "shares": 4000.0, "price": 1.27, "perm_id": 1533160163}]}
    now = 1e9

    sent = plane.stop_due(body, x, 1, 4000.0, now)
    action = {"task": 370, "step": "stop", "tool": "modify_order", "args": plane.call.call_args.args[3]}
    check("the move to 1.155 is sent as a change to the working order",
          sent and plane.call.call_args.args[2] == "modify_order" and action["args"]["stop_price"] == 1.155)
    plane.after_stop(body, action, None, "IBKR refused the change: [{'code': 201, 'message': "
                                         "'Order rejected - reason:Invalid Price'}]")
    text = plane.report.call_args.args[2]
    held = body["orders"]["stop"]
    check("its refusal leaves the stop working at 1.14, not marked refused",
          not held.get("refused") and held["status"] == "PreSubmitted" and held["stop_price"] == 1.14, str(held))
    check("and the report says the stop still protects the position, not that there is none",
          "NO STOP" not in text and "still working" in text and "1.14" in text, text)
    plane.call.reset_mock()
    check("the refused move is not sent again at the same price",
          not plane.stop_due(body, x, 1, 4000.0, now + 5) and not plane.call.called)
    body["stop"] = 1.16                 # manage 371 adopts the stop with a valid price
    sent = plane.stop_due(body, x, 1, 4000.0, now + 6)
    check("a new stop price moves it", sent and plane.call.call_args.args[3]["stop_price"] == 1.16,
          f"sent {plane.call.call_args}")

    plane.report.reset_mock()
    body["orders"] = {"stop": {"status": "PendingSubmit"}}
    plane.after_stop(body, {"task": 370, "step": "stop", "tool": "place_order", "args": {}}, None,
                     "IBKR refused the order")
    check("a stop refused when first placed is still reported as no stop",
          body["orders"]["stop"].get("refused") and "NO STOP" in plane.report.call_args.args[2])


def unconfirmed_move():
    """CRML, 2026-12-23 14:48:52 UTC, task 518: the change of its stop from 2.83
    to 2.97 was not confirmed within 8 s. IBKR had taken it, and the trader was
    told the broker refused it and that the stop at 2.83 was still working."""
    print("\na move of a working stop the broker did not confirm:")
    now = [1000.0]
    why = "IBKR has not confirmed the change within 8 s; the order reads {'perm_id': 671835960, 'stop_price': 2.97}"

    def begin():
        plane = Plane(Mock(), "http://127.0.0.1:1", clock=lambda: now[0])
        plane.report, plane.save, sent = Mock(), Mock(), []
        plane.look = plane.stop_overdue = Mock(return_value=False)
        plane.book = Mock(return_value=Mock(read=Mock(return_value=(None, "no quote"))))

        def launch(action):
            plane.flight[action["task"]] = action
            sent.append(action)
        plane.launch = launch
        body = {"id": 518, "kind": "manage", "state": "holding", "position": 5000.0, "stop": 2.97, "instrument_id": 7,
                "contract_shown": {"symbol": "CRML"}, "reason": "", "fills": [],
                "exits": {"stop_loss": 2.97, "targets": []},
                "orders": {"stop": {"perm_id": 671835960, "status": "PreSubmitted", "quantity": 5000.0, "filled": 0.0,
                                    "stop_price": 2.83, "order_type": "STP", "told": True, "placed_at": 5.0}}}
        plane.tasks = {518: body}
        plane.hold(body, now[0])
        return plane, body, sent

    def listed(price):
        return [{"perm_id": 1, "stop_price": 9.0, "quantity": 1.0, "status": "Submitted"},
                {"perm_id": 671835960, "status": "PreSubmitted", "quantity": 5000.0, "filled": 0.0, "stop_price": price,
                 "order_type": "STP", "order_ref": "cp:518:stop"}]

    def told(plane):
        return [(c.args[1], c.args[2]) for c in plane.report.call_args_list]

    plane, body, sent = begin()
    plane.on_result(sent[-1], None, why)
    check("nothing is told before the broker is asked, for the list that is not the daemon's own copy", told(plane) == []
          and (sent[-1]["tool"], sent[-1]["args"]) == ("open_orders", {"all_clients": True}), f"{told(plane)} {sent[-1]}")
    plane.on_result(sent[-1], listed(2.97), None)
    stop = body["orders"]["stop"]
    check("a move the broker holds is recorded and told as made", stop["stop_price"] == 2.97 and stop["placed_at"] == 5.0
          and [k for k, _ in told(plane)] == ["stop_moved"] and "2.97" in told(plane)[0][1], f"{stop} {told(plane)}")
    now[0] += 5
    plane.hold(body, now[0])
    check("and is not sent again", len(sent) == 2, str(sent))

    for label, answer, error, words in (
            ("one it holds at the old price", listed(2.83), None, "lists the stop at 2.83 for 5000"),
            ("one it could not be asked about", None, "IBKR did not list the open orders within 20 s", "is not known")):
        plane, body, sent = begin()
        for _ in range(3):
            plane.on_result(sent[-1], None, why)
            plane.on_result(sent[-1], answer, error)
            early = len(sent) % 2
            now[0] += 1.1
            plane.hold(body, now[0])
        stop, said = body["orders"]["stop"], told(plane)
        check(f"{label} is told once, as that and not as refused", [k for k, _ in said] == ["stop_unconfirmed"]
              and words in said[0][1] and "the broker refused" not in said[0][1] and "still working" not in said[0][1],
              str(said))
        check("and stays due: the same change is sent again, a second later", not early and "move_refused" not in stop
              and stop["stop_price"] == 2.83 and [a["tool"] for a in sent] == ["modify_order", "open_orders"] * 3
              + ["modify_order"] and sent[-1]["args"] == sent[0]["args"], str(sent))
        plane.on_result(sent[-1], listed(2.97)[1], None)
        check("until it is taken", body["orders"]["stop"]["stop_price"] == 2.97 and told(plane)[-1][0] == "stop_moved")

    plane, body, sent = begin()
    plane.on_result(sent[-1], None, why)
    body["orders"]["stop"]["status"] = "Filled"
    body["orders"]["stop"]["filled"] = 5000.0
    plane.on_result(sent[-1], [], None)
    check("a stop that filled meanwhile is left to its fills", told(plane) == [] and len(sent) == 2, f"{told(plane)} {sent}")


def alerts():
    """Another service's alert wakes the wait the trader sleeps in, and is
    handed over once, beside its tasks' reports."""
    import tempfile
    import threading
    from aitrader.control.plane import Plane
    from aitrader.control.store import Store
    store = Store(os.path.join(tempfile.mkdtemp(), "control.db"))
    plane = Plane(store, "http://127.0.0.1:1")
    woke = []

    def wait():
        with plane.news:
            woke.append(plane.news.wait(5))
    waiter = threading.Thread(target=wait)
    waiter.start()
    while not plane.news._waiters:          # the condition's own list: the wait has begun
        pass
    rid = plane.alert("bell", "CGTL at 3.45: a new high of the day", {"symbol": "CGTL"})
    waiter.join()
    check("an alert wakes whoever waits for a report", woke == [True], woke)
    rows = store.reports(undelivered=True)
    check("it is a report of its own kind, with no task, its source and its numbers",
          [(r["report"], r["what"], r["task"], r["source"], r["data"]) for r in rows]
          == [(rid, "alert", None, "bell", {"symbol": "CGTL"})], rows)
    store.delivered(rid)
    check("and handed over once", store.reports(undelivered=True) == [])


def read_reports():
    """What the trader read with control-mcp's `reports` does not end its next
    wait; what it did not read, and what only others read, still does. Through
    the real service over loopback, as control-mcp reaches it."""
    import asyncio
    import socket
    import tempfile
    import threading
    import time
    import uvicorn
    from aitrader.control import client, mcp_server, service
    from aitrader.control.store import Store
    print("\nreports the trader has read:")
    store = service.STORE = Store(os.path.join(tempfile.mkdtemp(), "control.db"))
    plane = service.PLANE = Plane(store, "http://127.0.0.1:1")
    listener = socket.create_server(("127.0.0.1", 0))
    url = mcp_server.URL = f"http://127.0.0.1:{listener.getsockname()[1]}"
    mcp_server.WAKE_FLOOR_SECONDS = 0.2
    server = uvicorn.Server(uvicorn.Config(service.app, log_level="warning"))
    serving = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    serving.start()
    while not server.started and serving.is_alive():
        time.sleep(0.01)

    def ids(rows):
        return [r["report"] for r in rows]

    def wait():
        woke = asyncio.run(mcp_server.wait_for_report(None, seconds=0.2))
        return woke["woke_reason"], ids(woke["reports"])

    older, first, second = (plane.alert("bell", text) for text in ("older", "first", "second"))
    read = asyncio.run(mcp_server.forwarder(tools.reports)(after=older))
    check("reports hands over what came after the id given", ids(read) == [first, second], read)
    check("the next wait brings the older report it did not return, and none it did",
          ids(store.reports(undelivered=True)) == [older] and wait() == ("report", [older]))
    check("and the wait after that is not woken", wait() == ("condition_met", []))
    unread = plane.alert("bell", "read by others only")
    others = ids(client.reports(after=second, url=url)), ids(client.call("reports", {"after": second}, url))
    check("a read by any other caller leaves a report to wake the trader",
          others == ([unread], [unread]) and wait() == ("report", [unread]), others)
    server.should_exit = True
    serving.join(10)


def told_once():
    """CGEM, task 455, 2026-12-21 23:15:59 to 23:18:07 UTC: a watch on
    last >= 10.6 and volume_5m >= 20000, its window still filling, was
    reported cannot_evaluate 120 times, about once a second. The reason
    carried the seconds of volume held so far, so it read as a new one at
    every test, and each report woke the trader."""
    print("\na condition that cannot be evaluated is reported once for each reason:")
    start = datetime(2026, 12, 21, 18, 14, 53, tzinfo=ET).timestamp()
    plane = Plane.__new__(Plane)
    plane.report = Mock()
    plane.stream, plane.stream_why = "s1", None
    plane.subscribed = {455}
    book = Book(455)
    plane.books = {455: book}
    body = {**tasks.build("watch", tools.bind("watch", {
        "contract": {"symbol": "CGEM"}, "when": ["last >= 10.6", "volume_5m >= 20000"],
        "expires": "19:55 ET"}), start), "id": 455, "instrument_id": 455, "state": "armed"}
    plane.tasks = {455: body}
    plane.windows(body)

    def seconds(first, end, feed=True):
        """Test the task once a second: (second, kind, text) of each report."""
        out = []
        for i in range(first, end):
            if feed:
                book.on_tick({"received": start + i, "last": 10.66, "volume": 100000 + i})
            plane.report.reset_mock()
            plane.test(body, start + i)
            out += [(i, *c.args[1:3]) for c in plane.report.call_args_list]
        return out

    got = seconds(0, 200)
    check("a volume window filling for 200 s is one report, 30 s in",
          [(i, kind) for i, kind, _ in got] == [(30, "cannot_evaluate")], f"{len(got)} reports: {got[:3]}")
    check("it says since when volume has been seen, and how much is needed",
          "since 18:14:53 ET" in got[0][2] and "300 s needed" in got[0][2], got[0][2])
    plane.stream, plane.stream_why = None, "test"
    got = seconds(200, 220, feed=False)
    check("another reason, the stream down, is one more",
          [(i, kind) for i, kind, _ in got] == [(200, "cannot_evaluate")] and "stream is down" in got[0][2],
          f"{len(got)} reports: {got[:3]}")
    plane.stream, plane.stream_why = "s2", None
    got = seconds(220, 310)
    check("back to the window filling is one more, and readable follows when it is full",
          [(i, kind) for i, kind, _ in got] == [(220, "cannot_evaluate"), (300, "readable")],
          f"{len(got)} reports: {got[:3]}")


def cancelled_entry():
    """WYY, 2026-12-22 13:18:54 UTC: task 461's unfilled entry (BUY 300 LMT
    12.40, perm_id 1897263582) was cancelled at the broker by cancel_task,
    whose report listed the same order as left_working."""
    print("\nan unfilled entry cancelled with its task:")
    from unittest.mock import patch
    from aitrader.broker import BrokerError
    plane = Plane(Mock(), "http://127.0.0.1:1")
    plane.store.report.return_value = 2640
    plane.subscribe = Mock()
    plane.workers = Mock()
    entry = {"perm_id": 1897263582, "status": "Submitted", "quantity": 300.0, "filled": 0.0, "order_type": "LMT",
             "limit_price": 12.40}
    stop = {"perm_id": 1897263583, "status": "PreSubmitted", "quantity": 100.0, "filled": 0.0, "order_type": "STP",
            "stop_price": 11.90}
    target = {"perm_id": 1897263584, "status": "Submitted", "quantity": 100.0, "filled": 0.0, "order_type": "LMT",
              "limit_price": 13.40}

    def cancel(state, position, orders, broker):
        """cancel_task's answer, the report written with it, the broker calls
        made, and the reports written once the broker has answered."""
        plane.workers.submit.reset_mock()
        plane.store.report.reset_mock()
        plane.tasks = {461: {"id": 461, "kind": "enter", "state": state, "position": position, "instrument_id": 7,
                             "contract_shown": {"symbol": "WYY"}, "orders": {k: dict(o) for k, o in orders.items()}}}
        answer = Mock()
        plane.handle(("command", "cancel_task", {"task_id": 461}, answer))
        written = plane.store.report.call_args.args[2]
        plane.store.report.reset_mock()
        with patch("aitrader.control.plane.client.call", side_effect=broker) as call:
            for submitted in plane.workers.submit.call_args_list:
                try:
                    submitted.args[0](*submitted.args[1:])
                except Exception:
                    pass        # a worker thread keeps what its call raises to itself
        while not plane.inbox.empty():
            plane.handle(plane.inbox.get())
        return (answer.set_result.call_args.args[0], written, [c.args[:2] for c in call.call_args_list],
                plane.store.report.call_args_list)

    def perms(rows):
        return [(r["step"], r["perm_id"]) for r in rows or []]

    gone = [{"perm_id": 1897263582, "status": "Cancelled", "filled": 0.0}]
    sent = [("cancel_order", {"perm_id": 1897263582})]
    answer, written, calls, later = cancel("working", 0.0, {"entry": entry}, gone)
    check("the entry's cancel is sent, once", calls == sent, str(calls))
    check("the entry is not listed as left working, in the answer or the report",
          answer["left_working"] == [] and written["left_working"] == [], str(answer))
    check("it is listed apart, as being cancelled",
          perms(answer.get("cancelling")) == perms(written.get("cancelling")) == [("entry", 1897263582)], str(answer))
    check("a cancel the broker carries out is not reported again", later == [], str(later))

    answer, _, calls, _ = cancel("holding", 100.0, {"entry": entry, "stop": stop, "target1": target}, gone)
    check("part filled: the stop and target still resting are left working, the entry is not",
          perms(answer["left_working"]) == [("stop", 1897263583), ("target1", 1897263584)]
          and perms(answer.get("cancelling")) == [("entry", 1897263582)] and calls == sent, str(answer))

    answer, _, calls, _ = cancel("holding", 300.0, {"entry": {**entry, "status": "Filled"}, "stop": stop}, gone)
    check("filled: nothing is being cancelled and the stop is left working",
          perms(answer["left_working"]) == [("stop", 1897263583)] and answer.get("cancelling") == [] and calls == [],
          str(answer))

    for label, broker, words in (
            ("refused", BrokerError("no open order with that id"), "no open order with that id"),
            ("failed", OSError("connection reset"), "connection reset"),
            ("answered with the order still working", [{**entry, "messages": ["161: not cancellable"]}],
             "161: not cancellable"),
            ("answered with the order filled", [{**entry, "status": "Filled", "filled": 300.0}], "Filled")):
        later = cancel("working", 0.0, {"entry": entry}, broker)[3]
        check(f"a cancel {label} reaches the trader, as a report that wakes it",
              len(later) == 1 and later[0].args[:2] == (461, "refused") and later[0].kwargs == {"delivered": False}
              and "1897263582" in later[0].args[2]["text"] and words in later[0].args[2]["text"], str(later))


def sold_by_another():
    """UAMY, task 483, 2026-12-22 20:42:46 UTC: the dashboard cancelled the stop
    and sold 2,000 in pieces; the plane put a second stop for 2,000 beside it.
    The rest are what a review of the fix found it could do wrong."""
    print("\na position another program closes:")
    from unittest.mock import patch
    now, bid = [1e9], [2.91]

    class Account:
        """The broker: what is held, what others have working, what it was sent."""

        def __init__(self, held, orders=(), refuses=None, down=False):
            self.held, self.orders, self.refuses, self.down, self.sent = held, list(orders), refuses, down, []

        def call(self, tool, args, **rest):
            if self.down and tool in ("positions", "open_orders"):
                raise BrokerError("not known")
            if tool == "positions":
                return [{"contract": {"instrument_id": 7}, "position": self.held}] if self.held else []
            if tool in ("open_orders", "completed_orders", "executions"):
                return list(self.orders) if tool == "open_orders" else []
            self.sent.append((tool, args.get("quantity")))
            if tool == "close_position":
                if self.refuses:
                    raise BrokerError(self.refuses)
                return {"close_order": {"perm_id": 77, "status": "Submitted", "quantity": args["quantity"], "filled": 0.0}}
            return {"perm_id": 9, "status": "PreSubmitted", "quantity": args.get("quantity"), "stop_price": 2.84,
                    "order_type": "STP LMT", "filled": 0.0}

    def task(tid, size, **more):
        return {"id": tid, "kind": "enter", "state": "holding", "position": float(size), "stop": 2.84, "instrument_id": 7,
                "contract_shown": {"symbol": "UAMY"}, "reason": "", "expires": None, "when": [], "contract": {},
                "fills": [{"exec_id": f"e{tid}", "step": "entry", "shares": float(size), "price": 2.67, "perm_id": tid * 100}],
                "exits": {"stop_loss": 2.84, "stop_limit_price": 2.76, "targets": [], "exit_tif": "DAY"},
                "orders": {"stop": {"perm_id": tid * 10, "status": "PreSubmitted", "quantity": float(size), "filled": 0.0,
                                    "stop_price": 2.84, "order_type": "STP LMT", "told": True}}, **more}

    def held(*bodies):
        plane = Plane(Mock(), "http://127.0.0.1:1", clock=lambda: now[0])
        plane.store.report.return_value = 2837
        plane.store.task_insert.side_effect = lambda b: b.update(id=484)
        plane.subscribe, plane.workers = Mock(), Mock()
        plane.book = Mock(return_value=Mock(read=Mock(side_effect=lambda fact: (bid[0], None))))
        plane.quote = Mock(return_value={})
        plane.tasks = {b["id"]: b for b in bodies}
        return plane

    def answers(plane, account):
        with patch("aitrader.control.plane.client.call", side_effect=account.call):
            while plane.workers.submit.call_args_list:
                calls, plane.workers.submit.call_args_list = plane.workers.submit.call_args_list, []
                for c in calls:
                    c.args[0](*c.args[1:])
                while not plane.inbox.empty():
                    plane.handle(plane.inbox.get())

    def seconds(plane, account, n):
        for _ in range(n):
            now[0] += 1.1
            plane.every_second(now[0])
            answers(plane, account)
        return account.sent

    def kinds(plane):
        return [c.args[1] for c in plane.store.report.call_args_list]

    def gone(tid):
        return {"perm_id": tid * 10, "order_ref": f"cp:{tid}:stop", "status": "Cancelled"}

    def order(kind="MKT", quantity=2000.0, perm=2, **more):
        return {"contract": {"instrument_id": 7}, "action": "SELL", "status": "Submitted", "quantity": quantity,
                "order_type": kind, "perm_id": perm, "order_ref": "aitrader", **more}

    def fill(n, shares, side="SLD", perm=2):
        return {"exec_id": f"x{n}", "side": side, "shares": shares, "price": 2.91, "perm_id": perm, "order_ref": "aitrader",
                "contract": {"instrument_id": 7}}

    body = task(483, 2000)
    plane, account = held(body), Account(2000.0, [order()])
    plane.on_order(gone(483))
    answers(plane, account)
    check("the stop cancelled by another program is not put back at once", account.sent == [])
    seconds(plane, account, 3)
    check("nor beside its sale while that works", account.sent == [] and kinds(plane).count("foreign_order") == 1)
    for n, shares in enumerate((701, 499, 800)):
        plane.on_fill(fill(n, shares))
        account.held -= shares
        account.orders = [order(filled=2000.0 - account.held)] if account.held else []
        seconds(plane, account, 1)
    seconds(plane, account, 3)
    check("nor after it: the task ends, having placed nothing", account.sent == [] and body["state"] == "done"
          and body["position"] == 0, str((account.sent, body["state"], kinds(plane))))

    body = task(483, 2000)
    plane, account = held(body), Account(2000.0)
    plane.on_order(gone(483))
    check("a cancel nothing follows: the stop is back within three seconds", seconds(plane, account, 2)
          == [("place_order", 2000.0)] and "stop_replaced" in kinds(plane), str(account.sent))
    body = task(483, 2000)
    plane, account = held(body), Account(2000.0, down=True)
    plane.on_order(gone(483))
    check("and with a broker that does not answer", seconds(plane, account, 2) == [("place_order", 2000.0)], str(account.sent))

    for label, other in (("a limit resting far above", order("LMT", 100.0, limit_price=9.0)),
                         ("a stop of someone's", order("STP", 100.0)),
                         ("another task's order", order(order_ref="cp:12:stop"))):
        plane, account = held(task(483, 2000)), Account(2000.0, [other])
        plane.on_order(gone(483))
        check(f"{label} does not keep it off", seconds(plane, account, 2) == [("place_order", 2000.0)], str(account.sent))
    plane, account = held(task(483, 2000)), Account(2000.0, [order("LMT", 500.0, limit_price=2.90)])
    plane.on_order(gone(483))
    check("a sale of a part leaves a stop on the rest", seconds(plane, account, 5) == [("place_order", 1500.0)],
          str(account.sent))
    account.orders = []
    body = next(iter(plane.tasks.values()))
    check("and on all of it when that sale ends unsold", seconds(plane, account, 3)[-1] == ("modify_order", 2000.0),
          str(account.sent))

    body = task(483, 2000)
    plane, account = held(body), Account(1500.0)
    plane.on_fill(fill(0, 500))
    check("a part sold beside the resting stop: it is cut to what is held", seconds(plane, account, 4)
          == [("modify_order", 1500.0)] and body["position"] == 1500, str((account.sent, body["position"])))
    body = task(483, 2000)
    plane, account = held(body), Account(2000.0)
    plane.on_fill(fill(0, 500, "BOT", 3))
    plane.on_fill(fill(1, 500, "SLD", 4))
    check("shares added beside the task and sold again are not its own", seconds(plane, account, 4) == []
          and body["position"] == 2000, str((account.sent, body["position"])))

    body = task(483, 2000)
    plane, account = held(body), Account(0.0)
    plane.on_fill(fill(0, 2000))
    seconds(plane, account, 3)
    check("an account read as empty beside a resting stop is not believed at once", body["state"] == "holding")
    seconds(plane, account, 5)
    check("but in some seconds", body["state"] == "done" and account.sent == [("cancel_order", None)], str(account.sent))

    # Two tasks on one stock; the close of one is filled before it is answered.
    one, two = task(1, 500), task(2, 500)
    plane, account = held(one, two), Account(500.0)
    plane.close(one, now[0], None, None, "DAY", False)
    plane.on_order(gone(2))
    plane.on_fill(fill("c", 500, perm=77))
    seconds(plane, account, 6)
    check("a fill of one task's close is not taken off another's", one["position"] == 0 and two["position"] == 500
          and two["state"] == "holding" and ("place_order", 500.0) in account.sent, str((account.sent, two["position"])))

    def sell(plane):
        """Press Sell; the error, if it is refused."""
        asked = {**tasks.build("flatten", {"contract": {"instrument_id": 7}, "reason": "manual sell from the dashboard"},
                               now[0]), "instrument_id": 7, "contract_shown": {"symbol": "UAMY"}}
        answer = Mock()
        plane.handle(("command", "sell", asked, answer))
        return str(answer.set_exception.call_args) if answer.set_exception.called else None

    body = task(483, 2000)
    plane, account = held(body), Account(2000.0)
    check("the owner's Sell is taken", sell(plane) is None)
    told = [c for c in plane.store.report.call_args_list if c.args[1] == "alert"]
    check("the task stands down and the trader is told", body["state"] == "superseded" and len(told) == 1
          and "The owner pressed Sell for UAMY" in told[0].args[2]["text"] and "delivered" not in told[0].kwargs, str(told))
    check("a second click is refused", "already being sold" in (sell(plane) or ""))
    answers(plane, account)
    check("and the whole position is sold, once", account.sent == [("close_position", 2000.0)], str(account.sent))
    plane.on_order({"perm_id": 77, "status": "Cancelled", "filled": 0.0})
    account.sent.clear()
    seconds(plane, account, 4)
    check("a sale cancelled with nothing sold: the task holds it again, with a stop", 483 in plane.tasks
          and account.sent == [("place_order", 2000.0)] and "restored" in kinds(plane), str((account.sent, kinds(plane))))

    plane, account = held(task(483, 2000)), Account(2000.0, refuses="201: rejected")
    sell(plane)
    answers(plane, account)
    seconds(plane, account, 4)
    check("so does one the broker refused", 483 in plane.tasks
          and account.sent == [("close_position", 2000.0), ("place_order", 2000.0)],
          str((account.sent, kinds(plane))))

    body = task(483, 2000)
    plane, account = held(body), Account(2000.0)
    plane.close(body, now[0], None, None, "DAY", False)
    check("Sell while the task's own close is on its way is refused", "already being sold" in (sell(plane) or ""))

    body = task(483, 2000)
    plane, account = held(body), Account(1200.0)
    plane.on_reconcile({"open": [], "completed": [], "fills": []}, None)
    seconds(plane, account, 4)
    check("what others sold while the plane was away is found on its return", body["position"] == 1200, str(body["position"]))

    bid[0] = None
    plane = held(task(483, 2000))
    asked = {**tasks.build("flatten", {"contract": {"instrument_id": 7}, "reason": "manual sell"}, now[0]), "instrument_id": 7,
             "contract_shown": {"symbol": "UAMY"}}
    asked["close"].update(limit_pct=2.0, outside_rth=True)
    plane.subscribed, account, bid[0] = {7}, Account(2000.0), 2.91
    prices = []
    account.refuses = None
    real = account.call
    account.call = lambda tool, args, **rest: (prices.append((args.get("limit_price"), args.get("outside_rth")))
                                               if tool == "close_position" else None, real(tool, args))[1]
    plane.handle(("command", "sell", asked, Mock()))
    answers(plane, account)
    seconds(plane, account, 16)
    check("outside regular hours it is a limit through the bid, that works then", prices == [(2.85, True)], str(prices))


def given_back():
    """A close that fails gives the position back with its stop: a second time,
    over another flatten, across a restart, with targets out. The broker here
    keeps its orders, and cancels the trader's own before a close, as IBKR's
    close_position does."""
    print("\na position given back by a close that failed:")
    from unittest.mock import patch
    now, bid = [2e9], [2.91]

    class Account:
        def __init__(self, held, orders=(), refuses=False, rows=None):
            self.held, self.orders, self.refuses, self.rows = held, list(orders), refuses, rows
            self.completed, self.sent, self.calls, self.last = [], [], 0, 900

        def call(self, tool, args, **rest):
            self.calls += 1
            if tool == "positions":
                return self.rows or ([{"contract": {"instrument_id": 7}, "position": self.held}] if self.held else [])
            if tool in ("open_orders", "completed_orders", "executions"):
                return list({"open_orders": self.orders, "completed_orders": self.completed}.get(tool, []))
            self.sent.append((tool, args.get("quantity"), args.get("limit_price")))
            self.last += 1
            if tool == "close_position":
                self.completed += [{**o, "status": "Cancelled"} for o in self.orders]
                self.orders = []
                if self.refuses:
                    raise BrokerError("201: rejected")
                return {"close_order": {"perm_id": self.last, "status": "Submitted", "quantity": args["quantity"],
                                        "filled": 0.0, "limit_price": args.get("limit_price")}}
            if tool == "place_order":
                self.orders.append({"perm_id": self.last, "status": "PreSubmitted", "filled": 0.0, "action": args["action"],
                                    "contract": {"instrument_id": 7},
                                    **{k: args[k] for k in ("quantity", "stop_price", "limit_price", "order_type",
                                                            "order_ref")}})
                return self.orders[-1]
            for o in self.orders:
                if o["perm_id"] == args.get("perm_id"):
                    o.update({k: args[k] for k in ("quantity", "stop_price") if args.get(k)})
                    return dict(o)
            return {"perm_id": args.get("perm_id"), "status": "Cancelled"}

        def stops(self):
            return sum(o["quantity"] for o in self.orders if o["order_type"].startswith("STP"))

    def task(tid, size, targets=(), perm=None):
        body = {"id": tid, "kind": "enter", "state": "holding", "position": float(size), "stop": 2.84, "instrument_id": 7,
                "contract_shown": {"symbol": "UAMY"}, "reason": "", "expires": None, "when": [], "contract": {},
                "fills": [{"exec_id": f"e{tid}", "step": "entry", "shares": float(size), "price": 2.67, "perm_id": tid * 100}],
                "exits": {"stop_loss": 2.84, "stop_limit_price": 2.76, "targets": list(targets), "exit_tif": "DAY"},
                "orders": {"stop": {"perm_id": perm or tid * 10, "status": "PreSubmitted", "quantity": float(size),
                                    "filled": 0.0, "stop_price": 2.84, "order_type": "STP LMT", "told": True}}}
        return body

    def resting(body, **more):
        return {**body["orders"]["stop"], "order_ref": f"cp:{body['id']}:stop", "action": "SELL",
                "contract": {"instrument_id": 7}, **more}

    def plane_of(*bodies):
        plane = Plane(Mock(), "http://127.0.0.1:1", clock=lambda: now[0])
        numbers = iter(range(500, 600))
        plane.store.report.return_value = 1
        plane.store.task_insert.side_effect = lambda b: b.update(id=next(numbers))
        plane.subscribe, plane.workers, plane.subscribed = Mock(), Mock(), {7}
        plane.book = Mock(return_value=Mock(read=Mock(side_effect=lambda *a: (bid[0], None))))
        plane.quote = Mock(return_value={})
        plane.tasks = {b["id"]: b for b in bodies}
        return plane

    def answers(plane, account):
        with patch("aitrader.control.plane.client.call", side_effect=account.call):
            while plane.workers.submit.call_args_list:
                calls, plane.workers.submit.call_args_list = plane.workers.submit.call_args_list, []
                for c in calls:
                    c.args[0](*c.args[1:])
                while not plane.inbox.empty():
                    plane.handle(plane.inbox.get())

    def seconds(plane, account, n):
        for _ in range(n):
            now[0] += 1.1
            plane.every_second(now[0])
            answers(plane, account)

    def flatten(plane, account, name="sell", **close):
        body = {**tasks.build("flatten", {"contract": {"instrument_id": 7}, "reason": "x"}, now[0]), "instrument_id": 7,
                "contract_shown": {"symbol": "UAMY"}}
        body["close"].update(close)
        plane.handle(("command", name, body, Mock()))
        answers(plane, account)
        return body

    def whole(plane, account, size, tid=1):
        """Whether the task holds this many again, all of them under a stop."""
        body = plane.tasks.get(tid) or {}
        return body.get("state") == "holding" and body.get("position") == size and account.stops() == size

    body = task(1, 2000)
    plane, account = plane_of(body), Account(2000.0, [resting(body)], refuses=True)
    for turn in ("first", "second", "third"):
        flatten(plane, account)
        seconds(plane, account, 4)
        check(f"a {turn} Sell refused leaves a stop on all of it", whole(plane, account, 2000), str((plane.tasks, account.orders)))

    body = task(1, 2000)
    plane, account = plane_of(body), Account(2000.0, [resting(body)])
    flatten(plane, account, "arm")
    account.refuses = True
    flatten(plane, account, "arm")
    seconds(plane, account, 6)
    check("a flatten over a flatten, refused, gives back what the first took", whole(plane, account, 2000)
          and list(plane.tasks) == [1], str(plane.tasks))

    body = task(1, 2000, perm=11)
    plane, account = plane_of(body), Account(2000.0, [resting(body)], refuses=True)
    real = account.call
    account.call = lambda tool, args, **rest: real(tool, args) + (
        [resting(body, perm_id=10, status="Cancelled")] if tool == "completed_orders" else [])
    flatten(plane, account)
    seconds(plane, account, 6)
    check("an earlier stop under the same tag is not taken for the one cancelled", whole(plane, account, 2000),
          str((plane.tasks, account.orders)))

    body = task(1, 2000)
    plane, account = plane_of(body), Account(2000.0, [resting(body)])
    sale = flatten(plane, account)
    for n in range(2):
        plane.on_fill({"exec_id": f"q{n}", "side": "SLD", "shares": 400, "price": 2.9, "contract": {"instrument_id": 7},
                       "perm_id": sale["orders"]["close"]["perm_id"], "order_ref": "aitrader"})
    account.held = 1200.0
    plane.on_order({"perm_id": sale["orders"]["close"]["perm_id"], "status": "Cancelled", "filled": 800.0})
    seconds(plane, account, 6)
    check("a sale cut short gives back what it left", whole(plane, account, 1200), str((plane.tasks, account.orders)))

    bodies = task(1, 500), task(2, 500)
    plane, account = plane_of(*bodies), Account(1000.0, [resting(b) for b in bodies], refuses=True)
    flatten(plane, account)
    seconds(plane, account, 6)
    check("two tasks on one stock each get theirs back", account.stops() == 1000 and set(plane.tasks) == {1, 2},
          str((plane.tasks, account.orders)))

    body = task(1, 2000)
    plane, account = plane_of(body), Account(2000.0, [resting(body)])
    sale = json.loads(json.dumps(flatten(plane, account)))
    again = plane_of(sale)
    account.completed.append({"perm_id": sale["orders"]["close"]["perm_id"], "status": "Cancelled", "filled": 0.0})
    again.reconcile()
    answers(again, account)
    seconds(again, account, 6)
    check("a sale that ended while the plane was down is found on its return", whole(again, account, 2000),
          str((again.tasks, account.orders)))

    body = task(1, 2000, [{"price": 3.2, "quantity": 500.0, "state": "sending", "open": 500.0, "filled": 0.0}])
    body["orders"]["stop"]["quantity"] = 1500.0
    plane, account = plane_of(body), Account(2000.0, [resting(body)], refuses=True)
    flatten(plane, account)
    seconds(plane, account, 6)
    check("a target on its way at the time takes nothing from the stop", whole(plane, account, 2000),
          str((plane.tasks, account.orders)))

    body = task(1, 3)
    plane, account = plane_of(body), Account(3.0, [resting(body)], rows=[
        {"contract": {"instrument_id": 7}, "position": 1.0}, {"contract": {"instrument_id": 7}, "position": 2.0}])
    plane.reconcile()
    answers(plane, account)
    seconds(plane, account, 6)
    check("a contract listed in two rows is their sum", whole(plane, account, 3), str(body))
    flatten(plane, account)
    check("and is closed whole", account.sent[-1][:2] == ("close_position", 3.0), str(account.sent))

    body = task(1, 2000)
    plane, account = plane_of(body), Account(2000.0, [{"contract": {"instrument_id": 7}, "action": "SELL", "perm_id": 2,
                                                       "status": "PreSubmitted", "quantity": 2000.0, "filled": 0.0,
                                                       "order_type": "MKT", "order_ref": "aitrader"}])
    plane.on_order({"perm_id": 10, "order_ref": "cp:1:stop", "status": "Cancelled"})
    seconds(plane, account, 600)
    check("another's market order that waits is not asked after every second", account.calls < 200, str(account.calls))

    body = task(1, 2000)
    plane, account = plane_of(body), Account(2000.0, [resting(body)])
    flatten(plane, account, limit_pct=2.0, outside_rth=True)
    seconds(plane, account, 20)
    closes = [s for s in account.sent if s[0] == "close_position"]
    check("the owner's Sell off hours is one limit while the market is at it", closes == [("close_position", 2000.0, 2.85)],
          str(closes))
    bid[0] = 2.70
    seconds(plane, account, 3)
    closes = [s for s in account.sent if s[0] == "close_position"]
    check("and is sent again when the market has left it", closes[1:] == [("close_position", 2000.0, 2.65)], str(closes))

    # The market has left the Sell's limit, and sending it again fails before
    # the first is cancelled: no stop goes out beside a limit still working.
    bid[0] = 2.91
    body = task(1, 2000)
    plane, account = plane_of(body), Account(2000.0, [resting(body)])
    sale = flatten(plane, account, limit_pct=2.0, outside_rth=True)
    seconds(plane, account, 14)
    limit = sale["orders"]["close"]["perm_id"]
    real, trail = account.call, []

    def failing(tool, args, **rest):
        if tool == "close_position":
            raise BrokerError("the broker daemon is not reachable")
        if tool == "cancel_order" and args["perm_id"] == limit:
            trail.append("cancelled")
            return {"perm_id": limit, "status": "PendingCancel" if len(trail) == 1 else "Cancelled"}
        if tool == "place_order":
            trail.append("stop")
        return real(tool, args)
    account.call, bid[0] = failing, 2.70
    seconds(plane, account, 12)
    check("a Sell sent again that fails: its first limit is seen cancelled before a stop goes out",
          trail == ["cancelled", "cancelled", "stop"] and whole(plane, account, 2000), str((trail, plane.tasks)))

    for label, listed, placed in (("gone from the broker's open orders", False, 2000.0), ("still among them", True, 0)):
        body = task(1, 2000)
        body["orders"]["stop"]["status"] = "Cancelled"
        body["wait_for"] = [55]
        plane, account = plane_of(body), Account(2000.0)
        working = [{"perm_id": 55, "status": "Submitted", "contract": {"instrument_id": 7}, "action": "SELL",
                    "order_type": "LMT", "limit_price": 9.0, "quantity": 2000.0}] if listed else []
        real = account.call

        def refusing(tool, args, real=real, working=working, **rest):
            if tool == "cancel_order":
                raise BrokerError("Ironbeam does not list order 55")
            return working if tool == "open_orders" else real(tool, args)
        account.call = refusing
        seconds(plane, account, 6)
        check(f"a closing order whose cancel is refused, {label}", account.stops() == placed, str(account.orders))

    bid[0] = 2.91
    body = task(1, 2000)
    plane, account = plane_of(body), Account(2000.0, [resting(body)])
    flatten(plane, account, "arm")
    second = flatten(plane, account, "arm")
    check("a flatten over a flatten knows the closing order it replaces", [o["status"] for s, o in second["orders"].items()
          if s.startswith("closed")] == ["Cancelled"], str(second["orders"]))
    old = {"started": now[0] - 5, "open": [], "completed": [], "fills": []}
    plane.on_reconcile(old, None)
    check("a sale sent after the account was read is not taken for ended", second["state"] == "closing", second["state"])

    body = task(1, 2000)
    plane, account = plane_of(body), Account(2000.0, [{"contract": {"instrument_id": 7}, "action": "SELL", "perm_id": 2,
                                                       "status": "PreSubmitted", "quantity": 2000.0, "filled": 0.0,
                                                       "order_type": "MKT", "order_ref": "aitrader"}])
    plane.on_order({"perm_id": 10, "order_ref": "cp:1:stop", "status": "Cancelled"})
    seconds(plane, account, 40)
    account.orders = []
    plane.on_order({"perm_id": 2, "order_ref": "aitrader", "status": "Cancelled", "contract": {"instrument_id": 7}})
    seconds(plane, account, 2)
    check("another's sale that ends unsold: the stop is back at once, however long it waited", account.stops() == 2000,
          str(account.orders))
    bid[0] = 2.70

    from aitrader.control.service import in_regular_session
    for label, at, wanted in (("in the session", "2026-12-23T15:00+00:00", True), ("before the open", "2026-12-23T14:00+00:00", False),
                              ("after an early close", "2026-12-24T18:30+00:00", False),
                              ("before one", "2026-12-24T17:30+00:00", True), ("on a holiday", "2026-12-25T15:00+00:00", False)):
        check(f"the exchange's calendar: {label}", in_regular_session(datetime.fromisoformat(at)) is wanted)


def the_sell_button():
    """Where the dashboard's Sell goes, and that no failure makes it two."""
    print("\nthe dashboard's Sell:")
    from unittest.mock import patch
    from aitrader import api
    held = {"positions": {"data": [{"contract": {"instrument_id": 7, "symbol": "UAMY"}}]}}

    def press(health, sell=None, reports=(), orders=(), stuck=False):
        """(the answer, what the plane was asked to sell, what went straight to
        the broker)."""
        def broker(tool, args, **rest):
            if tool == "open_orders":
                return list(orders)
            if tool == "cancel_order" and stuck:
                raise BrokerError("not this connection's")
            return {"close_order": {"order_id": 1, "perm_id": 2, "status": "Submitted"}}
        direct = Mock(side_effect=broker)
        with patch("aitrader.control.client.health", side_effect=health), \
                patch("aitrader.control.client.sell", side_effect=sell) as sold, \
                patch("aitrader.control.client.reports", return_value=list(reports)), \
                patch("aitrader.api.client.call", direct), patch("aitrader.api.client.record"), \
                patch("aitrader.api.db.live_read", return_value=held), patch("aitrader.api.broker_db"), \
                patch("aitrader.api.SELL_WAIT_SEC", 0.3):
            answer = api.sell(7)
        return answer, [c.args[0] for c in sold.call_args_list], [c.args[0] for c in direct.call_args_list]
    up, sent = [{"healthy": True}], [{"task": 484, "alert": 10}]
    placed = {"task": 484, "what": "placed", "text": "", "order": {"close_order": {"order_id": 5, "perm_id": 6,
                                                                                   "status": "Submitted"}}}
    answer, sold, direct = press(up, sent, [{**placed, "task": 1}, placed])
    check("with the plane up it goes there and nowhere else", sold == [{"instrument_id": 7, "symbol": "UAMY"}]
          and direct == ["open_orders"] and answer["perm_id"] == 6, str((answer, sold, direct)))
    orders = [{"perm_id": 3, "contract": {"instrument_id": 7}, "mine": True},
              {"perm_id": 4, "contract": {"instrument_id": 7}, "client_id": 0},
              {"perm_id": 5, "contract": {"instrument_id": 8}, "client_id": 0}]
    answer, sold, direct = press(up, sent, [placed], orders)
    check("another program's order on the stock is cancelled first, the trader's left to the plane",
          direct == ["open_orders", "cancel_order"] and len(sold) == 1, str(direct))
    answer, sold, direct = press(up, sent, [placed], orders, stuck=True)
    check("one that cannot be cancelled refuses the Sell", answer.status_code == 409 and sold == [])
    for label, health in (("down", ControlError("not reachable")), ("not healthy", [{"healthy": False}])):
        answer, sold, direct = press(health)
        check(f"with it {label}, straight to the broker", sold == [] and direct == ["open_orders", "close_position"]
              and answer["perm_id"] == 2, str((answer, direct)))
    answer, sold, direct = press(up, ControlError("no answer"))
    check("a Sell the plane did not answer is not sent again to the broker", direct == ["open_orders"] and answer.status_code == 502)
    answer, sold, direct = press(up, sent, [{"task": 484, "what": "refused", "text": "the broker refused the close"}])
    check("a refused close is told", answer.status_code == 502 and b"refused the close" in answer.body and direct == ["open_orders"])
    answer, sold, direct = press(up, sent)
    check("one still on its way says so", answer["state"] == "sending" and direct == ["open_orders"], str(answer))


def stop_while_the_entry_fills():
    """Alpaca refuses a stop as a wash trade while the entry is still filling."""
    print("\na stop refused as a wash trade:")
    now = [1000.0]
    why = "Alpaca 403: potential wash trade detected. use complex orders (code 40310000)"
    for refusals, told in ((2, 0), (8, 1)):
        plane = Plane(Mock(), "http://127.0.0.1:1", clock=lambda: now[0])
        plane.store.report.return_value = 1
        sent, plane.call = [], lambda body, step, tool, args: sent.append({"step": step, "tool": tool, "args": args})
        body = {"id": 1, "kind": "enter", "state": "holding", "position": 2426.0, "stop": 2.48, "instrument_id": 7,
                "contract_shown": {"symbol": "RGP"}, "reason": "", "fills": [],
                "exits": {"stop_loss": 2.48, "stop_limit_price": 2.4, "targets": [], "exit_tif": "DAY",
                          "outside_rth": True},
                "orders": {"entry": {"perm_id": 5, "status": "Submitted", "quantity": 8000.0, "filled": 2426.0}}}
        plane.tasks = {1: body}
        early = 0
        for _ in range(refusals):
            plane.stop_due(body, body["exits"], 1, body["position"], now[0])
            plane.after_stop(body, sent[-1], None, why)
            early += bool(plane.stop_due(body, body["exits"], 1, body["position"], now[0]))
            now[0] += 1.1
        check(f"refused {refusals} times: sent once a second", len(sent) == refusals and not early, f"{len(sent)} {early}")
        kinds = [c.args[1] for c in plane.store.report.call_args_list]
        check(f"and the trader is {'told once' if told else 'not woken'}", kinds == ["refused"] * told, str(kinds))
        body["position"] = 8000.0
        plane.stop_due(body, body["exits"], 1, body["position"], now[0])
        check("then it is sent for all that has filled", sent[-1]["args"]["quantity"] == 8000.0)
        plane.after_stop(body, sent[-1], {"perm_id": 6, "status": "Submitted", "quantity": 8000.0, "stop_price": 2.48,
                                          "order_type": "STP LMT", "filled": 0.0}, None)
        check("and taken", body["orders"]["stop"]["perm_id"] == 6 and "wash_tries" not in body)
    the_entry_never_fills()


def the_entry_never_fills():
    """BIOA, 2026-12-24 15:17:07 UTC: 2,048 of 2,500 filled and the stop refused
    until the rest had. Here the rest never fills."""
    print("\nan entry that never fills completely, at a broker that takes no stop beside it:")
    from unittest.mock import patch
    now = [1000.0]

    class Account:
        """The broker: the entry it works, and the stop it takes or refuses."""

        def __init__(self, washes=True, late=0.0, heard="before", failures=0, refusal=None):
            self.washes, self.late, self.heard, self.failures, self.refusal = washes, late, heard, failures, refusal
            self.entry = {"perm_id": "e", "status": "Submitted", "quantity": 2500.0, "filled": 0.0}
            self.sent, self.stop, self.plane = [], 0.0, None

        def fill(self, shares):
            self.entry["filled"] += shares
            if self.entry["filled"] == 2500.0:
                self.entry["status"] = "Filled"
            return ("event", {"kind": "fill", "exec_id": f"x{self.entry['filled']:g}", "order_ref": "cp:16:entry",
                              "perm_id": "e", "side": "BOT", "shares": shares, "price": 5.26})

        def call(self, tool, args, **rest):
            self.sent.append((tool, args.get("quantity")))
            if tool == "cancel_order":
                if self.failures:
                    self.failures -= 1
                    raise BrokerError("Alpaca 500: internal error")
                if self.late:
                    event = self.fill(self.late)
                    if self.heard == "before":
                        self.plane.inbox.put(event)
                if self.entry["status"] != "Filled":
                    self.entry["status"] = "Cancelled"
                return dict(self.entry)
            if self.washes and self.entry["status"] == "Submitted":
                raise BrokerError("Alpaca 403: potential wash trade detected. use complex orders (code 40310000)")
            if self.refusal:
                raise BrokerError(self.refusal)
            self.stop = args["quantity"]
            return {"perm_id": "s", "status": "Submitted", "quantity": self.stop, "stop_price": 5.02,
                    "order_type": "STP", "filled": 0.0}

    def begin(account):
        plane = Plane(Mock(), "http://127.0.0.1:1", clock=lambda: now[0])
        plane.store.report.return_value = 1
        plane.subscribe, plane.workers, account.plane = Mock(), Mock(), plane
        plane.book = Mock(return_value=Mock(read=Mock(return_value=(5.25, None))))
        plane.quote = Mock(return_value={})
        body = {"id": 16, "kind": "enter", "state": "working", "position": 0.0, "stop": None, "instrument_id": 7,
                "contract_shown": {"symbol": "BIOA"}, "reason": "", "fills": [],
                "exits": {"stop_loss": 5.02, "stop_limit_price": None, "targets": [], "exit_tif": "DAY"},
                "orders": {"entry": dict(account.entry)}}
        plane.tasks = {16: body}
        return plane, body

    def answers(plane, account):
        with patch("aitrader.control.plane.client.call", side_effect=account.call):
            while plane.workers.submit.call_args_list or not plane.inbox.empty():
                calls, plane.workers.submit.call_args_list = plane.workers.submit.call_args_list, []
                for c in calls:
                    c.args[0](*c.args[1:])
                while not plane.inbox.empty():
                    plane.handle(plane.inbox.get())

    def heard(plane, account, event):
        plane.inbox.put(event)
        answers(plane, account)

    def seconds(plane, account, n):
        for _ in range(n):
            now[0] += 1.1
            plane.every_second(now[0])
            answers(plane, account)

    def told(plane):
        """The reports on the stop: what each is, and whether it tells of the cancel."""
        return [(c.args[1], "was cancelled" in c.args[2]["text"]) for c in plane.store.report.call_args_list
                if c.args[1] != "filled"]

    def cancels(account):
        return sum(tool == "cancel_order" for tool, _ in account.sent)

    account = Account()
    plane, body = begin(account)
    heard(plane, account, account.fill(2048.0))
    seconds(plane, account, 1)
    check("the rest is given a few seconds to fill", cancels(account) == 0 and account.stop == 0, str(account.sent))
    seconds(plane, account, 4)
    check("then it is cancelled, and the stop rests for what was bought", account.stop == 2048.0
          and account.sent[-2:] == [("cancel_order", None), ("place_order", 2048.0)] and cancels(account) == 1,
          str(account.sent))
    text = plane.store.report.call_args.args[2]["text"]
    check("told in one report: the stop rests, the rest was cancelled, what is held", told(plane) == [("placed", True)]
          and "stop resting at the broker, STP 5.02 for 2048" in text and "452 of 2500" in text
          and "position is 2048" in text, text)
    seconds(plane, account, 30)
    check("and nothing more is sent or told", len(told(plane)) == 1 and account.sent[-1] == ("place_order", 2048.0),
          str(account.sent))

    account = Account(late=100.0)
    plane, body = begin(account)
    heard(plane, account, account.fill(2048.0))
    seconds(plane, account, 5)
    check("a fill that arrives during the cancel is in the stop", account.sent[-1] == ("place_order", 2148.0)
          and "352 of 2500" in plane.store.report.call_args.args[2]["text"] and told(plane) == [("placed", True)],
          str((account.sent, told(plane))))

    account = Account(late=100.0, heard="after")
    plane, body = begin(account)
    heard(plane, account, account.fill(2048.0))
    seconds(plane, account, 5)
    check("one not heard of yet does not hold up the stop for the others", account.stop == 2048.0, str(account.sent))
    heard(plane, account, ("event", {"kind": "fill", "exec_id": "late", "order_ref": "cp:16:entry", "perm_id": "e",
                                     "side": "BOT", "shares": 100.0, "price": 5.26}))
    check("and is under it when it is, the cancel told then with the right numbers",
          account.sent[-1] == ("modify_order", 2148.0) and told(plane) == [("placed", False), ("stop_moved", True)]
          and "352 of 2500" in plane.store.report.call_args.args[2]["text"], str((account.sent, told(plane))))

    account = Account(late=452.0)
    plane, body = begin(account)
    heard(plane, account, account.fill(2048.0))
    seconds(plane, account, 5)
    check("an entry that fills in full before the cancel reaches it is not told as cancelled",
          account.stop == 2500.0 and told(plane) == [("placed", False)], str((account.sent, told(plane))))

    account = Account()
    plane, body = begin(account)
    heard(plane, account, account.fill(2048.0))
    seconds(plane, account, 2)
    heard(plane, account, account.fill(452.0))
    seconds(plane, account, 5)
    check("one that fills within those seconds is not cancelled", account.stop == 2500.0 and cancels(account) == 0,
          str(account.sent))

    account = Account(failures=1)
    plane, body = begin(account)
    heard(plane, account, account.fill(2048.0))
    seconds(plane, account, 7)
    check("a cancel that fails is sent again", account.stop == 2048.0 and cancels(account) == 2, str(account.sent))

    account = Account(refusal="Alpaca 422: invalid stop price")
    plane, body = begin(account)
    heard(plane, account, account.fill(2048.0))
    seconds(plane, account, 5)
    check("the stop then refused for good: the cancel is told with that", told(plane) == [("refused", True)],
          str(told(plane)))

    account = Account(washes=False)
    plane, body = begin(account)
    heard(plane, account, account.fill(2048.0))
    seconds(plane, account, 30)
    check("a broker that takes the stop beside the open entry: the entry goes on", account.stop == 2048.0
          and account.sent == [("place_order", 2048.0)] and body["orders"]["entry"]["status"] == "Submitted",
          str(account.sent))

    account = Account()
    plane, body = begin(account)
    heard(plane, account, account.fill(2048.0))
    for _ in range(10):         # a call's answer at a time, up to the cancel, which is left unanswered
        if (plane.flight.get(16) or {}).get("step") == "cut":
            break
        now[0] += 1.1
        plane.every_second(now[0])
        with patch("aitrader.control.plane.client.call", side_effect=account.call):
            calls, plane.workers.submit.call_args_list = plane.workers.submit.call_args_list, []
            for c in calls:
                c.args[0]()
        while not plane.inbox.empty():
            plane.handle(plane.inbox.get())
    plane.supersede({"id": 17, "kind": "manage", "instrument_id": 7, "position": 2048.0, "orders": {},
                     "exits": body["exits"]})
    written = plane.store.report.call_args.args[2]
    check("a manage that takes over during the cancel: the entry is told as being cancelled, not as left working",
          written["left_working"] == [] and [x["step"] for x in written.get("cancelling") or []] == ["entry"], str(written))


def target_before_the_room():
    """RGP, 2026-12-24 09:30:24 ET: the stop halved for a target, and Alpaca still
    holding the shares."""
    print("\na target sent before the broker has freed its shares:")
    now = [1000.0]
    short = "Alpaca 403: insufficient qty available for order (requested: 4000, available: 0) (code 40310000)"
    chain = "Alpaca 422: order chain not fully replaced (code 42210000)"
    for refusals in (2, 20):
        plane = Plane(Mock(), "http://127.0.0.1:1", clock=lambda: now[0])
        plane.store.report.return_value = 1
        plane.book = Mock(return_value=Mock(read=Mock(return_value=(2.84, None))))
        plane.quote = Mock(return_value={})
        sent, plane.call = [], lambda body, step, tool, args: sent.append({"step": step, "tool": tool, "args": args})
        body = {"id": 10, "kind": "manage", "state": "holding", "position": 8000.0, "stop": 2.63, "instrument_id": 7,
                "contract_shown": {"symbol": "RGP"}, "reason": "", "fills": [],
                "exits": {"stop_loss": 2.56, "stop_limit_price": 2.46, "exit_tif": "DAY", "outside_rth": True,
                          "targets": [{"price": 2.84, "quantity": 4000.0, "state": "waiting"}]},
                "orders": {"stop": {"perm_id": 1, "status": "Submitted", "quantity": 8000.0, "filled": 0.0,
                                    "stop_price": 2.63, "order_type": "STP LMT", "told": True}}}
        x, target = body["exits"], body["exits"]["targets"][0]
        plane.tasks = {10: body}

        def turn():
            sent.clear()
            now[0] += 1.1
            if not plane.stop_due(body, x, 1, 8000.0, now[0]):
                plane.targets_due(body, x, 1, 8000.0, now[0])
            return [(s["step"], s["args"]["quantity"]) for s in sent]

        def taken(quantity, perm):
            plane.after_stop(body, sent[-1], {"perm_id": perm, "status": "Submitted", "quantity": quantity,
                                              "stop_price": 2.63, "order_type": "STP LMT", "filled": 0.0}, None)
        first = turn()
        taken(4000.0, 2)
        tried = 0
        while turn() == [("target1", 4000.0)] and tried < refusals:
            plane.after_target(body, sent[-1], None, short)
            tried += 1
        if refusals == 2:
            check("the stop gives up the shares, and the target is sent until it is taken",
                  first == [("stop", 4000.0)] and tried == 2 and target["state"] == "sending", f"{first} {tried} {target}")
            plane.after_target(body, sent[-1], {"perm_id": 3, "status": "Submitted", "quantity": 4000.0, "filled": 0.0},
                               None)
            check("and taken, with the stop at the other half", target["state"] == "working" and turn() == [])
            continue
        check("refused every time, its shares go back under the stop", target["state"] == "refused"
              and sent[-1]["args"]["quantity"] == 8000.0, f"{tried} {target} {sent}")
        plane.after_stop(body, sent[-1], None, chain)
        check("the stop's own change refused as not yet is not final",
              "move_refused" not in body["orders"]["stop"] and turn() == [("stop", 8000.0)], str(body["orders"]["stop"]))
        taken(8000.0, 4)
        check("and then covers the whole position", turn() == [] and plane.stop_rest(body) == 8000.0)


def an_entry_the_account_cannot_trade():
    """NLST, 2026-12-28 17:36 UTC: quoted by IBKR, not tradable at Alpaca, armed
    and refused a second later. Through the real client, over loopback."""
    import threading
    from datetime import timedelta, timezone
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from aitrader.control import service
    print("\nan entry on a stock the account's broker does not trade:")
    contract, says = {"instrument_id": 7, "symbol": "NLST"}, [None]

    class Daemon(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            code, answer = {"/call/quote": (200, {"result": [{"contract": contract}]}),
                            "/call/positions": (200, {"result": [{"contract": contract, "position": 100}]}),
                            "/tradable": says[0]}[self.path]
            if code is None:
                return                  # hangs up without an answer
            data = json.dumps(answer).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Daemon)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    before, service.BROKER_URL = service.BROKER_URL, f"http://127.0.0.1:{server.server_port}"
    soon = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    of = {"contract": {"symbol": "NLST"}}
    entry = {**of, "when": ["last >= 6"], "expires": soon, "action": "BUY", "quantity": 1500, "limit_price": 6.11,
             "stop_loss": 5.9}

    def why_not(kind, args):
        return refused(service.prepare, kind, tools.bind(kind, args))
    try:
        says[0] = 200, {"tradable": False}
        why = why_not("enter", entry)
        check("it is refused when written, with the reason", "NLST not tradable" in (why or ""), str(why))
        for kind, args in (("watch", {**of, "when": ["last >= 6"], "expires": soon}),
                           ("manage", {**of, "expires": soon, "stop_loss": 5.9}), ("flatten", of)):
            why = why_not(kind, args)
            check(f"a {kind} on it is not", why is None, str(why))
        for label, answer in (("one it trades", (200, {"tradable": True})),
                              ("a broker that does not say", (200, {"tradable": None})),
                              ("a fact that could not be read", (422, {"error": "Alpaca did not answer"})),
                              ("a daemon that does not know the question", (404, {"detail": "Not Found"})),
                              ("no answer at all", (None, None))):
            says[0] = answer
            why = why_not("enter", entry)
            check(f"{label} holds no entry back", why is None, str(why))
    finally:
        service.BROKER_URL = before
        server.shutdown()
        server.server_close()


def main():
    an_entry_the_account_cannot_trade()
    alerts()
    read_reports()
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
    stop_filling()
    targets_beside_the_stop()
    a_gain_is_protected()
    resting_targets()
    refused_move()
    unconfirmed_move()
    told_once()
    cancelled_entry()
    sold_by_another()
    given_back()
    the_sell_button()
    stop_while_the_entry_fills()
    target_before_the_room()
    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
