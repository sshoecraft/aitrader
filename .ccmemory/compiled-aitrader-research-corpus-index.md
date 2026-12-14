---
name: compiled-aitrader-research-corpus-index
description: /src/research + bars.duckdb (56GB) already answer stop width, trailing, R:R, time stops at 70-150x aitrader's ledger; index is stale; sizing gap.
metadata:
  type: reference
tags: [compiled, research, stops, exits, reference]
---

Split from [[compiled-aitrader-infra-and-data-integrity-notes]]; siblings [[compiled-aitrader-memory-journal-integrity]], [[compiled-aitrader-market-data-feeds]]. Source: `research-corpus-index-and-what-it-already-answers`.

**CHECK THIS BEFORE MEASURING ANYTHING ABOUT EXITS, STOPS, TARGETS OR HOLDING PERIOD FROM aitrader's OWN LEDGER.** `journal.db` holds 244 fills / 58 entries / ten weeks; this corpus answers most exit questions at 70-150x that, over 2014-2026. On 2026-09-21 a session re-derived stop-width and trailing results from scratch on 58 trades without opening it; the owner caught it.

## The trap: stale index
`/src/research/research.md` (531 lines, last updated 2026-04-30) reads as master index but omits 17 later directories, including every exit one: `stop_sweep/`, `walkforward/`, `edge_test/`, `movers_tp/`, `weekend_hold/`, `movers_regime/`, `candidates/`, `bandwagon/`, `deadcat/`, `ride/`, others. Cites paths as `/home/trader/research/`; corpus is at `/src/research`. Concluding "there is no exit work here" from research.md is the mistake; `ls /src/research` instead.

## Already answered (n)
- stop width (ATR multiples, % stops): `exits/out/stocks_ranked.csv`, 8,687 entries/row
- best exit rule per asset class: `exits/out/_acid_best_per_asset.csv`, 4,090 stocks / 4,155 crypto / 2,545 forex / 2,463 futures
- time cap x min-hold: `exits/out/_true_fidelity_axe_sweep.csv`, 4,090 x 480 configs
- R:R stop x target grid in R units: `opening_bell/replay/sweep_rr.csv`, `rr.log`; 410-620/cell, 253 sessions, 21.3M intraday bars, bootstrap CIs and OOS gate
- take-profit vs trailing: `movers_tp/policy_comparison.csv`, 400 trades, same entries every policy
- stop tightness on mover strategy: `bandwagon/README.md`, 124 trading days
- profit-retreat ladders: `parking/notes/findings.md`, 1,442 sessions / 5.7 years
- walk-forward OOS: `walkforward/results.csv` + logs, 2,267 trades, 21 windows, 2015->2025

## Four converging findings
1. Tight stops ruinous: `atr_1.0` = -0.309%/trade, 29.5% win; `pct_2` = -0.259%; `atr_0.5` add + `atr_1.0` exit compounds to -1.0 (total ruin). Production is `be_arm` = 3xATR initial, breakeven arm at +2xATR, 2xATR trail.
2. Trailing ratchets destroy value monotonically as they tighten. `movers_tp`, 400 trades: trail 2% -0.031% (worst), 3% +0.045%, 4% +0.075%, 5% +0.113%, vs EOD-flatten-only +0.107%. `bandwagon` verbatim: *"Edge survives a protective stop; want a LOOSE one... tight 2% hurts (31% stop — shaken out by normal mover volatility). Use a wide disaster-stop, not a tight one."*
3. Stop width does the work; R:R shape barely matters once stop is wide. `opening_bell` verbatim: *"Production sets target_range_mult = stop_range_mult = 0.5 — a 1:1 payoff, which needs a >50% win rate... the long side wins 49.6%, so the strategy is arithmetically doomed by its bracket shape regardless of whether the entry signal has any predictive value."*
4. Tight profit-retreat ladders are the largest documented leak: `parking` — *"costs 34 percentage points of return over 5.7 years... Empty list is the right answer."*

## Bounds
- *"Exit rules only redistribute outcomes, they cannot create edge."* (`movers_tp`, echoed `deadcat/README.md`.)
- Costs wipe exit geometry before parameters do: `opening_bell` 25 bp column — every R:R cell negative. At 0 bp best is stop 1.0 x target 3.0 -> +0.048 R, t=1.873, CI [-0.001, +0.099]; OOS gate (`search_oos.csv`) `beats_null=False`, `REAL=False`, OOS mean R -0.10 to -0.13, t ~ -4 on every row.

## The GAP — position sizing
No sizing study exists. `research.md` §2 lists "Heat-budget / sizing interactions" as not covered; `movers_tp/replay.py` hardcodes `POSITION_PCT = 0.10`; `opening_bell` takes `risk_per_trade_pct` as fixed input; only `candidates/basketsize.py` touches concentration. aitrader's `risk.py`/`position_size` (1.75.0) is in the one area never measured — see [[risk-arithmetic-is-infra-calculator-test]]. Also no MFE/MAE excursion study (MAE only a labeling threshold, `stocks/scan.py:16 LOSER_MAE=-0.08`); raw material in `exits/out/stocks_trace.parquet`.

## Market data
- `/data/trader/bars.duckdb` 56 GB; tables `daily_bars`, `daily_bars_stocks`, `daily_bars_crypto`, `minute_bars_crypto`, `assets`; ~12,500 stock symbols daily 2014->2026; columns `symbol, date, o,h,l,c,v, adj_close`.
- `/src/research/stocks/bars/` 559 parquet files (curated bake-off universe).
- `/src/research/opening_bell/out/events.parquet` 153 MB, 1.6M gap/rvol events 2014-01 -> 2026-04-17.
- `/data/trader/etf_history/` survivorship-FREE, incl. `pead_earnings.parquet` (43,649 events, 1999-2026).
Two data defects, verbatim: *Survivorship* — *"`bars.duckdb`'s stock universe is ~491 names with 2015 history and only 5 ever delisted — essentially all 2026-survivors... Vanilla 12-2 momentum posts a fake Sharpe 1.34... There is no statistical correction for the absence of the losers."* (`candidates/FINDINGS.md`). *Price-level look-ahead* — `adjustment=all` back-multiplies by FUTURE reverse-split ratios (WOK ~$17,000 vs real $0.85); corrupts price/dollar-volume filters for microcaps only; *"Liquid S&P 500 names have adj/raw ~ 1 and are unaffected."* (`deadcat/README.md`, 2026-05-21 CORRECTION; older docs' diagnosis wrong.)

## Reusable harnesses
1. `walkforward/walk.py` — 21 non-overlapping 6-month windows 2015->2025 over real sim engine; `--methods <name>`.
2. `edge_test/` — `harness.py` + pluggable `exits.py` with `be_arm_trail(3.0, 2.0, 2.0)` and `fixed_hold(n)`; strict no-lookahead, T+1 open fills, SPY benchmark.
3. `movers_tp/significance.py` — paired bootstrap, 20,000 resamples, for exit policies on the SAME trade set; *"Paired matters — every policy trades the SAME entries on the SAME days."*
4. Block-bootstrap robustness gate (`candidates/*/analyze.py`): stationary, 21-day blocks, 5,000 resamples, per-year breakdown; `HANDOFF.md`: *"Apply to ANY future candidate."*

## Empty / do not chase
`may_validation/` completely empty. `stop_sweep/` one script (symmetric trailing-band in/out filter on SPY 2000-present, portfolio-level) no saved results. `weekend_hold/` scripts no output. `ride/` prints only. `walkforward/results_unified_7d_stocks.csv` 21 rows of zero trades — null result, `inf` MARs are artifacts.

Related: `trailing-stops-underperformed-static-measured`, `technique-placebo-test-before-claiming-edge`, CLAUDE.md §8 (never-port list covers that system's DECISION code, not this corpus's data/results).
