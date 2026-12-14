"""aitrader-import-statement: an IBKR Activity Statement's trades into the
ledger.

The recorder reads executions from the Gateway, which reaches back days at
most, so the ledger starts when the daemon first ran. An Activity Statement
(Client Portal → Reporting → Statements, CSV) holds every trade since the
account opened or was reset. This parses its Trades section and hands the
fills to the daemon, which is broker.db's only writer:

    aitrader-import-statement statement.csv
    aitrader-import-statement - < statement.csv
    aitrader-import-statement --parse-only statement.csv

The daemon resolves each contract through the backend's own contract
details, so an imported fill lands on the instrument the backend's own fills
do, with the price magnifier its price needs (a statement quotes a future in
dollars, IBKR's executions in cents when the magnifier is 100). It imports
only fills from before the recorder's first one: from there on the table
already holds the executions themselves.

What a statement does not carry, an imported fill does not have: an
execution id (each row gets `statement:<hash>`, so a second import of the
same statement adds nothing), the order's perm id and ref (so no reason),
the client and the exchange. A statement's trade rows are orders by default,
an order's executions combined at their average price.
"""

import argparse
import csv
import hashlib
import io
import json
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from aitrader.broker import BrokerError, client

EXEC_PREFIX = "statement:"

SEC_TYPES = {"Stocks": "STK", "Futures": "FUT", "Forex": "CASH",
             "Equity and Index Options": "OPT", "Options On Futures": "FOP"}

# The zone a statement's times are in is the one it was generated in.
ZONES = {"EST": "America/New_York", "EDT": "America/New_York",
         "CST": "America/Chicago", "CDT": "America/Chicago",
         "MST": "America/Denver", "MDT": "America/Denver",
         "PST": "America/Los_Angeles", "PDT": "America/Los_Angeles"}


class StatementError(ValueError):
    pass


def number(s):
    s = (s or "").replace(",", "").strip()
    return float(s) if s else None


def statement_zone(when_generated):
    """'2026-10-30, 23:16:53 EDT' -> America/New_York."""
    abbrev = (when_generated or "").strip().rsplit(" ", 1)[-1]
    if abbrev not in ZONES:
        raise StatementError(f"no time zone known for the statement's {abbrev!r}; pass --tz")
    return ZONES[abbrev]


def parse(text, tz=None):
    """The statement's trades as fills: newest last, in the statement's
    order. Raises StatementError on a file that is not an Activity
    Statement, or on a trade row in an asset category not imported."""
    sections = {}
    when = None
    instruments = {}
    trades = []
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 2:
            continue
        section, kind, cells = row[0], row[1], row[2:]
        if kind == "Header":
            sections[section] = cells
            continue
        if kind != "Data" or section not in sections:
            continue
        rec = dict(zip(sections[section], cells))
        if section == "Statement" and cells[:1] == ["WhenGenerated"]:
            when = cells[1] if len(cells) > 1 else None
        elif section == "Financial Instrument Information":
            instruments[(rec.get("Asset Category"), rec.get("Symbol"))] = rec
        elif section == "Trades" and rec.get("DataDiscriminator") in ("Order", "Trade"):
            trades.append(rec)
    if "Trades" not in sections:
        raise StatementError("no Trades section: not an IBKR Activity Statement")
    zone = ZoneInfo(tz or statement_zone(when))

    fills, seen = [], {}
    for rec in trades:
        category = rec.get("Asset Category")
        if category not in SEC_TYPES:
            raise StatementError(f"trades in {category!r} are not imported")
        qty = number(rec.get("Quantity"))
        price = number(rec.get("T. Price"))
        local = datetime.strptime(rec["Date/Time"], "%Y-%m-%d, %H:%M:%S").replace(tzinfo=zone)
        forex = category == "Forex"
        comm = number(rec.get("Comm in USD") if forex else rec.get("Comm/Fee"))
        ident = "|".join((category, rec.get("Currency") or "", rec.get("Symbol") or "", rec["Date/Time"],
                          rec.get("Quantity") or "", rec.get("T. Price") or "",
                          rec.get("Comm in USD") or rec.get("Comm/Fee") or ""))
        # Two identical rows are two fills; the count keeps their ids apart.
        n = seen[ident] = seen.get(ident, 0) + 1
        info = instruments.get((category, rec.get("Symbol"))) or {}
        fills.append({
            "exec_id": f"{EXEC_PREFIX}{hashlib.sha1(f'{ident}#{n}'.encode()).hexdigest()[:20]}",
            "sec_type": SEC_TYPES[category], "symbol": rec.get("Symbol"),
            "con_id": info.get("Conid") or None, "currency": rec.get("Currency"),
            "side": "buy" if qty > 0 else "sell", "qty": abs(qty), "price": price,
            "time": local.astimezone(timezone.utc).isoformat(),
            "commission": None if comm is None else abs(comm),
            "commission_currency": "USD" if forex else rec.get("Currency"),
            "realized_pnl": None if forex else number(rec.get("Realized P/L")),
        })
    return fills


def main():
    ap = argparse.ArgumentParser(prog="aitrader-import-statement",
                                 description="Import an IBKR Activity Statement's trades into the ledger.")
    ap.add_argument("path", help="the statement CSV, or - for stdin")
    ap.add_argument("--tz", help="the zone the statement's times are in (default: from WhenGenerated)")
    ap.add_argument("--parse-only", action="store_true", help="print what would be sent and stop")
    ap.add_argument("--url", help="the broker daemon (default: from broker.toml)")
    args = ap.parse_args()
    if args.path == "-":
        text = sys.stdin.read()
    else:
        with open(args.path, encoding="utf-8-sig") as f:
            text = f.read()
    try:
        fills = parse(text.lstrip("﻿"), args.tz)
    except StatementError as exc:
        sys.exit(f"aitrader-import-statement: {exc}")
    if args.parse_only:
        counts = {}
        for f in fills:
            counts[f["sec_type"]] = counts.get(f["sec_type"], 0) + 1
        print(json.dumps({"fills": len(fills), "by_sec_type": counts,
                          "first": fills[0] if fills else None, "last": fills[-1] if fills else None},
                         indent=2))
        return
    try:
        result = client.import_statement(fills, url=args.url)
    except BrokerError as exc:
        sys.exit(f"aitrader-import-statement: {exc}")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
