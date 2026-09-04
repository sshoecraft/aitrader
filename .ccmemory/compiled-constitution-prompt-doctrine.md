---
name: compiled-constitution-prompt-doctrine
description: Constitution prompt-engineering doctrine: steps-vs-prose, tool-naming, exit-doctrine evolution to two-sided thesis, 40k ceiling, edit protocol.
metadata:
  type: project
tags: [compiled, constitution, prompt-doctrine, steps-not-prose, exit-doctrine, 40k-ceiling, edit-protocol]
---

# Constitution prompt-doctrine: what binds a weak/strong model and what doesn't (2026-06-18 → 2026-07-27)

`prompts/constitution.md` deploys verbatim to the run dir's `CLAUDE.md`. Two models read it: itrader
(opus, strong) and atrader (local gemma, weak). Every entry below is a doctrine established by a real
live failure on one or both, then generalized. Read chronologically — later entries refine or supersede
earlier ones; superseded doctrine is marked, not deleted, because the failure it fixed can recur if the
text is "cleaned up" without the lesson.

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
[[constitution-persona-reverted]]

## Never show a malformed/WRONG tool-call example (2026-06-23)

gemma-31B mangled every tool call (`journal_write(kind="\"note\"")`) after weeks of blaming the vLLM
parser (hermes/pythonic/official template all still mangled). Real cause: the constitution's Tool Call
Mechanics section *ended* on a `**WRONG**` block with exactly that escaped-quote form — a weak model
templates off the LAST concrete example it saw, and negation ("never do this") does not suppress that.
Fix: clean examples only, ever; end every section on the correct form; state formatting rules positively
("side is bare: sell") without printing the bad token. Applies to any model, not just weak ones — later
folded into audit heuristics for every subsequent doctrine below. [[constitution-no-malformed-tool-examples]]

## Steps bind, prose doesn't (1.12.0)

Both opus and gemma execute numbered steps with a required output and *ignore* prose paragraphs — nod at
a paragraph, then rationalize past it. 1.10.0 (below) fused and rebalanced the constitution toward action
and the agent still refused to trade, confessing "I'll make it on your word." Fix: rewrote the whole
disposition as THE LOOP (steps 0–10), one forced artifact per step, final WAIT gated on every artifact
above existing. Dispositional claims became steps with NOT-DONE consequences (idle cash → GATE step with a
specific disqualifying number; "hunt every class" → SURVEY table, missing row = may not sleep). Rule: when
the agent must DO something, it's a numbered step with a required artifact, never a sentence it can admire
and skip. [[constitution-steps-not-prose]]

## Enforcement granularity: step > sub-step > column (verified 2026-07-01)

Refines the above. 1.23.0 added a `locks a gain?` COLUMN to the already-established step-9(e) trail table;
the model loaded the new spec and reproduced its OLD 5-column table, templating off its own prior journal
outputs (its own history out-votes the instruction — same mechanism as the malformed-example bug turned
inward). A brand-new step/sub-step introduced clean sticks; MODIFYING an established artifact's format does
not. Rule: any new enforcement is its own numbered step/sub-step, never a field grafted onto an artifact
already in use. [[constitution-enforce-via-step-not-column]]

This was later measured to have a ceiling for the weak model specifically: over 40 cycles, step-4(e)
HISTORY (a genuine sub-step with a forced artifact and its own NOT-DONE clause) bound atrader on only 1 of
24 entry orders, vs itrader's 8/19. The two rules that DID bind atrader (`journal_write`, the wait tool,
both below) were promoted to TOP-LEVEL numbered steps, not sub-steps — and there is no free top-level step
left to promote into. Sub-step promotion is no longer assumed to work on the local model without new
evidence. [[substeps-do-not-bind-atrader-validator-escape]]

## A step whose artifact is a tool call must name the call (1.49.3, 1.54.1, 1.54.2)

Three instances of one family, discovered in order:

1. **journal_write (1.49.3, 2026-07-13).** Step 6 was the only loop step whose forced artifact is a tool
   call but which never named that tool ("Write what you did and why" — text-rendering language). A
   resumed/redundant session rendered the full JOURNAL text as chat and never called `journal_write`;
   `journal.db` stayed stale. Fix: "call `journal_write(...)` — exactly once... rendering the text does not
   persist it." Verified live same day: next session called it once, body matched `journal.db` #340
   verbatim. [[journal-write-step6-never-named-tool]]
2. **wait_seconds/wait_until (1.54.1, 2026-07-25).** Same shape, same file: step 7 said "set your next
   wait" and named the wait tools only inside a *restrictive* clause (which tool IF you call one, not that
   you must); it was the only loop step with no NOT-DONE clause at all. atrader wrote "I'll wait 15
   minutes" as plain text (`stop_reason: end_turn`, no `tool_use` block), got Stop-hook-nudged, restarted
   at step 0 — 10 nudges in 4 minutes. Measured call-vs-announce success crashed from 44% to 9% across one
   day; ruled out harness/auto-background, context length, sampling params, and the chat template as
   causes. Fix: "the cycle ends with a RETURNED wait, not a plan to wait"; imperative call form; "Step 7 is
   NOT DONE... until one of those two calls has returned to you." [[step7-wake-never-named-wait-tool]]
3. **rank_instruments — the variant where the tool IS named (1.54.2, 2026-07-25).** Step 3(b) named
   `rank_instruments` but was headed "RANK IT YOURSELF" and offered sandbox access in the same paragraph;
   the agent hand-rebuilt the tool in pandas (0 calls), then lost 6 shell calls to quoting bugs. General
   rule established: a step whose artifact must come from a tool needs (a) the real call form with
   arguments, not the name in prose, (b) an explicit ban on the substitute scoped to the required fields
   only, (c) NOT-DONE bound to a successful CALL never to a number being present, (d) a mechanically
   checkable call count when the step needs N calls. Corollary proven the same pass: **any new completion
   invariant must restate every exception that lives elsewhere in the step** — a weak model will not join
   two rules separated by a paragraph (the 2×T call-count rule broke against the "errored type" and
   "zero rows isn't failure" exceptions until restated locally). [[constitution-tool-substitution-rank-instruments]]

General rule (stated explicitly in the second entry, applies to all three): audit the whole loop for any
step that only *implies* its tool.

## Exit doctrine: from mandatory-stop, to existence-not-level, to two-sided thesis

- **2026-06-18** — a "Risk Protection Requirement" (resting stop mandatory, its existence could justify a
  HOLD) was added then reverted same day: it injected a conservative bias the agent hadn't reasoned to,
  moved `check_risk_limits`-style logic from code into prose, exactly the inversion the project rejects.
- **2026-06-24 (1.15.0)** — PROTECT step re-added, compatibly: the zero-bias premise was already dead
  ([[agent-must-be-guided-not-unguided]]) and gemma ignores prose. Live trigger: a 1.83x book held
  overnight with 2/9 stops while the model reported "every position protected." The line that keeps it
  legal: mandate the EXISTENCE of a stop / the ACT of managing it (OK); mandate the LEVEL/%/distance (NOT
  OK, that's `compute_order_prices`). A stop is still never a reason to HOLD.
- **2026-06-25 (1.18.0)** — TRAIL WINNERS added to step 9(e): both models held winners on entry-era stops
  and had never sold for profit ("cash is a FAILURE" made banking a winner feel like a violation). Fixed as
  RAISE-the-stop (existence-not-level again), not a fixed take-profit target (would be
  `compute_order_prices` logic).
- **1.21.0** — 9(e) rewritten from prose to a FORCED TABLE (symbol · entry→current% · structure price read
  off bars · old→new stop · action). Verified live 2026-07-01: deployed 12:48 UTC, first cycle 12:54 UTC
  actually ratcheted 3 stops. Residual weakness: the structure cell could be gamed with the CURRENT price
  (detectable, not prevented) and stops came in hair-trigger-tight (0.6–0.75% under price).
  [[constitution-trail-forced-table-9e]]
- **Between 1.18.0 and 1.52.0** — the accumulated doctrine (existence-not-level for losers, trail-only for
  winners, "a green stop-out is a SUCCESS," "cash is failure") plus mechanics (pacing, raw tool-call args,
  no malformed examples) is the full arc in [[constitution-stops-and-tool-mechanics]]. Its LOSER-side rule
  (mandate existence/act, never level; stop is never a reason to hold) still stands unchanged today.
- **1.52.0 (2026-07-22) — the doctrine break.** itrader sat on ~$3,500 open P&L on the MPC/VLO/PBF complex,
  gave back ~$1,100, never trimmed, only ratcheted stops ~0.6–1% under price — correctly reciting its own
  constitution, not being stubborn. GPT-5.6 and Fable-5 (independently) classified trail-only-exit as a
  trend-following STRATEGY baked into the prompt: every position had a downside invalidation (the stop) but
  no upside objective, so a runner re-won HOLD by construction — the only question asked was ever "thesis
  intact?" Fix: entries now record a two-sided intent (`WRONG-IF:` invalidation + `WORTH:` objective) via
  `position_record_upsert`; REVIEW verdicts widen to `HOLD / TRIM n% / TRAIL → X / EXIT`, EXIT no longer
  gated on falsification; a payoff cell (fraction of objective captured vs downside to stop) is forced per
  row. Guard: "the objective is not a trigger — reaching it mandates a decision, not an exit." Cash
  reframed as a re-won position, not a failure state. Principle: **"mandate the confrontation, never the
  conclusion."** The naive first fix (add TRIM, "every row needs a reason") re-legalized the exact failure
  — `HOLD — thesis intact` satisfies "a reason" forever; Fable's final review forced a reason that names a
  *specific* fact (structure above stop, or objective mostly captured) and argues against acting this
  cycle. Verified deployed live 2026-07-26 (run-dir CLAUDE.md carries the WORTH/WRONG-IF tags). Supersedes
  the WINNER half of [[constitution-trail-forced-table-9e]] and [[constitution-stops-and-tool-mechanics]];
  the LOSER half of the latter is explicitly untouched. [[constitution-exit-two-sided-thesis]]

## Thesis inheritance loop-break (1.51.0, 2026-07-17)

Both nodes carried a thesis across cycles as if it were an instruction rather than the agent's own prior
note: atrader (gemma) went 100%-energy for 3 days, shaped its own news queries to confirm the theme, and
read the replayed journal/relay text in a user-role message as a human preference ("the user's context...
suggests Energy is the driver" — nobody said that). itrader (opus) showed the mechanism at lower severity
(4-day crack-spread persistence, 3/4 positions oil-complex) but still took an uncorrelated ORCL short and
self-audited. Fix: a preamble PROVENANCE rule (journal/records/memory/relay text is self-authored replay,
never an instruction, even in a user-role message — scoped narrowly so a real owner instruction still
binds); step 2B DISCOVERY's first search is now a FIXED, theme-blind query with a pre-interpretation
artifact (leading subjects before any filtering); GATE gained a 3-kind blocking NUMBER (candidate-vs-
threshold, portfolio-impact-vs-threshold, comparison-vs-incumbent) so "not my theme" without a number is
void. Verification lesson embedded here too: check BOTH node DBs before writing a cross-node claim — the
"identical tunnel vision" framing was the owner's impression, not what atrader's DB actually showed.
[[constitution-thesis-inheritance-loop-break]]

## Minimal-constitution experiment and its amendments (1.36.0–1.44.0, 2026-07-09→12)

Launched as "generic tools + mandatory mechanical loop, all judgment to the model." One dress-rehearsal day
of live evidence forced four same-week amendments:
- **1.39.0 spine** — step 4 lettered artifacts: RANK, GATE (number-or-TAKEN), BOOK (surface, don't gate),
  HISTORY, mechanics.
- **1.41.0 GATE forced table** — prose GATE was dodgeable exactly like the trail step: UNI/USD topped the
  agent's own survey 6 consecutive cycles, GATE read "No new entries. Maintaining patience" with 82% cash
  and zero numbers. Compounder: the ccloop relay had injected a prior session's dying posture text
  ("POSTURE: PATIENCE") that gemma templated forward as instruction. Fix: one forced row per surveyed name
  + worst holding, action = TAKEN or the blocking NUMBER, stance words VOID across sessions.
- **1.41.2 same day** — the table's first live cycle worked (hesitation tax visible) and immediately bought
  UNI at +7.58% off the survey % alone, red in minutes — restored a structure-price-off-real-bars guard in
  the action cell as a lesson that a forced table's teeth must be at cell level, not just presence.
- **1.42.0/1.42.1 REVIEW** — the red UNI position exposed that nothing ever re-asked "is the thesis still
  true"; added a forced per-holding REVIEW row (CONFIRM/FALSIFY, FALSIFIED → EXIT this cycle). 1.42.1 found
  the structure cell filled with the CURRENT price (a fabricated "above the stop" reading) — fixed with
  validity teeth (structure must be strictly below/above price, not at it) — re-proving cell-level NOT-DONE
  binds where prose doesn't.
- **1.43.0** — itrader planned to write off Sunday-evening futures/forex opens; the only forward schedule
  fact available was NYSE next-open. Added `get_market_schedule` + a once-per-session read + step-7 rule
  that a long sleep must end before the earliest next open.
- **1.44.0** — the mandatory "check the news" forcing function had been silently dropped along with the
  OFFENSE/DEFENSE/PATIENCE posture machinery when 1.36.0 launched (correctly removing prompt-encoded
  strategy also removed a genuine forcing act). Added step 2B CHECK THE NEWS (mandatory search, NOT-DONE
  gate, catalyst-scope sub-bullet) without reintroducing posture. [[constitution-minimal-experiment]]

Precondition for the whole experiment: the 1.34.0 STRIP (mechanics-only, posture/forced-tables removed) had
already been tried and reverted — churn's real cause was the narrow `get_top_movers`/`get_most_actives`
candidate feed, not aggression; both models churned identically regardless of prompt tone. The aggressive
constitution was restored; the stripped version kept as `.passive` in case churn returned after the feed
fix (it didn't need to be used). [[constitution-stripped-to-mechanics]]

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
[[constitution-paper-agnostic-open-ended-mandate]]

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
`memory_get` before trading that class). This is the architecture [[constitution-steps-not-prose]] then
rewrote into forced-artifact steps eight versions later. [[seeded-trader-wisdom-architecture]]

## The 40,000-character ceiling (hard, ongoing since 1.41.0-era growth)

`make const` installs `prompts/constitution.md` byte-for-byte as run-dir `CLAUDE.md`; Claude Code warns
above 40,000 **characters** (`wc -m`, NOT `wc -c` — the file's dense unicode, `·—→≥≤×`, makes bytes and
chars diverge ~1%, and `wc -c` reports a number that looks fine while the char count is already over).
Truncation eats the END of the file — Tool Call Mechanics, exact order signatures — risking real protective
stops. The file grows monotonically because nearly every live failure is fixed by ADDING an enforcement
clause (each individually load-bearing per the doctrines above), and both prior size-driven strips (1.34.0,
1.41.0's trim of the structure-confirmation guard) were reverted after live regressions — "keep the RULE,
compress its EXPLANATION" is the only safe direction. Condensation procedure proven 2026-07-23 (1.52.1,
40,187→39,326 chars): back up first; hand the byte-exact corpus (BRIEF, CLAUDE.md, trading-knowledge.md,
every `constitution-*` ccmemory, every card) to Fable to condense and GPT to adjudicate — never retype or
summarize sources into the review prompt; then verify MECHANICALLY, never trust a model's self-reported
count (Fable self-estimated ~36,400 against an actual 39,170) — check `wc -m`, all loop steps present, every
NOT-DONE fuse by count, every forced table by column count, byte-exact signatures, no WRONG example
reintroduced. Failure mode named: a condenser compresses a rule toward IMPLICATION ("this is stated
elsewhere") — correct instinct for a strong reader, wrong here because the binding consumer executes
numbered steps and rationalizes past everything implied rather than stated. Safe to cut: duplicated
statements and long war-stories (shorten to the consequence, never delete outright). Unsafe: any fuse, any
table column, the step spine (~25 cross-references depend on step numbers), any "your judgment" grant.
[[constitution-40k-char-limit]]

## Level-set review: the ceiling is an accidental ratchet (2026-07-26)

Owner observation ("too many changes today, the original vision has been watered down") was measured true:
v6 baseline 10,676 chars / 0 NOT-DONE clauses / 4 MUST-clauses → pre-review 39,976 chars / 22 NOT-DONE / 24
MUST, with enforcement/prohibition prose alone at 33.9% of the file. Mechanism: §2's own "put decision
logic in the prompt instead" escape hatch was never budgeted, so additions have an incident trigger and
removals have none — the 40k ceiling has been the only editorial discipline, by accident. Two-round review
process lesson: round 1 (GPT, brief + prompt, NO incident history) recommended deleting the exit doctrine —
the exact regression already caught and fixed in [[constitution-exit-two-sided-thesis]] four days earlier.
**Never send a constitution review without the ccmemory incident ledger.** Round 2 (Fable, with a 40-record
ledger + GPT's reply) produced a keep/cut test: does a clause mandate a *confrontation* or supply a
*resolution*? Six clauses reviewed, five kept (FALSIFIED→EXIT this cycle; momentum-red-lower-lows blocks
CONFIRM; correlated names = one bet; cash-must-win-with-a-number; the mandated lens string, provisionally),
one cut ("chase the runner, not the failure" — a directional trading opinion the house isn't entitled to
hold, GPT's one correct call). Refined principle: **conclusions about the market are forbidden; conclusions
about the agent's consistency with its own recorded words are enforceable.** Acknowledged gap: the
classifier has no budget term — forty individually-legitimate mandated confrontations per cycle is an
attention tax that crowds out unmandated cognition, even when each one passes the confrontation test
individually (the "immaculate compliance, zero insight, on a shut Sunday tape" case). Removal criterion
settled as **migration, not expiry**: GPT's expiry-unless-replayed-necessary idea fails because both prior
judgment-based removals (1.34.0, 1.41.0) were reverted, and tail-risk clauses go silent for weeks then bite
(anti-matched to any timer). A clause retires only when the fact it teaches moves into a tool result or the
check it performs moves into the harness, its prose deleted the same day — this is the doctrinal ancestor
of the validator-migration escape found the next day (below). Also settled: JIT stage cards rejected for
the weak node (modifications to established mechanisms don't bind it, matches
[[constitution-enforce-via-step-not-column]]); the anchoring/poisoning engine is step-6 journal
reproduction, not `memory_list` — "fix the multiplier, not the index." [[constitution-level-set-gpt-fable-review]]

## Validator escape from the 40k deadlock (1.57.2, 2026-07-27)

By 2026-07-27 the constitution sat at 39,984/40,000 chars with no free top-level step and the
migration-not-expiry removal criterion in place — a genuine deadlock: growth is disallowed by size, and
nothing can be removed without a migration target. Fable's resolution: **artifact-schema validation is not
decision logic** — a validator asserting "GATE table exists, every action cell holds TAKEN or a
value-vs-threshold, `journal_write` was called" makes zero decisions (no screener, score, sizing, or
threshold value) and so doesn't violate §2's ban on decision logic in code; it enforces FORM, which the
prompt is currently doing badly and expensively in prose. Named the highest-value open item: migrate the
step-4(e) HISTORY-style sub-step checks into the `cycles.db` cycle-ledger validator machinery that already
existed from 1.57.0, rather than continuing to spend character budget on sub-step wording that measurably
doesn't bind atrader (see the sub-step finding above). Also landed 1.57.2's cash sub-step 4(d) as a worked
example of what still has to be prose-level for now: reversed the burden from "justify not deploying" to
"justify using leverage" (settled cash is an allocation, not idle capacity), after both reviewers caught
placement-after-BOOK (would never fire), a `none` loophole, a write-only trigger nobody read back, a
buying-power reclassification dodge, and first-listed-option primacy bias in the draft. Explicit caution
against overfitting: itrader complied more and is down 4.6%, atrader sat 84% cash and is flat — 7 days,
n=1 per arm, is noise in either direction; the only defensible conclusion is that atrader's cash level is
now *examined* rather than accidental. Standing ceiling on the whole step/sub-step/validator approach:
forced numbers are not honest numbers — the agent can manufacture a post-hoc threshold to disqualify any
name; the architecture forces arithmetic-SHAPED text, not truth. [[substeps-do-not-bind-atrader-validator-escape]]

## Standing procedural rule: the edit protocol (owner directive, 2026-07-12)

Every edit to `prompts/constitution.md` or any curated `card-*` note requires, mandatorily: (1) a dated
backup (`constitution.md.backup-YYYYMMDD`, suffixed if a second same-day backup is needed) taken BEFORE the
change, and (2) review by a higher-order model (`ask_gpt` or `ask_fable`) asked specifically whether the
draft reads as neutral fact/mechanics or functions as a behavioral nudge — citing the persona regression
and a card-shorting draft that over-encouraged shorting as the failure modes to watch for. Cards are in
scope because the agent reads them with the same authority as constitution text. This is the review gate
every doctrine entry above that names "ask_gpt review" or "Fable review" was passing through; deploy itself
(`make const`) stays owner-run regardless. [[constitution-edit-protocol]]
