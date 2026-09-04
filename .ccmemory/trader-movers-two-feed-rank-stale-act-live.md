---
name: trader-movers-two-feed-rank-stale-act-live
description: trader 5.8.0: movers/bandwagon rank on delayed_sip, re-quote survivors live. IEX qualified 5 names vs 50 — plus 2 open defects (stale tape gate, chas…
metadata:
  type: project
tags: [trader, movers, bandwagon, delayed_sip, iex, tape-gate, alpaca, 5.8.0]
---

## Owner decision (2026-07-27)

**No second $99 Alpaca upgrade.** The Algo Trader Plus subscription covers the
aitrader account only (atrader + itrader). `/src/trader` is a **different key on
the free plan** — see [[alpaca-two-accounts-sip-entitlement]]. So on trader the
iex/delayed_sip split is PERMANENT, not a stopgap.

## The measurement that settles it

Same universe (S&P 500), same $50M floor, same `>=+2%` threshold, same instant:

| feed | qualifying | top of pool |
|---|---|---|
| `iex` | **5** | NOW +3.8%, CRM +3.7%, CMCSA +3.5% |
| `delayed_sip` | **50** (hit the cap) | CSGP +5.7%, TYL +5.1%, ADSK +5.0% |

**10x pool difference, and the ranking itself was wrong** — IEX never surfaced
CSGP/TYL/ADSK at all, and disagreed on the ones it did (NOW +3.8% vs +4.3%).
`rank_gainers` floors on `prev_close * prev_volume` (`bandwagon.py:45`) and IEX
reports one exchange's ~4% share.

## The pattern: rank stale, act live

Both `movers` and `bandwagon` (movers subclasses BandwagonMethod) now:
1. Pull the universe on `alpaca.survey_feed` (`delayed_sip`) — ranking + the
   liquidity floor. Prior-day volume is a completed fact; 15-min lag is free.
2. **Re-quote survivors on the live feed** before emitting. Non-obvious and
   load-bearing: the ranking price becomes the proposal's entry price, the
   marketable limit AND the share count (`qty = equity * pos_pct / price`) —
   without this you size a 2%-mover off a 15-minute-old print. `<= top_n`
   symbols, one call, logs any move `>= 0.5%`. Missing quote -> keep stale price
   + WARN, never silently size off it.
3. bandwagon also merges live over stale in `snapshots`, because it re-reads
   `snapshots[sym]` downstream (`bandwagon.py:349-352`).

Same shape as aitrader's "breadth stale, actions fresh" ([[survey-feed-delayed-sip]]).

Plumbing: `feed=` on `Broker.get_snapshot(s)` + all 4 impls (Alpaca honours;
IBKR/sim/MYSE accept-and-ignore) + `fetch_snapshots(..., feed=None)`.
`Command.command()` already forwarded `**kwargs`.

## HARD LIMIT: bars cannot use delayed_sip

`{"message":"invalid feed: delayed_sip"}` — Alpaca's **bars** endpoint rejects
it. Bars accept only `iex` or `sip`. This is an API limit, not a plan limit;
paying would not change it. Do not try to "just set delayed_sip everywhere".

## Two defects left OPEN (both change trading behaviour — not touched)

**1. Tape gate reads a 17-minute-stale tape.** Intraday 5/15Min bars route to
Alpaca (`command.py:203-205` — yfinance serves daily only) and `get_stock_bars`
pins SIP, which on the free plan truncates the recent window with NO error.
Measured: last 5Min bar 16:30 at 16:47 wall clock = **17.0 min**, vs IEX 2.0 min.
So `slope_60m` / `slope_150m` / `high_60m` cover a window ending 17 min ago, then
get compared against a real-time snapshot price. The dangerous direction is a
fast upmove: real-time price clears the stale high, `dist` goes negative, gate
reads "fresh breakout" and waves it through — under-rejecting exactly when
chasing is worst. Only lever is iex (fresh, thin) vs sip (complete, 17 min late).
IEX gave 12/12 bars in the last 60 min on all 6 names tested incl. small caps,
so it is viable — but IEX's 60-min high is systematically LOW (AAPL 338.39 vs
339.37), so switching would pass the gate partly by going blind.

**2. movers vs the chase check are structurally opposed.** `intraday_tape_gate`
rejects when `0 <= dist < 0.2%` below the 60-min high; a top gainer at 11:00 ET
is by construction pinned to its high. Observed killing the only candidate of a
cycle: `PRE-FILTER VZ: tape gate — chasing_60min_high (high=$47.45,
current=$47.45, dist=0.011%, min=0.200%)`. A breakout bypass exists
(`buyer.py:1887`) but movers can **never** reach it: only `vcp_pattern.py` sets
`best_signal`, so movers candidates carry `signal_type=None` -> `is_breakout`
always False.
Surgical fix if wanted: **`screener.stock.tape_gate_chase_pct = 0.0`** —
settings-only, hot-reloads, merged at `buyer.py:1844`, makes `0 <= dist < 0`
unmatchable so ONLY the chase band dies while the falling-slope protection
survives. Better than `buyer.tape_gate.stock = false` (loses downtrend check) and
more honest than tagging movers candidates as breakouts they aren't.

## Do NOT

- **Do not lower `movers.min_dollar_volume`.** Two agents in a row proposed
  zeroing it; both were treating the symptom. Against real volume $50M is a
  light, correct safety.
- Do not assume trader and aitrader share entitlement. Verify per account with
  `/src/aitrader/tests/feed_entitlement.py`.

Related: [[alpaca-two-accounts-sip-entitlement]], [[survey-feed-delayed-sip]],
[[survey-prev-session-liquidity-columns]], [[deploys-are-owner-run]].
