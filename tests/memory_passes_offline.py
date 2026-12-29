#!/usr/bin/env python3
"""The record of what the trader turned down, broker-free and store-free.

    python3 tests/memory_passes_offline.py

The words are checked whole, since they are what the trader decides on.
"""

import sys

from aitrader.memory import passes

FAILED = 0
NO_NEWS = {"news": "no news", "gap": "100% or more"}
MEASURE = "7% stop and trail, out by the close"


def check(label, ok, detail=""):
    global FAILED
    FAILED += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"\n      {detail}" if not ok else ""))


def made(n, symbol="AAAA", pays=-7.0, **more):
    return {"id": f"{symbol}-{n}", "symbol": symbol, "at": f"2026-12-18T16:{n:02d}:00+00:00", "price": 1.39,
            "features": NO_NEWS, "words": "passing: no news", "verdict": "A good pass.", "would_pay_pct": pays,
            "rose_pct": 4.0, **more}


def main():
    check("nothing kept says nothing", passes.like_text([], "BGLC", NO_NEWS, "no news", MEASURE) == "")
    check("no features asked says nothing of others",
          passes.like_text([made(1)], "BGLC", {}, "", MEASURE) == "")
    rows = [made(1), made(2, pays=12.0), made(3, thin=True, pays=30.0),
            made(4, "BBBB", pays=None, bought={"pnl": 40.1}, words="", verdict=None),
            made(5, "CCCC", features={"news": "news", "gap": "100% or more"})]
    text = passes.like_text(rows, "BGLC", NO_NEWS, "no news, up 100% or more on the day", MEASURE)
    want = ("Your record with stocks like this (no news, up 100% or more on the day): you passed on 3 since 2026-12-18; bought then, "
            "1 of 2 would have paid, on average +2.5% (7% stop and trail, out by the close); 1 was too thin to buy. "
            "You bought 1 since 2026-12-18: 1 won, net +$40.10 (only 3: too few to be a finding).")
    check("the count, a thin one apart and another kind left out", text.split("\n")[0] == want, text)
    check("the last pass like it, never a buy", "The last one you passed on: AAAA, 2026-12-18 16:03 UTC" in text, text)
    check("whose words are whose", "You wrote: \"passing: no news\"" in text and "not your words): A good pass." in text,
          text)
    # AIIO, 2026-12-23: the audit's buys begin on its first day, the record's before it.
    band = {"gap": "100% or more"}
    trades = [{"id": f"T-{n}", "opened": f"2026-12-{day}T15:00:00Z", "pnl": pnl, "features": have}
              for n, (day, pnl, have) in enumerate(((16, 500.0, band), (17, 81.81, band), (18, -80.0, band),
                                                    (17, 900.0, {"gap": "10-25%"}), (18, 7.0, {})))]
    text = passes.like_text(rows, "BGLC", band, "up 100% or more", MEASURE, trades)
    check("the buys are the trades its record counts, and say since when",
          "you passed on 4 since 2026-12-18;" in text and "You bought 3 since 2026-12-16: 2 won, net +$501.81" in text, text)
    text = passes.like_text(rows, "BGLC", NO_NEWS, "no news", MEASURE, trades)
    check("trades that do not carry what is asked leave the audit's own buys",
          "You bought 1 since 2026-12-18: 1 won, net +$40.10" in text, text)
    text = passes.like_text([], "BGLC", band, "up 100% or more", MEASURE, trades)
    check("buys alone are told too", "you passed on 0. You bought 3 since 2026-12-16" in text, text)
    same = passes.like_text(rows, "CCCC", NO_NEWS, "no news", MEASURE)
    check("its own stock's pass comes first", "The last time you passed on CCCC" in same, same)
    many = [made(n, pays=1.0) for n in range(1, 11)]
    check("ten tested are no longer few", "too few" not in passes.like_text(many, "X", NO_NEWS, "no news", MEASURE))
    check("an entry's hold lists the newest passes on the stock",
          passes.stock_text(many, "AAAA").startswith("Times you passed on AAAA before: 10; the newest 3:\n- AAAA, "
                                                     "2026-12-18 16:10"), passes.stock_text(many, "AAAA"))
    check("a stock never passed on has none", passes.stock_text(many, "ZZZZ") == "")
    for label, bad in (("no id", {**made(1), "id": ""}), ("no time", {**made(1), "at": "noon"}),
                       ("no features", {**made(1), "features": None}), ("no object", "x")):
        check(f"refused: {label}", bool(passes.wrong_with(bad)))
    check("a whole one is kept", passes.wrong_with(made(1)) == "")
    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
