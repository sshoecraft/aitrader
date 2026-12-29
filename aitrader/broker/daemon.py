"""aitrader-broker: the broker daemon.

One long-lived process owns every connection to the configured backend (one
per role, broker.toml), so the trader's Claude sessions can come and go —
ccloop relays to a fresh session every time a context window fills — without
the broker ever reconnecting. Clients speak plain JSON over loopback HTTP:

    POST /call/<tool>   {"role": "trader", "args": {...}}
                        -> {"result": ...} | 4xx/5xx {"error": "..."}
    GET  /health        backend connections and the recorder's last runs
    POST /record        record the account, positions and orders now (the
                        dashboard calls it after it acts, so its next read
                        shows the effect rather than waiting up to 30 s)
    POST /tradable      {"contract": {...}} -> {"tradable": true | false | null}:
                        whether the account's own broker trades it, which a
                        quote read at another (data_backend) does not tell
    GET  /events       server-sent events: the action log (calls that change
                        the account, fills, order status, connection up/down)
                        as it is written; ?since=<id> replays from there,
                        ?include_reads=1 adds read calls
    GET  /stream        server-sent events pushed from memory the moment they
                        happen, for a reader that reacts to them: a `tick` per
                        quote update of the instruments asked for
                        (?instruments=<ids>), and every fill, order status and
                        connection change. Nothing here touches the action
                        log, and nothing is replayed
    POST /stream/<id>/instruments  {"add": [...], "remove": [...]}: change an
                        open stream's instruments
    POST /import/statement  {"fills": [...]} from an account statement
                        (statement.py): the fills from before the recorder's
                        first one, into the ledger

Every call goes through the same steps: arguments bound against the tool
surface (tools.py), the broker's instrument ids translated to the backend's
own, the backend run on the role's connection (or, for a modify or cancel by
perm_id, on the connection that placed the order), every contract in the
result given its instrument id, orders recorded with their connection, and
any account id scrubbed. Then one row in the action log.

The recorder runs here too, on the dashboard role's connection (IBKR: the
Gateway's Master API client, which is sent every client's executions): the
account, positions and open orders every 30 s, executions every 5 min, an
equity snapshot every 15 min. The dashboard reads what it wrote.

The daemon places, modifies and cancels only what a client asks it to. It
decides nothing.
"""

import asyncio
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from aitrader import __version__, timeutil
from aitrader.broker import BrokerError, ConnectionInUse, backends, barstore, config, db, statement, tools

log = logging.getLogger("aitrader.broker")

CALL_TIMEOUT_SEC = 300          # outer bound; each backend call has its own, shorter one
RECORD_LIVE_SEC = 30
RECORD_FILLS_SEC = 300
RECORD_FILLS_DAYS = 7           # how far back the recorder asks for executions
RECORD_EQUITY_SEC = 900
DETAILS_TTL_SEC = 6 * 3600      # contract details cached per instrument
RECORDER_ROLE = "dashboard"
FRESH_EVERY_SEC = 900           # how often bars.db's daily bars are checked for a closed session
FRESH_PACE_SEC = 10             # between two of those reads: readers wait behind one at most
STREAM_QUEUE_MAX = 20000        # events one /stream reader may fall behind by
STREAM_HEARTBEAT_SEC = 5.0      # sent when nothing else was for this long
STREAM_KINDS = ("fill", "order_status", "connection")
# What each backend calls a contract by. With two backends one must never be
# handed the other's: Alpaca refuses a con_id, IBKR knows no alpaca_symbol.
NATIVE_KEYS = ("con_id", "alpaca_symbol", "local_symbol")
# Read calls whose result is kept in the action log as well as their
# arguments. A scanner's rows say which stocks were put in front of the
# trader and when; the small-cap app's movers report reads them (/src/smallcaps).
RESULT_KEPT = ("scanner",)


def utcnow():
    return datetime.now(timezone.utc)


def sse(event):
    return f"data: {json.dumps(event, default=str)}\n\n"


class Subscriber:
    """One reader of GET /stream: its queue and the instruments whose ticks
    it is sent."""

    def __init__(self, sid, role):
        self.id = sid
        self.role = role
        self.queue = asyncio.Queue(maxsize=STREAM_QUEUE_MAX)
        self.instruments = set()
        self.overflowed = False

    def offer(self, event):
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            # The reader is told it lost events and is disconnected; it must
            # not go on believing it has seen every fill.
            self.overflowed = True


def as_float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class Broker:
    """The backend, the database and every step a call goes through."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.db_path = config.db_path(cfg)
        self.write = db.Writer(self.db_path)
        self.read = db.connect(self.db_path, readonly=True)
        # The market's bars, apart from the account's records (barstore.py).
        self.bars_db = barstore.Store(config.bars_path(cfg))
        self.seen_fills = set()
        self.seen_status = {}
        self.account_ids = set()
        self.backend = backends.load(cfg["broker"]["backend"], cfg["backend"],
                                     cfg["broker"]["state_dir"], self.on_event)
        # Where the market is read: the same backend, or [broker] data_backend.
        # That one keeps its state apart and is never sent an order.
        self.data = self.backend
        if cfg.get("data"):
            self.data = backends.load(cfg["broker"]["data_backend"], cfg["data"],
                                      os.path.join(cfg["broker"]["state_dir"], "data"), self.on_data_event)
        self.split = self.data is not self.backend
        self.recorder = {"live_at": None, "fills_at": None, "equity_at": None, "error": None}
        self.details = {}
        # The push stream (GET /stream). `loop` is the HTTP server's, set at
        # startup: backends emit from their own threads.
        self.loop = None
        self.subscribers = {}
        self.watching = {}          # instrument id -> {"native_id", "role", "count"}
        self.instrument_of = {}     # the backend's native id -> instrument id
        self.last_tick = {}         # instrument id -> its last tick event
        self.stream_seq = 0
        self.stream_lock = None

    # ── translation ──────────────────────────────────────────────────

    def serving(self, tool):
        """The backend that answers a tool."""
        return self.data if tool in tools.MARKET_DATA else self.backend

    def known_as(self, value):
        """The instrument a contract spec names by the data backend's id, for
        an order at the other one."""
        if value.get("con_id") is None or self.data.name != "ibkr":
            return None
        return self.write(db.instrument_known, self.data.name, str(value["con_id"]))

    def translate_in(self, value, backend=None):
        """Every {"instrument_id": N} in the arguments replaced by the
        backend's own contract spec; any other keys beside it are kept."""
        backend = backend or self.backend
        if isinstance(value, dict):
            if self.split and backend is self.backend and "instrument_id" not in value:
                iid = self.known_as(value)
                if iid is not None:
                    value = {**value, "instrument_id": iid}
            if "instrument_id" in value:
                iid = value["instrument_id"]
                inst = self.write(db.instrument, iid)
                if inst is None:
                    raise BrokerError(f"no instrument {iid!r}")
                spec = backend.native_spec(inst, self.write(db.native_id, backend.name, iid))
                drop = ("instrument_id", *NATIVE_KEYS) if self.split else ("instrument_id",)
                rest = {k: self.translate_in(v, backend) for k, v in value.items() if k not in drop}
                return {**rest, **spec}
            return {k: self.translate_in(v, backend) for k, v in value.items()}
        if isinstance(value, list):
            return [self.translate_in(v, backend) for v in value]
        return value

    def annotate(self, value):
        """Every contract the backend reports given its instrument_id."""
        if isinstance(value, dict):
            for source in (self.backend, self.data) if self.split else (self.backend,):
                ident = source.identify(value)
                if ident is None:
                    continue
                native, fields = ident
                if self.split and source.name == "alpaca" and fields.get("sec_type") == "STK":
                    # A share class is BRK.B there and BRK B at IBKR: one instrument.
                    fields = {**fields, "symbol": str(fields.get("symbol") or "").replace(".", " ")}
                value["instrument_id"] = self.instrument_for(source, native, fields)
                break
            for v in value.values():
                self.annotate(v)
        elif isinstance(value, list):
            for v in value:
                self.annotate(v)
        return value

    def instrument_for(self, source, native, fields):
        """The broker's id for a contract. With two backends a stock is the one
        the other already named: what is held must be what is quoted."""
        if self.split and fields.get("sec_type") == "STK":
            other = self.data if source is self.backend else self.backend
            if self.write(db.instrument_known, source.name, native) is None or source is self.backend:
                twin = self.write(db.instrument_twin, other.name, fields)
                if twin is not None:
                    self.write(db.instrument_map_to, source.name, native, twin)
                    return twin
        return self.write(db.instrument_id, source.name, native, fields)

    def record_orders(self, value, reason=None):
        if isinstance(value, dict):
            ident = self.backend.order_identity(value)
            if ident is not None:
                perm, order_id, client_id = ident
                self.write(db.order_upsert, self.backend.name, perm, order_id=order_id, connection=client_id,
                           instrument_id=(value.get("contract") or {}).get("instrument_id"),
                           action=value.get("action"), quantity=as_float(value.get("quantity")),
                           order_type=value.get("order_type"), status=value.get("status"),
                           order_ref=value.get("order_ref"), reason=reason)
            for v in value.values():
                self.record_orders(v, reason)
        elif isinstance(value, list):
            for v in value:
                self.record_orders(v, reason)

    def scrub(self, value, ids=None):
        """No account id leaves the broker: IBKR's prefix says whether an
        account is paper or live, and the trader acts the same on either
        without being told which it is."""
        if ids is None:
            # Remembered across a disconnect, when the backend cannot say.
            self.account_ids.update(self.backend.account_ids())
            if self.split:
                self.account_ids.update(self.data.account_ids())
            ids = self.account_ids
            if not ids:
                return value
        if isinstance(value, dict):
            return {k: self.scrub(v, ids) for k, v in value.items() if k not in ("account", "account_id")}
        if isinstance(value, list):
            return [self.scrub(v, ids) for v in value]
        if isinstance(value, str):
            for a in ids:
                if a in value:
                    value = value.replace(a, "[account]")
        return value

    def account_pnl(self, account):
        """The account's P&L from what the daemon records, not a broker
        subscription; the day starts at ET midnight. A figure the backend
        already gave is kept.

          daily       net liquidation now minus the day's first equity
                      snapshot (the dashboard's day_pl); a deposit or
                      withdrawal counts in it. None before that snapshot.
          realized    the realized P&L of the day's fills.
          unrealized  the positions the recorder last read (at most 30 s
                      old). None before its first read."""
        pnl = account.setdefault("pnl", {})
        since = timeutil.et_day_start_iso()
        if pnl.get("daily") is None:
            equity = as_float((account.get("summary") or {}).get("NetLiquidation"))
            first = self.write(db.equity_first_since, since)
            pnl["daily"] = None if equity is None or first is None else round(equity - first, 2)
        if pnl.get("realized") is None:
            pnl["realized"] = round(self.write(db.account_fills_realized_since, since), 2)
        if pnl.get("unrealized") is None:
            positions = (self.write(db.live_read).get("positions") or {}).get("data")
            if positions is not None:
                pnl["unrealized"] = round(sum(as_float(p.get("unrealized_pnl")) or 0.0 for p in positions), 2)

    @staticmethod
    def first_instrument(*values):
        for value in values:
            stack = [value]
            while stack:
                v = stack.pop()
                if isinstance(v, dict):
                    if "instrument_id" in v:
                        return v["instrument_id"]
                    stack.extend(v.values())
                elif isinstance(v, list):
                    stack.extend(v)
        return None

    # ── bars kept (barstore.py) ──────────────────────────────────────

    async def bars(self, role, native, client_id):
        """A bars call through bars.db (barstore.py): answered from the kept
        bars where they cover it, else the broker asked for only what is not
        kept, and every answer kept. A fault in the store only sends the call
        to the broker as asked."""
        source = self.data.name
        try:
            plan = self.bars_db(barstore.plan, native, datetime.now(timezone.utc), source)
        except Exception:                 # noqa: BLE001
            log.exception("kept bars not read")
            plan = {"ask": native}
        if "answer" in plan:
            return plan["answer"]
        result = await asyncio.wait_for(self.data.call_tool(role, "bars", plan["ask"], client_id),
                                        CALL_TIMEOUT_SEC)
        now = datetime.now(timezone.utc)
        try:
            self.bars_db(barstore.keep, plan["ask"], result, now, source)
            if plan.get("merge"):
                return self.bars_db(barstore.merge, native, plan["merge"], result, now, source)
            if plan.get("refill"):
                kept = self.bars_db(barstore.answer, native, now, source)
                return kept if kept is not None else barstore.trim(result, native, now, source)
        except Exception:                 # noqa: BLE001
            log.exception("bars not kept")
        return result

    # ── calls ────────────────────────────────────────────────────────

    async def call(self, role, tool, args, record=True):
        started = time.monotonic()
        try:
            kwargs = tools.bind(tool, args)
        except TypeError as exc:
            raise BrokerError(f"{tool}: {exc}")
        result, error = None, None
        try:
            # The caller's reason stays with the broker: it goes on every order
            # the call placed, never to the backend.
            reason = (str(kwargs.get("reason") or "").strip()[:tools.REASON_MAX] or None)
            serving = self.serving(tool)
            native = self.translate_in({k: v for k, v in kwargs.items() if k not in tools.DAEMON_ARGS}, serving)
            client_id = None
            if tool in ("modify_order", "cancel_order") and native.get("perm_id") is not None:
                client_id = self.write(db.order_connection, self.backend.name, native["perm_id"])
            if tool == "bars":
                result = await self.bars(role, native, client_id)
            else:
                result = await asyncio.wait_for(serving.call_tool(role, tool, native, client_id),
                                                CALL_TIMEOUT_SEC)
            if tool == "status" and self.split and isinstance(result, dict):
                result["market_data"] = await self.data_status(role)
            self.annotate(result)
            if tool == "account" and isinstance(result, dict):
                self.account_pnl(result)
            if tool == "place_bracket_order" and isinstance(result, dict):
                # The reason is the entry's. Its stop and target, when they
                # fill, read as what they did (stopped out, take profit).
                self.record_orders(result.get("entry"), reason)
                reason = None
            self.record_orders(result, reason)
            result = self.scrub(result)
            return result
        except BrokerError as exc:
            error = self.scrub(str(exc))
            raise BrokerError(error)
        except asyncio.TimeoutError:
            error = f"{tool} did not finish within {CALL_TIMEOUT_SEC} s"
            raise BrokerError(error)
        finally:
            if record:
                changes = tool in tools.CHANGES_ACCOUNT
                self.write(db.action_write, "call", role=role, tool=tool,
                           instrument_id=self.first_instrument(result, kwargs), changes_account=changes,
                           args=self.scrub(kwargs), result=result if changes or tool in RESULT_KEPT else None,
                           error=error,
                           latency_ms=round((time.monotonic() - started) * 1000, 1))

    async def tradable(self, contract):
        """Whether the account's broker marks a contract tradable; None where
        its backend cannot say."""
        if not hasattr(self.backend, "tradable"):
            return None
        return await asyncio.to_thread(self.backend.tradable, self.translate_in(contract))

    async def data_status(self, role):
        """The data backend's own status, for `status`: its fault is told
        there and does not hide the account's."""
        try:
            return {"backend": self.data.name,
                    **await asyncio.wait_for(self.data.call_tool(role, "status", {}, None), CALL_TIMEOUT_SEC)}
        except (BrokerError, asyncio.TimeoutError) as exc:
            return {"backend": self.data.name, "error": str(exc) or "no answer"}

    # ── events pushed by the backend (on its own threads) ────────────

    def on_data_event(self, kind, data):
        """The data backend's events: its quotes and its connection. A fill or
        an order there is another program's, on an account that is not this
        one's, and is dropped."""
        if kind in ("tick", "tick_error"):
            self.on_event(kind, data)
        elif kind == "connection":
            self.on_event(kind, {**data, "source": self.data.name})

    def record_fill(self, data):
        c = data.get("contract") or {}
        self.write(db.account_fill_upsert, data["exec_id"], c.get("local_symbol") or c.get("symbol") or "",
                   "buy" if data.get("side") == "BOT" else "sell", float(data.get("shares") or 0),
                   float(data.get("price") or 0), data.get("time"), instrument_id=c.get("instrument_id"),
                   sec_type=c.get("sec_type"), client_id=data.get("client_id"),
                   order_id=None if data.get("order_id") is None else str(data["order_id"]),
                   perm_id=None if data.get("perm_id") is None else str(data["perm_id"]),
                   order_ref=data.get("order_ref"), exchange=data.get("exchange"),
                   commission=data.get("commission"), realized_pnl=data.get("realized_pnl"))

    def on_event(self, kind, data):
        if kind in ("tick", "tick_error"):
            # Straight to the stream's readers: never the action log, which is
            # a disk write per row.
            iid = self.instrument_of.get(data.get("native_id"))
            if iid is not None:
                self.publish({"kind": kind, "instrument_id": iid, "received": time.time(),
                              **{k: v for k, v in data.items() if k not in ("native_id", "role")}})
            return
        try:
            self.annotate(data)
            if kind == "fill":
                if data.get("exec_id") in self.seen_fills:
                    return
                self.seen_fills.add(data.get("exec_id"))
                # Into the fills table now, with the P&L of a backend that sends
                # it; IBKR's comes after the execution, as a fill_report.
                self.record_fill(data)
            elif kind == "fill_report":
                # The P&L of a fill already told: into its row and to nobody
                # else, or the fill would be told twice. Left to the recorder's
                # sync, up to RECORD_FILLS_SEC later, a closed trade was missing
                # from the trader's record at its next decision (MDXG's entry,
                # 65 s after NUAI closed at -$1,105.07, 2026-12-23).
                self.record_fill(data)
                return
            elif kind == "order_status":
                order = data.get("order") or {}
                key = (order.get("perm_id"), order.get("order_id"), order.get("client_id"))
                state = (order.get("status"), order.get("filled"))
                if self.seen_status.get(key) == state:
                    return
                self.seen_status[key] = state
                self.record_orders(order)
            data = self.scrub(data)
            if kind in STREAM_KINDS:
                # To the stream before the log: a reader acting on a fill
                # should not wait on a disk write.
                self.publish({"kind": kind, "received": time.time(), **data})
            self.write(db.action_write, kind, role=data.get("role"),
                       instrument_id=self.first_instrument(data), changes_account=True, result=data)
        except Exception as exc:
            log.error("event %s not recorded: %r", kind, exc)

    # ── the push stream ──────────────────────────────────────────────

    def publish(self, event):
        """Hand one event to the stream's readers, from any thread."""
        loop = self.loop
        if loop is None or not self.subscribers:
            return
        try:
            loop.call_soon_threadsafe(self.fanout, event)
        except RuntimeError:
            pass                    # the server's loop has closed: shutting down

    def fanout(self, event):
        iid = event.get("instrument_id") if event["kind"] in ("tick", "tick_error") else None
        if event["kind"] == "tick":
            self.last_tick[iid] = event
        for sub in self.subscribers.values():
            if iid is None or iid in sub.instruments:
                sub.offer(event)

    def stream_open(self, role):
        self.stream_seq += 1
        sub = Subscriber(self.stream_seq, role)
        self.subscribers[sub.id] = sub
        return sub

    async def stream_add(self, sub, instrument_ids):
        """Send `sub` the ticks of these instruments, holding a backend
        subscription for each that has none yet. Per instrument:
        {"instrument_id", "watching": true} or {"instrument_id", "error"}."""
        out = []
        async with self.stream_lock:
            for iid in instrument_ids:
                if iid in sub.instruments:
                    out.append({"instrument_id": iid, "watching": True})
                    continue
                held = self.watching.get(iid)
                if held is None:
                    try:
                        if not hasattr(self.data, "watch"):
                            raise BrokerError(f"the {self.data.name} backend pushes no quotes")
                        spec = self.translate_in({"instrument_id": iid}, self.data)
                        [answer] = await asyncio.wait_for(self.data.watch(sub.role, [spec]), 60)
                        if answer.get("error"):
                            raise BrokerError(answer["error"])
                    except BrokerError as exc:
                        out.append({"instrument_id": iid, "error": self.scrub(str(exc))})
                        continue
                    except asyncio.TimeoutError:
                        out.append({"instrument_id": iid, "error": "the backend did not answer within 60 s"})
                        continue
                    held = self.watching[iid] = {"native_id": answer["native_id"], "role": sub.role, "count": 0}
                    self.instrument_of[answer["native_id"]] = iid
                held["count"] += 1
                sub.instruments.add(iid)
                out.append({"instrument_id": iid, "watching": True})
                last = self.last_tick.get(iid)
                if last is not None:
                    # A second reader of a quiet contract would otherwise know
                    # nothing until its next update.
                    sub.offer(last)
        return out

    async def stream_remove(self, sub, instrument_ids):
        """Stop sending `sub` these instruments' ticks; a backend subscription
        nobody reads any more is given back."""
        async with self.stream_lock:
            for iid in instrument_ids:
                if iid not in sub.instruments:
                    continue
                sub.instruments.discard(iid)
                held = self.watching.get(iid)
                if held is None:
                    continue
                held["count"] -= 1
                if held["count"] > 0:
                    continue
                del self.watching[iid]
                self.instrument_of.pop(held["native_id"], None)
                self.last_tick.pop(iid, None)
                try:
                    await asyncio.wait_for(self.data.unwatch(held["role"], [held["native_id"]]), 30)
                except Exception as exc:
                    log.warning("instrument %s: subscription not released: %r", iid, exc)

    async def stream_close(self, sub):
        if self.subscribers.pop(sub.id, None) is not None:
            await self.stream_remove(sub, list(sub.instruments))

    # ── the recorder ─────────────────────────────────────────────────

    async def contract_info(self, position):
        """Contract details the dashboard needs per instrument: category and
        industry, the price magnifier (cents-quoted futures), trading hours
        and their time zone."""
        contract = position.get("contract") or {}
        iid = contract.get("instrument_id")
        hit = self.details.get(iid)
        if hit and time.time() < hit[0]:
            return hit[1]
        rows = await self.call(RECORDER_ROLE, "contract_details",
                               {"contract": {"instrument_id": iid}, "limit": 1}, record=False)
        d = rows[0] if rows else {}
        info = {k: d.get(k) for k in ("long_name", "category", "industry", "price_magnifier",
                                      "trading_hours", "liquid_hours", "time_zone")}
        if iid is not None and info["price_magnifier"]:
            self.write(db.instrument_set_magnifier, iid, info["price_magnifier"])
        self.details[iid] = (time.time() + DETAILS_TTL_SEC, info)
        return info

    async def record_live(self):
        for kind, tool, args in (("account", "account", {}), ("positions", "positions", {}),
                                 ("orders", "open_orders", {"all_clients": True})):
            try:
                data = await self.call(RECORDER_ROLE, tool, args, record=False)
                if kind == "positions":
                    for p in data:
                        try:
                            p["details"] = await self.contract_info(p)
                        except BrokerError as exc:
                            p["details"] = {"error": str(exc)}
                self.write(db.live_set, kind, data)
            except BrokerError as exc:
                self.write(db.live_error, kind, str(exc))
                raise

    async def record_fills(self):
        since = (utcnow() - timedelta(days=RECORD_FILLS_DAYS)).strftime("%Y%m%d-%H:%M:%S")
        for f in await self.call(RECORDER_ROLE, "executions", {"since": since}, record=False):
            c = f.get("contract") or {}
            self.write(db.account_fill_upsert, f["exec_id"], c.get("local_symbol") or c.get("symbol") or "",
                       "buy" if f.get("side") == "BOT" else "sell", float(f.get("shares") or 0),
                       float(f.get("price") or 0), f.get("time"), instrument_id=c.get("instrument_id"),
                       sec_type=c.get("sec_type"), client_id=f.get("client_id"),
                       order_id=None if f.get("order_id") is None else str(f["order_id"]),
                       perm_id=None if f.get("perm_id") is None else str(f["perm_id"]),
                       order_ref=f.get("order_ref"), exchange=f.get("exchange"),
                       commission=f.get("commission"), realized_pnl=f.get("realized_pnl"))
            # The ledger's dollar total needs the price magnifier of every
            # instrument that filled, including one no longer held.
            iid = c.get("instrument_id")
            inst = self.write(db.instrument, iid) if iid is not None else None
            if inst is not None and inst.get("price_magnifier") is None:
                try:
                    await self.contract_info({"contract": {"instrument_id": iid}})
                except BrokerError as exc:
                    log.warning("no contract details for instrument %s: %s", iid, exc)

    # ── statement import ─────────────────────────────────────────────

    async def statement_instrument(self, f):
        """(instrument_id, price magnifier) for a statement fill's contract,
        from the backend's contract details, so the instrument is the one
        the backend's own fills land on. None when the backend cannot
        resolve it."""
        specs = []
        if f.get("con_id"):
            specs.append({"con_id": int(f["con_id"]), "include_expired": True})
        if f.get("sec_type") == "CASH":
            specs.append({"symbol": f.get("symbol"), "sec_type": "CASH"})
        for spec in specs:
            try:
                rows = await self.call(RECORDER_ROLE, "contract_details", {"contract": spec, "limit": 1},
                                       record=False)
            except BrokerError as exc:
                log.warning("statement import: no contract details for %s: %s", spec, exc)
                continue
            iid = ((rows[0].get("contract") or {}).get("instrument_id")) if rows else None
            if iid is None:
                continue
            magnifier = as_float(rows[0].get("price_magnifier")) or 1.0
            self.write(db.instrument_set_magnifier, iid, magnifier)
            return iid, magnifier
        return None

    async def import_statement(self, fills):
        """A statement's fills into account_fills: those from before the
        recorder's first fill, or before its reach when it has none yet
        (from there on the recorder has the executions themselves). A
        statement prices a future in dollars; it is stored as the backend
        reports it, times the price magnifier."""
        cutoff = self.write(db.account_fills_first_recorded, statement.EXEC_PREFIX)
        if cutoff is None:
            cutoff = (utcnow() - timedelta(days=RECORD_FILLS_DAYS)).isoformat()
        before = datetime.fromisoformat(cutoff)
        resolved = {}
        result = {"cutoff": cutoff, "imported": 0, "already": 0, "recorder_has": 0, "unresolved": {}}
        for f in fills:
            if datetime.fromisoformat(f["time"]) >= before:
                result["recorder_has"] += 1
                continue
            if self.write(db.account_fill_exists, f["exec_id"]):
                result["already"] += 1
                continue
            key = f.get("con_id") or f"{f.get('sec_type')}:{f.get('symbol')}"
            if key not in resolved:
                resolved[key] = await self.statement_instrument(f)
            if resolved[key] is None:
                result["unresolved"][f["symbol"]] = result["unresolved"].get(f["symbol"], 0) + 1
                continue
            iid, magnifier = resolved[key]
            self.write(db.account_fill_upsert, f["exec_id"], f["symbol"], f["side"], float(f["qty"]),
                       float(f["price"]) * magnifier, f["time"], instrument_id=iid, sec_type=f["sec_type"],
                       commission=f.get("commission"), commission_currency=f.get("commission_currency"),
                       realized_pnl=f.get("realized_pnl"))
            result["imported"] += 1
        log.info("statement import: %s", result)
        return result

    async def record_equity(self):
        summary = (await self.call(RECORDER_ROLE, "account", {}, record=False)).get("summary") or {}
        equity = as_float(summary.get("NetLiquidation"))
        if not equity:
            raise BrokerError("the account summary has no NetLiquidation")
        self.write(db.equity_write, utcnow().isoformat(), equity=equity,
                   cash=as_float(summary.get("TotalCashValue")),
                   buying_power=as_float(summary.get("BuyingPower")),
                   realized_pnl=as_float(summary.get("RealizedPnL")),
                   unrealized_pnl=as_float(summary.get("UnrealizedPnL")), notes="broker recorder")

    async def run_recorder(self):
        if RECORDER_ROLE not in self.backend.conns:
            log.error("no %r role in broker.toml: nothing is recorded for the dashboard", RECORDER_ROLE)
            return
        due = {"live": 0.0, "fills": 0.0, "equity": 0.0}
        every = {"live": RECORD_LIVE_SEC, "fills": RECORD_FILLS_SEC, "equity": RECORD_EQUITY_SEC}
        run = {"live": self.record_live, "fills": self.record_fills, "equity": self.record_equity}
        while True:
            now = time.monotonic()
            for name in ("live", "fills", "equity"):
                if now < due[name]:
                    continue
                try:
                    await run[name]()
                    due[name] = now + every[name]
                    self.recorder[f"{name}_at"] = utcnow().isoformat()
                    self.recorder["error"] = None
                except Exception as exc:
                    # Retried on the next tick, not a full interval later.
                    due[name] = now + RECORD_LIVE_SEC
                    self.recorder["error"] = f"{name}: {exc}"
                    log.warning("recorder %s: %s", name, exc)
            await asyncio.sleep(5)


    async def run_bars_fresh(self):
        """Keep the daily bars anyone reads current in bars.db by itself:
        every FRESH_EVERY_SEC, each market whose last closed session is not
        kept yet is read (a few sessions, through bars()), one every
        FRESH_PACE_SEC, so no reader waits behind more than one request.
        Without it the first read after a close fetched it: the futures
        trader's first scan of a day re-read 66 contract months from Ironbeam,
        2.3 s each, about 150 s (2026-12-17)."""
        if RECORDER_ROLE not in self.data.conns:
            return
        while True:
            await asyncio.sleep(FRESH_EVERY_SEC)
            try:
                stale = self.bars_db(barstore.stale_daily, datetime.now(timezone.utc), self.data.name)
            except Exception:                 # noqa: BLE001
                log.exception("bars.db: stale markets not read")
                continue
            for market, contract in stale:
                try:
                    await self.bars(RECORDER_ROLE, barstore.fresh_args(contract), None)
                except Exception as exc:      # noqa: BLE001
                    log.info("bars.db: %s not kept current: %s", market, exc)
                await asyncio.sleep(FRESH_PACE_SEC)


# ── HTTP ─────────────────────────────────────────────────────────────

app = FastAPI(title="aitrader-broker", version=__version__)
BROKER = None


@app.on_event("startup")
async def start_recorder():
    BROKER.loop = asyncio.get_running_loop()
    BROKER.stream_lock = asyncio.Lock()
    app.state.recorder = asyncio.create_task(BROKER.run_recorder())
    app.state.bars_fresh = asyncio.create_task(BROKER.run_bars_fresh())


@app.post("/call/{tool}")
async def call(tool: str, request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body must be JSON: {\"role\": ..., \"args\": {...}}"}, 400)
    role = body.get("role")
    if not role:
        return JSONResponse({"error": "no role given"}, 400)
    if tool not in tools.TOOLS:
        return JSONResponse({"error": f"unknown tool {tool!r}"}, 404)
    try:
        return {"result": await BROKER.call(role, tool, body.get("args") or {})}
    except BrokerError as exc:
        return JSONResponse({"error": str(exc)}, 422)


@app.post("/record")
async def record():
    try:
        await BROKER.record_live()
    except BrokerError as exc:
        return JSONResponse({"error": str(exc)}, 422)
    BROKER.recorder["live_at"] = utcnow().isoformat()
    return {"recorded": BROKER.recorder["live_at"]}


@app.post("/tradable")
async def tradable(request: Request):
    try:
        contract = (await request.json())["contract"]
    except (ValueError, TypeError, KeyError):
        return JSONResponse({"error": "the body must be JSON: {\"contract\": {...}}"}, 400)
    try:
        return {"tradable": await BROKER.tradable(contract)}
    except BrokerError as exc:
        return JSONResponse({"error": BROKER.scrub(str(exc))}, 422)


@app.post("/import/statement")
async def import_statement(request: Request):
    try:
        fills = (await request.json()).get("fills")
    except (ValueError, AttributeError):
        fills = None
    if not isinstance(fills, list):
        return JSONResponse({"error": "the body must be JSON: {\"fills\": [...]}"}, 400)
    try:
        return await BROKER.import_statement(fills)
    except (BrokerError, KeyError, ValueError) as exc:
        return JSONResponse({"error": f"statement import: {exc!r}"}, 422)


@app.get("/health")
async def health():
    conns = dict(BROKER.backend.health())
    if BROKER.split:
        conns.update({f"{BROKER.data.name}:{role}": c for role, c in BROKER.data.health().items()})
    return {"version": __version__, "backend": BROKER.backend.name, "data_backend": BROKER.data.name,
            "healthy": all(c["healthy"] for c in conns.values()),
            "connections": conns, "recorder": BROKER.recorder,
            "stream": {"readers": len(BROKER.subscribers), "instruments": sorted(BROKER.watching)}}


@app.get("/events")
async def events(since: int = 0, include_reads: bool = False):
    async def stream():
        last, idle = since, 0.0
        while True:
            rows = await asyncio.to_thread(db.actions_read, BROKER.read, last, 200, include_reads)
            for r in rows:
                last = r["id"]
                yield f"id: {r['id']}\ndata: {json.dumps(r, default=str)}\n\n"
            if rows:
                idle = 0.0
                continue
            await asyncio.sleep(1.0)
            idle += 1.0
            if idle >= 15:
                idle = 0.0
                yield ": ping\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


def instrument_ids(values):
    """A list of instrument ids from a query string or a JSON list."""
    if isinstance(values, str):
        values = [v for v in values.split(",") if v.strip()]
    return [int(v) for v in values or []]


@app.get("/stream")
async def stream(role: str = "trader", instruments: str = ""):
    """Events pushed as they happen: `tick` for the instruments asked for,
    and every `fill`, `order_status` and `connection`. The first event is
    `hello`, with the stream's id (for POST /stream/<id>/instruments) and what
    became of each instrument asked for. A `heartbeat` follows any 5 s with
    nothing else. The reader's subscriptions end when it disconnects."""
    try:
        ids = instrument_ids(instruments)
    except ValueError:
        return JSONResponse({"error": "instruments must be instrument ids, comma separated"}, 400)
    sub = BROKER.stream_open(role)

    async def body():
        try:
            asked = await BROKER.stream_add(sub, ids)
            yield sse({"kind": "hello", "stream": sub.id, "version": __version__,
                       "backend": BROKER.backend.name, "received": time.time(), "instruments": asked})
            while True:
                if sub.overflowed:
                    yield sse({"kind": "overflow", "received": time.time(),
                               "error": f"this reader fell {STREAM_QUEUE_MAX} events behind; events were lost"})
                    return
                try:
                    event = await asyncio.wait_for(sub.queue.get(), STREAM_HEARTBEAT_SEC)
                except asyncio.TimeoutError:
                    event = {"kind": "heartbeat", "received": time.time()}
                yield sse(event)
        finally:
            # Not awaited: this runs while the response is being torn down.
            asyncio.get_running_loop().create_task(BROKER.stream_close(sub))
    return StreamingResponse(body(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/stream/{stream_id}/instruments")
async def stream_instruments(stream_id: int, request: Request):
    """Change which instruments' ticks an open stream is sent:
    {"add": [ids], "remove": [ids]}."""
    sub = BROKER.subscribers.get(stream_id)
    if sub is None:
        return JSONResponse({"error": f"no open stream {stream_id}"}, 404)
    try:
        body = await request.json()
        add, remove = instrument_ids(body.get("add")), instrument_ids(body.get("remove"))
    except (ValueError, AttributeError, TypeError):
        return JSONResponse({"error": "the body must be JSON: {\"add\": [ids], \"remove\": [ids]}"}, 400)
    await BROKER.stream_remove(sub, remove)
    return {"instruments": await BROKER.stream_add(sub, add)}


def main():
    global BROKER
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("aitrader").setLevel(logging.INFO)
    import uvicorn

    cfg = config.load()
    try:
        BROKER = Broker(cfg)
    except backends.MissingExtra as exc:
        log.error("not starting: %s", exc)
        sys.exit(2)
    try:
        BROKER.backend.start()
        if BROKER.split:
            BROKER.data.start()
    except ConnectionInUse as exc:
        log.error("not starting: %s", exc)
        sys.exit(2)
    host, port = config.listen_address(cfg)
    log.info("aitrader-broker %s: backend %s, market data %s, listening on %s:%d", __version__,
             BROKER.backend.name, BROKER.data.name, host, port)
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning")
    finally:
        BROKER.backend.stop()
        if BROKER.split:
            BROKER.data.stop()


if __name__ == "__main__":
    main()
