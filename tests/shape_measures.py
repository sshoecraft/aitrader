#!/usr/bin/env python3
"""aitrader.shape — the measurement primitives, against bars with known answers.

    python3 tests/shape_measures.py

Pure arithmetic, no broker and no database. Every expected value here is one a
human can check by hand, which is the point: these numbers go into a thesis the
agent commits to, so they have to be right rather than plausible.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aitrader import shape as S   # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def close(a, b, tol=1e-9):
    return a is not None and b is not None and abs(a - b) <= tol


def bar(t, o, h, l, c, v=1000):
    return {"t": f"2026-09-0{t}T00:00:00Z" if t < 10 else f"2026-09-{t}T00:00:00Z",
            "o": o, "h": h, "l": l, "c": c, "v": v}


def main():
    print("\npivots — a definition the agent parameterizes, not a selection:")
    # A clean peak at index 3 and a clean trough at index 7.
    highs = [10, 11, 12, 20, 12, 11, 10, 5, 10, 11, 12]
    bars = [bar(i + 1, h - 1, h, h - 2, h - 1) for i, h in enumerate(highs)]
    p = S.pivots(bars, n=2)
    check("finds the single peak", [x["i"] for x in p["highs"]] == [3],
          str([x["i"] for x in p["highs"]]))
    check("finds the single trough", [x["i"] for x in p["lows"]] == [7],
          str([x["i"] for x in p["lows"]]))
    check("reports the price it found", close(p["highs"][0]["price"], 20.0))
    check("carries the timestamp through", p["highs"][0]["t"].startswith("2026-09-04"))
    check("n is the agent's, and is echoed back", p["n"] == 2)

    wider = S.pivots(bars, n=4)
    check("a wider lookback yields fewer or equal pivots",
          len(wider["highs"]) <= len(p["highs"]), f"{len(wider['highs'])} vs {len(p['highs'])}")

    flat = [bar(i + 1, 10, 10, 10, 10) for i in range(9)]
    fp = S.pivots(flat, n=2)
    check("a flat run reports NO pivots rather than every bar",
          fp["highs"] == [] and fp["lows"] == [], str(fp["highs"]))
    check("too few bars is empty, not an error", S.pivots(bars[:2], n=3)["highs"] == [])

    print("\nfit_line — through points the AGENT chose:")
    f = S.fit_line([[0, 100], [1, 110], [2, 120]])
    check("slope is exact", close(f["slope"], 10.0), str(f["slope"]))
    check("intercept is exact", close(f["intercept"], 100.0), str(f["intercept"]))
    check("a perfect fit reports r2 == 1", close(f["r2"], 1.0), str(f["r2"]))
    check("residuals are all zero", max(abs(r) for r in f["residuals"]) < 1e-9)
    check("extends past the fitted points", close(S.line_at(f, 5), 150.0),
          str(S.line_at(f, 5)))

    noisy = S.fit_line([[0, 100], [1, 108], [2, 121]])
    check("an imperfect fit reports r2 < 1", noisy["r2"] < 1.0, str(round(noisy["r2"], 4)))
    check("and surfaces the worst residual", noisy["max_abs_residual"] > 0)

    check("one point is refused, not guessed", "error" in S.fit_line([[0, 1]]))
    check("a vertical set is refused", "error" in S.fit_line([[1, 5], [1, 9]]))
    flatfit = S.fit_line([[0, 5], [1, 5], [2, 5]])
    check("a horizontal set gives r2 None rather than a made-up number",
          flatfit["r2"] is None and close(flatfit["slope"], 0.0), str(flatfit["r2"]))

    print("\natr — Wilder, over the bars given:")
    # Ranges are all exactly 2.0 with no gaps, so ATR must be 2.0 whatever the period.
    steady = [bar(i + 1, 10, 11, 9, 10) for i in range(20)]
    a = S.atr(steady, period=14)
    check("constant 2.0 ranges give atr 2.0", close(a["atr"], 2.0), str(a["atr"]))
    check("atr_pct against the last close", close(a["atr_pct"], 20.0), str(a["atr_pct"]))
    check("too few bars is a stated error, not a number",
          "error" in S.atr(steady[:5], period=14))

    print("\nvolume_z — a fact about the distribution:")
    vols = [bar(1, 10, 11, 9, 10, v=100) for _ in range(20)] + [bar(2, 10, 11, 9, 10, v=300)]
    z = S.volume_z(vols, lookback=20)
    check("flat prior volume gives z None, never an infinity", z["z"] is None, str(z["z"]))
    check("but the ratio is still reported", close(z["ratio"], 3.0), str(z["ratio"]))
    mixed = [bar(1, 10, 11, 9, 10, v=v) for v in (100, 200, 100, 200)] + \
            [bar(2, 10, 11, 9, 10, v=350)]
    z2 = S.volume_z(mixed, lookback=4)
    check("a real spread gives a real z", z2["z"] is not None and z2["z"] > 2, str(z2["z"]))
    check("too few bars is an error", "error" in S.volume_z(mixed, lookback=50))

    print("\nrange_compression — the multi-bar state the survey cannot express:")
    wide = [bar(i + 1, 10, 20, 0, 10) for i in range(5)]
    tight = [bar(i + 6, 10, 12, 8, 10) for i in range(5)]
    rc = S.range_compression(wide + tight, window=5)
    check("prior range 20, recent range 4", close(rc["prior_range"], 20.0) and
          close(rc["recent_range"], 4.0), f"{rc['prior_range']}/{rc['recent_range']}")
    check("ratio 0.2 = it coiled", close(rc["ratio"], 0.2), str(rc["ratio"]))
    rc2 = S.range_compression(tight + wide, window=5)
    check("reversed, ratio 5.0 = it expanded", close(rc2["ratio"], 5.0), str(rc2["ratio"]))
    check("too few bars is an error", "error" in S.range_compression(tight, window=5))

    print("\nno fabrication anywhere:")
    holey = [{"t": "x", "o": 1, "h": None, "l": 1, "c": 1, "v": None},
             {"t": "y", "o": 1, "h": 2, "l": 1, "c": 1, "v": 5}]
    check("a missing field shortens the series, never becomes 0",
          S.series(holey, "h") == [2.0] and S.series(holey, "v") == [5.0],
          str(S.series(holey, "h")))
    check("empty bars are handled", S.pivots([], n=3)["highs"] == [])
    check("nothing here returns a shape name or a score",
          not any(k in dir(S) for k in ("detect", "classify", "score", "rank", "signal")),
          str([k for k in dir(S) if not k.startswith("__")]))

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
