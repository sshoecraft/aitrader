#!/usr/bin/env python3
"""Does the trade stream make the backend forget who owns a bracket's legs?

    python3 tests/alpaca_bracket_owner_probe.py --keys FILE [--symbol F]

On a PAPER account: one bracket whose entry is a BUY LMT far under the
market (nothing fills), with the trade stream running as in the daemon.
Printed, for each leg: the owner the backend has cached (`tags`), the parent
it has recorded (`legs.parents`), and the order_status events the stream
pushed for it, in arrival order, with the owner each carried. Then the
bracket is cancelled.

The question it answers: a leg's client_order_id is Alpaca's, not this
broker's tag, so a leg is known as ours only through its entry. If the
stream's event for a leg is handled before the placement answer has recorded
the legs, the leg's owner is looked up with no parent known, found to be
nobody, and that None is cached.
"""

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker.backends import alpaca  # noqa: E402

EVENTS = []


def keys_from(path):
    with open(path, "rb") as f:
        data = tomllib.load(f)
    section = data.get("alpaca") or {}
    key = section.get("api_key") or data.get("alpaca_api_key")
    secret = section.get("secret_key") or data.get("alpaca_secret_key")
    if not key or not secret:
        raise SystemExit(f"{path} holds no Alpaca keys in a known shape")
    return str(key), str(secret)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keys", required=True)
    parser.add_argument("--symbol", default="F")
    parser.add_argument("--market", action="store_true",
                        help="enter at market (one share bought, then closed) instead of a far limit")
    args = parser.parse_args()
    key, secret = keys_from(os.path.expanduser(args.keys))
    alpaca.load_keys = lambda path=alpaca.SECRETS_PATH: (key, secret)
    backend = alpaca.Backend({"environment": "paper", "roles": {"trader": 30, "dashboard": 80}},
                             tempfile.mkdtemp(prefix="alpaca-bracket-"),
                             lambda k, d: EVENTS.append((time.time(), k, d)))
    if backend.host != alpaca.TRADING_HOSTS["paper"]:
        raise SystemExit("not the paper endpoint; refusing")
    backend.start()
    time.sleep(3)

    def call(tool, **kw):
        return asyncio.run(backend.call_tool("trader", tool, kw))

    last = call("quote", contracts=[{"symbol": args.symbol}])[0].get("last")
    far = round(last * 0.5, 2)
    sent = time.time()
    if args.market:
        b = call("place_bracket_order", contract={"symbol": args.symbol}, action="BUY", quantity=1,
                 entry_type="MKT", take_profit=round(last * 1.3, 2), stop_loss=round(last * 0.8, 2), tif="DAY",
                 order_ref="probe-bkt")
    else:
        b = call("place_bracket_order", contract={"symbol": args.symbol}, action="BUY", quantity=1,
                 entry_type="LMT", limit_price=far, take_profit=round(last * 1.3, 2),
                 stop_loss=round(far * 0.9, 2), tif="DAY", order_ref="probe-bkt")
    answered = time.time()
    time.sleep(3)
    entry = b["entry"]["perm_id"]
    legs = [b[k]["perm_id"] for k in ("take_profit", "stop_loss") if k in b]
    print(f"placement answered {answered - sent:.2f} s after sending")
    for leg in legs:
        print(f"\nleg {leg}: cached owner {backend.tags.get(leg, '<not cached>')}, "
              f"recorded parent {backend.legs.parents.get(leg)}")
        for at, kind, d in EVENTS:
            o = d.get("order") or {}
            if kind == "order_status" and o.get("perm_id") == leg:
                when = "before" if at < answered else "after"
                print(f"  event {at - sent:+.2f} s ({when} the answer): {o.get('ib_status')}, "
                      f"client_id {o.get('client_id')}, order_ref {o.get('order_ref')}")
        print(f"  get_order now: {json.dumps({k: call('get_order', perm_id=leg).get(k) for k in ('client_id', 'order_ref', 'parent_id', 'mine', 'ib_status')})}")
    if args.market:
        print(f"\nclose: {json.dumps(call('close_position', contract={'symbol': args.symbol}).get('cancelled_own_orders'))}")
        time.sleep(3)
        print(f"position left: {[p['position'] for p in call('positions') if p['contract'].get('alpaca_symbol') == args.symbol.upper()]}")
        for leg in legs:
            print(f"leg {leg} now {call('get_order', perm_id=leg).get('ib_status')}")
    else:
        print(f"\ncancel entry: {call('cancel_order', perm_id=entry).get('status')}")
    backend.stop()


if __name__ == "__main__":
    main()
