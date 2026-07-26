---
name: get-bars-80-day-default-context-blowout
description: 1.53.1: get_bars with no start/limit = 80 CALENDAR days regardless of timeframe (1Min crypto = ~115k bars) — killed an atrader session; MCP now defau…
metadata:
  type: project
tags: [get_bars, context, alpaca, broker-mcp, 1.53.1, atrader]
---

# get_bars' 80-day default was a context bomb on intraday timeframes (1.53.1)

## Symptom
atrader read 15-minute AVAX/USD bars, said "I'll check the 1-minute bars for
micro-structure," and the next line was `Context limit reached · /clear to
continue`. Local vLLM model, 256k window.

## Root cause
`aitrader/brokers/alpaca.py` `get_stock_bars`/`get_crypto_bars`: an omitted
`start` resolves to `now - 80 days` — a fixed CALENDAR window, **independent of
timeframe**. IBKR's driver never had this (`bars_needed = limit or 80` — 80
BARS), but every stock/crypto call routes to Alpaca.

| timeframe | bars in 80d (24/7 crypto) | ~JSON (95 chars/row) |
|---|---|---|
| 1Day | 80 | 8 KB |
| 15Min | 7,680 | ~700 KB |
| 1Min | 115,200 | ~11 MB |

The 15-minute call alone was most of the window; the 1-minute call fits in no
context that exists. The agent then reads only the tail (~27 of 7,680 bars).
The `limit` param already existed and was never the problem — the DEFAULT was.

## Fix (broker MCP 0.11.0 → 0.11.1, `aitrader/mcp/broker_server.py`)
- `get_bars` sets `limit = BARS_DEFAULT_LIMIT` (80) when NEITHER `limit` NOR
  `start` is given → routes through the driver's existing `latest_n_intent`
  path → last 80 bars of that timeframe.
- New `cap_bars(data)`: hard caps `BARS_PER_SYMBOL_CAP=500` /
  `BARS_TOTAL_CAP=1500`, newest kept. Catches what a default can't (explicit
  `start` on 1Min, 30 symbols at once).
- Truncation is never silent: a lowercase `notice` key (cannot collide with an
  uppercase symbol) names the drop count + points at `get_bars_csv`.
- `get_bars_csv` stays UNCAPPED and un-windowed on purpose — its rows land on
  disk, so it is the escape hatch the cap points at.

## Deliberately NOT changed
- The driver keeps its 80-day default: the fix sits at the MCP boundary because
  that is where context lives, and the same driver method serves `get_bars_csv`
  (disk) and the dashboard `/bars` (HTTP), neither of which wants an 80-bar
  ceiling. Calling the driver directly with an intraday timeframe and no `start`
  is still a foot-gun.
- `prompts/constitution.md` steps 4/4a/4c say "pull 5/15-minute bars" without
  naming a `limit` — that unlimited call is now correct on its own; naming a
  limit there would need the [[constitution-edit-protocol]] review.

## Verified
`cap_bars` slicing arithmetic only (integer row slots, no market data): passthrough
under cap with `notice=None`; 2,000→500 newest-kept; 8×500→187 each (1,496);
`{}`/`None` clean. Byte-compiles. NOT run against a live Alpaca call.
