"""What the IBKR scanner shows a trader, against the whole market, right now.

    python3 tests/scanner_vs_market_probe.py <report.toml with [alpaca] keys> [broker url]

Asks at the same moment:
  - the broker daemon's `scanner` (role "dashboard", so nothing is recorded as
    the trader's), TOP_PERC_GAIN on STK.US.MAJOR at $1-30, once with no volume
    floor and 50 rows, once as the trader asks it (30 rows, volume >= 300000,
    market cap below 2000);
  - Alpaca's market-wide movers screener, top 50 gainers, the same $1-30,
    common stock only (no warrants, rights or units: symbols with a '.' or
    ending W/WS/R/U after a 4-letter root are dropped).

Prints each list, and for every market gainer whether each scan had it. A
gainer the scans do not have is one the trader could not have seen through
its scanner at this moment.
"""

import json
import re
import sys
import tomllib
import urllib.error
import urllib.request

DATA_API = "https://data.alpaca.markets"
NOT_COMMON = re.compile(r"\.|^[A-Z]{4}(W|WS|R|U)$")


def daemon_scan(url, **args):
    body = json.dumps({"role": "dashboard", "args": {"scan_code": "TOP_PERC_GAIN", "instrument": "STK",
                                                     "location": "STK.US.MAJOR", **args}}).encode()
    req = urllib.request.Request(f"{url}/call/scanner", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            rows = json.loads(resp.read())["result"]
    except urllib.error.HTTPError as exc:
        return None, exc.read().decode(errors="replace")[:300]
    return [r["contract"]["symbol"] for r in rows], None


def market(keys):
    req = urllib.request.Request(f"{DATA_API}/v1beta1/screener/stocks/movers?top=50",
                                 headers={"APCA-API-KEY-ID": keys["api_key"],
                                          "APCA-API-SECRET-KEY": keys["secret_key"]})
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read())
    return body["last_updated"], [g for g in body["gainers"]
                                  if 1.0 <= g["price"] <= 30.0 and not NOT_COMMON.search(g["symbol"])]


def main():
    with open(sys.argv[1], "rb") as fh:
        keys = tomllib.load(fh)["alpaca"]
    url = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:2488"

    wide, err = daemon_scan(url, rows=50, above_price=1.0, below_price=30.0)
    if err:
        print("scanner (wide) refused:", err)
        return 1
    narrow, err = daemon_scan(url, rows=30, above_price=1.0, below_price=30.0, above_volume=300000,
                              market_cap_below=2000.0)
    if err:
        print("scanner (as the trader asks) refused:", err)
        return 1
    updated, gainers = market(keys)

    print(f"IBKR scanner, 50 rows, no volume floor ({len(wide)}): {' '.join(wide)}")
    print(f"IBKR scanner, as the trader asks ({len(narrow)}): {' '.join(narrow)}")
    print(f"market gainers $1-30, common stock ({len(gainers)}), as of {updated}:")
    missed_wide = missed_narrow = 0
    for g in gainers:
        in_wide, in_narrow = g["symbol"] in wide, g["symbol"] in narrow
        missed_wide += not in_wide
        missed_narrow += not in_narrow
        print(f"  {g['symbol']:6} {g['percent_change']:+7.1f}%  ${g['price']:<8}  "
              f"wide scan: {'yes' if in_wide else 'NO '}  trader's scan: {'yes' if in_narrow else 'NO'}")
    print(f"missed by the wide scan: {missed_wide} of {len(gainers)}; "
          f"by the trader's scan: {missed_narrow} of {len(gainers)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
