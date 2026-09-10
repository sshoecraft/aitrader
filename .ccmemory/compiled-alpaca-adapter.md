---
name: compiled-alpaca-adapter
description: Alpaca broker adapter history: broker-model split, TIF/side/rounding/bars-window bugs, crypto stop-limit and bracket fixes, feed entitlement gotchas.
metadata:
  type: project
tags: [compiled, alpaca, broker, crypto, data-feed, orders]
---

# Alpaca broker adapter: quirks the execution/data layer had to absorb

Alpaca is one of three execution backends behind aitrader's `Broker` ABC
(`ibkr` default, `alpaca`, `myse`), with an independent `data_broker` split so
one account can front bars/snapshots for a different execution broker
(`settings.broker` picks execution; `settings.data_broker` + `data_broker_types`
route stock/crypto data elsewhere; `BrokerRouter` does the split;
`AlpacaBroker` covers both roles) — [[data-execution-broker-split]]. itrader is
the concrete instance of this: it EXECUTES on IBKR and uses Alpaca only as a
data source, so `install.sh` does not auto-enable itrader's services the way it
does for a same-broker node (`broker=ibkr` requires the gateway up first, then
a manual enable+restart sequence; restart is not optional on upgrade — a
running unit ignores `enable --now`) — [[itrader-broker-is-ibkr-alpaca-is-data-only]].

## Adapter correctness bugs (all faithful ports of `/src/trader`, not aitrader regressions)

- **Case-sensitive TIF/side with silent fallback.** Alpaca's `tif_enum`
  lowercase-keyed dict + `.get(tif, DAY)` turned uppercase `"GTC"` into `DAY`
  silently; fixed 0.13.1 (`.strip().lower()`, `ValueError` on unknown).
  `side_enum`'s `BUY if side=="buy" else SELL` turned any non-exact case
  (`"BUY"`) into a silent **SELL** — wrong direction, no error; fixed the same
  release. IBKR carried the identical pair of bugs independently (adapters
  don't share code): TIF fixed 1.12.1 after a GTC stop silently recorded as DAY
  (would have expired unprotected into a catalyst); SIDE is still latent there,
  masked only because the constitution mandates lowercase and the agent
  complies — [[alpaca-tif-case-insensitive]].
- **`get_bars(start=...)` semantics differ by broker.** IBKR pads `start`
  backward into a duration; Alpaca returns bars strictly chronologically FROM
  `start` and gives zero if `start` lands after the last session bar (weekend/
  holiday/pre-open). Bit the dashboard's 1D VTI benchmark overlay on the Alpaca
  node (empty on non-trading days); fixed by widening the VTI lookback to 7
  days, broker-agnostic. Lesson: something that works on one broker's data path
  and not another means suspect windowing semantics first —
  [[alpaca-vs-ibkr-bars-start]].
- **`/status` degraded by a single hung Alpaca REST endpoint.** Alpaca's paper
  `/v2/orders` went unresponsive (~20s) while `/v2/account` and `/v2/positions`
  answered in 0.2s; `compute_status()` called open-orders unguarded and
  `/status` holds a lock, so every poller queued behind it. Fixed 0.15.2: only
  account+positions are critical in `/status`, orders/classification are
  best-effort; added a urllib3 Retry adapter (`connect=3`, `read=0` — never
  retry a read timeout, since that could double-submit an order POST) and
  tightened timeout to `(connect=5s, read=12s)` — [[api-status-resilience-alpaca-http]].
- **No sector/industry data at all.** Alpaca's API exposes no fundamentals;
  `get_classification` wasn't on the ABC and only IBKR implemented it, so every
  Alpaca-node call raised `AttributeError`, swallowed into "Unclassified."
  Fixed 1.14.0 by sourcing sector/industry from Yahoo's keyless search endpoint
  (not the crumb-gated `quoteSummary`), exact-matching the symbol and
  normalizing `BRK.B`→`BRK-B` for the query — factual reference data, not a
  screen — [[alpaca-sector-via-yahoo-search]].
- **`get_market_schedule` showed forex/futures on Alpaca**, a broker that has
  neither. The calendar module (`market_calendar.week_schedule()`) is
  deliberately broker-agnostic (no live connection, shared with the scheduler
  MCP), so `get_market_schedule` now filters its output through a static
  `BROKER_ASSET_TYPES` map (`alpaca: {stock, crypto}`) rather than making the
  calendar itself broker-aware — [[market-schedule-broker-scoping]].
- **`close_position` blocked by the position's own protective stop.** Alpaca
  reserves a position's qty against its own resting orders (code 40310000,
  `"insufficient balance"` — reads like a cash problem, isn't; `balance` is
  position qty). Since every crypto entry gets a stop on fill, this is the
  NORMAL state of a protected position, so the dashboard Sell button and the
  agent's `close_position` tool both hit it identically. Fixed 1.57.2:
  cancel-open-orders-then-retry-close 3× 1s apart; `/sell`/`/cancel` return 502
  with the broker's message instead of an opaque 500. IBKR is unaffected — it
  doesn't reserve qty against resting orders —
  [[alpaca-close-position-held-by-own-stop]].

## Crypto-specific order handling

- **No naked stop-market on crypto.** Alpaca crypto only accepts stop-limit.
  Constitution step 9(c) said "use stop-market, not stop-limit" — correct for
  equities, broken for crypto, and hit live trailing an XRP stop. Fixed 1.28.1:
  `place_stop_order` auto-routes crypto to stop-limit (limit = stop×0.995
  sell / ×1.005 buy). Trailing must MOVE the existing stop via `modify_order`,
  never place a second one — the coins are already held by the resting stop
  (`qty_available≈0`) so a fresh full-qty stop gets rejected for insufficient
  quantity — [[alpaca-crypto-no-stop-market]].
- **Crypto stop rounding to 2dp caused a real loss.** `modify_order`'s
  `round_price(price, symbol or "")` treated an omitted symbol (the agent's
  normal trail call) as a stock → rounded 1.165 to 1.17, 0.3% under market →
  instant wick-out of a large XRP position; the agent misread the stop-out as
  a tool bug, re-bought higher, and stopped out again (day P&L +$387 →
  ~−$1,100 on churn). IBKR's `modify_order` carried the identical un-branched
  `round(x,2)` for crypto, latent since IBKR crypto was paper-untradeable at
  the time. Fixed 1.30.0 in both adapters separately (no shared rounding path
  between them) — [[modify-order-crypto-rounding-churn]].
- **Crypto volume is venue-only, not market liquidity.** Alpaca crypto data
  comes exclusively from Alpaca's own thin exchange (v1beta3 dropped
  third-party/Kraken data); `day_volume`/`rel_vol` are Alpaca's in-house COIN
  units, and quote-derived bars legitimately show 0 volume. An equities-style
  volume floor made every crypto row look dead. Fixed in the data layer
  (1.36.2: keep volume fractional, not `int()`-floored, plus docstring/notes
  disclosure) but a running agent kept templating "PASS (low volume)" off its
  own journal tail even after the fix — corrected via a knowledge-channel push
  (1.36.3) and, separately, in-place repair of the tainted journal rows so the
  bad reflex wasn't re-seeded on relay — [[crypto-volume-venue-only]].
- **Crypto bracket orders are the actual fix for the entry/stop wash-trade
  conflict.** Alpaca rejects a resting opposite-side stop while the entry is
  still working (code 40310000, "potential wash trade... use complex orders"),
  so the constitution's normal entry-then-stop pattern is structurally broken
  for a new crypto position from flat. `place_bracket_order` sequences entry →
  wait for fill → then the stop, so the two orders never coexist; live-verified
  both the fill path (stop attached 184ms after fill, no rejection, stop qty
  adjusted down for the crypto fee taken from the asset) and the 300s timeout
  path (entry cancelled cleanly, no orphan, no position). The version shipped
  before this fix had it broken in five ways at once: entries always market
  despite a limit_price param, target never placed, non-fill raised (retry
  storms), a failed stop swallowed by bare `except: pass`, and 2dp rounding
  turning a $0.153 stop into $0.00 — same rounding defect as
  [[modify-order-crypto-rounding-churn]] living in a second function. The
  cleanup (cancel-on-timeout) lives INSIDE the blocking 300s call, so
  interrupting it mid-wait strands the entry — [[crypto-bracket-is-the-wash-trade-answer]].

## Data feed entitlement

- **Default feed was silently stale.** `get_stock_bars` hard-defaulted to
  `DataFeed.SIP` on an IEX-only account; SIP bars degrade to ~15min-stale with
  no error (not a 403), defeating the constitution's 5/15-min momentum checks.
  Fixed 1.20.1: `config.alpaca_data_feed` (default `iex`), threaded through
  `resolve_feed()` at every construction site — [[alpaca-data-feed-iex-default]].
- **Two Alpaca accounts, not one, and entitlement fails silently three
  different ways.** atrader+itrader share one Algo Trader Plus (real-time SIP)
  key; `/src/trader` uses a separate free/basic key (403 on SIP). Measured:
  IEX under-reports real volume ~27x; `delayed_sip` matches SIP volume exactly
  15.0 min behind, free to use for anything not needing the live print. Silent
  failure modes seen: SIP snapshots 403 loudly but SIP bars just go quietly
  stale; some paths return IEX's numbers under `feed=sip` without erroring;
  `resolve_feed` itself swallows a 403 and falls back, so testing through it
  masks what's actually being tested — always measure via
  `tests/feed_entitlement.py`, which calls the SDK directly. Never lower a
  liquidity floor to compensate for an entitlement gap — two agents tried
  that and were both treating the symptom, not the feed —
  [[alpaca-two-accounts-sip-entitlement]].
- **"Stuck" paper orders were never stuck.** A 2026-06-22 session wrongly
  diagnosed Alpaca's paper matching engine as broken. Actually: paper fills
  trickle gradually against the thin IEX tape (0 → partial → full over
  minutes, not instant); `status: "new"` on a GTC stop is the correct armed-
  and-waiting state, not inert; `qty_available: 0` is expected when the full
  position is reserved by its own protective stop (cancel the stop to free
  shares for a different sell). Also: MCP `place_*` tools default `tif="day"`,
  which Alpaca crypto rejects (needs gtc/ioc) — worth auto-coercing —
  [[alpaca-paper-fills-gradual-iex]].
