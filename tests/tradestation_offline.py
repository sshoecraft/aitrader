#!/usr/bin/env python3
"""The TradeStation backend's parts that need no TradeStation login.

    python3 tests/tradestation_offline.py
    docker run --rm -v ~/src/aitrader:/src:ro aitrader:latest python3 /src/tests/tradestation_offline.py

What it checks, without a session:
  - contract specs become TradeStation symbols (stocks, dated futures,
    continuous futures, options) and the specs it cannot place are refused
  - TradeAction: futures BUY/SELL; a stock sells short or buys to cover and
    an option opens or closes by the position; an order that would turn a
    position the other way is refused (TradeStation takes it as two orders)
  - order bodies: types, trailing stops, MOC/LOC, GTD, extended-hours
    durations (stocks only)
  - a future's contract month comes from its symbol's month code, not from
    its last trading day
  - market hours from the exchange calendars, in IBKR's hours format, read
    back by the IBKR parser
  - realized P&L by average cost, net of both sides' commissions, against
    the paper round trip in docs/broker.md (1 MES bought 7706.25, sold
    7708.25, $0.61 each side: IBKR reported $8.78)

What only a TradeStation session can check (SIM): sign-in, accounts,
balances, positions, quotes, bars, depth, placing, modifying and cancelling,
brackets, the order stream and fills.
"""

import datetime as dt
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError  # noqa: E402
from aitrader.broker.backends import session_hours, tradestation as ts, exchange_hours  # noqa: E402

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
    check("stock", ts.resolve({"symbol": "aapl"}) == ("AAPL", None))
    check("dated future from YYYYMM", ts.resolve({"symbol": "MES", "sec_type": "FUT", "expiry": "202612"})[0] == "MESZ26")
    check("dated future from YYYYMMDD", ts.resolve({"symbol": "MCL", "sec_type": "FUT", "expiry": "20270319"})[0] == "MCLH27")
    check("continuous future", ts.resolve({"symbol": "ES", "sec_type": "CONTFUT"})[0] == "@ES")
    check("option", ts.resolve({"symbol": "MSFT", "sec_type": "OPT", "expiry": "20261218", "strike": 450,
                                "right": "P"})[0] == "MSFT 261218P450")
    check("option, fractional strike", ts.resolve({"symbol": "SPY", "sec_type": "OPT", "expiry": "20261120",
                                                   "strike": 600.5, "right": "C"})[0] == "SPY 261120C600.5")
    check("ts_symbol wins", ts.resolve({"ts_symbol": "MNQZ26", "symbol": "X"})[0] == "MNQZ26")
    check("IBKR con_id refused", refused(ts.resolve, {"con_id": 265598}) is not None)
    check("forex refused", refused(ts.resolve, {"symbol": "EUR.USD", "sec_type": "CASH"}) is not None)
    check("unknown key refused", refused(ts.resolve, {"symbol": "AAPL", "colour": "red"}) is not None)

    print("\nTradeAction:")
    check("future buy", ts.trade_action("FUT", "BUY", 1, 0) == "BUY")
    check("future sell flat", ts.trade_action("FUT", "SELL", 1, 0) == "SELL")
    check("stock buy flat", ts.trade_action("STK", "BUY", 10, 0) == "BUY")
    check("stock sell long", ts.trade_action("STK", "SELL", 10, 10) == "SELL")
    check("stock sell flat -> short", ts.trade_action("STK", "SELL", 10, 0) == "SELLSHORT")
    check("stock buy short -> cover", ts.trade_action("STK", "BUY", 5, -10) == "BUYTOCOVER")
    check("option buy flat -> to open", ts.trade_action("OPT", "BUY", 1, 0) == "BUYTOOPEN")
    check("option sell long -> to close", ts.trade_action("OPT", "SELL", 1, 2) == "SELLTOCLOSE")
    check("option sell flat -> to open", ts.trade_action("OPT", "SELL", 1, 0) == "SELLTOOPEN")
    check("stock sell past the long refused", refused(ts.trade_action, "STK", "SELL", 15, 10) is not None)
    check("stock cover past the short refused", refused(ts.trade_action, "STK", "BUY", 15, -10) is not None)
    check("bad action refused", refused(ts.trade_action, "STK", "HOLD", 1, 0) is not None)

    print("\norder bodies:")
    b = ts.order_request("A1", "MESZ26", "FUT", "BUY", 1, "LMT", limit_price=7700.25)
    check("futures limit", b["OrderType"] == "Limit" and b["LimitPrice"] == "7700.25" and b["Quantity"] == "1"
          and b["TradeAction"] == "BUY" and b["TimeInForce"] == {"Duration": "DAY"}, str(b))
    b = ts.order_request("A1", "AAPL", "STK", "SELL", 10, "STP", stop_price=180, position=10, outside_rth=True)
    check("stock stop, extended hours -> DYP", b["OrderType"] == "StopMarket" and b["StopPrice"] == "180"
          and b["TimeInForce"]["Duration"] == "DYP", str(b))
    b = ts.order_request("A1", "MESZ26", "FUT", "SELL", 1, "STP", stop_price=7650, outside_rth=True)
    check("futures stop ignores outside_rth (Globex)", b["TimeInForce"]["Duration"] == "DAY", str(b))
    b = ts.order_request("A1", "AAPL", "STK", "SELL", 10, "TRAIL", trail_percent=2.5, position=10)
    check("trailing stop by percent", b["OrderType"] == "StopMarket"
          and b["AdvancedOptions"] == {"TrailingStop": {"Percent": "2.5"}}, str(b))
    b = ts.order_request("A1", "AAPL", "STK", "BUY", 10, "MOC")
    check("MOC -> Market, CLO", b["OrderType"] == "Market" and b["TimeInForce"] == {"Duration": "CLO"}, str(b))
    b = ts.order_request("A1", "AAPL", "STK", "BUY", 10, "LMT", limit_price=150, tif="GTD",
                         good_till="20261231 16:00:00 US/Eastern")
    check("GTD expiration", b["TimeInForce"] == {"Duration": "GTD", "Expiration": "2026-12-31T00:00:00Z"}, str(b))
    check("LMT without price refused", refused(ts.order_request, "A1", "AAPL", "STK", "BUY", 1, "LMT") is not None)
    check("TRAIL LIMIT refused", refused(ts.order_request, "A1", "AAPL", "STK", "BUY", 1, "TRAIL LIMIT") is not None)
    check("cash_quantity refused", refused(ts.refuse_unsupported, cash_quantity=100) is not None)
    check("oca_group refused", refused(ts.refuse_unsupported, oca_group="g1") is not None)

    print("\ncontracts:")
    c = ts.contract_of({"Symbol": "MCLZ26", "Root": "MCL", "AssetType": "FUTURE", "Exchange": "NYMEX",
                        "ExpirationDate": "2026-11-19T00:00:00Z", "PriceFormat": {"PointValue": "100"}})
    check("contract month from the month code, not the last trading day",
          c.get("expiry") == "202612" and c.get("last_trade_date") == "20261119", str(c))
    check("multiplier is the point value", c.get("multiplier") == 100.0, str(c))
    c = ts.contract_of({"Symbol": "AAPL", "AssetType": "STOCK", "Exchange": "NASDAQ", "Currency": "USD"})
    check("a stock is SMART, the venue its primary_exchange",
          c.get("exchange") == "SMART" and c.get("primary_exchange") == "NASDAQ", str(c))
    c = ts.contract_of({"Symbol": "@ES", "Root": "ES", "AssetType": "FUTURE", "Underlying": "ESZ26",
                        "Exchange": "CME", "PriceFormat": {"PointValue": "50"}})
    check("continuous", c.get("sec_type") == "CONTFUT" and c.get("front") == "ESZ26", str(c))

    print("\nmarket hours:")
    now = dt.datetime.now(dt.timezone.utc)
    for sec, root, tz in (("STK", "SPY", "America/New_York"), ("FUT", "MES", "America/Chicago"),
                          ("FUT", "MCL", "America/Chicago"), ("FUT", "MGC", "America/Chicago"),
                          ("FUT", "ZC", "America/Chicago"), ("FUT", "MBT", "America/Chicago")):
        got = exchange_hours.hours_strings(sec, root, now)
        if got is None:
            check(f"{sec} {root} has hours", False)
            continue
        zone, trading_s, liquid_s = got
        trading, closed, covered = session_hours.parse(trading_s, zone)
        liquid, _, _ = session_hours.parse(liquid_s, zone)
        check(f"{sec} {root}: {len(trading)} sessions in {zone}, IBKR format parses back",
              zone == tz and len(trading) >= 4 and covered is not None and covered > now, trading_s[:70])
        if sec == "STK":
            check("stock regular session inside the extended one",
                  all(any(o <= lo and lc <= c for o, c in trading) for lo, lc in liquid))
    zc = exchange_hours.windows("CMEGlobex_Grains", now)[1]
    check("grains keep their daily break (two windows a trading day)",
          len(zc) >= 2 and any(b[0] - a[1] < dt.timedelta(hours=2) and b[0] > a[1] for a, b in zip(zc, zc[1:])))
    check("unknown root has no hours (not another product's)",
          exchange_hours.hours_strings("FUT", "ZZZ", now) is None)

    print("\nrealized P&L:")
    with tempfile.TemporaryDirectory() as tmp:
        ledger = ts.FillLedger(os.path.join(tmp, "fills.json"))
        opened = ledger.apply("MESZ6", "BOT", 1, 7706.25, 0.61, 5.0)
        closed = ledger.apply("MESZ6", "SLD", 1, 7708.25, 0.61, 5.0)
        check("opening fill has none", opened is None)
        check("MES round trip: (7708.25 - 7706.25) x 5 - 0.61 - 0.61 = 8.78 (IBKR's figure)",
              closed == 8.78, str(closed))
        check("flat after the round trip", ledger.state["basis"]["MESZ6"]["qty"] == 0)
        ledger.apply("AAPL", "SLD", 10, 200.0, 1.0, 1.0)
        r = ledger.apply("AAPL", "BOT", 4, 190.0, 0.4, 1.0)
        check("short covered in part: (200-190) x 4 - 0.40 - 4 x 0.10 = 39.20", r == 39.2, str(r))
        r = ledger.apply("AAPL", "BOT", 10, 195.0, 1.0, 1.0)
        check("cover the rest and flip long: (200-195) x 6 - 0.60 - 6 x 0.10 = 28.80", r == 28.8, str(r))
        b = ledger.state["basis"]["AAPL"]
        check("the flip leaves 4 long at 195 carrying 0.40 commission",
              b["qty"] == 4 and b["avg"] == 195.0 and abs(b["cpu"] * 4 - 0.4) < 1e-9, str(b))

    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
