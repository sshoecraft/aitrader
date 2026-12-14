#!/usr/bin/env python3
"""The broker daemon's push stream (GET /stream), end to end on an IB Gateway.

    bash scripts/run-in-image tests/stream_ibkr_paper.py [--host H] [--port P]
        [--trader-id N] [--dashboard-id N] [--listen PORT] [--seconds S] [SYMBOL ...]

Read-only: it places, modifies and cancels nothing. It starts a broker daemon
of its own from this tree, in a temporary home, on spare client ids and a
spare port, so no running daemon, database or other program's connection is
touched. The daemon's recorder reads the account; nothing is written outside
the temporary home.

With no SYMBOL the instruments are the scanner's top % gainers under $20 at
this moment, the names with the busiest tape.

What it checks:
  - `hello` comes first, with the stream's id and each instrument watching
  - ticks arrive for every instrument asked for, carrying bid, ask and last,
    and how long the daemon held each before this reader had it
  - instruments are added to and removed from an open stream
  - quote() on a watched instrument is answered from the held subscription
    and does not end it
  - a stream with no instruments still gets heartbeats
  - ticks never reach the action log
  - closing the stream gives the subscriptions back
"""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError, client  # noqa: E402

FAILED = 0


def check(label, ok, detail=""):
    global FAILED
    if not ok:
        FAILED += 1
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   {detail}" if detail else ""))


class Reader(threading.Thread):
    """Reads one stream on its own thread; every event with the local time it
    was read."""

    def __init__(self, url, instruments):
        super().__init__(daemon=True)
        self.url = url
        self.instruments = instruments
        self.events = []
        self.error = None
        self.stop = threading.Event()

    def run(self):
        try:
            for event in client.stream(self.instruments, role="trader", url=self.url):
                self.events.append((time.time(), event))
                if self.stop.is_set():
                    return
        except BrokerError as exc:
            self.error = str(exc)

    def of(self, kind, since=0.0):
        return [e for at, e in self.events if e.get("kind") == kind and at >= since]

    def ticks(self, instrument_id, since=0.0):
        return [e for at, e in self.events
                if e.get("kind") == "tick" and e.get("instrument_id") == instrument_id and at >= since]


def wait_for(fn, timeout, every=0.1):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(every)
    return fn()


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--host", default="192.168.1.166")
    p.add_argument("--port", type=int, default=4004)
    p.add_argument("--trader-id", type=int, default=94)
    p.add_argument("--dashboard-id", type=int, default=95)
    p.add_argument("--listen", type=int, default=2598)
    p.add_argument("--seconds", type=float, default=20.0, help="how long to collect ticks at each step")
    p.add_argument("symbols", nargs="*")
    args = p.parse_args()

    home = tempfile.mkdtemp(prefix="stream-probe-")
    os.makedirs(os.path.join(home, ".config", "aitrader"))
    state = os.path.join(home, "state")
    with open(os.path.join(home, ".config", "aitrader", "broker.toml"), "w") as f:
        f.write(f'[broker]\nbackend = "ibkr"\nlisten = "127.0.0.1:{args.listen}"\nstate_dir = "{state}"\n\n'
                f'[ibkr]\nhost = "{args.host}"\nport = {args.port}\nmarket_data_type = 3\n\n'
                f'[ibkr.roles]\ntrader = {args.trader_id}\ndashboard = {args.dashboard_id}\n')
    url = f"http://127.0.0.1:{args.listen}"
    log_path = os.path.join(home, "daemon.log")
    log = open(log_path, "w")
    daemon = subprocess.Popen([sys.executable, "-m", "aitrader.broker.daemon"], cwd=REPO, stdout=log, stderr=log,
                              env={**os.environ, "HOME": home, "PYTHONPATH": REPO})
    reader = idle = None
    try:
        def healthy():
            try:
                return client.health(url=url).get("healthy")
            except BrokerError:
                return False
        up = wait_for(healthy, 60, every=0.5)
        check("the daemon started and both connections are up", bool(up))
        if not up:
            return

        if args.symbols:
            rows = client.call("quote", {"contracts": [{"symbol": s.upper()} for s in args.symbols]}, url=url)
        else:
            rows = client.call("scanner", {"scan_code": "TOP_PERC_GAIN", "instrument": "STK",
                                           "location": "STK.US.MAJOR", "rows": 8, "above_price": 1.0,
                                           "below_price": 20.0, "above_volume": 100000}, url=url)
        names = {r["contract"]["instrument_id"]: r["contract"].get("symbol") for r in rows
                 if (r.get("contract") or {}).get("instrument_id")}
        ids = list(names)[:5]
        check("instruments to watch", len(ids) >= 2, f"{[names[i] for i in ids]}")
        if len(ids) < 2:
            return
        first, later = ids[:-1], ids[-1:]

        print("\nthe stream:")
        reader = Reader(url, first)
        reader.start()
        hello = wait_for(lambda: reader.of("hello"), 30)
        check("hello arrives", bool(hello), reader.error or "")
        if not hello:
            return
        hello = hello[0]
        check("hello is the first event", reader.events[0][1].get("kind") == "hello")
        check("every instrument asked for is watching",
              all(i.get("watching") for i in hello.get("instruments") or []) and
              len(hello.get("instruments") or []) == len(first), json.dumps(hello.get("instruments")))
        stream_id = hello.get("stream")

        time.sleep(args.seconds)
        print(f"\nticks over {args.seconds:g} s:")
        for iid in first:
            ticks = reader.ticks(iid)
            last = ticks[-1] if ticks else {}
            lags = [at - e["received"] for at, e in reader.events
                    if e.get("kind") == "tick" and e.get("instrument_id") == iid]
            check(f"{names[iid]}: ticks arrive", len(ticks) > 0,
                  f"{len(ticks)} ticks, {len(ticks) / args.seconds:.1f}/s, data={last.get('data')} "
                  f"bid={last.get('bid')} ask={last.get('ask')} last={last.get('last')} "
                  f"volume={last.get('volume')} vwap={last.get('vwap')} halted={last.get('halted')}"
                  + (f", daemon→reader max {max(lags) * 1000:.1f} ms" if lags else ""))
            check(f"{names[iid]}: a tick carries bid, ask and last",
                  any(all(k in t for k in ("bid", "ask", "last")) for t in ticks))
        check("no tick for an instrument not asked for", not reader.ticks(later[0]))

        print("\nquote() on a watched instrument:")
        asked = time.time()
        [q] = client.call("quote", {"contracts": [{"instrument_id": first[0]}]}, url=url)
        took = time.time() - asked
        check("answered from the held subscription", took < 1.0 and q.get("last") is not None,
              f"{took * 1000:.0f} ms, last={q.get('last')}")
        mark = time.time()
        time.sleep(min(args.seconds, 10))
        check("the subscription outlives the quote", len(reader.ticks(first[0], since=mark)) > 0,
              f"{len(reader.ticks(first[0], since=mark))} ticks after it")

        print("\nadd and remove on the open stream:")
        added = client.stream_instruments(stream_id, add=later, url=url)
        check("an instrument is added", all(i.get("watching") for i in added), json.dumps(added))
        mark = time.time()
        got = wait_for(lambda: reader.ticks(later[0], since=mark), args.seconds)
        check(f"{names[later[0]]}: its ticks arrive", bool(got), f"{len(got)} ticks")
        health = client.health(url=url).get("stream") or {}
        check("health shows the reader and its instruments",
              health.get("readers") == 1 and sorted(health.get("instruments") or []) == sorted(ids),
              json.dumps(health))
        client.stream_instruments(stream_id, remove=first[:1], url=url)
        time.sleep(2)
        mark = time.time()
        time.sleep(min(args.seconds, 8))
        check(f"{names[first[0]]}: removed, its ticks stop", not reader.ticks(first[0], since=mark),
              f"{len(reader.ticks(first[0], since=mark))} ticks after the removal")
        refused = client.stream_instruments(stream_id, add=[999999999], url=url)
        check("an unknown instrument is refused with a reason", bool(refused and refused[0].get("error")),
              json.dumps(refused))

        print("\na stream with no instruments:")
        idle = Reader(url, [])
        idle.start()
        beat = wait_for(lambda: idle.of("heartbeat"), 12)
        check("it gets heartbeats", bool(beat), idle.error or "")
        check("and no ticks", not idle.of("tick"))

        print("\nthe action log:")
        db = sqlite3.connect(f"file:{os.path.join(state, 'broker.db')}?mode=ro", uri=True)
        kinds = dict(db.execute("SELECT kind, COUNT(*) FROM actions GROUP BY kind").fetchall())
        db.close()
        total = len(reader.of("tick"))
        check("no tick was written to it", "tick" not in kinds and "tick_error" not in kinds,
              f"{total} ticks streamed; log rows by kind: {kinds}")

        print("\nclosing:")
        reader.stop.set()
        idle.stop.set()
        reader.join(15)
        idle.join(15)
        released = wait_for(lambda: (client.health(url=url).get("stream") or {}) ==
                            {"readers": 0, "instruments": []}, 20, every=0.5)
        check("the subscriptions are given back when the readers go", bool(released),
              json.dumps(client.health(url=url).get("stream")))
        check("the readers ended without an error", reader.error is None and idle.error is None,
              f"{reader.error} / {idle.error}")
    finally:
        daemon.terminate()
        try:
            daemon.wait(20)
        except subprocess.TimeoutExpired:
            daemon.kill()
        log.close()
        with open(log_path) as f:
            tail = f.read()[-3000:]
        if tail.strip():
            print(f"\n== the daemon's log\n{tail}")
        shutil.rmtree(home, ignore_errors=True)
        print(f"\n{'ALL PASS' if not FAILED else f'{FAILED} FAILED'}")


if __name__ == "__main__":
    main()
    sys.exit(1 if FAILED else 0)
