#!/usr/bin/env python3
"""The Ironbeam backend's parts that need no Ironbeam login.

    python3 tests/ironbeam_offline.py
    docker run --rm -v ~/src/aitrader:/src:ro aitrader:latest python3 /src/tests/ironbeam_offline.py

What it checks, without a session:
  - contract specs become Ironbeam symbols (XCME:MES.Z26): the exchange from
    the spec or the root's listing exchange, the contract month's code
  - only futures are taken; IBKR ids and stocks are refused
  - order bodies: types, durations, and the refusals (trailing stops, GTD,
    IOC/FOK, oca groups)
  - contract dicts from security definitions: dollars per point from tick
    size and tick value, the contract month from the symbol
  - order ids without the account in them, and back
  - Ironbeam's order statuses on the surface's four
  - the configured commission per contract
  - v2: a bracket's family, and finding its re-created orders (the real
    records of the bracket Ironbeam re-created on demo, 2026-11-20)
  - v3: orders as rows (exits as <orderId>.SL/.TP, unsent exits from the
    prices asked), REPLACED read as working, clOrdId ownership, exit
    offsets, quote fields, and the configuration's refusals

What only an Ironbeam session can check (demo): sign-in, accounts, balance,
positions, quotes, depth, bars through the stream, placing, modifying and
cancelling, brackets' child orders, the stream and fills.
"""

import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError  # noqa: E402
from aitrader.broker.backends import ironbeam as ib  # noqa: E402

FAILED = 0


def check(label, ok, detail=""):
    global FAILED
    if not ok:
        FAILED += 1
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   {detail}" if detail else ""))


def refused(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except BrokerError as exc:
        return str(exc)
    return None


def main():
    print("\nsymbols:")
    for spec, want in (({"symbol": "MES", "sec_type": "FUT", "expiry": "202612"}, "XCME:MES.Z26"),
                       ({"symbol": "MNQ", "expiry": "20270319"}, "XCME:MNQ.H27"),
                       ({"symbol": "MCL", "expiry": "202701"}, "XNYM:MCL.F27"),
                       ({"symbol": "MGC", "expiry": "202702"}, "XCEC:MGC.G27"),
                       ({"symbol": "ZC", "expiry": "202703"}, "XCBT:ZC.H27"),
                       ({"symbol": "MYM", "expiry": "202612"}, "XCBT:MYM.Z26"),
                       ({"symbol": "ES", "exchange": "CME", "expiry": "202612"}, "XCME:ES.Z26"),
                       ({"exch_sym": "XCME:M2K.Z26"}, "XCME:M2K.Z26"),
                       ({"local_symbol": "XCME:MES.H27"}, "XCME:MES.H27")):
        got = ib.resolve(spec)[0]
        check(f"{spec} -> {want}", got == want, got)
    check("stock refused (futures only)", refused(ib.resolve, {"symbol": "AAPL", "sec_type": "STK"}) is not None)
    check("IBKR con_id refused", refused(ib.resolve, {"con_id": 495512563}) is not None)
    check("futures option without exch_sym refused", refused(ib.resolve, {"symbol": "ES", "sec_type": "FOP"}) is not None)
    check("unknown key refused", refused(ib.resolve, {"symbol": "MES", "colour": "red"}) is not None)

    print("\norder bodies:")
    b = ib.order_body("XCME:MES.Z26", "buy", 1, "LMT", limit_price=7700.25)
    check("limit", b["orderType"] == "LIMIT" and b["limitPrice"] == 7700.25 and b["side"] == "BUY"
          and b["duration"] == "DAY" and b["quantity"] == 1.0 and b["waitForOrderId"] is True, str(b))
    b = ib.order_body("XCME:MES.Z26", "SELL", 2, "STP", stop_price=7650, tif="GTC")
    check("stop, GTC", b["orderType"] == "STOP" and b["stopPrice"] == 7650.0
          and b["duration"] == "GOOD_TILL_CANCEL" and "limitPrice" not in b, str(b))
    b = ib.order_body("XCME:MES.Z26", "SELL", 1, "STP LMT", limit_price=7640, stop_price=7650)
    check("stop limit", b["orderType"] == "STOP_LIMIT" and b["limitPrice"] == 7640.0 and b["stopPrice"] == 7650.0)
    check("market", ib.order_body("XCME:MES.Z26", "BUY", 1, "MKT")["orderType"] == "MARKET")
    check("IOC refused", refused(ib.order_body, "XCME:MES.Z26", "BUY", 1, "MKT", tif="IOC") is not None)
    check("TRAIL refused", refused(ib.order_body, "XCME:MES.Z26", "BUY", 1, "TRAIL") is not None)
    check("LMT without price refused", refused(ib.order_body, "XCME:MES.Z26", "BUY", 1, "LMT") is not None)
    check("zero quantity refused", refused(ib.order_body, "XCME:MES.Z26", "BUY", 0, "MKT") is not None)
    check("trail_percent refused", refused(ib.refuse_unsupported, trail_percent=1.0) is not None)
    check("good_till refused", refused(ib.refuse_unsupported, good_till="20261231 16:00:00") is not None)
    check("oca_group refused", refused(ib.refuse_unsupported, oca_group="g") is not None)

    print("\ncontracts:")
    c = ib.contract_of({"exchSym": "XCME:MES.Z26", "securityType": "FUT", "marketSymbol": "MES",
                        "minPriceIncrement": 0.25, "minPriceIncrementValue": 1.25, "currencyCode": "USD",
                        "expirationTime": 1797957000000})
    check("MES: $5 a point from 0.25 tick worth $1.25", c.get("multiplier") == 5.0, str(c))
    check("contract month from the code; CME named as IBKR names it",
          c.get("expiry") == "202612" and c.get("exchange") == "CME" and c.get("local_symbol") == "MESZ26", str(c))
    c = ib.contract_of({"exchSym": "XNYM:MCL.F27", "minPriceIncrement": 0.01, "minPriceIncrementValue": 1.0})
    check("MCL: $100 a point, NYMEX", c.get("multiplier") == 100.0 and c.get("exchange") == "NYMEX", str(c))
    c = ib.contract_of({}, "XCBT:ZC.H27")
    check("no definition: still named from the symbol", c.get("symbol") == "ZC" and c.get("expiry") == "202703"
          and c.get("exchange") == "CBOT" and "multiplier" not in c, str(c))

    print("\norder ids:")
    ib.SESSION = ib.Session("demo.ironbeamapi.com", "5123345", "key", None, [])
    ib.SESSION.accounts = ["5123345"]
    check("account taken off the id the surface shows", ib.short_id("5123345-1234567890") == 1234567890)
    check("and put back for Ironbeam", ib.full_id(1234567890) == "5123345-1234567890")
    check("a full id passes through", ib.full_id("5123345-99") == "5123345-99")
    check("another account's id is left whole", ib.short_id("777-5") == "777-5")

    print("\nstatuses:")
    for st, want in (("NEW", "Submitted"), ("PARTIALLY_FILLED", "Submitted"), ("PENDING_CANCEL", "Submitted"),
                     ("FILLED", "Filled"), ("CANCELLED", "Cancelled"), ("EXPIRED", "Cancelled"),
                     ("REJECTED", "Inactive")):
        check(f"{st} -> {want}", ib.status_of({"status": st}) == want)
    check("COMPLETE fully filled -> Filled", ib.status_of({"status": "COMPLETE", "quantity": 2, "fillQuantity": 2}) == "Filled")
    check("COMPLETE partly filled -> Cancelled",
          ib.status_of({"status": "COMPLETE", "quantity": 2, "fillQuantity": 1}) == "Cancelled")
    check("working statuses are not done", not ib.done({"status": "PARTIALLY_FILLED"}) and ib.done({"status": "FILLED"}))

    print("\ncommission:")
    ib.CFG.clear()
    check("none configured -> None", ib.commission_for({"symbol": "MES"}, 2) is None)
    ib.CFG["commission_per_contract"] = {"MES": 0.62, "default": 2.5}
    check("per root", ib.commission_for({"symbol": "MES"}, 2) == 1.24)
    check("default for others", ib.commission_for({"symbol": "MCL"}, 1) == 2.5)

    print("\nfill time (v3):")
    # Ironbeam's record of the MCL sell stop placed 2026-11-23 14:41:20 UTC
    # that filled at 15:18:32 UTC: its fillDate is the order's time, its
    # timeOrderEvent (nanoseconds) the fill's.
    mcl = {"fillDate": 1795444880797, "timeOrderEvent": 1795447112399427401}
    check("timeOrderEvent in nanoseconds is the fill's time (15:18:32 UTC), not fillDate's 14:41:20",
          ib.ms_iso(ib.epoch_ms(mcl["timeOrderEvent"])).startswith("2026-11-23T15:18:32"),
          ib.ms_iso(ib.epoch_ms(mcl["timeOrderEvent"])))
    check("epoch_ms reads seconds, milliseconds and microseconds alike",
          ib.epoch_ms(1795447112) == ib.epoch_ms(1795447112000) == ib.epoch_ms(1795447112000000) == 1795447112000)
    check("epoch_ms of nothing is None", ib.epoch_ms(None) is None and ib.epoch_ms(0) is None)

    v2_brackets()
    v3_orders()
    stream_ticks()
    ledger_against_listing()
    bars_two_passes()
    config()

    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


def stream_ticks():
    """The quote frames the stream forwards as ticks. No socket is open here,
    so nothing is sent to Ironbeam: only what a frame does to what is pushed."""
    print("\nticks from the stream's quote frames:")
    mes = "XCME:MES.Z26"
    # Ironbeam's v3 quote of MES.Z26 on demo, 2026-11-20, as REST gave it.
    seed = ib.quote_fields_v3({"exchSym": mes, "last": 6966.5, "lastSize": 1, "bid": 6965.75, "bidSize": 2,
                               "ask": 6966.75, "askSize": 1, "previousSettlementPrice": 7197.25,
                               "settlementPrice": 6935.0, "totalVolume": 2602026, "openInterest": 327379,
                               "tradeTime": 1795211999943, "sessionDate": 20261120})
    events = []
    s = ib.StreamV3(lambda kind, data: events.append((kind, data)))
    s.watch(mes, seed)
    check("watching pushes the quote known now as the first tick",
          events and events[0][0] == "tick" and events[0][1]["native_id"] == mes
          and events[0][1]["bid"] == 6965.75 and events[0][1]["volume"] == 2602026.0, str(events[:1]))
    check("a tick carries only what both backends publish",
          set(events[0][1]) - {"role", "native_id"} <= set(ib.TICK_KEYS), str(sorted(events[0][1])))
    # v3 sends only the fields that changed (docs/ironbeam-api-v3/stream-spec.json).
    s.on_quotes([{"exchSym": mes, "bid": 6966.0, "bidSize": 5}], "exchSym", ib.quote_fields_v3)
    tick = events[-1][1]
    check("a frame with only the bid keeps the last and the ask already known",
          tick["bid"] == 6966.0 and tick["bid_size"] == 5.0 and tick["last"] == 6966.5 and tick["ask"] == 6966.75,
          str(tick))
    s.on_quotes([{"exchSym": mes, "totalVolume": 2602030, "tradeTime": 1795212000100}], "exchSym",
                ib.quote_fields_v3)
    check("a trade at the same price moves only the volume", events[-1][1]["volume"] == 2602030.0
          and events[-1][1]["last"] == 6966.5, str(events[-1][1]))
    before = len(events)
    s.on_quotes([{"exchSym": "XCME:MNQ.Z26", "bid": 1.0}], "exchSym", ib.quote_fields_v3)
    check("a symbol nobody watches pushes nothing", len(events) == before)
    for n in range(12):
        s.keep([f"XCME:Q{n}.Z26"])
    check("quoting twelve other symbols does not drop the watched one", mes in s.quotes and len(s.quotes) == 11,
          str(s.quotes))
    s.feed_down("closed")
    check("the stream going down says the watched symbol is unreadable",
          events[-1][0] == "tick_error" and events[-1][1]["native_id"] == mes, str(events[-1]))
    s.unwatch([mes])
    before = len(events)
    s.on_quotes([{"exchSym": mes, "bid": 6970.0}], "exchSym", ib.quote_fields_v3)
    check("unwatched, it pushes nothing more and leaves the list", len(events) == before and mes not in s.quotes)

    v2 = ib.Stream(lambda kind, data: events.append((kind, data)))
    for n in range(ib.STREAM_SYMBOL_CAP):
        v2.watch(f"XCME:W{n}.Z26", {"bid": 1.0})
    check("v2 holds ten watched symbols",
          len(v2.watched) == 10 and refused(v2.watch, "XCME:W10.Z26", {"bid": 1.0}) is not None,
          str(refused(v2.watch, "XCME:W10.Z26", {"bid": 1.0})))
    check("with ten watched, quoting another keeps the ten", v2.keep(["XCME:OTHER.Z26"]) == v2.quotes
          and set(v2.quotes) == v2.watched)
    # v2's stream names a quote's fields as REST does, the symbol under "s".
    v2.on_quotes([{"s": "XCME:W3.Z26", "b": 2.5, "bs": 4, "a": 2.75, "as": 1, "l": 2.5, "sz": 2, "tv": 900}],
                 "s", ib.quote_fields_v2)
    check("a v2 quote frame is pushed on the surface's names",
          events[-1][1].get("native_id") == "XCME:W3.Z26" and events[-1][1].get("ask") == 2.75
          and events[-1][1].get("volume") == 900.0, str(events[-1]))


# Ironbeam's v2 records of the bracket tests/ironbeam_bracket_leg_cancel.py
# placed on demo, 2026-11-20 (13:18 CST): before cancelling its take-profit,
# and after, when the entry and stop had been re-created under new ids.
A = "10739841794869197542-"
V2_BEFORE = [
    {"orderId": A + "99748958", "exchSym": "XCME:MES.Z26", "status": "NEW", "side": "BUY", "quantity": 1,
     "limitPrice": 5959, "stopPrice": 0, "orderType": "LIMIT", "parentOrderId": "",
     "childOrders": [A + "99748982", A + "99748988"]},
    {"orderId": A + "99748982", "exchSym": "XCME:MES.Z26", "status": "PENDING_NEW", "side": "SELL", "quantity": 1,
     "limitPrice": 5969, "stopPrice": 0, "orderType": "LIMIT", "parentOrderId": A + "99748958", "childOrders": []},
    {"orderId": A + "99748988", "exchSym": "XCME:MES.Z26", "status": "PENDING_NEW", "side": "SELL", "quantity": 1,
     "limitPrice": 0, "stopPrice": 5954, "orderType": "STOP", "parentOrderId": A + "99748958", "childOrders": []},
]
V2_AFTER = [
    {**V2_BEFORE[0], "status": "CANCELLED"}, {**V2_BEFORE[1], "status": "CANCELLED"},
    {**V2_BEFORE[2], "status": "CANCELLED"},
    {"orderId": A + "99750464", "exchSym": "XCME:MES.Z26", "status": "NEW", "side": "BUY", "quantity": 1,
     "limitPrice": 5959, "stopPrice": 0, "orderType": "LIMIT", "parentOrderId": "", "childOrders": [A + "99750479"]},
    {"orderId": A + "99750479", "exchSym": "XCME:MES.Z26", "status": "PENDING_NEW", "side": "SELL", "quantity": 1,
     "limitPrice": 0, "stopPrice": 5954, "orderType": "STOP", "parentOrderId": A + "99750464", "childOrders": []},
]


def book():
    path = os.path.join(tempfile.mkdtemp(prefix="ironbeam-offline-"), "orders.json")
    ib.BOOK = ib.OrderBook(path)
    return ib.BOOK


def v2_brackets():
    print("\nv2 brackets (the re-created bracket of 2026-11-20):")
    ib.API = "v2"
    trader = ib.Conn("trader", 30)
    b = book()
    for o in V2_BEFORE:
        b.add(o["orderId"], trader, "leg-cancel-probe")
    fam = ib.family_v2(A + "99748982", V2_BEFORE)
    check("an exit's family is its entry and both exits, entry first",
          [o["orderId"] for o in fam] == [A + "99748958", A + "99748982", A + "99748988"])
    check("a plain order is its own family", len(ib.family_v2(A + "99748958", V2_BEFORE[:1])) == 1)
    check("the re-created entry has the old entry's signature",
          ib.signature(V2_AFTER[3]) == ib.signature(V2_BEFORE[0]))
    check("the re-created stop has the old stop's signature, not the target's",
          ib.signature(V2_AFTER[4]) == ib.signature(V2_BEFORE[2])
          and ib.signature(V2_AFTER[4]) != ib.signature(V2_BEFORE[1]))
    real = ib.v2_orders
    ib.v2_orders = lambda status="ANY": V2_AFTER
    try:
        moved = ib.adopt_replacements_v2([V2_BEFORE[0], V2_BEFORE[2]], {o["orderId"] for o in V2_BEFORE}, seconds=2)
    finally:
        ib.v2_orders = real
    check("the entry and stop are found under their new ids",
          moved == {A + "99748958": A + "99750464", A + "99748988": A + "99750479"}, str(moved))
    check("and kept as the placer's (client id, order_ref)",
          (b.get(A + "99750464") or {}).get("client_id") == 30
          and (b.get(A + "99750479") or {}).get("order_ref") == "leg-cancel-probe"
          and (b.get(A + "99750479") or {}).get("replaces") == A + "99748988", str(b.get(A + "99750479")))


# Ironbeam's v3 record of a cancelled limit order on demo, 2026-11-20
# (tests/ironbeam_v3_probe.py), and an ORDER (bracket) shaped as the v3
# guide shows one before its entry fills: the MAIN leg alone.
V3_FAST = {"orderType": "FAST_ORDER", "orderId": "830193898568986", "trader": "DEMO-ACCOUNT",
           "accountsToTrade": ["DEMO-ACCOUNT"], "updateTime": "2026-11-20T18:30:41.435000002Z",
           "legs": [{"role": "MAIN", "isTrail": False, "accountId": "DEMO-ACCOUNT", "exchSym": "XCME:MES.Z26",
                     "side": "BUY", "quantity": 1.0, "limitPrice": 5972.5, "duration": "DAY", "filledQuantity": 0,
                     "status": "CANCELED", "updateTime": "2026-11-20T18:30:41.432000000Z",
                     "legId": "10739841794869197542-99373973", "kind": "LIMIT"}]}


def v3_orders():
    print("\nv3 orders:")
    ib.API = "v3"
    trader = ib.Conn("trader", 30)
    check("a v3 id is used as given", ib.full_id(830193898568986) == "830193898568986")
    check("an exit's id names its order and role", ib.split_id("830193898568986.SL") == ("830193898568986", "STOP_LOSS")
          and ib.split_id("830193898568986.TP") == ("830193898568986", "TAKE_PROFIT")
          and ib.split_id("830193898568986") == ("830193898568986", None))
    b = book()
    w = ib.V3()
    rows = w.leg_rows(V3_FAST)
    check("a v3 order is one row in v2's shape", len(rows) == 1 and rows[0]["orderId"] == "830193898568986"
          and rows[0]["orderType"] == "LIMIT" and rows[0]["limitPrice"] == 5972.5, str(rows))
    check("CANCELED (v3's spelling) is done and reads Cancelled", ib.done(rows[0]) and ib.status_of(rows[0]) == "Cancelled")
    check("its leg id maps to the order", w.legs.get("10739841794869197542-99373973") == "830193898568986")
    replaced = {**V3_FAST, "legs": [{**V3_FAST["legs"][0], "status": "REPLACED"}]}
    check("v3's REPLACED (modified, still working) is working", not ib.done(w.leg_rows(replaced)[0]))

    bracket = {**V3_FAST, "orderType": "ORDER", "orderId": "900", "clOrdId": "ai30:probe",
               "legs": [{**V3_FAST["legs"][0], "status": "NEW", "limitPrice": 6000.0, "legId": "L-900"}]}
    b.add("900", trader, "probe", bracket={"side": "BUY", "ref": 6000.0, "stop": 5990.0, "target": 6020.0,
                                           "anchored": False, "disabled": []})
    rows = w.leg_rows(bracket)
    by = {r["orderId"]: r for r in rows}
    check("an unfilled bracket shows its entry and both exits", sorted(by) == ["900", "900.SL", "900.TP"], str(sorted(by)))
    check("the exits wait for the fill, at the prices asked",
          by["900.SL"]["status"] == "WAITING" and by["900.SL"]["stopPrice"] == 5990.0
          and by["900.TP"]["limitPrice"] == 6020.0 and by["900.SL"]["side"] == "SELL"
          and by["900.SL"]["parentOrderId"] == "900", str(by["900.SL"]))
    check("the entry lists its exits as children", by["900"]["childOrders"] == ["900.SL", "900.TP"])
    b.update("900", bracket={**b.get("900")["bracket"], "disabled": ["TAKE_PROFIT"]})
    check("a switched-off exit reads Cancelled", ib.status_of({r["orderId"]: r for r in w.leg_rows(bracket)}["900.TP"]) == "Cancelled")
    dead = {**bracket, "legs": [{**bracket["legs"][0], "status": "CANCELED"}]}
    check("an entry cancelled unfilled takes its exits with it",
          all(ib.done(r) for r in w.leg_rows(dead)))
    sent = {**bracket, "legs": [{**bracket["legs"][0], "status": "FILLED", "filledQuantity": 1, "avgFillPrice": 5999.75},
                                {"role": "STOP_LOSS", "legId": "L-901", "exchSym": "XCME:MES.Z26", "side": "SELL",
                                 "quantity": 1.0, "kind": "STOP", "stopPrice": 5990.0, "status": "NEW"}]}
    by = {r["orderId"]: r for r in w.leg_rows(sent)}
    check("once sent, an exit is Ironbeam's own leg", by["900.SL"]["status"] == "NEW" and by["900.SL"]["stopPrice"] == 5990.0
          and w.legs.get("L-901") == "900.SL")

    ib.BOOK = book()
    check("an order not in the book is still known as this broker's by its clOrdId",
          (ib.owner("900.SL", {"clOrdId": "ai30:probe"}) or {}).get("client_id") == 30
          and ib.owner("901", {"clOrdId": "someone-else"}) is None)
    check("the clOrdId carries client id and order_ref", ib.client_tag(trader, "breakout") == "ai30:breakout")

    print("\nv3 exits on the position (oca_group):")
    leg = {"role": "POSITION_STOP_LOSS", "legId": "L-950", "exchSym": "XCME:MES.H27", "side": "SELL", "quantity": 2.0,
           "kind": "STOP", "stopPrice": 7306.75, "duration": "DAY", "status": "NEW", "filledQuantity": 0}
    stop = {"orderId": "950", "orderType": "POSITION_STOP_LOSS", "clOrdId": "ai30:cp:9:stop", "legs": [leg]}
    rows = w.leg_rows(stop)
    check("one standing alone is one row under its own id", [r["orderId"] for r in rows] == ["950"], str(rows))
    check("and says it is linked to the position", ib.trade_dict(rows[0], {}, 30).get("linked_exit") is True
          and "linked_exit" not in ib.trade_dict(w.leg_rows(V3_FAST)[0], {}, 30))
    sent, position = [], [2.0]
    saved = ib.held, ib.place_v3, ib.POSITION_WAIT_SEC, ib.SESSION
    ib.held, ib.POSITION_WAIT_SEC = (lambda symbol: position[0]), 0.0
    ib.place_v3 = lambda order: sent.append(order) or "951"
    ib.SESSION = type("S", (), {"account": staticmethod(lambda: "1")})()

    def exit_order(action, quantity, kind, limit=None, stop=None):
        return ib.place_exit_v3(trader, "XCME:MES.H27", action, quantity, kind, limit, stop, "cp:9:x")
    try:
        exit_order("SELL", 2, "STP", stop=7306.75)
        exit_order("SELL", 2, "LMT", limit=7427.25)
        check("a stop and a target go out as exits on the position, at absolute prices",
              [(o["orderType"], o["legs"][0].get("stopPrice"), o["legs"][0].get("limitPrice")) for o in sent]
              == [("POSITION_STOP_LOSS", 7306.75, None), ("POSITION_TAKE_PROFIT", None, 7427.25)], str(sent))
        check("one on the wrong side of the position is refused",
              refused(exit_order, "BUY", 2, "STP", stop=7500.0) is not None)
        check("one for more than is held is refused", refused(exit_order, "SELL", 3, "STP", stop=7306.75) is not None)
        position[0] = 3.0
        check("an entry that filled again meanwhile does not refuse the stop", exit_order("SELL", 2, "STP", stop=7306.75))
        position[0] = 0.0
        check("with no position it is refused", refused(exit_order, "SELL", 2, "STP", stop=7306.75) is not None)
        check("a stop-limit is refused", refused(exit_order, "SELL", 2, "STP LMT", limit=1.0, stop=1.0) is not None)
    finally:
        ib.held, ib.place_v3, ib.POSITION_WAIT_SEC, ib.SESSION = saved

    print("\nv3 bracket exits measured from the entry:")
    check("long: stop below, target above", ib.exit_offsets("BUY", 6000.0, 5990.0, 6020.0) == (10.0, 20.0))
    check("short: stop above, target below", ib.exit_offsets("SELL", 6000.0, 6010.0, 5970.0) == (10.0, 30.0))
    check("a stop on the wrong side of the entry is refused", refused(ib.exit_offsets, "BUY", 6000.0, 6005.0, 6020.0) is not None)
    check("offset_from recovers what was sent", ib.offset_from({"side": "BUY", "ref": 6000.0, "stop": 5990.0,
                                                                "target": 6020.0}, "TAKE_PROFIT") == 20.0)

    print("\nv3 quotes:")
    q = ib.quote_fields_v3({"exchSym": "XCME:MES.Z26", "last": 6966.5, "lastSize": 1, "bid": 6965.75, "bidSize": 2,
                            "ask": 6966.75, "askSize": 1, "previousSettlementPrice": 7197.25,
                            "settlementPrice": 6935.0, "totalVolume": 2602026, "openInterest": 327379,
                            "tradeTime": 1795211999943, "sessionDate": 20261120})
    check("v3 quote fields on the surface's names", q["bid"] == 6965.75 and q["ask_size"] == 1.0
          and q["prior_close"] == 7197.25 and q["settle"] == 6935.0 and q["volume"] == 2602026.0
          and q["session_date"] == "20261120" and q["time"].startswith("2026-11-20"), str(q))
    c = ib.contract_of({"exchSym": "XCME:MES.Z26", "securityType": "FUT", "pointValue": 5.0})
    check("v3 with no v2 definition: dollars per point from value / price", c.get("multiplier") == 5.0, str(c))
    ib.API = "v2"


ACCT = "51431106-"


def fill(update_id, order, sym, side, qty, price, ordered, total, when):
    return {"orderUpdateId": update_id, "orderId": ACCT + order, "exchSym": sym, "side": side,
            "fillQuantity": qty, "fillPrice": price, "quantity": ordered, "fillTotalQuantity": total,
            "fillDate": when, "timeOrderEvent": 0}


# The demo account's fills, 2026-12-14..17, as broker.db and fills.json kept
# them. The 6A sell came twice, 17 ms apart under two ids, on an order for 1;
# Ironbeam's raw records of 12-15 were not kept, so the repeat's running total
# (fillTotalQuantity 1, the same execution reported again) is reconstructed.
FILLS_DEC = [
    fill("10347961797201766463-61703", "831835381391709", "XCME:6J.H27", "SELL", 1.0, 0.0062295, 1.0, 1.0,
         "2026-12-14T08:32:00+00:00"),
    fill("e-m6e-sell", "831835381391708", "XCME:M6E.H27", "SELL", 3.0, 1.0792, 3.0, 3.0, "2026-12-14T14:44:58+00:00"),
    fill("10347961797201766463-152171", "831835381391712", "XCME:MES.H27", "SELL", 1.0, 7049.0, 1.0, 1.0,
         "2026-12-14T21:00:00+00:00"),
    fill("10347961797201766463-367931", "831944030663178", "XCME:6A.H27", "SELL", 1.0, 0.6438, 1.0, 1.0,
         "2026-12-15T01:00:40.426+00:00"),
    fill("10336961797029220621-212171", "831944030663178", "XCME:6A.H27", "SELL", 1.0, 0.6438, 1.0, 1.0,
         "2026-12-15T01:00:40.443+00:00"),
    fill("10347961797201766463-818837", "832042680704041", "XCME:MES.H27", "BUY", 1.0, 7015.0, 1.0, 1.0,
         "2026-12-16T09:12:49+00:00"),
    fill("10375491797455875627-247682", "832150860147013", "XCME:6A.H27", "BUY", 1.0, 0.641, 1.0, 1.0,
         "2026-12-17T09:24:57+00:00"),
    fill("10375491797455875627-260915", "3127736", "XCME:6J.H27", "BUY", 2.0, 0.0062245, 2.0, 2.0,
         "2026-12-17T12:23:45+00:00"),
    fill("e-m6e-buy", "3128663", "XCME:M6E.H27", "BUY", 2.0, 1.0741, 2.0, 2.0, "2026-12-17T12:23:48+00:00"),
    fill("e-6j-sell", "3128810", "XCME:6J.H27", "SELL", 1.0, 0.00622, 1.0, 1.0, "2026-12-17T12:23:54+00:00"),
]

# GET /account/positions on the demo account, 2026-12-17 12:37 UTC
# (tests/ironbeam_raw_account.py demo --v3), the account id left out.
LISTED_DEC17 = {"positions": [
    {"exchSym": "XCME:6A.H27", "positionId": "487291024164189", "quantity": 1.0, "price": 0.6438,
     "dateOpened": "20261215", "side": "SHORT", "unrealizedPL": 165.0},
    {"exchSym": "XCME:6A.H27", "positionId": "487146740080302", "quantity": 1.0, "price": 0.6438,
     "dateOpened": "20261215", "side": "SHORT", "unrealizedPL": 165.0},
    {"exchSym": "XCME:M6E.H27", "positionId": "487330618380194", "quantity": 1.0, "price": 1.0792,
     "dateOpened": "20261214", "side": "SHORT", "unrealizedPL": 53.75},
    {"exchSym": "XCME:M6E.H27", "positionId": "487238612104994", "quantity": 3.0, "price": 1.0792,
     "dateOpened": "20261214", "side": "SHORT", "unrealizedPL": 161.25},
    {"exchSym": "XCME:6J.H27", "positionId": "487238612104979", "quantity": 1.0, "price": 0.0062295,
     "dateOpened": "20261214", "side": "SHORT", "unrealizedPL": -37.5},
    {"exchSym": "XCME:MES.H27", "positionId": "487238612105017", "quantity": 1.0, "price": 7049.0,
     "dateOpened": "20261214", "side": "SHORT", "unrealizedPL": -377.5},
]}


class ListingWire:
    """WIRE for positions and fills only, answering from the records above."""

    def __init__(self, listed, fills=()):
        self.listed = listed
        self.pending = list(fills)

    def positions(self):
        return self.listed

    def fills(self):
        out, self.pending = self.pending, []
        return out


def ledger_against_listing():
    import asyncio
    print("\nfill ledger and the listed positions (demo account, 2026-12-14..17):")
    book()
    saved = ib.WIRE, ib.contracts_for, ib.quotes_for
    try:
        ib.contracts_for = lambda symbols: {s: ib.contract_of({}, s) for s in symbols if s}
        ib.quotes_for = lambda symbols: {}
        ib.WIRE = ListingWire(LISTED_DEC17, FILLS_DEC)
        ib.FILLS = ib.FillLedger(os.path.join(tempfile.mkdtemp(prefix="ironbeam-offline-"), "fills.json"))
        ib.FILLS.state["seeded"] = True
        ib.FILLS.sync()
        led = ib.FILLS.state
        check("the 6A sell reported twice is kept once; the repeat is set aside",
              [d["exec_id"] for d in led["duplicates"]] == ["10336961797029220621-212171"]
              and len([r for r in led["fills"] if "6A" in r["contract"].get("exch_sym", "")]) == 2,
              str(led["duplicates"]))
        check("fills net: 6A, 6J and MES flat, M6E short 1",
              ib.fills_net("XCME:6A.H27") == 0 and ib.fills_net("XCME:6J.H27") == 0
              and ib.fills_net("XCME:MES.H27") == 0 and ib.fills_net("XCME:M6E.H27") == -1,
              str({k: v["qty"] for k, v in led["basis"].items()}))

        partial = ib.FillLedger(os.path.join(tempfile.mkdtemp(prefix="ironbeam-offline-"), "fills.json"))
        partial.state["seeded"] = True
        partial.take([fill("p1", "77", "XCME:MNQ.Z26", "SELL", 1.0, 26591.5, 2.0, 1.0, "2026-12-07T13:45:45+00:00"),
                      fill("p2", "77", "XCME:MNQ.Z26", "SELL", 1.0, 26591.25, 2.0, 2.0, "2026-12-07T13:45:46+00:00")])
        check("an order for 2 filled as 1 and 1 keeps both fills",
              not partial.state["duplicates"] and partial.state["basis"]["XCME:MNQ.Z26"]["qty"] == -2.0,
              str(partial.state["basis"]))
        partial.take([fill("p3", "78", "XCME:MNQ.Z26", "BUY", 2.0, 26600.0, 2.0, None, "2026-12-08T02:09:23+00:00"),
                      fill("p4", "78", "XCME:MNQ.Z26", "BUY", 2.0, 26600.0, 2.0, None, "2026-12-08T02:09:23+00:00")])
        check("with no running total, a fill past the order's quantity is set aside",
              [d["exec_id"] for d in partial.state["duplicates"]] == ["p4"]
              and partial.state["basis"]["XCME:MNQ.Z26"]["qty"] == 0.0, str(partial.state["basis"]))

        rows = asyncio.run(ib.positions(ib.Conn("trader", 30)))
        check("every listed position comes with its position_id and date_opened",
              len(rows) == 6 and all(r.get("position_id") and r.get("date_opened") for r in rows),
              str([(r.get("position_id"), r.get("date_opened")) for r in rows]))
        check("the rows are the listing, nothing added beside it",
              not any("listed_total" in r or "fills_net" in r for r in rows), str(rows[0]))
        net = {s: ib.fills_net(s) for s in ("XCME:6A.H27", "XCME:M6E.H27", "XCME:6J.H27", "XCME:MES.H27")}
        check("reading positions brings the basis to the listing: 6A -2, M6E -4, 6J -1, MES -1",
              net == {"XCME:6A.H27": -2.0, "XCME:M6E.H27": -4.0, "XCME:6J.H27": -1.0, "XCME:MES.H27": -1.0}, str(net))
        moved = {r["exch_sym"]: (r["basis_qty"], r["listed_qty"]) for r in led["reconciled"]}
        check("each contract moved is kept under reconciled with both numbers",
              moved == {"XCME:6A.H27": (0.0, -2.0), "XCME:M6E.H27": (-1.0, -4.0),
                        "XCME:6J.H27": (0.0, -1.0), "XCME:MES.H27": (0.0, -1.0)}, str(moved))
        check("the seeded basis takes the rows' price",
              led["basis"]["XCME:M6E.H27"]["avg"] == 1.0792 and led["basis"]["XCME:MES.H27"]["avg"] == 7049.0,
              str(led["basis"]))
        asyncio.run(ib.positions(ib.Conn("trader", 30)))
        check("a second read with the listing unchanged moves nothing", len(led["reconciled"]) == 4)

        check("close_position sizes from the listing: 6J short 1",
              ib.close_size("XCME:6J.H27", None) == (-1.0, 1.0))
        check("M6E listed as 3 and 1 closes as 4", ib.close_size("XCME:M6E.H27", None) == (-4.0, 4.0))
        check("with quantity given it closes that much", ib.close_size("XCME:M6E.H27", 1.0) == (-4.0, 1.0))

        # 2026-12-17 13:14-13:16 UTC: the trader bought back every listed
        # position, and Ironbeam listed nothing after (no margin, open equity 0).
        ib.WIRE = ListingWire({"positions": []}, [
            fill("10375491797455875627-262529", "3187802", "XCME:MES.H27", "BUY", 1.0, 7124.75, 1.0, 1.0,
                 "2026-12-17T13:14:11+00:00"),
            fill("10375491797455875627-262550", "3187907", "XCME:6J.H27", "BUY", 1.0, 0.006248, 1.0, 1.0,
                 "2026-12-17T13:14:12+00:00"),
            fill("10375491797455875627-262562", "3187988", "XCME:6A.H27", "BUY", 2.0, 0.64295, 2.0, 2.0,
                 "2026-12-17T13:14:13+00:00"),
            fill("10375491797455875627-262739", "3129437", "XCME:M6E.H27", "BUY", 1.0, 1.076, 1.0, 1.0,
                 "2026-12-17T13:16:40.456+00:00"),
            fill("10375491797455875627-262742", "3187721", "XCME:M6E.H27", "BUY", 3.0, 1.076, 3.0, 3.0,
                 "2026-12-17T13:16:40.458+00:00")])
        rows = asyncio.run(ib.positions(ib.Conn("trader", 30)))
        buybacks = {"10375491797455875627-" + n for n in ("262529", "262550", "262562", "262739", "262742")}
        closing = [r for r in led["fills"] if r["exec_id"] in buybacks]
        check("the buy-backs close the listed shorts: each has a realized P&L",
              len(closing) == 5 and all(r.get("realized_pnl") is not None for r in closing),
              str([(r["exec_id"], r.get("realized_pnl")) for r in closing]))
        mes = next((r for r in closing if r["exec_id"].endswith("262529")), {})
        point = float((mes.get("contract") or {}).get("multiplier") or 1.0)
        check("MES short from the listing's 7049, bought at 7124.75: -75.75 a point, less the commission",
              mes.get("realized_pnl") == round(-(7124.75 - 7049.0) * point - mes.get("commission", 0.0), 2), str(mes))
        check("then nothing listed, the basis flat, and nothing reconciled",
              rows == [] and not any(ib.fills_net(s) for s in net) and len(led["reconciled"]) == 4,
              str({s: ib.fills_net(s) for s in net}))
        check("close_position on a contract not listed is refused",
              refused(ib.close_size, "XCME:MES.H27", None) is not None)
    finally:
        ib.WIRE, ib.contracts_for, ib.quotes_for = saved


def config():
    print("\nconfiguration:")
    secrets = os.path.expanduser("~/.config/aitrader/secrets.toml")
    if not os.path.exists(secrets):
        print("SKIP  (no secrets.toml here: the Backend reads its keys)")
        return
    state = tempfile.mkdtemp(prefix="ironbeam-offline-")
    base = {"roles": {"trader": 30}}
    try:
        ib.Backend({**base, "environment": "live", "api": "v3"}, state, lambda k, d: None)
        msg = None
    except ValueError as exc:
        msg = str(exc)
    check("v3 on live with no host is refused (Ironbeam's live deployment serves v2)", msg is not None, msg or "")
    try:
        ib.Backend({**base, "environment": "demo", "api": "v4"}, state, lambda k, d: None)
        msg = None
    except ValueError as exc:
        msg = str(exc)
    check("an unknown api is refused", msg is not None, msg or "")
    be = ib.Backend({**base, "environment": "demo", "api": "v3"}, state, lambda k, d: None)
    check("v3 on demo: api.ironbeamapi.com, its own tools, a v2 session for tick sizes",
          ib.SESSION.host == "api.ironbeamapi.com" and ib.SESSION.base.endswith("/v3")
          and be.tools["cancel_order"] is ib.cancel_order_v3 and ib.REF is not None
          and ib.REF.host == "demo.ironbeamapi.com", ib.SESSION.base)
    be = ib.Backend({**base, "environment": "demo"}, state, lambda k, d: None)
    check("api left out is v2, as before", ib.API == "v2" and ib.SESSION.base == "https://demo.ironbeamapi.com/v2"
          and be.tools["cancel_order"] is ib.cancel_order and ib.REF is None)


class ReplayedSocket:
    """A v3 stream that hands back recorded frames, then nothing (each recv
    times out), as a socket gone quiet does."""

    def __init__(self, frames):
        self.frames = list(frames)
        self.sent = []

    def send(self, text):
        self.sent.append(text)

    def recv(self, timeout=None):
        if self.frames:
            return self.frames.pop(0)
        raise TimeoutError

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def bars_two_passes():
    """Ironbeam's own frames of a 1,500-bar 15-minute read of MCL F27
    (tests/ironbeam_v3_probe.py --stream-bars --load 1500 --dump, 2026-12-17):
    the history comes as two passes over the same bars, each with some of
    their fields (c,d,o,v and c,h,l,tc). Every bar must come out whole."""
    import json
    print("\nv3 bars sent in two passes (MCL F27, 15 minutes, 1,500 bars):")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data",
                        "ironbeam-bars-MCLF27-15min-two-pass-20261217.jsonl")
    with open(path, encoding="utf-8") as fh:
        frames = [line for line in fh if line.strip()]
    passes = {}
    for f in frames:
        for b in json.loads(f).get("bars") or []:
            passes.setdefault(",".join(sorted(b)), set()).add(b["t"])
    check("the recording holds two passes with different fields over the same bars",
          len(passes) == 2 and len(set.intersection(*passes.values())) >= 1400, str({k: len(v) for k, v in passes.items()}))
    saved = ib.open_v3_socket
    try:
        ib.open_v3_socket = lambda: ReplayedSocket(frames)
        rows = ib.bars_v3("XNYM:MCL.F27", ib.BAR_TYPES["15 mins"], 1500)
    finally:
        ib.open_v3_socket = saved
    whole = [r for r in rows.values() if all(r.get(k) is not None for k in ("open", "high", "low", "close", "volume"))]
    check("every bar has open, high, low, close and volume (merged, not the last pass's alone)",
          len(rows) >= 1400 and len(whole) == len(rows), f"{len(whole)} whole of {len(rows)}")
    first = json.loads(frames[1])["bars"][0] if len(frames) > 1 else {}
    row = rows.get(first.get("t")) or {}
    check("a bar's values are Ironbeam's own", all(row.get(name) == ib.num(first[key])
                                                   for key, name in ib.FIELDS_V3.items() if key in first and key != "tc"),
          str((first, row)))


if __name__ == "__main__":
    sys.exit(main())
