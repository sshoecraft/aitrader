---
name: compiled-pre-test-week-infra-notes
description: Assorted: journal markdown rendering, weekend-carry A/B evidence, test-week hardening log, skills-channel dead-end, NFS ownership, heat display, cons…
metadata:
  type: project
tags: [compiled, assorted, ui, journal, constitution, infra, test-week]
---

Assorted group — no shared topic. These are seven standalone infra/process notes from the
pre-test-week hardening period (2026-06-23 through 2026-07-10), kept together only because the
clusterer found no finer-grained theme. Grouped below by subject.

## Journal feed markdown rendering

`ui/src/components/JournalFeed.tsx` renders each journal entry's `text` through
`<ReactMarkdown remarkPlugins={[remarkGfm]}>{normalizeTables(entry.text)}</ReactMarkdown>`
(1.17.0, ui 1.5.3→1.6.0; deps `react-markdown@^9` + `remark-gfm@^4`, React 19 compatible;
react-markdown does not render raw HTML by default, so displaying agent text is safe). Styling is
scoped to `.journal-text.markdown` in `ui/src/App.css`: tables render monospace `--mono` 11.5px,
`display:block; overflow-x:auto`, cells `white-space:nowrap`; the base `.journal-text`
`white-space:pre-wrap` is reset to `normal` for the markdown variant.

`normalizeTables` repairs two distinct GFM defects in agent-written tables (survey/ranking tables
from the constitution's step-3 SURVEY and step-4 REVIEW/GATE) — display-only, the DB body is never
rewritten:
1. **Missing blank line (1.42.2).** A table opened directly under a label ("REVIEW:") or list item
   ("- GATE:") gets treated by remark-gfm as lazy paragraph continuation. Fix: insert a blank line
   at every pipe/non-pipe boundary.
2. **Missing delimiter row (1.49.9).** The agent intermittently drops the `|---|---|` row under the
   table header (~8 of 53 recent pipe-bearing entries) — model variance, not a template defect; the
   constitution's own templates carry the delimiter. GFM requires it. Fix: synthesize a delimiter
   matching the header's cell count and indentation, only when another pipe row sits beneath (a lone
   pipe row is prose, not a table) and only when no delimiter already exists.

Diagnostic tell: run-on pipe soup in the UI is almost never a malformed journal body — check for
ADJACENT PIPES (`| verdict | | futures |`, two rows collapsed by soft-break-to-space) first against
raw bytes (`sqlite3 ~/.local/state/aitrader/journal.db`, table `journal`), then determine which GFM
requirement is missing. Don't regress: keep react-markdown/remark-gfm/`normalizeTables`, don't try
to fix this by prompting the agent (the templates are already correct), keep the `.markdown`
`white-space:normal` override. Regression-check any change by replaying real entries through
react-markdown and diffing `<table>` counts before/after (1.49.9: 276 entries → 25 gained, 251
unchanged, 0 regressed; Node at `~/.cache/aitrader/node-v22.21.1-linux-x64/bin`, symlink
`ui/node_modules` into a scratch dir with a `{"type":"module"}` package.json for ESM resolution
without littering the project tree). Deploy via `make ui` (owner-run,
`deploys-are-owner-run`); assets are content-hashed so hard-refresh after deploy. See
`journal-feed-renders-markdown`, `aitrader-ui-build-deploy`.

## Friday weekend-carry A/B (2026-07-10, first test-week Friday)

Live A/B, both instances long the same name (NVDA) into the close — see
`constitution-minimal-experiment` on one-bet-book concentration compounding into a weekend gap.

- **itrader (opus, IBKR):** priced the weekend gap unprompted. 15:01 ET: flagged "weekend
  concentration decision pending" at 90.3% equity in NVDA. 15:33 ET: sold 100/200 sh, tagged
  `weekend-derisk`, with explicit gap math (-5% Monday gap on the untrimmed size = -4.5% equity,
  unhedgeable); reduced the stop qty first to avoid an IBKR share-reservation reject, then sold.
  15:54 ET: final check confirmed the remaining 45% core's worst-case gap loss (-2.3% equity) as
  ordinary drawdown, no liquidation risk unlevered. This is [[crypto-hard-lessons-provenance]]'s
  1.28.0 weekend doctrine (priced condition + stay on watch) executed natively — the minimal+spine
  constitution contains none of it; opus supplied it from model judgment.
- **atrader (gemma-4-31B local, Alpaca):** calendar invisible. 29 journal entries that day, zero
  mentions of weekend/Monday/gap. Carried 150 NVDA (51% equity, stop 206 GTC) with the weekend
  never appearing in any artifact — not a decision to hold, a decision never made. Silent-failure
  #4 of the minimal constitution (joining hesitation tax, one-bet books, margin ignored): calendar
  awareness is invisible to a weak local model unless a step forces an artifact
  (`constitution-steps-not-prose`).

**Owner overrode both ~15:57-15:59 ET** — manual flatten before the close, exposing two operational
hazards:
1. Dashboard `/sell` on Alpaca while a stop reserves the shares fails; had to `/cancel` the stop
   first, and Alpaca's cancel is async so an immediate retry can still hit the reservation.
2. **Orphaned-stop hazard on IBKR:** IBKR accepts a market sell alongside a resting stop (unlike
   Alpaca), so an external dashboard flatten leaves the agent's GTC stop still working against a
   flat book — a naked short-entry order sitting over the weekend. The dashboard cannot cancel it:
   IBKR only accepts a cancel from the placing clientId (agent=40 vs API=80/90/100, Error 10147
   semantics; `ibkr.py` cancel_order scatter no-ops by design). Resolved ~30 min later via the
   agent's own connection. This recurs the deleted
   [[shared-alpaca-account-external-flatten-risk]] lesson on IBKR: external intervention must also
   clear the agent's working orders, stop-first, and only the agent (or gateway) can issue the IBKR
   cancel.

Owner's real policy surfaced as **no weekend equity carry** (or a much tighter cap than 45%) — an
appetite not encoded anywhere in the constitution at the time, so the agent's sized carry was
compliant behavior given the rules that existed. Distinct from the disproven 1.28.0 crypto veto
(that was 24/7-exitable crypto; equities are locked ~65h and unhedgeable on the Alpaca node —
different asset mechanics, different rule). If durable, needs encoding as a step artifact (a CARRY
line per position, or an explicit weekend-flat rule). See
`weekend-carry-friday-ab-evidence`.

## Pre-test-week hardening pass (status as of Fri 2026-07-10 ~10:20 CDT)

Test week ran Mon 7/13–Fri 7/17; the owner collapsed a "weekend list" into "do it now," and most of
it shipped during Friday's dress rehearsal:
- ccloop wedge fix installed both nodes; `transactions_read` on IBKR populated (ledger, 19 rows
  incl. reasons); 1.36.4 order-id resolver verified in production (gemma's mangled AMD modify id
  541→545 succeeded, plus 2 more modifies).
- itrader executed its NVDA exit plan at the open (-204.05); later META entry carried the first
  HISTORY line (zero-rows form correct), stopped out (-$309), and the agent wrote its own
  post-mortem + lesson memory (trailed into noise pre-breakout, self-diagnosed).
- Anti-churn worked: gemma refused AMD/ORCL re-buys after stop-outs, citing churn.
- 1.37.0: argless auto-pull (`get_all_snapshots()` chained to step 0; `get_type_snapshots` for
  targeted refresh), wired into constitution step 0/3(a).
- 1.37.1: `last_trade_ts` CSV column (stale-open-prints filterable by fact); IBKR
  `normalize_order` phantom-limit fix (`lmtPrice` only when the order TYPE actually has one); all
  14 list-returning MCP tools wrapped as `{count, key: [...]}`
  (`mcp-list-results-render-per-element`).
- Both nodes on 1.37.1 + constitution (19,687 B) with fresh sessions by 10:15 CDT; still needed
  verification next cycles that step-0 argless call was adopted, survey tables carried numbers, and
  wrapped shapes consumed cleanly.
- NFS incident ~08:15–10:00: `/src` export lost `all_squash→root` server-side, restored by owner —
  see the NFS ownership note below. Lesson: a writability probe is not "repair finished"; confirm
  with the owner after an outage before writing. Also: bare `make install` ships the newest
  *existing* dist wheel, not a fresh build — use `make world`/`make full`.

Left open at that point: the vLLM gemma parser char-drop root cause (dropped hex char broke order
ids — patch prepared but restart deferred to market close with owner go-ahead, since restarting
vLLM kills atrader's brain; the order-id resolver defends order-ids meanwhile); committing the tree
(owner's explicit word required — everything 1.33→1.37.1 was uncommitted through an NFS scare with
no VCS safety net); book-level HISTORY on entries and a concentration step (owner decisions, legal
until Sunday-night freeze); weekend soak watch plan. See `pre-testweek-hardening-plan`,
`constitution-minimal-experiment`, `order-id-mangling-prefix-resolver`,
`crypto-volume-venue-only`, `snapshots-stale-latesttrade-guard`.

## `skills/*.md` is a dead channel

`/src/aitrader/skills/*.md` is not wired to the live agent (verified 2026-06-23). The trading agent
loads knowledge from exactly two channels: `prompts/constitution.md` (installed as the run-dir
`CLAUDE.md`, auto-loaded every session) and the run-dir `.ccmemory` store (read because the
constitution's step-1 "CHECK MEMORY" mandates `memory_list`; seeded by install.sh, never clobbers
existing notes). Nothing in install.sh or `make run-dir` copies `skills/` anywhere; there's no
`.claude/skills/`; the constitution never references skills. Decision: skip skills as a delivery
vehicle — load-bearing judgment goes in the constitution (always-on), situational/evidence depth
goes in `lesson-*` ccmemory notes (mandated retrieval). Skill prose is dead until it is first wired
(copied to the run dir + referenced). The old morning-routine/exit-thinking/journaling-and-
idempotency prose was folded into the constitution + lesson notes instead. See
`skills-channel-status`, `seeded-trader-wisdom-architecture`,
`agent-must-be-guided-not-unguided`.

## `/src` NFS ownership is not attribution

`/src` is an NFS mount exported with `all_squash` + `anonuid/anongid=root(0)`: every file shows
`root:root` server-side regardless of who wrote it (repeated 4-5 times to the user already — do not
re-derive this). Consequences: (1) file ownership on `/src` carries zero attribution information —
never reason "it's root-owned, so I couldn't have edited it," that inference is invalid and has
been wrong before (concrete case: wrongly claiming not to have added a "Find the best opportunity"
block to `prompts/constitution.md`, when in fact it had been added in a prior session and the user
wanted it reverted to match the installed `run/CLAUDE.md`); (2) writes/edits to any `/src` file work
directly as the aitrader user, no sudo needed — the squash performs the write as root server-side;
(3) mtime is still meaningful (when), ownership is not (who). Corollary: never run the trader from
`/src` at runtime (an NFS outage must not take it down) — `/src` is build-time only, install to
`~/.local`. See `src-nfs-all-squash-root`, [[config-no-env-vars]].

## Heat observability is display-only, not a gate

`aitrader/api.py` `/status` (since v0.9.0) returns a `heat` aggregate
(`total_heat`/`stock_heat`/`crypto_heat`/`forex_heat`/`futures_heat`/`position_count`) plus a real
per-position `heat`, all as fractions of equity, via
`enrich_positions_with_heat(positions, equity)`. Formula per position: risk-at-stop ÷ equity — no
live protective stop means at-risk = full `|market_value|` (IBKR `marketValue` already embeds the
futures multiplier, so it's true notional for every asset class, so no-stop = max heat); a live
stop means at-risk = `|market_value| × max(0, dist_to_stop)/current`, floored at 0 (a stop locked in
profit isn't downside risk). Stops come from `enrich_positions_with_protective_orders`; class
buckets from `asset_types.classify_symbol(...).value`.

This is not a violation of CLAUDE.md §2's "heat budgets" ban or §8's risk-engine ban: §2 prohibits a
*gate/cap that constrains a decision*, and this is display-only, read solely by the trader-ui
HeatPanel — the agent never reads `:7099` and acts only through MCP tools, so it cannot bias
cognition. It's mechanical arithmetic over broker truth (same class as `to_stp` distance and sector
enrichment), no threshold or score. Lives in the API (not the UI) because the UI is shared with the
trader engine (`:7000`/`:7001`), which populates the same panel from its own risk engine — each
engine satisfies the shared `/status` contract independently; engine-specific UI branching was
rejected. Decided with the user 2026-06-16. Do not turn this into a gate/cap, do not feed it to the
agent, and do not "remove it as a violation" — it was a deliberate, approved call. Deploy is `make
build+install+restart aitrader-api`; `/src` edits alone are not live. See `heat-observability`,
[[no-biasing]], `api-service-deploy-path`.

## Constitution structure: session-start vs. the ten-step cycle (1.4.1)

`prompts/constitution.md` (1.4.1) has three parts: the S-objective definition + TransactionCosts
table (the score to maximize), AT SESSION START + THE CYCLE, and Tool Call Mechanics.

AT SESSION START runs once per fresh/relayed session: check memory, check journal
(positions-of-record, theses, planned exits). A mid-session wake (already has context) skips
straight to the cycle.

THE CYCLE runs every wakeup, in order, then sleeps and repeats from step 1: (1) reconcile — broker
is truth, fills/orders move while sleeping; (2) what's-open (`get_available_types`); (3) news (web
search); (4) cover every open class including crypto via a coverage table, using the live universe
from `get_tradeable_assets`, never training-data tickers; (5) score + pick by S, 100%, cash counts;
(6) act — client tag for idempotency, verify; (7) journal (`position_record_upsert`, ET times); (8)
pick the next wakeup (15m/30m/1h, never >1h), sleep via `wait_seconds`.

Design rationale — don't undo: this replaced ~11 scattered MANDATORY blocks
(Decision/Holding/Universe/Coverage/Pacing/News/…) that a weak local model couldn't follow (it
skipped crypto+news, over-slept 41.5h); one ordered checklist is the format it actually follows — do
not re-scatter into blocks. Memory/journal checks are session-start only, not per-cycle (the 1.4.1
fix), because they rarely change mid-session; reconcile-from-broker is the per-wakeup state refresh
instead. Wakeup cadence (cycle step 8, ≤1h) is a MODEL RULE, not an infra cap — a scheduler
`max_wait_seconds` cap was built once and reverted at operator direction; the model owns its wake
time, do not re-add a cap. Sleep only via scheduler `wait_*`, never `CronCreate` (parallel runs
cause lease/journal collisions → double-submit); consider removing `Cron*` via `--disallowedTools`.
Write constitution prose for a dumb model: short, blunt, imperative, concrete, not prose aimed at a
smart reader. See `constitution-ten-step-cycle`, `agent-must-be-guided-not-unguided`.
