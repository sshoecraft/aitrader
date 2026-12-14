"""What Alpaca's market data gives live, on a given account's keys.

    python3 tests/alpaca_market_data_probe.py ~/smallcaps/.config/aitrader/report.toml

Reads [alpaca] api_key / secret_key from the TOML given (never prints them)
and asks, while the market is open:

  - the market-wide movers screener (/v1beta1/screener/stocks/movers):
    answers at all, how many gainers, how old its last_updated is;
  - snapshots of the screener's gainers on the sip feed and the iex feed:
    refused or answered, and how old each latest trade is.

How old an answer is decides whether a full-market list can be given to a
trader live or only after the fact (the free plan serves SIP 15 minutes
late; IEX live).
"""

import json
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

DATA_API = "https://data.alpaca.markets"


def get(headers, path, params):
    url = f"{DATA_API}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")[:300]


def age(stamp, now):
    if not stamp:
        return "no time"
    t = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return f"{(now - t).total_seconds() / 60:.1f} min old"


def main():
    with open(sys.argv[1], "rb") as fh:
        a = tomllib.load(fh)["alpaca"]
    headers = {"APCA-API-KEY-ID": a["api_key"], "APCA-API-SECRET-KEY": a["secret_key"]}
    now = datetime.now(timezone.utc)
    print("now", now.isoformat(timespec="seconds"))

    status, body = get(headers, "/v1beta1/screener/stocks/movers", {"top": 50})
    print("movers screener:", status)
    if status != 200:
        print("  ", body)
        return 1
    gainers = body.get("gainers") or []
    print(f"  {len(gainers)} gainers, last_updated {body.get('last_updated')} ({age(body.get('last_updated'), now)})")
    for g in gainers[:10]:
        print(f"  {g['symbol']:6} {g['percent_change']:+8.1f}%  {g['price']}")

    # Which feed the screener is built on: an IEX-only list could not show a
    # gainer IEX has not traded today, nor a price IEX never printed.
    status, body = get(headers, "/v2/stocks/snapshots",
                       {"symbols": ",".join(g["symbol"] for g in gainers), "feed": "iex"})
    if status == 200:
        today = now.date().isoformat()
        no_iex_today = same_price = 0
        for g in gainers:
            trade = ((body.get(g["symbol"]) or {}).get("latestTrade")) or {}
            if not str(trade.get("t", "")).startswith(today):
                no_iex_today += 1
            elif trade.get("p") is not None and abs(trade["p"] - g["price"]) < 1e-9:
                same_price += 1
        print(f"screener vs iex, {len(gainers)} gainers: {no_iex_today} with no IEX trade today, "
              f"{same_price} whose screener price is exactly IEX's last trade")

    symbols = ",".join(g["symbol"] for g in gainers[:10])
    for feed in ("sip", "iex"):
        status, body = get(headers, "/v2/stocks/snapshots", {"symbols": symbols, "feed": feed})
        print(f"snapshots feed={feed}:", status)
        if status != 200:
            print("  ", body)
            continue
        for sym, snap in list(body.items())[:5]:
            trade = (snap or {}).get("latestTrade") or {}
            print(f"  {sym:6} last {trade.get('p')}  {age(trade.get('t'), now)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
