#!/usr/bin/env python3
"""get_order on the IBKR backend, reading only, on a Gateway's own client id.

    bash scripts/run-in-image tests/ibkr_get_order_probe.py --host 192.168.1.166 --port 4004 --client-id 77

Connects one role ("trader") on the client id given, which must be one no
other program on the login uses, and places, modifies and cancels nothing.
From today's completed orders it takes up to three perm ids and looks each
up through `get_order`; then the newest open order's, if any; then an id
IBKR cannot have, which must be refused. Each answer must name the same
perm_id it was asked for.
"""

import argparse
import asyncio
import json
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError  # noqa: E402
from aitrader.broker.backends import ibkr  # noqa: E402

FAILED = []


def check(label, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {label}{(': ' + str(detail)[:220]) if detail else ''}", flush=True)
    if not ok:
        FAILED.append(label)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--client-id", type=int, required=True)
    args = parser.parse_args()
    backend = ibkr.Backend({"host": args.host, "port": args.port, "jts_ini": "/nonexistent/jts.ini",
                            "market_data_type": 3, "roles": {"trader": args.client_id}},
                           tempfile.mkdtemp(prefix="ibkr-get-order-"), lambda kind, data: None)
    backend.start()

    def call(tool, **kw):
        return asyncio.run(backend.call_tool("trader", tool, kw))

    try:
        done = call("completed_orders", limit=50)
        working = call("open_orders", all_clients=True)
        print(f"completed today: {len(done)}; open: {len(working)}")
        picks = [o for o in done if o.get("perm_id")][-3:] + [o for o in working if o.get("perm_id")][-1:]
        if not picks:
            print("no order today to look up; only the refusal is checked")
        for o in picks:
            got = call("get_order", perm_id=o["perm_id"])
            check(f"get_order perm_id {o['perm_id']} ({o.get('status')})",
                  str(got.get("perm_id")) == str(o["perm_id"]) and got.get("status") == o.get("status"),
                  json.dumps({k: got.get(k) for k in ("perm_id", "status", "action", "quantity", "order_ref",
                                                      "mine")}))
        try:
            call("get_order", perm_id=1)
            check("an id IBKR cannot have is refused", False, "it was answered")
        except BrokerError as exc:
            check("an id IBKR cannot have is refused", True, exc)
        try:
            call("get_order", perm_id="5a65ccf1-04e1")
            check("a non-numeric id is refused", False, "it was answered")
        except BrokerError as exc:
            check("a non-numeric id is refused", True, exc)
    finally:
        backend.stop()
    print(f"\n{'FAILED: ' + ', '.join(FAILED) if FAILED else 'all checks passed'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
