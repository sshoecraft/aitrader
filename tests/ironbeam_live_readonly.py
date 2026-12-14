#!/usr/bin/env python3
"""Read-only check of the Ironbeam backend against Ironbeam's LIVE environment.

    printf '%s' "$KEY" | docker run --rm -i --network host -v /src/aitrader:/src:ro \
        -v ~/.config/aitrader/secrets.toml:/home/aitrader/.config/aitrader/secrets.toml:ro \
        aitrader:latest python3 /src/tests/ironbeam_live_readonly.py [--username NAME] [ROOT]

The live API key is read from stdin, so a demo key in secrets.toml stays
where it is and the live key never appears on a command line. The username
is --username, or else secrets.toml [ironbeam] username (with its password,
if any). ROOT is the future to look at (MES by default).

This places, modifies and cancels nothing: only tools that read are callable
here, and anything else is refused before it reaches Ironbeam. It settles:
  - does the live key sign in, and which accounts does it list?
  - balance, positions, open orders and fills on the real account;
  - are quotes and bars REAL-TIME? Each is timed against the clock: a quote
    or last bar some ten minutes old while the market trades is the delayed
    feed, and the trader must not run on it.
"""

import asyncio
import datetime as dt
import json
import os
import sys
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError  # noqa: E402
from aitrader.broker.backends import ironbeam as ib  # noqa: E402

READS = {"status", "account", "positions", "search_symbols", "contract_details", "market_status",
         "get_market_schedule", "quote", "depth", "bars", "preview_order", "open_orders",
         "completed_orders", "executions"}
EVENTS = []


def emit(kind, data):
    EVENTS.append((time.strftime("%H:%M:%S"), kind, data))


def show(label, value):
    text = json.dumps(value, default=str)
    print(f"\n== {label}\n{text[:1500]}{' ...' if len(text) > 1500 else ''}")


def step(label, fn):
    try:
        value = fn()
        show(label, value)
        return value
    except BrokerError as exc:
        print(f"\n== {label}\nREFUSED: {exc}")
    except Exception as exc:
        print(f"\n== {label}\nFAILED: {type(exc).__name__}: {exc}")
    return None


def age_sec(stamp):
    """Seconds between an ISO time and now, or None."""
    if not stamp:
        return None
    try:
        t = dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return round((dt.datetime.now(dt.timezone.utc) - t).total_seconds(), 1)


def main():
    args = sys.argv[1:]
    username = password = None
    if "--username" in args:
        at = args.index("--username")
        username = args[at + 1]
        del args[at:at + 2]
    root = (args[0] if args else "MES").upper()
    key = sys.stdin.read().strip()
    if not key:
        raise SystemExit("no live API key on stdin")
    if not username:
        # The password in secrets.toml belongs to its username; it is sent
        # only with that username, never with one given here.
        username, demo_key, password = ib.load_keys()
    ib.load_keys = lambda path=ib.SECRETS_PATH: (username, key, password)
    state = tempfile.mkdtemp(prefix="ironbeam-live-")
    backend = ib.Backend({"environment": "live", "roles": {"trader": 30, "dashboard": 80},
                          "commission_per_contract": {}}, state, emit)
    if ib.SESSION.host != ib.HOSTS["live"]:
        raise SystemExit("not the live environment; refusing")
    conn = backend.connection("dashboard")

    def call(tool, **kwargs):
        if tool not in READS:
            raise SystemExit(f"{tool} is not a read; refusing")
        return asyncio.run(ib.TOOLS[tool](conn, **kwargs))

    if not step("sign-in (username + live API key)", lambda: {"token": bool(ib.SESSION.sign_in())}):
        print("\nsign-in refused; stopping before anything retries it")
        backend.stop()
        return 1
    step("accounts", lambda: {"count": len(ib.SESSION.load_accounts() or [])})
    threading.Thread(target=ib.STREAM.run, daemon=True).start()
    time.sleep(3)
    step("status", lambda: call("status"))
    step("account", lambda: call("account"))
    step("positions", lambda: call("positions"))
    step("open_orders", lambda: call("open_orders", all_clients=True))
    details = step(f"contract_details {root} curve", lambda: call("contract_details", contract={"symbol": root}, limit=3))
    front = details[0]["contract"]["exch_sym"] if details else None
    if not front:
        print("\nno contract to go on; stopping")
        backend.stop()
        return 1
    step(f"raw security definition {front}", lambda: ib.SESSION.definitions([front]).get(front))
    step("market_status", lambda: call("market_status", contracts=[{"exch_sym": front}]))
    for attempt in (1, 2):
        q = step(f"quote {front} (try {attempt})", lambda: call("quote", contracts=[{"exch_sym": front}]))
        if q and q[0].get("time"):
            break
        time.sleep(3)
    if q and q[0].get("time"):
        print(f"   quote time {q[0]['time']}  age {age_sec(q[0]['time'])} s")
    step(f"depth {front}", lambda: call("depth", contract={"exch_sym": front}, rows=5))
    b = step(f"bars {front} 1 D of 1 min", lambda: call("bars", contract={"exch_sym": front}, duration="1 D",
                                                       bar_size="1 min", max_bars=60))
    rows = (b or {}).get("bars") or []
    if rows:
        last = rows[-1]
        stamp = last.get("time") or last.get("date")
        print(f"   bars delivered: {b.get('count')}; last bar {stamp}  age {age_sec(stamp)} s")
    step(f"preview BUY 1 {front} MKT (margin only, places nothing)",
         lambda: call("preview_order", contract={"exch_sym": front}, action="BUY", quantity=1, order_type="MKT"))
    step("completed_orders", lambda: call("completed_orders", limit=10))
    step("executions (fills)", lambda: call("executions", since="20260101 00:00:00"))
    time.sleep(3)
    show(f"stream events seen ({len(EVENTS)})", EVENTS[-20:])
    print(f"\nstream ping age: {None if ib.STREAM.last_ping is None else round(time.time() - ib.STREAM.last_ping, 1)} s"
          f"; now {dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}; state left in {state}")
    backend.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
