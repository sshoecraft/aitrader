#!/usr/bin/env python3
"""What Ironbeam v3 does with a stop and a target that both rest on a position
(DEMO only: it buys and sells a few contracts of demo money).

    python3 tests/ironbeam_position_exits.py [XCME:MES.H27]

Reads secrets.toml [ironbeam] api_key. The spec says a POSITION_STOP_LOSS and a
POSITION_TAKE_PROFIT follow the position's size and end when it is flat, which
is what an IBKR OCA group gave. This shows whether they do, and how fast:

  1. buy 2; rest a position stop and a position target, both far away;
  2. rest a plain limit for 1 beside them (a partial target): is it taken?
  3. bring that limit to the market: it fills 1. Do both exits go to 1?
  4. move the stop; is it moved in place?
  5. bring the target to the market: it fills. Is the stop cancelled, and when?
  6. buy 1 again with both exits, the stop one tick under the market: it
     fills. Is the target cancelled, and when?

It refuses to start when the contract has a position or a working order, and
on every way out it cancels its orders and closes what it opened.
"""

import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request

HOST = "api.ironbeamapi.com"        # the simulated deployment
SECRETS = os.path.expanduser("~/.config/aitrader/secrets.toml")
ENDED = ("FILLED", "CANCELED", "REJECTED", "EXPIRED")
TICK = 0.25
FAR = 60.0
PACE_SEC = 0.3


class Wire:
    def __init__(self):
        self.token = None

    def call(self, method, path, params=None, body=None):
        time.sleep(PACE_SEC)
        url = f"https://{HOST}/v3{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Accept": "application/json",
                                              **({"Authorization": f"Bearer {self.token}"} if self.token else {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode()[:500]


def main():
    symbol = sys.argv[1] if len(sys.argv) > 1 else "XCME:MES.H27"
    wire = Wire()
    with open(SECRETS, "rb") as fh:
        key = tomllib.load(fh)["ironbeam"]["api_key"]
    code, reply = wire.call("POST", "/auth/login", body={"apikey": key})
    if code not in (200, 201) or not isinstance(reply, dict) or not reply.get("token"):
        print(f"sign-in refused [{code}]; not asking again")
        return 1
    wire.token = reply["token"]
    account = wire.call("GET", "/reference/userInfo")[1]["accounts"][0]
    mine, failed = [], []
    began = time.time()

    def say(text):
        print(f"{time.time() - began:6.1f}s {text}", flush=True)

    def check(name, good):
        say(("ok    " if good else "FAIL  ") + name)
        if not good:
            failed.append(name)

    def net():
        code, reply = wire.call("GET", "/account/positions", {"accountId": account})
        if code != 200:
            raise RuntimeError(f"positions [{code}] {reply}")
        total, stack = 0.0, [reply.get("positions")]
        while stack:
            v = stack.pop()
            if isinstance(v, list):
                stack.extend(v)
            elif isinstance(v, dict) and v.get("exchSym"):
                if v["exchSym"] == symbol:
                    size = abs(float(v.get("quantity") or 0))
                    total += -size if str(v.get("side")).upper() == "SHORT" else size
            elif isinstance(v, dict):
                stack.extend(v.values())
        return total

    def working():
        reply = wire.call("GET", "/order/updates", {"accountId": account, "orderState": "ALL"})[1]
        return [o for o in reply.get("orders") or [] for leg in o.get("legs") or []
                if leg.get("exchSym") == symbol and leg.get("status") not in ENDED]

    def leg_of(oid):
        code, reply = wire.call("GET", f"/order/{oid}")
        legs = ((reply.get("order") or {}).get("legs") or []) if isinstance(reply, dict) else []
        return legs[0] if legs else {"status": f"unread [{code}]"}

    def shown(oid):
        leg = leg_of(oid)
        return {k: leg.get(k) for k in ("role", "side", "quantity", "kind", "stopPrice", "limitPrice", "duration",
                                        "status", "filledQuantity", "statusMsg") if leg.get(k) is not None}

    def send(name, order):
        code, reply = wire.call("POST", "/order/place", body={**order, "clOrdId": f"exits-test:{name}"})
        oid = reply.get("orderId") if isinstance(reply, dict) else None
        if oid:
            mine.append(str(oid))
        else:
            say(f"{name} REFUSED [{code}] {reply}")
        return str(oid) if oid else None

    def main_leg(side, quantity, kind, **prices):
        return {"orderType": "FAST_ORDER", "legs": [{"role": "MAIN", "exchSym": symbol, "side": side,
                                                      "quantity": quantity, "kind": kind, "duration": "DAY",
                                                      **prices}]}

    def exit_leg(role, **price):
        return {"orderType": role, "legs": [{"role": role, "exchSym": symbol, "isTrail": False, **price}]}

    def modify(oid, leg):
        return wire.call("PUT", "/order/modify", body={"orderId": oid, "legs": [leg]})

    def until(test, seconds):
        start = time.time()
        while time.time() - start < seconds:
            if test():
                return time.time() - start
        return None

    def bid_ask():
        q = (wire.call("GET", "/market/quotes", {"symbols": symbol})[1].get("quotes") or [{}])[0]
        return float(q["bid"]), float(q["ask"])

    if net() or working():
        print(f"{symbol} has a position or a working order: not started")
        return 1
    try:
        say("1. buy 2 at market")
        send("entry", main_leg("BUY", 2, "MARKET"))
        check("long 2", until(lambda: net() == 2, 15) is not None)
        bid, ask = bid_ask()
        stop = send("stop", exit_leg("POSITION_STOP_LOSS", stopPrice=bid - FAR))
        target = send("target", exit_leg("POSITION_TAKE_PROFIT", limitPrice=ask + FAR))
        if not stop or not target:
            check("both exits taken", False)
            return 1
        until(lambda: leg_of(stop).get("status") == "NEW" and leg_of(target).get("status") == "NEW", 10)
        say(f"stop   {shown(stop)}")
        say(f"target {shown(target)}")
        check("a stop and a target both rest, each for the whole position",
              all(leg_of(o).get("status") == "NEW" and float(leg_of(o).get("quantity") or 0) == 2
                  for o in (stop, target)))

        say("2. a plain limit for 1 beside them")
        part = send("partial", main_leg("SELL", 1, "LIMIT", limitPrice=ask + FAR / 2))
        if part:
            until(lambda: leg_of(part).get("status") == "NEW", 10)
            say(f"partial {shown(part)}")
            check("a partial limit rests beside the two exits", leg_of(part).get("status") == "NEW")
            say("3. the partial brought to the market")
            modify(part, {"role": "MAIN", "limitPrice": bid_ask()[0] - 4 * TICK})
            check("the partial filled 1", until(lambda: net() == 1, 15) is not None)
            took = until(lambda: all(float(leg_of(o).get("quantity") or 0) == 1 for o in (stop, target)), 40)
            say(f"exits resized to 1 after {took} s: {shown(stop)} {shown(target)}")
            check("both exits follow the position's size", took is not None)

        say("4. the stop moved")
        wanted = bid_ask()[0] - FAR / 2
        code, reply = modify(stop, {"role": "POSITION_STOP_LOSS", "stopPrice": wanted})
        took = until(lambda: leg_of(stop).get("stopPrice") == wanted, 10)
        say(f"modify [{code}] {str(reply)[:160]}; read back after {took} s: {shown(stop)}")
        check("the stop moves in place", took is not None)

        say("5. the target brought to the market")
        modify(target, {"role": "POSITION_TAKE_PROFIT", "limitPrice": bid_ask()[0] - 4 * TICK})
        check("the target filled and the position is flat", until(lambda: net() == 0, 15) is not None)
        took = until(lambda: leg_of(stop).get("status") in ENDED, 40)
        say(f"stop after {took} s: {shown(stop)}")
        check("the stop is cancelled when the target fills", leg_of(stop).get("status") == "CANCELED")

        say("6. buy 1; a stop one tick under the market")
        send("entry2", main_leg("BUY", 1, "MARKET"))
        check("long 1", until(lambda: net() == 1, 15) is not None)
        bid, ask = bid_ask()
        target = send("target2", exit_leg("POSITION_TAKE_PROFIT", limitPrice=ask + FAR))
        stop = send("stop2", exit_leg("POSITION_STOP_LOSS", stopPrice=bid - TICK))
        filled = stop and until(lambda: leg_of(stop).get("status") in ENDED, 90)
        say(f"stop after {filled} s: {shown(stop) if stop else None}")
        if stop and leg_of(stop).get("status") == "FILLED":
            took = until(lambda: leg_of(target).get("status") in ENDED, 40)
            say(f"target after {took} s: {shown(target)}")
            check("the target is cancelled when the stop fills", leg_of(target).get("status") == "CANCELED")
        else:
            say("the stop did not fill in time: this step shows nothing")
    finally:
        for oid in mine:
            if leg_of(oid).get("status") not in ENDED:
                wire.call("POST", "/order/cancel", body={"orderId": oid})
        time.sleep(2)
        left = net()
        if left:
            say(f"closing {left:g} left open")
            send("cleanup", main_leg("SELL" if left > 0 else "BUY", abs(left), "MARKET"))
            until(lambda: net() == 0, 15)
        say(f"end: position {net():g}, working orders {len(working())}")
    print("FAILED: " + "; ".join(failed) if failed else "ALL PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
