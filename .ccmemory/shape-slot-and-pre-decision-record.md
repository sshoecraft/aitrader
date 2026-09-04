---
name: shape-slot-and-pre-decision-record
description: 1.67.0: the shape slot lands in the TAKEN cell with NO-LINE first-class; own_record moves to get_bars because attach() runs AFTER dispatch.
metadata:
  type: project
---

# 1.67.0 — the shape slot, and the record that arrives in time

## The hole that nearly shipped

`own_record.attach()` (1.58.0) hangs the agent's record off a **placed order's
result**. Its own docstring says it: *"This runs AFTER the order is away."* So it
informs the NEXT decision in that name and **cannot inform the one being made**.

The plan had been to delete constitution step 4(f) (the pre-entry history check,
measured at **1 `transactions_read` per 24 `place_*` calls**) on the grounds that
1.58.0 had migrated it. It had not. Deleting it would have left only a post-hoc
check. Caught by reading all three `attach()` call sites — all of them `place_*`
tools — instead of trusting the migration claim.

**Rule this generalises to: before deleting prose because "code does it now",
check WHEN the code runs relative to the decision the prose governs.**

## The fix: `attach_to_bars()`

Bars are the call made FIRST. 4(a) pulls them for every holding, the TAKEN rule
for every new name — exactly the set 4(f) covered. So `get_bars` now returns
`own_record` per symbol: fills, settled counters, `past_verdicts`, and `lessons`
with supports/contradicts counts.

**Every requested symbol always carries an explicit `status`** — `traded`,
`first-trade`, or `unavailable` + reason. Silence was the landmine: if a
never-traded name produced nothing AND a broken lookup produced nothing, a
pipeline regression would be indistinguishable from a fresh symbol — permanent,
undetectable history-blindness. `first-trade` is a claim; silence is not.

**Known gap, not fixed:** keyed by SYMBOL, but the churn it targets was 51 of 78
fills *in one complex*. An agent rotating related names still sees a clean record
on each. Key by underlying/complex next.

## The shape slot

The consumer is step 4's TAKEN action cell: **three things or the row is not
done** — structure price, what `own_record` showed (or `first-trade`), and EITHER
a `fit_line` (slope, r², n, `fit_id`) OR `NO-LINE (k pivots seen)` + one clause.

One composite check, **not three stacked `= step 4 NOT DONE` clauses** — three on
one cell dilute all three and the newest slips first (Fable's call, and it also
saved the characters that made this fit).

## What the two reviewers killed, and they were right

Draft ended: *"That line at your entry bar is the `invalidation` you pass with
the order."* **GPT-5.6 and Fable-5 independently named this the actual boundary
breach** — it turns a code-computed arithmetic output into the order's mandatory
exit parameter, i.e. an exit signal produced by a formula, which is on the
never-port list. It also strips agent discretion over the number that most drives
sizing, and a sloped line is stale one bar later. **Removed.**

Both also predicted **curve-fitting**, with mechanisms:
- **Two points give r² = 1.000 by construction** (verified empirically). Hence
  `n_points` returned and `n` required in the cell.
- **Parameter shopping** — free timeframe and pivot `n` means some subset always
  fits a pretty line, and a mandate guarantees one is found.
- **Linear bias** — requiring a line narrows the strategy space to the only shape
  these ops express; ranges and failed breaks get laundered through a trendline.

Hence `NO-LINE (k pivots seen)` filling the cell **exactly as completely** as a
fit, with `k` proving `measure` ran. Symmetric cost is what removes the incentive
to fabricate. **A NO-LINE rate near zero is evidence of curve-fitting, not of
good setups — check it.**

`fit_id` = first 8 hex of SHA-256 over the canonical point list. Deterministic,
so a recorded fit can be **recomputed and checked**. Needed because this model
produces plausible numbers from a bare CSV, so a slope typed by eye is otherwise
indistinguishable from a measured one. A receipt is not a decision.

## `tests/constitution_contract.py`

Guards the 40,000-CHARACTER ceiling (file is 40,381 bytes vs 39,955 chars —
`wc -c` would hide a real overrun) and that every tool the prompt names exists,
parsed from server source rather than imported.

**Its first run was wrong in the dangerous direction**: it reported the
constitution naming three non-existent tools. `wait_seconds`/`wait_until` are
`async def` and the regex matched only plain `def`, so every blocking scheduler
tool was invisible; `memory_get` belongs to ccmemory, an external server. A test
that indicts correct code is as bad as one that passes broken code.

Also: the `` `name(` `` pattern only catches tools written as CALLS. Several are
named bare (``run `measure` with…``) and a typo there would sail past — those are
listed explicitly in `BARE_NAMED`.

Negative-controlled: misspelled bare name, misspelled call, over-ceiling file,
and the invalidation mandate sneaking back all fail it.
