---
name: memory-settled-record-store
description: 1.56.0: memory.db (episodes/decisions/evidence/lessons/intentions) — the journal poisons because it holds 217 claims and 11 settlements; 151 decision…
metadata:
  type: project
tags: [memory, 1.56.0, wowbot, journal, poisoning, lessons, intentions, recall, reconciler]
---

# memory.db — the settled record (1.56.0)

Full detail: `docs/memory.md`. Design of record: `/src/wowbot/docs/memory.md`
Layers 2–5 (status there: "design — not yet built" — this is the first build of
it in either project).

## The diagnosis that matters (don't re-derive it)

"The models don't remember" is NOT missing retrieval — **both agents search the
journal constantly**. The corpus is the problem:

| | atrader | itrader |
|---|---|---|
| entries asserting a thesis | 217 | 389 |
| entries recording one was WRONG | 11 | 35 |
| `positions_of_record` rows | 4 (73 symbols traded) | 25 |

Step 6 makes every cycle reproduce every artifact in full, so **one belief
becomes dozens of documents**. XRP: 61 entries restating "very strong momentum"
while the position ran 5,270 → 25,226 and went red. Retrieval returns twenty
hits that agree *because they are copies*. The store cannot distinguish **"I
believed X five times" from "X was true five times."** That is the poisoning.

Corollary the owner had to correct me on twice: "code encodes, the model only
reads" is NOT the lesson of the wowbot doc. That doc says **"Code records, the
model concludes"** and **"LLM proposes, code disposes"** — lessons are
model-authored, code only gates and folds. A code-only design builds a
scorecard, not a learner, and re-creates the §2 inversion from the other side.

## Shape

`memory.db` beside `journal.db`, rebuildable from the fills ledger. Reconciler is
a **15-min systemd timer, outside the agent loop** — encoding is not a decision
the agent makes; only retrieval is. Tools on the journal MCP (no 4th server —
startup race): `recall(symbol)` (capped 8 items), `lesson_write` (gated),
`intend`, `intentions_due`.

Staleness = **time + re-verification only**. Markets have no server epoch and a
regime term in code would be an opinion where §2 forbids one.

## Traps — all four found by TESTING, none by reading

1. **`transactions.reason` is not a label.** It holds the sync's factual exit
   label OR the agent's free prose. `re.search("stop")` read *"EXIT on falsified
   mechanism, NOT on the stop"* as a stop-out — **26 of itrader's 29 episodes
   misclassified**. Match `STOP_LABELS` EXACTLY, plus the structural `sl_` /
   `_sl` order-ref check. Never substring-match a field that can hold prose.
2. **Crypto dust.** Fees come out of the asset, so a closed position leaves
   199.759999999 of 200 and exact-zero leaves every crypto episode open forever.
   `DUST_FRACTION = 0.01` of the episode's own peak, and dust closures are
   COUNTED and reported (28 of 130), never silently folded.
3. **A settled decision appears in EVERY later recall** — so "file a lesson when
   recall shows a settled decision" fires every cycle forever. Fixed in the GATE:
   a second lesson citing exactly the same decisions on the same scope is
   refused. Prompt wording could not have fixed this.
4. **The same held-off condition qualifies every cycle** → duplicate intentions,
   each with its own 3 fires. `intention_add` returns the identical live row.

3 and 4 came from the gpt-5.6-sol review of the constitution diff. Both are the
same class: *an instruction that is true every cycle will be obeyed every cycle.*
Cap it in code, not in prose.

## Backfill (2026-07-26, both live ledgers)

| | atrader | itrader |
|---|---|---|
| fills → episodes | 735 → 130 (7 open, 28 dust) | 93 → 29 (1 open) |
| succeeded / failed / abandoned | 29 / 53 / 41 | 4 / 7 / 17 |
| decision id from a real client tag | 72 of 130 | 28 of 29 |
| expectation pre-registered / observed / none | 3 / 52 / 75 | 3 / 7 / 19 |

**151 settled decisions** vs 46 journal entries that ever mentioned being wrong.

**The honest weak spot:** only 6 entries across ~830 fills had a PRE-REGISTERED
invalidation. The rest were reconstructed from the stop that fired — impossible
for a still-open position. That is a prompt problem, and the argument for the
step-4(e) hook.

## Constitution cost

39,302 → 39,976 chars; **24 left** under the 40,000 ceiling
([[constitution-40k-char-limit]]). Paid by cutting two restatements (the
retry-burst rule stated twice; the stop-386 anecdote). Backup
`constitution.md.backup-20260726-prememory`. **The next addition needs a real
cut, not a trim.**

Watch for: cutting the anecdote ate the newline before the next bullet and merged
two step-5 bullets — check `wc -m` AND the rendered bullet structure after any cut.

## Owner still has to
Deploy ([[deploys-are-owner-run]]), and add `aitrader-memory.{service,timer}` to
the **Makefile** unit list — not edited here (standing rule: never touch the
Makefile unbidden). `install.sh` is already wired.
