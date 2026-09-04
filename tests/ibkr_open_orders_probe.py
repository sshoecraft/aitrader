#!/usr/bin/env python3
"""List EVERY open order at IBKR, unfiltered, with its raw status.

    python3 tests/ibkr_open_orders_probe.py [--client-id 77]

READ ONLY. It connects, reads, prints and disconnects. It places nothing,
modifies nothing and cancels nothing.

Why this exists. `get_orders(status="open")` admits only
`submitted / presubmitted / pendingsubmit`, and the dashboard's
`OPEN_ORDER_STATUSES` carries the same list. In ib_async 2.1.0, IBKR error 321
is a WARNING, not a rejection — `ValidationError` is in both `ActiveStates` and
`WorkingStates`, and the library's own comment reads "DO NOT delete the trade
object because the order is STILL LIVE at the broker."

So an order that came back `validationerror` can be resting at the broker while
being invisible to the agent, the dashboard, and any protection check built on
that status list. On 2026-09-04 three sell stops of 2 MGC each were reported
rejected against a 2-contract long. If they are live, a tick through the stop
does not flatten the position — it reverses it.

Uses its own client id so it cannot disturb the running agent's connection.
"""

import argparse
import asyncio
import sys

# The statuses the rest of the system treats as "open". Anything live that is
# NOT in here is invisible to the agent.
VISIBLE = ("submitted", "presubmitted", "pendingsubmit")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client-id", type=int, default=77,
                    help="must differ from the running agent's (settings ibkr_client_id)")
    args = ap.parse_args()

    from ib_async import IB
    from aitrader.config import settings

    s = settings()
    host = getattr(s, "ibkr_host", "127.0.0.1") or "127.0.0.1"
    port = int(getattr(s, "ibkr_port", 4002) or 4002)

    ib = IB()
    await ib.connectAsync(host, port, clientId=args.client_id, timeout=20)
    try:
        # Ask the gateway for every open order on the account, not just this
        # client's own — a stop placed by the agent is on a different clientId.
        # The Async variant: the sync wrapper drives its own loop and raises
        # "This event loop is already running" from inside asyncio.run.
        await ib.reqAllOpenOrdersAsync()
        await asyncio.sleep(3)

        trades = ib.openTrades()
        print(f"\nopen trades at {host}:{port} — {len(trades)} total\n")
        hidden = []
        for t in trades:
            st = t.orderStatus.status
            c, o = t.contract, t.order
            flag = "" if st.lower() in VISIBLE else "   <-- INVISIBLE to get_orders/dashboard"
            print(f"  id={o.orderId:<6} {c.symbol:<8} {c.secType:<5} "
                  f"{o.action:<4} {o.totalQuantity:<6} {o.orderType:<10} "
                  f"stop={getattr(o, 'auxPrice', '')!s:<9} "
                  f"tif={o.tif:<4} status={st}{flag}")
            if st.lower() not in VISIBLE:
                hidden.append(t)
            for e in (t.log or []):
                if getattr(e, "errorCode", 0):
                    print(f"           log {e.errorCode}: {e.message}")

        print()
        if hidden:
            print(f"  {len(hidden)} LIVE order(s) the agent cannot see:")
            for t in hidden:
                print(f"    id={t.order.orderId} {t.contract.symbol} "
                      f"{t.order.action} {t.order.totalQuantity} "
                      f"@ {getattr(t.order, 'auxPrice', '')} — {t.orderStatus.status}")
        else:
            print("  no live order is hidden from the agent's status filter.")

        # positions() reads a cache that a fresh connection has not filled yet:
        # without this request it returns [] and reads as "no positions", which
        # is indistinguishable from a flat account.
        await ib.reqPositionsAsync()
        await asyncio.sleep(2)
        print("\n  positions() feed:")
        for p in ib.positions():
            if p.position:
                print(f"    {p.contract.symbol:<8} {p.contract.secType:<5} "
                      f"qty={p.position:<8} exchange={p.contract.exchange!r}")
        # The two feeds desync; futures in particular can appear in ONE of them.
        await ib.reqAccountUpdatesAsync()
        await asyncio.sleep(4)
        print("  portfolio() feed:")
        for it in ib.portfolio():
            if it.position:
                print(f"    {it.contract.symbol:<8} {it.contract.secType:<5} "
                      f"qty={it.position:<8} exchange={it.contract.exchange!r} "
                      f"mktval={it.marketValue}")
    finally:
        ib.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
