#!/usr/bin/env python3
"""The Alpaca backend's order path on a PAPER account, end to end.

    python3 tests/alpaca_paper_orders.py --keys FILE [--symbol F] [--fill]

FILE holds paper keys as for tests/alpaca_readonly.py. Refuses to run on the
live endpoint: the environment is fixed to paper here. Refuses to start if
the account holds the symbol or has any open order on it, so nothing of
anyone else's is touched.

Always (any hour; nothing fills):
  1. a 1-share BUY LMT far under the market, tagged order_ref "rt-test";
  2. modify it: the answer is a NEW order id with the same order_ref, and
     the old order reads Replaced with no order_ref (what keeps the control
     plane from taking a trailed stop's replacement for a cancellation);
  3. cancel it: Cancelled;
  4. refusals, before anything reaches Alpaca: a crypto STP (no stop-market
     on crypto), a crypto bracket, an order on a con_id.

With --fill (the stock's regular session; one share bought and sold):
  5. BUY 1 MKT: its fill comes back from executions with exec_id, the
     order's order_ref, and no realized P&L (it opened);
  6. a resting SELL STP under the market, then close_position: the stop is
     cancelled first (Alpaca would refuse the close against it), the
     position goes flat, the closing fill carries realized P&L.

With --extended (the stock's regular session for 7-9; crypto any hour):
  7. a bracket: BUY 1 at market with a take-profit far above and a stop far
     below. Both legs carry the entry's order_ref and parent_id; once the
     entry fills the target works and the stop is held (PreSubmitted). The
     stop leg is modified: the replacement keeps the order_ref and the
     parent. close_position cancels both legs and goes flat.
  8. a trailing stop: BUY 1, then SELL TRAIL 5%; modified to a 0.50 trail
     amount (a replacement, same order_ref); close_position cancels it.
  9. partial fills: a marketable BUY LMT for --partial-qty shares (default
     1500), which the paper engine fills in pieces against the IEX tape.
     Every piece is its own execution with its own exec_id; the pieces sum
     to the order; the order reads partially filled while they arrive (when
     the engine splits it: recorded, not required); the close's realized
     P&L is the average-cost arithmetic of those fills.
 10. crypto: BUY $25 of BTC/USD at market (GTC), a resting SELL STP LMT far
     below for the whole position, the stop modified, close_position: the
     stop cancelled, flat, the closing fill with realized P&L.
"""

import argparse
import asyncio
import os
import sys
import tempfile
import time
import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError  # noqa: E402
from aitrader.broker.backends import alpaca  # noqa: E402

FAILED = []
EVENTS = []


def keys_from(path):
    with open(path, "rb") as f:
        data = tomllib.load(f)
    section = data.get("alpaca") or {}
    key = section.get("api_key") or data.get("alpaca_api_key")
    secret = section.get("secret_key") or data.get("alpaca_secret_key")
    if not key or not secret:
        raise SystemExit(f"{path} holds no Alpaca keys in a known shape")
    return str(key), str(secret)


def check(label, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {label}{(': ' + str(detail)) if detail else ''}", flush=True)
    if not ok:
        FAILED.append(label)


def wait_order(call, perm_id, statuses, seconds=60.0):
    """get_order until its status is one of `statuses`; every answer seen."""
    seen = []
    deadline = time.time() + seconds
    while True:
        o = call("get_order", perm_id=perm_id)
        seen.append(o)
        if o.get("status") in statuses or time.time() > deadline:
            return o, seen
        time.sleep(0.5)


def position_of(call, alpaca_symbol):
    return [p for p in call("positions") if p["contract"].get("alpaca_symbol") == alpaca_symbol]


def wait_flat(call, alpaca_symbol, seconds=60.0):
    deadline = time.time() + seconds
    held = position_of(call, alpaca_symbol)
    while held and time.time() < deadline:
        time.sleep(1)
        held = position_of(call, alpaca_symbol)
    return held


def fills_of(call, perm_id, since):
    return [f for f in call("executions", since=since) if f.get("perm_id") == perm_id]


def extended(call, sym, last, partial_qty, steps, backend):
    since = time.strftime("%Y%m%d %H:%M:%S", time.gmtime(time.time() - 60))

    def bracket():
        # 7. the bracket
        target, stop_loss = round(last * 1.3, 2), round(last * 0.8, 2)
        b = call("place_bracket_order", contract={"symbol": sym}, action="BUY", quantity=1, take_profit=target,
                 stop_loss=stop_loss, entry_type="MKT", tif="DAY", order_ref="rt-bkt")
        entry, tp, sl = b.get("entry") or {}, b.get("take_profit") or {}, b.get("stop_loss") or {}
        check("bracket: entry and both legs answered, legs under the entry with its order_ref",
              entry.get("order_ref") == "rt-bkt" and all(
                  leg.get("parent_id") == entry.get("perm_id") and leg.get("order_ref") == "rt-bkt"
                  and leg.get("mine") is True for leg in (tp, sl)), b)
        def owners(label):
            print(f"bracket legs {label}: " + ", ".join(
                f"{leg.get('perm_id')} owner {backend.tags.get(leg.get('perm_id'), '<not cached>')} "
                f"parent {backend.legs.parents.get(leg.get('perm_id'))}" for leg in (tp, sl)), flush=True)
        owners("after placement")
        done, _ = wait_order(call, entry["perm_id"], ("Filled", "Cancelled", "Inactive"))
        owners("after the entry filled")
        check("bracket: the entry filled", done.get("status") == "Filled", done)
        time.sleep(1)
        listed = call("open_orders")
        legs = {o["perm_id"]: o for o in listed if o.get("parent_id") == entry["perm_id"]}
        tp_now, sl_now = legs.get(tp.get("perm_id"), {}), legs.get(sl.get("perm_id"), {})
        check("bracket: open_orders lists both legs under the entry", len(legs) == 2,
              [{k: o.get(k) for k in ("perm_id", "parent_id", "status", "ib_status", "order_type", "order_ref")}
               for o in listed] or "open_orders is empty")
        check("bracket: target working (Submitted), stop held (PreSubmitted)",
              tp_now.get("status") == "Submitted" and sl_now.get("status") == "PreSubmitted",
              {"target": tp_now.get("ib_status"), "stop": sl_now.get("ib_status")})
        moved = call("modify_order", perm_id=sl["perm_id"], stop_price=round(stop_loss - 0.05, 2))
        check("bracket: the modified stop is a replacement under the same entry and order_ref",
              moved.get("perm_id") != sl["perm_id"] and moved.get("parent_id") == entry["perm_id"]
              and moved.get("order_ref") == "rt-bkt" and moved.get("stop_price") == round(stop_loss - 0.05, 2),
              moved)
        old = call("get_order", perm_id=sl["perm_id"])
        check("bracket: the old stop reads Replaced", old.get("status") == "Replaced", old)
        closing = call("close_position", contract={"symbol": sym})
        check("bracket: close_position cancelled the bracket's working legs",
              {tp["perm_id"], moved["perm_id"]} <= set(closing.get("cancelled_own_orders") or [])
              or entry["perm_id"] in (closing.get("cancelled_own_orders") or []), closing)
        check("bracket: flat after the close", not wait_flat(call, sym))
        ended = [call("get_order", perm_id=p) for p in (tp["perm_id"], moved["perm_id"])]
        check("bracket: both legs ended", all(o.get("status") == "Cancelled" for o in ended),
              [(o.get("perm_id"), o.get("status"), o.get("ib_status")) for o in ended])

    def trail():
        # 8. the trailing stop
        buy = call("place_order", contract={"symbol": sym}, action="BUY", quantity=1, order_type="MKT", tif="DAY",
                   order_ref="rt-trail")
        done, _ = wait_order(call, buy["perm_id"], ("Filled", "Cancelled", "Inactive"))
        check("trail: the buy filled", done.get("status") == "Filled", done)
        trail = call("place_order", contract={"symbol": sym}, action="SELL", quantity=1, order_type="TRAIL",
                     trail_percent=5, tif="DAY", order_ref="rt-trail-stop")
        check("trail: a TRAIL 5% resting, tagged", trail.get("order_type") == "TRAIL"
              and trail.get("trail_percent") == 5 and trail.get("order_ref") == "rt-trail-stop"
              and trail.get("status") in ("Submitted", "PreSubmitted"), trail)
        time.sleep(1)
        looked = call("get_order", perm_id=trail["perm_id"])
        check("trail: get_order shows its trail stop price (high-water mark)",
              looked.get("trail_stop_price") is not None, looked)
        check("trail: trail_stop_price is the trigger, under the high-water mark by 5%",
              looked.get("trail_high_water") is not None and abs(
                  looked["trail_stop_price"] - looked["trail_high_water"] * 0.95) < 0.01, looked)
        try:
            call("modify_order", perm_id=trail["perm_id"], trail_amount=0.5)
            check("trail: an amount on a percent trail is refused", False, "it was sent")
        except BrokerError as exc:
            check("trail: an amount on a percent trail is refused", True, exc)
        retrailed = call("modify_order", perm_id=trail["perm_id"], trail_percent=3)
        check("trail: modified to 3%, a replacement with the same order_ref",
              retrailed.get("perm_id") != trail["perm_id"] and retrailed.get("trail_percent") == 3
              and retrailed.get("order_ref") == "rt-trail-stop", retrailed)
        closing = call("close_position", contract={"symbol": sym})
        check("trail: close_position cancelled the trailing stop",
              retrailed["perm_id"] in (closing.get("cancelled_own_orders") or []), closing)
        check("trail: flat after the close", not wait_flat(call, sym))

    def partial():
        # 9. partial fills
        q = call("quote", contracts=[{"symbol": sym}])[0]
        ask = q.get("ask") or q.get("last")
        big = call("place_order", contract={"symbol": sym}, action="BUY", quantity=partial_qty, order_type="LMT",
                   limit_price=round(ask + 0.02, 2), tif="DAY", order_ref="rt-partial")
        done, seen = wait_order(call, big["perm_id"], ("Filled", "Cancelled", "Inactive"), seconds=300)
        partial_reads = [o for o in seen if 0 < (o.get("filled") or 0) < partial_qty]
        # The order can read Filled before Alpaca's FILL activities are
        # readable: wait for the executions to account for it.
        deadline = time.time() + 60
        pieces = fills_of(call, big["perm_id"], since)
        while sum(f["shares"] for f in pieces) < (done.get("filled") or 0) and time.time() < deadline:
            time.sleep(1)
            pieces = fills_of(call, big["perm_id"], since)
        print(f"partial: {len(pieces)} executions; {len(partial_reads)} reads partly filled "
              f"({sorted({o.get('ib_status') for o in partial_reads})}); final {done.get('status')} "
              f"{done.get('filled')}")
        check("partial: the order filled in full", done.get("status") == "Filled" and done.get("filled") == partial_qty,
              done)
        check("partial: every execution has its own exec_id and the order's order_ref",
              pieces and len({f["exec_id"] for f in pieces}) == len(pieces)
              and all(f.get("order_ref") == "rt-partial" for f in pieces), pieces)
        check("partial: the executions sum to the order", abs(sum(f["shares"] for f in pieces) - partial_qty) < 1e-9,
              sum(f["shares"] for f in pieces))
        if len(pieces) < 2 and not partial_reads:
            print("partial: the paper engine filled it in one piece this time; the split path was not exercised")
        cost = sum(f["shares"] * f["price"] for f in pieces) / partial_qty
        closing = call("close_position", contract={"symbol": sym})
        check("partial: flat after the close", not wait_flat(call, sym, seconds=300))
        deadline = time.time() + 60
        sold = fills_of(call, closing["close_order"]["perm_id"], since)
        while sum(f["shares"] for f in sold) < partial_qty and time.time() < deadline:
            time.sleep(1)
            sold = fills_of(call, closing["close_order"]["perm_id"], since)
        expected = sum(f["shares"] * (f["price"] - cost) for f in sold)
        got = sum(f.get("realized_pnl") or 0 for f in sold)
        check("partial: realized P&L on the close is the average-cost arithmetic of the pieces",
              sold and abs(got - expected) < 0.01 and sum(f["shares"] for f in sold) == partial_qty,
              {"realized": round(got, 4), "expected": round(expected, 4), "pieces_sold": len(sold)})

    def crypto():
        # 10. crypto
        coin = "BTC/USD"
        buy = call("place_order", contract={"symbol": coin}, action="BUY", cash_quantity=25, order_type="MKT",
                   tif="GTC", order_ref="rt-coin")
        done, _ = wait_order(call, buy["perm_id"], ("Filled", "Cancelled", "Inactive"))
        check("crypto: $25 market buy filled", done.get("status") == "Filled", done)
        time.sleep(1)
        held = position_of(call, coin)
        check("crypto: a position", bool(held), held)
        if held:
            qty = abs(held[0]["position"])
            price = done.get("avg_fill_price") or last
            stop = call("place_order", contract={"symbol": coin}, action="SELL", quantity=qty, order_type="STP LMT",
                        stop_price=round(price * 0.5, 2), limit_price=round(price * 0.49, 2), tif="GTC",
                        order_ref="rt-coin-stop")
            check("crypto: STP LMT resting for the whole position", stop.get("order_type") == "STP LMT"
                  and stop.get("status") in ("Submitted", "PreSubmitted"), stop)
            moved = call("modify_order", perm_id=stop["perm_id"], stop_price=round(price * 0.45, 2),
                         limit_price=round(price * 0.44, 2))
            check("crypto: the modified stop is a replacement with the same order_ref",
                  moved.get("perm_id") != stop["perm_id"] and moved.get("order_ref") == "rt-coin-stop", moved)
            try:
                call("close_position", contract={"symbol": coin})
                check("crypto: a close at the default DAY is refused before Alpaca", False, "it was sent")
            except BrokerError as exc:
                check("crypto: a close at the default DAY is refused before Alpaca", "GTC or IOC" in str(exc), exc)
            still = call("get_order", perm_id=moved["perm_id"])
            check("crypto: the refused close left the stop working",
                  still.get("status") in ("Submitted", "PreSubmitted"), still)
            closing = call("close_position", contract={"symbol": coin}, tif="GTC")
            check("crypto: close_position cancelled the stop", moved["perm_id"] in
                  (closing.get("cancelled_own_orders") or []), closing)
            check("crypto: flat after the close", not wait_flat(call, coin))
            time.sleep(2)
            sold = fills_of(call, closing["close_order"]["perm_id"], since)
            check("crypto: the closing fill is CRYPTO with realized P&L",
                  sold and all(f["contract"].get("sec_type") == "CRYPTO" and "realized_pnl" in f for f in sold), sold)


    regular = call("market_status", contracts=[{"symbol": sym}])[0].get("regular_open_now")
    for name, step, needs_session in (("bracket", bracket, True), ("trail", trail, True),
                                      ("partial", partial, True), ("crypto", crypto, False)):
        if name not in steps:
            continue
        if needs_session and not regular:
            print(f"\n{sym}'s regular session is not open; the {name} step is skipped")
            continue
        step()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keys", required=True)
    parser.add_argument("--symbol", default="F")
    parser.add_argument("--fill", action="store_true")
    parser.add_argument("--extended", action="store_true")
    parser.add_argument("--partial-qty", type=int, default=1500)
    parser.add_argument("--steps", default="bracket,trail,partial,crypto",
                        help="which --extended steps to run (comma-separated)")
    args = parser.parse_args()
    key, secret = keys_from(os.path.expanduser(args.keys))
    alpaca.load_keys = lambda path=alpaca.SECRETS_PATH: (key, secret)
    backend = alpaca.Backend({"environment": "paper", "roles": {"trader": 30, "dashboard": 80}},
                             tempfile.mkdtemp(prefix="alpaca-orders-"), lambda k, d: EVENTS.append((k, d)))
    if backend.host != alpaca.TRADING_HOSTS["paper"]:
        raise SystemExit("not the paper endpoint; refusing")
    backend.start()
    time.sleep(3)

    def call(tool, **kw):
        return asyncio.run(backend.call_tool("trader", tool, kw))

    def refused(label, tool, **kw):
        try:
            call(tool, **kw)
        except BrokerError as exc:
            check(label, True, exc)
            return
        check(label, False, "it was not refused")

    sym = args.symbol.upper()
    untouchable = [sym] + (["BTC/USD"] if args.extended else [])
    held = [p for p in call("positions") if p["contract"].get("alpaca_symbol") in untouchable]
    working = [o for o in call("open_orders") if o["contract"].get("alpaca_symbol") in untouchable]
    if held or working:
        raise SystemExit(f"the account holds or has orders on one of {untouchable}; choose another --symbol")
    q = call("quote", contracts=[{"symbol": sym}])[0]
    last = q.get("last") or q.get("bid")
    if not last:
        raise SystemExit(f"no price for {sym}")
    far = round(max(0.01, last * 0.5), 2)

    first = call("place_order", contract={"symbol": sym}, action="BUY", quantity=1, order_type="LMT",
                 limit_price=far, tif="DAY", order_ref="rt-test")
    check("placed far limit, tagged", first.get("order_ref") == "rt-test" and first.get("mine") is True, first)
    time.sleep(1)
    second = call("modify_order", perm_id=first["perm_id"], limit_price=round(far - 0.01, 2))
    check("modify answers a new order with the same order_ref",
          second["perm_id"] != first["perm_id"] and second.get("order_ref") == "rt-test", second)
    time.sleep(1)
    closed = {o["perm_id"]: o for o in call("completed_orders", limit=50)}
    old = closed.get(first["perm_id"])
    check("the replaced order reads Replaced with no order_ref",
          old is not None and old["status"] == "Replaced" and "order_ref" not in old, old)
    gone = call("cancel_order", perm_id=second["perm_id"])
    check("cancelled", gone.get("status") == "Cancelled", gone)
    looked = call("get_order", perm_id=first["perm_id"])
    check("get_order: the replaced order, Replaced, no order_ref, replaced_by the second",
          looked["status"] == "Replaced" and "order_ref" not in looked
          and looked.get("replaced_by") == second["perm_id"], looked)
    looked = call("get_order", perm_id=second["perm_id"])
    check("get_order: the cancelled replacement, Cancelled, its order_ref", looked["status"] == "Cancelled"
          and looked.get("order_ref") == "rt-test", looked)
    refused("get_order of an id Alpaca does not have", "get_order", perm_id="00000000-0000-0000-0000-000000000000")

    refused("crypto STP refused", "place_order", contract={"symbol": "BTC/USD"}, action="SELL", quantity=0.001,
            order_type="STP", stop_price=1000, tif="GTC")
    refused("crypto bracket refused", "place_bracket_order", contract={"symbol": "BTC/USD"}, action="BUY",
            quantity=0.001, take_profit=200000, stop_loss=1000, entry_type="MKT", tif="GTC")
    refused("con_id refused", "contract_details", contract={"con_id": 265598})

    if args.fill:
        status = call("market_status", contracts=[{"symbol": sym}])[0]
        if not status.get("regular_open_now"):
            print(f"\n{sym}'s regular session is not open; --fill steps skipped")
        else:
            started = time.strftime("%Y%m%d %H:%M:%S", time.gmtime(time.time() - 60))
            buy = call("place_order", contract={"symbol": sym}, action="BUY", quantity=1, order_type="MKT",
                       tif="DAY", order_ref="rt-fill")
            deadline = time.time() + 30
            fills = []
            while time.time() < deadline and not fills:
                fills = [f for f in call("executions", since=started) if f.get("perm_id") == buy["perm_id"]]
                time.sleep(1)
            looked = call("get_order", perm_id=buy["perm_id"])
            check("get_order: the market buy, Filled", looked["status"] == "Filled" and looked["filled"] == 1, looked)
            check("the buy's fill: exec_id, order_ref, no realized P&L",
                  fills and fills[0].get("exec_id") and fills[0].get("order_ref") == "rt-fill"
                  and "realized_pnl" not in fills[0], fills)
            stop_price = round(last * 0.8, 2)
            stop = call("place_order", contract={"symbol": sym}, action="SELL", quantity=1, order_type="STP",
                        stop_price=stop_price, tif="DAY", order_ref="rt-stop")
            check("resting stop", stop.get("status") in ("Submitted", "PreSubmitted"), stop)
            closing = call("close_position", contract={"symbol": sym})
            check("close cancelled the stop first", stop["perm_id"] in closing.get("cancelled_own_orders", []),
                  closing)
            deadline = time.time() + 30
            flat = None
            while time.time() < deadline:
                flat = [p for p in call("positions") if p["contract"].get("alpaca_symbol") == sym]
                if not flat:
                    break
                time.sleep(1)
            check("flat after the close", not flat, flat)
            sells = [f for f in call("executions", since=started) if f.get("side") == "SLD"
                     and f["contract"].get("alpaca_symbol") == sym]
            check("the closing fill carries realized P&L", sells and "realized_pnl" in sells[-1], sells)
    if args.extended:
        extended(call, sym, last, args.partial_qty, set(args.steps.split(",")), backend)
    time.sleep(2)
    events = [d["order"] for k, d in EVENTS if k == "order_status"]
    check("the trade stream pushed order_status events", len(events) >= 3, f"{len(events)} events")
    tagged_dead = [e for e in events if e.get("order_ref") == "rt-test" and e.get("status") == "Cancelled"
                   and e.get("perm_id") == first["perm_id"]]
    check("no event shows the replaced order as a Cancelled order carrying its tag", not tagged_dead, tagged_dead)
    backend.stop()
    print(f"\n{'FAILED: ' + ', '.join(FAILED) if FAILED else 'all checks passed'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
