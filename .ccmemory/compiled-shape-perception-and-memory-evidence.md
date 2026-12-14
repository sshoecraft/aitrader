---
name: compiled-shape-perception-and-memory-evidence
description: Measured evidence: journal vocabulary only action-terminal words (620 entries), gemma names shapes from CSV (3/3), ccinsight/ccprospect removal (1.54…
metadata:
  type: project
tags: [compiled, shape, vocabulary, perception, ccinsight, ccprospect, measured]
---

# Measured evidence behind the shape slot and the removal of hypothesis memory

Companion to [[compiled-decision-loop-hardening]] (the 1.58-1.69 arc). Three measurements: what the journals say, whether perception was the gap, and why ccinsight/ccprospect were removed.

## Journal vocabulary fingerprint (verified 2026-07-12) (`journal-vocab-action-terminal-fingerprint`)
Read-only scan of `/home/{itrator,atrader}/.local/state/aitrader/journal.db` (word-boundary regex, case-insensitive). itrader (opus): 347 entries, 2026-06-15 to 07-12. atrader (gemma): 273 entries, 06-23 to 07-12.

| category | itrader (entries) | atrader (entries) |
|---|---|---|
| named patterns (wedge/triangle/pennant/H&S/double-top/cup) | 0 / all six | 0 / all six |
| indicator frameworks (RSI/MACD/Bollinger) | 0 | 0 |
| VWAP / ATR / SMA-EMA | 5 / 1 / 1 (leakage) | 0 |
| breakout / breakdown | 117 / 34 | 23 / 5 |
| support / resistance | 24 / 12 | 13 / 2 |
| consolidat* / coil* / squeeze | 43 / 23 / 1 | 18 / 0 / 4 |
| higher-low / lower-low | 115 / 16 | 20 / 3 |

All 7 bare "flag" hits = "CONCENTRATION FLAG"/verb, zero flag-pattern usage. Named patterns: perfect 0 across 620 entries, two models.

Attribution: "breakout" is in NO constitution version (live/minimal/passive/aggressive-41K), only 3 cautionary card mentions (forex: breakout-chasers lose; crypto: loud breakouts are fakeouts; futures: chasing disappoints) yet 117 opus entries, so largely volunteered. "coiling" appears in no prompt file (23 entries, opus), fully volunteered. higher-low/lower-low/swing/structure are constitution-seeded; consolidat* seeded only in the 41K aggressive build (itrader's window); squeeze = card-crypto. RSI "hit" in the live constitution is a substring false positive ("reveRSIng").

Law: models volunteer un-seeded vocabulary only if action-terminal - names for a level or event some loop slot consumes (entry trigger, stop placement, wake-leash imminence). Classification nouns (wedge) and indicator frameworks (RSI) end in a diagnosis no loop slot consumes, so never generated in 27 days. Extends `constitution-steps-not-prose` / `constitution-enforce-via-step-not-column`: generation itself collapses onto slot-consumable content.

Infra facts found: BRIEF.md line 55 sanctions an optional chart renderer ("turn bars into an image so the agent can look"), never built (only `_render_transcript` in api.py, unrelated). Trader sandbox python: pandas 3.0.3, matplotlib ABSENT. Survey CSV columns (broker_server.py): price, prev_close, pct_1d, pct_intraday, gap_pct, rel_vol, range_pos, day_volume, day_notional - all single-session scalars, so a multi-day coil/compression is unrepresentable at the survey layer; shape info exists nowhere upstream of step-4 per-name bars pulls. Status then: analysis + proposal (SHAPE sub-step, chart-render infra, optional compression column) delivered 2026-07-12, decision pending, no constitution edit.

## Perception was never the lever (measured 2026-09-03, 1.63.0) (`shape-channel-probe-perception-was-never-the-lever`)
`tests/shape_channel_probe.py`, 3 deterministic cases x 3 arms, local node model `lokeshe09/gemma-4-31B-it-INT8` (the weak one):

| arm | input | named a shape | >=2 coordinate pairs |
|---|---|---|---|
| A | numeric bars only | 3/3 | 3/3 |
| B | rendered chart image | 2/3 | 3/3 |
| C | bars + pre-extracted pivots | 3/3 | 3/3 |

Arm A, given only `idx,open,high,low,close,volume`, returned "Ascending Channel - Lower Bound: (0, 90.0) to (45, 107.5)", "Bearish Channel", "Rectangular Range". Kills the premise that the model cannot assemble multi-bar geometry from a table; I half-believed it from an earlier memo. So the zero-pattern journal is a missing SLOT, not blindness: nothing asked for a shape, nothing consumed one.

Survives: renderer built and works (pinned matplotlib) but NOT load-bearing; numeric path (`measure`/`fit_line`) is at least as good and exact (prices vs pixels); pivots bought precision, not capability (only arm C called case 1 an Ascending Triangle with flat resistance and rising support; one case = hint).

Methodology lesson: first vision probe said "the model cannot see images" - wrong. Server ran `enable_thinking: true`, model burned its 64-token budget and returned `content: null`, `finish_reason: length`. A text-only control with `chat_template_kwargs: {"enable_thinking": false}`, `max_tokens: 512` answered `SEVEN` correctly, as did the image. `tests/vision_probe.py` now runs the control FIRST and exits 3 INCONCLUSIVE if it fails.

Unknown: whether Claude Code (via the clyde shim) forwards an MCP `ImageContent` result to the model; `render_chart` image return unproven end to end. Caveats: n=3, synthetic bars, one model; re-run with real bars before leaning on C-beats-A.

## ccinsight and ccprospect removed (2026-07-25, 1.54.0) (`ccinsight-ccprospect-removed`)
Evidence:
| store | observations | hypotheses | closed | graduated |
|---|---|---|---|---|
| atrader (gemma, 2 days) | 79 | 0 | 0 | 0 |
| itrader (opus, 12 days) | 301 | 6 | 0 | 0 |
| /src/aitrader (dev) | 191 | 0 | 0 | 0 |

571 observations to 6 hypotheses to zero resolved. The 33 pending dev-repo triggers were all "9 observations share {path: CHANGELOG.md}" - clustering on "the files you edit are the files you edit". itrader's own hi-0005 hypothesized the trigger engine measures its own tooling noise; never closed.

ccprospect was NOT removed for failing: 60 contracts, 33 fired, 47 closed, 14 hit / 9 miss on 23 resolved forecasts (plus 17 `done` intentions), all on itrader. p-0038 pre-registered a rotation test before churning ~79% of equity; PBF ranked TOP in-sample (IR 0.373, t 2.29) and finished LAST forward, so the rotation never happened. Removed because superseded.

Lesson: ccinsight observation -> cluster -> pattern (mining, no deadline/oracle, nothing can be wrong, nothing closes); ccprospect claim -> deadline -> outcome (claims that can die resolve). Prospective/hypothesis memory pays only where there is a mechanical oracle and a world that moves without you; markets have one, a codebase mostly not (dev repo 1 contract, itrader 58). wowbot's `docs/memory.md` independently: "Memory formation is not a decision the agent makes... The model declined that decision 27 runs out of 27. Code encodes; the model only reads."

Replacement (design of record `/src/wowbot/docs/memory.md`, not built then): Layer 3 decision record written by CODE at dispatch with `expected` block generated from the parsed order (never model-authored) plus a reconciler folding fills/bars into `decision_evidence`; Layer 4 typed lessons (creation gate, fixed test-kind menu, evidence rows support / contradict / eligible_neutral - the denominator ccprospect lacked, `supports - 2xcontradictions`, graduation/retirement, hard injection caps); Layer 5 intentions with `max_fires=3`. Build Layer 3 FIRST (`journal.db` already has `order_record` + transactions; no constitution edit). Open: wowbot retires stale facts on a server epoch; markets have none. §2 line: code may count evidence and manage lifecycle, never author a claim about an instrument or gate an entry on a computed win rate; surface, never gate (`transactions-ledger-surface-not-gate`).

Surfaces scrubbed: `prompts/constitution.md` 39,285 to 35,830 chars; deleted steps 2A (inbox), 2C (synthesis), 5A (forward expectations); 2B CHECK THE NEWS renumbered 2A; loop now `0, 1, 2, 2A, 3, 4, 5, 6, 7`. Backup `prompts/constitution.md.backup-20260725-preremoval`. Deployed to both run dirs (`install -m 644`, no restart; effective at next relay). atrader `criteria.md` lost the 1.3KB ccinsight block (ccloop echoes full criteria every Stop-hook nudge); now byte-matches `settings.toml`. atrader `resume.md` stripped of 2C and dead tool names. Run-dir `.ccinsight`/`.ccprospect` stores DELETED on both nodes - I first archived to `archive-20260725-ccinsight-ccprospect/` (unrequested substitution) and the owner ordered the archive removed the same hour; itrader's 60 contracts + 6 hypotheses and atrader's 3 contracts are gone, the numbers above are the record ([[remove-means-delete-not-archive]]). Bot memories: atrader `ccinsight-integration.md` deleted; itrader `wait-until-ceiling-is-four-hours.md` (keep a ccprospect `at` contract as wait redundancy, now the journal `NEXT:` line) and `verify-the-date-of-an-inherited-catalyst.md` rewritten; `index.db` dropped to force rebuild. One `kind=note` row inserted in both journals (atrader #455, itrader #642) saying the steps are gone and older 2A/2C/5A tables must not be imitated; historical journal bodies NOT rewritten. Repo `.ccinsight/`, `.ccprospect/`, three dedicated memories deleted; five incidental-mention memories marked HISTORICAL. Sunday futures outside-RTH test (was p-0001) moved into `outside-rth-missing-on-stop-and-market-orders`. Not done: uninstalling MCP servers/hooks/skills/packages and `ccenv install.sh --skip ccinsight --skip ccprospect` (owner's other session).
