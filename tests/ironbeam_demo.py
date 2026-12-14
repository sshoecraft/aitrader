#!/usr/bin/env python3
"""Prove the Ironbeam backend against Ironbeam's DEMO environment.

    docker run --rm -it -v ~/src/aitrader:/src:ro \
        -v ~/.config/aitrader/secrets.toml:/home/aitrader/.config/aitrader/secrets.toml:ro \
        aitrader:latest python3 /src/tests/ironbeam_demo.py [ROOT] [--v3] [--read-only] [--fill]

Needs secrets.toml [ironbeam] username and api_key (the demo key). It
refuses to run against anything but demo. ROOT is the future to try (MES by
default). --v3 drives the backend on Ironbeam's API v3 instead of v2.
--read-only stops before any order (for a closed market, when an order
would only queue). Stop the broker first: this signs in with its login.

Each step prints what Ironbeam actually answered. It settles what the docs
and the forum leave open:
  - does the sign-in take username + API key alone?
  - do balance, positions, quotes and depth come back, and in what shape?
  - does a time-bar indicator deliver history (loadSize), and how?
  - does a limit order place, modify and cancel, read back by REST?
  - does a bracket's stop and target come back as child orders? If not, the
    backend refuses brackets and cancels the entry, and this shows it.
  - what does the stream send for an order, and does its status change?

Orders are placed far from the market (a buy limit 15% under the last
price) and cancelled; nothing should fill. --fill adds two round trips that
do execute (demo money): one MES bought at market and closed, then a bracket
with a market entry, whose exits are checked against the prices asked after
the fill, closed with close_position. A step that fails prints why and the
run carries on.
"""

import asyncio
import json
import os
import sys
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError  # noqa: E402
from aitrader.broker.backends import ironbeam as ib  # noqa: E402

EVENTS = []


def emit(kind, data):
    EVENTS.append((time.strftime("%H:%M:%S"), kind, data))


def show(label, value):
    text = json.dumps(value, default=str)
    print(f"\n== {label}\n{text[:1500]}{' ...' if len(text) > 1500 else ''}")


def step(label, fn):
    try:
        value = fn()
        show(label, value)
        return value
    except BrokerError as exc:
        print(f"\n== {label}\nREFUSED: {exc}")
    except Exception as exc:
        print(f"\n== {label}\nFAILED: {type(exc).__name__}: {exc}")
    return None


def main():
    roots = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = (roots[0] if roots else "MES").upper()
    state = tempfile.mkdtemp(prefix="ironbeam-demo-")
    api = "v3" if "--v3" in sys.argv else "v2"
    backend = ib.Backend({"environment": "demo", "api": api, "roles": {"trader": 30, "dashboard": 80},
                          "commission_per_contract": {}}, state, emit)
    if ib.ENVIRONMENT != "demo" or ib.SESSION.host not in (ib.HOSTS["demo"], ib.HOSTS_V3["demo"]):
        raise SystemExit("not the demo environment; refusing")
    conn = backend.connection("trader")
    print(f"API {api} at {ib.SESSION.host}")

    def call(tool, **kwargs):
        return asyncio.run(backend.tools[tool](conn, **kwargs))

    def flat(exch_sym):
        for _ in range(20):
            if not [p for p in (call("positions") or []) if p["contract"].get("exch_sym") == exch_sym]:
                return
            time.sleep(1)
        print(f"\n== still holding {exch_sym} after 20 s")

    step("sign-in", lambda: {"token": bool(ib.SESSION.sign_in())})
    step("accounts", ib.SESSION.load_accounts)
    threading.Thread(target=ib.STREAM.run, daemon=True).start()
    time.sleep(3)
    step("status", lambda: call("status"))
    step("account", lambda: call("account"))
    step("positions", lambda: call("positions"))
    details = step(f"contract_details {root} curve", lambda: call("contract_details", contract={"symbol": root}, limit=3))
    front = details[0]["contract"]["exch_sym"] if details else None
    if not front:
        print("\nno contract to go on; stopping")
        return 1
    q = step(f"quote {front}", lambda: call("quote", contracts=[{"exch_sym": front}]))
    step(f"depth {front}", lambda: call("depth", contract={"exch_sym": front}, rows=5))
    step("market_status futures", lambda: call("market_status", contracts=[{"exch_sym": front}]))
    b = step(f"bars {front} 1 D of 5 mins", lambda: call("bars", contract={"exch_sym": front}, duration="1 D",
                                                          bar_size="5 mins", max_bars=300))
    if b:
        print(f"   bars delivered: {b.get('count')} of {b.get('requested')} requested")
    step(f"preview BUY 1 {front} MKT", lambda: call("preview_order", contract={"exch_sym": front}, action="BUY",
                                                    quantity=1, order_type="MKT"))

    last = ((q or [{}])[0]).get("last") or ((q or [{}])[0]).get("prior_close")
    tick = (details[0].get("min_tick") or 0.25) if details else 0.25
    if "--read-only" in sys.argv:
        step("open_orders", lambda: call("open_orders"))
        step("executions (fills)", lambda: call("executions", since="20260101 00:00:00"))
        time.sleep(3)
        show(f"stream events seen ({len(EVENTS)})", EVENTS[-20:])
        print(f"\nstream ping age: {None if ib.STREAM.last_ping is None else round(time.time() - ib.STREAM.last_ping, 1)} s")
        backend.stop()
        return 0
    if not last:
        print("\nno price to place far from; skipping orders")
    else:
        far = round(round(last * 0.85 / tick) * tick, 6)
        placed = step(f"place BUY 1 {front} LMT {far}", lambda: call("place_order", contract={"exch_sym": front},
                                                                    action="BUY", quantity=1, order_type="LMT",
                                                                    limit_price=far, order_ref="demo-probe"))
        if placed and placed.get("order_id"):
            oid = placed["order_id"]
            lower = round(far - 4 * tick, 6)
            step(f"modify {oid} to {lower}", lambda: call("modify_order", order_id=oid, limit_price=lower))
            step("open_orders", lambda: call("open_orders"))
            step(f"cancel {oid}", lambda: call("cancel_order", order_id=oid))
        sl, tp = round(far - 20 * tick, 6), round(far + 40 * tick, 6)
        bracket = step(f"bracket BUY 1 {front} LMT {far} stop {sl} target {tp}",
                       lambda: call("place_bracket_order", contract={"exch_sym": front}, action="BUY", quantity=1,
                                    take_profit=tp, stop_loss=sl, entry_type="LMT", limit_price=far,
                                    order_ref="demo-probe"))
        if bracket:
            for leg in ("take_profit", "stop_loss", "entry"):
                if (bracket.get(leg) or {}).get("order_id"):
                    step(f"cancel {leg}", lambda leg=leg: call("cancel_order", order_id=bracket[leg]["order_id"]))
        step("completed_orders", lambda: call("completed_orders", limit=10))
    if "--fill" in sys.argv:
        # A round trip that does execute (demo money): one contract bought at
        # market and closed at market, so the fills, the ledger and realized
        # P&L are seen on real executions.
        step(f"BUY 1 {front} MKT", lambda: call("place_order", contract={"exch_sym": front}, action="BUY",
                                               quantity=1, order_type="MKT", order_ref="demo-fill"))
        for _ in range(20):
            held = [p for p in (call("positions") or []) if p["contract"].get("exch_sym") == front]
            if held:
                break
            time.sleep(1)
        show("position after the buy", held)
        step(f"close_position {front}", lambda: call("close_position", contract={"exch_sym": front}))
        flat(front)
        # A bracket whose entry fills (market): the exits must exist after the
        # fill, rest at the prices asked (v3 re-sets them from the actual
        # fill), and close_position must leave nothing of the bracket working.
        bid = ((q or [{}])[0]).get("bid") or last
        if bid:
            sl, tp = round(bid - 40 * tick, 6), round(bid + 80 * tick, 6)
            bracket = step(f"bracket BUY 1 {front} MKT stop {sl} target {tp}",
                           lambda: call("place_bracket_order", contract={"exch_sym": front}, action="BUY",
                                        quantity=1, take_profit=tp, stop_loss=sl, entry_type="MKT",
                                        order_ref="demo-fill-bracket"))
            if bracket:
                for _ in range(20):
                    held = [p for p in (call("positions") or []) if p["contract"].get("exch_sym") == front]
                    if held:
                        break
                    time.sleep(1)
                show("position after the bracket's entry", held)
                time.sleep(3)
                exits = [o for o in (call("open_orders") or []) if o.get("parent_id")]
                show("the bracket's exits after the fill", exits)
                for o in exits:
                    asked = sl if o.get("order_type") == "STP" else tp
                    rests = o.get("stop_price") if o.get("order_type") == "STP" else o.get("limit_price")
                    print(f"   {o.get('order_id')} {o.get('order_type')} asked {asked} rests {rests} "
                          f"{'OK' if rests is not None and abs(rests - asked) < 1e-9 else 'MISMATCH'}")
                step(f"close_position {front} (bracket)", lambda: call("close_position", contract={"exch_sym": front}))
                flat(front)
                left = [o for o in (call("open_orders") or []) if o["contract"].get("exch_sym") == front]
                show("working on the contract after the close (should be none)", left)
        time.sleep(3)
    fills = step("executions (fills)", lambda: call("executions", since="20260101 00:00:00"))
    for r in fills or []:
        print(f"   fill {r.get('time', '')[11:19]} {r.get('side')} {r.get('shares')} @ {r.get('price')}"
              f"  realized {r.get('realized_pnl')}  commission {r.get('commission')}  mine {r.get('mine')}")
    time.sleep(3)
    show(f"stream events seen ({len(EVENTS)})", EVENTS[-20:])
    print(f"\nstream ping age: {None if ib.STREAM.last_ping is None else round(time.time() - ib.STREAM.last_ping, 1)} s"
          f"; state left in {state}")
    backend.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
