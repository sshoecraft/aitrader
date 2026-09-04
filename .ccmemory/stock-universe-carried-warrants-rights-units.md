---
name: stock-universe-carried-warrants-rights-units
description: 1.70.0: "no stock worth buying" was a 5-name candidate set — Alpaca's us_equity list held ~860 warrants/rights/units that owned the floorless %-move…
metadata:
  type: project
tags: [survey, universe, rank_instruments, warrants, alpaca, 1.70.0]
---

# The stock survey was surveying warrants

2026-09-04. Owner: *"it's got 25k sitting there, markets open, and there's not
a single other stock worth buying? None? I'm finding that hard to believe."*

## What the cycle record showed

Across nine cycles that day, 34 stock `rank_instruments` calls returned **48
distinct symbols**. About half were warrants, rights and SPAC units (ACONW,
GFAIW, QUMSR, RIV.RT, AMPGZ ...) trading a few thousand dollars. The real
companies engaged with bars/measure were **five**: MU, NVDA, SNDK, TSLA, SUNB.
NVDA/SNDK were ruled the same semiconductor bet as the 48%-of-equity MU
position; TSLA failed a range check; SUNB failed on ATR + a Monday earnings
date. So "nothing else worth buying" was decided over five names. The
13,000-name question was never asked. Aug 21 had the same shape: 107 symbols,
mostly leveraged ETFs, SPAC units and warrants, one stock buy.

## Why — three structural causes, none of them the market

1. **Alpaca files warrants, rights and SPAC units under `us_equity`.**
   `get_tradeable_assets(STOCK)` passed ~860 of them (437/124/301 on the live
   list) into the universe. The constitution's mandatory FLOORLESS `pct_1d`
   call is, by construction, a ranking of those. Fixed in 1.70.0:
   `asset_types.equity_kind` / `partition_equities`, applied in AlpacaBroker
   and MYSEBroker. Name is the signal, suffix the backstop.
2. **The mandated floored lenses are all mover lenses** (pct_1d up/down,
   day_notional, rel_vol, n=3). `day_notional` returns the same megacaps every
   cycle; a stock grinding higher on ordinary volume never reaches the GATE.
   NOT changed — a constitution edit, owner undecided.
3. **The agent mangles its own tool args** (5 of 34 stock calls errored on
   `"direction": "up**,n:3"`-style inputs). Not addressed.

## What was NOT the cause

- **Stale rows.** `fresh_only` already defaults True and dropped up to 5,647
  rows per call. The five calls without it were the agent switching it off
  (pre-market, when nothing has printed today). Do not "add" stale exclusion.
- **Idle cash by choice.** The $23k was the residual of a 70%→48% single-name
  bet; the agent's own 50% ceiling and cluster rule then blocked everything
  correlated. Plus its habit of running light into a 3-day weekend.

## Classifier traps (each one is a real company that a naive rule drops)

- "unit": Energy Transfer / Plains / Kimbell are "Common Units representing
  limited partner interests"; Brookfield "Preferred Units"; NextEra
  "Corporate Units". A unit is a unit only with "each consisting of" /
  "acquisition" in the name or a `.U` / 5th-letter-U symbol.
- "right": AMX / RLX / WDH depositary shares "each representing the right to
  receive N shares". Regex excludes "right to".
- 5th-letter R is NOT used when a name is present (BHFAN, BHFAO are
  Brighthouse preferreds). 5th-letter W and U ARE reliable: on the whole
  13,393-row list every one has a matching name except PSNYW, which is a
  warrant ("Class C-1 ADS (ADW)") the suffix rule correctly catches.

## Tools

`tests/alpaca_asset_kinds_probe.py --out X.csv` dumps the live list (run as
the node user; it needs the Alpaca key). `tests/equity_kinds.py --assets X.csv`
prints per-kind counts and every symbol/name disagreement with the
classifier's call on each — read that list after any rule change.
