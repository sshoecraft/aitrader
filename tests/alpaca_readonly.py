#!/usr/bin/env python3
"""Read-only check of the Alpaca backend against a real Alpaca account.

    python3 tests/alpaca_readonly.py --keys FILE [--environment paper|live] [--watch SECONDS]

FILE is a TOML file holding the keys, in any of the three shapes they are
kept in on this machine:
    [alpaca] api_key / secret_key            (secrets.toml, report.toml)
    alpaca_api_key / alpaca_secret_key       (/src/trader's secrets.toml)

Everything goes through `Backend`, as the daemon calls it, in a temporary
state dir. Only tools that read are callable here; an order tool is refused
before it reaches Alpaca. It settles, on the real API:
  - the account, positions, orders and fills read into the surface's shapes
    (summary tags, contracts with alpaca_symbol, executions with exec_id);
  - stocks and crypto resolve, quote, and give bars; the calendar gives
    sessions; the screener and news answer;
  - the trade-updates stream authorizes, and a watched coin's ticks arrive
    on the crypto data stream (crypto trades at every hour, so the check
    does not depend on the stock session).
"""

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError  # noqa: E402
from aitrader.broker.backends import alpaca  # noqa: E402

READS = {"status", "account", "positions", "search_symbols", "contract_details", "market_status",
         "get_market_schedule", "quote", "bars", "scanner", "news", "open_orders", "completed_orders",
         "executions"}
EVENTS = []
FAILED = []


def emit(kind, data):
    EVENTS.append((time.time(), kind, data))


def keys_from(path):
    with open(path, "rb") as f:
        data = tomllib.load(f)
    section = data.get("alpaca") or {}
    key = section.get("api_key") or data.get("alpaca_api_key")
    secret = section.get("secret_key") or data.get("alpaca_secret_key")
    if not key or not secret:
        raise SystemExit(f"{path} holds no Alpaca keys in a known shape")
    return str(key), str(secret)


def show(label, value):
    text = json.dumps(value, default=str)
    print(f"\n== {label}\n{text[:1200]}{' ...' if len(text) > 1200 else ''}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keys", required=True)
    parser.add_argument("--environment", default="paper", choices=sorted(alpaca.TRADING_HOSTS))
    parser.add_argument("--watch", type=float, default=20.0, help="seconds to watch BTC/USD ticks")
    args = parser.parse_args()
    key, secret = keys_from(os.path.expanduser(args.keys))
    alpaca.load_keys = lambda path=alpaca.SECRETS_PATH: (key, secret)
    state = tempfile.mkdtemp(prefix="alpaca-readonly-")
    backend = alpaca.Backend({"environment": args.environment, "quote_feed": "iex", "bars_feed": "iex",
                              "roles": {"trader": 30, "dashboard": 80}}, state, emit)

    def call(tool, **kwargs):
        if tool not in READS:
            raise SystemExit(f"{tool} is not a read; refusing")
        return asyncio.run(backend.call_tool("dashboard", tool, kwargs))

    def step(label, tool, check=None, **kwargs):
        try:
            value = call(tool, **kwargs)
        except BrokerError as exc:
            print(f"\n== {label}\nREFUSED: {exc}", flush=True)
            FAILED.append(label)
            return None
        show(label, value)
        if check is not None:
            problem = check(value)
            if problem:
                print(f"   !! {problem}")
                FAILED.append(label)
        return value

    backend.start()
    step("status", "status", lambda v: None if v.get("healthy") else "not healthy")
    step("account", "account",
         lambda v: None if "NetLiquidation" in v["summary"] else "no NetLiquidation tag")
    leaked = [a for a in backend.account_ids() if a]
    print(f"\naccount ids held for scrubbing: {len(leaked)}")
    step("positions", "positions",
         lambda v: next((f"position without alpaca_symbol: {p}" for p in v
                         if not p["contract"].get("alpaca_symbol")), None))
    step("search_symbols apple", "search_symbols", pattern="apple")
    step("contract_details AAPL", "contract_details",
         lambda v: None if v and v[0].get("trading_hours") else "no trading_hours",
         contract={"symbol": "AAPL"})
    step("contract_details BTC (CRYPTO)", "contract_details",
         lambda v: None if v and v[0]["contract"]["alpaca_symbol"] == "BTC/USD" else "BTC did not resolve to BTC/USD",
         contract={"symbol": "BTC", "sec_type": "CRYPTO"})
    step("market_status (stock, crypto)", "market_status")
    step("get_market_schedule 3 days, stock", "get_market_schedule", days=3, asset_classes=["stock"])
    step("quote AAPL, BTC/USD", "quote",
         lambda v: next((f"no price for {q['contract']}" for q in v if q.get("last") is None), None),
         contracts=[{"symbol": "AAPL"}, {"symbol": "BTC/USD"}])
    step("bars AAPL 2 D of 5 mins, last 20", "bars",
         lambda v: None if v.get("count") else "no bars",
         contract={"symbol": "AAPL"}, duration="2 D", bar_size="5 mins", max_bars=20)
    step("bars AAPL 5 D of 5 mins, regular hours only", "bars",
         lambda v: None if v.get("count") else "no bars",
         contract={"symbol": "AAPL"}, duration="5 D", bar_size="5 mins", use_rth=True, max_bars=5)
    step("bars BTC/USD 1 D of 1 hour", "bars",
         lambda v: None if v.get("count") else "no bars",
         contract={"symbol": "BTC/USD"}, duration="1 D", bar_size="1 hour", max_bars=30)
    step("scanner TOP_PERC_GAIN 5", "scanner", scan_code="TOP_PERC_GAIN", rows=5)
    step("scanner MOST_ACTIVE 5", "scanner", scan_code="MOST_ACTIVE", rows=5)
    step("news AAPL 3", "news", contract={"symbol": "AAPL"}, limit=3)
    step("open_orders", "open_orders", all_clients=True)
    step("completed_orders", "completed_orders", limit=20)
    step("executions, last 7 days", "executions",
         since=time.strftime("%Y%m%d 00:00:00", time.gmtime(time.time() - 7 * 86400)))

    if args.watch > 0:
        answer = asyncio.run(backend.watch("dashboard", [{"symbol": "BTC/USD"}]))
        show("watch BTC/USD", answer)
        time.sleep(args.watch)
        asyncio.run(backend.unwatch("dashboard", ["BTC/USD"]))
        ticks = [e for e in EVENTS if e[1] == "tick"]
        errors = [e for e in EVENTS if e[1] == "tick_error"]
        print(f"\nticks in {args.watch:.0f} s: {len(ticks)}; tick errors: {len(errors)}")
        if ticks:
            show("last tick", ticks[-1][2])
        if len(ticks) < 2:
            FAILED.append("watch BTC/USD")
    conns = [e[2] for e in EVENTS if e[1] == "connection"]
    show("connection events", conns)
    if not any(c.get("state") == "up" for c in conns):
        FAILED.append("trade stream")
    backend.stop()
    print(f"\n{'FAILED: ' + ', '.join(FAILED) if FAILED else 'all reads answered'}; state left in {state}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
