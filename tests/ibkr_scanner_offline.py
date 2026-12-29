#!/usr/bin/env python3
"""A market scan leaves nothing behind in the connection, however it ends. The
library's own bookkeeping is used, with IBKR's answers played by hand.

    python3 tests/ibkr_scanner_offline.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ib_async import IB, Contract, ContractDetails

from aitrader.broker.backends import ibkr

FAILED = []


def check(name, got, wanted):
    good = got == wanted
    print(f"{'ok  ' if good else 'FAIL'} {name}" + ("" if good else f": got {got!r}, wanted {wanted!r}"))
    if not good:
        FAILED.append(name)


def held(ib):
    w = ib.wrapper
    return len(w.reqId2Subscriber), len(w._reqId2Contract), len(w._results), len(w._futures)


async def scans(mode, count):
    """(the answers, what the connection holds after, the cancels sent)."""
    ib, cancelled, ids = IB(), [], iter(range(1, 10000))

    def ask(req_id, *rest):
        def answer():
            for rank in range(3):
                contract = Contract(conId=100 + rank, symbol=f"S{rank}", secType="STK", currency="USD")
                ib.wrapper.scannerData(req_id, rank, ContractDetails(contract=contract), "", "", "", "")
            if mode == "answered":
                ib.wrapper.scannerDataEnd(req_id)
        asyncio.get_running_loop().call_soon(answer)
    ib.client.getReqId = lambda: next(ids)
    ib.client.reqScannerSubscription = ask
    ib.client.cancelScannerSubscription = cancelled.append
    ib.isConnected = lambda: mode != "gone"

    async def call(conn, go):
        return await asyncio.wait_for(go(ib), 5 if mode == "answered" else 0.02)
    kept, ibkr.call = ibkr.call, call
    out = []
    try:
        for n in range(count):
            try:
                out.append(await ibkr.scanner(None, "TOP_PERC_GAIN"))
            except asyncio.TimeoutError:
                out.append(None)
    finally:
        ibkr.call = kept
    return out, held(ib), len(cancelled)


out, left, cancels = asyncio.run(scans("answered", 200))
check("each scan gives its rows, in order", [[r["contract"]["symbol"] for r in rows] for rows in out], [["S0", "S1", "S2"]] * 200)
check("200 scans leave nothing behind", left, (0, 0, 0, 0))
check("each is cancelled at IBKR", cancels, 200)
out, left, cancels = asyncio.run(scans("silent", 5))
check("a scan never answered leaves nothing behind", (out, left, cancels), ([None] * 5, (0, 0, 0, 0), 5))
out, left, cancels = asyncio.run(scans("gone", 5))
check("nor one whose connection is gone, and nothing is sent on it", (left, cancels), ((0, 0, 0, 0), 0))
print(f"{len(FAILED)} failed" if FAILED else "all passed")
sys.exit(1 if FAILED else 0)
