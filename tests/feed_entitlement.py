"""Verify what the Alpaca data subscription actually delivers, per feed.

Run after any change to the Alpaca data plan. It answers three questions that
the subscription page CANNOT answer, because the failure modes are silent:

  1. Is real-time SIP entitled?            (free tier -> APIError on snapshots)
  2. Is SIP really SIP, or IEX in disguise?
     Memory `survey-prev-session-liquidity-columns` records this account
     SILENTLY returning IEX numbers under feed=sip rather than erroring. Equal
     volumes across iex/sip is that failure, not a passing test.
  3. How stale is each feed right now?     (delayed_sip runs ~15 min behind)

    sudo -u atrader env PYTHONPATH=/src/aitrader python3 tests/feed_entitlement.py

PYTHONPATH matters: without it the driver comes from the installed package, not
the tree you just edited.

This calls the Alpaca SDK DIRECTLY rather than going through
AlpacaBroker.get_stock_snapshots, because that method's resolve_feed() swallows
a 403 and falls back to the configured feed — exactly the masking this script
exists to defeat.

Read-only: snapshots only, no orders. Freshness is only meaningful during the
regular session; outside it every feed legitimately shows the last print.
"""
import datetime
import sys

from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockSnapshotRequest

from aitrader.credentials import load_alpaca_credentials

SYMBOLS = ["AAPL", "NVDA", "SPY"]
FEEDS = [("iex", DataFeed.IEX),
         ("sip", DataFeed.SIP),
         ("delayed_sip", DataFeed.DELAYED_SIP)]


def pull(client, feed):
    """Return {symbol: {...}} for one feed, or an error string."""
    try:
        snaps = client.get_stock_snapshot(
            StockSnapshotRequest(symbol_or_symbols=SYMBOLS, feed=feed))
    except Exception as e:
        return str(e)

    out = {}
    for sym, snap in snaps.items():
        trade = getattr(snap, "latest_trade", None)
        day = getattr(snap, "daily_bar", None)
        prev = getattr(snap, "previous_daily_bar", None)
        out[sym] = {
            "price": getattr(trade, "price", None),
            "ts": getattr(trade, "timestamp", None),
            "day_volume": getattr(day, "volume", None),
            "prev_volume": getattr(prev, "volume", None),
            "prev_date": getattr(day, "timestamp", None),
        }
    return out


def age_minutes(ts, now):
    if ts is None:
        return None
    return (now - ts).total_seconds() / 60.0


def main():
    api_key, secret_key = load_alpaca_credentials()
    client = StockHistoricalDataClient(api_key=api_key, secret_key=secret_key)
    now = datetime.datetime.now(datetime.timezone.utc)

    print(f"now (UTC): {now:%Y-%m-%d %H:%M:%S}")
    results = {}
    for name, feed in FEEDS:
        print(f"\n===== feed={name} =====")
        got = pull(client, feed)
        results[name] = got
        if isinstance(got, str):
            print(f"  ERROR: {got}")
            continue
        for sym in SYMBOLS:
            row = got.get(sym)
            if row is None:
                print(f"  {sym:<6} (no snapshot returned)")
                continue
            age = age_minutes(row["ts"], now)
            age_s = f"{age:6.1f}m" if age is not None else "     ?"
            print(f"  {sym:<6} last={row['price']!s:<10} age={age_s}"
                  f"  day_vol={row['day_volume']!s:<14}"
                  f"  prev_vol={row['prev_volume']!s}")

    print("\n===== verdict =====")
    iex, sip = results.get("iex"), results.get("sip")

    if isinstance(sip, str):
        print("  SIP NOT ENTITLED — snapshots error under feed=sip.")
        print(f"    {sip}")
        print("  -> Keep alpaca_data_feed=iex; use delayed_sip for volume.")
        return 1

    if isinstance(iex, str):
        print(f"  IEX errored ({iex}) — cannot compare. Investigate.")
        return 1

    same = [s for s in SYMBOLS
            if iex.get(s, {}).get("prev_volume") is not None
            and iex.get(s, {}).get("prev_volume") == sip.get(s, {}).get("prev_volume")]
    if len(same) == len(SYMBOLS):
        print("  SILENT FALLBACK — feed=sip returned IEX's numbers on every")
        print("  symbol (identical prev_volume). The subscription is NOT")
        print("  reaching this key. Do not switch alpaca_data_feed to sip.")
        return 1

    print("  SIP ENTITLED and distinct from IEX. Ratios (sip / iex prev_volume):")
    for s in SYMBOLS:
        a = iex.get(s, {}).get("prev_volume")
        b = sip.get(s, {}).get("prev_volume")
        if a and b:
            print(f"    {s:<6} {b:>14,} / {a:>12,}  = {b / a:5.1f}x")

    ages = [age_minutes(sip[s]["ts"], now) for s in SYMBOLS
            if sip.get(s, {}).get("ts") is not None]
    if ages:
        worst = max(ages)
        print(f"  SIP latest-trade age: {worst:.1f} min (worst of {len(ages)}).")
        print("  During the regular session this should be well under 1 min.")
        print("  If it is ~15 min, you are on delayed SIP, not real-time.")

    print("\n  -> Set alpaca_data_feed=sip AND alpaca_survey_feed=sip in")
    print("     ~/.config/aitrader/settings.toml on each node.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
