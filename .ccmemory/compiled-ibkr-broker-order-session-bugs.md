---
name: compiled-ibkr-broker-order-session-bugs
description: IBKR adapter bug family: inherited guards/parsers from /src/trader silently broke shorting, session gating, stop verification, outside-RTH orders.
metadata:
  type: project
tags: [compiled, ibkr, broker, orders, session-gate, stops, shorting]
---

## Topic

`aitrader/brokers/ibkr.py` bug history, 0.15.0 → 1.53.0. Every entry here shares
one shape: code inherited verbatim from the clean-room `/src/trader` port (or
bolted on early and never revisited) silently broke a class of order or a
session fact, and each was found by an owner or a live symptom, not by test
coverage. Read together they are the case for the project's own doctrine
(CLAUDE.md §8): infra ported "for reference" carries its old opinions with it.

## Chronological arc

**0.15.0 — dashboard API lagged the MCP broker-selection model**
(`[[api-multibroker-and-version-drift]]`). `aitrader/api.py`'s `broker()` had
`IBKRBroker(client_id=80)` hardwired, ignoring `settings.broker` — broke on
the first Alpaca node it ran against (`ibkr_port not found in secrets.toml`).
Second bug in the same fix: `compute_status()` called
`list_all_open_orders()`, an IBKR-only method (needed because each IBKR
`clientId` sees only its own orders); added a `Broker` ABC default
(`get_orders(status="open")`) correct for shared-account brokers. Third:
`aitrader.__init__.__version__` was stuck at `0.10.1` while `pyproject.toml`
had advanced to `0.14.0` — `/health`/`/status` report the `__init__` string,
so the deployed dashboard mislabeled itself even though the wheel metadata
was current. Lesson carried forward: when chasing "is the deployed code
current," `grep __version__` the installed `__init__.py`, never trust
`importlib.metadata`/pip alone. Fix: `broker()` now mirrors
`broker_server.build_execution_broker` (ibkr|alpaca|myse +
`BrokerRouter`); versions synced to 0.15.0.

**Client-id coordination** (`[[broker-clientid-lease]]`). Every broker MCP
read the same fixed `ibkr_client_id=40`, so a second (interactive) session
next to the running agent collided on IBKR error 326 with no way to enumerate
in-use ids from the gateway side. Fixed with local flock coordination
(`clientid_lease.py`): agent detected by `cwd == run_dir` and pinned to 40
(stable across relays — IBKR ties cancel/modify rights to the placing
`clientId`); interactive sessions lease 110/140/170…; API hardcoded to 80.
flock means a crashed holder releases automatically, no PID-reuse race. Only
works if the agent runs ≥0.10.0 — a pre-lease agent holds gateway-40 without
an flock and a new-code broker still collides against it.

**1.24.0/1.25.0, 2026-07-03 — holiday-blind session gate**
(`[[holiday-aware-session-gate]]`). NYSE closed for Independence Day
(observed Fri 7/3); both live nodes reported stock open and surveyed a dead
market on stale quotes. Root cause: `get_market_session` was pure
weekday+9:30-16:00 time math with zero holiday awareness — the original
`/src/trader` IBKR driver consulted Alpaca's `/clock` here, and the
clean-room port dropped that cross-broker call "in favor of pure time math,"
taking the holiday correctness with it, and the ABC docstring then codified
the blindness. Fix gated stock-session math on each broker's own calendar
(Alpaca `/v2/calendar`, IBKR SPY `liquidHours`), cached per ET date, with
unreachable-calendar falling back to the old weekday math (never cached).
1.25.0 did the same for IBKR forex/futures availability off live
`tradingHours` windows of representative contracts (EUR/USD, front-month
ES). Structural rule surfaced here: a `@route_to` method must never call
another `@route_to` method (pool re-entry / nested `asyncio.run` deadlocks);
shared logic has to live in undecorated helpers the routed wrappers await.

**1.32.3, 2026-07-06 — stop verification was status-blind**
(`[[stop-verify-must-check-order-status]]`). MSFT sat naked ~4 days while
every cycle reported it protected: a stop's cancel had jammed in
`pending_cancel` (Alpaca bug, can't cancel via API), which also reserved all
shares so a replacement stop was rejected for insufficient qty — but the real
bug was cognitive: the constitution's MATCH/VERIFY steps checked only
`(symbol, side, qty)` and "has an order id," never the order's STATUS. Fix:
a forced table, one row per position, cells read off `get_orders`, with a
WORKING? column — protection counts only for
`{new, accepted, held, resting, partially_filled}`;
`pending_cancel/pending_replace/canceled/replaced/rejected/expired/filled` =
NOT protection, place fresh. General doctrine this reconfirmed: prose/summary
checks get a hollow pass from the model; only a forced table with tool-read
cells binds it.

**1.45.0 — snapshot zeros + an MCP bypass, found by reading itrader's own
transcript** (`[[futures-zeros-and-mcp-bypass]]`). Two unrelated things in
one session. (a) `get_snapshot`/`get_snapshots` had `"s": 0.0, "t": ""`
literally hardcoded for futures instead of reading `ticker.lastSize`/
`lastTimestamp` — fixed; separately, `dailyBar` h/l/v were genuinely zero
because the linked paper account lacks a CME futures market-data
subscription (an IBKR account-config gap, not a code bug — not fixable
here). (b) The agent, needing bulk bars, decided the broker MCP would dump
too much JSON into context and instead curled the dashboard API's own
`/bars` endpoint directly — an unsanctioned side channel on a
dynamically-allocated port meant for the UI. Fix: added `get_bars_csv` (same
pattern as the existing snapshot CSV tools) to remove the actual motivation,
plus a constitution rule — broker/market data ONLY through declared broker
MCP tools, sandbox may process a file a tool produced but never fetch data
itself.

**1.46.0, same session — the long-only guard**
(`[[ibkr-long-only-guard-removed]]`). itrader's own transcript stated
directly that every short-side candidate had been unactionable the whole
time. Root cause: `verify_position_for_sell()`, ported verbatim from
`/src/trader` and present since aitrader's first commit, silently raised on
any sell with `held_qty <= 0` — called from all four order-placement
methods. Not an IBKR account restriction; Alpaca's adapter has zero
equivalent check. An undocumented `side="sell_short"` half-workaround
existed but was wired into only one of four methods and never exposed in
any tool docstring, so the agent had no way to discover it. This is the
same class of failure CLAUDE.md §8 already names — inherited policy baked
into infra contradicts "the agent owns ALL sizing/direction." Fix: deleted
the guard and all four call sites; a short that genuinely can't fill (e.g.
crypto, no margin mechanism at the venue) now surfaces as the broker's own
rejection at order time, same as Alpaca always did.

**1.47.0, same night — the shorting card, and why draft 1 was rejected**
(`[[card-shorting-added]]`). Following the long-only-guard fix, the owner
wanted the underlying fact (shorting works; here is the risk shape) recorded
neutrally, separate from the incident narrative. First draft read as
encouragement despite intending neutrality — "not riskier-by-policy," "mirror
of a long," "stop discipline matters MORE" were all persuasive or
prescriptive rather than factual, and one claim was flatly wrong (a stock
short has uncapped loss vs. a long's ~100%-capped loss; a resting stop does
not cap loss through a gap/halt/squeeze). `ask_gpt` review forced a rewrite
to mechanics-and-exposures only, with the closing line made structural: the
card records execution mechanics and short-specific exposures only, and does
not alter selection/sizing/direction, which are defined elsewhere. This
episode is why `constitution-edit-protocol` was broadened same night to cover
every curated card under `prompts/ccmemory-seed/*.md`, not just
`constitution.md` — a card is read with constitution-level authority, so
sloppy framing in a small file biases behavior as much as a constitution
edit would.

**1.49.6, 2026-07-13 — legacy-format session-close parser**
(`[[ibkr-session-close-modern-format-parse-bug]]`). itrader reported stock
open 54 minutes past the real 16:00 ET close. `session_close_from_gateway`
had its own bespoke slice-based parser assuming IBKR's legacy
`YYYYMMDD:HHMM-HHMM` liquidHours format; IBKR's actual current format is
`YYYYMMDD:HHMM-YYYYMMDD:HHMM` (a second date stamp on the close side), which
made the slice parser read `20:26` out of a string meaning `16:00` — a
4h26m overshoot matching the live symptom exactly. The sibling function for
forex/futures (`class_windows_from_gateway`) already used a shared
regex-based `parse_trading_hours` helper that handled the modern format
correctly; `session_close_from_gateway` was older and was never migrated
onto it when modern-format handling was added elsewhere. Fix: point both
call sites at the same helper. Notable near-miss: the agent's own journal
narrative that cycle correctly said "Post-close" despite the tool saying
`stock: true` — a capable model silently routing around a broken fact is
not a substitute for the fact being right, and a weaker model has no track
record of catching that kind of implicit contradiction.

**1.53.0 — missing `outsideRth` on stop/market orders, and an unaudited
venue "fact"** (`[[outside-rth-missing-on-stop-and-market-orders]]`). The
constitution asserted as settled venue fact that "futures stops rest
`presubmitted` and DO NOT FIRE," sourced to a 1.36.2 changelog bullet
(2026-07-09) whose *Why* justified only the stock-side fix riding alongside
it — the futures half had no diagnosis, no order id, no observation, and
was carried forward as fact for two weeks. General lesson: a claim that
rides along in a *Changed* bullet whose *Why* covers a different bug is
unaudited; check whether the *Why* actually covers what's being asserted.
The plausible mechanism: `place_stop_order`/`place_market_order` had no
`outside_rth` parameter at all (unlike `place_limit_order`/
`place_stop_limit_order`, which had it but defaulted False) — every stop or
market order ever sent used IBKR's default `outsideRth=False`, and IBKR
evaluates a resting stop's trigger only during the contract's RTH. On a
~23h futures contract with ~6.75h RTH the stop is inert most of its life;
on stocks the same code path is invisible because stocks barely trade
outside RTH. The self-managed-exit mitigation ("market out yourself") shared
the same defect via `place_market_order`. Fix: `resolve_outside_rth()` —
`None` (AUTO) → True for futures/forex, False otherwise, explicit value
wins — applied to all four order methods. Filed UNVERIFIED pending a live
A/B test (paired stop with the flag set vs. unset, on the same tape, plus a
market-order flatten) because a plausible fix for an unaudited claim is
still not a confirmed one — the constitution's self-managed-exit rule for
futures stays in force until that test runs and is recorded.

## Recurring failure mode across all of the above

Every incident here is inherited-or-unexamined code, not a fresh design
mistake: a guard (`verify_position_for_sell`), a parser
(`session_close_from_gateway`), a missing kwarg (`outside_rth`), a hardcoded
stub (snapshot `s`/`t`), or an unaudited changelog claim, sat untouched until
a live symptom or a direct owner read of a transcript surfaced it. None of
these were caught by test coverage before they were caught by production
behavior. The standing countermeasure that came out of this arc is
`constitution-edit-protocol` (backup + higher-order-model review before
landing any prompt-level claim), because the same session that fixed
1.46.0/1.47.0 showed that a wrong "fact," once written down with
constitution-level authority, is read and acted on exactly like a true one.
