---
name: compiled-survey-rank-gate-pipeline
description: History of the rank_instruments/GATE candidate pipeline: mandatory floored lenses, GATE completeness, perf caching, liquidity surfacing, universe war…
metadata:
  type: project
tags: [compiled, rank-instruments, gate, survey, universe, constitution]
---

# The survey → rank_instruments → GATE candidate pipeline

How the agent narrows the tradeable universe into a candidate list, and the
defect history behind it, 1.38.0 → 1.70.1.

## 1.38.0 — rank_instruments created

gemma's sandbox ranking step failed continuously: its tool-call parser mangles
long quoted `python3 -c` strings (unterminated f-strings, malformed JSON), so
"rank the CSV yourself" collapsed exactly where the weak model needed it most.
A tool call with short scalar args is immune. `rank_instruments` ranks the
whole-tape snapshot CSV by a raw fact (`pct_1d`, `pct_intraday`, `gap_pct`,
`rel_vol`, `range_pos`, `direction=down` for shorts) at parameters the agent
chooses per call — no house defaults beyond `n`/`exclude_held`, no pre-picked
list. Deliberately not named `get_top_movers` (the removed vendor tool it
replaces) since that name preaches chasing a completed move. §2/§8 boundary:
fact-ranking is infra, edge-scoring is not. [[rank-instruments-tool]]

## 1.49.0 — the floored pass was optional prose, so it never ran

atrader (gemma) made exactly one `rank_instruments` call per open type per
cycle, always floorless (`min_price=0, min_volume=0, n=3`) — on a ~13k-name
stock tape that's penny/warrant noise almost every time, correctly PASSed as
junk, and stocks were never looked at again that cycle. The constitution's
step 3(b) only *forced* the floorless call; applying a floor after was
prose ("you may apply..."), so the weaker model never exercised it. itrader
(opus) never had this problem — it never calls the tool at all, writing its
own ad hoc floored/multi-lens pandas cut every cycle.

Fix, two parts: `lenses=` param (`broker_server.py` 0.9.2→0.10.0) — a flat
comma-string of `"<by>[:<direction>]"`, deliberately flat scalars not nested
objects, runs the filter pass once and sorts per lens; and constitution step
3(c), a new MANDATORY floored/multi-lens call with `min_price`/`min_volume`
where at least one must be `>0` (both-0 satisfies "multi-lens" in letter but
not "floored" — closed as a loophole). `ask_gpt` review caught the (b)/(c)
contradiction, the both-floors-0 loophole, and unbounded `n` before landing.
[[rank-instruments-lenses-and-forced-floor]]

## 1.49.1 — GATE completeness had the same forcing gap, one level downstream

Immediately after 1.49.0 deployed: survey correctly surfaced 13 unique stock
names via the new lenses, but GATE (which has always required one row per
surfaced name) wrote only 4. Same shape as the 1.49.0 bug: GATE's
*existence* is a forced step, but its *completeness* was enforced only by
prose ("a name with no row = step 4 NOT DONE") — nothing mechanical to check
the row count against. Owner's framing: the step that does GATE should be
told the GATE count must equal the movers count.

Fix: `_rank_multi_lens` returns `unique_movers` (distinct symbol count across
all requested lenses, using data already in hand); step 4(c) requires GATE
row count for the floored-cut set to equal it. `ask_gpt` review rejected a
first-draft escape hatch ("name your collapses" — same sector/driver → one
row) as directly undermining the fix. Framed explicitly as a test of two
live hypotheses — forcing gap (a hard checkable number fixes completeness)
vs capability ceiling (the model can't enumerate >~5-10 items regardless) —
to be settled against atrader's next cycle, not assumed. This is also the
general lesson this pipeline keeps re-teaching: **a soft prose clause folded
into an existing step is what the weak model skips; its own forced sub-step
with a mechanical check is what it follows.** [[gate-completeness-unique-movers-count]]

## 1.49.4 — rank_instruments' held-exclusion was re-fetching broker state every call

itrader's `rank_instruments` calls were taking 3-9s on ~21% of calls
(typical ~0.1s). Two independent causes: host contention (25+ qemu VMs +
vLLM workers on the box, resolved by the owner, not aitrader's to fix), and
a real code bug — `exclude_held` called `broker().get_positions()` fresh on
every invocation instead of once per cycle. IBKR's `get_positions()` falls
into a `recover_portfolio()` retry (up to 5×1s) whenever gross position
value crosses $1000 and the portfolio cache looks stale; itrader held ~$40k
so that gate was live on every ranking call (Alpaca's REST-only
`get_positions()` never showed this, which is why atrader didn't hit it).

Fix: a 60s-TTL cache (`_held_symbols()`) scoped ONLY to `rank_instruments`'
two internal call sites — the safety-critical `get_positions` MCP tool used
by RECONCILE/fill-confirmation was deliberately left untouched and always
calls live. A minute-stale held-set can only affect whether an already-held
name also shows up as a ranking candidate, never an order or position
record. [[rank-instruments-exclude-held-cached]]

## 1.54.3 — GATE showed the disqualifying number and took the trade anyway

A WIF/USD GATE row carried `$3,657.76` (the pair's *entire* day of Alpaca
venue volume) beside a ~$4,960 order — 1.4x the whole day's liquidity. Six
orders, zero fills, hours at `new`; the journal booked the position and a
"planned" stop the broker had actually rejected 3x as a wash trade. Cause:
step 3 ranks by percent move, and on crypto the biggest percent movers are
the thinnest pairs — floors satisfying "at least one > 0" (`min_price=0.01,
min_volume=1`) filter nothing, same distortion as the stock-side warrant
problem below but selecting for pairs the venue can't fill.

Fix pattern: SURFACE, never GATE — a TAKEN cell must carry gross order
notional beside the survey row's traded notional (`current|prev`,
`venue|consolidated`), no ratio, no pass/fail threshold; sizing judgment
stays the agent's. Review lesson worth keeping generally: **before adding
any NOT-DONE completion clause, enumerate every way its required input can
be absent and give each an explicit terminal state** — this was the second
consecutive constitution edit where a new completion invariant deadlocked
against a data case (here, `$nan` notional) that existed elsewhere in the
same cycle's data. Still open (infra, not prompt): unfilled orders get
booked as positions because `orders_of_record` is written before placement
and never updated from confirmed fills. [[gate-order-size-vs-traded-notional]]

## 1.70.0 — the stock universe was mostly warrants, rights and SPAC units

Owner: "there's not a single other stock worth buying? None?" Across nine
cycles, 34 stock `rank_instruments` calls returned 48 distinct symbols; about
half were warrants/rights/SPAC units trading a few thousand dollars a day.
Only five were real companies engaged with bars/measure that day. Cause:
Alpaca files warrants, rights and units under `us_equity`, so
`get_tradeable_assets(STOCK)` fed ~860 of them into the universe, and the
constitution's mandatory floorless `pct_1d` call is by construction a
ranking of exactly that junk. Fixed by classifying equity kind
(`asset_types.equity_kind`/`partition_equities`) with name-first,
suffix-backstop rules — 5th-letter W/U are reliable signals but "unit" and
"right" appear in real security names (limited-partner units, depositary
shares) and need name-pattern exceptions. Two causes named but NOT fixed
here: the mandated floored lenses are all mover lenses, so `day_notional`
returns the same megacaps every cycle and an ordinary steady climber never
reaches GATE (owner undecided); and 5/34 calls errored on malformed tool
args, unaddressed. [[stock-universe-carried-warrants-rights-units]]

## 1.70.1 — the multi-horizon columns (ret20/pos52/atr_pct/sector) never existed

Found while deciding whether to widen survey lenses: the columns the
constitution had been offering the agent as lenses "that work on a shut
tape" had never once reached `snapshots_stock.csv`, for six weeks, silently.
Two stacked defects: `bin/aitrader-universe` constructed
`BrokerRouter(settings())` (a Settings object where the router wants a
broker) — every nightly timer run crashed since install, and a systemd timer
unit's failure goes to the journal and nowhere else; and, found only by
running the fixed runner live against a scratch db, `refresh_type` keyed
rows by `str(asset_type)` (`"AssetType.STOCK"`) while the survey reader asks
for `"stock"` — fixing the first defect alone would have yielded a full db
still invisible to the survey. The join being additive by design ("a node
that never ran the job is unaffected") is exactly why absence looked like a
fresh node rather than a failure. Lesson: **an additive/optional data path
needs a positive liveness check at the consumer** (do the columns exist in
the CSV the survey reads), not just "the producer exited 0". Also: a timer
script needing a broker must go through `aitrader.mcp.broker_server.broker()`,
never construct a router by hand — `tests/installer_coverage.py` now refuses
a `bin/` script that does. [[universe-stats-never-ran-two-silent-defects]]

## Recurring failure modes across this arc

- **Forcing gap.** A rule stated as prose inside an existing step
  ("you may...", "must equal...") is not enforced — the agent needs its own
  forced sub-step with a mechanical, checkable number. Hit at 1.49.0 (floor
  application) and 1.49.1 (GATE row count), independently converged on by
  the owner and `ask_gpt` review both times.
- **Percent-move ranking self-selects for junk.** Floorless or
  weakly-floored `pct_1d`-like ranking surfaces whatever has the least
  float/volume behind it — penny warrants on stocks (1.70.0), the thinnest
  pairs on crypto (1.54.3). A floor that technically satisfies "at least
  one > 0" without materially filtering anything reproduces the same
  failure with different symbols.
- **Additive designs hide silent failures.** Both the universe_stats timer
  crash and (structurally) the untouched `get_positions` safety path show
  the same shape in opposite directions: verify liveness at the consumer,
  and don't let a "safe by construction" argument substitute for an actual
  check.
- **Constitution edits get an adversarial review before landing.** Every fix
  in this arc that touched `constitution.md` went through `ask_gpt` review
  first, and every single time it caught a real defect in the first draft
  (contradictions, loopholes, unreachable completion states, escape
  hatches) before deploy.
