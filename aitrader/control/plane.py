"""The control thread: the one writer of task state.

Everything that can change a task arrives on one queue and is handled on
this thread, one message at a time: a command from the trader, an event of
the broker daemon's stream (tick, fill, order status, connection), the
answer to a broker call, a timer. Nothing else writes a task, so a task's
state is never the product of two things racing.

Woken by change, not a clock: a tick re-tests only the tasks that read that
instrument. A once-a-second pass covers what no event announces: a window
opening, an expiry, a flatten time, a condition that has been unreadable
long enough to report.

Broker calls run on worker threads, one in flight per task, because a call
can take seconds to be acknowledged and other tasks must keep being tested
meanwhile. A call's answer comes back as a message like any other.

What this thread may do with a task's order is send it as written, or not
send it and say why. Every price and quantity it computes is arithmetic on
the trader's own numbers and a published quote: a trailing stop is the
trader's offset from the highest price since the fill; a stop's unfilled
quantity is the position.
"""

import json
import logging
import queue
import threading
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor

from aitrader.broker import BrokerError, client
from aitrader.control import ControlError, conditions, tasks as taskdef
from aitrader.control.facts import Book, premarket_range
from aitrader.control.store import OPEN_STATES

log = logging.getLogger("aitrader.control")

DEAD = ("Cancelled", "ApiCancelled", "Inactive")
ENDED = DEAD + ("Filled",)
ROLE = "trader"
# How long a condition may be unreadable before the trader is told. A
# reporting cadence: nothing is sent or withheld because of it.
UNKNOWN_REPORT_SEC = 30.0
# A resting stop is moved at most this often, so a trail on a fast tape is
# one modify a second carrying the latest price, not one per tick.
MOVE_MIN_SEC = 1.0
# A target is sent when the market is at its price, so it fills at once or
# the market has left it. While it is out, the shares it sells are not under
# the stop (a stop beside it would sell more than is held); one still
# unfilled this long after it was sent is cancelled, and its shares go back
# to the stop until the market reaches the target again.
TARGET_LIFE_SEC = 5.0
# A target that rests at the broker and is refused (a market closed or halted,
# say) is tried again this often, and given up after this many tries.
TARGET_RETRY_SEC = 600.0
TARGET_TRIES = 60
# A broker that ends every order at its session's close has not taken the exit
# away: it is placed again each time. One that expires sooner than this after
# it was placed is counted as cancelled, so nothing is placed over and over.
EXPIRY_MIN_SEC = 600.0
# A linked exit the broker cancels usually means the other one filled, and the
# cancel can be heard first (0.3 s, MES, 2026-12-22). This long is left for
# that fill before the exit is taken for lost and placed again.
LINK_GRACE_SEC = 5.0
# A linked stop refused because the account shows no such position is tried
# again this often: a plain stop there could open a position of its own.
NO_POSITION_RETRY_SEC = 10.0
# Alpaca takes no stop while the entry that opened the position is still filling:
# it calls the two sides a wash trade. RGP had no stop for 9 s on 2026-12-24, until
# the trader wrote another. The stop is sent again this often, less often after
# WASH_FAST_TRIES, and the trader is told once it has been refused WASH_TOLD_TRIES
# times.
# So is a change to a stop while the last one is still being made, and an exit for
# shares an order just reduced or cancelled still holds.
NOT_YET = ("wash trade", "order chain not fully replaced", "insufficient qty available")
WASH_RETRY_SEC = 1.0
WASH_SLOW_SEC = 10.0
WASH_FAST_TRIES = 20
WASH_TOLD_TRIES = 5
# Nothing bounds how long an entry goes on filling, and what it has bought has no
# stop for as long (BIOA 6.5 s and NUCL 7.5 s, 2026-12-24, ended only because both
# filled in full). Refused as a wash trade for this long, the stop goes first: the
# rest of the entry is cancelled.
ENTRY_CUT_SEC = 3.0
# A target refused so is sent again a second later, this many times, before its
# shares go back under the stop.
TARGET_ROOM_TRIES = 8
# A flatten priced off the market, on a contract only just subscribed, waits
# this long for its first quote before saying it could not be priced.
PRICE_WAIT_SEC = 15.0
# A stop cancelled at the broker by someone else is often the first half of a
# close: the dashboard's Sell cancels it, then sells. Placed again at once, it
# stood beside that sale for the whole position, and after it with nothing held
# (UAMY, 2026-12-22). This long is left before the account is read, and as long
# again between reads.
TAKEN_GRACE_SEC = 1.0
# An account said to hold nothing, with the task's stop still resting, is
# believed after this long: ending the task cancels that stop.
FLAT_SURE_SEC = 5.0
# While another order goes on closing the position, the account is read this
# often after the first LOOK_OFTEN_SEC: a market order can wait for an open.
LOOK_OFTEN_SEC = 15.0
LOOK_SLOW_SEC = 15.0
# The owner's Sell outside regular hours is a limit: one the market has left is
# sent again at the quote of the moment, this long after it was sent.
REPRICE_SEC = 5.0
PASS_SEC = 1.0
ORPHANS_MAX = 500


def not_yet(error):
    """Whether a refusal is of the moment: the same order is taken shortly."""
    return any(words in str(error or "").lower() for words in NOT_YET)


def unconfirmed(error):
    """Whether a change was sent and the broker has said neither that it took it
    nor that it refused it (the IBKR backend's modify_order)."""
    return "has not confirmed the change" in str(error or "")


def tag(task_id, step):
    return f"cp:{task_id}:{step}"


def tag_of(order_ref):
    """(task id, step) of one of this plane's order tags, else None."""
    parts = str(order_ref or "").split(":")
    if len(parts) == 3 and parts[0] == "cp" and parts[1].isdigit():
        return int(parts[1]), parts[2]
    return None


def signed(fill):
    shares = float(fill.get("shares") or 0)
    return shares if str(fill.get("side") or "").upper() in ("BOT", "BUY") else -shares


def held_of(rows, iid):
    """What the account holds of a contract: a broker can list it in more rows
    than one (Ironbeam), and the position is their sum."""
    return sum(float(p.get("position") or 0) for p in rows or []
               if (p.get("contract") or {}).get("instrument_id") == iid)


def order_row(d, **more):
    """What is kept of an order the broker answered with."""
    return {"perm_id": d.get("perm_id"), "order_id": d.get("order_id"), "status": d.get("status"),
            "quantity": d.get("quantity"), "filled": d.get("filled") or 0.0, "stop_price": d.get("stop_price"),
            "limit_price": d.get("limit_price"), "order_type": d.get("order_type"), "ib_status": d.get("ib_status"),
            "linked_exit": bool(d.get("linked_exit")), **more}


class Plane(threading.Thread):

    # [control] targets = "resting": see config.py.
    targets_rest = False

    def __init__(self, store, broker_url, clock=time.time, targets_rest=False):
        super().__init__(name="control-plane", daemon=True)
        self.targets_rest = targets_rest
        self.store = store
        self.url = broker_url
        self.clock = clock
        self.inbox = queue.Queue()
        self.tasks = {}             # id -> body: every open task
        self.books = {}             # instrument id -> Book
        self.subscribed = set()     # instruments the daemon's stream carries for us
        self.asking = set()         # instruments being added to it now
        self.stream = None          # the stream's id while it is up
        self.stream_why = "not connected yet"
        self.flight = {}            # task id -> its broker call in flight
        self.backlog = {}           # task id -> calls waiting behind that one
        self.orphans = deque(maxlen=ORPHANS_MAX)    # fills not yet matched to a task's order
        self.workers = ThreadPoolExecutor(max_workers=8, thread_name_prefix="control-call")
        self.news = threading.Condition()           # notified at every report
        self.answering = None       # the reports of the command being answered, while one is
        self.stopping = threading.Event()
        self.reconciled = False
        self.read_again = 0.0

    # ── called from other threads ────────────────────────────────────

    def ask(self, name, payload, timeout=120):
        """Run one command on the control thread and wait for its answer."""
        answer = Future()
        self.inbox.put(("command", name, payload, answer))
        return answer.result(timeout)

    def stop(self):
        self.stopping.set()
        self.inbox.put(("stop",))

    # ── the loop ─────────────────────────────────────────────────────

    def run(self):
        for body in self.store.tasks(OPEN_STATES):
            self.tasks[body["id"]] = body
        threading.Thread(target=self.read_stream, name="control-stream", daemon=True).start()
        last_pass = 0.0
        while not self.stopping.is_set():
            try:
                message = self.inbox.get(timeout=PASS_SEC)
            except queue.Empty:
                message = None
            try:
                if message is not None:
                    self.handle(message)
                now = self.clock()
                if now - last_pass >= PASS_SEC:
                    last_pass = now
                    self.every_second(now)
            except Exception:
                log.exception("control thread: %r", message and message[0])

    def handle(self, message):
        kind = message[0]
        if kind == "event":
            self.on_event(message[1])
        elif kind == "result":
            self.on_result(*message[1:])
        elif kind == "entry_cancel":
            self.on_entry_cancel(*message[1:])
        elif kind == "command":
            _, name, payload, answer = message
            self.answering = []
            try:
                result = getattr(self, f"do_{name}")(payload)
                if isinstance(result, dict) and self.answering:
                    result["reports"] = self.answering
                answer.set_result(result)
            except ControlError as exc:
                answer.set_exception(exc)
            except Exception as exc:
                log.exception("command %s", name)
                answer.set_exception(ControlError(f"the control plane failed on {name}: {exc!r}"))
            finally:
                self.answering = None
        elif kind == "stream_up":
            self.stream, self.stream_why = message[1], None
            self.subscribed.clear()
            self.asking.clear()
            self.subscribe()
            self.reconcile()
        elif kind == "stream_down":
            self.stream, self.stream_why = None, message[1]
            for book in self.books.values():
                book.lose(f"the broker daemon's stream is down: {message[1]}")
        elif kind == "subscribed":
            self.on_subscribed(*message[1:])
        elif kind == "reconcile":
            self.on_reconcile(*message[1:])
        elif kind == "premarket":
            self.on_premarket(*message[1:])

    def read_stream(self):
        """Its own thread: the daemon's stream, reconnected for as long as
        the plane runs. Each reconnect is announced, because nothing is
        replayed: the plane reads the account again."""
        backoff = 1.0
        while not self.stopping.is_set():
            try:
                for event in client.stream([], role=ROLE, url=self.url):
                    if event.get("kind") == "hello":
                        backoff = 1.0
                        self.inbox.put(("stream_up", event.get("stream")))
                    elif event.get("kind") == "overflow":
                        raise BrokerError(event.get("error") or "the stream overflowed")
                    elif event.get("kind") != "heartbeat":
                        self.inbox.put(("event", event))
                    if self.stopping.is_set():
                        return
            except BrokerError as exc:
                self.inbox.put(("stream_down", str(exc)))
            self.stopping.wait(backoff)
            backoff = min(backoff * 2, 5.0)

    # ── instruments and facts ────────────────────────────────────────

    def instruments(self, body):
        return {i for i in [body.get("instrument_id"), *(body.get("aliases") or {}).values()] if i is not None}

    def needed(self):
        out = set()
        for body in self.tasks.values():
            out |= self.instruments(body)
        return out

    def windows(self, body):
        """Have each instrument keep as much volume history as this task's
        longest window of it reads."""
        for term in conditions.parse_all(body["when"]):
            for ref in term.refs():
                if ref.window:
                    iid = body["instrument_id"] if ref.alias is None else body["aliases"].get(ref.alias)
                    self.book(iid).need_window(ref.window)

    def subscribe(self):
        """Bring the stream's instruments in line with what open tasks read."""
        for body in self.tasks.values():
            self.windows(body)
        if self.stream is None:
            return
        need = self.needed()
        add = sorted(need - self.subscribed - self.asking)
        remove = sorted(self.subscribed - need)
        if not add and not remove:
            return
        self.asking |= set(add)
        self.subscribed -= set(remove)
        for iid in remove:
            self.books.pop(iid, None)
        stream = self.stream

        def go():
            try:
                answer, error = client.stream_instruments(stream, add=add, remove=remove, url=self.url), None
            except BrokerError as exc:
                answer, error = None, str(exc)
            self.inbox.put(("subscribed", add, answer, error))
        self.workers.submit(go)

    def on_subscribed(self, asked, answer, error):
        self.asking -= set(asked)
        outcome = {a.get("instrument_id"): a for a in answer or []}
        for iid in asked:
            book = self.books.setdefault(iid, Book(iid))
            got = outcome.get(iid) or {}
            if got.get("watching"):
                self.subscribed.add(iid)
            else:
                book.lose(f"the broker gives no quote stream for it: {got.get('error') or error}")
        for body in list(self.tasks.values()):
            if body["state"] == "armed" and self.instruments(body) & set(asked):
                self.seed_premarket(body)

    def book(self, iid):
        return self.books.setdefault(iid, Book(iid))

    def reader(self, body, now):
        """read(ref) for this task's conditions."""
        def read(ref):
            iid = body["instrument_id"] if ref.alias is None else body["aliases"].get(ref.alias)
            if self.stream is None:
                return None, f"the broker daemon's stream is down: {self.stream_why}"
            if iid not in self.subscribed:
                book = self.books.get(iid)
                return None, (book.unreadable if book and book.unreadable else "its quote is being subscribed")
            return self.book(iid).read(ref.fact, ref.window, now)
        return read

    def quote(self, body):
        return self.book(body["instrument_id"]).snapshot() if body.get("instrument_id") in self.books else {}

    def seed_premarket(self, body):
        """Read today's bars and the session's hours for every instrument
        whose premarket range this task tests and is not known yet."""
        for term in conditions.parse_all(body["when"]):
            for ref in term.refs():
                if not ref.fact.startswith("premarket"):
                    continue
                iid = body["instrument_id"] if ref.alias is None else body["aliases"].get(ref.alias)
                book = self.book(iid)
                if book.premarket is not None or getattr(book, "seeding", False):
                    continue
                book.seeding = True

                def go(iid=iid):
                    spec = {"instrument_id": iid}
                    try:
                        [hours] = client.call("get_market_schedule", {"days": 1, "contracts": [spec]},
                                              role=ROLE, url=self.url)
                        bars = client.call("bars", {"contract": spec, "duration": "1 D", "bar_size": "1 min",
                                                    "use_rth": False, "max_bars": 1500}, role=ROLE, url=self.url)
                        self.inbox.put(("premarket", iid, hours, bars.get("bars") or [], None))
                    except (BrokerError, ValueError) as exc:
                        self.inbox.put(("premarket", iid, None, None, str(exc)))
                self.workers.submit(go)

    def on_premarket(self, iid, hours, bars, error):
        book = self.book(iid)
        book.seeding = False
        if error or hours is None or hours.get("error"):
            book.no_premarket(f"the broker did not answer for today's bars and hours "
                              f"({error or hours.get('error')})")
            return
        regular = (hours.get("regular_sessions") or [None])[0]
        if regular is None:
            book.no_premarket("the broker lists no regular session still ahead today")
            return
        opens = taskdef.parse_time(regular["open_utc"], 0, "regular open")
        session = next((s for s in hours.get("sessions") or []
                        if taskdef.parse_time(s["open_utc"], 0, "open") <= opens
                        < taskdef.parse_time(s["close_utc"], 0, "close")), None)
        starts = taskdef.parse_time(session["open_utc"], 0, "open") if session else opens
        if starts >= opens:
            book.no_premarket("this contract has no session before its regular open")
            return
        for b in bars:
            try:
                b["epoch"] = taskdef.parse_time(b["time"], 0, "bar")
            except (ControlError, KeyError):
                b["epoch"] = None
        high, low = premarket_range(bars, starts, opens)
        book.seed_premarket(high, low, opens)
        for body in list(self.tasks.values()):
            if body["state"] == "armed" and iid in self.instruments(body):
                self.test(body, self.clock())

    # ── reports and state ────────────────────────────────────────────

    def report(self, body, what, text, **more):
        """Write a report and wake whoever waits for one. A report written
        while the trader's own call is being answered goes back in that
        answer and is born delivered: waking the trader for what it was just
        told would end every sleep at once."""
        told = self.answering is not None
        rid = self.store.report(body["id"], what, {"text": text, "quote": self.quote(body), **more},
                                delivered=told)
        if told:
            self.answering.append({"report": rid, "task": body["id"], "what": what, "text": text})
        else:
            with self.news:
                self.news.notify_all()
        return rid

    def alert(self, source, text, data=None):
        """Write another service's alert as a report and wake whoever waits.
        Called from an HTTP thread: it touches no task, only the store, which
        has its own lock, and the condition."""
        rid = self.store.report(None, "alert", {"source": source, "text": text, **({"data": data} if data else {})})
        with self.news:
            self.news.notify_all()
        return rid

    def save(self, body):
        self.store.task_save(body)

    def finish(self, body, state, what, text, **more):
        body["state"] = state
        body["waiting"] = None
        self.save(body)
        self.tasks.pop(body["id"], None)
        self.backlog.pop(body["id"], None)
        self.report(body, what, text + self.cut_note(body), **more)
        if state == "refused" and body.get("stood_down"):
            self.stand_up(body)
        self.subscribe()

    def name(self, body):
        shown = body.get("contract_shown") or {}
        return shown.get("local_symbol") or shown.get("symbol") or f"instrument {body.get('instrument_id')}"

    # ── broker calls ─────────────────────────────────────────────────

    def call(self, body, step, tool, args):
        """Send one broker call for a task; behind the one in flight, if any."""
        action = {"task": body["id"], "step": step, "tool": tool, "args": args}
        if body["id"] in self.flight:
            self.backlog.setdefault(body["id"], deque()).append(action)
        else:
            self.launch(action)

    def launch(self, action):
        self.flight[action["task"]] = action

        def go():
            try:
                result, error = client.call(action["tool"], action["args"], role=ROLE, url=self.url), None
            except BrokerError as exc:
                result, error = None, str(exc)
            except Exception as exc:
                result, error = None, f"{type(exc).__name__}: {exc}"
            self.inbox.put(("result", action, result, error))
        self.workers.submit(go)

    def on_result(self, action, result, error):
        self.flight.pop(action["task"], None)
        body = self.tasks.get(action["task"])
        if body is not None:
            getattr(self, f"after_{action['step'].rstrip('0123456789')}")(body, action, result, error)
        waiting = self.backlog.get(action["task"])
        if waiting and action["task"] not in self.flight and action["task"] in self.tasks:
            self.launch(waiting.popleft())
        if body is not None and body["id"] in self.tasks and body["state"] == "holding":
            self.hold(body, self.clock())

    def unanswered(self, error):
        """True when a call's error means the broker daemon gave no answer:
        the order may or may not be at the broker."""
        return error is not None and ("not reachable" in error or "did not finish within" in error
                                      or "stream ended" in error)

    def place(self, body, step, action, quantity, order_type, limit_price=None, stop_price=None,
              tif="DAY", outside_rth=False, linked=False):
        self.call(body, step, "place_order", {
            **({"oca_group": f"cp:{body['id']}"} if linked else {}),
            "contract": {"instrument_id": body["instrument_id"]}, "action": action, "quantity": quantity,
            "order_type": order_type, "limit_price": limit_price, "stop_price": stop_price, "tif": tif,
            "outside_rth": outside_rth, "order_ref": tag(body["id"], step), "reason": body["reason"]})

    # ── commands ─────────────────────────────────────────────────────

    def do_arm(self, body):
        """A task the service has checked and resolved."""
        now = self.clock()
        if body["kind"] in ("manage", "flatten"):
            self.supersede(body)
        self.store.task_insert(body)
        self.tasks[body["id"]] = body
        text = taskdef.describe(body)
        if body["kind"] == "manage":
            body["state"] = "holding"
            body["stop"] = body["exits"]["stop_loss"]
            self.save(body)
            self.report(body, "armed", f"task {body['id']}: {text}; position {body['position']:g}")
            self.subscribe()
            self.hold(body, now)
        else:
            self.save(body)
            self.report(body, "armed", f"task {body['id']} armed: {text}")
            self.subscribe()
            self.seed_premarket(body)
            self.test(body, now)
        return self.shown(body, now)

    def after_clear(self, body, action, result, error):
        """A closing order that outlived the flatten that sent it is cancelled
        before the exits it would sell beside go out; asked until it is."""
        if error is None and (result or {}).get("status") in ENDED:
            return self.cleared(body)
        if error is not None and not self.unanswered(error):
            # Refused, each broker in its own words, most often because it is
            # gone already: its open orders say.
            self.call(body, "gone", "open_orders", {"all_clients": False})

    def after_gone(self, body, action, result, error):
        if error is None and body.get("wait_for") and not any(
                str(o.get("perm_id")) == str(body["wait_for"][0]) and o.get("status") not in ENDED for o in result or []):
            self.cleared(body)

    def cleared(self, body):
        body["wait_for"].pop(0)
        body.update(clear_at=0, check_at=self.clock())      # what it sold first is in the account
        self.save(body)

    def close_on_its_way(self, iid):
        """Whether a closing order for a contract is being sent and has not
        been answered: its fills can arrive first, and what is held is not
        known until it is."""
        ids = {t["id"] for t in self.tasks.values() if t["instrument_id"] == iid}
        return any(a["step"] == "close" for tid in ids
                   for a in [*([self.flight[tid]] if tid in self.flight else []), *self.backlog.get(tid, ())])

    def do_sell(self, body):
        """The owner's Sell on the dashboard: a flatten of the whole position,
        sent as the trader's own so that its trade closes in every record. The
        trader is told apart: what a command reports goes back to who asked."""
        iid = body["instrument_id"]
        if self.close_on_its_way(iid) or any(t["instrument_id"] == iid and t["kind"] == "flatten"
                                             and t["state"] == "closing" for t in self.tasks.values()):
            raise ControlError(f"{self.name(body)} is already being sold")
        out = self.do_arm(body)
        out["alert"] = self.alert("dashboard", f"The owner pressed Sell for {self.name(body)} on the dashboard: task "
                                  f"{body['id']} is closing the whole position. Any task that held exits for it has "
                                  f"stood down. How the sale ends follows as reports of task {body['id']}.")
        return out

    def late_fills(self, body):
        """(step, fill) of what a task's own orders filled while it stood down,
        taken off the orphans."""
        known, late = {f["exec_id"] for f in body["fills"]}, []
        for fill in list(self.orphans):
            tagged = tag_of(fill.get("order_ref"))
            step = tagged[1] if tagged and tagged[0] == body["id"] else next(
                (s for s, o in body["orders"].items()
                 if o.get("perm_id") is not None and str(o["perm_id"]) == str(fill.get("perm_id"))), None)
            if step is None:
                continue
            self.orphans.remove(fill)
            if fill.get("exec_id") not in known:
                known.add(fill.get("exec_id"))
                late.append((step, fill))
        return late

    def stand_up(self, body):
        """A flatten that did not close the position gives it back to the tasks
        whose exits it took over, with what their own orders filled meanwhile.
        close_position cancels the stop before it sells: a close the broker
        then refused left the position with no stop and nothing holding it."""
        olds = [old for old in body.pop("stood_down") if old["id"] not in self.tasks]
        late = {old["id"]: self.late_fills(old) for old in olds}
        own = {old["id"]: old["position"] + sum(signed(f) for _, f in late[old["id"]]) for old in olds}
        side = 1 if (body["position"] or sum(own.values())) > 0 else -1
        # The account was read before some of those fills and after others: what
        # the tasks' own count differs from it by, as far as the fills explain
        # it, is what it had not seen yet.
        moves = [side * signed(f) for rows in late.values() for _, f in rows]
        unseen = side * (sum(own.values()) - body.get("account_read", body["position"]))
        unseen = max(sum(m for m in moves if m < 0), min(sum(m for m in moves if m > 0), unseen))
        left = abs(body["position"]) + unseen
        # A closing order still working would sell beside the stop.
        working = [o["perm_id"] for step, o in body["orders"].items() if step.startswith("close") and o.get("perm_id")
                   and o.get("status") not in ENDED]
        for old in olds:
            fills = late[old["id"]]
            take = max(0.0, side * own[old["id"]])
            if body["position"]:
                take = max(0.0, min(take, left))
            if take < 1e-9 and not fills:
                continue
            left -= take
            # Short of the late fills, which are taken in below and bring it to `take`.
            old.update(state="holding", waiting=None,
                       position=round(side * take - sum(signed(f) for _, f in fills), 8),
                       check_at=self.clock() + TAKEN_GRACE_SEC, stood_at=self.clock(), wait_for=list(working))
            for step in ("close", "stopclose"):
                old["orders"].pop(step, None)
            for o in old["orders"].values():
                if o.get("status") not in ENDED:
                    o["unseen"] = True      # what became of it is read before it is relied on
            # The close that failed cancelled them, not the broker: they are
            # placed again as if for the first time.
            for o in (old["orders"].get("stop") or {}, *((old["exits"] or {}).get("targets") or [])):
                for key in ("replaced", "missing_told", "checked", "ended_at"):
                    o.pop(key, None)
            for n, t in enumerate((old["exits"] or {}).get("targets") or [], 1):
                if t["state"] in ("due", "sending") and not (old["orders"].get(f"target{n}") or {}).get("perm_id"):
                    t.update(state="waiting", open=0.0)
            # Before it is among the tasks: no order is sized until all are in.
            for step, fill in fills:
                self.apply_fill(old, step, fill)
            self.tasks[old["id"]] = old
            self.save(old)
            if take >= 1e-9:            # else its own orders closed it, and it ends at the next look
                self.report(old, "restored", f"task {old['id']} holds its exits for {self.name(old)} again, for "
                            f"{old['position']:g}: task {body['id']} did not close the position")
        self.subscribe()
        self.reconcile()

    def left_stop(self, body):
        """The stop a cancelled or expired task left at the broker on this
        contract, as that task last knew it: words for a report, or ""."""
        for old in self.store.finished_on(body["instrument_id"], ("cancelled", "expired")):
            stop = (old.get("orders") or {}).get("stop") or {}
            if stop.get("perm_id") and stop.get("status") not in ENDED:
                return (f"task {old['id']} left its stop there, {stop.get('order_type')} {stop.get('stop_price')} for "
                        f"{float(stop.get('quantity') or 0):g}, perm_id {stop['perm_id']}")
        return ""

    def supersede(self, new):
        """A manage or a flatten takes over a contract: every task holding
        exits for it stops holding them. A manage adopts one resting stop of
        the same kind, to move it in place of placing a second."""
        for old in list(self.tasks.values()):
            if old["instrument_id"] != new["instrument_id"] or old["state"] not in ("holding", "closing"):
                continue
            left = self.left_working(old)
            stop = old["orders"].get("stop")
            if new["kind"] == "manage" and stop and stop["status"] not in ENDED and "stop" not in new["orders"] \
                    and new["exits"]["stop_loss"] is not None \
                    and (stop.get("order_type") == "STP LMT") == (new["exits"]["stop_limit_price"] is not None):
                new["orders"]["stop"] = dict(stop)
                new["unlinked"] = bool(old.get("unlinked"))
                left = [x for x in left if x.get("step") != "stop"]
            if new["kind"] == "manage" and self.targets_rest:
                self.hand_over_targets(old, new)
                left = [x for x in left if not x["step"].startswith("target")]
            if new["kind"] == "flatten":
                if old["kind"] == "flatten":        # its closing order goes with it
                    for step, o in old["orders"].items():
                        if step.startswith("close") and o.get("status") not in ENDED:
                            new["orders"][f"closed{len(new['orders'])}"] = dict(o)
                # A flatten taken over by another holds nothing itself: what it
                # stood down is what the new one gives back.
                new.setdefault("stood_down", []).extend(
                    old.get("stood_down") or [] if old["kind"] == "flatten" else [json.loads(json.dumps(old, default=str))])
            going = {}
            if (self.flight.get(old["id"]) or {}).get("step") == "cut":
                # Its entry is being cancelled: it is not left working.
                going = {"cancelling": [x for x in left if x["step"] == "entry"]}
                left = [x for x in left if x["step"] != "entry"]
            self.finish(old, "superseded", "superseded",
                        f"task {old['id']} superseded: its exits for {self.name(old)} are no longer held",
                        left_working=left, **going)

    def hand_over_targets(self, old, new):
        """A manage replaces the resting targets too: the one that closes the
        whole position is kept, to be moved in place; any other goes."""
        wanted = new["exits"]["targets"]
        for step, o in old["orders"].items():
            if not step.startswith("target") or o.get("status") in ENDED or not o.get("perm_id"):
                continue
            if o.get("linked_exit") and len(wanted) == 1 and "target1" not in new["orders"] \
                    and wanted[0]["quantity"] >= abs(new["position"]) - 1e-9 and "stop" in new["orders"]:
                new["orders"]["target1"] = dict(o)
                wanted[0].update(state="working", resting=True)
            else:
                self.workers.submit(self.quiet_call, "cancel_order", {"perm_id": o["perm_id"]})

    def left_working(self, body):
        return [{"step": step, "perm_id": o.get("perm_id"), "order_type": o.get("order_type"),
                 "quantity": o.get("quantity"), "stop_price": o.get("stop_price"),
                 "limit_price": o.get("limit_price")}
                for step, o in body["orders"].items() if o.get("status") not in ENDED]

    def do_cancel_task(self, payload):
        body = self.tasks.get(int(payload["task_id"]))
        if body is None:
            raise ControlError(f"no open task {payload['task_id']}")
        why = str(payload.get("reason") or "").strip()
        if body["id"] in self.flight:
            raise ControlError(f"task {body['id']} has an order on its way to the broker right now; "
                               f"cancel it again in a moment, when the broker has answered")
        entry = body["orders"].get("entry")
        left, cancelling = self.left_working(body), []
        if body["state"] in ("working", "holding") and entry and entry["status"] not in ENDED:
            # The unfilled entry is the task's own pending decision: it goes
            # with the task. Sent outside the task's queue: the task is gone.
            self.workers.submit(self.cancel_entry, body, entry.get("perm_id"))
            entry["status"] = "PendingCancel"
            # Listed as left working, an order on its way out taught the trader
            # to disbelieve the field that names a stop really left (WYY, task
            # 461, 2026-12-22).
            cancelling = [x for x in left if x["step"] == "entry"]
            left = [x for x in left if x["step"] != "entry"]
        self.finish(body, "cancelled", "cancelled",
                    f"task {body['id']} cancelled" + (f": {why}" if why else "")
                    + (f"; position {body['position']:g} is not closed" if body["position"] else ""),
                    left_working=left, cancelling=cancelling, position=body["position"])
        return {"task": body["id"], "state": "cancelled", "position": body["position"], "left_working": left,
                "cancelling": cancelling}

    def cancel_entry(self, body, perm_id):
        """On a worker: cancel a cancelled task's entry. The answer goes to the
        control thread, the only one that may write a task's report."""
        try:
            result, error = client.call("cancel_order", {"perm_id": perm_id}, role=ROLE, url=self.url), None
        except BrokerError as exc:
            result, error = None, str(exc)
        except Exception as exc:
            result, error = None, f"{type(exc).__name__}: {exc}"
        self.inbox.put(("entry_cancel", body, perm_id, result, error))

    def on_entry_cancel(self, body, perm_id, result, error):
        """The trader was told its entry was being cancelled: it is told when
        the broker's answer is anything but a cancelled order."""
        result = result or {}
        if error is None and result.get("status") in DEAD:
            return
        said = error or "; ".join([f"the order's status is {result.get('status')}, "
                                   f"{float(result.get('filled') or 0):g} filled", *(result.get("messages") or [])])
        self.report(body, "refused", f"task {body['id']}: the broker did not confirm the cancel of the entry for "
                    f"{self.name(body)}, perm_id {perm_id}: {said}. The task is over; nothing else was tried")

    def quiet_call(self, tool, args):
        try:
            client.call(tool, args, role=ROLE, url=self.url)
        except BrokerError as exc:
            log.warning("%s %s: %s", tool, args, exc)

    def do_tasks(self, payload):
        state = str(payload.get("state") or "open").lower()
        now = self.clock()
        if state == "open":
            return [self.shown(b, now) for b in sorted(self.tasks.values(), key=lambda b: b["id"])]
        rows = self.store.tasks(None if state == "all" else [state])
        return [self.shown(self.tasks.get(b["id"], b), now) for b in rows]

    def shown(self, body, now):
        out = {"task": body["id"], "kind": body["kind"], "state": body["state"], "text": taskdef.describe(body)}
        if body["state"] == "armed" and body["id"] in self.tasks:
            _, details = conditions.all_hold(conditions.parse_all(body["when"]), self.reader(body, now))
            out["conditions"] = details
            if body.get("not_before") and now < body["not_before"]:
                out["not_before"] = taskdef.et(body["not_before"])
        if body["state"] in ("working", "holding", "closing") or body["position"]:
            out["position"] = body["position"]
            out["stop"] = body["stop"]
            out["orders"] = {step: {k: o.get(k) for k in ("perm_id", "status", "quantity", "filled",
                                                           "stop_price", "limit_price")}
                             for step, o in body["orders"].items()}
            if body["exits"]:
                out["targets"] = [{k: t[k] for k in ("price", "quantity", "state")}
                                  for t in body["exits"]["targets"]]
        if body.get("waiting"):
            out["waiting"] = body["waiting"]
        if body.get("expires"):
            out["expires"] = taskdef.et(body["expires"])
        return out

    # ── armed: testing conditions ────────────────────────────────────

    def test(self, body, now):
        if body["state"] != "armed" or body["id"] not in self.tasks:
            return
        if body.get("expires") and now >= body["expires"]:
            self.finish(body, "expired", "expired", f"task {body['id']} expired without acting: "
                        f"{taskdef.describe(body)}")
            return
        if body.get("not_before") and now < body["not_before"]:
            body["waiting"] = f"not before {taskdef.et(body['not_before'])}"
            return
        verdict, details = conditions.all_hold(conditions.parse_all(body["when"]), self.reader(body, now))
        if verdict is None:
            unknown = [d for d in details if "is not known" in d]
            body["waiting"] = "cannot evaluate: " + "; ".join(unknown)
            since = body.setdefault("unknown_since", now)
            if now - since >= UNKNOWN_REPORT_SEC and body.get("unknown_told") != unknown:
                body["unknown_told"] = unknown
                self.report(body, "cannot_evaluate", f"task {body['id']} cannot test its conditions: "
                            + "; ".join(unknown), conditions=details)
            return
        if body.pop("unknown_since", None) is not None and body.pop("unknown_told", None) is not None:
            self.report(body, "readable", f"task {body['id']} can test its conditions again", conditions=details)
        if verdict is False:
            body["waiting"] = "; ".join(details)
            return
        self.fire(body, now, details)

    def fire(self, body, now, details):
        if body["kind"] == "watch":
            self.finish(body, "done", "fired", f"task {body['id']} fired: {'; '.join(details)}", conditions=details)
        elif body["kind"] == "enter":
            body["state"] = "firing"
            body["waiting"] = "the order is on its way to the broker"
            self.save(body)
            o = body["order"]
            self.report(body, "fired", f"task {body['id']} fired: {'; '.join(details) or 'at once'}",
                        conditions=details)
            self.place(body, "entry", o["action"], o["quantity"], o["order_type"], o["limit_price"],
                       o["stop_price"], o["tif"], o["outside_rth"])
        elif body["kind"] == "flatten":
            body["state"] = "closing"
            body["waiting"] = "reading the position"
            self.save(body)
            self.report(body, "fired", f"task {body['id']} fired: {'; '.join(details) or 'now'}",
                        conditions=details)
            self.call(body, "positions", "positions", {})

    # ── answers to broker calls ──────────────────────────────────────

    def lookup(self, body, step):
        """A call got no answer: find out what is at the broker by the
        order's tag before anything is concluded."""
        self.call(body, "lookup", "open_orders", {"all_clients": False})
        body["lookup"] = step

    def after_lookup(self, body, action, result, error):
        step = body.pop("lookup", "entry")
        found = next((o for o in result or [] if o.get("order_ref") == tag(body["id"], step)), None)
        if found is not None:
            getattr(self, f"after_{step.rstrip('0123456789')}")(
                body, {"step": step, "task": body["id"]}, found, None)
        else:
            getattr(self, f"after_{step.rstrip('0123456789')}")(
                body, {"step": step, "task": body["id"]}, None,
                f"the broker daemon gave no answer and no order tagged {tag(body['id'], step)} is working "
                f"at the broker ({error or 'looked up'}); it was not sent again")

    def after_entry(self, body, action, result, error):
        if self.unanswered(error):
            return self.lookup(body, "entry")
        if error is not None:
            return self.finish(body, "refused", "refused", f"task {body['id']}: the broker refused the entry: "
                               f"{error}. Nothing else was tried")
        body["orders"]["entry"] = order_row(result)
        if body["state"] == "firing":
            body["state"] = "working"
            body["waiting"] = "the entry order is at the broker, not filled"
        self.save(body)
        self.report(body, "placed", f"task {body['id']}: entry placed, perm_id {result.get('perm_id')}, "
                    f"status {result.get('status')}", order=result)
        self.adopt_orphans(body)
        if body["id"] in self.tasks:
            self.settle_entry(body)

    def after_stop(self, body, action, result, error):
        if self.unanswered(error):
            return self.lookup(body, "stop")
        if unconfirmed(error):
            # Every client's orders, though the stop is ours: only that list is
            # asked of IBKR. The other is the daemon's own copy, which holds the
            # new price from the moment it is sent.
            body["unconfirmed"] = {"args": action["args"], "error": error}
            return self.call(body, "moved", "open_orders", {"all_clients": True})
        held = body["orders"].get("stop") or {}
        if error is not None and not_yet(error):
            working = action.get("tool") == "modify_order" and held.get("perm_id") and held.get("status") not in ENDED
            if not working:
                body["orders"].pop("stop", None)
            tries = body["wash_tries"] = body.get("wash_tries", 0) + 1
            body["stop_retry_at"] = self.clock() + (WASH_RETRY_SEC if tries < WASH_FAST_TRIES else WASH_SLOW_SEC)
            self.save(body)
            others = "insufficient qty available" in str(error).lower() and not self.stop_rest(body)
            left = self.left_stop(body) if others and tries in (1, WASH_TOLD_TRIES) else ""
            # One known to be in the way is told at once, and once.
            if tries == 1 and left or tries == WASH_TOLD_TRIES and not left:
                rest = self.stop_rest(body)
                covers = f"THE STOP COVERS {rest:g} OF THE {abs(body['position']):g} HELD" if rest else \
                    f"THE POSITION OF {body['position']:g} HAS NO STOP AT THE BROKER"
                if others:
                    covers = (f"THIS TASK HAS NO STOP OF ITS OWN for the position of {body['position']:g}: other orders at "
                              f"the broker hold the shares, and one can be a stop that protects them. "
                              + (f"{left[0].upper()}{left[1:]}: if it still works, it protects them at that price, and "
                                 f"this task's stop goes out once you cancel it" if left else "open_orders lists them"))
                self.report(body, "refused", f"task {body['id']}: the broker does not take the stop for {self.name(body)} "
                            f"as it should be now; an order of yours on it can be in the way: {error}. {covers}; it is "
                            f"sent again until it is taken{self.cut_note(body)}")
            return self.cut_entry(body, error)
        if error is not None and action.get("tool") == "modify_order" and held.get("perm_id") \
                and held.get("status") not in ENDED:
            # A change to a working stop was refused: the order is still at the
            # broker as it was, and still protects the position. Marking it
            # refused would tell the trader it has no stop and leave every later
            # move of it undone (LIDR, tasks 370-371, 2026-12-16: a move to a
            # sub-penny 1.155 refused, then 371's valid 1.16 never sent, and the
            # trader placed a second stop beside the first).
            args = action.get("args") or {}
            held["move_refused"] = {"stop_price": args.get("stop_price"), "quantity": args.get("quantity")}
            self.save(body)
            rest = float(held.get("quantity") or 0) - float(held.get("filled") or 0)
            return self.report(body, "refused", f"task {body['id']}: the broker refused moving the stop for "
                               f"{self.name(body)} to {args.get('stop_price')} for "
                               f"{float(args.get('quantity') or 0):g}: "
                               f"{error}. The stop at {held.get('stop_price')} for {rest:g} is still working at "
                               f"the broker (perm_id {held['perm_id']}); it is moved again when the stop price "
                               f"or the position changes")
        if error is not None and (action.get("args") or {}).get("oca_group") \
                and ("closes the whole position" in error or abs(body["position"]) < 1e-9):
            body["orders"].pop("stop", None)
            body["stop_retry_at"] = self.clock() + NO_POSITION_RETRY_SEC
            first, body["no_position_told"] = not body.get("no_position_told"), True
            self.save(body)
            if first:
                self.report(body, "refused", f"task {body['id']}: no stop was placed for {self.name(body)}: {error}. "
                            f"It is tried again every {NO_POSITION_RETRY_SEC:g} s while this task holds "
                            f"{body['position']:g}")
            return None
        if error is not None and (action.get("args") or {}).get("oca_group"):
            # Never without a stop for the sake of the link: a plain one
            # instead, and the targets are held here until the next session.
            body["unlinked"] = True
            body["orders"]["stop"] = {"status": "PendingSubmit", "replaced": bool(held.get("replaced"))}
            self.save(body)
            self.report(body, "refused", f"task {body['id']}: the broker refused a stop linked to the position for "
                        f"{self.name(body)}: {error}. Placing a plain stop at {body['stop']:g} instead")
            return self.place(body, "stop", "SELL" if body["position"] > 0 else "BUY", abs(body["position"]), "STP",
                              None, body["stop"], body["exits"].get("exit_tif") or "DAY",
                              bool(body["exits"].get("outside_rth")))
        if error is not None:
            body["orders"]["stop"] = {**held, "status": "Refused", "refused": True}
            self.save(body)
            return self.report(body, "refused", f"task {body['id']}: the broker refused the stop for "
                               f"{self.name(body)}: {error}. THE POSITION OF {body['position']:g} HAS NO STOP "
                               f"AT THE BROKER; nothing else was tried{self.cut_note(body)}")
        body.pop("wash_tries", None)
        body.pop("wash_since", None)
        first = not held.get("told")
        moved = action.get("tool") == "modify_order"
        body["orders"]["stop"] = order_row(result, moved_at=self.clock(), told=True,
                                           replaced=bool(held.get("replaced")),
                                           placed_at=held.get("placed_at", 0) if moved else self.clock())
        if (action.get("args") or {}).get("oca_group") or (moved and held.get("linked_exit")):
            body["orders"]["stop"]["linked_exit"] = True
        note = self.cut_note(body)
        self.save(body)
        if first:
            self.report(body, "placed", f"task {body['id']}: stop resting at the broker, "
                        f"{result.get('order_type')} {result.get('stop_price'):g} for "
                        f"{result.get('quantity'):g}, perm_id {result.get('perm_id')}{note}", order=result)
        else:
            rest = float(result.get("quantity") or 0) - float(result.get("filled") or 0)
            self.report(body, "stop_moved", f"task {body['id']}: stop now {result.get('stop_price'):g} for "
                        f"{rest:g}{note}", order=result)

    def after_moved(self, body, action, result, error):
        """What the broker holds of a stop whose change it did not confirm. Not
        the change: it was not refused either, so it stays due and is sent
        again, the same order at the same values."""
        sent = body.pop("unconfirmed")
        args, held = sent["args"], body["orders"].get("stop") or {}
        if held.get("status") in ENDED or str(held.get("perm_id")) != str(args["perm_id"]):
            return None                 # it ended meanwhile, and its own event said so
        found = next((o for o in result or [] if str(o.get("perm_id")) == str(args["perm_id"])), None)
        if found is not None and all(found.get(k) is not None and abs(float(found[k]) - args[k]) < 1e-9
                                     for k in ("quantity", "stop_price", "limit_price") if k in args):
            return self.after_stop(body, {"step": "stop", "tool": "modify_order", "args": args}, found, None)
        if found is not None:
            held.update({k: found[k] for k in ("status", "filled", "quantity", "stop_price", "limit_price")
                         if found.get(k) is not None})
        # A stop no longer listed has ended, and the event that says so can be a moment behind.
        body["stop_retry_at"] = self.clock() + WASH_RETRY_SEC
        first, held["unconfirmed_told"] = not held.get("unconfirmed_told"), True
        self.save(body)
        if not first:
            return None
        if found is not None:
            rest = float(held.get("quantity") or 0) - float(held.get("filled") or 0)
            holds = f"Asked for its open orders, it lists the stop at {held.get('stop_price')} for {rest:g}"
        else:
            holds = f"Where the stop is now is not known: {error or 'the broker does not list it among its open orders'}"
        return self.report(body, "stop_unconfirmed", f"task {body['id']}: the broker neither took nor refused moving the "
                           f"stop for {self.name(body)} to {args['stop_price']} for {args['quantity']:g}: "
                           f"{sent['error'].split(';')[0]}. {holds} (perm_id {held['perm_id']}). The move is sent again "
                           f"until the broker answers it")

    def cut_entry(self, body, error):
        """The broker takes no stop while this task's own entry is working, and
        has not for ENTRY_CUT_SEC: the rest of the entry is cancelled. The stop
        waits for the answer and is then sent for all that has filled. A cancel
        that fails is sent again at the stop's next refusal."""
        entry, now = body["orders"].get("entry") or {}, self.clock()
        if "wash trade" not in str(error).lower() or body["state"] != "holding" or not entry.get("perm_id") \
                or entry.get("status") in ENDED \
                or not 0 < self.filled_of(body, "entry") < float(entry.get("quantity") or 0) - 1e-9:
            return
        since = body.setdefault("wash_since", now)
        if now - since >= ENTRY_CUT_SEC:
            body["entry_cut"] = True
            self.call(body, "cut", "cancel_order", {"perm_id": entry["perm_id"]})
        self.save(body)

    def after_cut(self, body, action, result, error):
        if error is not None:
            log.warning("task %s: cancel of the entry's rest %s: %s", body["id"], action["args"], error)
        else:
            self.on_order({**(result or {}), "order_ref": tag(body["id"], "entry")})
        if (body["orders"].get("entry") or {}).get("status") in ENDED:
            body.pop("stop_retry_at", None)     # what the stop waited for is over
            self.save(body)

    def cut_note(self, body):
        """What the trader is told, once, of an entry whose rest was cancelled
        here: in the next report on its stop, when every share it bought is known."""
        if not body.get("entry_cut"):
            return ""
        entry, bought = body["orders"].get("entry") or {}, self.filled_of(body, "entry")
        if entry.get("status") not in DEAD or float(entry.get("filled") or 0) > bought + 1e-9:
            return ""
        body["entry_cut"] = False
        total = float(entry.get("quantity") or 0)
        return (f". The rest of the entry, {total - bought:g} of {total:g}, was cancelled: the broker refused the stop "
                f"while it was working. The position is {body['position']:g}")

    def after_target(self, body, action, result, error):
        n = int(action["step"][6:])
        target = body["exits"]["targets"][n - 1]
        if self.unanswered(error):
            return self.lookup(body, action["step"])
        if target.get("resting"):
            return self.after_resting_target(body, action, n, target, result, error)
        if error is not None and not_yet(error) and target.get("room_tries", 0) < TARGET_ROOM_TRIES:
            # The stop has given up the shares and the broker has not caught up:
            # the target stays due, and is sent again in a second.
            target["room_tries"] = target.get("room_tries", 0) + 1
            target["state"], target["retry_at"] = "due", self.clock() + WASH_RETRY_SEC
            self.save(body)
            return None
        if error is not None:
            target["state"] = "refused"
            target["open"] = 0.0            # its shares go back under the stop
            self.save(body)
            return self.report(body, "refused", f"task {body['id']}: the broker refused target {n} "
                               f"({target['quantity']:g} at {target['price']:g}): {error}. Nothing else was tried")
        target.pop("room_tries", None)
        if target["state"] == "sending":        # its fill can be here before this answer
            target["state"] = "working"
        body["orders"][action["step"]] = order_row(result)
        self.save(body)
        self.report(body, "placed", f"task {body['id']}: target {n} sent, {result.get('quantity'):g} at "
                    f"{target['price']:g}, perm_id {result.get('perm_id')}", order=result)
        self.adopt_orphans(body)

    def after_resting_target(self, body, action, n, target, result, error):
        step = action["step"]
        held = body["orders"].get(step) or {}
        moved = action.get("tool") == "modify_order"
        if error is not None and moved:
            args = action["args"]
            held["move_refused"] = {k: args.get(k) for k in ("quantity", "limit_price")}
            self.save(body)
            return self.report(body, "refused", f"task {body['id']}: the broker refused moving target {n} to "
                               f"{target['price']:g}: {error}. It still rests at {held.get('limit_price')}")
        if error is not None:
            return self.target_refused(body, n, target, error)
        if target["state"] == "sending":        # its fill can be here before this answer
            target["state"] = "working"
        body["orders"][step] = order_row(result, placed_at=held.get("placed_at", 0) if moved else self.clock())
        if (action.get("args") or {}).get("oca_group") or (moved and held.get("linked_exit")):
            body["orders"][step]["linked_exit"] = True
        self.save(body)
        self.report(body, "placed", f"task {body['id']}: target {n} {'now' if moved else 'resting at the broker,'} "
                    f"{result.get('quantity'):g} at {target['price']:g}, perm_id {result.get('perm_id')}", order=result)
        self.adopt_orphans(body)

    def target_refused(self, body, n, target, why):
        """A resting target the broker would not take is tried again: a
        market closed or halted now may take it later. Told once."""
        target["tries"] = target.get("tries", 0) + 1
        target["state"] = "waiting" if target["tries"] < TARGET_TRIES else "refused"
        target["retry_at"] = self.clock() + TARGET_RETRY_SEC
        self.save(body)
        if target["tries"] in (1, TARGET_TRIES):
            again = (f"It is tried again every {TARGET_RETRY_SEC / 60:g} minutes" if target["state"] == "waiting"
                     else "It is not tried again")
            self.report(body, "refused", f"task {body['id']}: the broker did not take target {n} "
                        f"({target['quantity']:g} at {target['price']:g}): {why}. {again}; the stop covers the "
                        f"whole position")

    def after_park(self, body, action, result, error):
        """The stop was cancelled to make room for targets that sell the
        whole position."""
        held = body["orders"].get("stop") or {}
        due = [(n, t) for n, t in enumerate(body["exits"]["targets"], 1) if t["state"] == "due"]
        if error is not None:
            held.pop("parked", None)
            for n, t in due:
                t["state"], t["open"] = "refused", 0.0
            self.save(body)
            names = ", ".join(str(n) for n, _ in due)
            return self.report(body, "refused", f"task {body['id']}: the stop could not be cancelled to make "
                               f"room for target {names}: {error}. The stop stays as it was and the target "
                               f"was not sent; nothing else was tried")
        for key in ("status", "filled", "quantity"):
            if (result or {}).get(key) is not None:
                held[key] = result[key]
        self.save(body)
        names = ", ".join(str(n) for n, _ in due)
        sizes = ", ".join("%g at %g" % (t["open"], t["price"]) for _, t in due)
        self.report(body, "stop_moved", f"task {body['id']}: stop stood down while target {names} sells the "
                    f"rest of the position ({sizes}); a stop beside it would sell more than is held. It is "
                    f"placed again for whatever the target leaves", order=result)

    def after_positions(self, body, action, result, error):
        """A flatten learns the position it closes, then prices the close."""
        if error is not None:
            return self.finish(body, "refused", "refused", f"task {body['id']}: the position could not be read "
                               f"({error}); nothing was closed")
        size = held_of(result, body["instrument_id"])
        if not size:
            return self.finish(body, "done", "done", f"task {body['id']}: no position in {self.name(body)} "
                               f"to close")
        body["position"] = body["account_read"] = size
        self.close_flatten(body, self.clock())

    def close_flatten(self, body, now):
        """A flatten task's close. One priced off the market waits for the
        first quote of a contract only just subscribed, up to PRICE_WAIT_SEC;
        it is not sent unpriced."""
        c = body["close"]
        if c.get("limit_pct") is not None and c["limit_offset"] is None:
            c["limit_offset"] = 0.0             # priced below, off the quote it waits for
        if c["limit_offset"] is not None and body.get("pricing") is None:
            body["pricing"] = now + PRICE_WAIT_SEC
        if c["limit_offset"] is not None and now < body["pricing"]:
            fact = "bid" if body["position"] > 0 else "ask"
            if body["instrument_id"] not in self.subscribed \
                    or self.book(body["instrument_id"]).read(fact)[0] is None:
                body["waiting"] = "waiting for a quote to price the close from"
                return
        if c.get("limit_pct") is not None:
            touch, _ = self.book(body["instrument_id"]).read("bid" if body["position"] > 0 else "ask")
            c["limit_offset"] = max(0.01, round((touch or 0) * c["limit_pct"] / 100, 2))
        self.close(body, now, c["quantity"], c["limit_offset"], c["tif"], c["outside_rth"])

    def reprice(self, body, now):
        """The owner's Sell priced off a quote the market has left: sent again
        at the present one. close_position cancels the first and sells what is
        left. Only that Sell: a flatten the trader wrote is not chased."""
        order, c = body["orders"].get("close") or {}, body["close"] or {}
        if c.get("limit_pct") is None or body["instrument_id"] not in self.subscribed or body["id"] in self.flight or not order.get("perm_id") \
                or order.get("status") in ENDED or now - order.get("placed_at", now) < REPRICE_SEC \
                or abs(body["position"]) < 1e-9:
            return
        side = 1 if body["position"] > 0 else -1
        touch, _ = self.book(body["instrument_id"]).read("bid" if side > 0 else "ask")
        if touch is None or order.get("limit_price") is None or (touch - float(order["limit_price"])) * side >= 0:
            return
        body["orders"][f"closed{len(body['orders'])}"] = body["orders"].pop("close")
        self.close_flatten(body, now)

    def after_close(self, body, action, result, error):
        if error is not None:
            if body["kind"] == "flatten":
                return self.finish(body, "refused", "refused", f"task {body['id']}: the broker refused the "
                                   f"close: {error}. Nothing else was tried")
            body["state"] = "holding"
            self.save(body)
            return self.report(body, "refused", f"task {body['id']}: the broker refused the close: {error}. "
                               f"The position of {body['position']:g} is still open; nothing else was tried")
        order = (result or {}).get("close_order") or {}
        body["orders"]["close"] = order_row(order, placed_at=self.clock())
        for step, o in body["orders"].items():
            # close_position cancels the trader's own orders on the contract first.
            if step != "close" and o.get("status") not in ENDED:
                o["status"] = "Cancelled"
        body["waiting"] = "the closing order is at the broker"
        self.save(body)
        self.report(body, "placed", f"task {body['id']}: closing order sent for {self.name(body)}, "
                    f"perm_id {order.get('perm_id')}, status {order.get('status')}", order=result)
        # Its fills may be here already (the stream is faster than the call):
        # taking them in can finish the task, so nothing follows but a check.
        self.adopt_orphans(body)
        if body["id"] in self.tasks:
            self.settle_close(body)

    def after_cancel(self, body, action, result, error):
        if error is not None:
            log.warning("task %s: cancel %s: %s", body["id"], action["args"], error)

    # ── stream events ────────────────────────────────────────────────

    def on_event(self, event):
        kind = event.get("kind")
        if kind == "tick":
            iid = event.get("instrument_id")
            self.book(iid).on_tick(event)
            now = self.clock()
            for body in list(self.tasks.values()):
                if iid not in self.instruments(body):
                    continue
                if body["state"] == "armed":
                    self.test(body, now)
                elif body["state"] == "holding" and iid == body["instrument_id"]:
                    self.hold(body, now)
                elif body["state"] == "closing" and body.get("pricing") and "close" not in body["orders"] \
                        and body["id"] not in self.flight:
                    self.close_flatten(body, now)
        elif kind == "tick_error":
            self.book(event.get("instrument_id")).lose(event.get("error") or "the broker reported an error")
        elif kind == "fill":
            self.on_fill(event)
        elif kind == "order_status":
            self.on_order(event.get("order") or {})
        elif kind == "connection" and event.get("state") == "down" and event.get("role") in (ROLE, "all"):
            for book in self.books.values():
                book.lose("the broker's connection is down")

    def owner(self, order_ref, perm_id):
        """(task body, step) of an order by its tag, else by its perm id."""
        tagged = tag_of(order_ref)
        if tagged and tagged[0] in self.tasks:
            return self.tasks[tagged[0]], tagged[1]
        if perm_id is not None:
            for body in self.tasks.values():
                for step, o in body["orders"].items():
                    if o.get("perm_id") is not None and str(o["perm_id"]) == str(perm_id):
                        return body, step
        return None, None

    def on_fill(self, fill):
        body, step = self.owner(fill.get("order_ref"), fill.get("perm_id"))
        if body is None:
            self.orphans.append(fill)
            iid = (fill.get("contract") or {}).get("instrument_id")
            for other in list(self.tasks.values()) if tag_of(fill.get("order_ref")) is None else ():
                if other["state"] == "holding" and other["instrument_id"] == iid:
                    self.outside_fill(other, fill)
            return
        self.apply_fill(body, step, fill)

    def outside_fill(self, body, fill):
        """A fill on a held contract that is not known to be a task's. Nothing
        is worked out from it: it can be of shares this task never held, or of
        a close of this plane's whose answer is still to come. The account is
        read instead (look)."""
        body["check_at"] = min(body.get("check_at") or 1e18, self.clock() + TAKEN_GRACE_SEC)
        told = body.setdefault("outside_told", [])
        first = str(fill.get("perm_id")) not in told and not self.close_on_its_way(body["instrument_id"])
        if first:
            told.append(str(fill.get("perm_id")))
        self.save(body)
        if first:
            self.report(body, "foreign_fill", f"task {body['id']}: a fill on {self.name(body)} did not come from this "
                        f"task ({fill.get('side')} {fill.get('shares')} at {fill.get('price')}). The account is read: "
                        f"if less is held than the {body['position']:g} this task holds exits for, they follow it down")

    def apply_fill(self, body, step, fill):
        for recorded in body["fills"]:
            if recorded["exec_id"] != fill.get("exec_id"):
                continue
            if recorded["step"] == "close" and recorded.get("perm_id") is None and fill.get("perm_id"):
                recorded["perm_id"] = fill["perm_id"]
                self.save(body)
                if body["state"] == "closing":
                    self.settle_close(body)
            return
        amount = signed(fill)
        body["fills"].append({"exec_id": fill.get("exec_id"), "step": step, "shares": amount,
                              "price": fill.get("price"), "time": fill.get("time"),
                              "perm_id": fill.get("perm_id")})
        body["position"] = round(body["position"] + amount, 8)
        price = float(fill.get("price") or 0)
        if step == "entry" and body["state"] in ("firing", "working"):
            body["state"] = "holding"
            body["waiting"] = None
            x = body["exits"] or {}
            if x.get("stop_loss") is not None:
                body["stop"] = x["stop_loss"]
        if step.startswith("target"):
            target = body["exits"]["targets"][int(step[6:]) - 1]
            target["filled"] = round(target.get("filled", 0.0) + abs(amount), 8)
            target["open"] = max(0.0, round(self.open_of(target) - abs(amount), 8))
            if target["filled"] >= target["quantity"] - 1e-9:
                target["state"] = "done"
        self.save(body)
        self.report(body, "filled", f"task {body['id']} {step}: {'bought' if amount > 0 else 'sold'} "
                    f"{abs(amount):g} {self.name(body)} at {price:g}; position {body['position']:g}",
                    fill={k: fill.get(k) for k in ("exec_id", "side", "shares", "price", "time", "perm_id")})
        if body["state"] == "holding":
            self.hold(body, self.clock())
        elif body["state"] == "closing":
            self.settle_close(body)

    def adopt_orphans(self, body):
        """Fills that arrived before the broker call that placed their order
        had answered: the stream is faster than the call."""
        for fill in list(self.orphans):
            owner, step = self.owner(fill.get("order_ref"), fill.get("perm_id"))
            if owner is body:
                self.orphans.remove(fill)
                self.apply_fill(body, step, fill)

    def on_order(self, order):
        body, step = self.owner(order.get("order_ref"), order.get("perm_id"))
        if body is None:
            if order.get("status") in ENDED:
                for other in self.tasks.values():       # one that was closing a task's position, perhaps
                    if other["state"] == "holding" and other.get("covered") \
                            and other["instrument_id"] == (order.get("contract") or {}).get("instrument_id"):
                        other["check_at"] = self.clock()
            return
        held = body["orders"].get(step)
        if held is None:
            if step in ("entry", "stop") or step.startswith("target"):
                # The status came before the call that placed it answered.
                held = body["orders"][step] = order_row(order)
            else:
                return
        if held.get("status") in ENDED and order.get("status") not in ENDED:
            return                  # a late echo of an order already ended
        # An earlier order under the same tag (a target sent again, a stop
        # placed again after it stood down for a target) is not this one.
        perm = order.get("perm_id")
        if perm is not None and (str(perm) != str(held["perm_id"]) if held.get("perm_id")
                                 else str(perm) == str(held.get("retired"))):
            return
        for key in ("status", "filled", "quantity", "stop_price", "limit_price", "perm_id", "order_type",
                    "ib_status", "linked_exit"):
            if order.get(key) is not None:
                held[key] = order[key]
        self.save(body)
        if step == "entry":
            self.settle_entry(body)
        elif body["state"] == "closing":
            self.settle_close(body)
        elif body["state"] == "holding":
            self.hold(body, self.clock())

    def settle_entry(self, body):
        """An entry order that ended with nothing filled ends its task."""
        entry = body["orders"].get("entry") or {}
        if body["state"] == "working" and entry.get("status") in DEAD and not entry.get("filled") \
                and not body["fills"]:
            self.finish(body, "done", "done", f"task {body['id']}: the entry order ended "
                        f"{entry.get('status')} with nothing filled")

    def filled_of(self, body, step):
        return sum(abs(f["shares"]) for f in body["fills"] if f["step"] == step)

    def settle_close(self, body):
        """Settle an ended close, including a full execution before its status update."""
        order = body["orders"].get("close") or {}
        status = order.get("status")
        perm_id = order.get("perm_id")
        quantity = float(order.get("quantity") or 0)
        executed = sum(abs(f["shares"]) for f in body["fills"]
                       if f["step"] == "close" and str(f.get("perm_id")) == str(perm_id)) if perm_id else 0
        if status not in ENDED:
            if not quantity or executed + 1e-9 < quantity:
                return
            order.update(status="Filled", filled=executed)
        elif status == "Filled" and self.filled_of(body, "close") + 1e-9 < float(order.get("filled") or 0):
            return
        if order.get("status") in DEAD and abs(body["position"]) > 1e-9 and body.get("stood_down"):
            return self.finish(body, "refused", "refused", f"task {body['id']}: the closing order ended "
                               f"{order.get('status')}; the position of {body['position']:g} is still open and nothing "
                               f"else was tried")
        if order.get("status") in DEAD and abs(body["position"]) > 1e-9 and body["kind"] != "flatten":
            body["state"] = "holding"
            self.save(body)
            self.report(body, "refused", f"task {body['id']}: the closing order ended {order.get('status')}; "
                        f"the position of {body['position']:g} is still open and nothing else was tried")
            return
        self.finish(body, "done", "done", self.summary(body), fills=body["fills"], position=body["position"])

    def summary(self, body):
        bought = [(abs(f["shares"]), f["price"]) for f in body["fills"] if f["shares"] > 0]
        sold = [(abs(f["shares"]), f["price"]) for f in body["fills"] if f["shares"] < 0]

        def avg(rows):
            total = sum(q for q, _ in rows)
            return f"{total:g} at {sum(q * p for q, p in rows) / total:.6g}" if total else "none"
        return (f"task {body['id']} done: {self.name(body)} bought {avg(bought)}, sold {avg(sold)}; "
                f"position {body['position']:g}")

    # ── holding: the exits ───────────────────────────────────────────

    def hold(self, body, now):
        """Keep a held position's exits as the trader wrote them. Runs at
        every fill, order status, tick of the contract, call answered and
        second: each run does at most one thing and the next run finds what
        is still to do."""
        if body["state"] != "holding" or body["id"] not in self.tasks:
            return
        x = body["exits"] or {}
        size = abs(body["position"])
        entry = body["orders"].get("entry")
        if size < 1e-9:
            if entry and entry.get("status") not in ENDED:
                return                      # flat for now; the entry may still fill
            if not body["fills"] and body["kind"] == "manage":
                return
            return self.flat(body)
        side = 1 if body["position"] > 0 else -1
        if body.get("wait_for"):
            if body["id"] not in self.flight and now >= body.get("clear_at", 0):
                body["clear_at"] = now + 2 * TAKEN_GRACE_SEC
                self.call(body, "clear", "cancel_order", {"perm_id": body["wait_for"][0]})
            return
        if x.get("flatten_at") and now >= x["flatten_at"]:
            due = x["flatten_at"]
            x["flatten_at"] = None          # sent once
            self.report(body, "fired", f"task {body['id']}: flatten time {taskdef.et(due)} reached")
            return self.close(body, now, None, x.get("flatten_offset"), x.get("exit_tif") or "DAY",
                              bool(x.get("outside_rth")))
        if body["kind"] == "manage" and body.get("expires") and now >= body["expires"]:
            return self.finish(body, "expired", "expired", f"task {body['id']} expired: its targets, trail and "
                               f"flatten time are no longer held; what rests at the broker stays",
                               left_working=self.left_working(body), position=body["position"])
        self.trail(body, x, side)
        self.protect(body, x, side)
        self.through(body, side, now)
        if body["id"] in self.flight or self.look(body, now):
            return
        if self.stop_overdue(body, x, side, size, now):
            return
        if self.stop_due(body, x, side, size, now):
            return
        if self.linkable(body, x):
            self.rest_targets(body, x, size, now)
        else:
            self.targets_due(body, x, side, size, now)

    def linkable(self, body, x):
        """Whether this task's stop and targets rest at the broker linked. A
        stop-limit is no exit the broker links."""
        return self.targets_rest and x.get("stop_limit_price") is None and not body.get("unlinked")

    @staticmethod
    def expired(held, now):
        """The broker ended the order with its session, and nobody took it
        away."""
        return held.get("ib_status") == "EXPIRED" and now - held.get("placed_at", 0) >= EXPIRY_MIN_SEC

    @staticmethod
    def settling(held, now):
        """A linked exit was cancelled a moment ago: the fill of the other
        may still be on its way."""
        if not held.get("linked_exit") or held.get("ib_status") == "EXPIRED" or held.get("status") == "Inactive":
            return False
        return now - held.setdefault("ended_at", now) < LINK_GRACE_SEC

    def taken_away(self, body, held, now):
        """The stop was cancelled and not by this plane: True until the account
        has been read (look). A linked exit has its own wait (settling), and
        one that expired or was refused was not taken by anyone."""
        if held.get("checked") or held.get("linked_exit") or held.get("parked") or held.get("status") == "Inactive" \
                or self.expired(held, now):
            return False
        due = held.setdefault("ended_at", now) + TAKEN_GRACE_SEC
        if body.get("check_at") is None:
            body["check_at"] = max(now, due)
        return True

    def look(self, body, now):
        """Read what the account holds of a task's contract and what is
        selling it, when something says it may not be what the task thinks.
        True when a call was sent."""
        if body.get("check_at") is None or now < body["check_at"]:
            return False
        if self.close_on_its_way(body["instrument_id"]):
            body["check_at"] = now + TAKEN_GRACE_SEC
            return False
        body["check_at"] = None
        # The orders first: a sale that ends between the two reads is then in
        # the position, and not taken for one that never was.
        self.call(body, "others", "open_orders", {"all_clients": True})
        return True

    def after_others(self, body, action, result, error):
        if error is not None:
            return self.looked(body)        # a broker that does not answer is no reason to leave a stop off
        body["closing_orders"] = [
            {k: o.get(k) for k in ("action", "order_type", "limit_price", "quantity", "filled", "perm_id")}
            for o in result or [] if (o.get("contract") or {}).get("instrument_id") == body["instrument_id"]
            and o.get("action") == ("SELL" if body["position"] > 0 else "BUY") and o.get("status") not in ENDED
            and tag_of(o.get("order_ref")) is None]
        self.call(body, "account", "positions", {})

    def looked(self, body, covered=0.0):
        body["covered"] = covered
        body.pop("seen_less", None)
        stop = body["orders"].get("stop") or {}
        if stop.get("status") in DEAD:
            stop["checked"] = True
        self.save(body)

    def after_account(self, body, action, result, error):
        orders = body.pop("closing_orders", None) or []
        if body["state"] != "holding" or abs(body["position"]) < 1e-9:
            return None
        if error is not None:
            return self.looked(body)
        size = held_of(result, body["instrument_id"])
        now, side = self.clock(), 1 if body["position"] > 0 else -1
        stop = body["orders"].get("stop") or {}
        resting = bool(stop.get("perm_id")) and stop.get("status") not in ENDED
        # Other tasks' shares of the same contract are theirs.
        others = sum(abs(t["position"]) for t in self.tasks.values() if t is not body
                     and t["instrument_id"] == body["instrument_id"] and t["state"] in ("holding", "closing"))
        room = round(max(0.0, size * side - others), 8)
        if room < abs(body["position"]) - 1e-9:
            # While an exit of this task can fill, the account can be ahead of
            # its fills: less is believed when it stays the same. None at all
            # is always read again, and for longer while a stop would go with it.
            seen, key = body.get("seen_less") or {}, [room, len(body["fills"])]
            if seen.get("key") != key:
                seen = body["seen_less"] = {"key": key, "at": now}
            wait = FLAT_SURE_SEC if resting and not room else TAKEN_GRACE_SEC if resting or not room else 0.0
            if now - seen["at"] < wait:
                body["check_at"] = now + TAKEN_GRACE_SEC
                return None
            body["position"] = room * side
            if not room:
                self.report(body, "foreign_fill", f"task {body['id']}: the account holds no {self.name(body)} for this "
                            f"task any more: it was closed elsewhere")
                return self.flat(body)
            self.report(body, "foreign_fill", f"task {body['id']}: the account holds {body['position']:g} "
                        f"{self.name(body)} for this task now; its exits are for that many")
        covered, order = 0.0, None
        for o in orders:
            # Beside a stop never told to make room, an order is the business
            # of whoever sent it; one the stop was placed smaller for still
            # has its shares.
            if (not resting or body.get("covered")) and self.sells_now(body, o, side):
                covered += float(o.get("quantity") or 0) - float(o.get("filled") or 0)
                order = o
        if order is None:
            body["covered_since"] = None
        else:
            if body.get("covered_since") is None:
                body["covered_since"] = now
            body["check_at"] = now + (TAKEN_GRACE_SEC if now - body["covered_since"] < LOOK_OFTEN_SEC else LOOK_SLOW_SEC)
            if order.get("perm_id") != body.get("closing_told"):
                body["closing_told"] = order.get("perm_id")
                self.report(body, "foreign_order", f"task {body['id']}: the stop for {self.name(body)} was cancelled "
                            f"and another order is closing {covered:g} ({order.get('action')} {order.get('order_type')}, "
                            f"perm_id {order.get('perm_id')}). A stop beside it would sell more than is held: those "
                            f"shares get one again if that order ends with them unsold")
        return self.looked(body, min(covered, abs(body["position"])))

    def sells_now(self, body, order, side):
        """Whether an order is closing the position now: at market, or at a
        limit the market is at. One resting away from it, or a stop, is not."""
        if order.get("order_type") == "MKT":
            return True
        if order.get("order_type") != "LMT" or order.get("limit_price") is None:
            return False
        touch, _ = self.book(body["instrument_id"]).read("bid" if side > 0 else "ask")
        return touch is not None and (touch - float(order["limit_price"])) * side >= -1e-9

    def rest_targets(self, body, x, size, now):
        """Keep each target resting at the broker beside the stop, for the
        contracts it is to sell. One target for the whole position is linked
        to the stop there: either filling cancels the other, with this plane
        up or down. Several are plain limits that together sell no more than
        is held; the stop shrinks by itself as they fill, and when it fills
        the plane cancels them. True when a call was sent."""
        stop = body["orders"].get("stop") or {}
        ready = body["stop"] is None or (stop.get("linked_exit") and stop.get("perm_id")
                                         and stop.get("status") not in ENDED)
        if any(o.get("status") not in ENDED for s, o in body["orders"].items() if s in ("close", "stopclose")):
            return False
        targets = x.get("targets") or []
        entry = body["orders"].get("entry") or {}
        coming = float(entry.get("quantity") or 0) if entry and entry.get("status") not in ENDED else 0.0
        whole = len(targets) == 1 and targets[0]["quantity"] >= max(size, coming) - 1e-9
        action, taken = "SELL" if body["position"] > 0 else "BUY", 0.0
        for n, target in enumerate(targets, 1):
            step = f"target{n}"
            held = body["orders"].get(step) or {}
            if target["state"] == "sending":    # the plane stopped before the answer was kept
                target["state"] = "working" if held.get("perm_id") else "waiting"
            if target["state"] not in ("waiting", "working"):
                continue
            want = round(min(target["quantity"] - target.get("filled", 0.0), size - taken), 8)
            taken += max(want, 0.0)
            if target["state"] == "working":
                arrived = sum(abs(f["shares"]) for f in body["fills"]
                              if f.get("perm_id") is not None and str(f["perm_id"]) == str(held.get("perm_id")))
                if float(held.get("filled") or 0) > arrived + 1e-9 or held.get("status") == "Filled":
                    continue                    # its fills are still arriving
                if held.get("status") in DEAD:
                    if not self.settling(held, now):
                        self.target_ended(body, n, target, held, now)
                    continue
                if want <= 1e-9 or not held.get("perm_id"):
                    continue
                args = {"quantity": round(arrived + want, 8), "limit_price": target["price"]}
                if (abs(float(held.get("quantity") or 0) - args["quantity"]) < 1e-9
                        and abs(float(held.get("limit_price") or 0) - target["price"]) < 1e-9) \
                        or held.get("move_refused") == args:
                    continue
                self.call(body, step, "modify_order", {"perm_id": held["perm_id"], **args})
                return True
            if want <= 1e-9 or not ready or now < target.get("retry_at", 0):
                continue
            target.update(state="sending", resting=True, sent_at=now)
            body["orders"][step] = {"status": "PendingSubmit", "retired": held.get("perm_id")}
            self.save(body)
            self.place(body, step, action, want, "LMT", target["price"], None, x.get("exit_tif") or "DAY",
                       bool(x.get("outside_rth")), linked=whole)
            return True
        return False

    def target_ended(self, body, n, target, held, now):
        """A resting target ended with contracts unsold."""
        if held.get("status") == "Inactive":
            return self.target_refused(body, n, target, "it ended the order Inactive")
        again = self.expired(held, now) or not target.get("replaced")
        if not self.expired(held, now):
            target["replaced"] = True
        target["state"] = "waiting" if again else "refused"
        self.save(body)
        self.report(body, "target_ended", f"task {body['id']}: target {n} ended "
                    f"{held.get('ib_status') or held.get('status')} at the broker with the position still open; "
                    + ("placing it again" if again else "it was cancelled a second time and is not placed a third"))

    def through(self, body, side, now):
        """Note the moment the market goes through the stop: a trade at or
        beyond it, which is what triggers a stop at the broker, with the
        quote there too (the bid for a long, the ask for a short), so that a
        print from before the stop existed is not taken for one. Noted once
        for a stop price: a stop traded through stays triggered, as it would
        at the broker, and a stop that has moved is a new stop."""
        if body["stop"] is None:
            return
        seen = body.get("through")
        if seen is not None and abs(seen["stop"] - body["stop"]) > 1e-9:
            seen = body["through"] = None
        if seen is not None:
            return
        book = self.book(body["instrument_id"])
        last, _ = book.read("last")
        touch, _ = book.read("bid" if side > 0 else "ask")
        if last is None or touch is None:
            return                      # an unknown price is never a low price
        if (last - body["stop"]) * side > 0 or (touch - body["stop"]) * side > 0:
            return
        body["through"] = {"stop": body["stop"], "at": now, "last": last, "touch": touch}
        self.save(body)

    def stop_overdue(self, body, x, side, size, now):
        """The market went through the stop STOP_GRACE_SEC ago and the
        broker has not filled it. Outside regular hours a stop resting at
        the broker may never trigger, and nothing else here would notice: a
        position would fall through its stop with the trader asleep.

        A stop-limit written with outside_rth is sent from here: the limit
        order it becomes when triggered, at the trader's limit, for the
        position, through close_position so the resting stop is cancelled
        first and the two can never both fill. Any other stop is reported
        and nothing is sent: a plain stop becomes a market order, for which
        the trader gave no price, and a stop without outside_rth was written
        for regular hours. True when a call was sent."""
        held = body["orders"].get("stop") or {}
        if body.get("covered"):
            return False                # another order is closing it
        if held.get("parked"):
            # Stood down for a target, and placed again when the target ends:
            # the broker's grace runs from then, not from before it was there.
            body["through"] = None
            return False
        seen = body.get("through")
        if seen is None or seen.get("done") or now - seen["at"] < taskdef.STOP_GRACE_SEC:
            return False
        if self.filled_of(body, "stop") > 0 or float(held.get("filled") or 0) > 0 or held.get("status") == "Filled":
            return False                # the broker's stop is filling: it is the broker's to finish
        seen["done"] = True
        fact = "bid" if side > 0 else "ask"
        what = (f"{self.name(body)} traded at {seen['last']:g} with the {fact} at {seen['touch']:g}, through the "
                f"stop at {seen['stop']:g}, and {taskdef.STOP_GRACE_SEC:g} s later the broker has not filled "
                f"the stop")
        if not taskdef.sendable_stop(x):
            self.save(body)
            why = ("it is a plain stop, which becomes a market order: there is no limit price to send"
                   if x.get("stop_limit_price") is None
                   else "it was not written to work outside regular hours (outside_rth)")
            self.report(body, "stop_unfilled", f"task {body['id']}: {what}. Nothing was sent from here: {why}. "
                        f"THE POSITION OF {body['position']:g} IS STILL OPEN")
            return False
        limit = round(body["stop"] - (x["stop_loss"] - x["stop_limit_price"]), 10)
        body["stop_close"] = True
        self.report(body, "fired", f"task {body['id']}: {what}. Sending the stop's limit order from here: "
                    f"{'SELL' if side > 0 else 'BUY'} {size:g} at {limit:g}")
        self.close(body, now, None, None, x.get("exit_tif") or "DAY", True, limit=limit)
        return True

    def flatten_past_stop(self, body, now):
        """The stop's limit order was sent from here and has not closed the
        position by the trader's flatten time: the flatten is still owed.
        Its closing order takes the place of the stop's (close_position
        cancels the trader's working orders on the contract first)."""
        x = body["exits"] or {}
        if not x.get("flatten_at") or now < x["flatten_at"] or body["id"] in self.flight \
                or "close" not in body["orders"] or abs(body["position"]) < 1e-9:
            return
        due = x["flatten_at"]
        x["flatten_at"] = None              # sent once
        offset = x.get("flatten_offset")
        if offset is not None:
            fact = "bid" if body["position"] > 0 else "ask"
            touch, why = self.book(body["instrument_id"]).read(fact)
            if touch is None:
                self.save(body)
                return self.report(body, "refused", f"task {body['id']}: flatten time {taskdef.et(due)} reached "
                                   f"and the close was NOT sent: its limit is {offset:g} through the {fact} and "
                                   f"the {fact} is not known ({why}). The stop's limit order still rests at the "
                                   f"broker; the position of {body['position']:g} is still open")
        body["stop_close"] = False
        body["orders"]["stopclose"] = body["orders"].pop("close")
        self.report(body, "fired", f"task {body['id']}: flatten time {taskdef.et(due)} reached with the stop's "
                    f"limit order not filled")
        self.close(body, now, None, offset, x.get("exit_tif") or "DAY", bool(x.get("outside_rth")))

    def trail(self, body, x, side):
        """The trailing stop: the trader's offset from the best price the
        position could have been closed at since the fill, the bid for a
        long and the ask for a short. The quote and not the last trade: a
        bid is always a price an order can be placed at, and a print can be
        a fraction of a tick. With no readable quote it does not move."""
        if x.get("trail") is None:
            return
        touch, _ = self.book(body["instrument_id"]).read("bid" if side > 0 else "ask")
        if touch is None:
            return
        if x.get("trail_from") is not None and not body.get("trailing"):
            if (touch - x["trail_from"]) * side < 0:
                return
            body["trailing"] = True
        if body.get("high_water") is None or (touch - body["high_water"]) * side > 0:
            body["high_water"] = touch
        wanted = round(body["high_water"] - side * x["trail"], 10)
        if body["stop"] is None or (wanted - body["stop"]) * side > 0:
            body["stop"] = wanted          # never back

    def protect(self, body, x, side):
        """The trader's second stop price, taken once the quote has reached the
        price it wrote for that. Beside a trail the better of the two holds:
        one that starts far off leaves the first gain with no protection (NUAI
        and CRML, 2026-12-23, each up what it risked and closed at a loss)."""
        if x.get("protect_from") is None or body["stop"] is None or (x["protect_stop"] - body["stop"]) * side <= 0:
            return
        touch, _ = self.book(body["instrument_id"]).read("bid" if side > 0 else "ask")
        if touch is not None and (touch - x["protect_from"]) * side >= 0:
            body["stop"] = x["protect_stop"]
            self.save(body)         # kept before it is sent: a restart now must not go back to the first stop

    def stop_due(self, body, x, side, size, now):
        """Place, resize or move the resting stop so it is the trader's stop
        price for exactly the position its targets are not selling: its
        quantity not yet filled. Never more: a stop and a target that
        together sell more than is held are, to the broker, a short sale
        waiting to happen, and IBKR margins it as one and refuses the
        target (YAAS and PPCB, 2026-12-15). True when a call was sent."""
        if body["stop"] is None:
            return False
        if any(o.get("status") not in ENDED for step, o in body["orders"].items() if step in ("close", "stopclose")):
            return False                # a closing order of this task is working: no second exit beside it
        held = body["orders"].get("stop")
        wanted = round(size - self.committed(x) - body.get("covered", 0.0), 8)
        limit = None
        if x.get("stop_limit_price") is not None:
            limit = round(body["stop"] - (x["stop_loss"] - x["stop_limit_price"]), 10)
        action = "SELL" if side > 0 else "BUY"
        if held is None and now < body.get("stop_retry_at", 0):
            return False
        if held is not None and held.get("status") in DEAD:
            if self.settling(held, now):
                return False
            if self.taken_away(body, held, now):
                return True
        if held is None or (held.get("status") in ENDED and not held.get("refused")):
            if held is not None and held.get("status") == "Filled" \
                    and self.filled_of(body, "stop") + 1e-9 < float(held.get("filled") or 0):
                return False                # its fills are still arriving
            if wanted <= 1e-9:
                return False                # the targets out sell the whole position
            if held is not None and held.get("parked"):
                body["orders"]["stop"] = {"status": "PendingSubmit", "replaced": bool(held.get("replaced")),
                                          "retired": held.get("perm_id")}
            elif held is not None and held.get("status") in DEAD:
                if held.get("linked_exit") and held.get("status") == "Inactive":
                    body["unlinked"] = True     # refused after it was taken: a plain stop this time
                elif self.expired(held, now):
                    body["unlinked"] = False    # a new session: the link is tried again
                if held.get("replaced") and not self.expired(held, now):
                    if not held.get("missing_told"):
                        held["missing_told"] = True
                        self.report(body, "refused", f"task {body['id']}: the stop for {self.name(body)} was "
                                    f"cancelled at the broker a second time and was not placed a third. THE "
                                    f"POSITION OF {body['position']:g} HAS NO STOP AT THE BROKER")
                    return False
                self.report(body, "stop_replaced", f"task {body['id']}: the stop for {self.name(body)} ended "
                            f"{held.get('status')} at the broker with the position still open; placing it again")
                body["orders"]["stop"] = {"status": "PendingSubmit",
                                          "replaced": bool(held.get("replaced")) or not self.expired(held, now)}
            else:
                body["orders"]["stop"] = {"status": "PendingSubmit", "replaced": bool((held or {}).get("replaced"))}
            replaced = body["orders"]["stop"]["replaced"]
            self.place(body, "stop", action, wanted, "STP LMT" if limit is not None else "STP", limit, body["stop"],
                       x.get("exit_tif") or "DAY", bool(x.get("outside_rth")),
                       **({"linked": True} if self.linkable(body, x) else {}))
            body["orders"]["stop"]["replaced"] = replaced
            return True
        if held.get("refused") or held.get("parked") or held.get("status") in ("PendingSubmit",) \
                or not held.get("perm_id") or held.get("unseen"):
            return False                    # unseen: the close that failed may have cancelled it
        # An order's quantity at the broker is its total, the shares it has
        # already filled included: what still protects the position is the
        # rest. A stop that is filling already matches the position it leaves,
        # and a resize to the position alone would shrink it by its own fills
        # a second time and leave that many shares with no stop when it ends.
        sold = sum(abs(f["shares"]) for f in body["fills"]
                   if f.get("perm_id") is not None and str(f["perm_id"]) == str(held["perm_id"]))
        if float(held.get("filled") or 0) > sold + 1e-9:
            return False                    # the broker has filled more than has arrived: the position is behind
        if wanted <= 1e-9:
            # The targets out sell the whole position: the stop is cancelled,
            # marked first so its cancellation is known for this plane's own.
            held["parked"] = True
            self.save(body)
            self.call(body, "park", "cancel_order", {"perm_id": held["perm_id"]})
            return True
        same_size = abs(float(held.get("quantity") or 0) - sold - wanted) < 1e-9
        same_price = held.get("stop_price") is not None and abs(float(held["stop_price"]) - body["stop"]) < 1e-9
        if same_size and same_price:
            return False
        if (same_size or body.get("outside_told")) and now - held.get("moved_at", 0) < MOVE_MIN_SEC:
            return False                    # a price move waits its second; a resize only behind another program's fills
        args = {"perm_id": held["perm_id"], "quantity": round(sold + wanted, 8), "stop_price": body["stop"]}
        if held.get("move_refused") == {"stop_price": args["stop_price"], "quantity": args["quantity"]}:
            return False                    # the broker refused exactly this move: not sent again every second
        if now < body.get("stop_retry_at", 0):
            return False                    # it could not take the last change yet
        if limit is not None:
            args["limit_price"] = limit
        self.call(body, "stop", "modify_order", args)
        return True

    @staticmethod
    def open_of(target):
        """The shares a target has at the broker, or is about to send, not
        yet filled. A target from before this was kept counts its rest."""
        if target.get("resting") or target["state"] not in ("due", "sending", "working"):
            return 0.0                      # one resting beside a linked stop takes nothing from it
        return float(target.get("open", target["quantity"] - target.get("filled", 0.0)))

    def committed(self, x):
        """The shares the targets out are selling: the stop holds the rest."""
        return sum(self.open_of(t) for t in x.get("targets") or [])

    def stop_rest(self, body):
        """The shares the resting stop would still sell."""
        held = body["orders"].get("stop")
        if held is None or held.get("refused") or held.get("status") in ENDED or not held.get("perm_id"):
            return 0.0
        sold = sum(abs(f["shares"]) for f in body["fills"]
                   if f.get("perm_id") is not None and str(f["perm_id"]) == str(held["perm_id"]))
        return float(held.get("quantity") or 0) - sold

    def targets_due(self, body, x, side, size, now):
        """A target the market reaches is due: the stop first gives up its
        shares (stop_due), and only then is the target sent, so the broker
        never holds more exit quantity than the position. A target that
        has not filled TARGET_LIFE_SEC after it was sent is cancelled, and
        what it did not sell waits for the market to reach it again. True
        when a call was sent."""
        targets = x.get("targets") or []
        ended = False
        for n, target in enumerate(targets, 1):
            held = body["orders"].get(f"target{n}")
            if target["state"] != "working" or held is None or target.get("resting"):
                continue
            arrived = sum(abs(f["shares"]) for f in body["fills"]
                          if f.get("perm_id") is not None and str(f["perm_id"]) == str(held.get("perm_id")))
            if held.get("status") in DEAD and float(held.get("filled") or 0) <= arrived + 1e-9:
                unsold = self.open_of(target)
                target["open"] = 0.0
                ended = True
                if target.get("filled", 0.0) >= target["quantity"] - 1e-9:
                    target["state"] = "done"
                    self.save(body)
                    continue
                if held.get("status") == "Inactive":    # the broker's refusal, after it took the order
                    target["state"] = "refused"
                    self.save(body)
                    self.report(body, "refused", f"task {body['id']}: the broker ended target {n} Inactive with "
                                f"{unsold:g} unsold; those shares are under the stop again. Nothing else was tried")
                    continue
                target["state"] = "waiting"
                self.save(body)
                self.report(body, "target_ended", f"task {body['id']}: target {n} ended {held.get('status')} "
                            f"with {unsold:g} unsold; those shares are under the stop again and the target "
                            f"is sent again when the {'bid' if side > 0 else 'ask'} is back at "
                            f"{target['price']:g}")
                continue
            if held.get("status") not in ENDED and held.get("perm_id") and not held.get("cancel_sent") \
                    and now - target.get("sent_at", now) >= TARGET_LIFE_SEC:
                held["cancel_sent"] = True
                self.save(body)
                self.workers.submit(self.quiet_call, "cancel_order", {"perm_id": held["perm_id"]})
        if ended and self.stop_due(body, x, side, size, now):
            return True                 # what the target did not sell is under the stop again at once
        touch, _ = self.book(body["instrument_id"]).read("bid" if side > 0 else "ask")
        reached = False
        for n, target in enumerate(targets, 1):
            if target["state"] != "waiting" or touch is None or (touch - target["price"]) * side < 0:
                continue
            quantity = min(target["quantity"] - target.get("filled", 0.0), size - self.committed(x))
            if quantity <= 1e-9:
                continue
            target["state"], target["open"] = "due", round(quantity, 8)
            reached = True
            self.report(body, "fired", f"task {body['id']}: target {n} reached "
                        f"({'bid' if side > 0 else 'ask'} {touch:g} at {target['price']:g})")
        if reached:
            self.save(body)
            if self.stop_due(body, x, side, size, now):
                return True
        if self.stop_rest(body) > size - self.committed(x) + 1e-9:
            return False                # the stop has not given up the targets' shares yet
        for n, target in enumerate(targets, 1):
            if target["state"] != "due" or now < target.get("retry_at", 0):
                continue
            target["state"], target["sent_at"] = "sending", now
            self.save(body)
            self.place(body, f"target{n}", "SELL" if side > 0 else "BUY", target["open"], "LMT", target["price"],
                       None, x.get("exit_tif") or "DAY", bool(x.get("outside_rth")))
            return True
        return False

    def close(self, body, now, quantity, offset, tif, outside_rth, limit=None):
        """Send the closing order: at market, at a limit the trader's offset
        through the market, or at `limit`, a price the trader wrote (the
        limit of its stop). With no readable quote to price an offset from,
        nothing is sent: a market order was not what the trader wrote."""
        side = 1 if body["position"] > 0 else -1
        if limit is None and offset is not None:
            fact = "bid" if side > 0 else "ask"
            touch, why = self.book(body["instrument_id"]).read(fact) if body["instrument_id"] in self.subscribed \
                else (None, self.stream_why or "its quote is not subscribed")
            if touch is None:
                text = (f"task {body['id']}: the close of {self.name(body)} was NOT sent: its limit is "
                        f"{offset:g} through the {fact} and the {fact} is not known ({why}). The position of "
                        f"{body['position']:g} is still open")
                if body["kind"] == "flatten":
                    return self.finish(body, "refused", "refused", text)
                return self.report(body, "refused", text)
            limit = round(touch - side * offset, 10)
        body["state"] = "closing"
        body["waiting"] = "the closing order is on its way to the broker"
        self.save(body)
        self.call(body, "close", "close_position", {
            "contract": {"instrument_id": body["instrument_id"]},
            "quantity": abs(body["position"]) if quantity is None else min(quantity, abs(body["position"])),
            "order_type": "MKT" if limit is None else "LMT", "limit_price": limit, "tif": tif,
            "outside_rth": outside_rth, "reason": body["reason"]})

    def flat(self, body):
        """The position is closed: what the task still has working goes, and
        the task is done."""
        for step, o in body["orders"].items():
            if o.get("status") in ENDED or not o.get("perm_id"):
                continue
            if self.filled_of(body, step) + 1e-9 >= float(o.get("quantity") or 0) > 0:
                continue                    # filled in full: its status is only a moment behind its fills
            self.workers.submit(self.quiet_call, "cancel_order", {"perm_id": o["perm_id"]})
            o["status"] = "PendingCancel"
        self.finish(body, "done", "done", self.summary(body), fills=body["fills"], position=0.0)

    # ── once a second ────────────────────────────────────────────────

    def every_second(self, now):
        if now >= self.read_again and any(o.get("unseen") for b in self.tasks.values() for o in b["orders"].values()):
            self.read_again = now + 2.0         # until what became of a stop is known
            self.reconcile()
        for body in list(self.tasks.values()):
            if body["state"] == "armed":
                self.test(body, now)
            elif body["state"] == "holding":
                self.hold(body, now)
            elif body["state"] == "closing" and body.get("pricing") and "close" not in body["orders"] \
                    and body["id"] not in self.flight:
                self.close_flatten(body, now)
            elif body["state"] == "closing" and body.get("stop_close"):
                self.flatten_past_stop(body, now)
            elif body["state"] == "closing" and body["kind"] == "flatten":
                self.reprice(body, now)

    # ── reconnecting: read the account again ─────────────────────────

    def reconcile(self):
        """The stream replays nothing. After every (re)connect, and at
        start, the orders and fills of every task that has anything at the
        broker are read again and matched by tag."""
        if not any(b["state"] in ("firing", "working", "holding", "closing") for b in self.tasks.values()):
            self.reconciled = True
            return

        started = self.clock()

        def go():
            try:
                data = {"started": started, "open": client.call("open_orders", {"all_clients": False}, role=ROLE, url=self.url),
                        "completed": client.call("completed_orders", {"api_only": False, "limit": 500},
                                                 role=ROLE, url=self.url),
                        "fills": client.call("executions", {"mine_only": True}, role=ROLE, url=self.url)}
                self.inbox.put(("reconcile", data, None))
            except BrokerError as exc:
                self.inbox.put(("reconcile", None, str(exc)))
        self.workers.submit(go)

    def on_reconcile(self, data, error):
        if error is not None:
            log.warning("reconcile: %s", error)
            return
        open_by_tag = {o.get("order_ref"): o for o in data["open"] if tag_of(o.get("order_ref"))}
        ended_by_tag = {o.get("order_ref"): o for o in data["completed"] if tag_of(o.get("order_ref"))}
        # What was sent after the reads began can be missing from them.
        started = data.get("started", self.clock())
        by_perm = {str(o["perm_id"]): o for o in [*data["completed"], *data["open"]] if o.get("perm_id")}
        for fill in data["fills"]:
            body, step = self.owner(fill.get("order_ref"), fill.get("perm_id"))
            if body is not None:
                self.apply_fill(body, step, fill)
        for body in list(self.tasks.values()):
            if body["id"] not in self.tasks:
                continue
            for step in ["entry", "stop", *[f"target{n}" for n in range(1, len((body["exits"] or {}).get(
                    "targets") or []) + 1)]]:
                held = body["orders"].get(step) or {}
                unseen = held.pop("unseen", None) if body.get("stood_at", 0) <= started else None
                # By its own id first: every stop a task places has one tag, and
                # an earlier one ended is not this one.
                found = by_perm.get(str(held.get("perm_id"))) or open_by_tag.get(tag(body["id"], step)) \
                    or ended_by_tag.get(tag(body["id"], step))
                if unseen and held.get("status") not in ENDED \
                        and (found is None or str(found.get("perm_id")) != str(held.get("perm_id"))):
                    held["status"] = "Cancelled"
                elif found is not None:
                    self.on_order({**found, "order_ref": tag(body["id"], step)})
            if body["id"] not in self.tasks:
                continue
            closing = body["orders"].get("close") or {}
            if body["state"] == "closing" and closing.get("perm_id") and body["id"] not in self.flight \
                    and closing.get("placed_at", 0) <= started:
                # Ended while the plane was away: with no word of it, it did not fill.
                found = by_perm.get(str(closing["perm_id"])) or {"status": "Cancelled"}
                closing.update({k: found[k] for k in ("status", "filled") if found.get(k) is not None})
                self.settle_close(body)
                if body["id"] not in self.tasks:
                    continue
            if body["state"] == "firing" and body["id"] not in self.flight:
                if "entry" not in body["orders"]:
                    self.finish(body, "refused", "refused", f"task {body['id']}: the control plane stopped "
                                f"while its entry was being sent and the broker has no such order. It was "
                                f"not sent again")
                else:
                    body["state"] = "holding" if body["fills"] else "working"
                    self.save(body)
            elif body["state"] == "closing" and "close" not in body["orders"] and body["id"] not in self.flight:
                if body["kind"] == "flatten":
                    self.finish(body, "refused", "refused", f"task {body['id']}: the control plane stopped "
                                f"while its closing order was being sent. It was not sent again")
                else:
                    body["state"] = "holding"
                    self.save(body)
                    self.report(body, "refused", f"task {body['id']}: the control plane stopped while its "
                                f"closing order was being sent; the position of {body['position']:g} may "
                                f"still be open. It was not sent again")
        self.reconciled = True
        now = self.clock()
        for body in list(self.tasks.values()):
            if body["state"] == "holding":
                # What other programs sold meanwhile is in no answer above.
                body["check_at"] = now
                self.hold(body, now)
