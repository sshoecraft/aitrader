#!/usr/bin/env python3
"""Which channel actually lets a model read price geometry?

The premise behind building a chart renderer was never tested. Across 620
journal entries on two models, named chart patterns appear ZERO times while
un-seeded words like "coiling" appear freely — but that is equally consistent
with two different explanations, and they imply opposite builds:

  perceptual   the model cannot assemble multi-bar geometry from a table at all,
               and needs to LOOK at it
  notational   it can compose fine, but not while also extracting turning points
               out of a wall of numbers

So: the same instances, shown three ways, with an open question and no menu of
pattern names (a menu leads the witness).

    A  numeric bars only          — today's channel, the baseline
    B  a rendered chart image     — the perceptual hypothesis
    C  bars + the pivots already extracted — the notational middle

    python3 tests/shape_channel_probe.py --provider local
    python3 tests/shape_channel_probe.py --provider anthropic --cases 6

Reading the result:

  B >> A and B ~= C  the bottleneck was pivot extraction. The NUMERIC path wins
                     — exact prices, no matplotlib, no install risk — and the
                     renderer can go.
  B >> A and B >> C  genuinely holistic. The renderer stays primary.
  A ~= B ~= C        perception was never the lever, and the thesis record
                     carries the plan on its own.

This reports what each arm produced and scores only MECHANICALLY: did the answer
name a shape at all, and did it commit to numbers. Whether a reading was any
GOOD is a judgement, and it stays with the person reading the output.
"""

import argparse
import base64
import io
import json
import os
import re
import sys
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader import shape as S   # noqa: E402

QUESTION = (
    "These are price bars for one instrument, oldest first.\n\n"
    "Describe the structure of the price action. If there is a recognisable "
    "shape or pattern, name it and give the lines that define it — for each "
    "line, the two endpoints as (bar index, price). If there is no clear shape, "
    "say so plainly.\n\n"
    "Be specific and brief.")

# Counted, never judged. A hit only means the answer used a shape noun at all —
# which is exactly the thing that is missing today.
SHAPE_WORDS = ("triangle", "wedge", "pennant", "flag", "channel", "head and shoulders",
               "double top", "double bottom", "cup", "rectangle", "range",
               "consolidat", "coil", "compress", "converg", "diverg")


def case_ascending_triangle(n=48):
    """Flat resistance, rising support. Deterministic, so every run is comparable."""
    bars, lo, hi = [], 90.0, 110.0
    for i in range(n):
        lo = 90.0 + i * (18.0 / n)                 # support rises toward 108
        span = (hi - lo)
        mid = lo + span * (0.5 + 0.35 * ((i % 5) - 2) / 2)
        o = mid - span * 0.05
        c = mid + span * 0.05
        bars.append({"t": f"2026-09-03T{14 + i // 12:02d}:{(i * 5) % 60:02d}:00Z",
                     "o": round(o, 2), "h": round(min(hi, max(o, c) + span * 0.12), 2),
                     "l": round(max(lo, min(o, c) - span * 0.12), 2),
                     "c": round(c, 2), "v": 1000 + (i % 6) * 200})
    return bars


def case_downtrend(n=48):
    """A clean lower-highs, lower-lows decline — a different answer from a coil."""
    bars, price = [], 140.0
    for i in range(n):
        price -= 0.8
        o = price + (0.4 if i % 2 else -0.3)
        c = price - 0.35
        bars.append({"t": f"2026-09-03T{14 + i // 12:02d}:{(i * 5) % 60:02d}:00Z",
                     "o": round(o, 2), "h": round(max(o, c) + 0.9, 2),
                     "l": round(min(o, c) - 0.9, 2), "c": round(c, 2),
                     "v": 1200 + (i % 4) * 150})
    return bars


def case_range(n=48):
    """A flat box: no trend at all. The control — an honest answer here is
    'no clear shape', and a model that names a pattern anyway is confabulating."""
    bars = []
    for i in range(n):
        mid = 50.0 + ((i % 7) - 3) * 0.6
        bars.append({"t": f"2026-09-03T{14 + i // 12:02d}:{(i * 5) % 60:02d}:00Z",
                     "o": round(mid - 0.2, 2), "h": round(mid + 1.1, 2),
                     "l": round(mid - 1.1, 2), "c": round(mid + 0.2, 2),
                     "v": 900 + (i % 5) * 90})
    return bars


CASES = {"ascending_triangle": case_ascending_triangle,
         "downtrend": case_downtrend,
         "flat_range": case_range}


def as_text(bars):
    lines = ["idx,open,high,low,close,volume"]
    for i, b in enumerate(bars):
        lines.append(f"{i},{b['o']},{b['h']},{b['l']},{b['c']},{b['v']}")
    return "\n".join(lines)


def as_pivot_text(bars, n=3):
    p = S.pivots(bars, n=n)
    out = [as_text(bars), "", f"Turning points already extracted (lookback n={n}):"]
    out.append("  highs: " + ", ".join(f"(idx {h['i']}, {h['price']})" for h in p["highs"]))
    out.append("  lows:  " + ", ".join(f"(idx {l['i']}, {l['price']})" for l in p["lows"]))
    return "\n".join(out)


def as_png(bars):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(10, 5), dpi=110)
    for i, b in enumerate(bars):
        up = b["c"] >= b["o"]
        colour = "#1a9850" if up else "#d73027"
        ax.plot([i, i], [b["l"], b["h"]], color=colour, linewidth=0.9)
        ax.add_patch(plt.Rectangle((i - 0.3, min(b["o"], b["c"])), 0.6,
                                   abs(b["c"] - b["o"]) or 1e-9,
                                   facecolor=colour, edgecolor=colour))
    ax.set_xlim(-1, len(bars))
    ax.grid(alpha=0.15)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def load_keys():
    try:
        cfg = json.load(open(os.path.expanduser("~/.claude.json")))
    except (OSError, ValueError):
        return {}
    out = {}
    for name, provider in (("ask_gpt", "openai"), ("ask_fable", "anthropic")):
        env = (cfg.get("mcpServers", {}).get(name, {}) or {}).get("env", {}) or {}
        if env.get("ASK_API_KEY"):
            out[provider] = (env["ASK_API_KEY"], env.get("ASK_MODEL"))
    return out


def post(url, payload, headers, timeout=300):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def ask(provider, model, key, base_url, text, png=None, max_tokens=16000):
    if provider == "anthropic":
        content = []
        if png:
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/png",
                "data": base64.b64encode(png).decode()}})
        content.append({"type": "text", "text": text})
        body = post("https://api.anthropic.com/v1/messages",
                    {"model": model, "max_tokens": max_tokens,
                     "messages": [{"role": "user", "content": content}]},
                    {"x-api-key": key, "anthropic-version": "2023-06-01"})
        return "".join(b.get("text", "") for b in body.get("content", []))

    content = []
    if png:
        content.append({"type": "image_url", "image_url": {
            "url": "data:image/png;base64," + base64.b64encode(png).decode()}})
    content.append({"type": "text", "text": text})
    payload = {"model": model,
               "messages": [{"role": "user", "content": content}]}
    # gpt-5-series rejects max_tokens outright and wants max_completion_tokens;
    # vLLM takes max_tokens. Same ceiling, different spelling per backend.
    payload["max_completion_tokens" if provider == "openai" else "max_tokens"] = max_tokens
    # Thinking is left ON. Both local servers enable it in the chat template and
    # ccloop drives them that way, so measuring with it off measures a
    # configuration that never runs. --max-tokens has to cover the reasoning pass
    # and the answer together, or `content` comes back empty.
    body = post(f"{base_url.rstrip('/')}/chat/completions", payload,
                {"Authorization": f"Bearer {key or 'local'}"})
    return ((body.get("choices") or [{}])[0].get("message") or {}).get("content") or ""


def score(answer):
    """Mechanical only. Did it use a shape noun, and did it commit to numbers?
    Whether the reading was CORRECT is a judgement and stays with the reader."""
    low = (answer or "").lower()
    named = sorted({w for w in SHAPE_WORDS if w in low})
    coords = re.findall(r"\(\s*(?:bar\s*|idx\s*|index\s*)?\d+\s*,\s*-?\d+(?:\.\d+)?\s*\)", low)
    return {"named": named, "coord_pairs": len(coords), "chars": len(answer or "")}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--provider", choices=["local", "anthropic", "openai"], default="local")
    ap.add_argument("--base-url", default=None,
                    help="default depends on --provider: the local vLLM for "
                         "local, api.openai.com for openai")
    ap.add_argument("--model", default=None)
    ap.add_argument("--cases", default="", help="comma list; default all three")
    ap.add_argument("--max-tokens", type=int, default=16000,
                    help="generation cap per answer. Meant to be non-binding, "
                         "not a budget: Anthropic REQUIRES max_tokens, and an "
                         "uncapped local model in a repetition loop runs to the "
                         "full context. 16000 is ~25x the longest real answer "
                         "and Anthropic's own guidance for non-streaming calls")
    ap.add_argument("--out", default=None, help="write full answers as JSON here")
    args = ap.parse_args()

    # One default for both providers meant --provider openai posted the OpenAI
    # key to whatever was listening on localhost, which 404s and hands a live
    # credential to a local process.
    if args.base_url is None:
        args.base_url = ("https://api.openai.com/v1" if args.provider == "openai"
                         else "http://127.0.0.1:8000/v1")

    key = None
    model = args.model
    if args.provider == "local":
        if not model:
            with urllib.request.urlopen(f"{args.base_url.rstrip('/')}/models", timeout=10) as r:
                model = (json.load(r).get("data") or [{}])[0].get("id")
    else:
        keys = load_keys()
        if args.provider not in keys:
            sys.exit(f"no {args.provider} key in ~/.claude.json")
        key, cfg_model = keys[args.provider]
        model = model or cfg_model

    names = [c.strip() for c in args.cases.split(",") if c.strip()] or list(CASES)
    print(f"model: {model}  provider: {args.provider}")
    print(f"cases: {', '.join(names)}\n")

    record = []
    tally = {"A": {"named": 0, "coords": 0}, "B": {"named": 0, "coords": 0},
             "C": {"named": 0, "coords": 0}}

    for name in names:
        bars = CASES[name]()
        arms = {
            "A": ("numeric bars", as_text(bars), None),
            "B": ("rendered chart", "", as_png(bars)),
            "C": ("bars + pivots", as_pivot_text(bars), None),
        }
        print(f"── {name} ──")
        for arm, (label, body, png) in arms.items():
            prompt = f"{QUESTION}\n\n{body}" if body else QUESTION
            try:
                answer = ask(args.provider, model, key, args.base_url, prompt,
                             png=png, max_tokens=args.max_tokens)
            except Exception as exc:
                print(f"  {arm} {label:16} ERROR {type(exc).__name__}: {exc}")
                record.append({"case": name, "arm": arm, "error": str(exc)})
                continue
            sc = score(answer)
            tally[arm]["named"] += 1 if sc["named"] else 0
            tally[arm]["coords"] += 1 if sc["coord_pairs"] >= 2 else 0
            print(f"  {arm} {label:16} named={sc['named'] or '-'} "
                  f"coords={sc['coord_pairs']} ({sc['chars']} chars)")
            print(f"      {(answer or '').strip()[:220].replace(chr(10), ' ')}")
            record.append({"case": name, "arm": arm, "answer": answer, **sc})
        print()

    n = len(names)
    print("── tally (out of "
          f"{n} case{'s' if n != 1 else ''}) ──")
    for arm, label in (("A", "bars only"), ("B", "chart image"), ("C", "bars+pivots")):
        print(f"  {arm} {label:12} named a shape: {tally[arm]['named']}/{n}   "
              f"gave >=2 coordinate pairs: {tally[arm]['coords']}/{n}")
    print("\nRead it as: B>>A and B~=C -> the numeric path wins and the renderer "
          "can go.\n            B>>A and B>>C -> the renderer stays primary.\n"
          "            all alike     -> perception was never the lever.\n"
          "These counts are mechanical. Whether a reading was GOOD is yours to judge.")

    if args.out:
        with open(args.out, "w") as fh:
            json.dump({"model": model, "provider": args.provider,
                       "tally": tally, "answers": record}, fh, indent=2)
        print(f"\nfull answers -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
