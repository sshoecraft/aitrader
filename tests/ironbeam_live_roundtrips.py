#!/usr/bin/env python3
"""Round trips of one MES contract on Ironbeam's LIVE environment: buy 1 at
market, sell 1 at market, N times (5 by default).

Why: Ironbeam's API (live and demo) is free only for an account that keeps
$1,000 and trades at least 5 contracts a month; below that it offers a
read-only plan at $249 a month (Ironbeam support's answer, 2026-12-14). The
owner asked for five quick round trips on the live account to meet the
month's minimum. Five round trips are five contracts bought and five sold,
which meets the minimum however Ironbeam counts a round turn.

    AITRADER_RUN_ARGS="-v $HOME/.config/aitrader/ironbeam-live.key:/run/live.key:ro" \
        bash scripts/run-in-image tests/ironbeam_live_roundtrips.py \
        --username LIVE_USERNAME --key-file /run/live.key [--dry-run] [--count 5]

(run-in-image, because the Mac's Docker VM does not see /src; it sends the
tree on stdin, so the key comes from a file mounted read-only.)

The live API key is read from --key-file (a file only its owner can read) or
else stdin; never from secrets.toml (that holds the demo key) and never from
the command line. The username must be given: a key
is tied to one username, the demo username with the live key is refused, and
a refused sign-in retried is quarantined by Ironbeam within seconds. So this
signs in ONCE and stops if refused.

Guards, each a stop before anything is placed:
  - the live host, or nothing;
  - no position and no working order already in the chosen MES contract
    (this script must not touch the trader's own trading, or the owner's);
  - the market open for the contract and a two-sided quote no wider than
    two ticks (0.50), where the account's data gives a quote at all.
The contract is the MES month with the most volume today (the curve's front
month rolls before it expires). Each order is a 1-lot DAY market order; the
next is sent only once the last has filled (position read back from
Ironbeam). An order not filled within 30 s ends the run: nothing further is
placed, and the position left is printed so a person can act on it.
"""

import argparse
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

ROOT = "MES"
TICK = 0.25
MAX_SPREAD = 2 * TICK
FILL_WAIT_SEC = 30.0
ORDER_REF = "fee-minimum"
EVENTS = []


def emit(kind, data):
    EVENTS.append((time.strftime("%H:%M:%S"), kind, data))


def show(label, value):
    text = json.dumps(value, default=str)
    print(f"\n== {label}\n{text[:1500]}{' ...' if len(text) > 1500 else ''}", flush=True)


def wait_for_position(symbol, target):
    """Poll Ironbeam's positions until `symbol` is at `target`, or FILL_WAIT_SEC passes. Returns the last read."""
    deadline = time.monotonic() + FILL_WAIT_SEC
    now = ib.held(symbol)
    while now != target and time.monotonic() < deadline:
        time.sleep(0.5)
        now = ib.held(symbol)
    return now


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--username", required=True, help="the LIVE account's API username")
    parser.add_argument("--count", type=int, default=5, help="round trips (default 5)")
    parser.add_argument("--dry-run", action="store_true", help="sign in, choose the contract, check; place nothing")
    parser.add_argument("--key-file", help="file holding the live API key (else stdin)")
    args = parser.parse_args()
    if not 1 <= args.count <= 10:
        raise SystemExit("--count must be 1..10")
    if args.key_file:
        if os.stat(args.key_file).st_mode & 0o077:
            raise SystemExit(f"{args.key_file} is readable by others; chmod 600 it first")
        with open(args.key_file, encoding="utf-8") as fh:
            key = fh.read().strip()
    else:
        key = sys.stdin.read().strip()
    if not key:
        raise SystemExit("no live API key on stdin")

    ib.load_keys = lambda path=ib.SECRETS_PATH: (args.username, key, None)
    state = tempfile.mkdtemp(prefix="ironbeam-live-rt-")
    backend = ib.Backend({"environment": "live", "roles": {"trader": 30, "dashboard": 80},
                          "commission_per_contract": {}}, state, emit)
    if ib.SESSION.host != ib.HOSTS["live"]:
        raise SystemExit("not the live environment; refusing")
    conn = backend.connection("trader")

    def call(tool, **kwargs):
        return asyncio.run(ib.TOOLS[tool](conn, **kwargs))

    try:
        token = ib.SESSION.sign_in()
    except Exception as exc:                # noqa: BLE001 -- one attempt, reported, never retried
        print(f"sign-in refused: {type(exc).__name__}: {exc}\nstopping; not retrying (Ironbeam quarantines retries)")
        return 1
    if not token:
        print("sign-in returned no token; stopping, not retrying")
        return 1
    print("signed in to the live environment", flush=True)
    threading.Thread(target=ib.STREAM.run, daemon=True).start()
    started = dt.datetime.now(dt.timezone.utc)
    symbol = None

    try:
        account = call("account")
        show("account (before)", {k: account.get(k) for k in ("summary", "pnl") if k in account})
        curve = call("contract_details", contract={"symbol": ROOT}, limit=2)
        names = [row["contract"]["exch_sym"] for row in curve]
        quotes = call("quote", contracts=[{"exch_sym": n} for n in names])
        show("quotes", quotes)
        by_volume = sorted(((q.get("volume") or 0, q["contract"]["exch_sym"]) for q in quotes if "contract" in q),
                           reverse=True)
        if not by_volume or not by_volume[0][0]:
            print("\nno volume in either quote, so the active month cannot be told; stopping")
            return 1
        symbol = by_volume[0][1]
        q = next(x for x in quotes if x["contract"]["exch_sym"] == symbol)
        print(f"\ncontract: {symbol} (volume {by_volume[0][0]})", flush=True)

        status = call("market_status", contracts=[{"exch_sym": symbol}])
        show("market_status", status)
        if not (status and status[0].get("open_now")):
            print("\nthe market is not open for this contract; stopping")
            return 1
        bid, ask = q.get("bid"), q.get("ask")
        if bid is None or ask is None:
            print("\nno two-sided quote (the live login may have no real-time data); stopping before a blind market order")
            return 1
        if ask - bid > MAX_SPREAD + 1e-9:
            print(f"\nspread {ask - bid:.2f} is wider than {MAX_SPREAD:.2f}; stopping")
            return 1

        before = ib.held(symbol)
        working = [o for o in call("open_orders", all_clients=True)
                   if (o.get("contract") or {}).get("exch_sym") == symbol]
        show("position and working orders in it (before)", {"position": before, "working": working})
        if before != 0 or working:
            print("\nthere is already a position or a working order in this contract; stopping so nothing of it is touched")
            return 1

        if args.dry_run:
            print(f"\ndry run: would do {args.count} round trips of 1 {symbol} at market; placed nothing")
            return 0

        done = 0
        for n in range(1, args.count + 1):
            for action, target in (("BUY", 1.0), ("SELL", 0.0)):
                order = call("place_order", contract={"exch_sym": symbol}, action=action, quantity=1,
                             order_type="MKT", tif="DAY", order_ref=ORDER_REF)
                print(f"round trip {n}: {action} 1 {symbol} MKT -> order {order.get('order_id')} {order.get('status')}",
                      flush=True)
                now = wait_for_position(symbol, target)
                if now != target:
                    print(f"\n!! round trip {n}: {action} not filled within {FILL_WAIT_SEC:.0f} s; position in "
                          f"{symbol} is {now}. Stopping; nothing else will be placed. Check the account now.")
                    show("open orders", call("open_orders", all_clients=True))
                    return 2
            done += 1
        print(f"\n{done} round trips done; position in {symbol}: {ib.held(symbol)}", flush=True)
    except BrokerError as exc:
        print(f"\nbroker refused: {exc}\nposition now: {ib.held(symbol) if symbol else 'unknown'}")
        return 2
    finally:
        try:
            fills = call("executions", since=started.strftime("%Y%m%d %H:%M:%S"))
            show(f"fills since {started.isoformat(timespec='seconds')} ({len(fills)})",
                 [{k: f.get(k) for k in ("time", "side", "shares", "price", "realized_pnl", "commission")}
                  for f in fills])
            account = call("account")
            show("account (after)", {k: account.get(k) for k in ("summary", "pnl") if k in account})
        except Exception as exc:            # noqa: BLE001 -- the report must not hide the run's own outcome
            print(f"\ncould not read fills/account afterwards: {exc}")
        backend.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
