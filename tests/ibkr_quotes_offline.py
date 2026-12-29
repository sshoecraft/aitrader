#!/usr/bin/env python3
"""A quote holds only what arrived for it, and a position is counted once: the
IBKR backend on ib_async's own bookkeeping, with no gateway.

    python3 tests/ibkr_quotes_offline.py
"""

import asyncio
import copy
import sys
import time
from datetime import datetime, timezone

from ib_async import IB, Stock
from ib_async import Order, OrderState
from ib_async import CommissionReport, Execution
from aitrader.broker.backends import ibkr
from aitrader.memory import service

FAILED = 0


def check(label, ok, detail=""):
    global FAILED
    FAILED += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"\n      {detail}" if not ok else ""))


class Gateway:
    """What sample() asks of the client: each line taken, and given back."""
    clientId = 31

    def __init__(self):
        self.next, self.lines, self.ended = 0, {}, []

    def getReqId(self):
        self.next += 1
        return self.next

    def reqMktData(self, line, contract, *rest):
        self.lines[line] = contract

    def cancelMktData(self, line):
        self.ended.append(line)

    def isConnected(self):
        return False


def made():
    ib = IB()
    ib.client = Gateway()
    return ib


def stock():
    return Stock("JUNS", "SMART", "USD", conId=908479452)


async def ticks(ib, line, last, after=0.05):
    await asyncio.sleep(after)
    t = ib.wrapper.reqId2Ticker[line]
    # As the gateway sends them: the bid and ask first, the trade after.
    t.bid, t.ask, t.close, t.time = last - 0.01, last + 0.01, 1.0, datetime.now(timezone.utc)
    await asyncio.sleep(0.3)
    t.last, t.volume = last, 1356301.0


async def quotes():
    ib = made()
    [first], nothing = await asyncio.gather(ibkr.snapshot(ib, [stock()], 2), ticks(ib, 1, 3.67))
    check("the first quote, with the last and volume that come after the bid",
          first.get("last") == 3.67 and first.get("volume") == 1356301, first)
    [again], nothing = await asyncio.gather(ibkr.snapshot(ib, [stock()], 2), ticks(ib, 2, 2.95, 0.3))
    check("the next waits for its own price", again["last"] == 2.95, again)
    [none] = await ibkr.snapshot(ib, [stock()], 0.3)
    check("with none it says so, and gives no old one", "last" not in none and "no price arrived" in none.get("note", ""),
          none)
    check("every line is given back", ib.client.ended == [1, 2, 3], ib.client.ended)

    ib = made()
    one, two, nothing, nothing_more = await asyncio.gather(
        ibkr.snapshot(ib, [stock()], 2), ibkr.snapshot(ib, [stock()], 2), ticks(ib, 1, 3.0), ticks(ib, 2, 3.1, 0.2))
    check("two at once each have their own price", (one[0]["last"], two[0]["last"]) == (3.0, 3.1), (one, two))
    check("and give back their own line", sorted(ib.client.ended) == [1, 2], ib.client.ended)

    ib = made()
    entry = {"contract": stock(), "ticker": None}
    ibkr.WATCHES[31] = {908479452: entry}
    ibkr.hold(ib, entry)
    await ticks(ib, 1, 4.0, 0)
    [held] = await ibkr.snapshot(ib, [stock()], 2)
    check("a watched contract is read from its watch, which stays", held["last"] == 4.0 and ib.client.ended == [], held)
    ibkr.WATCHES.clear()
    ib.cancelMktData(entry["contract"])
    check("and the watch can be given back", ib.client.ended == [1], ib.client.ended)
    again = {"contract": stock(), "ticker": None}
    ibkr.hold(ib, again)
    check("a watch taken again begins with no price", not ibkr.ticker_ready(again["ticker"]))


async def one_position_each():
    """UAMY's sale of 2026-12-22: ten position messages while it filled."""
    uamy, klxe = Stock("UAMY", "SMART", "USD", conId=30217686), Stock("KLXE", "SMART", "USD", conId=436736648)
    selling = [1600] + [1101] * 5 + [400] * 4
    ib, answers, sent = made(), [], []

    def answer():
        for contract, size in answers.pop(0):
            ib.wrapper.position("U1", contract, size, 2.675)
        ib.wrapper.positionEnd()
    ib.client.reqPositions = answer
    ib.openTrades, ib.portfolio = lambda: [], lambda account="": []

    async def none_open():
        return []
    ib.reqAllOpenOrdersAsync = none_open

    async def call(conn, go):
        return await go(ib)

    async def resolve(ib, contract):
        return uamy, None

    async def submit(ib, orders):
        sent.append(orders[0][1].totalQuantity)
        raise ibkr.ToolError("stopped here")
    kept = {n: getattr(ibkr, n) for n in ("call", "resolve", "submit", "account_id")}
    ibkr.call, ibkr.resolve, ibkr.submit, ibkr.account_id = call, resolve, submit, lambda ib: "U1"
    conn = type("Conn", (), {"client_id": 80})()

    async def close(*reads):
        answers[:], sent[:] = list(reads), []
        try:
            await ibkr.close_position(conn, {"symbol": "UAMY"})
        except ibkr.ToolError as exc:
            return str(exc)
    try:
        answers[:] = [[(uamy, n) for n in selling] + [(klxe, 2600)]]
        rows = [(r["contract"]["symbol"], r["position"]) for r in await ibkr.positions(conn)]
        check("a stock being sold is one position, at its last count", rows == [("UAMY", 400), ("KLXE", 2600)], rows)
        answers[:] = [[(uamy, 400), (uamy, 0)]]
        check("one that sold out is none", await ibkr.positions(conn) == [])
        filling = [(uamy, n) for n in selling]
        await close(filling, filling)
        check("a close during the sale sells what is left, not the sum", sent == [400], sent)
        await close([(uamy, 2000)], [(uamy, 700)])
        check("and what is left when it is sent", sent == [700], sent)
        why = await close([(uamy, 2000)], [])
        check("nothing when it closed meanwhile", sent == [] and "closed while" in (why or ""), (sent, why))
        await close([(uamy, 2000)], [(uamy, -100)])
        check("nor when it is short by then", sent == [], sent)
        await close([(uamy, -500)], [(uamy, -500)])
        check("a short is bought back whole", sent == [500], sent)
        stuck = type("Trade", (), {"contract": uamy, "order": type("Order", (), {"clientId": 80, "orderId": 1})(),
                                   "isDone": lambda self: False})()
        ib.openTrades, ib.cancelOrder = lambda: [stuck], lambda order: None
        clock, was = iter(range(0, 1000, 5)), ibkr.time
        ibkr.time = type("Time", (), {"time": staticmethod(lambda: next(clock))})
        try:
            why = await close([(uamy, 2000)], [(uamy, 2000)])
        finally:
            ibkr.time = was
        check("nothing beside an order of its own that will not cancel", sent == [] and "still working" in (why or ""),
              (sent, why))
    finally:
        for name, was in kept.items():
            setattr(ibkr, name, was)


async def one_unknown():
    """BITF, 2026-12-22: one symbol IBKR does not know lost eleven prices."""
    kept = {n: getattr(ibkr, n) for n in ("call", "resolve", "snapshot")}

    async def call(conn, go, timeout=None):
        return await go(None)

    async def resolve(ib, spec):
        if spec["symbol"] == "BITF":
            raise ibkr.ToolError("no contract for BITF: IBKR 200")
        return spec["symbol"], "a note" if spec["symbol"] == "KLXE" else None

    async def snapshot(ib, contracts, timeout):
        return [{"contract": {"symbol": c}, "last": 1.0} for c in contracts]
    ibkr.call, ibkr.resolve, ibkr.snapshot = call, resolve, snapshot
    try:
        asked = [{"symbol": "UAMY"}, {"symbol": "BITF", "con_id": 5, "sec_type": "STK"}, {"symbol": "KLXE"}]
        rows = await ibkr.quote(None, asked)
        check("one unknown symbol leaves the others their prices, in the order asked",
              [(r["contract"]["symbol"], r.get("last")) for r in rows] == [("UAMY", 1.0), ("BITF", None), ("KLXE", 1.0)], rows)
        check("and says so in its own place", rows[1]["unresolved"] and "IBKR 200" in rows[1]["errors"][0]["message"]
              and "sec_type" not in rows[1]["contract"] and rows[2]["note"] == "a note", rows)
        for label, specs in (("alone it is an error", asked[1:2]), ("as are several, all unknown", asked[1:2] * 2)):
            try:
                await ibkr.quote(None, specs)
                failed = False
            except ibkr.ToolError:
                failed = True
            check(label, failed)
    finally:
        for name, was in kept.items():
            setattr(ibkr, name, was)


class OrderGateway(Gateway):
    """IBKR's side of one resting stop, CRML's of 2026-12-23: its echo of a
    change, and its answer to an open-orders request a moment later."""
    clientId = 80

    def __init__(self, ib, takes=True, lists=True):
        super().__init__()
        self.ib, self.takes, self.lists = ib, takes, lists
        self.contract = Stock("CRML", "SMART", "USD", conId=649000001)
        self.stop, self.asked, self.running, self.most = self.order(2.83), 0, 0, 0
        ib.client, ib.wrapper.clientId = self, 80
        self.echo()

    def order(self, price):
        return Order(orderId=7, clientId=80, permId=671835960, action="SELL", totalQuantity=5000.0, orderType="STP",
                     auxPrice=price, tif="DAY")

    def updateReqId(self, least):
        pass

    def echo(self):
        # A copy each time, as decoded from the wire.
        self.ib.wrapper.openOrder(7, self.contract, copy.copy(self.stop), OrderState(status="PreSubmitted"))

    def placeOrder(self, order_id, contract, order):
        if self.takes:
            self.stop = self.order(order.auxPrice)
            asyncio.get_running_loop().call_later(0.02, self.echo)

    def reqAllOpenOrders(self):
        self.asked += 1
        self.running += 1
        self.most = max(self.most, self.running)

        def answer():
            self.echo()
            self.running -= 1
            self.ib.wrapper.openOrderEnd()
        if self.lists:
            asyncio.get_running_loop().call_later(0.1, answer)


async def a_change_and_a_listing():
    """CRML, 2026-12-23 14:48:44 UTC: IBKR moved the stop to 2.97 while an
    open_orders call was running, and the change was told as not confirmed."""
    conn, made_by = type("Conn", (), {"client_id": 80})(), {}

    async def call(conn, go):
        return await go(made_by["ib"])
    kept = {n: getattr(ibkr, n) for n in ("call", "time", "ALL_ORDERS_SEC")}
    # Eight seconds pass in 0.4.
    ibkr.call, ibkr.time = call, type("Time", (), {"time": staticmethod(lambda: time.monotonic() * 20)})

    def gateway(**how):
        made_by["ib"] = IB()
        return OrderGateway(made_by["ib"], **how)

    async def change(**what):
        try:
            return await ibkr.modify_order(conn, perm_id=671835960, **what)
        except ibkr.ToolError as exc:
            return str(exc)
    try:
        g = gateway()
        moved = await change(stop_price=2.97)
        check("a change with nothing else running is confirmed by its echo, and nothing is asked",
              isinstance(moved, dict) and moved["stop_price"] == 2.97 and g.asked == 0, (moved, g.asked))
        g = gateway()
        listed, moved = await asyncio.gather(ibkr.open_orders(conn), change(stop_price=2.97))
        check("one whose echo went to a listing is confirmed by asking IBKR",
              isinstance(moved, dict) and moved["stop_price"] == 2.97 and g.asked == 2, moved)
        check("and the listing gives the order once", [o["stop_price"] for o in listed] == [2.97], listed)
        g = gateway(takes=False)
        listed, said = await asyncio.gather(ibkr.open_orders(conn), change(stop_price=2.97))
        check("one IBKR did not take is not confirmed, and reads as IBKR has it",
              "has not confirmed the change" in said and "'stop_price': 2.83" in said, said)
        g = gateway(takes=False)
        said = await change(tif="GTC")
        check("nor one of a field no listing gives back", "has not confirmed the change" in said and g.asked == 0, said)
        ibkr.ALL_ORDERS_SEC = 0.05
        g = gateway(takes=False, lists=False)
        said = await change(stop_price=2.97)
        check("nor one IBKR does not list in time", "has not confirmed the change" in said and g.asked == 1, said)
        ibkr.ALL_ORDERS_SEC = kept["ALL_ORDERS_SEC"]
        g = gateway()
        lists = await asyncio.wait_for(asyncio.gather(*[ibkr.open_orders(conn) for _ in range(3)]), 5)
        check("listings at once run one after another, and each is answered",
              [len(rows) for rows in lists] == [1, 1, 1] and g.most == 1, (lists, g.most))
    except asyncio.TimeoutError:
        check("listings at once are each answered", False, "one never was")
    finally:
        for name, was in kept.items():
            setattr(ibkr, name, was)


async def a_fill_and_its_report():
    """CRML's close of 2026-12-23, 15:08:32 UTC, as the gateway sends one: the
    execution, then its commission report with the P&L."""
    ib, told = IB(), []
    gateway = OrderGateway(ib)
    backend = ibkr.Backend.__new__(ibkr.Backend)
    backend.emit = lambda kind, data: told.append((kind, data))
    conn = type("Conn", (), {"client_id": 80, "reconnects": 0})()
    backend.watcher("dashboard", conn)(ib)
    ib.wrapper.lastTime = datetime(2026, 12, 23, 15, 8, 32, tzinfo=timezone.utc)
    ib.wrapper.execDetails(-1, gateway.contract, Execution(
        execId="0001.01", time=ib.wrapper.lastTime, side="SLD", shares=5000.0, price=2.97, permId=671835960, clientId=80,
        orderId=7, orderRef="cp:518:stop"))
    kinds = [kind for kind, data in told]
    check("an execution is told as a fill, with no P&L yet", kinds == ["connection", "fill"]
          and "realized_pnl" not in told[-1][1], told)
    ib.wrapper.commissionReport(CommissionReport(execId="0001.01", commission=25.17, currency="USD", realizedPNL=-300.342))
    kind, report = told[-1]
    check("its P&L is told when its report comes", kind == "fill_report" and len(told) == 3
          and (report["exec_id"], report["realized_pnl"], report["commission"]) == ("0001.01", -300.34, 25.17), told[-1])
    check("with the fill it is of", {k: report.get(k) for k in told[1][1]} == told[1][1], told)


def main():
    asyncio.run(quotes())
    asyncio.run(a_fill_and_its_report())
    asyncio.run(one_unknown())
    asyncio.run(one_position_each())
    asyncio.run(a_change_and_a_listing())
    check("a prompt with no word in it is not the owner's words", not service.owner_typed(".") and
          service.owner_typed("scan again") and not service.owner_typed(""))
    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
