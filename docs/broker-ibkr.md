# IBKR Broker Driver (`aitrader/brokers/`)

Clean-room port of the IBKR broker driver from `/src/trader` for the §A.3 job:
the new standalone broker OWNS ITS OWN connection (the old driver assumed the
engine's Command module owned the IBKR connection and pumped `wait()`).

## Files
- `ibkr_connection.py` — one `IBKRConnection` = one ib_async `IB()` on its own
  daemon worker thread + persistent asyncio loop. The thread IS the ib_async
  callback pump (`run_forever()`); the socket reader delivers events with no
  polling. A 5s supervisor task confirms health and reconnects on drop.
  **Paper-only fuse** (`assert_paper`): after connect/reconnect, verifies every
  managed account id starts with `DU`/`DF` (paper). Non-paper raises
  `PaperOnlyError` and refuses, unless `allow_live=True`.
- `ibkr_pool.py` — `IBKRConnectionPool`: N connections, method-aware routing
  (`run`/`run_pinned`/`scatter_run`/`pin`). Threads `allow_live` to each
  connection. `merge_by_id` dedupes scatter results.
- `ibkr.py` — `IBKRBroker(Broker)`. Three pools (orders/status/data). Methods
  decorated with `@route_to(...)` dispatch their body onto the right pool via a
  thread-local `self.ib`. `pool_mode=True` is the default; `pool_mode=False` is
  a test path with a single directly-assigned `IB()`.
- `aitrader/futures.py` — pure data (`SPECS`, `TICK_SIZES`) + `round_to_tick`,
  needed by the order-placement methods. No cognition.

## Connection / construction
`IBKRBroker(host=None, port=None, client_id=None, pool_mode=True,
pool_sizes=None, connect_stagger_ms=250, connect_timeout=30,
idle_pump_seconds=None, allow_live=False, extended_hours=False,
secrets_path=None)`. When host/port/client_id are omitted they load from
`aitrader.credentials.load_ibkr_credentials()`. `allow_live` defaults False and
flows to every connection's paper fuse.

Lifecycle: `connect()` starts the pools, waits ready (paper fuse runs here),
validates the portfolio. `reconnect()` forces reconnect. `wait()` yields CPU
(each connection pumps its own loop). `stop()` stops all pools.

## Optional dependency (`ib_async`)
`ib_async` is declared as aitrader's optional `ibkr` extra
(`[project.optional-dependencies] ibkr = ["ib_async>=2.0.0"]`), pulled by
`install.sh` only when it runs with `--broker ibkr`. **Switching
`settings.toml`'s `broker = "ibkr"` after installing with a different default
broker does not retroactively install it** — the IBKR adapter then fails at
runtime with an opaque "requires ib_async which isn't installed" error rather
than a missing-package error at import time. Fix: re-run `./install.sh
--broker ibkr`, or `python3 -m pip install --user --break-system-packages
"ib_async>=2.0.0"` directly (note: this can downgrade `tzdata` to satisfy
ib_async's `tzdata<2026.0` pin — harmless).

## Idempotency (BRIEF §5)
Every `place_*` and `close_position` accepts `client_tag=None`, stamped onto
`Order.orderRef` via `apply_order_ref`. Bracket orders tag all three legs.
`normalize_order` surfaces it back as `order_ref`.

## Hard boundary (BRIEF §2) — what was stripped
This driver is pure primitives. From the old file the following were dropped as
cognition / non-primitive: `get_market_movers` (scanner = ranked shortlist),
`get_news` (native to Claude). The DB-backed forex-position reconstruction
(`trader.db`) was replaced with pure IBKR account-value reconstruction
(`get_forex_cash_positions`). One piece of `/src/trader` risk-engine logic
survived the port far too long and is now ALSO stripped (1.5.0, see below):
`verify_position_for_sell`, a hardcoded long-only guard that silently
rejected any `sell` exceeding held quantity as "would create accidental
short." The Alpaca clock dependency in `get_market_session` was removed in favor of pure
time math (a cross-broker layering smell — but the holiday awareness silently
went with it, so both live nodes called July 3 2026 "open"; restored in 1.3.0
via IBKR's OWN calendar, see "Session gate" below); the
`get_setting("extended_hours")` lookup became the `extended_hours` constructor
flag. The unused `pround` import was dropped.

## Availability gate (1.4.0) — forex/futures from real contract hours
The 1.3.0 gate fixed only the STOCK flag; forex/futures in
`get_available_types` were still Sun-5PM-to-Fri-5PM weekday arithmetic and
overreported on CME holiday halts (July 3 2026: Globex halts 12:00 CT but the
math said open until 17:00 ET). Now both flags come from the LIVE trading
windows of a representative contract — forex: EUR/USD IDEALPRO; futures:
front-month ES (the same proxy pattern as SPY for the stock session).
`class_windows_from_gateway` pulls contract-details `tradingHours` (NOT
liquidHours — the overnight Globex session is tradeable) and
`parse_trading_hours` (module-level, pure) converts the exchange-local
`YYYYMMDD:HHMM-YYYYMMDD:HHMM` / legacy `YYYYMMDD:HHMM-HHMM` / `:CLOSED`
entries into UTC windows using the details' own `timeZoneId` (US/Central for
CME). `class_open_now` evaluates now-in-window per call with windows cached
per (class, ET date) in `class_windows_by_date`; gateway failure returns the
caller's weekday-math answer and is never cached. Crypto stays `not
is_paper()` (Paxos is live-only); options stay `session == "regular"`.

## Session gate (1.3.0) — holiday-aware get_market_session
`get_market_session` / `get_available_types` are now routed-async and gate the
9:30-close clock math on **today's session close from SPY liquidHours** (broker
truth): a date the gateway confirms has no session is `closed` outright (no
extended windows on holidays), half-days end the regular session at the real
early close, and only when the gateway CANNOT answer (10s `wait_for`, failure
never cached) does it degrade to the old holiday-blind weekday math. One
gateway query per ET date, cached in `session_close_by_date` (None = confirmed
no-session day). Plumbing rule that shaped this: routed methods must not call
other `@route_to` methods (pool re-entry returns a raw coroutine; non-pool mode
nests `asyncio.run`) — so the bodies live in undecorated helpers
`market_session_now()` / `session_close_from_gateway()` that both routed
wrappers await directly.

**1.5.1 fix:** `session_close_from_gateway` originally parsed SPY's
`liquidHours` with its own bespoke slicer that assumed the legacy
`YYYYMMDD:HHMM-HHMM` shape — under IBKR's actual modern
`YYYYMMDD:HHMM-YYYYMMDD:HHMM` shape (the format `parse_trading_hours` above
was written to handle) it sliced into the close side's DATE digits instead
of its time digits, computing a close ~4.5h later than the real 16:00 ET
bell. `market_session_now` kept reporting `regular` (and `get_available_types`
kept reporting `stock: true`) until nearly 8:30 PM ET every trading day.
Fixed by having `session_close_from_gateway` call the same shared
`parse_trading_hours` helper `class_windows_from_gateway` already used —
one parser for both call sites instead of two. See CHANGELOG 1.49.6.

## Classification (`get_classification`)
`get_classification(symbol)` returns `{"sector": ..., "industry": ...}` from the
contract's `reqContractDetails` (IBKR `industry` → sector, `category` → industry).
Equity-only (`isinstance(contract, Stock)`); forex/crypto/futures/options return
`{}`. ETFs/funds have no industry — their `stockType` ("ETF"/"FUND") becomes the
sector so they bucket as "ETF"/"Fund" rather than "Unclassified". This is a factual
reference lookup of a security's published classification —
on the infra side of the boundary, like `asset_class`, NOT a screen or score. The
API (`enrich_positions_with_sector`) caches results process-wide.

## Forex & futures (symbols, universe, market data)
**Symbol form.** Canonical is slash (`EUR/USD`); IBKR contracts are concatenated
6-char pairs (`EURUSD`) built by `resolve_forex_pair_name` + `FOREX_CASH_MAP`.
`make_contract` calls `normalize_pair_symbol` (in `asset_types`) first, so TWS
dot notation (`EUR.USD`) is accepted — but only when both sides are ISO currency
codes, so equity share classes (`BRK.B`) are never mangled. Inversion for CAD/JPY
(`USDCAD`/`USDJPY`) and cash-balance position reconstruction are unchanged from
the port (`is_forex_inverted`, `forex_convert_for_order`, `get_forex_cash_positions`).

**Universe enumeration (1.9.0).** `get_tradeable_assets(FOREX)` returns the major
IDEALPRO pairs (`FOREX_UNIVERSE`, 12 pairs); `get_tradeable_assets(FUTURES)`
returns every `FUTURES_SPECS` contract. This is the COMPLETE list the broker
offers (raw infra enumeration, BRIEF §2) — never ranked or filtered. It mirrors
`SUPPORTED_CRYPTO`. Before 1.9.0 both returned `[]` (the old trader backfilled
the universe via its screener's `[screener] forex_universe` setting — deleted
here as cognition without replacing the enumeration, so the agent had nothing to
survey). `FOREX_UNIVERSE` directions are chosen to match IDEALPRO's standard pair
so each qualifies and round-trips through `normalize_position`.

**Market-data type (1.9.0).** `get_snapshot`/`get_snapshots` call
`reqMarketDataType(3)` so an account without a real-time subscription (paper, or
unsubscribed forex/futures feeds) returns DELAYED quotes instead of an all-zeros
snapshot; a live subscription still serves real-time. `get_snapshot` polls
briefly for the first streaming tick rather than a single fixed 1s sleep that
often read before any tick landed.

**`latestTrade.s`/`.t` and `dailyBar.t` were hardcoded (fixed 1.4.3).** Both
methods now read `ticker.lastSize` → `s` and `ticker.lastTimestamp`/
`ticker.time` → the two `t` fields (ISO-formatted); before 1.4.3 they were
literal `0.0`/`""` regardless of whether the ticker actually had data. Found
via an itrader session reading a futures snapshot as "no live data on this
node" partly because of this — the OTHER part of that read (`dailyBar.h/l/v`
also 0.0) is genuine: `ticker.high`/`low`/`volume` come back non-positive
(IBKR's "no data" sentinel, coerced to 0.0 by `px()`) when the account has no
live OR delayed market-data subscription for that contract's exchange — an
IBKR Account Management subscription question, not something this driver can
fix by itself.

**Long-only guard REMOVED (1.5.0) — was aitrader's own code, not IBKR.**
`verify_position_for_sell` was called from `place_market_order`/
`place_limit_order`/`place_stop_limit_order`/`place_stop_order` whenever
`side == "sell"`, and raised `"would create accidental short"` if `held_qty`
wasn't enough to cover the sell — silently blocking EVERY short-side stock
and futures trade, on an account whose own constitution has always assumed
shorting is available (`"longs AND the short side"`, `"hedge, or short"`).
It was carried over from `/src/trader`'s driver during the clean-room port
(present since aitrader's initial commit) and never revisited against this
project's own locked decision that the agent owns ALL sizing/risk with NO
fuses beyond paper-only (CLAUDE.md §3). `aitrader/brokers/alpaca.py` never
had an equivalent check (`docs/broker-data-feed.md` already documented "No
long-only enforcement" for Alpaca as a KNOWN asymmetry between the two
drivers) — removing it here makes IBKR match Alpaca's existing behavior,
not introduce something new. A `side="sell_short"` value existed as a
partial, inconsistent, UNDOCUMENTED workaround (skipped the block in 3 of 4
methods, explicitly raised for crypto in the 4th) — also removed; the
constitution and every MCP tool docstring only ever told the agent `side` is
`buy`/`sell`, so it was unreachable through the sanctioned interface anyway.
`place_bracket_order` never had this guard at all (an existing
inconsistency, now moot). Going forward: if IBKR itself can't service a
short (e.g. crypto shorting genuinely isn't supported via Paxos/ZeroHash),
IBKR's own rejection is the answer — aitrader's driver doesn't pre-empt it.

**Held-contract resolution (1.6.0) — an order for an existing symbol targets
what's actually held, never a fresh front-month re-resolution.** `make_contract`'s
futures branch used to call `resolve_front_month(symbol)` unconditionally on
every order placement, including for a symbol already held — IBKR's front
month rolls forward over time (and 5 days early, deliberately, to dodge
illiquid near-expiry trading), so a position opened before a roll could get
silently orphaned: a later order for the same symbol would resolve to the
NEW front-month contract instead, missing the held position entirely and
opening an unrelated new one under the same display symbol. Now
`make_contract` calls `held_contracts(symbol)` first: exactly one held
contract → use it directly (skip `resolve_front_month`); zero held → fresh
entry, `resolve_front_month` as before; MORE than one held (a roll left two
distinct-expiry contracts open under one canonical symbol) → **raises**
rather than guessing which one an order should hit. `held_qty`/`close_position`
were the same single-contract-assuming shape (`held_qty` matched only the
first same-symbol contract found; `close_position` could therefore miss a
second contract entirely) — both now go through `held_contracts`, and
`close_position` closes every distinct held contract, returning the normal
single order dict for the common case or `{"count": N, "orders": [...]}`
when it closed more than one. `normalize_position`/`normalize_order` both
carry an `expiry` field for FUT positions/orders so callers (including
`api.py`'s protective-order matching) can tell two same-symbol contracts
apart instead of treating a match on symbol alone as sufficient.

**Side case-sensitivity (1.6.0).** Every order-placement call site did
`"BUY" if side == "buy" else "SELL"` — any non-exact-lowercase `side` (e.g.
`"BUY"`, `"Buy"`) silently resolved to `SELL`, a wrong-direction trade with
no error. Replaced with `normalize_side()`, case-insensitive and RAISES on
anything that isn't `buy`/`sell` — mirrors `normalize_tif` and the Alpaca
adapter's `side_enum`, which had already fixed the identical bug.

**`outsideRth` on every order type (1.7.0) — the flag that gates a futures
stop's TRIGGER, not just its fill.** `place_stop_order` and
`place_market_order` had no `outside_rth` parameter at all, so every
stop-market and market order this driver ever sent carried IBKR's default
`outsideRth = False`; `place_limit_order`/`place_stop_limit_order` had the
parameter but defaulted it to `False`. For a stop that is not cosmetic: IBKR
holds the order server-side at `PreSubmitted` and evaluates the trigger **only
during the contract's regular trading hours**. ES regular hours are ~09:30–16:15
ET against a contract that trades ~23h, so a futures stop at the default could
not fire for most of its life regardless of price. The same code path on stocks
is invisible, because stocks barely trade outside RTH — one missing flag, two
apparent behaviors, which is the likeliest origin of the long-standing
"futures stops rest `presubmitted` and DO NOT FIRE" note in the constitution
(asserted in the 1.36.2 changelog bullet, never diagnosed).

All four order methods now take `outside_rth=None`, resolved by
`IBKRBroker.resolve_outside_rth(symbol, outside_rth)`: `None` = AUTO → `True`
for `FUTURES_SPECS` symbols and forex pairs, `False` otherwise; an explicit
`True`/`False` always wins. This is venue adaptation, not cognition
(`CLAUDE.md` §2) — it makes an order the agent explicitly requested valid for
the hours its contract actually trades, and chooses no price, size, or
direction. Same family as the forced `IOC` tif on forex/crypto market orders.
`AlpacaBroker`/`MYSEBroker` accept the kwarg for ABC parity and ignore it
(Alpaca's `extended_hours` is only valid on DAY limit orders and neither venue
offers futures).

**Status: UNVERIFIED against the live gateway.** The RTH-trigger explanation is
inferred from the code plus IBKR's documented `outsideRth` semantics; it has
not been confirmed by observing a stop fire overnight. See CHANGELOG 1.53.0 for
the paper test that would confirm or kill it, and note that until it is run,
`constitution.md`'s futures self-managed-exit rule should stay in place.

## Market calendar
The driver does NOT import `market_calendar`. The relationship is the reverse:
the resolver calls `broker.get_session_close(target_date)` (self-contained here
via SPY liquidHours). Expected resolver interface in `aitrader/market_calendar`:
`session_close_today(broker=None)`, `on_market_open(broker)`,
`resolve_and_cache(target_date, broker)`, `query_broker(broker, target_date)` —
each calling `broker.get_session_close(target_date) -> datetime|None`.
