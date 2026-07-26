"""Live verification of AlpacaBroker.place_bracket_order's crypto path.

This places REAL orders on the configured (paper) Alpaca account. It is the
harness that produced the 1.55.0 verification recorded in CHANGELOG.md and in
memory `crypto-bracket-is-the-wash-trade-answer`.

    sudo -u atrader env PYTHONPATH=/src/aitrader python3 tests/bracket_live.py fill
    sudo -u atrader env PYTHONPATH=/src/aitrader python3 tests/bracket_live.py timeout

PYTHONPATH matters: without it the driver comes from the installed package, not
the tree you just edited.

  fill     entry priced ABOVE the market (last * 1.002) so it fills immediately;
           proves the stop attaches after the fill with no wash-trade rejection.
           The position and its stop are unwound at the end.
  timeout  entry priced 10% UNDER the market so it cannot fill; proves the 300s
           wait returns on its own, cancels the entry, opens no position and
           places no stop. Nothing to unwind.

The timeout run takes 300s+. DO NOT interrupt it: cleanup lives inside the
blocking wait, so killing the process strands the entry as a working order with
no record of it. Any caller-side timeout must exceed ~320s.

Pick a pair that is liquid (fills predictably) and NOT already held — a second
stop on a held symbol contends with the existing one for the same units.
"""
import datetime
import json
import sys
import time

from aitrader.brokers.alpaca import AlpacaBroker
from aitrader.credentials import load_alpaca_credentials
from aitrader.config import settings
import aitrader.brokers.alpaca as alpaca_module

SYMBOL = "BTC/USD"
QTY = 0.001


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


def connect():
    key, secret = load_alpaca_credentials()
    broker = AlpacaBroker(key, secret, paper=True, data_feed=settings().alpaca_data_feed)
    broker.connect()
    print("driver version:", alpaca_module.__version__)
    return broker


def last_price(broker, symbol):
    snap = broker.get_snapshot(symbol, asset_type=None) or {}
    trade = float((snap.get("latestTrade") or {}).get("p") or 0)
    return trade or float((snap.get("dailyBar") or {}).get("c"))


def show(broker, symbol, tag):
    positions = [p for p in broker.get_positions() if p["symbol"].startswith(symbol.split("/")[0])]
    orders = [o for o in broker.get_orders(status="open") if o["symbol"].startswith(symbol.split("/")[0])]
    print(f"[{tag}] positions:", [(p["symbol"], p["qty"], p["avg_entry_price"]) for p in positions])
    print(f"[{tag}] open orders:",
          [(o["symbol"], o["side"], o["qty"], o["type"], o["status"], o["id"][:8]) for o in orders])
    return positions, orders


def run(broker, mode):
    last = last_price(broker, SYMBOL)
    if mode == "fill":
        limit = round(last * 1.002, 2)      # marketable
        stop = round(last * 0.98, 2)
        target = round(last * 1.05, 2)
    else:
        limit = round(last * 0.90, 2)       # cannot fill
        stop = round(last * 0.88, 2)
        target = round(last * 1.05, 2)
    tag = f"TEST_{mode}_" + datetime.datetime.now(datetime.timezone.utc).strftime("%y%m%d_%H%M%S")

    print(f"{SYMBOL} last={last}  qty={QTY} buy limit={limit} stop={stop} take_profit={target}")
    print("t0:", now())
    started = time.time()
    result = broker.place_bracket_order(SYMBOL, qty=QTY, side="buy", limit_price=limit,
                                        stop_loss=stop, take_profit=target, client_tag=tag)
    print("t1:", now(), "elapsed: %.1fs" % (time.time() - started))
    print(json.dumps(result, indent=2, default=str))

    # The entry's fate at the broker — the return value is a claim, this is the record.
    # normalize_order carries no canceled_at/updated_at, so a cancelled order reads
    # None there; the evidence is elapsed time plus the terminal status.
    time.sleep(3)
    entry_id = result.get("entry_order_id")
    for order in broker.get_orders(status="all", limit=40):
        if order["id"] == entry_id:
            print("--- entry order at broker ---")
            print(json.dumps({k: str(order.get(k)) for k in
                              ("id", "symbol", "side", "qty", "type", "limit_price", "status",
                               "filled_qty", "filled_avg_price", "created_at", "order_ref")},
                             indent=2))
    return result


def unwind(broker):
    positions, orders = show(broker, SYMBOL, "after test")
    for order in orders:
        print("cancelling", order["id"][:8])
        broker.cancel_order(order["id"])
    time.sleep(2)
    if positions:
        print("closing position ->", json.dumps(broker.close_position(SYMBOL), default=str)[:160])
    time.sleep(3)
    show(broker, SYMBOL, "after unwind")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("fill", "timeout"):
        sys.exit(__doc__)
    broker = connect()
    show(broker, SYMBOL, "before")
    run(broker, mode)
    if mode == "fill":
        unwind(broker)
    else:
        show(broker, SYMBOL, "after test")


if __name__ == "__main__":
    main()
