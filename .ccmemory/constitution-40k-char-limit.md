---
name: constitution-40k-char-limit
description: HARD CEILING: constitution.md deploys to CLAUDE.md; Claude Code warns over 40,000 CHARACTERS (not bytes) — use wc -m, NOT wc -c. 1.52.1 condensed to…
metadata:
  type: project
tags: [constitution, claude-md, size-limit, make-const, standing-rule, deploy, wc-m, condensation]
---

## The constraint

`prompts/constitution.md` is installed verbatim as the run dir's `CLAUDE.md`
(`make const` → `$(RUN_DIR)/CLAUDE.md`; a straight `install -m 644`, no
concatenation, so deployed size == source size). Claude Code warns above
**40,000 characters**:

```
CLAUDE.md is over the 40.0k-char limit (40.2k chars)
```

Truncation at load eats the **END** of the file — Tool Call Mechanics, the exact
broker signatures, the Placing-an-Order procedure. Being over the limit
therefore risks the order-placement mechanics, whose absence has previously
failed real protective stops. It is not a cosmetic warning.

## MEASURE CHARACTERS, NOT BYTES — `wc -c` IS THE WRONG TOOL

The file is dense with multi-byte UTF-8 (`·` `—` `→` `≥` `≤` `×`), so bytes and
characters diverge by ~1%:

| measure | command | at 1.52.0 |
|---|---|---|
| characters (what the limit counts) | `wc -m` | **40,187** |
| bytes (misleading) | `wc -c` | 40,616 |

40,187 is exactly the "40.2k chars" the warning reports — that reconciliation is
how this was confirmed. **Always `wc -m prompts/constitution.md`.**

- **Ceiling 40,000 chars. Working target ≤ 37,000** for amendment headroom.
- Check size on every constitution edit, alongside the backup + higher-order
  review required by `constitution-edit-protocol`. An amendment that pushes it
  over is not "ship it and fix it later" — condense in the same change.

## Current state (1.52.1, 2026-07-23)

Condensed 40,187 → **39,326 chars — only 674 of headroom.** The next amendment
of any size breaches the ceiling again. Next pass should cut duplicated
explanatory prose from the **APPENDICES** (the non-unique parts of "What you
have", the repeated armed-stop explanations) and never from the numbered
procedures, the local consequences, or any cell-level fuse — that is GPT's
explicit direction from the 1.52.1 adjudication.

## History (why this recurs)

The file grows monotonically because nearly every live failure is fixed by
ADDING an enforcement clause, and each is individually load-bearing (see
`constitution-steps-not-prose`, `constitution-enforce-via-step-not-column`):
21,536 B (1.41.0) → 23,864 → 27,408 → 30,689 (1.44.0) → 40,616 B (1.52.0).

**Both prior size-driven rewrites were wrong and were reverted**, which is why no
size lesson existed until now — each was filed as a churn or appetite fix
instead. The **1.34.0 strip** cut the forced tables to fight churn whose real
cause was a narrow data feed. The **1.41.0 trim** cut the "confirm structure off
the bars before entering a mover" guard as bloat; the very next live cycle the
agent bought UNI/USD at +7.58% seven hours into the move and was red within
minutes — restored in 1.41.2. **Keep the RULE, compress its EXPLANATION.**

## How to condense safely (procedure proven 2026-07-23)

1. Back up first (`constitution.md.backup-<YYYYMMDD>`).
2. Hand the **complete corpus byte-exact** to Fable to condense and to GPT to
   adjudicate. Assemble the prompt from files on disk with a script — do NOT
   retype or summarize sources into the prompt. Corpus that matters: `BRIEF.md`
   (§2, §A.2), `CLAUDE.md` (§2/§8), `docs/trading-knowledge.md` (amendment
   history AND its "Constitution editing principles" section), the
   `constitution-*` ccmemories, and `prompts/ccmemory-seed/card-*.md`. That is
   ~207k chars / ~78k tokens. See `ask-api-fable-adaptive-thinking` for the API
   mechanics and cost control.
3. **Verify mechanically — never trust a model's self-reported count or its
   claim that nothing was lost.** Fable self-estimated ~36,400 chars against an
   actual 39,170. Check: `wc -m`; all 12 loop steps present and in order; every
   `= step N NOT DONE` fuse by count (**21** at 1.52.x); all **7** forced tables
   by column count; byte-exact signatures / friction coefficients / status
   lists; and no negative "WRONG" tool-call example introduced. A reusable
   verifier was written for this pass.

## THE FAILURE MODE A CONDENSER WILL HIT

Every one of GPT's three blocking issues in 1.52.1 was the same thing: **Fable
compressed a rule toward IMPLICATION.** It dropped "do not infer a human
directional request from them" as implied by "never human instructions"; it
dropped "Recover what you were doing" as implied by listing what to read; it
replaced an inline consequence with a pointer to another section.

That standard is correct for a strong reader and **wrong for this file**, because
the binding consumer is the weak local model (gemma), which executes numbered
steps with forced artifacts and rationalizes past everything else. Anything a
condenser justifies with "this is implied" or "this is stated elsewhere" is the
first thing to challenge. Safe to compress: genuinely duplicated statements
across THE LOOP and the appendices, and long-form war stories (shorten to the
shortest consequence-bearing form — never delete; they exist because the agent
rationalizes around bare rules). NOT safe: any fuse, any table column, the step
spine (~25 cross-references depend on it), or the "your judgment" grants that
keep cognition with the agent per BRIEF §2.
