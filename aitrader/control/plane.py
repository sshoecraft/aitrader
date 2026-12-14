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
trader's offset from the highest price since the fill; a stop's quantity is
the position.
"""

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
# A flatten priced off the market, on a contract only just subscribed, waits
# this long for its first quote before saying it could not be priced.
PRICE_WAIT_SEC = 15.0
PASS_SEC = 1.0
ORPHANS_MAX = 500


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


def order_row(d, **more):
    """What is kept of an order the broker answered with."""
    return {"perm_id": d.get("perm_id"), "order_id": d.get("order_id"), "status": d.get("status"),
            "quantity": d.get("quantity"), "filled": d.get("filled") or 0.0, "stop_price": d.get("stop_price"),
            "limit_price": d.get("limit_price"), "order_type": d.get("order_type"), **more}


class Plane(threading.Thread):

    def __init__(self, store, broker_url, clock=time.time):
        super().__init__(name="control-plane", daemon=True)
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

    def save(self, body):
        self.store.task_save(body)

    def finish(self, body, state, what, text, **more):
        body["state"] = state
        body["waiting"] = None
        self.save(body)
        self.tasks.pop(body["id"], None)
        self.backlog.pop(body["id"], None)
        self.report(body, what, text, **more)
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
              tif="DAY", outside_rth=False):
        self.call(body, step, "place_order", {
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
                left = [x for x in left if x.get("step") != "stop"]
            self.finish(old, "superseded", "superseded",
                        f"task {old['id']} superseded: its exits for {self.name(old)} are no longer held",
                        left_working=left)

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
        if body["state"] in ("working", "holding") and entry and entry["status"] not in ENDED:
            # The unfilled entry is the task's own pending decision: it goes
            # with the task. Sent outside the task's queue: the task is gone.
            perm = entry.get("perm_id")
            self.workers.submit(self.quiet_call, "cancel_order", {"perm_id": perm})
            entry["status"] = "PendingCancel"
        left = self.left_working(body)
        self.finish(body, "cancelled", "cancelled",
                    f"task {body['id']} cancelled" + (f": {why}" if why else "")
                    + (f"; position {body['position']:g} is not closed" if body["position"] else ""),
                    left_working=left, position=body["position"])
        return {"task": body["id"], "state": "cancelled", "position": body["position"], "left_working": left}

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
        held = body["orders"].get("stop") or {}
        if error is not None:
            body["orders"]["stop"] = {**held, "status": "Refused", "refused": True}
            self.save(body)
            return self.report(body, "refused", f"task {body['id']}: the broker refused the stop for "
                               f"{self.name(body)}: {error}. THE POSITION OF {body['position']:g} HAS NO STOP "
                               f"AT THE BROKER; nothing else was tried")
        first = not held.get("told")
        body["orders"]["stop"] = order_row(result, moved_at=self.clock(), told=True,
                                           replaced=bool(held.get("replaced")))
        self.save(body)
        if first:
            self.report(body, "placed", f"task {body['id']}: stop resting at the broker, "
                        f"{result.get('order_type')} {result.get('stop_price'):g} for "
                        f"{result.get('quantity'):g}, perm_id {result.get('perm_id')}", order=result)
        else:
            self.report(body, "stop_moved", f"task {body['id']}: stop now {result.get('stop_price'):g} for "
                        f"{result.get('quantity'):g}", order=result)

    def after_target(self, body, action, result, error):
        n = int(action["step"][6:])
        target = body["exits"]["targets"][n - 1]
        if self.unanswered(error):
            return self.lookup(body, action["step"])
        if error is not None:
            target["state"] = "refused"
            self.save(body)
            return self.report(body, "refused", f"task {body['id']}: the broker refused target {n} "
                               f"({target['quantity']:g} at {target['price']:g}): {error}. Nothing else was tried")
        if target["state"] == "sending":        # its fill can be here before this answer
            target["state"] = "working"
        body["orders"][action["step"]] = order_row(result)
        self.save(body)
        self.report(body, "placed", f"task {body['id']}: target {n} sent, {result.get('quantity'):g} at "
                    f"{target['price']:g}, perm_id {result.get('perm_id')}", order=result)
        self.adopt_orphans(body)

    def after_positions(self, body, action, result, error):
        """A flatten learns the position it closes, then prices the close."""
        if error is not None:
            return self.finish(body, "refused", "refused", f"task {body['id']}: the position could not be read "
                               f"({error}); nothing was closed")
        held = next((p for p in result or []
                     if (p.get("contract") or {}).get("instrument_id") == body["instrument_id"]), None)
        size = float((held or {}).get("position") or 0)
        if not size:
            return self.finish(body, "done", "done", f"task {body['id']}: no position in {self.name(body)} "
                               f"to close")
        body["position"] = size
        self.close_flatten(body, self.clock())

    def close_flatten(self, body, now):
        """A flatten task's close. One priced off the market waits for the
        first quote of a contract only just subscribed, up to PRICE_WAIT_SEC;
        it is not sent unpriced."""
        c = body["close"]
        if c["limit_offset"] is not None and body.get("pricing") is None:
            body["pricing"] = now + PRICE_WAIT_SEC
        if c["limit_offset"] is not None and now < body["pricing"]:
            fact = "bid" if body["position"] > 0 else "ask"
            if body["instrument_id"] not in self.subscribed \
                    or self.book(body["instrument_id"]).read(fact)[0] is None:
                body["waiting"] = "waiting for a quote to price the close from"
                return
        self.close(body, now, c["quantity"], c["limit_offset"], c["tif"], c["outside_rth"])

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
        body["orders"]["close"] = order_row(order)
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
            for other in self.tasks.values():
                if other["state"] == "holding" and other["instrument_id"] == iid \
                        and tag_of(fill.get("order_ref")) is None and not other.get("foreign_told"):
                    other["foreign_told"] = True
                    self.report(other, "foreign_fill", f"task {other['id']}: a fill on {self.name(other)} did "
                                f"not come from this task ({fill.get('side')} {fill.get('shares')} at "
                                f"{fill.get('price')}). The task still holds exits for {other['position']:g}; "
                                f"use manage or cancel_task if the position changed")
            return
        self.apply_fill(body, step, fill)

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
        for key in ("status", "filled", "quantity", "stop_price", "limit_price", "perm_id", "order_type"):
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
        self.through(body, side, now)
        if body["id"] in self.flight:
            return
        if self.stop_overdue(body, x, side, size, now):
            return
        if self.stop_due(body, x, side, size, now):
            return
        self.targets_due(body, x, side, size)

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
        seen = body.get("through")
        if seen is None or seen.get("done") or now - seen["at"] < taskdef.STOP_GRACE_SEC:
            return False
        held = body["orders"].get("stop") or {}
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

    def stop_due(self, body, x, side, size, now):
        """Place, resize or move the resting stop so it is the trader's stop
        price for exactly the position. True when a call was sent."""
        if body["stop"] is None:
            return False
        if any(o.get("status") not in ENDED for step, o in body["orders"].items() if step in ("close", "stopclose")):
            return False                # a closing order of this task is working: no second exit beside it
        held = body["orders"].get("stop")
        limit = None
        if x.get("stop_limit_price") is not None:
            limit = round(body["stop"] - (x["stop_loss"] - x["stop_limit_price"]), 10)
        action = "SELL" if side > 0 else "BUY"
        if held is None or (held.get("status") in ENDED and not held.get("refused")):
            if held is not None and held.get("status") == "Filled" \
                    and self.filled_of(body, "stop") + 1e-9 < float(held.get("filled") or 0):
                return False                # its fills are still arriving
            if held is not None and held.get("status") in DEAD:
                if held.get("replaced"):
                    if not held.get("missing_told"):
                        held["missing_told"] = True
                        self.report(body, "refused", f"task {body['id']}: the stop for {self.name(body)} was "
                                    f"cancelled at the broker a second time and was not placed a third. THE "
                                    f"POSITION OF {body['position']:g} HAS NO STOP AT THE BROKER")
                    return False
                self.report(body, "stop_replaced", f"task {body['id']}: the stop for {self.name(body)} ended "
                            f"{held.get('status')} at the broker with the position still open; placing it again")
                body["orders"]["stop"] = {"status": "PendingSubmit", "replaced": True}
            else:
                body["orders"]["stop"] = {"status": "PendingSubmit", "replaced": bool((held or {}).get("replaced"))}
            replaced = body["orders"]["stop"]["replaced"]
            self.place(body, "stop", action, size, "STP LMT" if limit is not None else "STP", limit, body["stop"],
                       x.get("exit_tif") or "DAY", bool(x.get("outside_rth")))
            body["orders"]["stop"]["replaced"] = replaced
            return True
        if held.get("refused") or held.get("status") in ("PendingSubmit",) or not held.get("perm_id"):
            return False
        same_size = abs(float(held.get("quantity") or 0) - size) < 1e-9
        same_price = held.get("stop_price") is not None and abs(float(held["stop_price"]) - body["stop"]) < 1e-9
        if same_size and same_price:
            return False
        if same_size and now - held.get("moved_at", 0) < MOVE_MIN_SEC:
            return False                    # a price move waits its second; a resize does not
        args = {"perm_id": held["perm_id"], "quantity": size, "stop_price": body["stop"]}
        if limit is not None:
            args["limit_price"] = limit
        self.call(body, "stop", "modify_order", args)
        return True

    def targets_due(self, body, x, side, size):
        book = self.book(body["instrument_id"])
        committed = sum(t["quantity"] - t.get("filled", 0.0) for t in x.get("targets") or []
                        if t["state"] in ("sending", "working"))
        for n, target in enumerate(x.get("targets") or [], 1):
            if target["state"] != "waiting":
                continue
            touch, _ = book.read("bid" if side > 0 else "ask")
            if touch is None or (touch - target["price"]) * side < 0:
                continue
            quantity = min(target["quantity"], size - committed)
            if quantity <= 1e-9:
                continue
            target["state"] = "sending"
            self.report(body, "fired", f"task {body['id']}: target {n} reached "
                        f"({'bid' if side > 0 else 'ask'} {touch:g} at {target['price']:g})")
            self.place(body, f"target{n}", "SELL" if side > 0 else "BUY", quantity, "LMT", target["price"], None,
                       x.get("exit_tif") or "DAY", bool(x.get("outside_rth")))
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

    # ── reconnecting: read the account again ─────────────────────────

    def reconcile(self):
        """The stream replays nothing. After every (re)connect, and at
        start, the orders and fills of every task that has anything at the
        broker are read again and matched by tag."""
        if not any(b["state"] in ("firing", "working", "holding", "closing") for b in self.tasks.values()):
            self.reconciled = True
            return

        def go():
            try:
                data = {"open": client.call("open_orders", {"all_clients": False}, role=ROLE, url=self.url),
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
        for fill in data["fills"]:
            body, step = self.owner(fill.get("order_ref"), fill.get("perm_id"))
            if body is not None:
                self.apply_fill(body, step, fill)
        for body in list(self.tasks.values()):
            if body["id"] not in self.tasks:
                continue
            for step in ["entry", "stop", *[f"target{n}" for n in range(1, len((body["exits"] or {}).get(
                    "targets") or []) + 1)]]:
                found = open_by_tag.get(tag(body["id"], step)) or ended_by_tag.get(tag(body["id"], step))
                if found is not None:
                    self.on_order({**found, "order_ref": tag(body["id"], step)})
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
                self.hold(body, now)
