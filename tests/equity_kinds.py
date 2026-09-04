#!/usr/bin/env python3
"""The STOCK universe must hold stocks — not the warrants, rights and SPAC
units Alpaca files under the same `us_equity` class.

    python3 tests/equity_kinds.py [--assets alpaca_assets.csv]

Without --assets: fixed cases only (the hand-checked shapes from the vendor's
real list). With --assets (the CSV written by tests/alpaca_asset_kinds_probe.py):
classifies every row, prints the per-kind counts, and lists every row where the
symbol suffix and the name DISAGREE so the classifier is checked against the
vendor's actual wording rather than a guess.

Why. On 2026-09-04 itrader's stock survey returned 48 distinct symbols across
34 ranking calls; about half were warrants (ACONW, GFAIW, QUMSR, RIV.RT ...)
that traded a few thousand dollars. The agent's candidate set for "is any
stock worth buying" was five real companies. A warrant is not a stock, and the
list primitive should never have handed the survey one as a stock.
"""

import argparse
import csv
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


# (symbol, vendor name, expected kind) — every row is a real Alpaca listing.
CASES = [
    # warrants: name + Nasdaq 5th-letter W / Z / L, NYSE .WS and tranches
    ("FDMMW", "Freedom Metals Acquisition Corp. Warrants", "warrant"),
    ("GGROW", "Gogoro Inc. Warrant", "warrant"),
    ("OGGWZ", "Osisko Gold Group Inc. Warrant expiring 5/27/2027", "warrant"),
    ("BCTXL", "BriaCell Therapeutics Corp. Warrant expiring 2031", "warrant"),
    ("OPENL", "Opendoor Technologies Inc Series A Warrants, each whole warrant "
              "exercisable to purchase one share of Common Stock", "warrant"),
    ("ZKPW", "Lafayette Digital Acquisition Corp. I Warrant", "warrant"),
    ("ACHR.WS", "Archer Aviation Inc. Redeemable Warrants, each whole warrant "
                "exercisable for one Class A common stock", "warrant"),
    ("NE.WSA", "Noble Corporation plc Tranche 2 Warrants", "warrant"),
    # a warrant whose name does not say so — the suffix backstop
    ("PSNYW", "Polestar Automotive Holding UK PLC Class C-1 ADS (ADW)", "warrant"),
    # rights
    ("QUMSR", "Quetta Acquisition Corp Rights", "right"),
    ("AMPGZ", "Amplitech Group, Inc. Series B Right", "right"),
    ("RIV.RT", "RiverNorth Opportunities Fund, Inc. Rights (expiring September 23, 2026)", "right"),
    ("GLED.RT", "GalaxyEdge Acquisition Corporation Rights to receive one-fourth "
                "(1/4) of one ordinary share", "right"),
    # SPAC units: bundles, .U and 5th-letter U, and the 4-letter oddity
    ("GLED.U", "GalaxyEdge Acquisition Corporation Units, each consisting of one "
               "Ordinary Share and one Right entitling the holder to receive 1/4th "
               "of one ordinary share", "unit"),
    ("AAC.U", "Ares Acquisition Corporation III Units, each consisting of one Class "
              "A ordinary share and one-tenth of one redeemable warrant", "unit"),
    ("BEAGU", "Bold Eagle Acquisition Corp. Units", "unit"),
    ("BDCIU", "BTC Development Corp. Unit", "unit"),
    ("ZKPU", "Lafayette Digital Acquisition Corp. I Unit", "unit"),
    # STOCKS that a naive "unit" or suffix rule would wrongly drop
    ("ET", "Energy Transfer LP Common Units representing limited partner interests", "stock"),
    ("PAA", "Plains All American Pipeline, L.P. Common Units representing Limited "
            "Partner Interests", "stock"),
    ("KRP", "Kimbell Royalty Partners, LP Common Units representing Limited Partner "
            "Interests", "stock"),
    ("DMLP", "Dorchester Minerals, L.P. Common Units Representing Limited Partnership "
             "Interests", "stock"),
    ("MARPS", "Marine Petroleum Trust Units of Beneficial Interest", "stock"),
    ("BPYPP", "Brookfield Property Partners L.P. 6.50% Class A Cumulative Redeemable "
              "Perpetual Preferred Units", "stock"),
    ("SEAL.PRA", "Seapeak LLC 9.00% Series A Cumulative Redeemable Perpetual Preferred "
                 "Units", "stock"),
    ("SOMN", "The Southern Company 2025 Series A Corporate Units", "stock"),
    ("NEE.PRS", "NextEra Energy, Inc. 7.299% Corporate Units", "stock"),
    ("TY.PR", "Tri-Continental Corporation $2.50 Cumulative Preferred", "stock"),
    ("C.PRR", "Citigroup Inc. Depositary Shares, Each Representing a 1/1,000th Interest "
              "in a Share of 6.250% Noncumulative Preferred Stock, Series II", "stock"),
    # depositary shares whose boilerplate says "the right to receive" — stocks
    ("AMX", "America Movil S.A.B de C.V American Depositary Shares (each representing "
            "the right to receive twenty (20) Series B Shares)", "stock"),
    ("RLX", "RLX Technology Inc. American Depositary Shares, each representing the right "
            "to receive one (1) Class A ordinary share", "stock"),
    ("WDH", "Waterdrop Inc. American Depositary Shares (each representing the right to "
            "receive 10 Class A Ordinary Shares)", "stock"),
    ("UAC", "United Acquisition Corp. I", "stock"),
    ("CW", "Curtiss-Wright Corp.", "stock"),
    ("PDP", "Invesco Exchange-Traded Fund Trust Invesco Dorsey Wright Momentum ETF", "stock"),
    ("BRK.B", "Berkshire Hathaway Inc. Class B", "stock"),
    ("MU", "Micron Technology, Inc. Common Stock", "stock"),
    ("NVDA", "NVIDIA Corporation Common Stock", "stock"),
    ("GROW", "U.S. Global Investors, Inc. Class A Common Stock", "stock"),
    ("SU", "Suncor Energy Inc. Common Stock", "stock"),
    ("ROKU", "Roku, Inc. Class A Common Stock", "stock"),
]


def fixed_cases():
    from aitrader.asset_types import equity_kind, partition_equities

    print("\nhand-checked vendor listings:")
    for sym, name, want in CASES:
        got = equity_kind(sym, name)
        check(f"{sym:<9} -> {want}", got == want, f"got {got}" if got != want else "")

    print("\nmangled and empty inputs:")
    check("a backticked symbol still classifies", equity_kind("FDMMW`", "X Warrants") == "warrant")
    check("no name, ordinary 4-letter symbol -> stock", equity_kind("ROKU") == "stock")
    check("no name, 5th-letter W -> warrant", equity_kind("ABCDW") == "warrant")
    check("no name, 5th-letter U -> unit", equity_kind("ABCDU") == "unit")
    check("no name, .WS -> warrant", equity_kind("ABC.WS") == "warrant")
    check("empty symbol -> stock (never raises)", equity_kind("", "") == "stock")

    print("\npartition_equities keeps the shape the brokers return:")
    rows = [{"symbol": "MU", "name": "Micron Technology, Inc. Common Stock"},
            {"symbol": "FDMMW", "name": "Freedom Metals Acquisition Corp. Warrants"},
            {"symbol": "RIV.RT", "name": "RiverNorth Rights"},
            {"symbol": "AAC.U", "name": "Ares Acquisition Corporation III Units, each consisting of"},
            {"symbol": "ET", "name": "Energy Transfer LP Common Units"}]
    kept, dropped = partition_equities(rows)
    check("stocks kept", [r["symbol"] for r in kept] == ["MU", "ET"], str([r["symbol"] for r in kept]))
    check("kept rows carry kind='stock'", all(r.get("kind") == "stock" for r in kept))
    check("dropped counted per kind", dropped == {"warrant": 1, "right": 1, "unit": 1}, str(dropped))


def against_vendor_list(path):
    from aitrader.asset_types import equity_kind, WARRANT_SUFFIXES, RIGHT_SUFFIXES, UNIT_SUFFIXES

    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    print(f"\nvendor list: {len(rows)} active tradable us_equity rows from {path}")

    counts = {}
    disagree = []
    for r in rows:
        sym, name = r["symbol"], r.get("name", "")
        kind = equity_kind(sym, name)
        counts[kind] = counts.get(kind, 0) + 1
        nm = name.lower()
        root, _, suffix = sym.upper().partition(".")
        fifth = root[-1] if len(root) == 5 and not suffix else ""
        by_symbol = ("warrant" if suffix in WARRANT_SUFFIXES or fifth == "W" else
                     "right" if suffix in RIGHT_SUFFIXES or fifth == "R" else
                     "unit" if suffix in UNIT_SUFFIXES or fifth == "U" else "stock")
        by_name = ("unit" if re.search(r"\bunits?\b", nm)
                   and re.search(r"each consisting of|\bacquisition\b", nm) else
                   "right" if re.search(r"\brights?\b(?!\s+to\b)", nm) else
                   "warrant" if re.search(r"\bwarrants?\b", nm) else "stock")
        if by_symbol != by_name:
            disagree.append((sym, name, by_symbol, by_name, kind))

    print("  classified:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    check("the vendor list is mostly stock", counts.get("stock", 0) > 0.8 * len(rows))
    check("and it does hold warrants", counts.get("warrant", 0) > 100, str(counts.get("warrant")))
    check("rights", counts.get("right", 0) > 10, str(counts.get("right")))
    check("units", counts.get("unit", 0) > 50, str(counts.get("unit")))

    known = {r["symbol"]: r.get("name", "") for r in rows}
    for sym in ("ET", "PAA", "MU", "NVDA", "BRK.B", "SU", "ROKU"):
        if sym in known:
            check(f"{sym} is a stock on the live list", equity_kind(sym, known[sym]) == "stock")

    print(f"\n  {len(disagree)} rows where symbol shape and name disagree — the classifier's call "
          "on each (read these; a wrong 'stock' is a junk row, a wrong non-stock hides a company):")
    for sym, name, bs, bn, kind in disagree:
        print(f"    {sym:<9} symbol={bs:<7} name={bn:<7} -> {kind:<7} {name[:80]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", help="CSV from tests/alpaca_asset_kinds_probe.py")
    args = ap.parse_args()
    fixed_cases()
    if args.assets:
        against_vendor_list(args.assets)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED:")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
