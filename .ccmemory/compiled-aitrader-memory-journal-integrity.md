---
name: compiled-aitrader-memory-journal-integrity
description: Journal/memory poisoning: memory.db settled record, self-authored notes as unaudited surface, dead intentions, trigger-placement rule.
metadata:
  type: project
tags: [compiled, memory, journal, intentions, aitrader]
---

Journal/memory subsystem integrity. Split from [[compiled-aitrader-infra-and-data-integrity-notes]]; siblings [[compiled-aitrader-market-data-feeds]], [[compiled-aitrader-research-corpus-index]].

## memory.db — the settled record (1.56.0) — `memory-settled-record-store`
Full detail: `docs/memory.md`. Design of record: `/src/wowbot/docs/memory.md` Layers 2-5 (status there "design — not yet built"; first build in either project).

Diagnosis (don't re-derive): "the models don't remember" is NOT missing retrieval — both agents search the journal constantly. The corpus poisons:

| | atrader | itrader |
|---|---|---|
| entries asserting a thesis | 217 | 389 |
| entries recording one was WRONG | 11 | 35 |
| `positions_of_record` rows | 4 (73 symbols traded) | 25 |

Step 6 makes every cycle reproduce every artifact in full, so one belief becomes dozens of documents. XRP: 61 entries restating "very strong momentum" while the position ran 5,270 -> 25,226 and went red. Retrieval returns twenty agreeing hits because they are copies; the store can't distinguish "I believed X five times" from "X was true five times."
Owner corrected me twice: "code encodes, the model only reads" is NOT the wowbot lesson. It says **"Code records, the model concludes"** and **"LLM proposes, code disposes"** — lessons are model-authored, code only gates and folds. Code-only design = scorecard not learner, re-creating the §2 inversion.

Shape: `memory.db` beside `journal.db`, rebuildable from the fills ledger. Reconciler = 15-min systemd timer outside the agent loop (encoding is not an agent decision; only retrieval is). Tools on the journal MCP (no 4th server — startup race): `recall(symbol)` (capped 8 items), `lesson_write` (gated), `intend`, `intentions_due`. Staleness = time + re-verification only; a regime term in code would be an opinion where §2 forbids one.

Traps, all found by TESTING not reading:
1. `transactions.reason` is not a label: holds the sync's factual exit label OR agent free prose. `re.search("stop")` read "EXIT on falsified mechanism, NOT on the stop" as a stop-out — 26 of itrader's 29 episodes misclassified. Match `STOP_LABELS` EXACTLY plus structural `sl_` / `_sl` order-ref check. Never substring-match a field that can hold prose.
2. Crypto dust: fees come out of the asset; closed position leaves 199.759999999 of 200; exact-zero leaves every crypto episode open forever. `DUST_FRACTION = 0.01` of the episode's own peak; dust closures COUNTED and reported (28 of 130), never silently folded.
3. A settled decision appears in EVERY later recall, so "file a lesson when recall shows a settled decision" fires every cycle forever. Fixed in the GATE: a second lesson citing exactly the same decisions on the same scope is refused.
4. The same held-off condition qualifies every cycle -> duplicate intentions each with own 3 fires. `intention_add` returns the identical live row.
3 and 4 came from the gpt-5.6-sol review of the constitution diff; same class: an instruction true every cycle will be obeyed every cycle. Cap in code, not prose.

Backfill 2026-07-26 (both live ledgers):

| | atrader | itrader |
|---|---|---|
| fills -> episodes | 735 -> 130 (7 open, 28 dust) | 93 -> 29 (1 open) |
| succeeded / failed / abandoned | 29 / 53 / 41 | 4 / 7 / 17 |
| decision id from a real client tag | 72 of 130 | 28 of 29 |
| expectation pre-registered / observed / none | 3 / 52 / 75 | 3 / 7 / 19 |

151 settled decisions vs 46 journal entries that ever mentioned being wrong. Weak spot: only 6 entries across ~830 fills had a PRE-REGISTERED invalidation; the rest reconstructed from the stop that fired (impossible for a still-open position) — a prompt problem, argument for the step-4(e) hook.
Constitution cost: 39,302 -> 39,976 chars; 24 left under the 40,000 ceiling (`constitution-40k-char-limit`); paid by cutting two restatements (retry-burst rule stated twice; stop-386 anecdote). Backup `constitution.md.backup-20260726-prememory`. Next addition needs a real cut. Cutting the anecdote ate a newline and merged two step-5 bullets — check `wc -m` AND rendered bullet structure after any cut.
Owner still has to deploy ([[deploys-are-owner-run]]) and add `aitrader-memory.{service,timer}` to the Makefile unit list (not edited: never touch the Makefile unbidden). `install.sh` already wired.

## Agent-authored notes are unaudited surface (2026-07-26) — `agent-authored-notes-are-unaudited-surface`
Both behaviour problems that day traced to a note the AGENT wrote about itself, held as settled fact:

| note (itrader run-dir `.ccmemory/`) | caused |
|---|---|
| `rank-the-complex-not-the-universe` | Concluded universe survey is "not a search for the trade... noise-detection, not idea-generation"; trade found by ranking a named peer complex — complex named by the NEWS. 3 weeks of energy, 51 of 78 fills in oil. Written day 23 of agent's life. |
| `wait-until-ceiling-is-four-hours` | Asserted ceiling between 4h and 5h on `wait_until`/`wait_seconds`; agent chained 2-4h hops across a shut weekend: 22 wakes, 177,692 journal chars, zero tradeable instruments Fri 22:00Z -> Sun 18:44Z. |

Wait ceiling was a REBOOT: note's own row "~5h wait scheduled 2026-07-25T10:31Z; session woke via ccloop relay at 11:25Z (~54 min in)"; `last -x reboot`: Sat Jul 25 06:24 CDT = 11:24Z, one minute apart. Self-refuting: a 4-5h duration ceiling can't end a wait 54 min in. "12h died twice" rows equally unsafe — Jul 23-24 had four host reboots; owner interrupts and `systemctl restart` end waits identically. No cap in code: `wait_until` has none; `wait_seconds` clamps only a FLOOR (`WAKE_FLOOR_SECONDS`, default 5); `_sleep_until` chunks at 1s and emits `report_progress` every 60s, which fixed the one real limit (client ~1800s idle-abort, `scheduler-wait-1800s-progress-heartbeat`). Retracted in place 2026-07-26 (same filename so wikilinks resolve — convention from `constitution-trail-forced-table-9e`); backup `wait-until-ceiling-is-four-hours.md.backup-20260726-retraction`.
Class: constitution gets a backup, higher-order review, char count, 40-record incident ledger; agent-authored notes get none and are read FIRST every session via `memory_list`. Fable named harness-injected strings (ccloop criteria echo, relay seed) as an unaudited prompt surface; agent notes are a third, with a 2-for-2 wrong-steering record. Session-start step A says "Treat any recorded 'bug'/'constraint' as a hypothesis to re-verify live, never settled fact" — the agent cited the wait note as settled fact in journal entry 652 anyway: that instruction does not bind (data point on prose enforcement).
Before recording an infrastructure limit: (1) `last -x reboot` for the window; (2) owner interrupt / deploy restart?; (3) does the limit exist in SOURCE? A constraint only in a note is a hypothesis.
Retracting the note doesn't deliver a 2-day sleep: a blocked in-session MCP wait is coupled to the host staying up; reboot/deploy/interrupt relays the session. Robust fix = harness-sleep (write wake time, EXIT, systemd relaunches) — fights ccloop's never-stop premise, unbuilt. See `aitrader-deployment-topology`.
Tooling: `memory_write` fails `TypeError: sequence item N: expected str instance, datetime.date found` on a bare-date tag (`2026-07-26`; YAML coerces) — quote it or omit.

## price_through and session_open intentions never fire — OPEN — `intentions-never-fire-price-through-session-open`
Found 2026-09-21 watching the live agent after a deploy. `intentions_due()` (called every cycle at step 1) returned **363,018 chars**, overflowing the tool-result limit on every call in every session back to at least 18 Sep. Payload was the `waiting` list: 132 intentions, 0 due, 0 ever fired, oldest 27 Jul, median text 2,345 chars.
Fixed 1.75.0 by bounding payload like `journal_read`'s `cap_entries`: `due` whole; `waiting` as index (newest first, text cut to 180 chars, max 40) with `waiting_total` / `waiting_omitted` / `waiting_oldest` always reported and `recall(symbol)` for full text. Real-data: 348,751 -> 15,384 chars. `tests/intentions_due_bounded.py`.
Cause STILL OPEN: journal server evaluates only `at_time`. No quote feed, no calendar. `price_through` (91 of 132) evaluated by nothing (string appears 4x in repo: enum, schema comment, docstring, note saying it's not evaluated). `session_open` (41 of 132) punted to the agent though a pure clock fact. Neither can fire, never reach `max_fires`, agent never sets `expires_at` -> accumulate forever. The index bounds what the agent READS, not what the store HOLDS.
Fix locations: `session_open` -> scheduler MCP (has market calendar); `price_through` -> broker MCP beside `thesis_check` (only process with a live feed; three-valued `met`/`unmet`/`cannot_evaluate`) — reuse, don't write a second evaluator. Until then every "I'll act when X crosses Y" via `intend()` is a note nothing delivers. Related: [[compiled-decision-loop-hardening]].

## A trigger placed after the decision it informs is not a trigger — `obligations-must-fire-before-the-decision-they-inform`
Same design error twice in one release, hours apart, second right after fixing the first.
- Instance 1 `own_record`: `own_record.attach()` hangs the record off a placed order's result; its docstring: "This runs AFTER the order is away." Informs the NEXT decision, not the current one. Caught pre-ship by reading all three call sites (all `place_*` tools) rather than trusting that step 4(f) had been "migrated into code". Fixed with `attach_to_bars()` — bars are called FIRST.
- Instance 2 the shape read (1.67.0 -> 1.68.0): shape requirement was in step 4's TAKEN cell, firing only on opening a position. Shape decides WHETHER to enter. Evidence misread: itrader post-deploy flat, all cash, cycling normally, zero `measure` calls, zero `fit_line` calls, zero rows in `theses` — reported as "expected, waiting for an entry." It wasn't. Owner: *"You don't need to hold an open position for pattern detection."* Moved to **4(b) RANK**, every cycle.
Check: WHEN does this fire relative to the decision it informs? Fires every cycle unconditionally: steps 0-3, 3A, 4(a) REVIEW, 4(b) RANK; every cycle per surveyed name: 4(c) GATE; only when entering: TAKEN cell; only after an order is away: anything on a `place_*` result. Selection-informing facts belong in the first two rows. Tell: zero usage of a new mechanism is a placement question before a compliance question — a flat book can't trip an entry-gated artifact, ever.
Related: [[risk-arithmetic-is-infra-calculator-test]].
