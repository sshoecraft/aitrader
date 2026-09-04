#!/usr/bin/env python3
"""Truth table for aitrader.thesis — the evaluator that decides whether the
agent's own written invalidation has become true.

Pure logic, no database, no broker, no network.

    python3 tests/thesis_eval.py

The two checks that matter most, because getting either wrong fabricates or
hides an invalidation:
  * a missing world key is CANNOT_EVALUATE, never a default that satisfies
  * "could not tell" never composes into "your thesis is fine"
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aitrader import thesis as T   # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def state(cond, world):
    return T.evaluate(cond, world).state


def counter(key, op, target):
    return {"kind": "counter", "params": {"key": key, "op": op, "target": target}}


def main():
    print("\noperators:")
    w = {"price": 100.0}
    for op, target, want in ((">=", 100, T.MET), (">", 100, T.UNMET),
                             ("<=", 100, T.MET), ("<", 100, T.UNMET),
                             ("==", 100, T.MET), ("!=", 100, T.UNMET)):
        check(f"100 {op} {target}", state(counter("price", op, target), w) == want)
    check("unknown operator is cannot_evaluate",
          state(counter("price", "~=", 1), w) == T.CANNOT_EVALUATE)

    print("\na missing input NEVER satisfies (the fabrication guard):")
    check("absent key -> cannot_evaluate",
          state(counter("price", "<=", 47.80), {}) == T.CANNOT_EVALUATE)
    check("absent key does NOT read as invalidated",
          state(counter("price", "<=", 47.80), {}) != T.MET)
    check("explicit None is treated as absent",
          state(counter("price", "<=", 47.80), {"price": None}) == T.CANNOT_EVALUATE)
    check("empty world on a flag -> cannot_evaluate",
          state({"kind": "flag", "params": {"key": "session_open"}}, {}) == T.CANNOT_EVALUATE)
    check("a string price is a broken read, not an intact thesis",
          state(counter("price", "<=", 47.80), {"price": "47.10"}) == T.CANNOT_EVALUATE)
    check("no key named -> cannot_evaluate",
          state({"kind": "counter", "params": {"op": "<=", "target": 1}}, w) == T.CANNOT_EVALUATE)

    print("\ndotted paths and flags:")
    world = {"bar": {"5Min": {"close": 47.10, "t": "2026-09-01T00:00:00Z"}},
             "session_open": True, "price": 47.55}
    check("nested path resolves",
          state(counter("bar.5Min.close", "<=", 47.80), world) == T.MET)
    check("partial path -> cannot_evaluate",
          state(counter("bar.15Min.close", "<=", 1), world) == T.CANNOT_EVALUATE)
    check("flag true", state({"kind": "flag", "params": {"key": "session_open"}}, world) == T.MET)
    check("flag equals false",
          state({"kind": "flag", "params": {"key": "session_open", "equals": False}},
                world) == T.UNMET)

    print("\nline: interpolation, and extension past the second point:")
    t0, t1, t2 = ("2026-09-01T00:00:00Z", "2026-09-01T01:00:00Z", "2026-09-01T02:00:00Z")
    check("midpoint interpolates", T.line_level([t0, 100.0], [t1, 130.0],
                                                "2026-09-01T00:30:00Z") == 115.0)
    check("extends beyond the drawn segment",
          T.line_level([t0, 100.0], [t1, 130.0], t2) == 160.0,
          str(T.line_level([t0, 100.0], [t1, 130.0], t2)))
    check("epoch seconds accepted too", T.line_level([0, 10.0], [100, 20.0], 50) == 15.0)

    rising = {"kind": "line",
              "params": {"from": [t0, 100.0], "to": [t1, 130.0],
                         "key": "bar.5Min.close", "at_key": "bar.5Min.t", "op": "<="}}
    below = {"bar": {"5Min": {"close": 155.0, "t": t2}}}   # line is at 160 -> close below
    above = {"bar": {"5Min": {"close": 165.0, "t": t2}}}
    check("close under a rising line breaks it", state(rising, below) == T.MET)
    check("close above it does not", state(rising, above) == T.UNMET)
    check("missing bar -> cannot_evaluate", state(rising, {}) == T.CANNOT_EVALUATE)
    check("missing timestamp -> cannot_evaluate",
          state(rising, {"bar": {"5Min": {"close": 155.0}}}) == T.CANNOT_EVALUATE)
    vertical = {"kind": "line", "params": {"from": [t0, 1.0], "to": [t0, 2.0],
                                           "key": "price", "at_key": "now", "op": "<="}}
    check("undefined slope -> cannot_evaluate, not a crash",
          state(vertical, {"price": 1.0, "now": t1}) == T.CANNOT_EVALUATE)
    res = T.evaluate(rising, below)
    check("line level is reported as evidence", res.evidence.get("line_level") == 160.0,
          str(res.evidence.get("line_level")))

    print("\nthree-valued composition (unknown must not become 'fine'):")
    met, unmet = counter("a", ">=", 1), counter("a", "<", 1)
    unknown = counter("nope", ">=", 1)
    W = {"a": 1}

    def comp(kind, kids):
        return {"kind": kind, "params": {"conditions": kids}}

    check("all(met, met) -> met", state(comp("all", [met, met]), W) == T.MET)
    check("all(met, unmet) -> unmet", state(comp("all", [met, unmet]), W) == T.UNMET)
    check("all(met, unknown) -> cannot_evaluate",
          state(comp("all", [met, unknown]), W) == T.CANNOT_EVALUATE)
    check("all(unmet, unknown) -> unmet (already decided)",
          state(comp("all", [unmet, unknown]), W) == T.UNMET)
    check("any(unmet, unmet) -> unmet", state(comp("any", [unmet, unmet]), W) == T.UNMET)
    check("any(met, unknown) -> met (already decided)",
          state(comp("any", [met, unknown]), W) == T.MET)
    check("any(unmet, unknown) -> cannot_evaluate",
          state(comp("any", [unmet, unknown]), W) == T.CANNOT_EVALUATE)
    check("empty composition -> cannot_evaluate",
          state(comp("all", []), W) == T.CANNOT_EVALUATE)

    print("\nmanual and unknown kinds:")
    check("manual never self-satisfies", state({"kind": "manual"}, W) == T.UNMET)
    check("unknown kind -> cannot_evaluate", state({"kind": "wedge"}, W) == T.CANNOT_EVALUATE)
    check("non-dict -> cannot_evaluate", state("182.10", W) == T.CANNOT_EVALUATE)

    print("\nnormalize(): direction comes from the order side:")
    buy = T.normalize(182.10, side="buy")
    sell = T.normalize(182.10, side="sell")
    check("a long's invalidation sits below", buy["params"]["op"] == "<=",
          buy["params"]["op"])
    check("a short's invalidation sits above", sell["params"]["op"] == ">=",
          sell["params"]["op"])
    check("plain number targets the live price", buy["params"]["key"] == "price")
    obj = T.normalize(210.0, side="buy", objective=True)
    check("a long's objective sits above", obj["params"]["op"] == ">=", obj["params"]["op"])
    objs = T.normalize(210.0, side="sell", objective=True)
    check("a short's objective sits below", objs["params"]["op"] == "<=", objs["params"]["op"])

    print("\nnormalize(): basis and passthrough:")
    close = T.normalize({"level": 47.80, "basis": "close", "timeframe": "5Min"}, side="buy")
    check("close basis reads a completed bar",
          close["params"]["key"] == "bar.5Min.close", close["params"]["key"])
    try:
        T.normalize({"level": 1.0, "basis": "close"}, side="buy")
        check("close basis without a timeframe is refused", False)
    except ValueError:
        check("close basis without a timeframe is refused", True)
    line = T.normalize({"line": {"from": [t0, 100.0], "to": [t1, 130.0]},
                        "basis": "close", "timeframe": "15Min"}, side="buy")
    check("line normalizes to a line condition", line["kind"] == "line")
    check("line uses the bar close key", line["params"]["key"] == "bar.15Min.close")
    raw = {"kind": "any", "params": {"conditions": [met]}}
    check("a full condition passes through untouched", T.normalize(raw, side="buy") is raw)
    check("None in, None out", T.normalize(None, side="buy") is None)

    print("\ndescribe():")
    check("counter reads back", T.describe(buy) == "price <= 182.1", T.describe(buy))
    check("composition joins with AND",
          " AND " in T.describe(comp("all", [met, met])), T.describe(comp("all", [met, met])))

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
