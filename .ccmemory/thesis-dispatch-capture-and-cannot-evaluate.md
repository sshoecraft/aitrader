---
name: thesis-dispatch-capture-and-cannot-evaluate
description: 1.58.0/1.59.0: obligations that don't bind in prose become tool-result facts + schema fields; cannot_evaluate is a first-class state and two bugs pro…
metadata:
  type: project
tags: [thesis, own-record, dispatch-capture, cannot-evaluate, tool-result-binds, churn, 1.59.0]
---

# Dispatch capture + `cannot_evaluate` (1.58.0, 1.59.0)

Full detail: `docs/thesis.md`. Built after the owner's judgement that the system
"blows ass chunks at trading" and had lost money **on Opus 5** — so the model was
never the variable.

## The move that generalizes

An obligation the prompt cannot enforce becomes **a fact in the tool result, or a
field on the schema**. Two instances, both shipped:

| obligation | prose result | now |
|---|---|---|
| check your history before an entry (4f, own sub-step, forced artifact) | **24 `place_*` calls, 1 `transactions_read`** over 40 cycles | `own_record` returned BY `place_*` — fills, stop-out counters, this price vs the last opposite fill |
| pre-register an invalidation (4c AND step 6) | **5 rows / ~13,000 fills** | `invalidation=` argument on the entry tools, written to `theses` at dispatch |

This is the same retirement path every constitution clause has ever taken. **The
prompt did not move at all** — `wc -m` unchanged. Anything deliverable in a
return payload of a call the loop already mandates costs zero characters.

`place_bracket_order` defaults invalidation to its own `stop_loss` and objective
to its own `take_profit`, so a bracket records where it is wrong with **no extra
argument**. Free compliance on the path that already exists.

## `cannot_evaluate` is not a nicety — two bugs proved it

Three-valued (`met` / `unmet` / `cannot_evaluate`), Kleene composition, and a
missing world key NEVER defaults. `intent`'s evaluator coerces an absent key to
`0`, which would make an absent price satisfy `price <= 47.80` and manufacture an
invalidation out of a feed outage.

Both bugs below were caught by tests, not review, and both would have looked
healthy in production:

1. **An unreadable invalidation was rescued by a readable objective.** The first
   draft used `for/else` over (invalidation, objective) and reported `intact`
   when the invalidation returned `cannot_evaluate` but the objective merely
   wasn't met. An unchecked stop reported as fine — the precise failure the layer
   exists to prevent. **Failure must be decided first and on its own.**
2. **`parse_asset_type` did not exist where `thesis.py` imported it from** (it
   was local to `broker_server.py`, not in `asset_types`). Every live check would
   have returned `cannot_evaluate` while every isolated test passed. Moved to
   `aitrader/asset_types.py`.

## Non-obvious design points

- **Key on `client_tag`, never on symbol.** `positions_of_record` is PK'd on
  symbol and upserted, so it structurally cannot survive a re-entry or a close.
- **`UNIQUE (thesis_id, kind, bar_t)`** makes a completed bar fire a condition at
  most once, so re-running the evaluator converges instead of re-firing.
- **A still-forming bar is not a close.** Same fabrication class as the
  stale-`dailyBar` bug (`snapshot-csv-stale-dailybar-rollover-fix`).
- **`now` is a parameter, not a wall-clock read** — it decides which bars count
  as closed. A test asserting a "forming" bar was ignored FAILED because the real
  clock had moved past it.
- **`setup` is grouped by, never parsed.** Normalized mechanically only (casefold,
  collapse non-alphanumerics); no fuzzy matching, because deciding `asc` means
  `ascending` is a judgement. Heeds aimemory's own scar: *a model-authored
  identifier cannot be load-bearing.* Evidence joins on `client_tag`, so a
  drifting vocabulary costs grouping and never data.
- **Naming a setup pays it back with its own record for that name**, in the same
  result. That is the entire incentive to name one, and it is endogenous — no
  prompt text.
- **`unfilled` is a first-class outcome.** The WIF case (6 orders, 0 fills, booked
  at 18.3% of equity) is why.

## Where the check had to live

`thesis_check` is on the **broker** MCP because it is the only process holding a
feed. That is exactly why `price_through` intentions were evaluated by nothing:
the string appears 4× in the repo — the enum, a schema comment, a docstring, and
a note explaining it is not evaluated.

## Verified

93+ checks across `tests/{own_record,thesis_eval,thesis_lifecycle,thesis_settle,thesis_check}.py`.
The load-bearing one writes a thesis in one process and evaluates it **from a
separate python3 interpreter**, because relays and reboots are the normal case.

## Open

Sleep-time evaluation has no runner. `check_open(broker, conn, now=)` is shaped
for a timer or the dashboard API's existing connection; neither is wired, so a
level breaking mid-sleep is seen at the next wake's price, not the breach price.
NOT deployed — [[deploys-are-owner-run]].
