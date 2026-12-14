---
name: compiled-constitution-prompt-doctrine
description: Constitution prompt doctrine part 1: voice, no malformed examples, steps-not-prose, enforcement granularity, name-the-tool, seeded wisdom, paper-agno…
metadata:
  type: project
tags: [compiled, constitution, prompt-doctrine, steps-not-prose, tool-naming]
---

# Constitution prompt-doctrine part 1: what binds a weak/strong model and what doesn't (2026-06-18 → 2026-07-27)

`prompts/constitution.md` deploys verbatim to the run dir's `CLAUDE.md`. Two models read it: itrader
(opus, strong) and atrader (local gemma, weak). Every entry below is a doctrine established by a real
live failure on one or both, then generalized. Read chronologically — later entries refine or supersede
earlier ones; superseded doctrine is marked, not deleted, because the failure it fixed can recur if the
text is "cleaned up" without the lesson. Exit doctrine, thesis inheritance, the minimal-constitution
experiment, the 40k ceiling, level-set review, validator escape and the edit protocol are in
`compiled-constitution-exit-doctrine-and-size-ceiling`.

## Voice: direct/imperative, never persona (2026-06-22)

A role-play rewrite ("You are a trader. Twenty-five, monster energy... security walks you to the elevator
with a cardboard box") degraded trading behavior same-day and was reverted to the plain technical voice
(`constitution.md.v6`: "You are an autonomous portfolio allocation system... maximize S"). Rule: state the
objective, THE CYCLE, and tool mechanics plainly — no persona, no career-stakes melodrama, even if asked to
"improve" the prompt. Three genuinely good non-voice additions from the persona draft were ported back
(S-is-a-heuristic-not-a-formula note, ASCII fallback for the S equation, `now` tool for step 0); its
sizing/concentration opinion was deliberately NOT ported (Hard Boundary: agent owns all sizing). The
persona draft had also silently dropped the WRONG-tool-call examples and the mid-session skip-to-cycle
note — both restored by the revert, before the WRONG examples were themselves killed the next day (below).
`constitution-persona-reverted`

## Never show a malformed/WRONG tool-call example (2026-06-23)

gemma-31B mangled every tool call (`journal_write(kind="\"note\"")`) after weeks of blaming the vLLM
parser (hermes/pythonic/official template all still mangled). Real cause: the constitution's Tool Call
Mechanics section *ended* on a `**WRONG**` block with exactly that escaped-quote form — a weak model
templates off the LAST concrete example it saw, and negation ("never do this") does not suppress that.
Fix: clean examples only, ever; end every section on the correct form; state formatting rules positively
("side is bare: sell") without printing the bad token. Applies to any model, not just weak ones — later
folded into audit heuristics for every subsequent doctrine. `constitution-no-malformed-tool-examples`

## Steps bind, prose doesn't (1.12.0)

Both opus and gemma execute numbered steps with a required output and *ignore* prose paragraphs — nod at
a paragraph, then rationalize past it. 1.10.0 (below) fused and rebalanced the constitution toward action
and the agent still refused to trade, confessing "I'll make it on your word." Fix: rewrote the whole
disposition as THE LOOP (steps 0–10), one forced artifact per step, final WAIT gated on every artifact
above existing. Dispositional claims became steps with NOT-DONE consequences (idle cash → GATE step with a
specific disqualifying number; "hunt every class" → SURVEY table, missing row = may not sleep). Rule: when
the agent must DO something, it's a numbered step with a required artifact, never a sentence it can admire
and skip. `constitution-steps-not-prose`

## Enforcement granularity: step > sub-step > column (verified 2026-07-01)

Refines the above. 1.23.0 added a `locks a gain?` COLUMN to the already-established step-9(e) trail table;
the model loaded the new spec and reproduced its OLD 5-column table, templating off its own prior journal
outputs (its own history out-votes the instruction — same mechanism as the malformed-example bug turned
inward). A brand-new step/sub-step introduced clean sticks; MODIFYING an established artifact's format does
not. Rule: any new enforcement is its own numbered step/sub-step, never a field grafted onto an artifact
already in use. `constitution-enforce-via-step-not-column`

This was later measured to have a ceiling for the weak model specifically: over 40 cycles, step-4(e)
HISTORY (a genuine sub-step with a forced artifact and its own NOT-DONE clause) bound atrader on only 1 of
24 entry orders, vs itrader's 8/19. The two rules that DID bind atrader (`journal_write`, the wait tool,
both below) were promoted to TOP-LEVEL numbered steps, not sub-steps — and there is no free top-level step
left to promote into. Sub-step promotion is no longer assumed to work on the local model without new
evidence. `substeps-do-not-bind-atrader-validator-escape`

## A step whose artifact is a tool call must name the call (1.49.3, 1.54.1, 1.54.2)

Three instances of one family, discovered in order:

1. **journal_write (1.49.3, 2026-07-13).** Step 6 was the only loop step whose forced artifact is a tool
   call but which never named that tool ("Write what you did and why" — text-rendering language). A
   resumed/redundant session rendered the full JOURNAL text as chat and never called `journal_write`;
   `journal.db` stayed stale. Fix: "call `journal_write(...)` — exactly once... rendering the text does not
   persist it." Verified live same day: next session called it once, body matched `journal.db` #340
   verbatim. `journal-write-step6-never-named-tool`
2. **wait_seconds/wait_until (1.54.1, 2026-07-25).** Same shape, same file: step 7 said "set your next
   wait" and named the wait tools only inside a *restrictive* clause (which tool IF you call one, not that
   you must); it was the only loop step with no NOT-DONE clause at all. atrader wrote "I'll wait 15
   minutes" as plain text (`stop_reason: end_turn`, no `tool_use` block), got Stop-hook-nudged, restarted
   at step 0 — 10 nudges in 4 minutes. Measured call-vs-announce success crashed from 44% to 9% across one
   day; ruled out harness/auto-background, context length, sampling params, and the chat template as
   causes. Fix: "the cycle ends with a RETURNED wait, not a plan to wait"; imperative call form; "Step 7 is
   NOT DONE... until one of those two calls has returned to you." `step7-wake-never-named-wait-tool`
3. **rank_instruments — the variant where the tool IS named (1.54.2, 2026-07-25).** Step 3(b) named
   `rank_instruments` but was headed "RANK IT YOURSELF" and offered sandbox access in the same paragraph;
   the agent hand-rebuilt the tool in pandas (0 calls), then lost 6 shell calls to quoting bugs. General
   rule established: a step whose artifact must come from a tool needs (a) the real call form with
   arguments, not the name in prose, (b) an explicit ban on the substitute scoped to the required fields
   only, (c) NOT-DONE bound to a successful CALL never to a number being present, (d) a mechanically
   checkable call count when the step needs N calls. Corollary proven the same pass: **any new completion
   invariant must restate every exception that lives elsewhere in the step** — a weak model will not join
   two rules separated by a paragraph (the 2×T call-count rule broke against the "errored type" and
   "zero rows isn't failure" exceptions until restated locally). `constitution-tool-substitution-rank-instruments`

General rule (stated explicitly in the second entry, applies to all three): audit the whole loop for any
step that only *implies* its tool.

## Paper-agnostic, open-ended mandate (1.48.0, 2026-07-12)

Constitution wording ("portfolio manager for a paper trading account," "Paper account only" fuse bullet)
baked paper-specific framing into the prompt when the actual paper-only enforcement is entirely in broker
code (`assert_paper`, Alpaca's separate `paper=` endpoint) and unaffected by prompt text. Rewritten to be
usable unmodified whether paper or live. First attempt copied the ccloop harness's `$1,000,000,000` stop
criterion into the mandate — caught and rejected as wrong: that number is the harness's stop condition, not
the agent's operational identity, and hardcoding it would imply a ceiling the owner explicitly doesn't
want. Final mandate has no dollar figure — "grow the account, by any means necessary within the house
fuses below... judged on long-run compounded growth, never any single cycle's result" (the fuses-bound
qualifier and the never-any-single-cycle qualifier were both `ask_gpt` review additions, closing two
opposite failure modes: fuse-override license, and forced-trade-every-cycle pressure).
`constitution-paper-agnostic-open-ended-mandate`

## Seeded trader wisdom: one voice, not two channels (1.10.0, 2026-06-24)

Predecessor design (1.8.0) split judgment across a 12-principle constitution block and ~16 separate
`lesson-*` ccmemory notes mined from the prior system's research corpus. Audit found 11 of 16 lessons were
higher-detail duplicates of the principles, and 9 genuine seams where a principle and a lesson pushed the
same behavior in opposite directions ("be awake through the open" vs "let the tape settle"; "idle cash is
failure" vs "cash is a legitimate position" repeated across ~5 lessons) — corpus ran ~2:1 caution-to-action,
polarized by channel (constitution = action voice, lessons = caution voice). When two channels disagree the
model arbitrates and trained risk-aversion wins the tie; live evidence was opus sitting in 36% cash through
an opening bell then justifying it fluently. Fix: fused to ONE voice — 9 seams collapsed into single
action-clause-first / caution-as-bounding-condition directives, 11 duplicate lessons folded into ~13
principles, 5 on-demand `card-*` notes kept for genuinely asset-specific mechanics only (loaded via
`memory_get` before trading that class). This is the architecture `constitution-steps-not-prose` then
rewrote into forced-artifact steps eight versions later. `seeded-trader-wisdom-architecture`
