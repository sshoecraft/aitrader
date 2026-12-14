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


if __name__ == "__main__":
    sys.exit(main())
