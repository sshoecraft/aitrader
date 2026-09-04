---
name: shape-channel-probe-perception-was-never-the-lever
description: MEASURED: gemma-4-31B names chart patterns from a raw CSV as well as from a chart image. The zero-pattern journal is a missing SLOT, not blindness.
metadata:
  type: project
tags: [perception, shape, vision, probe, measured, chart-render, slot, 1.63.0]
---

# The chart was not the missing piece (measured 2026-09-03)

`tests/shape_channel_probe.py`, three deterministic cases, three arms, run
against the LOCAL node's model (`lokeshe09/gemma-4-31B-it-INT8`) — the weak one,
which is the right place to test this.

| arm | input | named a shape | gave >=2 coordinate pairs |
|---|---|---|---|
| A | numeric bars only | **3/3** | 3/3 |
| B | rendered chart image | 2/3 | 3/3 |
| C | bars + pivots pre-extracted | **3/3** | 3/3 |

**All three alike.** Arm A — given nothing but `idx,open,high,low,close,volume`
— returned *"Ascending Channel — Lower Bound: (0, 90.0) to (45, 107.5)"*,
*"Bearish Channel"*, and *"Rectangular Range"*, with endpoints.

## What this kills

The premise that the model cannot assemble multi-bar geometry from a table, and
therefore "maybe it does need an image." It can, and it does it unprompted the
moment it is asked. I half-believed this and inherited it from an earlier
session's memo; it is false for this model.

So the zero-named-patterns result in
[[journal-vocab-action-terminal-fingerprint]] (620 entries, both models, all six
pattern nouns at 0) is **not blindness**. Nothing in the loop ever asked for a
shape, and nothing consumed one — the slot argument, now confirmed from the
other side.

## What survives

- **The renderer is NOT load-bearing.** It is built, it works, and it costs a
  pinned matplotlib. Keep it as a cheap capability; do not rest anything on it.
- **The numeric path is at least as good and is exact.** `measure` /
  `fit_line` give real prices a thesis can be built on; a chart gives pixels.
- **Pre-extracted pivots bought PRECISION, not capability.** Only arm C called
  case 1 an *Ascending Triangle* with a flat resistance and a rising support —
  the others said "channel". One case, so it is a hint, not a result.

## The methodology lesson, which nearly cost the finding

The first vision probe reported **"the model cannot see images"**. It was wrong.
The server runs with `enable_thinking: true` by default, so the model spent its
whole 64-token budget reasoning and returned `content: null` with
`finish_reason: length` — indistinguishable from blindness unless you read the
finish reason.

A TEXT-ONLY control caught it. With `chat_template_kwargs: {"enable_thinking":
false}` and `max_tokens: 512`, both the control and the image answered `SEVEN`
correctly. **The local model reads images fine.**

`tests/vision_probe.py` now runs that control FIRST and exits 3 INCONCLUSIVE if
it fails, so a broken probe can never again masquerade as a finding about the
model's eyes.

## Still unknown

Whether **Claude Code** (via the clyde shim) forwards an MCP `ImageContent`
result through to the model. The MODEL can see; whether the HARNESS delivers is
a separate question and untested. Until it is, `render_chart`'s image return is
unproven end to end even though the renderer itself is verified.

## Caveats, stated

n=3, synthetic bars, one model. It decisively kills the strong claim ("cannot
read geometry from numbers") and does not establish the fine-grained one
(whether pivots reliably improve naming). Re-run with real bars and more cases
before leaning on the C-beats-A hint.
