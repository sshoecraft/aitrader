#!/usr/bin/env python3
"""Exercise aitrader.own_record against real sqlite stores.

Read-only against your live data: it builds its own temp journal.db and
memory.db, writes real-shaped rows through the package's own writers, and reads
them back through the same code path the broker MCP now calls after every entry
order.

    python3 tests/own_record.py

Covers the churn case this exists for: a name bought, stopped out, and bought
back ABOVE the exit price.
"""

import os
import sys
import tempfile
import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aitrader import journal_db, memory_db, own_record   # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def iso_hours_ago(hours):
    when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)
    return when.isoformat(timespec="seconds").replace("+00:00", "Z")


def main():
    tmp = tempfile.mkdtemp(prefix="own_record_")
    jpath = os.path.join(tmp, "journal.db")
    mpath = os.path.join(tmp, "memory.db")
    jc = journal_db.get_db(jpath)
    mc = memory_db.get_db(mpath)
    now = own_record.utc_iso_days_ago(0)

    # A real churn sequence: bought, stopped out lower, and about to buy back.
    journal_db.tx_upsert(jc, now, fill_id="f1", symbol="NVDA", side="buy",
                         qty=46, price=189.50, transaction_time=iso_hours_ago(50),
                         order_ref="entry_nvda_1", reason="breakout continuation")
    journal_db.tx_upsert(jc, now, fill_id="f2", symbol="NVDA", side="sell",
                         qty=46, price=182.10, transaction_time=iso_hours_ago(30),
                         order_ref="sl_nvda_1", reason="stopped out")
    # A different name, to prove the symbol filter works.
    journal_db.tx_upsert(jc, now, fill_id="f3", symbol="AMD", side="buy",
                         qty=10, price=100.0, transaction_time=iso_hours_ago(10),
                         order_ref="entry_amd_1", reason="unrelated")
    # Outside the 7-day window.
    journal_db.tx_upsert(jc, now, fill_id="f0", symbol="NVDA", side="buy",
                         qty=5, price=150.0, transaction_time=iso_hours_ago(24 * 30),
                         order_ref="entry_nvda_old", reason="ancient")

    memory_db.instrument_upsert(mc, now, "NVDA", episodes=1, wins=0, losses=1,
                                stopped_out=1, unfilled_orders=2,
                                realized_pnl=-340.40)

    print("\nbuying NVDA back at 191.00 after a 182.10 stop-out:")
    rec = own_record.for_symbol(jc, mc, "NVDA", days=7, side="buy", price=191.00)

    check("no unavailable key", "unavailable" not in rec, rec.get("unavailable", ""))
    check("window excludes the 30-day-old fill", rec["fill_count"] == 2,
          f"fill_count={rec['fill_count']}")
    check("other symbols excluded",
          all(f.get("side") in ("buy", "sell") for f in rec["fills"]) and rec["fill_count"] == 2)
    check("buys/sells counted", rec["buys_in_window"] == 1 and rec["sells_in_window"] == 1,
          f"{rec['buys_in_window']}/{rec['sells_in_window']}")
    check("last_sell surfaced", rec.get("last_sell", {}).get("price") == 182.10,
          str(rec.get("last_sell")))

    cmp = rec.get("vs_last_opposite_fill") or {}
    check("re-entry compared against the last SELL", cmp.get("prior_price") == 182.10,
          str(cmp.get("prior_price")))
    # (191.00 - 182.10) / 182.10 * 100 = 4.8874... -> 4.89
    check("percentage is correct arithmetic", cmp.get("pct") == 4.89, str(cmp.get("pct")))

    settled = rec.get("settled_all_time") or {}
    check("stop-out counter surfaced", settled.get("stopped_out") == 1, str(settled))
    check("unfilled orders surfaced", settled.get("unfilled_orders") == 2, str(settled))

    print("\nreason line is shown but never matched on:")
    reasons = [f.get("reason") for f in rec["fills"]]
    check("exit label carried through", "stopped out" in reasons, str(reasons))

    print("\nselling (comparison should flip to the last BUY):")
    rec2 = own_record.for_symbol(jc, mc, "NVDA", days=7, side="sell", price=200.0)
    cmp2 = rec2.get("vs_last_opposite_fill") or {}
    check("sell compares against last buy", cmp2.get("prior_price") == 189.50,
          str(cmp2.get("prior_price")))

    print("\nname never traded:")
    rec3 = own_record.for_symbol(jc, mc, "TSLA", days=7, side="buy", price=10.0)
    check("no fills, and says so with a count", rec3["fill_count"] == 0)
    check("no comparison invented", "vs_last_opposite_fill" not in rec3)
    check("settled record is explicitly None, not fabricated",
          rec3["settled_all_time"] is None)

    print("\na broken store must not look like a clean record:")
    jc.close()
    rec4 = own_record.for_symbol(jc, mc, "NVDA", days=7)
    check("closed connection reports unavailable", "unavailable" in rec4,
          str(rec4)[:80])
    check("and does NOT claim zero fills", "fill_count" not in rec4)

    print("\nattach() never raises, even with a garbage symbol:")
    out = own_record.attach({"id": "abc"}, "///nope///", side="buy", price=1.0)
    check("result preserved", out.get("id") == "abc")
    check("own_record present", "own_record" in out)

    out2 = own_record.attach("not a dict", "NVDA")
    check("non-dict result passed through untouched", out2 == "not a dict")

    print("\nhas_activity — what is worth showing at all:")
    check("a name with fills qualifies", own_record.has_activity({"fill_count": 2}))
    check("a name with only settled episodes qualifies",
          own_record.has_activity({"fill_count": 0,
                                   "settled_all_time": {"episodes": 3}}))
    check("a never-traded name does not",
          not own_record.has_activity({"fill_count": 0, "settled_all_time": None}))
    check("an UNAVAILABLE lookup does not — silence beats a false empty",
          not own_record.has_activity({"unavailable": "boom"}))
    check("a non-dict does not", not own_record.has_activity("nope"))

    print("\nattach_to_bars — the pre-decision channel:")
    # attach() runs after an order is away, so it cannot inform the order being
    # placed. Bars are pulled BEFORE the entry, so the record rides along there.
    # These connections are opened inside the call, so point the config at the
    # temp stores rather than asserting the call merely fails to explode.
    import aitrader.config as cfg
    real_settings, real_mem_get = cfg.settings, memory_db.get_db

    class TempSettings:
        journal_db = jpath

    cfg.settings = lambda: TempSettings()
    memory_db.get_db = lambda *a, **k: real_mem_get(mpath)
    try:
        bars = {"NVDA": [{"t": "x", "c": 1.0}], "TSLA": [{"t": "x", "c": 2.0}]}
        out3 = own_record.attach_to_bars(bars, ["NVDA", "TSLA"])
        rec = out3.get("own_record", {})
        check("a traded name carries its record", "NVDA" in rec, str(list(rec)))
        check("and is labelled traded", rec.get("NVDA", {}).get("status") == "traded")
        check("the bars themselves are untouched", out3["NVDA"] == [{"t": "x", "c": 1.0}])
        check("the record is the same shape the order channel returns",
              "fills" in rec.get("NVDA", {}) and "settled_all_time" in rec.get("NVDA", {}))

        # Silence is the landmine: if a never-traded name produced nothing and a
        # broken lookup also produced nothing, a pipeline regression would be
        # indistinguishable from a fresh symbol — undetectable history-blindness.
        check("a never-traded name CLAIMS first-trade rather than going silent",
              rec.get("TSLA") == {"status": "first-trade"}, str(rec.get("TSLA")))

        empty = own_record.attach_to_bars({"TSLA": []}, ["TSLA"])
        check("every requested symbol is present even with no records at all",
              empty.get("own_record", {}).get("TSLA", {}).get("status") == "first-trade")

        # cap_bars adds `notice`; get_bars collects symbol keys before that, but
        # a stray non-symbol key must not become a lookup either way.
        noticed = own_record.attach_to_bars({"NVDA": [], "notice": "capped"}, ["NVDA"])
        check("a notice key is not looked up as a symbol",
              "notice" not in noticed.get("own_record", {}))

        check("non-dict passed through untouched",
              own_record.attach_to_bars("not a dict", ["NVDA"]) == "not a dict")
        check("empty symbol list is a no-op",
              "own_record" not in own_record.attach_to_bars({"A": []}, []))
    finally:
        cfg.settings, memory_db.get_db = real_settings, real_mem_get

    print("\nattach_to_bars must never break a bars pull:")
    cfg.settings = lambda: (_ for _ in ()).throw(RuntimeError("config gone"))
    try:
        survived = own_record.attach_to_bars({"NVDA": [{"c": 1.0}]}, ["NVDA"])
        check("a broken config leaves the bars intact", survived["NVDA"] == [{"c": 1.0}])
        check("and SAYS it is unavailable rather than implying a clean record",
              survived["own_record"]["NVDA"]["status"] == "unavailable",
              str(survived.get("own_record")))
        check("a broken lookup is never reported as first-trade",
              survived["own_record"]["NVDA"]["status"] != "first-trade")
    finally:
        cfg.settings = real_settings

    mc.close()
    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    print(f"temp dir: {tmp}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
