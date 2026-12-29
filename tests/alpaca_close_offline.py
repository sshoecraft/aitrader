#!/usr/bin/env python3
"""close_position at Alpaca when the stop fills while its cancel is waited for:
never more shares than are left. No network: the account is played by hand.

    python3 tests/alpaca_close_offline.py
"""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aitrader.broker.backends import alpaca

FAILED = []


def check(name, got, wanted):
    good = got == wanted
    print(f"{'ok  ' if good else 'FAIL'} {name}" + ("" if good else f": got {got!r}, wanted {wanted!r}"))
    if not good:
        FAILED.append(name)


class Account:
    """The session of an account holding one stock with one order resting on it.
    `fills` shares of that order fill as its cancel arrives; `lag`: the position
    does not show them yet; `other`: shares another program sells meanwhile."""

    def __init__(self, held, fills=0, lag=False, other=0, order_side="sell", unreadable=False):
        self.held, self.fills, self.lag, self.other, self.unreadable = held, fills, lag, other, unreadable
        self.order = {"id": "stop", "side": order_side, "status": "new", "filled_qty": "0", "qty": str(abs(held))}
        self.sent = []

    def trading(self, method, path, params=None, body=None, missing_ok=False):
        if method == "POST":
            self.sent.append(body["qty"])
            return {"id": "close", "client_order_id": "", **body}
        if method == "DELETE":
            step = -1 if self.order["side"] == "sell" else 1
            self.order.update(status="canceled", filled_qty=str(self.fills))
            self.held += (0 if self.lag else step * self.fills) - self.other
            return None
        if path.startswith("/positions/"):
            return {"qty": str(self.held), "side": "short" if self.held < 0 else "long"} if self.held else None
        if path == "/orders/stop":
            if self.unreadable:
                raise alpaca.ToolError("timed out")
            return dict(self.order)
        return [dict(self.order)] if self.order["status"] == "new" else []


def close(account, quantity=None):
    """(what was sent, or the refusal's first words)."""
    b = object.__new__(alpaca.Backend)
    b.session = account
    b.resolve = lambda contract: {"symbol": "RGP"}
    b.order_body = lambda *a: ({}, None)
    b.owner_of = lambda order_id, order=None: (31, "")
    b.placed = lambda conn, order: None
    b.order_dict = lambda order, client_id: order
    b.legs = SimpleNamespace(parents={})
    try:
        b.tool_close_position(SimpleNamespace(client_id=31), {"symbol": "RGP"}, quantity=quantity)
    except alpaca.ToolError as exc:
        return account.sent, str(exc)[:32]
    return account.sent


check("nothing filled: the whole position, as read", close(Account(5500)), ["5500"])
check("a fraction is sent as it was read", close(Account(0.123456789)), ["0.123456789"])
check("5,443 filled while cancelling: the 57 left", close(Account(5500, fills=5443)), ["57"])
check("the position lags the stop's fills", close(Account(5500, fills=5443, lag=True)), ["57"])
check("all filled: nothing is sent", close(Account(5500, fills=5500)), ([], "the position in RGP closed while"))
check("all filled, and the position still shows it", close(Account(5500, fills=5500, lag=True)),
      ([], "the position in RGP closed while"))
check("another program sold some", close(Account(5500, other=500)), ["5000"])
check("another program sold through it: never short", close(Account(100, other=300)), ([], "the position in RGP closed while"))
check("part of a position: the stop's shares count towards it", close(Account(1000, fills=200), 500), ["300"])
check("part of a position, nothing filled", close(Account(1000), 500), ["500"])
check("more asked for than held", close(Account(1000), 5000), ["1000"])
check("a short is bought back no further than flat", close(Account(-800, fills=300, order_side="buy")), ["500"])
check("an entry that filled more is closed too", close(Account(1000, fills=100, order_side="buy")), ["1100"])
check("the stop's order cannot be read: the position tells", close(Account(5500, fills=5443, unreadable=True)), ["57"])
print(f"{len(FAILED)} failed" if FAILED else "all passed")
sys.exit(1 if FAILED else 0)
