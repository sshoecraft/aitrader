---
name: constitution-level-set-gpt-fable-review
description: Level-set review: prompt 10.7k-40k chars is a RATCHET; six-clause verdict (keep 5, cut momentum advocacy); removal criterion is MIGRATION, not expiry.
metadata:
  type: project
tags: [constitution, ratchet, gpt-review, fable-review, boundary, attention-tax, migration]
---

## Why (2026-07-26)

Owner: "we've made too many changes to the Constitution today and the original
vision has been watered down." Measured, it is true and monotonic:

| | chars | "NOT DONE" | MUST/MANDATORY |
|---|---|---|---|
| `constitution.md.v6` | 10,676 | 0 | 4 |
| before this work | 39,976 | 22 | 24 |

Composition: bare step skeleton **617 chars (1.5%)**; enforcement/prohibition
sentences **13,567 chars (33.9%, 70 sentences)**. The mechanism: §2's own escape
hatch ("put it in the prompt instead") was never budgeted, so decision logic
migrated from Python into 40k of prose. **Additions have an incident trigger;
removals have none.** The 40k ceiling has been the only editorial discipline, by
accident.

## The two-round review, and the process lesson

Round 1 (GPT-5.6) was given brief + CLAUDE.md + the prompt and NO incident
history. It recommended deleting the exit doctrine — the exact regression Fable
had caught 4 days earlier in [[constitution-exit-two-sided-thesis]] (the naive
"one judgment per holding" fix re-legalizes `HOLD — thesis intact` forever).
**Never send a constitution review without the ccmemory incident ledger.** Round 2
(Fable-5) got brief + CLAUDE.md + prompt + a 40-record ledger + GPT's full reply.

## The six-clause verdict (Fable, with the ledger) — KEEP 5, CUT 1

Test: does it mandate a **confrontation** or supply the **resolution**?

- `FALSIFIED → EXIT this cycle` — **KEEP.** "Not cognition; consistency." The
  agent decides *whether* it is falsified; the clause forbids one state only.
- momentum-red-lower-lows = FALSIFIED, CONFIRM may not be written — **KEEP.**
  Closest to the line, but anti-confabulation (gemma wrote CONFIRMS·HOLD on a red
  position with the current price pasted into the structure cell).
- `chase the runner, not the failure` — **CUT.** The one clause GPT was right
  about: a directional trading opinion the house is not entitled to hold. Both
  teeth kept ("'it already moved' is not a number"; bars-read structure price).
- correlated names = ONE bet — **KEEP.** Definitional support for BOOK + the
  portfolio-impact blocking number; gates nothing.
- cash-must-win-with-a-number — **KEEP.** "GPT reviewed a version that no longer
  exists" — it pattern-matched cash-is-failure doctrine 1.48.0/1.52.0 purged.
- the mandated lens string — **KEEP FOR NOW**, correctly named "a prosthetic for a
  thin column set." Relax to *lenses of your choosing* only AFTER multi-horizon
  columns land. Removing it early re-opens 1.49.0.

Principle refined: **conclusions about the market are forbidden; conclusions about
the agent's consistency with its own recorded words are enforceable.**

## Where the classifier breaks (Fable's concession to GPT)

*"It has no budget term.* Every mandated confrontation passes individually; forty
of them per cycle is the attention tax." The Sunday incident (immaculate
compliance, zero insight, on a shut tape) is not evidence any clause supplies a
conclusion — it is evidence the SUM crowds out unmandated cognition. So: keep
"mandate the confrontation" as the admission test, and add a global ceiling on
**mandated artifacts per cycle**, enforced at edit time like `wc -m`.

## The removal criterion: MIGRATION, not expiry

GPT proposed expiry-unless-replay-proves-necessary. Fails three ways on this
project's history: both prior removals-by-judgment (1.34.0, 1.41.0) were reverted;
tail-risk clauses stay silent for weeks then bite (expiry timers are anti-matched
to tail risk); replay cannot price a loss that needs a regime. **A clause retires
when the fact it teaches moves into a tool result, or the check it performs moves
into the harness — and its prose is deleted the same day.** Inventory: working-
status taxonomy → `get_orders` returns `protective: working|dying`; futures stop →
`will_fire: false`; timeout ≠ cancel → "order still working"; `client_tag` →
schema-required + idempotent; the `pending_cancel` share-reservation trap →
`qty_available` + `blocked_by`.

## Also settled

- **JIT stage cards: NO for the weak node.** The current always-loaded spine is
  verified to bind gemma; modifications to established mechanisms don't
  ([[constitution-enforce-via-step-not-column]]); gemma misreads injected runtime
  text (read the Stop-hook's "keep working" as a user preference → 18-min thrash);
  and a card system keyed off tool calls stalls exactly when the model narrates
  instead of calling. **Facts belong in tool results; obligations stay named in steps.**
- **Transcription splits at a joint.** The FIRST copy (tool output → in-cycle
  table) is the anti-confabulation binder — do not touch. The SECOND (step 6
  reproducing artifacts into the journal) is tax AND the poisoning engine.
- **Memory cap: GPT aimed at the wrong store.** The anchoring engine is the
  journal via step-6 reproduction, not `memory_list`. "Fix the multiplier, not the
  index."
- **Layer-fork, not content-fork** — shared core + per-node enforcement appendix
  preserves the same-prompt A/B that proved churn was the feed, not the model.
- **Fuses: CLAUDE.md §3 was stale, the prompt was not illegitimate.** Ratified.

## Artifacts

Corpus + both replies: driven via `tests/ask_review.py` (reads files off disk;
`--smoke` verifies request shape first). Backups
`constitution.md.backup-20260726-{prejournalcut,prereorder}`.
