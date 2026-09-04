---
name: substeps-do-not-bind-atrader-validator-escape
description: MEASURED: sub-steps do NOT bind atrader (4e HISTORY = 1 call/24 orders). Only TOP-LEVEL steps ever bound. 40k ceiling + migration-only removal = dead…
metadata:
  type: project
tags: [constitution, enforcement, atrader, 40k-ceiling, cycle-validator, gpt-fable-review, 1.57.2]
---

## The counter-finding that matters most

`constitution-enforce-via-step-not-column` says enforcement binds when promoted to
"its own step **or sub-step**." The sub-step half is now **measured false for the
local model**.

Step 4**(e) HISTORY** is already its own sub-step, with a forced artifact and an
explicit `= step-4 failure` clause, mandating `transactions_read` + `recall`
before ANY entry order. Over the last 40 cycles:

| agent | `place_*` calls | `transactions_read` | `recall` |
|---|---|---|---|
| atrader | 24 | **1** | **0** |
| itrader | 19 | 8 | 8 |

atrader placed 24 orders and ran the mandated history check **once**. A forced
sub-step did not bind it. The two rules that DID bind (`journal_write`, the wait
tool) were both promoted to **TOP-LEVEL numbered steps** (6 and 7), not
sub-steps. There is no free top-level step left.

**Predict accordingly:** any new sub-step is likely to work on the frontier model
and fail on the local one. Do not spend the character budget on sub-step
promotion for atrader again without new evidence.

## atrader's survey is NOT the bottleneck (checked before blaming step 4)

Fable's first instinct was that a ~31B model might produce a degenerate step-3
candidate set, making any step-4 rule vacuous. Measured over 40 cycles —
**atrader: 3.62 `rank_instruments`/cycle, 1.75 `get_all_snapshots`/cycle**
(itrader 9.22 / 1.95). Candidates exist. The failure is at execution of
obligations, not at generation of candidates.

## The 40,000-char deadlock, and the principled escape

Constitution is at **39,984 / 40,000** (`wc -m`, NOT `wc -c` — see
[[constitution-40k-char-limit]]). Combined with (a) the §2 no-decision-logic-in-code
rule and (b) the removal criterion of MIGRATION-not-expiry, the prompt can no
longer grow at all. That is a deadlock.

**Fable's escape, and it is right: artifact-SCHEMA validation is not decision
logic.** A validator asserting "GATE table exists · every row's action cell holds
TAKEN or a value-vs-threshold · CASH line matches its grammar · `journal_write`
was called" makes ZERO decisions — no screener, no score, no sizing, no threshold
*values*. It enforces FORM, not CHOICE, so it does not violate §2. The prompt is
currently spending thousands of characters doing a type-checker's job badly, and
doing it badly is exactly what the table above measures.

CLAUDE.md §3 already names "migrating 3 [fuses] to the cycle validator" as open
work, and 1.57.0 shipped `cycles.db` + a cycle ledger — the machinery exists.
**This is the highest-value open item for atrader**, well above further prompt
wording.

Fallback cut list if the validator is refused: rationale prose does not bind,
artifact grammar does. "Idle money is a position you chose" was rhetoric and
scored 0/60. Every sentence that explains WHY rather than specifying an artifact
or a hard fuse is cut-eligible, longest first.

## 1.57.2 change: line 71 bullet -> sub-step 4(d) CASH

Old text (deleted) demanded the agent justify not exhausting buying power. Both
reviewers flagged this as the real error: **settled cash is an ALLOCATION;
unused buying power is optional LEVERAGE CAPACITY.** Demanding a per-cycle "why
aren't you levered" on a $45k account already down 4.6% is a ratchet toward
max margin. Burden reversed: justify USING leverage, never leaving it.

Defects Fable caught in my first draft, all fixed:
1. **Post-hoc placement** (worst) — it sat after (f), i.e. after the trading was
   done, so `DEPLOY` would require reopening BOOK and would never be written.
   "A rationalization slot, not a decision gate." Now **(d)**, under the GATE
   table, before BOOK.
2. **`none` loophole** — `CASH: RETAIN · none · n/a · n/a` fully satisfied the
   template. `none` is now explicitly invalid (step 3 always yields rows).
3. **Write-only reversal trigger** — nothing ever read it. Step 1 next wake must
   now state whether it hit.
4. **Classification dodge** — "unused buying power" let the agent reclassify
   settled cash as buying power and skip the force entirely; in a cash-secured
   account BP ≈ settled cash and the two clauses contradicted. Now "buying power
   BEYOND settled cash."
5. **Primacy tilt** — `DEPLOY` was listed first; LLMs have primacy bias. Now
   `RETAIN|PARTIAL|DEPLOY`, with PARTIAL/DEPLOY required to produce an order.

## Do NOT overfit a week of P&L in EITHER direction

itrader complied more, traded more, and is **down 4.6%** (5 of 5 closed stock
round-trips lost: MU −$414, PBF −$329 over 8 fills, THC −$309, DAL −$140,
BBY −$58). atrader sat 84% cash and is **flat**. Tempting to conclude "cash was
right, stop pushing deployment" — Fable's correction: 7 days, n=1 per arm,
different models and books is **noise**, and that reading is as much an overfit
as the original "deploy more" premise.

What the inversion DOES kill is any rule whose purpose is *deploy more* — the old
text ("...or deploy it") was exactly that. The surviving, defensible premise is
narrow: **atrader's 84% cash may well be correct, but it is currently correct by
OMISSION (0/60), not by decision.** (d) converts an unexamined default into an
examined one. It is not a deployment nudge and must not be rewritten into one.

## Unwritten composition nobody designed

atrader's max-ever concurrent positions is **3**. Any pressure to deploy $50k
idle lands in ≤2 slots → 25–40% position sizes. The cash rule and the de-facto
position cap compose into a **concentration** rule no one wrote deliberately.
Decide whether that is intended before pushing deployment on that node.

## Ceiling on the whole approach (state it, don't forget it)

Forced numbers are not honest numbers. The agent grades its own blocking
thresholds and can manufacture one post-hoc to disqualify any name. The
architecture can force arithmetic-SHAPED text; it cannot force truth. Keep
expectations at "examined default," never "correct decisions."

Backup: `prompts/constitution.md.backup-20260727-cashleverage`. NOT deployed —
[[deploys-are-owner-run]]. Related: [[constitution-edit-protocol]],
[[constitution-40k-char-limit]], [[constitution-enforce-via-step-not-column]],
[[constitution-level-set-gpt-fable-review]], [[agent-must-be-guided-not-unguided]].
