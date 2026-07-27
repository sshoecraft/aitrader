# Cycle ledger — the mechanical record of what the tools did

`aitrader/cycle_db.py` · `aitrader/cycle_ledger.py` · `aitrader/cycle_validate.py`
· `bin/aitrader-cycle-ledger` · `systemd/aitrader-cycle-ledger.{service,timer}`

## Why it exists

The agent used to prove that infrastructure happened by **transcribing it**. Step
6 required reproducing every artifact in full into the journal, so each cycle's
tool output was written twice:

1. **into the in-cycle tables** (steps 3/4) — reading a value off the tool result
   is how the agent *looks*, and it is the anti-confabulation mechanism. Given a
   prose HISTORY line instead, gemma once wrote "no recent activity" from memory,
   falsely, and bought more BTC on the fabricated line. **This copy stays.**
2. **into the journal body** — pure transcription, and the journal-poisoning
   engine. Measured on the live DBs: **217 thesis assertions against 11 records of
   being wrong**; XRP appearing in 61 entries restating one belief. A store like
   that cannot distinguish "I believed X five times" from "X was true five times".

This subsystem generates the second copy mechanically. The harness already
observes every tool call; recording it is storage, not cognition. The journal then
carries only what the tools cannot produce: interpretation, thesis, invalidation,
verdicts and their reasons.

## The boundary (CLAUDE.md §2)

Code may **record, count and surface**. Nothing here ranks an instrument, scores a
decision, judges whether a cycle was any good, or can refuse anything.

- `ok` records whether the **tool** errored — not whether the call was wise.
- A cycle with no returned wait is recorded as **open**, not as a failure.
- The validator checks **events**, never cognition: not whether a thesis was
  falsified, whether a blocking number was persuasive, whether a swing point was
  real, or whether an exit should have happened. Encoding any of those would
  rebuild the inversion this project rejects, just inside a parser.
- The validator **gates nothing**. Same posture as the transactions ledger:
  surface, never gate.

## Model

| table | one row per |
|---|---|
| `cycles` | a wake — session, start, the RETURNED wait that closed it, `waited_seconds`, and the `journal_id` that joins it to its entry |
| `cycle_events` | a tool call — `tool`, `source` (mcp\|native), `args`, `ok`, and `facts` lifted from the result |

**Cycle boundary** is the constitution's own: a cycle starts at the first call
after a returned wait (or at session start) and ends when a `wait_*` tool
**returns**. An errored or aborted wait does not close it — that unclosed row *is*
the observable behind `atrader-announces-sleep-without-emitting-wait-call`.

**`source` matters.** `ToolSearch`, `Bash` and friends are harness actions, not
loop steps. Without this column a validator asking "was `broker_status` the
cycle's first call" is tripped by the schema-loading `ToolSearch` that
necessarily precedes it — which is exactly what happened on the first backtest
and produced a bogus 50% failure rate.

## Operational notes

- **Separate DB** (`cycles.db`), like `memory.db`: rebuildable from the
  transcripts, so it can be dropped and re-derived without touching the diary, and
  its timer never writes a database the journal MCP and dashboard API hold open
  (memory `live-journal-db-edit-in-place`).
- **Idempotent and resumable.** Re-reading a transcript converges; a partially
  read session resumes at the ordinal it stopped on. Verified: an incrementally
  built ledger is byte-identical to a single-pass build.
- Resume carries the *open* cycle's index, start, journal id and event count
  forward. Reusing a **closed** cycle's index would silently overwrite it — that
  bug existed and was caught in testing.
- Runs on a 5-minute timer, deliberately finer than the agent's cadence, so the
  ledger is current when a human opens the dashboard mid-cycle.

## Validator checks

`ready_first` · `reconcile_read` · `survey_calls` (2×T ranking calls for T types
with a path) · `journaled` (exactly once) · `wait_returned` · `orders_tagged`.
`None` means not applicable (no order placed ⇒ `orders_tagged` cannot fail).

`next_required_action()` returns **one positive line** naming the next mechanical
action, for the harness hook — never a prohibition and never a list, because weak
models template off the last example they saw
(`constitution-no-malformed-tool-examples`).

## Backtest

Over 655 real cycles (87 sessions, 8,835 tool calls) the validator independently
reproduced three separately hand-diagnosed incidents: missing `journal_write`
(`journal-write-step6-never-named-tool`), announced-but-uncalled waits
(`step7-wake-never-named-wait-tool`), and the single-floorless-ranking-call miss
(`rank-instruments-lenses-and-forced-floor`). Those rates are **historical
aggregates spanning periods before each fix was deployed** — they are evidence the
checks detect the right things, not a current health reading.

## Usage

```
aitrader-cycle-ledger                      # one pass
aitrader-cycle-ledger --stats              # + the store's shape
aitrader-cycle-ledger --validate 200       # + obligation pass rates
aitrader-cycle-ledger --run-dir D --cycles P --home H    # operate on copies
```

## Open work

- Feed `next_required_action()` into ccloop's `PostToolUse`/`Stop` hook.
- Use the pass rates as the clause registry's telemetry: a clause whose observable
  never fails on **either** node for weeks is a migration candidate — the only
  removal criterion that does not require waiting for a loss.
- Migrate the three prose-only fuses (CLAUDE.md §3) into checks here.
