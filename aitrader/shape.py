"""Measuring price geometry the agent points at.

Why this exists. The agent reads structure off a numeric bars table by eye, and
the one geometric thing the loop consumes is a single swing point — so a single
swing point is the only geometry it ever produces. Across 620 journal entries on
two different models, "higher-low" appears 135 times and every named chart
pattern appears **zero** times. Composite shape is not representable anywhere
upstream of a per-name bars pull, so it is never named.

These functions make the measurement exact instead of eyeballed, and make a LINE
expressible where only a point was before.

THE LINE, and it is a tripwire, not a guideline:

    A function here may MEASURE what the agent points at.
    The moment one SELECTS the swing set, RETURNS a shape name, or EMITS a
    score, it has become the screener this project exists to reject.

So `pivots` returns every local extreme at a lookback the AGENT chooses — a
definition, the same kind of fact as "top % gainer" — and does not pick which
ones matter. `fit_line` fits points the AGENT passed in. Nothing here decides
that three highs are a triangle, and nothing ranks one name against another.

Pure stdlib on purpose: no pandas, no numpy. These run inside the broker MCP,
which must import fast, and inside the sandbox, which may have neither.

Bars are dicts as the broker returns them: {"t","o","h","l","c","v"}.
"""

import math

__version__ = "0.1.0"


def series(bars, field):
    """One field out of a bar list, skipping bars that lack it. Never fabricates
    a value — a missing field shortens the series rather than becoming zero."""
    out = []
    for bar in bars or []:
        value = bar.get(field)
        if value is None:
            continue
        try:
            out.append(float(value))
        except (TypeError, ValueError):
            continue
    return out


def pivots(bars, n=3):
    """Every bar whose high is the highest, or low the lowest, of the `n` bars
    either side of it.

    A DEFINITION, parameterized by the agent: `n` is the only thing that decides
    what counts, and the agent picks it. This does not choose which pivots
    matter, does not connect them, and does not name what they form.

    Returns {"highs": [...], "lows": [...]}, each entry
    {"i", "t", "price"} in time order.
    """
    bars = bars or []
    n = max(1, int(n))
    highs, lows = [], []
    for i in range(n, len(bars) - n):
        window = bars[i - n:i + n + 1]
        hi = [b.get("h") for b in window]
        lo = [b.get("l") for b in window]
        if any(v is None for v in hi) or any(v is None for v in lo):
            continue
        centre_h, centre_l = bars[i].get("h"), bars[i].get("l")
        # >= / <= on the neighbours would make a flat run report every bar; the
        # strict test on both sides keeps one pivot per turning point.
        if centre_h == max(hi) and hi.count(centre_h) == 1:
            highs.append({"i": i, "t": bars[i].get("t"), "price": float(centre_h)})
        if centre_l == min(lo) and lo.count(centre_l) == 1:
            lows.append({"i": i, "t": bars[i].get("t"), "price": float(centre_l)})
    return {"highs": highs, "lows": lows, "n": n, "bars": len(bars)}


def fit_line(points):
    """Least-squares fit through points the AGENT chose.

    `points` is [[x, y], ...] — x may be an index or an epoch; the caller decides
    what it means. Returns slope, intercept, r2 and the per-point residuals, so
    the agent can see how well its own line actually holds rather than being
    told that it does.

    r2 is None for a horizontal set of ys, because the coefficient is undefined
    there rather than 0 or 1 — reporting a number would be inventing one.
    """
    pts = [(float(x), float(y)) for x, y in (points or [])]
    k = len(pts)
    if k < 2:
        return {"error": "need at least 2 points", "n": k}
    mx = sum(p[0] for p in pts) / k
    my = sum(p[1] for p in pts) / k
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    if sxx == 0:
        return {"error": "all points share an x; slope undefined", "n": k}
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
    slope = sxy / sxx
    intercept = my - slope * mx
    residuals = [round(y - (slope * x + intercept), 10) for x, y in pts]
    syy = sum((p[1] - my) ** 2 for p in pts)
    r2 = None if syy == 0 else 1.0 - sum(r * r for r in residuals) / syy
    return {"n": k, "slope": slope, "intercept": intercept, "r2": r2,
            "residuals": residuals,
            "max_abs_residual": max((abs(r) for r in residuals), default=0.0)}


def line_at(fit, x):
    """The fitted line's value at x. Extends past the fitted range, because a
    trendline's whole purpose is where it goes next."""
    if "slope" not in fit:
        return None
    return fit["slope"] * float(x) + fit["intercept"]


def true_range(bars):
    out = []
    for i, bar in enumerate(bars or []):
        h, l = bar.get("h"), bar.get("l")
        if h is None or l is None:
            continue
        prev_close = bars[i - 1].get("c") if i > 0 else None
        spans = [float(h) - float(l)]
        if prev_close is not None:
            spans.append(abs(float(h) - float(prev_close)))
            spans.append(abs(float(l) - float(prev_close)))
        out.append(max(spans))
    return out


def atr(bars, period=14):
    """Wilder's average true range. Arithmetic over the bars given; it says
    nothing about whether the value is large or small."""
    tr = true_range(bars)
    period = max(1, int(period))
    if len(tr) < period:
        return {"error": f"need {period} bars, have {len(tr)}", "bars": len(tr)}
    value = sum(tr[:period]) / period
    for span in tr[period:]:
        value = (value * (period - 1) + span) / period
    closes = series(bars, "c")
    last = closes[-1] if closes else None
    return {"atr": value, "period": period, "bars": len(tr),
            "atr_pct": (value / last * 100.0) if last else None}


def volume_z(bars, lookback=20):
    """The latest bar's volume in standard deviations of the prior `lookback`.

    A fact about the distribution, not a judgement about whether it is
    meaningful. Returns None for z when the prior volume is perfectly flat —
    dividing by a zero deviation would manufacture an infinity.
    """
    vols = series(bars, "v")
    lookback = max(2, int(lookback))
    if len(vols) < lookback + 1:
        return {"error": f"need {lookback + 1} bars, have {len(vols)}", "bars": len(vols)}
    window, latest = vols[-lookback - 1:-1], vols[-1]
    mean = sum(window) / len(window)
    var = sum((v - mean) ** 2 for v in window) / len(window)
    sd = math.sqrt(var)
    return {"latest": latest, "mean": mean, "sd": sd, "lookback": lookback,
            "z": None if sd == 0 else (latest - mean) / sd,
            "ratio": None if mean == 0 else latest / mean}


def range_compression(bars, window=10):
    """How the most recent `window` bars' range compares with the `window`
    before it.

    This is the multi-bar state the survey layer cannot express at all — every
    survey column is a single-session scalar, so a coil is invisible upstream of
    a per-name bars pull. Reported as a ratio: below 1 the range has narrowed,
    above 1 it has widened. It does NOT say that a coil is bullish, that a
    breakout follows, or that the name is worth trading.
    """
    window = max(2, int(window))
    bars = bars or []
    if len(bars) < window * 2:
        return {"error": f"need {window * 2} bars, have {len(bars)}", "bars": len(bars)}

    def span(chunk):
        his = series(chunk, "h")
        los = series(chunk, "l")
        if not his or not los:
            return None
        return max(his) - min(los)

    recent = span(bars[-window:])
    prior = span(bars[-window * 2:-window])
    if recent is None or prior is None:
        return {"error": "bars lack high/low", "bars": len(bars)}
    closes = series(bars, "c")
    last = closes[-1] if closes else None
    return {"window": window, "recent_range": recent, "prior_range": prior,
            "ratio": None if prior == 0 else recent / prior,
            "recent_range_pct": (recent / last * 100.0) if last else None}


OPS = {"pivots": pivots, "fit_line": None, "atr": atr, "volume_z": volume_z,
       "range_compression": range_compression}
