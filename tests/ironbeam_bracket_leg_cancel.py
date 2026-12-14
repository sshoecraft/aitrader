#!/usr/bin/env python3
"""What Ironbeam does to a bracket when one of its exits is cancelled.

    python3 tests/ironbeam_bracket_leg_cancel.py [ROOT]          (DEMO only)
    python3 tests/ironbeam_bracket_leg_cancel.py --cancel-only   (step 5 alone)
    python3 tests/ironbeam_bracket_leg_cancel.py --modify        (move the stop instead of cancelling the target)
    add --v3 to any of them to drive the backend on Ironbeam's API v3

Needs secrets.toml [ironbeam] username and api_key (the demo key). Stop the
broker first: this signs in with the same login.

Seen 2026-11-20: tests/ironbeam_demo.py cancelled a bracket's take-profit,
then its stop and entry, and every cancel answered Cancelled, yet an entry
with one stop child stayed working under order ids the probe never placed.
The question this answers: does cancelling one exit make Ironbeam cancel the
bracket and re-create the entry and the remaining exit under NEW ids? If so,
the broker's order book does not know the new ids, so the trader can neither
modify nor cancel its own entry and stop.

Steps, each printing what Ironbeam answered:
  1. every working order on the account before anything is placed;
  2. a bracket 15% under the market (cannot fill), its three ids;
  3. cancel the take-profit only, through the backend's cancel_order;
  4. every working order again, with each one's parent and children, so new
     ids show up as ids that were not in step 2;
  5. cancel every working order on the demo account (raw DELETE), so the
     account is left with nothing working, then list again.
"""

import asyncio
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker.backends import ironbeam as ib  # noqa: E402


def working():
    return [o for o in ib.all_orders() if not ib.done(o)]


def show(label, orders):
    print(f"\n== {label} ({len(orders)})")
    for o in orders:
        print(f"   {o.get('orderId')} {o.get('side')} {o.get('quantity')} {o.get('exchSym')} {o.get('orderType')}"
              f" lmt={o.get('limitPrice')} stp={o.get('stopPrice')} status={o.get('status')}"
              f" parent={o.get('parentOrderId')} children={o.get('childOrders')}")


def main():
    roots = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = (roots[0] if roots else "MES").upper()
    state = tempfile.mkdtemp(prefix="ironbeam-leg-cancel-")
    api = "v3" if "--v3" in sys.argv else "v2"
    backend = ib.Backend({"environment": "demo", "api": api, "roles": {"trader": 30, "dashboard": 80},
                          "commission_per_contract": {}}, state, lambda kind, data: None)
    if ib.ENVIRONMENT != "demo" or ib.SESSION.host not in (ib.HOSTS["demo"], ib.HOSTS_V3["demo"]):
        raise SystemExit("not the demo environment; refusing")
    conn = backend.connection("trader")
    print(f"API {api} at {ib.SESSION.host}")

    def call(tool, **kwargs):
        return asyncio.run(backend.tools[tool](conn, **kwargs))

    ib.SESSION.sign_in()
    ib.SESSION.load_accounts()
    before = working()
    show("working before", before)
    if "--cancel-only" in sys.argv:
        cancel_everything()
        backend.stop()
        return 0

    front = call("contract_details", contract={"symbol": root}, limit=1)[0]
    sym, tick = front["contract"]["exch_sym"], front.get("min_tick") or 0.25
    last = call("quote", contracts=[{"exch_sym": sym}])[0].get("last")
    far = round(round(last * 0.85 / tick) * tick, 6)
    sl, tp = round(far - 20 * tick, 6), round(far + 40 * tick, 6)
    b = call("place_bracket_order", contract={"exch_sym": sym}, action="BUY", quantity=1, take_profit=tp,
             stop_loss=sl, entry_type="LMT", limit_price=far, order_ref="leg-cancel-probe")
    placed = {leg: str(ib.full_id(b[leg]["order_id"])) for leg in ("entry", "take_profit", "stop_loss")}
    print(f"\n== bracket placed {sym} BUY 1 LMT {far} stop {sl} target {tp}\n   {json.dumps(placed)}")
    time.sleep(2)
    show("working after placing", working())

    if "--modify" in sys.argv and api == "v2":
        # Move the bracket's stop 4 ticks lower by a raw update, so what
        # Ironbeam does is seen without the backend's own checks in between.
        stop_id = placed["stop_loss"]
        reply = ib.SESSION.request("PUT", f"/order/{ib.SESSION.account()}/update/{stop_id}",
                                   body={"orderId": stop_id, "quantity": 1, "stopPrice": round(sl - 4 * tick, 6)})
        print(f"\n== modify stop_loss {stop_id} to {round(sl - 4 * tick, 6)} -> {json.dumps(reply, default=str)}")
        label = "working after modifying the stop"
    elif "--modify" in sys.argv:
        r = call("modify_order", order_id=b["stop_loss"]["order_id"], stop_price=round(sl - 4 * tick, 6))
        print(f"\n== modify stop_loss to {round(sl - 4 * tick, 6)} through the backend -> "
              f"{json.dumps(r, default=str)[:1500]}")
        label = "working after modifying the stop"
    else:
        r = call("cancel_order", order_id=b["take_profit"]["order_id"])
        print(f"\n== cancel take_profit through the backend -> {json.dumps(r, default=str)[:1500]}")
        label = "working after cancelling the take-profit"
    time.sleep(3)
    after = working()
    show(label, after)
    known = set(placed.values()) | {str(o.get("orderId")) for o in before}
    new = [str(o.get("orderId")) for o in after if str(o.get("orderId")) not in known]
    still = {leg: oid for leg, oid in placed.items() if any(str(o.get("orderId")) == oid for o in after)}
    print(f"\n== RESULT: placed ids still working {json.dumps(still)}; ids never placed by this probe {new}")
    # Ironbeam's whole record of each placed order and each new one, to see
    # whether anything (a strategy id, an original or replaced id) ties a
    # re-created order to the one it replaced.
    if api == "v2":
        everything = {str(o.get("orderId")): o for o in ib.all_orders("ANY")}
        for oid in list(placed.values()) + new:
            print(f"\n== raw {oid}\n{json.dumps(everything.get(oid), default=str, indent=1)}")
    else:
        base = ib.split_id(placed["entry"])[0]
        print(f"\n== raw v3 order {base}\n{json.dumps(ib.SESSION.get(f'/order/{base}'), default=str, indent=1)}")

    cancel_everything()
    backend.stop()
    return 0


def cancel_everything():
    """Cancel every working order on the account by raw DELETE, printing
    Ironbeam's reply to each, then poll up to 20 s for them to stop working.
    On v3 each whole order is cancelled once, by its own id."""
    targets = [o["orderId"] for o in working()]
    if ib.API == "v3":
        targets = list(dict.fromkeys(ib.split_id(t)[0] for t in targets))
    for oid in targets:
        try:
            if ib.API == "v3":
                reply = ib.SESSION.request("POST", "/order/cancel", body={"orderId": oid})
            else:
                reply = ib.SESSION.request("DELETE", f"/order/{ib.SESSION.account()}/cancel/{oid}")
        except Exception as exc:
            reply = f"{type(exc).__name__}: {exc}"
        print(f"   cancel {oid} -> {json.dumps(reply, default=str)[:400]}")
    for waited in range(0, 21, 2):
        left = working()
        if not left:
            break
        time.sleep(2)
    show(f"working after cancelling everything (waited {waited} s)", working())


if __name__ == "__main__":
    sys.exit(main())
