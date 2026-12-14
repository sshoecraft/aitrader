#!/usr/bin/env python3
"""Record a stretch of the broker daemon's tick stream, for the offline tests.

    bash scripts/run-in-image tests/control_record.py --seconds 90 > tests/data/ticks-<date>.jsonl

Read-only. It starts a broker daemon of its own (as tests/control_paper.py
does: a temporary home, spare client ids, a spare port), watches SYMBOLs (SPY
and the scanner's top two % gainers under $20 when none are named) and writes
every stream event to stdout, one JSON object a line; everything else goes to
stderr. The first line says what was recorded and maps instrument ids to
symbols.

tests/control_offline.py replays such a file through the condition and fact
code, so what it checks is checked on the market's own ticks.
"""

import argparse
import json
import os
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aitrader.broker import BrokerError  # noqa: E402
from aitrader.broker import client as broker  # noqa: E402
from control_paper import Stack, wait_for  # noqa: E402


def say(*a):
    print(*a, file=sys.stderr, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--host", default="192.168.1.166")
    p.add_argument("--port", type=int, default=4004)
    p.add_argument("--trader-id", type=int, default=94)
    p.add_argument("--dashboard-id", type=int, default=95)
    p.add_argument("--listen", type=int, default=2598)
    p.add_argument("--seconds", type=float, default=90.0)
    p.add_argument("symbols", nargs="*")
    args = p.parse_args()

    s = Stack(args)
    s.start("broker", "aitrader.broker.daemon")
    try:
        def healthy():
            try:
                return broker.health(url=s.burl).get("healthy")
            except BrokerError:
                return False
        if not wait_for(healthy, 60, every=0.5):
            say("the broker daemon did not start")
            return 1
        specs = [{"symbol": x.upper()} for x in args.symbols]
        if not specs:
            hits = broker.call("scanner", {"scan_code": "TOP_PERC_GAIN", "instrument": "STK",
                                           "location": "STK.US.MAJOR", "rows": 2, "above_price": 1.0,
                                           "below_price": 20.0, "above_volume": 100000}, url=s.burl)
            specs = [{"symbol": "SPY"}] + [{"instrument_id": h["contract"]["instrument_id"]} for h in hits]
        rows = broker.call("quote", {"contracts": specs}, url=s.burl)
        names = {r["contract"]["instrument_id"]: r["contract"].get("symbol") for r in rows}
        say(f"recording {list(names.values())} for {args.seconds:g} s")
        print(json.dumps({"kind": "meta", "recorded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                          "backend": "ibkr", "gateway_port": args.port, "seconds": args.seconds,
                          "instruments": {str(k): v for k, v in names.items()}}))
        deadline = time.time() + args.seconds
        count = 0
        for event in broker.stream(list(names), url=s.burl):
            print(json.dumps(event))
            count += event.get("kind") == "tick"
            if time.time() >= deadline:
                break
        say(f"{count} ticks")
        return 0
    finally:
        s.close(out=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
