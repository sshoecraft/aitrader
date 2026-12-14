#!/usr/bin/env python3
"""Alpaca's own view of orders on a PAPER account, next to the backend's.

    python3 tests/alpaca_paper_inspect.py --keys FILE [--order ID ...] [--open]
                                          [--close SYMBOL --tif GTC]

For diagnosing the backend's order handling: each --order is printed as
Alpaca returns it (GET /v2/orders/{id}?nested=true) and as the backend's
get_order answers it; --open prints Alpaca's open-orders listing (nested) and
the backend's open_orders. --close closes one position through the backend's
close_position (the only thing this places), and --cancel-raw cancels an
order straight at Alpaca whoever placed it, for cleaning up after a test
that stopped half way. The environment is fixed to paper.
"""

import argparse
import asyncio
import json
import os
import sys
import tempfile
import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker.backends import alpaca  # noqa: E402

RAW_KEYS = ("id", "client_order_id", "symbol", "side", "type", "order_class", "status", "qty", "filled_qty",
            "limit_price", "stop_price", "trail_price", "trail_percent", "hwm", "time_in_force", "replaces",
            "replaced_by")


def keys_from(path):
    with open(path, "rb") as f:
        data = tomllib.load(f)
    section = data.get("alpaca") or {}
    key = section.get("api_key") or data.get("alpaca_api_key")
    secret = section.get("secret_key") or data.get("alpaca_secret_key")
    if not key or not secret:
        raise SystemExit(f"{path} holds no Alpaca keys in a known shape")
    return str(key), str(secret)


def raw(o):
    out = {k: o.get(k) for k in RAW_KEYS if o.get(k) is not None}
    if o.get("legs"):
        out["legs"] = [raw(leg) for leg in o["legs"]]
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keys", required=True)
    parser.add_argument("--order", action="append", default=[])
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--close")
    parser.add_argument("--tif", default="DAY")
    parser.add_argument("--cancel-raw", action="append", default=[],
                        help="cancel an order straight at Alpaca, whoever placed it (cleanup of a test's leftovers)")
    args = parser.parse_args()
    key, secret = keys_from(os.path.expanduser(args.keys))
    alpaca.load_keys = lambda path=alpaca.SECRETS_PATH: (key, secret)
    backend = alpaca.Backend({"environment": "paper", "roles": {"trader": 30, "dashboard": 80}},
                             tempfile.mkdtemp(prefix="alpaca-inspect-"), lambda k, d: None)
    if backend.host != alpaca.TRADING_HOSTS["paper"]:
        raise SystemExit("not the paper endpoint; refusing")

    def call(tool, **kw):
        return asyncio.run(backend.call_tool("trader", tool, kw))

    for oid in args.cancel_raw:
        backend.session.trading("DELETE", f"/orders/{oid}", missing_ok=True)
        print(f"cancel sent: {oid}")
    if args.cancel_raw:
        backend.wait_ended(args.cancel_raw, 5.0)
    for oid in args.order:
        o = backend.session.trading("GET", f"/orders/{oid}", {"nested": "true"}, missing_ok=True)
        print(f"\n== {oid}\nalpaca:  {json.dumps(raw(o or {}))}")
        print(f"backend: {json.dumps(call('get_order', perm_id=oid), default=str)}")
    if args.open:
        rows = backend.session.trading("GET", "/orders", {"status": "open", "nested": "true", "limit": 500}) or []
        print("\n== open orders, alpaca")
        for o in rows:
            print(json.dumps(raw(o)))
        print("\n== open orders, backend")
        for o in call("open_orders"):
            print(json.dumps({k: o.get(k) for k in ("perm_id", "parent_id", "status", "ib_status", "order_type",
                                                    "order_ref", "mine")}))
    if args.close:
        print(json.dumps(call("close_position", contract={"symbol": args.close}, tif=args.tif), default=str))


if __name__ == "__main__":
    main()
