#!/usr/bin/env python3
"""thesis.check_open against a stub broker — the whole live-evaluation path
without a feed, a network, or an account.

    python3 tests/thesis_check.py

The check that matters most is the last group: an invalidation that could not be
read must come back as `cannot_evaluate`, NEVER as `intact`, even when the
objective on the same thesis evaluated cleanly. An unchecked stop reported as
"fine" is the failure this whole layer exists to prevent.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aitrader import memory_db as M, thesis as T   # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


class StubBroker:
    """Stands in for the broker router. Returns exactly what it is told to and
    nothing more — a symbol with no price configured returns no price, which is
    how a real feed gap looks."""

    def __init__(self, prices=None, bars=None):
        self.prices = prices or {}
        self.bars = bars or {}
        self.calls = []

    def get_snapshot(self, symbol, asset_type=None):
        self.calls.append(("snapshot", symbol))
        if symbol not in self.prices:
            return {}
        return {"latestTrade": {"p": self.prices[symbol]}}

    def get_bars(self, symbols, asset_type=None, timeframe="1Day", limit=None):
        self.calls.append(("bars", symbols[0], timeframe))
        return {symbols[0]: self.bars.get((symbols[0], timeframe), [])}


def main():
    tmp = tempfile.mkdtemp(prefix="thesis_check_")
    conn = M.get_db(os.path.join(tmp, "memory.db"))
    now = "2026-09-03T16:00:00Z"

    M.thesis_add(conn, now, "NVDA", client_tag="t_nvda", side="buy",
                 setup="continuation",
                 invalidation=T.normalize(182.10, side="buy"),
                 objective=T.normalize(210.0, side="buy", objective=True))
    M.thesis_add(conn, now, "AMD", client_tag="t_amd", side="buy",
                 invalidation=T.normalize(95.0, side="buy"))
    M.thesis_add(conn, now, "SOL/USD", client_tag="t_sol", side="buy",
                 invalidation=T.normalize(120.0, side="buy"))

    print("\nthree open theses, one tape:")
    broker = StubBroker(prices={"NVDA": 188.40, "AMD": 94.10})  # SOL: no price
    out = T.check_open(broker, conn)
    check("all three checked", out["checked"] == 3, str(out["checked"]))
    check("NVDA holding -> intact", any(e["symbol"] == "NVDA" for e in out["intact"]))
    check("AMD broke its level -> invalidated",
          any(e["symbol"] == "AMD" for e in out["invalidated"]))
    check("AMD reports the price that did it",
          out["invalidated"] and out["invalidated"][0]["price"] == 94.10,
          str(out["invalidated"][0].get("price")) if out["invalidated"] else "-")
    check("SOL has no quote -> cannot_evaluate",
          any(e["symbol"] == "SOL/USD" for e in out["cannot_evaluate"]))
    check("SOL is NOT reported intact",
          not any(e["symbol"] == "SOL/USD" for e in out["intact"]))
    check("intact rows still show what would break them",
          out["intact"] and out["intact"][0]["wrong_if"] == "price <= 182.1",
          str(out["intact"][0].get("wrong_if")) if out["intact"] else "-")

    check("the invalidated one is now closed out",
          M.thesis_get(conn, client_tag="t_amd")["status"] == "invalidated")
    check("the unreadable one stays OPEN for the next check",
          M.thesis_get(conn, client_tag="t_sol")["status"] == "open")
    check("and its failed read is recorded",
          M.thesis_get(conn, client_tag="t_sol")["last_eval_state"] == T.CANNOT_EVALUATE)

    print("\nobjective reached:")
    out = T.check_open(StubBroker(prices={"NVDA": 214.0}), conn, symbol="NVDA")
    check("NVDA hit its objective", len(out["objective_met"]) == 1, str(out))
    check("status recorded",
          M.thesis_get(conn, client_tag="t_nvda")["status"] == "objective_met")

    print("\nclose-basis: a still-forming bar is not a close:")
    conn2 = M.get_db(os.path.join(tmp, "m2.db"))
    M.thesis_add(conn2, now, "MSFT", client_tag="t_msft", side="buy",
                 timeframe="5Min",
                 invalidation=T.normalize({"level": 400.0, "basis": "close",
                                           "timeframe": "5Min"}, side="buy"))
    # 15:58 opens a 5-minute bar that has NOT closed at 16:00. Its low print
    # must not settle anything; the 15:50 bar is the last completed one.
    bars = [{"t": "2026-09-03T15:50:00Z", "o": 405, "h": 406, "l": 404, "c": 405.0},
            {"t": "2026-09-03T15:58:00Z", "o": 405, "h": 405, "l": 390, "c": 391.0}]
    out = T.check_open(StubBroker(bars={("MSFT", "5Min"): bars}), conn2, now=now)
    check("the forming bar's 391 close is ignored", len(out["invalidated"]) == 0, str(out))
    check("the last COMPLETED bar (405) leaves it intact", len(out["intact"]) == 1)
    check("thesis still open", M.thesis_get(conn2, client_tag="t_msft")["status"] == "open")

    # Once that bar completes, it settles.
    bars.append({"t": "2026-09-03T15:55:00Z", "o": 405, "h": 405, "l": 390, "c": 392.0})
    bars.sort(key=lambda b: b["t"])
    out = T.check_open(StubBroker(bars={("MSFT", "5Min"): bars}), conn2, now=now)
    check("a completed bar below the level settles it", len(out["invalidated"]) == 1, str(out))

    print("\nan unreadable invalidation must not be rescued by a readable objective:")
    conn3 = M.get_db(os.path.join(tmp, "m3.db"))
    M.thesis_add(conn3, now, "GOOG", client_tag="t_goog", side="buy",
                 timeframe="5Min",
                 # invalidation needs a 5-minute bar the stub will not supply
                 invalidation=T.normalize({"level": 150.0, "basis": "close",
                                           "timeframe": "5Min"}, side="buy"),
                 # objective reads the live price, which IS available
                 objective=T.normalize(999.0, side="buy", objective=True))
    out = T.check_open(StubBroker(prices={"GOOG": 170.0}), conn3)
    check("reported cannot_evaluate", len(out["cannot_evaluate"]) == 1, str(out))
    check("NOT reported intact", len(out["intact"]) == 0)
    check("left open for the next check",
          M.thesis_get(conn3, client_tag="t_goog")["status"] == "open")

    print("\nnothing open is a clean no-op:")
    out = T.check_open(StubBroker(), M.get_db(os.path.join(tmp, "empty.db")))
    check("checked 0, no buckets", out["checked"] == 0 and not out["invalidated"])

    conn.close(); conn2.close(); conn3.close()
    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
