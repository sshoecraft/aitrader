---
name: compiled-decision-loop-hardening
description: 1.58-1.69 arc: obligations become tool-result facts, campaigns add a forward layer, shape/perception measured, a fire-too-late bug recurs, then hits…
metadata:
  type: project
tags: [compiled, thesis, shape, obligations, campaigns, order-status, constitution]
---

# The decision-loop hardening arc (1.58.0 → 1.69.0)

One continuous release arc: prose obligations that don't bind get migrated into
tool-result facts and schema fields, a forward planning layer gets added at zero
prompt cost, a perception assumption gets measured and killed, and the same
placement bug — a fact wired to arrive AFTER the decision it was meant to
inform — recurs twice before surfacing a class of order-status defects that
had been silently costing protection on every futures order.

## 1.58.0 / 1.59.0 — obligations become tool-result facts ([[thesis-dispatch-capture-and-cannot-evaluate]])

Diagnosis: the owner's judgement that the system "blows ass chunks at trading"
while running on Opus 5 — the model was never the variable, the loop was.

The generalizing move: an obligation the prompt cannot enforce in prose becomes
a fact returned by a tool call the loop already mandates, or a field on a
schema. Two shipped instances: `own_record` (fills, stop-out counters, last
opposite-fill price) returned BY `place_*`, replacing a pre-entry history check
that fired at 1 `transactions_read` per 24 `place_*` calls; and `invalidation=`
as an argument on entry tools, written to `theses` at dispatch, replacing a
pre-register-invalidation clause that fired at 5 rows per ~13,000 fills. Cost to
the prompt: zero characters, because the payload rides a call already made.

`cannot_evaluate` made first-class (three-valued: met/unmet/cannot_evaluate,
Kleene composition) because an absent world key silently defaulting to 0 would
manufacture a false invalidation out of a feed outage. Two bugs this caught:
a `for/else` that let a readable objective rescue an unreadable invalidation
(failure must be decided first and on its own), and `parse_asset_type` imported
from the wrong module so every live check silently returned `cannot_evaluate`
while isolated tests passed.

Design points that survived: key on `client_tag`, never symbol (symbol is
upserted PK, cannot survive re-entry); `UNIQUE(thesis_id, kind, bar_t)` so a
completed bar fires a condition at most once; `now` is a parameter, not a
wall-clock read, so tests can assert against a fixed instant; `setup` is
grouped by, never parsed (no fuzzy matching — a model-authored identifier
cannot be load-bearing); `unfilled` is a first-class outcome. Open gap: no
runner for sleep-time evaluation — a level breaking mid-sleep is seen at the
next wake's price, not the breach price.

## 1.60–1.62 — the missing forward layer ([[plan-layer-campaigns-and-ccloop-state-hook]])

Every store in the system looked backward (journal = what it did, transactions
= what filled, episodes = how it ended, lessons = what it concluded); the only
forward structure, `intentions`, had two of its three trigger kinds evaluated
by nothing. "Campaign", "goal", "milestone" appeared nowhere in BRIEF.md, so
every session opened as if it were the first.

Fix: campaigns, consumed at `intentions_due()` (already called every cycle at
reconcile — no new step, no prompt cost), plus wiring ccloop's existing but
unused `<run dir>/.ccloop/state.sh` hook (`bin/aitrader-state`, ~500 chars,
zero constitution characters — the prompt was at 39,984/40,000).

Safety condition distinguishing a campaign from the inherited-theme failure
that ran a book to 51 of 78 fills in one complex over three weeks
([[constitution-thesis-inheritance-loop-break]]): `failure_json` is NOT NULL
and evaluated every cycle, so a campaign is re-won on current numbers
automatically and dies on its own terms; the constructor refuses one without a
failure condition. Historical evidence for the same principle:
[[ccinsight-ccprospect-removed]] — open-ended mining with no oracle produced
zero resolutions; deadline-bound claims resolved 23/23. A commitment that
cannot die never resolves.

A campaign never filters the survey — step 3 still sees the whole tape; the
moment a goal narrows what gets looked at, it is the screener again. Counters
fold in from theses by code, seeded at zero (not absent) so "no thesis
invalidated yet" evaluates cleanly instead of as `cannot_evaluate`. Agent-facing
conditions are three bare scalars (`key`, `op`, `value`), not a nested dict —
weak models mangle structure. `intent`/`intent-mcp` evaluated as an alternative
persistence layer and rejected for now: macOS-only dependency pin, and no
multi-process safety (a relay is two overlapping sessions, which corrupts a
stdio-spawned journal).

## 1.63.0 — perception was never the lever, measured ([[shape-channel-probe-perception-was-never-the-lever]])

`tests/shape_channel_probe.py` measured whether chart geometry needed a
rendered image. Result, 3 deterministic cases × 3 arms against the local weak
model: numeric-bars-only named a shape 3/3 (channel, bearish channel,
rectangular range, with endpoints) — same as bars-plus-image (2/3) and
bars-plus-pre-extracted-pivots (3/3). The premise that the model can't assemble
multi-bar geometry from a table, and therefore needs an image, was false for
this model.

Consequence: the zero-named-patterns result in
[[journal-vocab-action-terminal-fingerprint]] (620 journal entries, both
models, all six pattern nouns at 0) was not blindness — nothing in the loop
ever asked for a shape, and nothing consumed one. The slot was missing, not
the perception.

Methodology lesson that nearly cost the finding: an earlier vision probe
concluded "the model cannot see images" because the server ran with
`enable_thinking: true` by default, so the model burned its 64-token budget on
reasoning and returned `content: null` — indistinguishable from blindness
unless the finish_reason is read. A text-only control (disable thinking,
raise max_tokens) caught it; both control and image then answered correctly.
`tests/vision_probe.py` now runs that control first and exits INCONCLUSIVE if
it fails. Still unverified: whether Claude Code (via the clyde shim) forwards
an MCP `ImageContent` result through to the model at all — the model can see,
whether the harness delivers is untested.

## 1.67.0 — the shape slot, and a migration claim that was false ([[shape-slot-and-pre-decision-record]])

`own_record.attach()` (1.58.0) hangs the record off a placed order's result —
its own docstring says "runs AFTER the order is away," so it informs the NEXT
decision, never the one being made. The plan had been to delete constitution
step 4(f) (the pre-entry history check) on the claim that 1.58.0 had migrated
it; it had not. Caught by reading all three `attach()` call sites (all
`place_*` tools) instead of trusting the migration claim.

Fix: `attach_to_bars()` — `get_bars` now returns `own_record` per symbol
(fills, settled counters, `past_verdicts`, lessons with supports/contradicts
counts), because bars are the call made first, before any decision. Every
requested symbol always carries an explicit `status` (`traded`/`first-trade`/
`unavailable`+reason) — silence was the landmine, since a never-traded name and
a broken lookup would otherwise both produce nothing.

New TAKEN-cell requirement: structure price, what `own_record` showed (or
`first-trade`), and either a `fit_line` (slope, r², n, `fit_id`) or
`NO-LINE (k pivots seen)` + clause — one composite check, not three stacked
clauses (stacking dilutes all three and the newest slips first). Two
reviewers (GPT-5.6, Fable-5) killed a draft clause tying `invalidation` to the
computed fit line, on grounds it turns a code-computed number into a mandatory
exit parameter — the exact never-port boundary — and both independently
predicted curve-fitting mechanisms: 2-point fits give r²=1.000 by
construction (verified), free timeframe/pivot-count invites parameter
shopping, and a mandatory line launders ranges and failed breaks through a
trendline. `NO-LINE` fills the cell exactly as completely as a fit so there's
no incentive to fabricate one; a `NO-LINE` rate near zero is evidence of
curve-fitting, not of good setups. `fit_id` (SHA-256 prefix over the canonical
point list) makes a recorded fit recomputable and checkable — a receipt is not
a decision.

`tests/constitution_contract.py` added to guard the 40,000-character ceiling
and that every named tool exists; its first run was wrong in the dangerous
direction (missed `async def` tools and bare-named tools) before being fixed —
a test indicting correct code is as bad as one passing broken code.

## 1.68.0 — the same placement bug, twice in one release ([[obligations-must-fire-before-the-decision-they-inform]])

The general lesson stated explicitly: when placing any forced artifact,
obligation, or fact-injection, the question is WHEN it fires relative to the
decision it exists to inform — existence and correctness of content are not
enough.

Instance 1 is 1.67.0's `own_record` fix above. Instance 2, caught hours later
by applying the same check to itself: the 1.67.0 shape requirement had gone
into step 4's TAKEN cell, which fires only when the agent opens a position —
but shape is what you look at to decide *whether* to enter, so behind the
entry it was a post-hoc annotation on a decision already taken. Evidence was
visible and misread: itrader post-deploy, flat and cycling normally, zero
`measure`/`fit_line` calls, zero `theses` rows — reported to the owner as
"expected, waiting for an entry." It was not; the trigger was in the wrong
place. Owner correction: "You don't need to hold an open position for pattern
detection." Fixed by moving the requirement to 4(b) RANK, which runs every
cycle regardless of position state.

The generalized placement table: unconditional-every-cycle (steps 0-3, 3A,
4(a), 4(b)) and per-surveyed-name (4(c)) can inform selection; entry-gated
(TAKEN cell) and post-order (`place_*` results) cannot — they can only record.
Tell: zero usage of a new mechanism is a placement question before it is a
compliance question — check whether the code path can fire at all in the
state the agent is actually in before assuming non-compliance.

## 1.69.0 — a warned order is a live order ([[validationerror-is-a-warning-not-a-rejection]])

itrader opened 2 MGC, tried three times to protect it, got IBKR
`validationerror` on all three with no reason attached, and flattened rather
than carry it unprotected. The House fuse (never let an adverse move force a
broker liquidation — see project locked decisions) worked; everything under it
did not. Fact: in ib_async 2.1.0, IBKR code 321 is a warning code — the
documented sequence is PreSubmitted → ValidationError → Submitted, and the
library's own comment says do not delete the trade object, the order is still
live. 19 occurrences across the whole ledger, every one futures, zero on stock
or forex.

Four independent defects converted a warning into "unprotected": (1) eleven
order paths judged status after a flat 2-second sleep instead of polling to a
settled state — fixed with `settle()`, bounded at 8s, usually faster than the
sleep, treating `presubmitted` (a resting stop) as non-transient; (2)
`normalize_order` passed `validationerror` through as if it were a terminal
state the constitution's vocabulary had no entry for — fixed by having
`order_status()` ask `trade.isActive()` and report `presubmitted`/`inactive`,
with the raw word preserved as `broker_status`; (3) `get_orders(status="open")`
matched a hand-maintained status list that omitted it, making a live order
invisible to both the agent's own protection check and the dashboard — fixed
with `trade.isActive()` plus a backstop constant; (4) no logging handler
existed anywhere in the package (MCP servers are stdio subprocesses under
tmux, stderr goes nowhere), so ib_async's own logged reason for the warning
was unrecoverable for this incident — fixed with `aitrader/logsetup.py` wired
into all four entry points.

Two of the owner/agent's own hypotheses were checked and ruled out with direct
evidence rather than left as speculation: a missing exchange field on the
contract (real latent bug, dated wrong — this bug predates that code path);
and that the three stops were resting live and could reverse the position
short (checked directly against IBKR's own open-order list: exactly one order
account-wide, unrelated). Operational note surfaced only because logging now
exists: restarting `aitrader-api` can throw "client id already in use" for the
just-freed client ids and need a second restart; the agent's own client ids
are unaffected.

## The recurring failure mode across all six

A mechanism can be correct in content and still fail completely by firing at
the wrong point in the cycle relative to the decision it exists to inform —
after the order is placed, only when a position is already open, or behind a
status field nothing reads yet. Every fix above is the same repair applied at
a different layer: move the fact to where the decision is still open, and
prove it did so (test coverage across processes, a `fit_id` that recomputes,
a `status` that's never silent).
