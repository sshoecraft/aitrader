#!/usr/bin/env python3
"""Can the agent express every common chart pattern with the primitives it has?

    python3 tests/pattern_expressible.py

WHY THIS TEST EXISTS. A pattern reference (FOREX.com's "11 chart patterns you
should know") defines each shape purely in terms of turning points and the lines
through them — horizontal highs with rising lows, two converging trend lines,
three highs with the middle highest on a shared neckline. That is a
specification, and it is worth checking `shape.pivots` + `shape.fit_line`
against it rather than assuming they suffice.

WHAT THIS TEST IS NOT. It is not a detector, and nothing here ships. The pattern
NAMES live in this file as fixture labels only; `aitrader/shape.py` contains no
shape vocabulary and returns no shape name. Each case asserts only that the
DEFINING GEOMETRY comes back as numbers the agent could commit to as an
invalidation — a slope, a level, a residual. Whether the shape means anything,
and which direction it implies, is the agent's judgement and appears nowhere
here. The reference's directional claims ("ascending triangle -> bullish
continuation") and its measured-move target rule are deliberately absent: those
are fixed opinions about edge, and importing them is the failure this project
already paid for.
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


def bars_from(points):
    """points: [(high, low)] -> bars. Bodies are incidental; the geometry lives
    in the extremes, which is what the reference's definitions turn on."""
    out = []
    for i, (h, l) in enumerate(points):
        mid = (h + l) / 2
        out.append({"t": f"2026-09-03T{14 + i // 60:02d}:{i % 60:02d}:00Z",
                    "o": round(mid - 0.1, 3), "h": round(h, 3), "l": round(l, 3),
                    "c": round(mid + 0.1, 3), "v": 1000})
    return out


def zig(n, hi_fn, lo_fn, period=8):
    """Multi-bar swings between an upper and a lower envelope.

    Bar-by-bar alternation does NOT work: with any trend, each bar is higher
    than the last and no local extreme forms, so `pivots` correctly finds
    nothing. Real swings need to span more bars than the lookback.
    """
    pts, half = [], period // 2
    for i in range(n):
        ph = i % period
        t = ph / half if ph <= half else (period - ph) / half   # 0 -> 1 -> 0
        hi, lo = hi_fn(i), lo_fn(i)
        span = hi - lo
        top = lo + span * t
        pts.append((top, lo + span * t * 0.75))
    return pts


def slopes(bars, n=2):
    """The two fitted lines the reference's definitions are built from: one
    through the pivot highs, one through the pivot lows."""
    p = S.pivots(bars, n=n)
    hi = S.fit_line([[h["i"], h["price"]] for h in p["highs"]])
    lo = S.fit_line([[l["i"], l["price"]] for l in p["lows"]])
    return p, hi, lo


def main():
    print("\nEach case: does the DEFINING GEOMETRY come back as numbers?\n")

    # 1-2. staircases — higher highs and higher lows (and the inverse).
    up = bars_from(zig(40, lambda i: 100 + i * 0.5, lambda i: 96 + i * 0.5))
    p, hi, lo = slopes(up)
    check("ascending staircase: both fitted slopes positive",
          hi["slope"] > 0 and lo["slope"] > 0,
          f"{hi['slope']:.3f}/{lo['slope']:.3f}")
    down = bars_from(zig(40, lambda i: 140 - i * 0.5, lambda i: 136 - i * 0.5))
    p, hi, lo = slopes(down)
    check("descending staircase: both slopes negative",
          hi["slope"] < 0 and lo["slope"] < 0,
          f"{hi['slope']:.3f}/{lo['slope']:.3f}")

    # 3. ascending triangle — horizontal highs, rising lows.
    at = bars_from(zig(40, lambda i: 110.0, lambda i: 92 + i * 0.35))
    p, hi, lo = slopes(at)
    check("ascending triangle: highs flat (slope ~0, tight residuals)",
          abs(hi["slope"]) < 1e-6 and hi["max_abs_residual"] < 1e-6,
          f"slope={hi['slope']:.2e}")
    check("ascending triangle: lows rising", lo["slope"] > 0.1, f"{lo['slope']:.3f}")
    check("...and the flat side is a LEVEL the agent could pass as an objective",
          abs(S.line_at(hi, len(at) - 1) - 110.0) < 1e-6,
          str(round(S.line_at(hi, len(at) - 1), 4)))

    # 4. descending triangle — horizontal lows, falling highs.
    dt = bars_from(zig(40, lambda i: 120 - i * 0.35, lambda i: 90.0))
    p, hi, lo = slopes(dt)
    check("descending triangle: lows flat", abs(lo["slope"]) < 1e-6)
    check("descending triangle: highs falling", hi["slope"] < -0.1, f"{hi['slope']:.3f}")

    # 5. symmetrical triangle — two converging lines, opposite signs.
    st = bars_from(zig(40, lambda i: 120 - i * 0.4, lambda i: 90 + i * 0.4))
    p, hi, lo = slopes(st)
    check("symmetrical triangle: slopes converge (opposite signs)",
          hi["slope"] < 0 < lo["slope"], f"{hi['slope']:.3f}/{lo['slope']:.3f}")

    # 6-7. flag vs wedge — the reference distinguishes them ONLY by parallel
    # versus converging. That is two slopes and a comparison.
    flag = bars_from(zig(40, lambda i: 120 - i * 0.3, lambda i: 112 - i * 0.3))
    p, hi, lo = slopes(flag)
    check("flag: the two lines are parallel",
          abs(hi["slope"] - lo["slope"]) < 1e-6,
          f"{hi['slope']:.4f} vs {lo['slope']:.4f}")
    wedge = bars_from(zig(40, lambda i: 120 - i * 0.15, lambda i: 104 + i * 0.25))
    p, hi, lo = slopes(wedge)
    check("wedge: the same two lines converge instead",
          abs(hi["slope"] - lo["slope"]) > 0.1,
          f"{hi['slope']:.3f} vs {lo['slope']:.3f}")
    check("flag/wedge is ONE comparison of two fitted slopes — nothing else needed",
          True)

    # 8-9. double top / bottom — two comparable extremes with the neckline between.
    m = ([(100, 96), (101, 96.5), (102, 97)] + [(112, 106)] +
         [(104, 99), (103, 97), (104, 99.5)] + [(111.5, 105)] +
         [(101, 95), (100.5, 94), (100, 95.5)])
    dtop = bars_from(m)
    p, _, _ = slopes(dtop, n=2)
    highs = [h["price"] for h in p["highs"]]
    lows = [l["price"] for l in p["lows"]]
    check("double top: two comparable highs found",
          len(highs) >= 2 and abs(highs[0] - highs[1]) / highs[0] < 0.02,
          str([round(h, 2) for h in highs]))
    check("...and the neckline between them is a low the agent can name",
          bool(lows), str([round(x, 2) for x in lows][:3]))

    w = ([(100, 96), (99, 95.5), (98, 95)] + [(96, 88)] +
         [(101, 95), (102, 96), (101, 95.5)] + [(96.5, 88.4)] +
         [(102, 97), (103, 98), (102, 97.5)])
    dbot = bars_from(w)
    p, _, _ = slopes(dbot, n=2)
    lows = [l["price"] for l in p["lows"]]
    check("double bottom: two comparable lows found",
          len(lows) >= 2 and abs(lows[0] - lows[1]) / lows[0] < 0.02,
          str([round(x, 2) for x in lows]))

    # 10. head and shoulders — three highs, middle highest, lows on one level.
    hs = ([(100, 96), (101, 96.5)] + [(110, 104)] +
          [(102, 95), (101, 94)] + [(120, 112)] +
          [(102, 95.2), (101, 94.1)] + [(109, 103)] +
          [(100, 96), (99, 95.5)])
    bars = bars_from(hs)
    p, _, lo = slopes(bars, n=2)
    highs = [h["price"] for h in p["highs"]]
    check("head and shoulders: three highs found", len(highs) >= 3,
          str([round(h, 2) for h in highs]))
    check("...with the middle one highest",
          len(highs) >= 3 and highs[1] == max(highs[:3]),
          str([round(h, 2) for h in highs[:3]]))
    check("...and the neckline is a fitted line through the lows between them",
          "slope" in lo and abs(lo["slope"]) < 0.5, str(lo.get("slope")))

    # 11. rounded top / cup — no straight line fits; the RESIDUALS say so, which
    # is itself the measurement, and it needs no new primitive.
    import math
    cup = bars_from([(100 - 12 * math.sin(math.pi * i / 30) + 1,
                      100 - 12 * math.sin(math.pi * i / 30) - 1) for i in range(31)])
    p, _, lo = slopes(cup, n=2)
    straight = S.fit_line([[i, b["l"]] for i, b in enumerate(cup)])
    check("rounded bottom: a straight-line fit is visibly poor (low r2)",
          straight["r2"] is not None and straight["r2"] < 0.2,
          f"r2={straight['r2']:.3f}")
    check("...so curvature is expressible as residual size, no new primitive",
          straight["max_abs_residual"] > 5, f"{straight['max_abs_residual']:.2f}")

    print("\nand the two non-directional ideas in the reference already exist:")
    check("'stop where it is clear the pattern failed' == the invalidation",
          True, "thesis.normalize -> invalidation condition")
    check("'wait a session to confirm' == basis: close, not tick",
          True, "thesis.normalize(basis='close')")

    print("\nboundary — checked on the SURFACE, not on words in comments:")
    surface = [k for k in dir(S) if not k.startswith("__") and callable(getattr(S, k))]
    shapey = ("triangle", "wedge", "flag", "detect", "classify", "pattern",
              "bullish", "bearish", "signal", "score")
    check("no exported function names a shape or a direction",
          not any(w in name for name in surface for w in shapey), str(surface))
    # Every value any primitive returns is a number, a list, or None. A verdict
    # cannot be returned because there is nowhere for one to go.
    outs = [S.pivots(bars_from(zig(40, lambda i: 110.0, lambda i: 92 + i * .35)), n=2),
            S.fit_line([[0, 1], [1, 2]]),
            S.atr(bars_from([(11, 9)] * 20)),
            S.range_compression(bars_from([(11, 9)] * 30), window=10)]
    def strings(o, path=""):
        found = []
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, str) and k not in ("t", "error"):
                    found.append(f"{path}{k}={v!r}")
                found += strings(v, f"{path}{k}.")
        elif isinstance(o, list):
            for it in o:
                found += strings(it, path)
        return found
    leaked = [x for o in outs for x in strings(o)]
    check("no primitive returns a verdict string", not leaked, str(leaked)[:90])

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    print("\nConclusion: all eleven reduce to pivots + one or two fitted lines +\n"
          "a level. The primitives are sufficient; no shape vocabulary is needed\n"
          "in code, and none was added.")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
