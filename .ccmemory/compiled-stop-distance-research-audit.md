---
name: compiled-stop-distance-research-audit
description: Stop-distance audit: both systems ran stops tighter than their research; ledger bugs (FIFO, +5h IBKR times), placebo test, retracted join finding.
metadata:
  type: project
tags: [compiled, stops, research, ledger, placebo, ibkr, report]
---

# Stop-distance research audit: findings, and the traps that nearly corrupted them

One investigation, run over 2026-09-20/21, into whether aitrader's actual stop placement matched what the research corpus said stops should be. Every numeric finding survived only after a chain of data-quality bugs was found and fixed in the same ledger the finding depended on — the bugs are as load-bearing as the conclusions.

## Methodology: the placebo test — `technique-placebo-test-before-claiming-edge`

Before ANY claim that a change improved selection or timing, run `python3 tests/edge_probe.py` and read the PLACEBO block. The bar is not "positive" and not "beats SPY": it is **beats random entry dates in the same names, same sides, same window.**

Measured 2026-09-20 on itrader's live ledger (77 priced stock round trips, 2026-07-06 to 09-18):

| | expectancy / round trip |
|---|---|
| actual behaviour (median hold 4.2h) | -0.44% |
| same entries held 5 sessions | +0.55% |
| random dates, same names, 5 sessions | +1.28% (null median) |

+0.55% survives excess-vs-SPY (+0.35%) and excess-vs-QQQ (+0.62%) and looks like a finding; the placebo kills it: the agent's entry dates sit at the 8th percentile at +1d, 21st at +3d, 22nd at +5d, 27th at +10d. Mechanism: the names drifted, not the market — average 5-session forward return PBF +4.50%, MPC +4.38%, VLO +4.01%, PSX +4.00%, ETHA +3.84% vs SPY +0.16%. A concentrated long book in a rising tape passes every test except this one; index adjustment removes beta, not name-selection drift.

The result that IS real: exits cost ~2 points per round trip — 41 of 55 losses were the agent's own discretionary verdict (-$4,335) vs 14 stop-outs (-$2,192). It compares the agent's entries against themselves held longer, so no entry-selection dependency.

Traps the probe encodes:
- Exit attribution reads the `order_ref` tag's `sl_` shape, never `reason` (factual label or free prose). `reason LIKE '%stop%'` matches *"EXIT on falsified mechanism, NOT on the stop"* and reports 200 of 244 fills as stop-outs where the structural tag finds 32.
- An incomplete horizon is EXCLUDED, never truncated to the last bar (re-weights toward the final stretch). The +10d row loses 29 trips, all from September.
- Mix no asset classes: no contract multiplier for futures bars, no FX rate for forex legs in the ledger.
Related [[constitution-holding-period-was-emitted-not-chosen]].

## `compute_activity` was wrong six ways at once — `trap-report-fifo-six-defects`

`bin/aitrader-report`'s `compute_activity`, the most-reused arithmetic in the repo, had no test from 1.33.0 (2026-07) to 1.73.0 (2026-09-20). Two of the six were found only while verifying the fix for the other four — run it against real days and sanity-check against the equity move.

1. Forex P&L summed in the QUOTE currency as if dollars: weekly realized P&L -$962,469.75 on an account that moved -$630 (-$630.10). `(price - entry) * qty` on a JPY leg is yen. Only an `XXX/USD` pair converts by arithmetic; no FX rate exists in the report and inventing one is worse than omitting the leg.
2. `pnl = (price - avg_entry) * qty` used `qty`, not `covered` (computed two lines above, used only to guard `avg_entry`); any partially-covered sell inflated without bound.
3. No futures multiplier: `aitrader/futures.py:111 get_multiplier()` existed and was never imported. 2 MGC at 2600 is $52,000, read as $5,200. Errs small, which is why it hid.
4. Buy-only FIFO queue: a sell-to-open got `entry=None` and was dropped from the closed set; the later buy-to-cover was pushed as a fresh long lot, so the next unrelated sell matched a cover price. Every short round trip was missing from the win rate.
5. Day window compared as ISO STRINGS across two formats: `transactions.transaction_time` is space-separated (`2026-09-18 22:30:52+00:00`), `et_day_bounds` emits the `T` form; space sorts before `T`, so every fill compared earlier than its own day's 04:00 boundary and the daily report printed "No activity today" over four fills. Compare parsed instants, never ISO strings.
6. Notional had the same currency defect: the daily "Deployed" line summed `qty * price` on a JPY leg as dollars — one 55,000-unit USD/JPY buy rendered as $8,596,522.96 deployed on a $44,000 account.

Cost: August 2026 was reported profitable (+$498.17 realized, 61.1% win, PF 1.67); actually -$184.51, 47.8%, PF 0.88. Five months of releases shipped against a scoreboard lying in both directions. Fixed 1.73.0. Regression guard `tests/report_fifo.py` asserts, among others, that realized P&L stays within an order of magnitude of the equity move (what -$962,469.75 vs -$630.10 violated) — the cheapest guard on a class of unit/currency/window errors.

## IBKR fill timestamps were off by the host's UTC offset (FIXED 1.75.0, 2026-09-21 09:49:46 ET) — `ibkr-fill-times-shifted-by-host-timezone`

Mechanism, read from ib_async's decoder:
```python
time = parseIBDatetime(timeStr)          # gateway sends a NAIVE wall time
if not time.tzinfo:
    tz = self.wrapper.ib.TimezoneTWS
    if tz: time = time.replace(tzinfo=ZoneInfo(str(tz)))
ex.time = time.astimezone(self.wrapper.defaultTimezone)
```
Gateway `~/Jts/jts.ini` has `TimeZone=Africa/Abidjan` (UTC+0). `IB.TimezoneTWS` defaults to `''` = "assume local system timezone"; aitrader never set it; host = America/Chicago. 13:30 UTC was read as 13:30 CDT and stored 18:30 UTC: +5h in CDT, +6h in CST (seen as MU's 09:30 ET open fill stored 5h in the future).

Fix: `aitrader/brokers/ibkr_connection.py` `gateway_timezone()` reads `TimeZone=` from the gateway's jts.ini (settings `ibkr_jts_ini`, default `~/Jts/jts.ini` per `gateway/install.sh`); `new_ib()` is the ONLY `IB()` constructor and sets `TimezoneTWS`; missing file/key logs an error, never guesses. Any new IB() must go through `new_ib()` — `tests/ibkr_fill_timezone.py` fails on a bare one. `scripts/fix_ibkr_fill_timezone.py` is the exact DST-correct inverse (`stored -> host-local wall -> read as gateway zone -> UTC`), with a per-database `migrations` marker (a second run would shift another 5h) and online-backup copies to `~/.local/state/aitrader/backups/`.

Traps that outlive the fix:
1. `transactions.synced_at` is NOT a write time: the upsert `DO UPDATE` bumps it every re-sync ("last seen"), so it cannot mark the old/new-code boundary (an earlier note claimed it could; wrong).
2. The upsert never rewrites `transaction_time`, so a re-sync neither repairs an old row nor re-breaks a migrated one.
3. Only one fills writer (the broker MCP, `broker_server.py` `sync_transactions`); `aitrader-memory.timer` rebuilds episodes FROM fills. A bulk rewrite needs both stopped or rows double-shift.
4. Shifted times propagate into memory.db as frozen copies: `episodes.opened_at/closed_at`, `decisions.opened_at`, `decision_evidence.observed_at` (source='fill'), `decisions.resolved_at` (MIXED source: episode `closed_at` OR `now`; shift only rows equal to their episode's `closed_at`).
5. ET-date bucketing did NOT fully survive (earlier "survives" claim was wrong): regular-hours fills kept their ET date; an extended-hours fill after 19:00 ET crossed midnight ET and was filed under the next trading day.

Verified: migrated 538 memory.db + 245 journal.db values, 5.0h each. `edge_probe` pre vs post identical; restricted to the published window it reproduces the 1.74.0 baseline exactly (n=77, 28.6% win, -0.44%, median hold 4.21h). Durations never moved.

## RETRACTED: "5 of 58 entries unprotected" was a join artifact — `most-entries-had-no-stop-placed-near-them`

Do not cite the 5-of-58 figure. Built, published and withdrawn the same day (2026-09-21). `tests/exit_probe.py` matched 58 aitrader stock/ETF entries to `cycles.db` `place_stop_order`/`place_bracket_order` calls by symbol and time window; 5 of 58 had a stop placed while open; it went into CHANGELOG 1.75.0 as "the largest number in this release". Sweeping the slack:

    stop placed in [entry - 0h,  exit]:   5 of 58
    stop placed in [entry - 4h,  exit]:   7 of 58
    stop placed in [entry - 24h, exit]:  58 of 58

A result running 9% to 100% on a free parameter is a property of the join. Median hold 4.2h, so 24h swallows the whole lifetime plus neighbours; 0h demands the stop timestamp fall after a FIFO-weighted mean entry time (`transactions.entry_time`, not an order timestamp). Supporting counts: 121 stop placements over the period, 55 on the 43 traded stock/ETF names, vs 58 entries (~one per entry). What is established: 14 of 55 losing trips exited on an `sl_` order_ref; 25 stop fills across 244 total fills; 21 distinct `sl_` refs filled vs 106 distinct stop-placing `client_tag`s, so 72 stops rested or were cancelled unfired; 168 of 182 distinct `order_ref`s in `transactions` appear as a `client_tag` in `cycle_events` (92%) — the correct join key (`client_tag` <-> `order_ref`) existed and was not used. Whether any position was naked at any instant is not answerable by time join; PROTECT verifies from live `get_orders` every cycle. Related `research-corpus-index-and-what-it-already-answers`.

## Both systems ran stops tighter than their research prescribed (2026-09-21) — `both-systems-ran-stops-tighter-than-their-own-research`

Research corpus `/src/research/exits/out/stocks_ranked.csv`, n = 8,687 entries per row:

| stop rule | mean return/trade | win rate |
|---|---|---|
| `pct_2` | -0.259% | 32.3% |
| `atr_1.0` | -0.309% | 29.5% |
| `atr_0.5` add + `atr_1.0` exit | -0.588% | 22.4% (compounds to -1.0, total ruin) |

Production setting there is `be_arm`: 3xATR initial stop, breakeven arm at +2xATR, 2xATR trail. `bandwagon/README.md` verbatim: *"Use a wide disaster-stop, not a tight one."*

`trader` (prior system), `/home/trader/.local/share/trader/trading.db`, `reviews` joined to `trades`: n=325 executed entries with a recorded stop, mean 4.95% of entry, min 2.24%, max 5.03% (a fixed ~5% rule). Planned R mean 2.94, 316 of 325 at >= 2R (target geometry was fine). n=232 joined to a per-symbol range proxy from its `bars` table: mean 1.41 ATR, 53 inside 1 ATR, 199 of 232 (86%) inside 2 ATR. On the 19 rows with `trades.atr` populated: mean 0.85 ATR, median 0.91, max 1.00.

`aitrader`: stops recoverable only from `cycles.db` `place_stop_order` args; only 4 matched an entry (n=4, median 0.59 ATR), because of the join problem above.

    research says          3.0 ATR
    trader ran            ~1.4 ATR  (fixed 5%)
    aitrader ran          ~0.6-0.9 ATR (when it placed one at all)

Each system ran roughly half the evidence's width, aitrader half again as tight as predecessor. Nobody overrode the research; it was never consulted — `/src/research/research.md` is stale since 2026-04-30 and omits every exit directory.

Caveats: the 232-row ATR proxy is `mean (high-low)/close` per symbol over all bars — not a Wilder ATR at entry, no gap term, so real multiples are smaller than 1.41 (direction safe, decimal not). `trader`'s stops almost never fired: of 260 labelled closed trades, 249 (95.8%) exited `strategy:flatten_eod`, exactly 1 on `stop_loss`, 1 on `full_tp`; its stop prices are recorded intentions, so that DB has essentially no positive examples. `trading.db` is not multi-year: 403 round trips (~330-370 after removing SPY `cash_parking` sweeps), 2026-07-10 to 09-18, the same ten weeks as aitrader; 100% US stocks, long-only, paper, ~95% day trades. Related `risk-arithmetic-is-infra-calculator-test`.

## Tight trailing stops destroy value — how strong the evidence is — `trailing-stops-underperformed-static-measured`

Read the significance column, not the point estimates.

`/src/research/movers_tp/policy_comparison.csv`, n=400, identical entry set:

| policy | mean % | win % |
|---|---|---|
| EOD flatten only | +0.1067 | 47.75 |
| TP 6% + 5% stop (best) | +0.1218 | 48.00 |
| trail 5% from peak | +0.1125 | 47.50 |
| trail 4% | +0.0754 | 47.75 |
| trail 3% | +0.0445 | 44.50 |
| trail 2% | -0.0306 | 38.00 |

Monotonic in tightness, -9.75pp win rate at 2%; `significance.py` beside it shows the top of the table is noise, the bottom is not. `bandwagon/README.md` (124 trading days) verbatim: *"Edge survives a protective stop; want a LOOSE one. 5% stop barely touches it (only 4% of trades stop); 3% keeps most; tight 2% hurts (31% stop — shaken out by normal mover volatility). Use a wide disaster-stop, not a tight one."*

aitrader `tests/exit_probe.py`, n=41, paired bootstrap, 20,000 resamples, +10 sessions (static minus trailing; positive = static better):

| k | static - trail | 95% CI | p | verdict |
|---|---|---|---|---|
| 0.5 | +0.88% | [-0.74, +2.76] | 0.322 | indistinguishable |
| 1.0 | +2.47% | [+0.87, +4.13] | 0.002 | static better |
| 1.5 | +1.05% | [-0.18, +2.35] | 0.093 | indistinguishable |
| 2.0 | +0.08% | [-1.12, +1.19] | 0.858 | indistinguishable |
| 3.0 | +0.25% | [-0.64, +1.36] | 0.654 | indistinguishable |

An earlier draft claimed "trailing loses at every width below 2x ATR" — point estimates talking; only k=1.0 survives. n=400 shows the trend n=41 cannot resolve — division of labour, not conflict.

Mechanism: a trail ratchets up into a rally and is taken out by the ordinary pullback a too-tight static stop would exit on; a tightness failure, not a trailing failure (loosen and the effect vanishes into noise). Scope: `opening_bell`'s R:R grid goes negative in every cell at 25 bp, but that is intraday (per-trade edge ~0.05R); at aitrader's multi-day holds k=1.5 static is +1.69% at 1.21 bp and still +1.45% at 25 bp. Costs dominate exit geometry at intraday frequency, not swing — do not import the 25 bp verdict. Bound: *"Exit rules only redistribute outcomes, they cannot create edge"*; every static arm sits at the 22nd-56th percentile of itself on random entry dates.

Consequences: `place_trailing_stop_order` shipped 1.75.0 (codebase had no `TRAIL` order type; a missing capability is not a bad idea). `card-stops` carries the evidence with n attached; nothing mandates a width. The 2026-06-25 trail-winners doctrine (1.18.0, `constitution-stops-and-tool-mechanics`) is unsupported in tight-trail form and not refuted in loose form. Process failure: this was re-derived from 58 trades when 400+124 sessions existed — read `research-corpus-index-and-what-it-already-answers` FIRST.

## Cross-cutting lessons

- Sweep a join's free parameter before reporting its result; a knob moving the answer 9% to 100% is the whole finding.
- Exit/order attribution reads the structural tag (`order_ref` `sl_` shape, `client_tag`), never free-text `reason`; prose overmatches 6-7x.
- Never aggregate mixed currencies or contract types by raw arithmetic — both err plausibly.
- Compare parsed instants, never ISO-formatted strings, whenever two stores feed one time comparison.
- Read the significance column before restating a corpus-level trend as a per-system finding.
- Retract a wrong finding in place, the same day, with the wrong number struck rather than quietly revised.
