#!/usr/bin/env python3
"""What the nightly universe job stores must be what the survey join reads.

    python3 tests/universe_stats_store.py

Two defects, found the same afternoon, each of which alone left the survey CSV
without its multi-horizon columns for six weeks:

  1. `bin/aitrader-universe` built `BrokerRouter(settings())` and failed every
     night before storing anything (covered by tests/installer_coverage.py).
  2. Behind it, `refresh_type` keyed every row by `str(asset_type)`, which for
     the enum the runner passes is "AssetType.STOCK" — while the survey asks
     `load_for_type(conn, "stock")`. Rows written under the wrong key are never
     joined, and the survey reads exactly as if the job had never run.

This drives `refresh_type` end to end into an in-memory store with a two-method
stand-in for the broker that returns a fixed daily series, then reads the store
back the way `snapshot_type_to_csv` does. The series is a fixture, not a
result: nothing here claims anything about a market.
"""

import datetime
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


class TwoMethodBroker:
    """Only what refresh_type calls: the symbol list and a bars pull."""

    def __init__(self, symbols, series):
        self.symbols = symbols
        self.series = series
        self.calls = []

    def get_tradeable_assets(self, asset_type=None):
        self.calls.append(("assets", asset_type))
        return [{"symbol": s, "name": s} for s in self.symbols]

    def get_bars(self, symbols, **kw):
        self.calls.append(("bars", tuple(symbols), kw))
        return {s: self.series for s in symbols}


def daily_series(n=300, start=100.0):
    """A flat-ish adjusted daily series long enough to fill every horizon."""
    day = datetime.date(2025, 6, 2)
    out = []
    px = start
    for i in range(n):
        px = px * (1.0 + (0.002 if i % 3 else -0.001))
        out.append({"t": day.isoformat() + "T00:00:00Z", "o": px, "h": px * 1.01,
                    "l": px * 0.99, "c": px, "v": 1000 + i})
        day += datetime.timedelta(days=1)
    return out


def main():
    from aitrader import universe_stats
    from aitrader.asset_types import AssetType

    print("\nthe store key is the plain type name:")
    check("enum -> 'stock'", universe_stats.type_key(AssetType.STOCK) == "stock")
    check("enum -> 'futures'", universe_stats.type_key(AssetType.FUTURES) == "futures")
    check("a string passes through", universe_stats.type_key("crypto") == "crypto")
    check("never the enum's repr",
          universe_stats.type_key(AssetType.STOCK) != str(AssetType.STOCK),
          str(AssetType.STOCK))

    print("\nrefresh_type with the enum the runner passes, read back as the survey does:")
    conn = universe_stats.get_db(":memory:")
    broker = TwoMethodBroker(["MU", "NVDA", "ET"], daily_series())
    st = universe_stats.refresh_type(broker, conn, AssetType.STOCK,
                                     "2026-09-04T16:00:00+00:00", "2025-06-01")
    check("three symbols stored", st["stored"] == 3, str(st))
    check("the stats dict names the plain type", st["asset_type"] == "stock", st["asset_type"])

    joined = universe_stats.load_for_type(conn, AssetType.STOCK.value)
    check("load_for_type('stock') finds them", set(joined) == {"MU", "NVDA", "ET"},
          str(sorted(joined)))
    row = joined.get("MU", {})
    for col in ("ret1", "ret5", "ret20", "ret63", "ret252", "atr_pct", "pos52", "dd52"):
        check(f"MU carries {col}", row.get(col) is not None, str(row.get(col)))
    check("bars_used is the series length", row.get("bars_used") == 300, str(row.get("bars_used")))
    check("last_bar_date is the final bar", row.get("last_bar_date") == "2026-03-28",
          str(row.get("last_bar_date")))

    print("\nnothing is stored under the enum's repr:")
    wrong = conn.execute("SELECT COUNT(*) FROM universe_stats WHERE asset_type LIKE 'AssetType.%'").fetchone()[0]
    check("zero rows keyed 'AssetType.*'", wrong == 0, str(wrong))
    keys = [r[0] for r in conn.execute("SELECT DISTINCT asset_type FROM universe_stats")]
    check("the only key is 'stock'", keys == ["stock"], str(keys))

    print("\nthe pull asked for adjusted daily bars:")
    bar_calls = [c for c in broker.calls if c[0] == "bars"]
    check("one batch for three symbols", len(bar_calls) == 1, str(len(bar_calls)))
    kw = bar_calls[0][2] if bar_calls else {}
    check("timeframe 1Day", kw.get("timeframe") == "1Day", str(kw))
    check("split-adjusted", kw.get("adjustment") == universe_stats.BAR_ADJUSTMENT, str(kw))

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
