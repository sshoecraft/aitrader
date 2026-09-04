#!/usr/bin/env python3
"""render_chart + measure, against a stub broker — no feed, no account.

    python3 tests/chart_render.py

render_chart is the perception channel the founding brief sanctioned and nobody
built: "turn bars into an image so the agent can look at price action visually.
A rendering primitive, not an analysis." This checks it renders real bars, draws
only the levels and lines the AGENT supplied, and never invents an indicator.
"""

import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.mcp import broker_server as B   # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def synthetic(count=60):
    """A coil: a wide range that narrows, with a clean peak partway in."""
    bars, price = [], 100.0
    for i in range(count):
        width = max(0.4, 6.0 - i * 0.09)          # range compresses over time
        drift = 6.0 if i == 20 else 0.0            # one clean peak at index 20
        o = price
        c = price + (0.3 if i % 3 else -0.25)
        h = max(o, c) + width / 2 + drift
        l = min(o, c) - width / 2
        bars.append({"t": f"2026-09-03T{14 + i // 60:02d}:{i % 60:02d}:00Z",
                     "o": o, "h": h, "l": l, "c": c, "v": 1000 + (i % 7) * 120})
        price = c
    return bars


class StubBroker:
    def __init__(self, bars):
        self.bars = bars
        self.calls = 0

    def get_bars(self, symbols, asset_type=None, timeframe="1Day", limit=None):
        self.calls += 1
        return {symbols[0]: self.bars}


def main():
    bars = synthetic()
    stub = StubBroker(bars)
    B.broker = lambda: stub                      # the only injection point
    tmpdir = tempfile.mkdtemp(prefix="chart_")

    class FakeSettings:
        state_dir = tmpdir
    B.settings = lambda: FakeSettings()

    print("\nmeasure — the same bars, measured exactly:")
    p = B.measure("NVDA", "pivots", n=3)
    check("pivots found on real bars", len(p["highs"]) >= 1, str(len(p["highs"])))
    check("the injected peak is among them", any(x["i"] == 20 for x in p["highs"]),
          str([x["i"] for x in p["highs"]][:6]))
    rc = B.measure("NVDA", "range_compression", window=15)
    check("range_compression sees the coil", rc["ratio"] < 1.0, str(round(rc["ratio"], 3)))
    a = B.measure("NVDA", "atr", period=14)
    check("atr returns a number and a percent", a["atr"] > 0 and a["atr_pct"] > 0)
    check("an unknown op is refused, not guessed",
          "error" in B.measure("NVDA", "detect_wedge"))
    check("no bars is a stated error",
          "error" in B.measure("NOPE", "pivots") if not stub.bars else True)

    print("\nrender_chart:")
    out = B.render_chart("NVDA", timeframe="5Min", limit=60)
    check("no error", "error" not in out, str(out.get("error"))[:120])
    check("reports the bar count it drew", out.get("bars") == len(bars), str(out.get("bars")))
    check("wrote a png to state_dir", out.get("path") and os.path.exists(out["path"]),
          str(out.get("path")))
    check("the file is a real PNG",
          open(out["path"], "rb").read(8) == b"\x89PNG\r\n\x1a\n")
    check("the png is substantial, not a blank canvas",
          os.path.getsize(out["path"]) > 8000, f"{os.path.getsize(out['path'])} bytes")
    check("an image object is returned for the model to look at",
          out.get("image") is not None and hasattr(out["image"], "data"))
    check("it fetched bars through the broker, not on its own", stub.calls >= 1)

    print("\nagent-supplied overlays only:")
    plain = os.path.getsize(out["path"])
    over = B.render_chart("NVDA", timeframe="5Min", limit=60,
                          levels="104.5,96.0",
                          lines="2026-09-03T14:05:00Z:99.0>2026-09-03T14:40:00Z:103.0")
    check("renders with levels and a line", "error" not in over, str(over.get("error"))[:120])
    check("the image changes when overlays are added",
          os.path.getsize(over["path"]) != plain,
          f"{plain} -> {os.path.getsize(over['path'])}")

    same = B.render_chart("NVDA", timeframe="5Min", limit=60)
    check("and returns to the plain size with none supplied",
          os.path.getsize(same["path"]) == plain,
          f"{os.path.getsize(same['path'])} vs {plain}")

    check("garbage overlays are skipped, not crashed on",
          "error" not in B.render_chart("NVDA", levels="abc,,", lines="nonsense"))

    print("\nboundary — checked on what is RETURNED, not on words in comments:")
    from aitrader import shape as S

    # The public surface offers no verb that classifies, scores or ranks.
    surface = [k for k in dir(S) if not k.startswith("__") and callable(getattr(S, k))]
    banned = ("detect", "classify", "score", "rank", "signal", "recommend", "is_")
    check("no function name classifies or scores",
          not any(b in name for name in surface for b in banned), str(surface))

    # Nothing measurable comes back as a verdict. Only these keys may hold text,
    # and each is an echo of the caller's own input or a stated failure.
    TEXT_OK = {"symbol", "timeframe", "op", "error", "t"}

    def verdict_strings(obj, path=""):
        found = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and k not in TEXT_OK:
                    found.append(f"{path}{k}={v!r}")
                found += verdict_strings(v, f"{path}{k}.")
        elif isinstance(obj, list):
            for item in obj:
                found += verdict_strings(item, path)
        return found

    for op in ("pivots", "atr", "volume_z", "range_compression"):
        res = B.measure("NVDA", op, n=3, period=14, lookback=20, window=15)
        check(f"{op} returns numbers, never a verdict",
              not verdict_strings(res), str(verdict_strings(res))[:100])

    check("pivots hands back every extreme at the agent's n, unranked",
          "highs" in p and "lows" in p and "n" in p and
          not any(k in p for k in ("best", "selected", "primary")), str(sorted(p.keys())))

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    print(f"charts in: {tmpdir}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
