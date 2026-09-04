#!/usr/bin/env python3
"""A held futures contract must be orderable, or the position cannot be protected.

    python3 tests/futures_orderable_contract.py

`ib.positions()` returns contracts with conId, symbol, expiry, multiplier and
currency but **no `exchange`** — a position is not routed anywhere, so IBKR
supplies no routing destination. Passing one to `placeOrder` is rejected with
error 321, "Missing order exchange".

The shape is what made this dangerous rather than merely broken. With NO
position, `make_contract` resolves the front month and qualifies it, so an
opening order always works. The instant the position exists, the held-contract
branch returns the stub — so every order after the entry fails, and the first
order after an entry is the protective stop.

Live on 2026-09-04: 2 MGC opened cleanly at 4426.50, then `place_stop_order`
twice and `place_stop_limit_order` once were all rejected, leaving $88,888 of
gold — 197% of equity — unprotected into a three-day weekend.

No IBKR connection and no network: exercises `orderable()` against contract
stubs shaped like the ones ib_async hands back.
"""

import copy
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.futures import SPECS                      # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


class Stub:
    """Shaped like an ib_async Contract: a plain mutable attribute holder."""

    def __init__(self, **kw):
        self.symbol = kw.get("symbol", "")
        self.secType = kw.get("secType", "FUT")
        self.conId = kw.get("conId", 0)
        self.exchange = kw.get("exchange", "")
        self.lastTradeDateOrContractMonth = kw.get("expiry", "")
        self.multiplier = kw.get("multiplier", "")
        self.currency = kw.get("currency", "USD")


def orderable(broker_self, contract, symbol):
    """The method under test, called unbound so no broker is constructed."""
    from aitrader.brokers.ibkr import IBKRBroker
    return IBKRBroker.orderable(broker_self, contract, symbol)


def main():
    print("\nthe exact live failure — a position contract from ib.positions():")
    # This is what IBKR actually returned for the MGC position: no exchange.
    pos = Stub(symbol="MGC", conId=791138398, expiry="20261028", multiplier="10")
    check("the stub really has no exchange (the whole bug)", pos.exchange == "")
    out = orderable(None, pos, "MGC")
    check("orderable() supplies one", bool(out.exchange), repr(out.exchange))
    check("and it is the contract's real exchange", out.exchange == "COMEX",
          out.exchange)
    check("MGC's spec says COMEX", SPECS["MGC"]["exchange"] == "COMEX")

    print("\nnothing else about the contract may change:")
    for attr in ("symbol", "conId", "lastTradeDateOrContractMonth", "multiplier",
                 "currency", "secType"):
        check(f"{attr} preserved", getattr(out, attr) == getattr(pos, attr),
              f"{getattr(out, attr)!r} vs {getattr(pos, attr)!r}")

    print("\nib_async's own position object must NOT be mutated:")
    check("the source contract still has no exchange", pos.exchange == "",
          repr(pos.exchange))
    check("a copy was returned, not the original", out is not pos)

    print("\na contract that already routes is returned untouched:")
    qualified = Stub(symbol="MGC", conId=1, exchange="COMEX", expiry="20261028")
    same = orderable(None, qualified, "MGC")
    check("returned as-is", same is qualified)

    print("\nevery futures spec can supply a routing exchange:")
    for sym, spec in sorted(SPECS.items()):
        got = orderable(None, Stub(symbol=sym), sym)
        check(f"{sym} -> {spec.get('exchange')}",
              got.exchange == spec.get("exchange") and bool(got.exchange))

    print("\nan unknown symbol degrades rather than inventing a venue:")
    unknown = Stub(symbol="ZZZZ")
    got = orderable(None, unknown, "ZZZZ")
    check("no exchange invented", got.exchange == "")
    check("contract passed through", got is unknown)

    print("\nmake_contract routes held futures through it:")
    src = open(os.path.join(REPO, "aitrader/brokers/ibkr.py"), encoding="utf-8").read()
    check("the held branch calls orderable()",
          "return self.orderable(held[0][0], symbol)" in src)
    check("the 'already qualified' claim is gone from that branch",
          "return held[0][0]  # already qualified" not in src)

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
