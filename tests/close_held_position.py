"""Diagnose (and optionally exercise) Alpaca's 'insufficient balance' close.

Alpaca reserves a position's qty against its own resting orders. A protective
stop sized to the whole position therefore leaves available=0, and DELETE
/v2/positions rejects the close with code 40310000:

    {"available":"0","balance":"24969.999999999","code":40310000,
     "message":"insufficient balance for DOT (requested: 24969.999999999,
     available: 0)","symbol":"USD"}

That is the exact payload atrader's dashboard hit on 2026-08-07 (POST /sell
?symbol=DOT/USD -> 500). 1.57.2 made AlpacaBroker.close_position cancel the
symbol's open orders and retry.

    sudo -u atrader env PYTHONPATH=/src/aitrader python3 tests/close_held_position.py
    sudo -u atrader env PYTHONPATH=/src/aitrader python3 tests/close_held_position.py --close DOT/USD

PYTHONPATH matters: without it the driver comes from the installed package, not
the tree you just edited.

With no arguments this is READ-ONLY: it checks the error classifier against the
captured payload above, then prints every open position with its resting orders
and whether a close would currently be rejected. `--close SYMBOL` runs the real
close_position — it FLATTENS the position and cancels its protective orders.
"""
import json
import sys

from alpaca.common.exceptions import APIError

from aitrader.brokers.alpaca import AlpacaBroker, is_insufficient_balance
from aitrader.config import settings
from aitrader.credentials import load_alpaca_credentials

CAPTURED_REJECTION = ('{"available":"0","balance":"24969.999999999","code":40310000,'
                      '"message":"insufficient balance for DOT (requested: '
                      '24969.999999999, available: 0)","symbol":"USD"}')


def check_classifier():
    """The retry path only fires if this rejection is recognized — and only for
    this rejection, so an unrelated APIError still propagates."""
    ok = True
    if not is_insufficient_balance(APIError(CAPTURED_REJECTION)):
        print("FAIL: captured 40310000 payload not recognized")
        ok = False
    other = APIError('{"code":40410000,"message":"position does not exist"}')
    if is_insufficient_balance(other):
        print("FAIL: unrelated APIError classified as insufficient balance")
        ok = False
    # A non-JSON body must fall through to the text match, not raise: code is a
    # lazy property that json-parses on access.
    if not is_insufficient_balance(APIError("insufficient balance for DOT")):
        print("FAIL: non-JSON message not recognized")
        ok = False
    print("classifier: OK" if ok else "classifier: FAILED")
    return ok


def connect():
    key, secret = load_alpaca_credentials()
    b = AlpacaBroker(key, secret, paper=True, data_feed=settings().alpaca_data_feed)
    b.connect()
    return b


def survey(broker):
    """Print each position, its open orders, and whether a close would reject."""
    positions = broker.get_positions()
    if not positions:
        print("no open positions")
        return
    for p in positions:
        sym = p["symbol"]
        qty = abs(float(p["qty"]))
        orders = broker.get_open_orders_for_symbol(sym)
        held = sum(abs(float(o.get("qty") or 0)) for o in orders)
        blocked = "WOULD REJECT (retry path fires)" if held >= qty else "closeable directly"
        print(f"\n{sym}: qty {qty} · {len(orders)} open order(s) reserving {held} · {blocked}")
        for o in orders:
            print(f"    {o.get('id')} {o.get('side')} {o.get('type')} qty={o.get('qty')} "
                  f"stop={o.get('stop_price')} limit={o.get('limit_price')} {o.get('status')}")


def close(broker, symbol):
    """Run the real close. Flattens the position and cancels its orders."""
    before = broker.get_open_orders_for_symbol(symbol)
    print(f"{symbol}: {len(before)} open order(s) before close")
    result = broker.close_position(symbol)
    print("close_position ->", json.dumps(result, default=str))
    print("qty after ->", broker.get_position_qty(symbol))
    print("open orders after ->", len(broker.get_open_orders_for_symbol(symbol)))


def main():
    args = sys.argv[1:]
    ok = check_classifier()
    broker = connect()
    if args and args[0] == "--close":
        if len(args) < 2:
            sys.exit("--close needs a symbol")
        close(broker, args[1])
    else:
        survey(broker)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
