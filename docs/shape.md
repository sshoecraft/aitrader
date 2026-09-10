# Shape — measuring multi-bar geometry, and the slot that consumes it

`aitrader/shape.py` · `measure` / `fit_line` / `render_chart` on the broker MCP ·
step 4's TAKEN cell in `prompts/constitution.md`

## The problem, and what it was NOT

Across 620 journal entries on two models, **every named chart pattern appears
zero times**. "higher-low" appears 135 times; a wedge, a triangle, a channel,
never.

The obvious reading — the model cannot assemble multi-bar geometry from a table
of numbers, so it needs to *look* at a picture — was tested and **did not hold**.
`tests/shape_channel_probe.py` puts three deterministic cases to the model three
ways, with an open question and no menu of pattern names:

| arm | named a shape | gave ≥2 coordinate pairs |
|---|---|---|
| A · numeric bars only | **3/3** | 3/3 |
| B · rendered chart | 2/3 | 3/3 |
| C · bars + pivots | **3/3** | 3/3 |

Given nothing but `idx,open,high,low,close,volume`, arm A returned *"Ascending
Channel — Lower Bound: (0, 90.0) to (45, 107.5)"*.

**So the zero-pattern journal was never blindness. It was a missing slot.**
Nothing in the loop ever asked for a shape, and nothing consumed one. The
renderer works, is tested, and costs one pinned dependency — keep it as a cheap
capability and rest nothing on it.

## The boundary, which is the whole difficulty

`detect_head_and_shoulders(bars)` is precisely the function the hard boundary
forbids: it returns an opinion about what a shape *means*. So the primitives
measure and never conclude.

- **`pivots(bars, n)`** returns every bar whose high is the highest, or low the
  lowest, of the `n` bars either side. `n` is the agent's. It does not choose
  which pivots matter, connect them, or name what they form. It cannot return
  the newest `n` bars at all — a pivot needs bars on both sides — so it cannot
  hand back the current price dressed as structure.
- **`fit_line(points)`** least-squares fits points *the agent picked*, returning
  slope, intercept, r², per-point residuals, `n_points` and `fit_id`.
- Neither returns a verdict string. `tests/shape_measures.py` asserts that
  structurally: no exported name classifies or scores, and a `measure` result
  contains no string outside `{symbol, timeframe, op, error, t}`.

## The slot

Step 4(b) RANK is the consumer, and the placement is the whole point. The slot
first landed in the TAKEN cell, which fires only when the agent enters
something — so a flat book did no shape work at all and the read arrived after
the decision it was meant to inform. 1.68.0 moved it to RANK, which runs every
cycle regardless of what is held.

The top three ranked names each get: `measure op=pivots` on the timeframe the
agent would trade, then **either** a `fit_line` of the pivots defining the edge
— slope, r², n, `fit_id` — **and a name for the shape those fits make**, drawn
from `card-patterns`, citing the `fit_id`s, with `none` equally complete; **or**
`NO-LINE (k pivots seen)` with one clause on why, and no name at all.

A name requires two fits of n≥3. Two points fit a line with r² of 1.0 by
construction, so a wedge assembled from four points of noise is not a wedge.

Naming belongs to the fit branch and nowhere else. The first draft of the 1.71.0
clause attached it after the `NO-LINE` text, which read as an instruction to
name a shape precisely when there is no line to read one off. A name also has to
cite its fits: a fit costs a tool call and returns a receipt, while a name costs
nothing and returns nothing checkable, so without the citation the cheapest
artifact in the cell would have been the one made mandatory.

It is one composite check, not three stacked ones. Three separate "= step 4 NOT
DONE" clauses on a single cell dilute all three, and the newest slips first.

## Why NO-LINE is first-class

A mandatory fit is a machine for manufacturing false precision. Both review
models flagged the same failure modes, and they are real:

- **Two points give r² = 1.000 by construction.** Verified: `fit_line` on two
  points returns exactly 1.0. That is arithmetic, not evidence — which is why
  `n_points` is returned and `n` is required in the cell.
- **Parameter shopping.** Timeframe and pivot width are the agent's. Across
  several timeframes and a free `n`, *some* subset of pivots always fits a
  pretty line, and a mandate guarantees one gets found because finding one is
  the price of entry.
- **Linear bias.** Requiring a line for every entry quietly narrows the strategy
  space to the only shape these two ops express. Ranges, failed breaks, gaps and
  mean-reversion setups would have to be laundered through a trendline.

So `NO-LINE (k pivots seen)` fills the cell exactly as completely as a fit. The
pivot count `k` proves `measure` was actually run, so it is not a lazy escape
hatch, and the cost is symmetric — which is what removes the incentive to
fabricate. The prompt says it outright: *if your thesis needs a line you do not
have, the thesis fails, not the cell.*

**Expect NO-LINE at a plausible base rate. A NO-LINE rate near zero is evidence
of curve-fitting, not of good setups.**

## `fit_id`: a receipt, not a judgement

This model produces plausible numbers from a bare CSV — that is the finding
above. So a slope typed from eyeballing a table is indistinguishable from a
computed one. `fit_line` returns `fit_id`, the first 8 hex of a SHA-256 over the
canonical point list, and the cell quotes it. It is deterministic, so it can be
**recomputed and checked** rather than merely trusted. Emitting a receipt is not
a decision.

## What was deliberately NOT done

**The fitted line is not mandated as the invalidation.** An earlier draft ended
"that line at your entry bar is the `invalidation` you pass with the order."
Both reviewers named it the actual boundary breach, and they were right: it
turns a code-computed arithmetic output into the mandatory exit parameter of the
order — an exit signal produced by a formula, which is on the forbidden list. It
also removes the agent's discretion over the one number that most determines
sizing. A sloped line's value is stale one bar later, and a steep low-r² line
yields a nonsense stop distance that corrupts anything reasoning from it.

The agent sets `invalidation` itself. `thesis.py` has a `line` condition kind if
it *chooses* a trendline, interpolated from two points it picked and extended
forward — but that is an option, never the requirement.

**No pattern vocabulary is in the code**, and that part still holds.
`tests/pattern_expressible.py` proves `pivots` + `fit_line` express the defining
geometry of all eleven patterns in a standard reference, with the pattern names
living only in the test as fixture labels.

**The vocabulary itself now lives in `card-patterns` (1.71.0), and the earlier
refusal of it was wrong.** Three releases declined to name the shapes, the last
of them on the grounds that a shape→prediction table (*ascending triangle →
bullish continuation*) is a fixed opinion about edge. That rule governs CODE.
`card-futures` had by then been deployed for weeks telling the agent that index
futures mean-revert and that chasing breakouts there has disappointed — the same
kind of claim, in the same prose channel, already live. The distinction being
defended did not exist.

What the objection was groping at, and it is worth keeping in view: the futures
card makes an *a posteriori* claim about this account's own record, falsifiable
from its journal. The pattern table is *a priori* convention with no base rate
this account has measured. The card says so in those words. That is a reason to
hold the readings loosely, not a reason to withhold the names.

## Open

- **`NO-LINE` carries no receipt.** The fit branch is anchored by `fit_id`, but
  `NO-LINE (k pivots seen)` ties `k` to nothing — no `measure` result is quoted,
  so the completion check can in principle be satisfied with no tool call at
  all. Live ledgers show real compliance (`measure` 27, `fit_line` 8 in one
  session), so this is a latent hole rather than an active one. Closing it costs
  prompt characters that do not currently exist.
- **The naming mandate is a composition worth watching.** Each part is prose the
  agent applies with judgment, but `pivots → fit → name → look up direction`,
  required every cycle on the top three, behaves more like a pipeline than like
  guidance. Watch for mechanical application: a rising `NO-LINE` rate is the
  honest signal, and a name rate near 100% is the warning.
- **Lookahead.** A right-side pivot is only confirmed once `n` later bars exist.
  `pivots` cannot return an unconfirmed one, so the primitive is safe, but
  nothing yet labels confirmation *time* in the result.
- **Slope units.** Price per second when times are ISO. Not comparable across
  timeframes or price scales; the cell does not currently force the unit.
- **Whether Claude Code forwards an MCP `ImageContent` result** through the
  clyde shim to a local model is still untested. The local model reads images
  (`tests/vision_probe.py`, with a text-only control that runs first); whether
  the harness delivers them is a separate question.
