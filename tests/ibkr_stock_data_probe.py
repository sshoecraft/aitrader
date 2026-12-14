#!/usr/bin/env python3
"""Is an IB Gateway's stock data real-time, and how often does a quote update?

    docker --context colima-ib run --rm --network host -v ~/src/aitrader:/src:ro \\
        aitrader:latest python3 /src/tests/ibkr_stock_data_probe.py \\
        [--host H] [--port P] [--client-id N] [--below PRICE] [--watch SEC] [SYMBOL ...]

Read-only: it places, modifies and cancels nothing. Only the scanner, quotes
and market-data subscriptions are used, on a spare client id, so no other
program's connection is disturbed (a client id already held is refused and
the probe stops).

A control plane that acts on ticks is pointless on delayed data, so this
settles, for the stocks a small-cap desk would watch:

  - `data` per symbol: live, or delayed (IBKR's 15-minute feed, which is what
    an account without the exchange's subscription is given);
  - how many quote updates a held subscription delivers a second, and the
    longest silence, per symbol, over --watch seconds.

With no SYMBOL the names are the scanner's top % gainers under --below
dollars: the market's own list at this moment, not a remembered one.
"""

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError, ConnectionInUse  # noqa: E402
from aitrader.broker.backends import ibkr  # noqa: E402


def emit(kind, data):
    if kind == "connection":
        print(f"connection {data.get('state')} (client id {data.get('connection')})")


def show(label, value):
    text = json.dumps(value, default=str)
    print(f"\n== {label}\n{text[:3000]}{' ...' if len(text) > 3000 else ''}")


async def watch(conn, con_ids, seconds):
    """Hold a subscription to each contract for `seconds`; per contract the
    update count, the longest gap between updates, and the data type."""
    async def go(ib):
        contracts = [(await ibkr.resolve(ib, {"con_id": cid}))[0] for cid in con_ids]
        stats = {c.conId: {"symbol": c.symbol, "updates": 0, "first": None, "last": None, "longest_gap": 0.0}
                 for c in contracts}

        def on_pending(tickers):
            now = time.monotonic()
            for t in tickers:
                s = stats.get(t.contract.conId)
                if s is None:
                    continue
                if s["last"] is not None:
                    s["longest_gap"] = max(s["longest_gap"], now - s["last"])
                else:
                    s["first"] = now
                s["last"] = now
                s["updates"] += 1

        with ibkr.ErrorTrap(ib) as trap:
            started = time.monotonic()
            tickers = [ib.reqMktData(c, "", False, False) for c in contracts]
            ib.pendingTickersEvent += on_pending
            try:
                await asyncio.sleep(seconds)
            finally:
                ib.pendingTickersEvent -= on_pending
                for c in contracts:
                    try:
                        ib.cancelMktData(c)
                    except Exception:
                        pass
            out = []
            for t in tickers:
                s = stats[t.contract.conId]
                out.append({"symbol": s["symbol"],
                            "data": ibkr.DATA_TYPES.get(t.marketDataType, t.marketDataType),
                            "updates": s["updates"],
                            "per_sec": round(s["updates"] / seconds, 2),
                            "first_after_sec": None if s["first"] is None else round(s["first"] - started, 2),
                            "longest_gap_sec": round(s["longest_gap"], 2),
                            "errors": trap.by_con.get(t.contract.conId)})
            return out
    return await ibkr.call(conn, go, timeout=seconds + 60)


async def run(args):
    cfg = {"host": args.host, "port": args.port, "jts_ini": "~/Jts/jts.ini",
           # 3: live where the account is subscribed, delayed where it is not.
           # Each quote then says which it got.
           "market_data_type": 3, "crypto_exchange": "PAXOS", "roles": {"trader": args.client_id}}
    backend = ibkr.Backend(cfg, tempfile.mkdtemp(prefix="ibkr-probe-"), emit)
    try:
        backend.start()
    except ConnectionInUse as exc:
        print(f"client id {args.client_id} is held by another program: {exc}")
        return 2
    conn = backend.connection("trader")
    try:
        specs = [{"symbol": s.upper()} for s in args.symbols]
        if not specs:
            hits = await backend.call_tool("trader", "scanner", {
                "scan_code": "TOP_PERC_GAIN", "instrument": "STK", "location": "STK.US.MAJOR",
                "rows": args.rows, "above_price": 1.0, "below_price": args.below,
                "above_volume": 100000, "market_cap_above": None, "market_cap_below": None, "filters": None})
            show(f"scanner: top % gainers, $1 to ${args.below:g}, volume over 100,000", hits)
            specs = [{"con_id": h["contract"]["con_id"]} for h in hits if (h.get("contract") or {}).get("con_id")]
        if not specs:
            print("no symbols to quote")
            return 1
        asked = time.time()
        quotes = await backend.call_tool("trader", "quote", {"contracts": specs, "timeout_sec": 6.0})
        took = time.time() - asked
        print(f"\n== quote ({len(specs)} contracts, {took:.2f} s)")
        con_ids = []
        for q in quotes:
            c = q.get("contract") or {}
            if c.get("con_id") and not q.get("errors"):
                con_ids.append(c["con_id"])
            print(f"{c.get('symbol', '?'):<8} data={q.get('data')!s:<15} bid={q.get('bid')} ask={q.get('ask')} "
                  f"last={q.get('last')} volume={q.get('volume')} halted={q.get('halted')} "
                  f"time={q.get('time')} errors={q.get('errors')}")
        if args.watch > 0 and con_ids:
            rows = await watch(conn, con_ids, args.watch)
            print(f"\n== held subscriptions, {args.watch:g} s")
            for r in rows:
                print(f"{r['symbol']:<8} data={r['data']!s:<15} updates={r['updates']:<5} "
                      f"per_sec={r['per_sec']:<6} first_after={r['first_after_sec']} s "
                      f"longest_gap={r['longest_gap_sec']} s errors={r['errors']}")
        kinds = sorted({str(q.get("data")) for q in quotes if not q.get("errors")})
        print(f"\ndata kinds seen: {kinds}")
        return 0
    except BrokerError as exc:
        print(f"REFUSED: {exc}")
        return 1
    finally:
        backend.stop()


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--host", default="192.168.1.166")
    p.add_argument("--port", type=int, default=4004)
    p.add_argument("--client-id", type=int, default=93)
    p.add_argument("--below", type=float, default=20.0, help="scanner: price under this")
    p.add_argument("--rows", type=int, default=8, help="scanner: how many names")
    p.add_argument("--watch", type=float, default=30.0, help="seconds to hold subscriptions (0 = skip)")
    p.add_argument("symbols", nargs="*")
    sys.exit(asyncio.run(run(p.parse_args())))


if __name__ == "__main__":
    main()
