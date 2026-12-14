"""One ib_async IB() connection on its own thread and asyncio loop.

ib_async is not thread-safe and its callbacks fire on the loop that owns the
socket, while the broker daemon answers requests on its own loop. So the
connection owns a loop on a dedicated thread; `submit(fn)` schedules fn(ib)
there and returns a concurrent Future, which the daemon awaits with
asyncio.wrap_future. The daemon holds one of these per role.

  - It connects to whatever account the Gateway is logged in to and treats a
    paper account and a live one the same: nothing here reads, reports or
    branches on which kind it is.
  - Health is isConnected() AND client.isReady().
  - A supervisor reconnects on a drop with a fresh IB() (the Gateway restarts
    itself nightly).
  - Execution times rewritten with their zone before ib_async parses them: a
    live execution's time arrives as UTC with no zone named, and the jts.ini
    zone attached to it would read every fill hours late.
  - The client id is FIXED, from broker.toml. IBKR lets only the placing
    client id modify or cancel an order, so a connection that came back on a
    different id would orphan every working order it placed. The daemon is
    long-lived and is the only holder of its ids, so nothing needs to lease
    them. A refusal (error 326: the id is held elsewhere) on the first connect
    fails the daemon's start; on a reconnect the same id is retried, never
    another.
  - RaiseRequestErrors: a request IBKR rejects raises RequestError with the
    code and text instead of returning an empty result.
"""

import asyncio
import logging
import os
import re
import threading
import time
from concurrent.futures import Future, InvalidStateError

from ib_async import IB

from aitrader.broker import ConnectionInUse

log = logging.getLogger("aitrader.broker.ibkr")


class ClientIdInUse(ConnectionInUse):
    """The Gateway refused the client id (error 326)."""


def gateway_timezone(jts_ini):
    """`TimeZone=` from the Gateway's jts.ini, or None (never guessed)."""
    path = os.path.expanduser(jts_ini)
    try:
        with open(path) as f:
            for line in f:
                key, sep, value = line.partition("=")
                if sep and key.strip() == "TimeZone" and value.strip():
                    return value.strip()
    except OSError as exc:
        log.error("cannot read the gateway zone from %s (%s)", path, exc)
        return None
    log.error("no TimeZone= in %s", path)
    return None


def execution_time(text, gateway_tz):
    """An execution time from the Gateway, rewritten with an explicit zone.
      '20260928-17:18:07'             a live execution: UTC, no zone named
      '20260928 13:18:07 US/Eastern'  reqExecutions: the zone named
      '20260928  13:18:07'            older form: the Gateway's own zone"""
    s = str(text).strip()
    m = re.fullmatch(r"(\d{8})-(\d{2}:\d{2}:\d{2})", s)
    if m:
        return f"{m.group(1)} {m.group(2)} UTC"
    parts = s.split()
    if len(parts) >= 3:
        return s
    if len(parts) == 2 and gateway_tz:
        return f"{parts[0]} {parts[1]} {gateway_tz}"
    return s


class IBKRConnection:
    """One IB() on a dedicated thread + loop, with reconnect supervision."""

    SUPERVISOR_SEC = 5.0

    def __init__(self, host, port, client_id, jts_ini="~/Jts/jts.ini", connect_timeout=20.0):
        self.host = host
        self.port = int(port)
        self.client_id = int(client_id)
        self.connect_timeout = connect_timeout
        self.ib = None
        self.loop = None
        self.thread = None
        self.running = False
        self.ready = threading.Event()
        self.connect_error = None
        self.healthy = False
        self.reconnecting = False
        self.reconnects = 0
        self.connected_at = None
        self.on_connect = []           # fn(ib), run on the loop thread after every connect
        self.on_drop = []              # fn(), run on the loop thread when the link goes down
        self.pending = set()
        self.tz = gateway_timezone(jts_ini)

    @property
    def name(self):
        return f"ibkr-c{self.client_id}"

    # ── lifecycle ────────────────────────────────────────────────────

    def start(self, timeout=60):
        """Start the thread and block until the first connect succeeds or fails
        for good. Raises the connect error."""
        if self.thread is None or not self.thread.is_alive():
            self.ready.clear()
            self.connect_error = None
            self.running = True
            self.thread = threading.Thread(target=self.thread_main, name=self.name, daemon=True)
            self.thread.start()
        if not self.ready.wait(timeout):
            raise TimeoutError(f"no connection to the Gateway at {self.host}:{self.port} "
                               f"within {timeout:.0f}s ({self.connect_error!r})")
        if self.connect_error is not None and not self.healthy:
            raise self.connect_error

    def stop(self):
        if not self.running:
            return
        self.running = False
        for f in list(self.pending):
            try:
                f.set_exception(ConnectionError("connection stopped"))
            except InvalidStateError:
                pass
        if self.loop is not None and not self.loop.is_closed():
            try:
                self.loop.call_soon_threadsafe(self.loop.stop)
            except RuntimeError:
                pass
        if self.thread is not None:
            self.thread.join(timeout=10)

    def new_ib(self):
        ib = IB()
        ib.RequestTimeout = 30
        ib.RaiseRequestErrors = True
        decode = ib.client.decoder.execDetails
        tz = self.tz

        def exec_details(fields):
            fields[15] = execution_time(fields[15], tz)
            decode(fields)

        ib.client.decoder.handlers[11] = exec_details
        return ib

    def thread_main(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        delay = 2
        attempt = 0
        while self.running:
            attempt += 1
            try:
                self.loop.run_until_complete(self.connect_async())
                self.connect_error = None
                break
            except ClientIdInUse as exc:
                # Another program holds this id. Taking a different one would
                # orphan the orders placed on this one, so the start fails.
                log.error("[%s] %s — not starting on another id", self.name, exc)
                self.connect_error = exc
                self.running = False
                break
            except Exception as exc:
                self.connect_error = exc
                log.warning("connect attempt %d failed: %r — retrying in %ds", attempt, exc, delay)
                if attempt >= 3:
                    self.ready.set()
                for _ in range(delay):
                    if not self.running:
                        break
                    time.sleep(1)
                delay = min(delay * 2, 30)
        self.ready.set()
        if not self.running:
            self.close_loop()
            return
        log.info("[%s] connected to %s:%d", self.name, self.host, self.port)
        supervisor = self.loop.create_task(self.supervise())
        try:
            self.loop.run_forever()
        finally:
            supervisor.cancel()
            try:
                self.loop.run_until_complete(supervisor)
            except (asyncio.CancelledError, Exception):
                pass
            if self.ib is not None:
                try:
                    self.ib.disconnect()
                except Exception:
                    pass
            self.close_loop()

    def close_loop(self):
        if self.loop is None or self.loop.is_closed():
            return
        try:
            pending = [t for t in asyncio.all_tasks(self.loop) if not t.done()]
            for t in pending:
                t.cancel()
            if pending:
                self.loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        except Exception:
            pass
        self.loop.close()

    async def connect_async(self):
        if self.ib is not None:
            try:
                self.ib.disconnect()
            except Exception:
                pass
            self.ib = None
        ib = self.new_ib()
        refused = []

        def on_error(req_id, code, text, contract):
            if code == 326:
                refused.append(text)

        ib.errorEvent += on_error
        try:
            await ib.connectAsync(self.host, self.port, clientId=self.client_id,
                                  timeout=self.connect_timeout)
        except Exception as exc:
            try:
                ib.disconnect()
            except Exception:
                pass
            if refused:
                raise ClientIdInUse(f"client id {self.client_id} refused: {refused[0]}") from exc
            raise
        finally:
            ib.errorEvent -= on_error
        self.ib = ib
        self.healthy = True
        self.connected_at = time.time()
        for fn in list(self.on_connect):
            try:
                result = fn(ib)
                if asyncio.iscoroutine(result):
                    await result
            except Exception as exc:
                log.error("on_connect %r failed: %r", fn, exc)

    def alive(self):
        ib = self.ib
        try:
            return ib is not None and bool(ib.isConnected() and ib.client.isReady())
        except Exception:
            return False

    async def reconnect_async(self):
        if self.reconnecting:
            return
        self.reconnecting = True
        self.healthy = False
        try:
            await self.connect_async()
            self.reconnects += 1
            log.info("[%s] reconnected", self.name)
        finally:
            self.reconnecting = False

    async def supervise(self):
        delay = self.SUPERVISOR_SEC
        while self.running:
            try:
                await asyncio.sleep(delay)
                if self.alive():
                    delay = self.SUPERVISOR_SEC
                    continue
                self.healthy = False
                log.warning("[%s] connection down — reconnecting", self.name)
                for fn in list(self.on_drop):
                    try:
                        fn()
                    except Exception as exc:
                        log.error("on_drop %r failed: %r", fn, exc)
                try:
                    await self.reconnect_async()
                    delay = self.SUPERVISOR_SEC
                except Exception as exc:
                    log.warning("[%s] reconnect failed: %r", self.name, exc)
                    delay = min(delay * 2, 60)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.error("supervisor: %r", exc)

    # ── calls ────────────────────────────────────────────────────────

    def submit(self, fn):
        """Schedule fn(ib) on the loop; a concurrent Future for its result.
        fn may return a value, a coroutine or a future."""
        future = Future()
        if not self.running or self.loop is None or self.loop.is_closed():
            future.set_exception(ConnectionError("not connected to the Gateway"))
            return future
        self.pending.add(future)
        future.add_done_callback(self.pending.discard)

        def answer(result=None, error=None):
            try:
                if error is not None:
                    future.set_exception(error)
                else:
                    future.set_result(result)
            except InvalidStateError:
                pass

        def done(task):
            if task.cancelled():
                answer(error=ConnectionError("call cancelled"))
            elif task.exception() is not None:
                self.note_failure(task.exception())
                answer(error=task.exception())
            else:
                answer(task.result())

        def runner():
            if self.ib is None or not self.healthy:
                answer(error=ConnectionError("not connected to the Gateway (reconnecting)"))
                return
            try:
                result = fn(self.ib)
            except Exception as exc:
                self.note_failure(exc)
                answer(error=exc)
                return
            if asyncio.iscoroutine(result) or asyncio.isfuture(result):
                asyncio.ensure_future(result, loop=self.loop).add_done_callback(done)
            else:
                answer(result)

        try:
            self.loop.call_soon_threadsafe(runner)
        except RuntimeError as exc:
            future.set_exception(ConnectionError(f"loop closed ({exc})"))
        return future

    def note_failure(self, exc):
        """ConnectionError('Not connected') from ib_async fires before anything
        is sent; treat it as a drop and reconnect."""
        if not isinstance(exc, ConnectionError) or self.reconnecting:
            return
        log.warning("[%s] call failed (%s) — reconnecting", self.name, exc)
        self.healthy = False
        try:
            self.loop.create_task(self.reconnect_async())
        except Exception as sched:
            log.error("could not schedule a reconnect: %r", sched)
