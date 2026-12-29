"""Bars kept by the broker daemon in bars.db (aitrader/broker/barstore.py), offline.

    PYTHONPATH=/src/aitrader python3 tests/barstore_offline.py

IBKR: its own SKIL 1-minute bars, asked through the broker daemon as the
dashboard on 2026-12-16 (tests/data): 14:00-14:30 ET, and 14:10-14:20 ET on
their own. Kept from the first answer, the second window comes back from the
store bar for bar as IBKR gave it; a window the store does not cover, a
duration in days and a daily bar go to the broker as before; a live read
asks the broker for only the bars since those kept.

Ironbeam: its own MES March 2027 answers, read through the futures daemon on
2026-12-17 14:41 UTC (tests/data/bars-MESH27-ironbeam-20261217.json): daily
bars (stamped at each session's end; today's session is not in them), a
short daily read, and 1-minute bars. They are kept under the market
FUT:CME:MES:202703 and the session's date, and served for past windows,
which Ironbeam itself cannot answer.
"""

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

from aitrader.broker import barstore

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
FAILED = 0


def check(label, ok, detail=""):
    global FAILED
    FAILED += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"\n      {detail}" if detail and not ok else ""))


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        return json.load(fh)["result"]


def request(duration, end, **more):
    return {"contract": {"symbol": "SKIL"}, "duration": duration, "bar_size": "1 min", "end": end,
            "use_rth": False, "what_to_show": "", "max_bars": 500, **more}


def main():
    wide = load("bars-SKIL-20261216-1400-1430.json")
    narrow = load("bars-SKIL-20261216-1410-1420.json")
    conn = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))
    now = datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc)

    kept = barstore.keep(conn, request("1800 S", "20261216 14:30:00 US/Eastern"), wide, now, "ibkr")
    check("the 30 completed bars of the wide answer are kept", kept == 30, f"kept {kept}")

    got = barstore.answer(conn, request("600 S", "20261216 14:20:00 US/Eastern"), now, "ibkr")
    check("the narrow window comes from the store", got is not None)
    check("bar for bar as IBKR gave it", got is not None and got["bars"] == narrow["bars"],
          f"store {[(b['time'], b['close']) for b in (got or {}).get('bars', [])][:3]} ... "
          f"IBKR {[(b['time'], b['close']) for b in narrow['bars']][:3]} ...")
    check("with IBKR's contract", got is not None and got["contract"].get("symbol") == "SKIL")

    check("a live read (no end) goes to the broker", barstore.answer(conn, request("600 S", ""), now, "ibkr") is None)
    check("a window past what is kept goes to the broker",
          barstore.answer(conn, request("600 S", "20261216 14:40:00 US/Eastern"), now, "ibkr") is None)
    check("a duration in days goes to the broker",
          barstore.answer(conn, request("1 D", "20261216 14:20:00 US/Eastern"), now, "ibkr") is None)
    check("a daily bar goes to the broker",
          barstore.answer(conn, {**request("600 S", "20261216 14:20:00 US/Eastern"), "bar_size": "1 day"}, now, "ibkr") is None)
    check("an end without a time zone goes to the broker",
          barstore.answer(conn, request("600 S", "20261216 14:20:00"), now, "ibkr") is None)

    con_id = wide["contract"].get("con_id")
    by_id = barstore.answer(conn, {**request("600 S", "20261216 14:20:00 US/Eastern"), "contract": {"con_id": con_id}},
                            now, "ibkr")
    check("a contract given by its con_id alone is found", by_id is not None and by_id["bars"] == narrow["bars"])

    early = datetime(2026, 12, 16, 19, 15, 30, tzinfo=timezone.utc)
    conn2 = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))
    part = barstore.keep(conn2, request("1800 S", "20261216 14:30:00 US/Eastern"), wide, early, "ibkr")
    check("a bar still forming when answered is not kept", part == 15, f"kept {part} of 30 at 19:15:30 UTC")
    check("nor is a window reaching past the completed bars served",
          barstore.answer(conn2, request("600 S", "20261216 14:20:00 US/Eastern"), now, "ibkr") is None)

    live_ibkr(wide)
    ironbeam()
    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


def live_ibkr(wide):
    print("\nIBKR, a live read:")
    conn = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))
    barstore.keep(conn, request("1800 S", "20261216 14:30:00 US/Eastern"), wide, datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc), "ibkr")
    soon = datetime(2026, 12, 16, 19, 31, tzinfo=timezone.utc)
    plan = barstore.plan(conn, request("1800 S", ""), soon, "ibkr")
    check("a live read over kept bars asks the broker for only the newest", "merge" in plan
          and barstore.duration_of(plan["ask"]["duration"])[0] < 1800, str(plan.get("ask")))
    fresh = {**wide, "bars": wide["bars"][-2:]}
    merged = barstore.merge(conn, request("1800 S", ""), plan["merge"], fresh, soon, "ibkr")
    check("its answer is the kept bars, then the broker's, as IBKR gave them",
          merged["bars"] == wide["bars"][1:], f"{len(merged['bars'])} bars, kept {merged.get('kept')}")
    late = datetime(2026, 12, 16, 21, 0, tzinfo=timezone.utc)
    check("a live read past everything kept goes to the broker as asked",
          barstore.plan(conn, request("600 S", ""), late, "ibkr") == {"ask": request("600 S", "")})
    check("a daily live read on IBKR goes to IBKR as asked",
          barstore.plan(conn, {**request("40 D", ""), "bar_size": "1 day"}, late, "ibkr").keys() == {"ask"})


def ironbeam():
    print("\nIronbeam, MES March 2027:")
    with open(os.path.join(HERE, "bars-MESH27-ironbeam-20261217.json"), encoding="utf-8") as fh:
        rec = json.load(fh)
    at = datetime.fromisoformat(rec["at"])
    daily, recent, minutes = rec["daily"], rec["daily_recent"], rec["minutes"]
    conn = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))

    n = barstore.keep(conn, daily["args"], daily["result"], at, "ironbeam")
    check("every session in Ironbeam's daily answer has ended, and all are kept",
          n == len(daily["result"]["bars"]), f"kept {n} of {len(daily['result']['bars'])}")
    row = conn.execute("SELECT market, max(time) FROM bars WHERE bar_size = '1 day'").fetchone()
    check("kept by the market and the session's date, not Ironbeam's stamp",
          row == ("FUT:CME:MES:202703", "2026-12-16"), str(row))

    past = {"contract": {"symbol": "MES", "sec_type": "FUT", "expiry": "202703"}, "bar_size": "1 day",
            "duration": "20 D", "end": "20261216 17:00:00 US/Central"}
    got = barstore.answer(conn, past, at, "ironbeam")
    check("a past daily window is answered from bars.db (Ironbeam cannot answer one)",
          got is not None and got["bars"] == daily["result"]["bars"][-20:],
          str((got or {}).get("count")))
    check("found from a request that names no exchange", got is not None and got["contract"].get("exch_sym") == "XCME:MES.H27")

    live = dict(daily["args"], duration="40 D")
    plan = barstore.plan(conn, live, at, "ironbeam")
    check("a live daily read asks Ironbeam for only the newest sessions", "merge" in plan
          and plan["ask"]["duration"] == "3 D", str(plan.get("ask")))
    merged = barstore.merge(conn, live, plan["merge"], recent["result"], at, "ironbeam")
    check("its answer is 40 sessions, the newest from Ironbeam's read",
          merged["count"] == 40 and merged["bars"][-1] == recent["result"]["bars"][-1]
          and merged["bars"] == daily["result"]["bars"][-40:], f"count {merged['count']}, kept {merged.get('kept')}")

    m = barstore.keep(conn, minutes["args"], minutes["result"], at, "ironbeam")
    check("the minute still forming is not kept", m == len(minutes["result"]["bars"]) - 1,
          f"kept {m} of {len(minutes['result']['bars'])}")
    window = dict(minutes["args"], duration="600 S", end="20261217-14:40:00")
    got = barstore.answer(conn, window, at, "ironbeam")
    check("a past minute window is answered from bars.db",
          got is not None and got["bars"] == minutes["result"]["bars"][19:29], str((got or {}).get("count")))
    plan = barstore.plan(conn, minutes["args"], at, "ironbeam")
    check("a live minute read asks for only the newest minutes", "merge" in plan
          and barstore.duration_of(plan["ask"]["duration"])[0] < 1800, str(plan.get("ask")))
    merged = barstore.merge(conn, minutes["args"], plan["merge"], minutes["result"], at, "ironbeam")
    check("and its last bar is Ironbeam's, still forming", merged["bars"][-1] == minutes["result"]["bars"][-1])

    young = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))
    barstore.keep(young, dict(daily["args"], duration="100 D"), daily["result"], at, "ironbeam")
    got = barstore.answer(young, dict(past, duration="90 D"), at, "ironbeam")
    check("fewer sessions than asked means the contract's first bar: a longer window is served whole",
          got is not None and got["bars"] == daily["result"]["bars"], str((got or {}).get("count")))
    check("but not from a run that may have older bars",
          barstore.answer(conn, dict(past, duration="90 D"), at, "ironbeam") is None)

    current = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))
    barstore.keep(current, daily["args"], daily["result"], at, "ironbeam")
    barstore.plan(current, past, at, "ironbeam")
    check("a market read today whose last closed session (12-16) is kept is not stale",
          barstore.stale_daily(current, at, "ironbeam") == [])
    thursday = datetime(2026, 12, 18, 1, 0, tzinfo=timezone.utc)
    stale = barstore.stale_daily(current, thursday, "ironbeam")
    check("the next day, its 12-17 session not kept yet, it is read ahead",
          [m for m, _ in stale] == ["FUT:CME:MES:202703"], str(stale))
    check("by its contract's own id", stale and barstore.fresh_args(stale[0][1])["contract"] == {"exch_sym": "XCME:MES.H27"})
    check("a market nobody asked for in a week is left alone",
          barstore.stale_daily(current, at + timedelta(days=9), "ironbeam") == [])
    check("IBKR's daily bars are not read ahead (its daily windows go to IBKR)",
          barstore.stale_daily(current, thursday, "ibkr") == [])

    torn = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))
    partial = [dict(b, high=None, close=None) if i % 2 else b for i, b in enumerate(daily["result"]["bars"])]
    kept = barstore.keep(torn, daily["args"], {**daily["result"], "bars": partial}, at, "ironbeam")
    check("a bar without open, high, low or close is never kept (Ironbeam's v3 bars came so until 2.27.2)",
          kept == (len(partial) + 1) // 2, f"kept {kept} of {len(partial)}")
    check("and such a read covers no span: its window goes to the broker again",
          barstore.answer(torn, past, at, "ironbeam") is None
          and torn.execute("SELECT count(*) FROM spans").fetchone()[0] == 0)

    friday = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))
    to_friday = [b for b in daily["result"]["bars"] if b["time"] < "2026-12-12"]
    barstore.keep(friday, daily["args"], {**daily["result"], "bars": to_friday}, at, "ironbeam")
    sunday = dict(past, end="20261213 12:00:00 US/Central")
    got = barstore.answer(friday, sunday, at, "ironbeam")
    check("a window ending on a Sunday is the run kept to Friday",
          got is not None and got["bars"][-1] == to_friday[-1], str((got or {}).get("bars", [{}])[-1:]))
    check("a window ending on a weekday not kept goes to the broker",
          barstore.answer(friday, dict(past, end="20261214 18:00:00 US/Central"), at, "ironbeam") is None)

    weeks = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))
    old_window = dict(minutes["args"], duration="10800 S", end="20261201-04:30:00", max_bars=500)
    plan = barstore.plan(weeks, old_window, at, "ironbeam")
    reach = (at - datetime(2026, 12, 1, 1, 30, tzinfo=timezone.utc)).total_seconds() // 60
    check("a past window weeks back is read with enough bars to reach it, not the caller's 500",
          plan.get("refill") and plan["ask"]["max_bars"] >= reach, str(plan.get("ask", {}).get("max_bars")))

    other = barstore.connect(os.path.join(tempfile.mkdtemp(), "bars.db"))
    plan = barstore.plan(other, past, at, "ironbeam")
    check("a past window not kept is read up to now (Ironbeam takes no end), then answered",
          plan.get("refill") and "end" not in plan["ask"], str(plan))
    barstore.keep(other, plan["ask"], daily["result"], at, "ironbeam")
    check("from what that read kept", barstore.answer(other, past, at, "ironbeam") is not None)
    cut = barstore.trim(minutes["result"], window, at, "ironbeam")
    check("a live answer cut to a past window keeps only that window", cut["bars"] == minutes["result"]["bars"][19:29])


if __name__ == "__main__":
    sys.exit(main())
