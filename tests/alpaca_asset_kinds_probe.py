#!/usr/bin/env python3
"""Dump Alpaca's ACTIVE + tradable us_equity asset list and tally how the
names and symbols of warrants, rights and units are written.

    python3 tests/alpaca_asset_kinds_probe.py [--out assets.csv]

READ ONLY: one GET of the asset list, nothing else. Uses the node's own Alpaca
credentials (aitrader.credentials.load_alpaca_credentials).

Why this exists. Alpaca files warrants, rights and SPAC units under the same
`us_equity` asset class as common stock, and `get_tradeable_assets(STOCK)`
passes every one of them into the survey universe. A floorless %-move ranking
over that universe is then dominated by warrant tickers trading a few thousand
dollars a day. The Asset model has no instrument-kind field, so the only
signals are the NAME and the SYMBOL SUFFIX — this probe shows both so the
classifier in aitrader/instruments.py is written against the vendor's actual
wording, not a guess.
"""

import argparse
import collections
import csv
import re
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="alpaca_assets.csv",
                    help="where to write symbol,name,exchange,... for every asset")
    args = ap.parse_args()

    from alpaca.trading.client import TradingClient
    from alpaca.trading.requests import GetAssetsRequest
    from alpaca.trading.enums import AssetClass, AssetStatus
    from aitrader.credentials import load_alpaca_credentials

    key, secret = load_alpaca_credentials()
    tc = TradingClient(key, secret, paper=True)
    assets = tc.get_all_assets(filter=GetAssetsRequest(
        asset_class=AssetClass.US_EQUITY, status=AssetStatus.ACTIVE))
    assets = [a for a in assets if a.tradable]

    def ev(v):
        return getattr(v, "value", v)

    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "name", "exchange", "shortable", "marginable",
                    "fractionable", "attributes"])
        for a in assets:
            w.writerow([a.symbol, a.name or "", ev(a.exchange), a.shortable,
                        a.marginable, a.fractionable,
                        "|".join(a.attributes or [])])
    print(f"{len(assets)} active tradable us_equity assets -> {args.out}\n")

    words = collections.Counter()
    for a in assets:
        nm = (a.name or "").lower()
        for kw in ("warrant", "right", "unit", "preferred", "depositary",
                   "notes", "debenture", "trust", "etf", "fund"):
            if re.search(r"\b" + kw + r"s?\b", nm):
                words[kw] += 1
    print("name keyword counts (whole-word, singular or plural):")
    for kw, n in words.most_common():
        print(f"  {kw:<12} {n}")

    print("\nsymbol shape counts:")
    shapes = collections.Counter()
    for a in assets:
        s = a.symbol
        if "." in s:
            shapes["dot." + s.split(".", 1)[1]] += 1
        elif len(s) == 5:
            shapes["5-letter ending " + s[-1]] += 1
        else:
            shapes[f"{len(s)}-letter"] += 1
    for k, n in sorted(shapes.items(), key=lambda t: -t[1])[:25]:
        print(f"  {k:<22} {n}")

    print("\nsamples — name says warrant/right/unit, by symbol shape:")
    seen = collections.defaultdict(list)
    for a in assets:
        nm = (a.name or "").lower()
        kind = next((k for k in ("warrant", "right", "unit")
                     if re.search(r"\b" + k + r"s?\b", nm)), None)
        if not kind:
            continue
        s = a.symbol
        shape = ("dot." + s.split(".", 1)[1]) if "." in s else (
            f"5:{s[-1]}" if len(s) == 5 else f"{len(s)}-letter")
        if len(seen[(kind, shape)]) < 4:
            seen[(kind, shape)].append(f"{s} = {a.name}")
    for (kind, shape), rows in sorted(seen.items()):
        print(f"  {kind:<8} {shape:<10}")
        for r in rows:
            print(f"      {r}")

    print("\nsamples — symbol looks like a warrant/right/unit but the name "
          "does NOT say so (a suffix rule alone would misfire here):")
    n = 0
    for a in assets:
        s, nm = a.symbol, (a.name or "").lower()
        suffix = (s.endswith(".WS") or s.endswith(".RT") or s.endswith(".U")
                  or (len(s) == 5 and s[-1] in "WRU"))
        if suffix and not re.search(r"\b(warrant|right|unit)s?\b", nm):
            print(f"      {s} = {a.name}")
            n += 1
            if n >= 25:
                break
    return 0


if __name__ == "__main__":
    sys.exit(main())
