---
name: compiled-pre-test-week-infra-notes-details
description: Details dropped from pre-test-week infra notes: stale latestTrade survey guard (1.36.1), weekend-carry journal ids, wording specifics.
metadata:
  type: project
tags: [compiled, snapshots, weekend-carry, infra, test-week]
---

Companion to [[compiled-pre-test-week-infra-notes]] (assorted pre-test-week infra notes). Holds facts that article compressed or omitted.

## Stale latestTrade in the survey CSV (1.36.1, 2026-07-09) `snapshots-stale-latesttrade-guard`
- Symptom: atrader's (gemma) first minimal-constitution survey listed crypto movers LTC/BTC +1175%, SUSHI/USDT +293%, AVAX/USDT +272%, DOGE/USDT +238% pct_1d. Verified via sudo read of `/home/atrader/.local/state/aitrader/snapshots_crypto.csv`: the rows really were in the CSV; the model read the file faithfully (no hallucination) but took the junk at face value ("high-volatility spikes"). Opus would likely have flagged it. Infra owes the agent true facts (§2).
- Root cause: on Alpaca's thin non-USD-quoted pairs `latestTrade` is the last time the pair EVER traded on the venue, months/years old (DOGE $0.24, AVAX $24.83, LTC/BTC 0.0088), while dailyBar/prevDailyBar are current. The `get_all_snapshots` row-builder used `latestTrade.p or dailyBar.c`, giving a stale print against current prev_close. Same family as `premarket-mark-vs-snapshot-and-stop-arming` and the 1.35.0 `-1` no-quote guard.
- Fix (`broker_server.py`, `get_all_snapshots` row-builder): if `latestTrade.t` date-prefix < `dailyBar.t` date-prefix (ISO-ish strings from either broker's `normalize_snapshot`), price = `dailyBar.c`. Snapshots without timestamps keep trust-the-trade (IBKR-safe no-op). LTC/BTC pct_1d went from +1175% to ~0.03%.
- Deploy: broker MCP runs from the INSTALLED package per instance; needs package reinstall + `systemctl --user restart aitrader` (or full `./install.sh`); a repo edit changes nothing live (`api-service-deploy-path`). Shipped during the `constitution-minimal-experiment` week; mechanics-only, strengthens the survey step.

## Friday-close weekend-carry A/B, exact figures (2026-07-10) `weekend-carry-friday-ab-evidence`
- Both instances long NVDA: the one-bet-book pattern compounding into a weekend, zero diversification across the gap.
- itrader (opus, IBKR): journal id345 15:01 ET "weekend concentration decision pending", 90.3% of equity in NVDA (200 sh). id346 15:33 ET sold 100 of 200 @ 209.83, tag `weekend-derisk`, "the 207 stop cannot protect a Monday gap (-5% = -$2.1k = -4.5% equity, unhedgeable)"; reduced stop qty first. 15:54 ET EOD MANAGE: "WEEKEND RISK (deliberate, sized): 45% NVDA over a 2.5-day gap... -5% Monday gap = -$1.05k = -2.3% equity = ordinary drawdown. Unlevered, $25k cash -> no liquidation risk." Planned a watch-chain of <=28 min. This is 1.28.0 weekend doctrine ([[crypto-hard-lessons-provenance]]) done natively.
- atrader (gemma-4-31B, Alpaca): 29 journal entries on 7/10, zero occurrences of weekend/Monday/gap; last pre-close wake 15:07 ET set a 1-hour leash so the next wake came after the close; carried 150 NVDA (51% of equity, stop 206 GTC). Silent-failure #4 of the minimal constitution (with hesitation tax, one-bet books, margin ignored); needs a forced artifact (`constitution-steps-not-prose`).
- Owner flattened both books ~15:57-15:59 ET. Dashboard /sell returned 500 while a stop reserved the shares on Alpaca; /cancel the stop first; Alpaca cancel is async. atrader's 16:08 ET cycle reconciled the flatten cleanly (flat, 0% exposure, no orders). On IBKR, itrader's stop id372 (sell 100 NVDA @ 207 GTC) stayed `presubmitted` on a flat book; IBKR accepts a market sell alongside a resting stop, unlike Alpaca; cancel only from placing clientId (agent=40; API=80/90/100; Error 10147; `ibkr.py` cancel_order scatter no-ops by design). Resolved 16:30 ET via the agent connection (~30 min exposed, post-close). Recurs [[shared-alpaca-account-external-flatten-risk]].
- Owner's real policy: no weekend equity carry (or cap tighter than 45%), not in the constitution. Not the disproven 1.28.0 crypto veto (24/7-exitable); equities locked ~65h and unhedgeable on the Alpaca node.
- Review items: did itrader's 16:22+ ET journal reconcile the flatten and cancel 372 on its own (self-heal validates reconcile design) or was it instructed (then add an orphan-order check)? Fix shape if amending: lettered sub-step per position `CARRY: <sym> <gap % -> $ -> % equity> -> hold/trim/exit + number`, or "exit all us_equity by 15:45 ET Friday" if the owner mandates flat. Owner deploys (`deploys-are-owner-run`).

## Hardening-pass specifics `pre-testweek-hardening-plan`
- META entry was 70 @ 667.32, stopped out at 662.90 (-$309); itrader trailed into noise pre-breakout and diagnosed its own error. ccloop wedge fix: markers in site-packages, bin shim greps show nothing (entry-point stub). Both nodes: 1.37.1 + constitution 19,687 B, fresh sessions 10:15 CDT. gemma AMD modify id 541->545 succeeded via the 1.36.4 resolver. Open: Sunday-night final freeze declaration; weekend crypto-only soak watch (atrader) and itrader idle-wake behavior.

## Ten-step cycle (1.4.1) `constitution-ten-step-cycle`
- Eight-step form: 1 reconcile, 2 what's-open (`get_available_types`), 3 news, 4 coverage table using `get_tradeable_assets`, 5 score+pick by S (100%, cash counts), 6 act (client tag, verify), 7 journal (`position_record_upsert`, ET times), 8 wakeup 15m/30m/1h never >1h via `wait_seconds`. Consider removing Cron* via `--disallowedTools`.

## Other cited notes
- `heat-observability`: heat display-only, read by trader-ui HeatPanel, agent never reads :7099; decided with the user 2026-06-16; related [[no-biasing]].
- `journal-feed-renders-markdown`: 1.42.2's "DB body already valid" held only for that bug; 1.49.9 bodies are well-formed but not valid GFM; a constitution edit needs backup + review (`constitution-edit-protocol`).
- `skills-channel-status`: the `agent-must-be-guided-not-unguided` memory's old `skills-disabled` wikilink was dangling; `skills-channel-status` replaces it. install.sh seeds agent-orientation + curated `lesson-*` notes.
- `src-nfs-all-squash-root`: user repeated 4-5 times; Claude edits /src as squashed anon=root; case: wrongly disowning a "Find the best opportunity" block in `prompts/constitution.md` the user wanted reverted to match installed `run/CLAUDE.md`; see [[config-no-env-vars]].
