#!/usr/bin/env python3
"""A warned order is a LIVE order, and must never read as a failed one.

    python3 tests/order_status_settling.py

Four defects, one incident. On 2026-09-04 three protective stops on a futures
position came back `validationerror` and the position was closed rather than
carried, because nothing in the stack could tell a warning from a rejection:

1. Every order path slept a fixed 2s and sampled `orderStatus` as final.
   ib_async documents the sequence "PreSubmitted -> ValidationError ->
   Submitted (if it can be ignored automatically), so order is still live" —
   two seconds lands in the middle of it.
2. `normalize_order` handed `validationerror` back as the order's state. The
   constitution's status vocabulary has no entry for it, so it can only be read
   as "not protection".
3. `get_orders(status="open")` and the dashboard's `OPEN_ORDER_STATUSES` matched
   a hand-maintained list that omitted it — so such an order was invisible to
   the agent's own protection check.
4. No log handler existed anywhere, so IBKR's stated reason was unrecoverable.

No IBKR connection and no network: drives the real functions against trade stubs.
"""

import asyncio
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.brokers import ibkr as K                      # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


class Status:
    def __init__(self, status, permId=1, filled=0.0, avg=0.0):
        self.status, self.permId = status, permId
        self.filled, self.avgFillPrice = filled, avg


class LogEntry:
    def __init__(self, code=0, msg="", t="T"):
        self.errorCode, self.message, self.time = code, msg, t


class Trade:
    """Shaped like an ib_async Trade, with a scripted status sequence."""

    def __init__(self, sequence, log=None, active=True):
        self.sequence = list(sequence)
        self.orderStatus = Status(self.sequence.pop(0))
        self.log = log or []
        self.active = active

    def advance(self):
        if self.sequence:
            self.orderStatus.status = self.sequence.pop(0)

    def isActive(self):
        return self.active


class Broker:
    """Just enough of IBKRBroker to drive settle() unbound."""
    SETTLE_TIMEOUT = K.IBKRBroker.SETTLE_TIMEOUT
    SETTLE_POLL = 0.01          # keep the test fast; the logic is identical

    check_rejected = K.IBKRBroker.check_rejected
    settle = K.IBKRBroker.settle


async def drive(trade, advance_after=0.03):
    """Run settle() while the trade transitions underneath it, as IBKR does."""
    async def transition():
        await asyncio.sleep(advance_after)
        trade.advance()
    await asyncio.gather(Broker().settle(trade), transition())
    return trade


def main():
    print("\nthe documented IBKR sequence — a warning is passed THROUGH:")
    t = Trade(["PendingSubmit", "ValidationError", "Submitted"])
    check("validationerror is classed transient",
          "validationerror" in K.TRANSIENT_STATUSES)
    check("pendingsubmit is classed transient",
          "pendingsubmit" in K.TRANSIENT_STATUSES)
    check("presubmitted is NOT — a resting stop lives there",
          "presubmitted" not in K.TRANSIENT_STATUSES)
    check("submitted is NOT", "submitted" not in K.TRANSIENT_STATUSES)

    print("\nsettle() waits the transition out instead of sampling it:")
    t = Trade(["PendingSubmit", "Submitted"])
    asyncio.run(drive(t))
    check("ends on the settled status", t.orderStatus.status == "Submitted",
          t.orderStatus.status)

    t2 = Trade(["ValidationError", "Submitted"])
    asyncio.run(drive(t2))
    check("a warned order settles to its real state",
          t2.orderStatus.status == "Submitted", t2.orderStatus.status)

    print("\nsettle() still raises on a REAL rejection:")
    t3 = Trade(["Cancelled"], log=[LogEntry(201, "Order rejected - reason:margin")])
    try:
        asyncio.run(Broker().settle(t3))
        check("cancelled raises", False, "no exception")
    except RuntimeError as exc:
        check("cancelled raises", True)
        check("and carries IBKR's reason", "margin" in str(exc), str(exc)[:60])

    print("\nsettle() cannot block an order path forever:")
    stuck = Trade(["ValidationError"])          # never advances
    b = Broker()
    b.SETTLE_TIMEOUT = 0.05
    import time as _t
    t0 = _t.monotonic()
    asyncio.run(b.settle(stuck))
    took = _t.monotonic() - t0
    check("gives up at the timeout", took < 1.0, f"{took:.3f}s")
    check("and reports what it has, without raising",
          stuck.orderStatus.status == "ValidationError")

    print("\norder_status() — the agent never sees a word it has no meaning for:")
    live = Trade(["ValidationError"], active=True)
    dead = Trade(["ValidationError"], active=False)
    check("a LIVE warned order reads as working",
          K.order_status(live) == K.WARNED_LIVE_STATUS, K.order_status(live))
    check("and that word is one the constitution knows",
          K.WARNED_LIVE_STATUS in ("presubmitted", "submitted"))
    check("a DEAD warned order reads as inactive",
          K.order_status(dead) == "inactive", K.order_status(dead))
    check("an ordinary status passes through untouched",
          K.order_status(Trade(["Filled"])) == "filled")

    class Exploding(Trade):
        def isActive(self):
            raise RuntimeError("broker feed died")

    boom = Exploding(["ValidationError"])
    check("a raising isActive() never propagates on an order path",
          K.order_status(boom) == "inactive", K.order_status(boom))
    check("and fails toward 'not protection', which prompts a re-check",
          K.order_status(boom) != K.WARNED_LIVE_STATUS)

    print("\nthe dashboard can no longer hide a live order either:")
    from aitrader.api import OPEN_ORDER_STATUSES
    check("validationerror counts as open", "validationerror" in OPEN_ORDER_STATUSES)

    print("\nthe open-order filter asks the trade, not a word list:")
    src = open(os.path.join(REPO, "aitrader/brokers/ibkr.py"), encoding="utf-8").read()
    check("get_orders calls isActive()", "t.isActive()" in src)
    check("no order path still samples a fixed 2s",
          "await asyncio.sleep(2)\n            self.check_rejected" not in src
          and "await asyncio.sleep(2)\n        self.check_rejected" not in src)
    check("every placement settles instead", src.count("await self.settle(") >= 10,
          f"{src.count('await self.settle(')} sites")
    check("the raw broker word is preserved, not discarded",
          '"broker_status"' in src)

    print("\nlogging exists at all now:")
    from aitrader import logsetup
    check("a setup() is exposed", callable(logsetup.setup))
    check("it rotates rather than growing forever", logsetup.MAX_BYTES > 0)
    check("ib_async's own logger is captured",
          "ib_async" in logsetup.ALWAYS_CAPTURE)
    for entry in ("aitrader/mcp/broker_server.py", "aitrader/mcp/journal_server.py",
                  "aitrader/mcp/scheduler_server.py", "aitrader/api.py"):
        text = open(os.path.join(REPO, entry), encoding="utf-8").read()
        check(f"{os.path.basename(entry)} calls setup_logging", "setup_logging(" in text)
    from aitrader.config import DEFAULTS
    check("log_level is a settable flat key", "log_level" in DEFAULTS)

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
