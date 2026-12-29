#!/usr/bin/env python3
"""A position's exits going from one task to another, and back: no share counted
twice, none left out, none without its stop. No broker: one is played by hand
that, as Alpaca does, refuses an order for shares another holds and gives a
moved order a new id under its old tag.

    python3 tests/control_handover_offline.py
"""
import os
import sys
import tempfile
from datetime import datetime, timezone
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aitrader.broker import BrokerError
from aitrader.control import tasks
from aitrader.control.plane import Plane
from aitrader.control.store import Store

FAILED = []
NOW = [1_800_000_000.25]


def check(label, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   {detail}" if not ok else ""))
    if not ok:
        FAILED.append(label)


def stamp(at=None):
    return datetime.fromtimestamp(NOW[0] if at is None else at, timezone.utc).isoformat()


class Broker:
    """One contract, its orders and fills. A fill reaches the plane when the
    test says so (`hear`), or at the next reconcile."""

    def __init__(self, held=0.0):
        self.held, self.orders, self.fills, self.sent, self.last = held, [], [], [], 100
        self.refuse_close, self.during_close, self.unheard = False, None, []

    def order(self, ref, quantity, stop, kind="STP", action="SELL"):
        self.last += 1
        o = {"perm_id": f"p{self.last}", "order_ref": ref, "status": "Submitted", "quantity": float(quantity), "filled": 0.0,
             "stop_price": stop, "limit_price": None, "order_type": kind, "action": action, "mine": True,
             "contract": {"instrument_id": 7}}
        self.orders.append(o)
        return o

    def working(self):
        return [o for o in self.orders if o["status"] == "Submitted"]

    def fill(self, o, shares, price=1.46):
        o["filled"] += shares
        if o["filled"] >= o["quantity"] - 1e-9:
            o["status"] = "Filled"
        self.held += shares if o["action"] == "BUY" else -shares
        event = {"kind": "fill", "exec_id": f"x{len(self.fills)}", "order_ref": o["order_ref"], "perm_id": o["perm_id"],
                 "side": "BOT" if o["action"] == "BUY" else "SLD", "shares": shares, "price": price, "time": stamp(),
                 "contract": {"instrument_id": 7}}
        self.fills.append(event)
        self.unheard.append(event)
        return event

    def call(self, tool, args, **rest):
        if tool == "positions":
            return [{"contract": {"instrument_id": 7}, "position": self.held}] if self.held else []
        if tool == "open_orders":
            return [dict(o) for o in self.working()]
        if tool == "completed_orders":
            return [dict(o) for o in self.orders if o["status"] != "Submitted"]
        if tool == "executions":
            return [dict(f) for f in self.fills]
        self.sent.append((tool, args.get("quantity"), args.get("stop_price")))
        if tool == "place_order":
            out = sum(o["quantity"] - o["filled"] for o in self.working() if o["action"] == args["action"])
            if args["quantity"] > abs(self.held) - out + 1e-9:
                raise BrokerError(f"Alpaca 403: insufficient qty available for order (requested: {args['quantity']:g}, "
                                  f"available: {max(0, abs(self.held) - out):g}) (code 40310000)")
            return dict(self.order(args["order_ref"], args["quantity"], args["stop_price"], args["order_type"], args["action"]))
        if tool == "modify_order":
            old = next(o for o in self.orders if o["perm_id"] == args["perm_id"])
            if old["status"] != "Submitted":
                raise BrokerError("Alpaca 422: order is not open")
            new = self.order(old["order_ref"], args["quantity"], args["stop_price"], old["order_type"], old["action"])
            new["filled"], old["status"] = old["filled"], "Replaced"
            return dict(new)
        if tool == "cancel_order":
            for o in self.orders:
                if o["perm_id"] == args["perm_id"] and o["status"] == "Submitted":
                    o["status"] = "Cancelled"
                    return dict(o)
            raise BrokerError("no such order")
        if tool == "close_position":
            if self.during_close:
                self.during_close()
            if self.refuse_close:
                raise BrokerError("Alpaca 422: order is already in filled state")
        raise AssertionError(tool)

    def covered(self):
        return sum(o["quantity"] - o["filled"] for o in self.working() if o["order_type"].startswith("STP"))


class Desk:
    """The plane on that broker, with a real store."""

    def __init__(self, broker):
        self.broker, self.dir = broker, tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.dir.name, "control.db"))
        self.bid = 1.53
        self.start()

    def start(self):
        plane = self.plane = Plane(self.store, "http://127.0.0.1:1", clock=lambda: NOW[0])
        plane.subscribe, plane.workers, plane.subscribed, plane.stream = Mock(), Mock(), {7}, "up"
        plane.book = Mock(return_value=Mock(read=Mock(side_effect=lambda *a: (self.bid, None))))
        plane.quote = Mock(return_value={})
        plane.tasks = {b["id"]: b for b in self.store.tasks(("armed", "firing", "working", "holding", "closing"))}

    def run(self):
        plane = self.plane
        with patch("aitrader.control.plane.client.call", side_effect=self.broker.call):
            while plane.workers.submit.call_args_list or not plane.inbox.empty():
                calls, plane.workers.submit.call_args_list = plane.workers.submit.call_args_list, []
                for c in calls:
                    c.args[0](*c.args[1:])
                while not plane.inbox.empty():
                    plane.handle(plane.inbox.get())

    def seconds(self, n):
        for _ in range(n):
            NOW[0] += 1.1
            self.plane.every_second(NOW[0])
            self.run()

    def hear(self):
        """The stream brings the fills not yet heard of."""
        while self.broker.unheard:
            self.plane.handle(("event", self.broker.unheard.pop(0)))
        self.run()

    def reconnect(self):
        """Everything of the day is read again, as after any drop of the stream."""
        self.plane.reconcile()
        self.run()

    def bought(self, size, stop, kind="STP", entry=None):
        """An enter task that holds what it bought, under its stop."""
        b = self.broker
        body = {**tasks.build("flatten", {"contract": {"instrument_id": 7}, "reason": "x"}, NOW[0]), "kind": "enter",
                "state": "holding", "instrument_id": 7, "contract_shown": {"symbol": "XRX"}, "stop": stop,
                "position": float(size), "close": None,
                "exits": {"stop_loss": stop, "stop_limit_price": None, "targets": [], "exit_tif": "DAY"}}
        self.store.task_insert(body)
        o = b.order(f"cp:{body['id']}:entry", entry or size, None, "MKT", "BUY")
        b.fill(o, float(size), 1.52)
        b.unheard.clear()
        rest = b.order(f"cp:{body['id']}:stop", size, stop, kind)
        f = b.fills[-1]
        body["fills"] = [{"exec_id": f["exec_id"], "step": "entry", "shares": float(size), "price": 1.52, "time": f["time"],
                          "perm_id": o["perm_id"]}]
        body["orders"] = {"entry": dict(o), "stop": {**rest, "told": True}}
        self.plane.tasks[body["id"]] = body
        self.store.task_save(body)
        NOW[0] += 5
        return body, o, rest

    def command(self, name, payload):
        answer = Mock()
        self.plane.handle(("command", name, payload, answer))
        return answer

    def manage(self, stop, **more):
        """As the service sets one: the position read from the account, then armed."""
        side = 1 if self.broker.held > 0 else -1
        args = {"contract": {"instrument_id": 7}, "stop_loss": stop, "reason": "trail it", "expires": "2027-06-01T20:00:00+00:00", **more}
        body = {**tasks.build("manage", args, NOW[0]), "instrument_id": 7, "contract_shown": {"symbol": "XRX"}}
        body["exits"] = tasks.exits_of(args, NOW[0], side)
        body["position"] = self.broker.held
        self.command("arm", body)
        NOW[0] += 0.2
        self.run()
        return body

    def flatten(self):
        body = {**tasks.build("flatten", {"contract": {"instrument_id": 7}, "reason": "out"}, NOW[0]), "instrument_id": 7,
                "contract_shown": {"symbol": "XRX"}}
        self.command("arm", body)
        self.run()
        return body

    def flatten_working(self):
        """A flatten whose closing order the broker takes, cancelling the stops first as Alpaca's does."""
        real = self.broker.call

        def takes(tool, args, **rest):
            if tool != "close_position":
                return real(tool, args)
            for o in self.broker.working():
                o["status"] = "Cancelled"
            return {"close_order": {"perm_id": "close", "status": "Submitted", "quantity": args["quantity"], "filled": 0.0}}
        self.broker.call = takes
        return self.flatten()

    def cancel(self, body):
        self.command("cancel_task", {"task_id": body["id"], "reason": "changed my mind"})
        self.run()
        NOW[0] += 2

    def told(self):
        return [r["text"] for r in self.store.reports(0, 500)]


def places(broker):
    return [s for s in broker.sent if s[0] == "place_order"]


def left_by_a_cancelled_task():
    print("\na manage after cancel_task (XRX, 11,000 shares, 2026-12-24):")
    d = Desk(Broker())
    old, _, stop = d.bought(11000, 1.46)
    d.cancel(old)
    new = d.manage(1.48)
    d.seconds(30)
    told = [t for t in d.told() if "does not take the stop" in t]
    check("the stop that was left goes on protecting them", d.broker.covered() == 11000 and stop["status"] == "Submitted",
          str(d.broker.orders))
    check("the trader is told once, at once, which stop is in the way", len(told) == 1
          and f"Task {old['id']} left its stop there, STP 1.46 for 11000, perm_id {stop['perm_id']}" in told[0]
          and "NO STOP AT THE BROKER" not in told[0], str(told))
    stop["status"] = "Cancelled"
    d.seconds(12)
    check("cancelled by the trader, the new one goes out", d.broker.covered() == 11000
          and d.broker.working()[0]["stop_price"] == 1.48 and new["position"] == 11000, str(d.broker.sent[-2:]))

    d = Desk(Broker(11000.0))
    d.broker.order("aitrader", 11000, 1.40)
    d.manage(1.46)
    d.seconds(30)
    told = [t for t in d.told() if "does not take the stop" in t]
    check("held by an order no task left: told once, and where to look", len(told) == 1 and "open_orders lists them" in told[0]
          and "NO STOP AT THE BROKER" not in told[0], str(told))

    d = Desk(Broker(500.0))
    d.manage(1.46)
    d.seconds(3)
    check("with nothing in the way the stop is placed", places(d.broker) == [("place_order", 500.0, 1.46)], str(d.broker.sent))


def filled_while_stood_down():
    print("\nwhat a task's orders fill while a flatten has its position (RGP, 5,500 shares, 2026-12-24):")

    def begin(size, entry=None):
        d = Desk(Broker())
        d.broker.refuse_close = True
        return (d, *d.bought(size, 1.46, entry=entry))

    def heard(d, o, shares):
        d.broker.fill(o, shares)
        d.plane.handle(("event", d.broker.unheard.pop()))

    def flatten(d, before=None, during=None):
        """A flatten, with something happening before it reads the account and
        something after, while its close is on its way."""
        body = {**tasks.build("flatten", {"contract": {"instrument_id": 7}, "reason": "out"}, NOW[0]), "instrument_id": 7,
                "contract_shown": {"symbol": "XRX"}}
        d.broker.during_close = during
        d.command("arm", body)
        if before:
            before()
        d.run()
        return body

    def cancelled(d):
        for o in d.broker.working():
            o["status"] = "Cancelled"

    def whole(d, body, size):
        """The task holds what the account holds, all of it under a stop, and
        every fill of its orders once."""
        own = [f["exec_id"] for f in d.broker.fills if f["order_ref"].startswith(f"cp:{body['id']}:")]
        now = d.plane.tasks.get(body["id"]) or {}
        return now.get("position") == size == d.broker.held == d.broker.covered() \
            and sorted(f["exec_id"] for f in now["fills"]) == sorted(own)

    def state(d):
        return str((d.plane.tasks, d.broker.working(), d.broker.sent))

    # The rest fills after the account was read again, or before.
    for label, wait in (("the rest later", 3), ("the rest at once", 0)):
        d, old, _, stop = begin(5500)
        for shares in (2861, 672, 1020):
            heard(d, stop, shares)
        d.run()
        real = d.broker.call
        if not wait:
            def call(tool, args, d=d, stop=stop, real=real, **rest):
                if tool == "completed_orders" and stop["status"] == "Submitted":
                    d.broker.fill(stop, 57)
                    d.plane.inbox.put(("event", d.broker.unheard.pop()))
                return real(tool, args)
            d.broker.call = call
        flatten(d, before=lambda: heard(d, stop, 890))
        if wait:
            check(f"{label}: given back for what the account held, the fill counted once", whole(d, old, 57), state(d))
            d.seconds(wait)
            heard(d, stop, 57)
            d.run()
        d.seconds(3)
        done = [t for t in d.told() if f"task {old['id']} done" in t]
        check(f"{label}: the closing report has every share", len(done) == 1 and "bought 5500 at 1.52, sold 5500 at 1.46; "
              "position 0" in done[0], str(d.told()))
        check(f"{label}: no order was sized from a short count", [s[0] for s in d.broker.sent] == ["close_position"],
              str(d.broker.sent))

    d, old, _, stop = begin(1000)
    flatten(d, during=lambda: heard(d, stop, 300))
    d.seconds(5)
    check("sold after the account was read: taken from the position", whole(d, old, 700), state(d))

    d, old, _, stop = begin(1000)
    flatten(d, before=lambda: heard(d, stop, 300), during=lambda: heard(d, stop, 200))
    d.seconds(5)
    check("sold before the read and after it: each once", whole(d, old, 500), state(d))

    d, old, _, stop = begin(1000)
    flatten(d, during=lambda: heard(d, stop, 1000))
    d.seconds(5)
    done = [t for t in d.told() if f"task {old['id']} done" in t]
    check("sold whole while the close was on its way: the task ends and says so", not d.plane.tasks and len(done) == 1
          and "sold 1000 at 1.46; position 0" in done[0] and not places(d.broker), str(d.told()))

    # The task's entry goes on filling: those shares are its own, and need its stop.
    for when in ("before", "during"):
        for ending in ("the stop still there", "the stop cancelled"):
            d, old, entry, stop = begin(1000, entry=2000)
            real = d.broker.call

            def call(tool, args, d=d, real=real, **rest):
                if tool == "completed_orders":      # a tick while the orders are being read
                    d.plane.inbox.put(("event", {"kind": "tick", "instrument_id": 7}))
                return real(tool, args)
            d.broker.call = call
            buys = lambda: heard(d, entry, 500)
            ends = (lambda: cancelled(d)) if ending == "the stop cancelled" else (lambda: None)
            if when == "before":
                flatten(d, before=buys, during=ends)
            else:
                flatten(d, during=lambda: (buys(), ends()))
            d.seconds(6)
            check(f"bought {when} the {'read' if when == 'before' else 'close'}, {ending}: all of it is under the stop",
                  whole(d, old, 1500), state(d))
            check("and no change was asked of a stop already gone", not [t for t in d.told() if "refused moving" in t],
                  str(d.told()))

    # The closing order sold some before it ended.
    for label, before, during, sale, size in (
            ("bought before the read", 500, 0, 800, 700), ("bought after it", 0, 500, 800, 700),
            ("sold before the read", -300, 0, 500, 200), ("sold after it", 0, -300, 500, 200)):
        d, old, entry, stop = begin(1000, entry=2000)

        def moves(n, d=d, entry=entry, stop=stop):
            if n:
                heard(d, entry if n > 0 else stop, abs(n))
        real = d.broker.call

        def takes(tool, args, d=d, real=real, during=during, moves=moves, **rest):
            if tool != "close_position":
                return real(tool, args)
            moves(during)
            cancelled(d)
            return dict(d.broker.order("aitrader", args["quantity"], None, "MKT")) and {
                "close_order": dict(d.broker.orders[-1])}
        d.broker.call = takes
        flatten(d, before=lambda: moves(before))
        closing = d.broker.orders[-1]
        heard(d, closing, sale)
        closing["status"] = "Cancelled"
        d.plane.on_order(dict(closing))
        given = (d.plane.tasks.get(old["id"]) or {}).get("position")
        d.run()
        d.seconds(6)
        check(f"a sale cut short, {label}: what is left, under its stop", given == size and whole(d, old, size),
              f"{given} {state(d)}")

    d, one, _, stop = begin(500)
    two, _, _ = d.bought(500, 1.46)
    flatten(d, before=lambda: heard(d, stop, 200))
    d.seconds(5)
    check("two tasks, one's stop filling: each is given back its own", [d.plane.tasks[b["id"]]["position"] for b in (one, two)]
          == [300, 500] and d.broker.covered() == d.broker.held == 800, state(d))

    d = Desk(Broker())
    d.broker.held = -1000.0
    body = {**tasks.build("flatten", {"contract": {"instrument_id": 7}, "reason": "x"}, NOW[0]), "kind": "enter",
            "state": "holding", "instrument_id": 7, "contract_shown": {"symbol": "XRX"}, "stop": 1.6, "position": -1000.0,
            "close": None, "exits": {"stop_loss": 1.6, "stop_limit_price": None, "targets": [], "exit_tif": "DAY"}}
    d.store.task_insert(body)
    stop = d.broker.order(f"cp:{body['id']}:stop", 1000, 1.6, action="BUY")
    body.update(orders={"stop": {**stop, "told": True}}, fills=[])
    d.plane.tasks[body["id"]] = body
    d.broker.refuse_close = True
    flatten(d, before=lambda: heard(d, stop, 300), during=lambda: heard(d, stop, 200))
    d.seconds(5)
    check("a short is given back the same way", d.plane.tasks[body["id"]]["position"] == d.broker.held == -500
          and d.broker.covered() == 500, state(d))


left_by_a_cancelled_task()
filled_while_stood_down()
print(f"\n{'ALL PASS' if not FAILED else f'{len(FAILED)} FAILED'}")
sys.exit(1 if FAILED else 0)
