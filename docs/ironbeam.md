# Ironbeam backend (`aitrader/broker/backends/ironbeam.py`)

A futures-only backend for the broker daemon (`docs/broker.md`): an Ironbeam
account through its API v2 or v3 (REST plus one WebSocket stream), chosen by
`broker.toml [ironbeam] api`. It serves the same 27-tool surface as the IBKR
and TradeStation backends, in the same IBKR-shaped dicts. The trader, the
recorder, the dashboard and the watchdog cannot tell which backend, or which
API, is behind them. The v3 differences are in "API v3" below.

Ironbeam's own API references are kept here:
- **`docs/ironbeam-api-v2/`**: v2, the API this backend uses.
  - `reference.html` is the page served at docs.ironbeamapi.com. It is
    self-contained, so it opens in a browser.
  - `openapi.json` is the OpenAPI 3.0.3 spec embedded in that page (API
    version 2.1, 58 paths).
- **`docs/ironbeam-api-v3/`**: v3, served at ironbeamapi.com/v3/docs, with
  different paths and a larger surface.
  - `openapi.json` is its REST spec (185 paths, including `/order/modify`,
    `/order/flatten` and `/order/updates`).
  - `stream-spec.json` covers its WebSocket feeds.
  - `guides/` holds Ironbeam's 11 guides, among them `order-lifecycle`,
    `order-types-and-tif`, `reconciliation-guide` and `changelog`.
  - `reference.html` is only the viewer shell. It loads `/v3/openapi.json`
    from Ironbeam's site, so read the spec file itself.

Shared with the TradeStation backend:
- `exchange_hours.py`: market hours from exchange calendars;
- `cost_basis.py`: realized P&L by average cost.

## Configuration

`broker.toml`:

```toml
[broker]
backend = "ironbeam"

[ironbeam]
environment = "demo"        # "demo" (simulated) or "live": the API this talks to
api = "v2"                  # "v2" (default) or "v3"
# host = "..."              # only to name a deployment other than the default:
                            #   v2 demo.ironbeamapi.com / live.ironbeamapi.com,
                            #   v3 api.ironbeamapi.com (demo only; no live v3 host is known)
accounts = []               # account ids to use; [] = the login's accounts

[ironbeam.commission_per_contract]   # all-in, per contract per side, by root
MES = 1.04                           # Ironbeam's fills carry no commission;
default = 2.50                       # rates by tier: docs/ironbeam-fees.md

[ironbeam.roles]
trader    = 30
dashboard = 80
```

`secrets.toml` (mounted into the broker only):

```toml
[ironbeam]
username = "..."     # the account number
api_key  = "..."
# password = "..."   # sent only if Ironbeam refuses the username + key alone
```

Ironbeam documents a retail sign-in as the username and API key alone. The
open-source client sends the password too. The backend tries the documented
form first, and adds the password only if that is refused and one is
configured.

A refusal of the credentials (400, 401 or 403) is final for the process:
every later sign-in fails with the same message without asking Ironbeam,
until the broker restarts with corrected keys. On live, a key refused as
"Invalid api key for this user" and then retried by the stream's reconnects
(1, 2, 4 s) had the caller answered "403: quarantined" within seconds.

The demo and live environments have separate keys, and the key belongs to
one username, which is that environment's account number (8 digits). A live
key is refused with the demo login's username, and with the email address
the account was opened under.

## API access

- Ironbeam issues API credentials (demo first) to an account funded with at
  least $1,000. Request them at ironbeam.com/api or on 312-765-7200.
- The API is free in any month with 5 or more contracts traded; otherwise it
  starts at $249/month.
- Demo's free data is 10 minutes delayed. Real-time data on demo is a
  $99/month add-on.

## Accounts and ids

Ironbeam's docs show an orderId as `<account>-<number>`. On demo it was
`10789381793652034829-137792297`, with no account in it. The daemon scrubs
every account id from what it returns, and an id holding one would become
`[account]-<number>`, which nothing could act on. So an id that begins with
the account is shown without it (`short_id`), and the account is put back
for Ironbeam (`full_id`). An id like the demo's passes through unchanged.

Straight after a sign-in, Ironbeam answered the account list empty once and
listed the account a moment later; `load_accounts` asks again, up to four
times.

There are no client ids: one token serves every role, and each order this
broker placed is remembered with the role that placed it
(`<state_dir>/ironbeam/orders.json`):

- `mine`, `open_orders(all_clients=false)` and `cancel_my_orders` use it;
- `modify_order` and `cancel_order` refuse an order placed elsewhere.

## Contracts

Ironbeam's symbol is `<MIC>:<root>.<month code><yy>`, e.g. `XCME:MES.Z26`.
That symbol is the native id (`exch_sym` in every contract dict).

| Spec | Ironbeam symbol |
|---|---|
| `{"symbol": "MES", "expiry": "202612"}` | `XCME:MES.Z26` |
| `{"symbol": "MCL", "expiry": "202701"}` | `XNYM:MCL.F27` |
| `{"symbol": "MES"}` (or `CONTFUT`) | the nearest listed month still trading (Ironbeam has no continuous series) |
| `{"exch_sym": …}` / `{"local_symbol": "XCME:…"}` | used as given |

The exchange is the spec's (CME, CBOT, NYMEX, COMEX), or the root's listing
exchange from `ROOT_MICS`, or Ironbeam's symbol search for a root not in it.

In a contract dict:
- `exchange` is named as IBKR names it;
- `expiry` is the contract month, from the symbol;
- `multiplier` is dollars per point, worked out as tick value ÷ tick size
  from the security definition (Ironbeam gives no multiplier field).

Price × multiplier is dollars, so the price magnifier is 1.

Stocks, forex, crypto and IBKR `con_id`s are refused: futures only.
Options on futures are not offered by this backend.

## Orders

| Surface | Ironbeam |
|---|---|
| MKT LMT STP "STP LMT" | MARKET LIMIT STOP STOP_LIMIT |
| tif DAY GTC | DAY GOOD_TILL_CANCEL |
| everything else | refused, with the reason |

Refused:
- trailing stops ("currently not supported");
- IOC, FOK, GTD and good_till;
- oca_group on v2 (on v3: "Exits on the position");
- cash_quantity;
- a time-in-force change.

**No duplicate protection.** Ironbeam takes no client order id. A placement
whose reply carries no order id is reported with its `strategyId`, and the
caller is told to check `open_orders` before placing again.

**Brackets.** The stop-loss and take-profit go on the entry
(`stopLoss`/`takeProfit`), and Ironbeam is meant to create them as the
entry's child orders. Forum reports say absolute prices sometimes produced
no children. So after placing, the backend reads the entry back. If it has
fewer than two children, the entry is cancelled and the bracket refused. An
entry is never left working without its stop.

A bracket exit is modified by its own `order_id`. A bracket's quantity
cannot change; cancel it and place it again.

**A v2 bracket is re-created when one of its exits is cancelled.** Ironbeam
cancels the whole bracket and places the entry and the remaining exit again
under new order ids. Nothing in its records links a new id to the old one:
the new order carries a new `strategyId` (the old one + 1) and no field
naming what it replaced (demo, reproduced twice). An order known only by the
id it was placed under would read as another program's from then on, and
could be neither modified nor cancelled. So:

- `cancel_order` on a bracket exit takes a snapshot of the bracket first. It
  then finds each member that stopped working and the order that took its
  place: working, not listed before, held by nobody, and the same contract,
  side, size, type and prices. That order is recorded under the member's
  owner (`orders.json`, with `replaces`). The result's `replaced` maps old id
  to new id.
- `modify_order` on a bracket member does the same, matching the changed
  member at its new price.
- `cancel_my_orders` and `close_position` cancel entries before exits. They
  then sweep for re-created orders, adopt and cancel them, for up to four
  rounds. Without the sweep a re-created entry and stop survived a close and
  could open a new position.

A member still working under its own id needs nothing, and the search ends
after 3 s.

**`preview_order`.** Ironbeam has no order preview. This checks the order's
form, and returns the contract's initial and maintenance margin for this
account (per contract and for the order), its margin schedule, the available
net liquidity, and the configured commission.

## Market data

- **`quote`:** REST quotes. A symbol Ironbeam answers nothing for (not yet
  subscribed this session) is subscribed on the stream, up to Ironbeam's 10
  symbols, and asked again.
- **`depth`:** REST depth, with price, size and order count per level.
- **`bars`:** Ironbeam has no REST bars. The backend opens a stream and
  subscribes a time-bar indicator with a history load (`loadSize`). It then
  collects the bars delivered, both as `ti` bar frames and as `i` indicator
  rows matched to the subscription's `valueNames`, until the stream goes
  quiet, and unsubscribes.
  - The bar sizes are 1 minute to 1 day.
  - `end` must be now, because the history loads back from the present.
  - How and how much history Ironbeam delivers is what the demo run settles.
- **Market hours:** Ironbeam publishes none. They come from the futures
  product's CME Group calendar (`exchange_hours.py`). A root with no
  calendar is refused, never given another product's hours.

## Fills and realized P&L

Ironbeam's fills endpoint returns executions, each with its own
`orderUpdateId`, which becomes `exec_id`. It takes no date range and
documents no depth, so every fill seen is kept in
`<state_dir>/ironbeam/fills.json` (35 days).

Ironbeam's fills carry **no commission and no realized P&L**:
- the commission is `commission_per_contract` × quantity, when configured;
- `realized_pnl` is computed by average cost (`cost_basis.py`), net of both
  sides' commissions as configured.

The basis starts from the account's positions the first time the ledger runs.
Fills from before then have no realized P&L.

**Repeated fill reports.** A fill that adds nothing to its order is a
repeated report of an execution already taken, not a second execution. Two
tests decide it, both on Ironbeam's own fields:
- its `fillTotalQuantity`, the order's running total, is no higher than the
  order has already filled;
- with no running total, it would take the order past its `quantity`.

Such a report is kept under `duplicates` in `fills.json`, logged, and left
out of the fills and the basis. On 2026-12-15 the demo account reported one
6A sell twice, 17 ms apart under two ids, on an order for 1. Ironbeam also
listed two 6A positions from it. Orders genuinely filled in parts (an order
for 2 filled 1 and 1) pass both tests.

## Listed positions against the fills

`positions` is Ironbeam's `/account/positions`. Its balance (`account`'s net
liquidity, open trade equity and margin) is computed from the same list.
**The list is the account.** On the demo account it stopped matching the
fills (2026-12-14..17):
- MES, closed by a fill at 7015 on 12-16, stayed listed short. The close's
  +$170 went into cash all the same.
- 6J and M6E were listed at more than the fills held: 6J short 2 where the
  fills put 1, M6E listed as 3 and as 1 where the fills put 1.
- 6A was listed as two records from the one sell reported twice.

It looked like a stale list, and 2.22.1 was first written that way: it
refused to size `close_position` from the list. 2026-12-17 settled it the
other way:
- `close_position` bought 2 6J from the list at 12:23 UTC.
- The trader sold 1 back, trusting the fills, and the list showed short 1.
- At 13:14–13:16 the trader bought back every listed position.
- Ironbeam then listed nothing, with no margin, and net liquidity went from
  $51,028.75 (cash $51,285, open equity −$256.25) to $51,005, all cash.

The fill ledger at that moment held long 6J 1, M6E 3, MES 1 and 6A 1:
positions the account did not have.

So:
- Each position row carries Ironbeam's `position_id` and `date_opened`; one
  contract can be several rows, and its position is their sum.
- `close_position` sizes from the list.
- The fill ledger's basis is brought to the list on every `positions` read
  (`FillLedger.reconcile`). A contract whose basis differs is seeded again
  from the listed net and the rows' average price, logged, and kept under
  `reconciled` in `fills.json` with both numbers. Realized P&L is then
  figured against the account's own book.

A list read a moment before it shows a fill just taken seeds the basis back,
and the next read sets it right. A fill in the same contract between the
two reads would be figured against the older position.

## The stream

`Backend.start()` signs in and starts one WebSocket:

1. `GET /stream/create` returns a stream id.
2. The backend opens `wss://<host>/v2/stream/<id>?token=…`.
3. It subscribes the quote symbols again, if there are any.

Account updates (orders, fills, positions, balances) arrive on it unasked:

- **An order or fill frame** makes the backend read the orders from REST. It
  emits `order_status` for each change, and on any fill syncs the ledger and
  emits `fill`. Status always comes from REST, because live order frames have
  been reported carrying a status that never changes.
- **The 5-second ping** is the stream's liveness, shown in `status` as
  `stream_ping_age_sec`.
- **Any close** reopens the stream with a new id, backing off up to 60 s.

## API v3

`api = "v3"` speaks Ironbeam's v3 (`docs/ironbeam-api-v3/`). Ironbeam serves
it from its simulated deployment, `api.ironbeamapi.com`. Its live deployment
answers v2 only, so `environment = "live"` with `api = "v3"` is refused
unless `host` names a live v3 deployment Ironbeam has given. The demo key
signs in to both APIs.

| | v2 | v3 |
|---|---|---|
| Sign-in | `POST /v2/auth` username + `apiKey` | `POST /v3/auth/login` `apikey` alone |
| Accounts | `/account/getAllAccounts` | `/reference/userInfo` |
| An order | one id per order; a bracket is three | one `orderId` with legs (MAIN, STOP_LOSS, TAKE_PROFIT) |
| Orders read | `/order/{account}/ANY` | `/order/updates` |
| Cancel | `DELETE /order/{account}/cancel/{id}` | `POST /order/cancel`, a leg by `legs:[{role}]` |
| Modify | `PUT /order/{account}/update/{id}` | `PUT /order/modify`, by leg role |
| Fills | `/account/{account}/fills` | `/account/fills`, today's only; `orderId` is `<account>-<legId>` |
| Bars | stream: time-bar indicator, `loadSize` | stream: `indicators` feed, bars mode, `barsToLoad` |
| Stream | `wss://<host>/v2/stream/<id>?token=` | `wss://<host>/stream`, bearer token, `hello` frame first |
| Your own order id | none | `clOrdId`, echoed on every read |

**Ids.** A v3 entry shows as its `orderId`. Its exits show as
`<orderId>.SL` and `<orderId>.TP`, each with the entry as `parent_id`, and
they are cancelled or moved by those ids. Cancelling the entry's id cancels
the whole bracket. Once the entry has filled, that is refused: the trader
cancels its stop or target by their own ids, so a cancel never silently
strips a position's protection. A v3 status of `REPLACED` means modified
and still working, unlike v2's, and is read as working.

**Ownership without orders.json.** Every v3 order carries
`clOrdId = "ai<client id>:<order_ref>"`. An order the book does not hold is
still known as this broker's by its tag.

**Exits on the position.** `place_order` with an `oca_group` places a STP or a
LMT that closes the whole position, as Ironbeam's `POSITION_STOP_LOSS` or
`POSITION_TAKE_PROFIT` at an absolute price. The group's name is not sent:
every such exit on a position is linked through the position. Shown on demo
by `tests/ironbeam_position_exits.py` (MES, 2026-12-22):
- a stop and a target rest together, and a plain limit beside them;
- a partial fill resizes both to what is left, in under 1 s;
- the target filling cancels the stop in 0.4 s, and the stop the target.

The exit's size is the position's, never the caller's. It is a DAY order
whatever `tif` asks. Its row carries `linked_exit`. It is moved by
`modify_order` in place; a quantity given there is only waited for.

**Bracket exits are measured from the fill.** A v3 `ORDER`'s stop and target
take only a `priceOffset`, measured from the entry's average fill price.
Ironbeam sends the exits once the entry fills; until then the order lists
only its entry. The surface still takes and shows absolute prices:

- At placement the offsets are measured from the entry price: the limit, or
  for a market entry the ask (buy) or bid (sell).
- The prices asked are kept in `orders.json` (`bracket`). Until the fill, the
  exits are shown from them, status `WAITING`.
- After the entry fills in full, the offsets are sent again, measured from
  the actual fill. The exits then rest at the prices asked; a fill at a
  better price would otherwise have moved them with it. If the fill is beyond
  an exit, nothing is moved, and the reason is kept.
- Moving an exit (`modify_order` on `.SL` with `stop_price`, `.TP` with
  `limit_price`) sends the offset of the new price from the fill, or from the
  entry price before it. Moving the entry's limit sends the exits again from
  the new limit.

**Tick size and tick value.** v3's security definitions carry neither. v3
mode reads them from v2's definitions on the environment's v2 deployment,
with the same login (a second, REST-only session). When v2 cannot answer,
the contract comes from v3 with dollars per point = contract value ÷ price
(`/reference/securityMargin`), and `min_tick` is missing.

**The stream.** One WebSocket, subscribed to `orderUpdates` for the account.
An order frame makes the backend read the orders from REST, as on v2. The
server pings every 15 s (the library answers). An application ping every
10 s gives `stream_ping_age_sec`. Ironbeam allows 3 sockets per user: the
broker's stream holds one, and bars open one at a time.

## Rate limit

Ironbeam allows 10 requests a second, and locks a caller out for 15–30 s past
that, counting the refused requests too. Every request goes through one pacer
at 4 a second. A 429 is reported as Ironbeam's lockout and never retried in a
loop.

## Proving it

- `tests/ironbeam_offline.py` covers what needs no login: symbols, order
  bodies, contract fields, ids, statuses, commissions.
- `tests/ironbeam_demo.py` drives the backend against **demo only**, on v2
  or (`--v3`) v3, and `--read-only` stops before any order:
  - sign-in, balance, positions, curve, quote, depth, hours, bars, preview;
  - a limit order placed 15% from the market, modified and cancelled;
  - a bracket, checked for its child orders, then cancelled;
  - with `--fill` (demo money): a market buy closed by `close_position`,
    then a bracket with a market entry whose exits are checked against the
    prices asked after the fill, closed by `close_position` with nothing
    left working;
  - fills and the stream's events.
- `tests/ironbeam_bracket_leg_cancel.py` (demo, `--v3`, `--modify`) shows
  what Ironbeam does to a bracket when one exit is cancelled or moved.
- `tests/ironbeam_v3_probe.py` reads v3's raw answers (`--timing` times each
  account read, `--stream-bars` prints a bars subscribe's raw frames).

  Each step prints what Ironbeam answered. Nothing about this backend is
  taken as working until that run shows it.
- `tests/ironbeam_live_readonly.py` checks **live** without trading: it
  takes the live key on stdin, can call only tools that read, and times the
  quote and the last bar against the clock to show whether the feed is
  real-time or delayed. It stops at a refused sign-in.
