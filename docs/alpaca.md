# alpaca — the Alpaca backend (`aitrader/broker/backends/alpaca.py`)

## What it is

The broker daemon's backend for an Alpaca brokerage account: US stocks and
crypto, through Alpaca's REST APIs (trading, market data) and two WebSocket
streams (trade updates; market data). It speaks the broker's IBKR-shaped tool
surface (`docs/broker.md`), so the recorder, the dashboard, the control plane
and broker-mcp read an Alpaca account like any other.

It exists so that a trader on the base can trade an Alpaca account
(`docs/packaging.md`). `/src/trader`, which trades Alpaca with its own broker
layer, is not changed by it.

## Configuration

```toml
# ~/.config/aitrader/broker.toml
[broker]
backend = "alpaca"

[alpaca]
environment = "paper"     # "paper" or "live": the trading endpoint, and with it which money
quote_feed  = "iex"       # quote and watched ticks: iex, sip or delayed_sip
bars_feed   = "iex"       # bars: iex or sip

[alpaca.roles]
trader    = 30
dashboard = 80
```

```toml
# ~/.config/aitrader/secrets.toml
[alpaca]
api_key    = "..."
secret_key = "..."
```

The keys are issued for one endpoint, so a paper key on `live` (or the
reverse) is refused by Alpaca with a 401; nothing the backend answers says
which endpoint it is on, and the account number and id are scrubbed from
every answer like any backend's account id.

**Feeds.** IEX is the feed every plan serves; it is one exchange's tape, so
its volume is a fraction of the consolidated figure. SIP is the
consolidated tape, real-time only on a paid plan; on the free plan Alpaca
refuses SIP data from the last 15 minutes. `delayed_sip` is a
quote-and-snapshot feed only: Alpaca's bars endpoint refuses it, which is why
`bars_feed` cannot be set to it. `/src/trader` learned each of these the hard
way (its `trader/brokers/alpaca.py` comments); the choice is the instance's,
in config, and every quote says which feed it came from.

## Where it came from, and what changed

The method bodies are `/src/trader`'s `trader/brokers/alpaca.py`, moved off
the alpaca-py SDK onto plain REST (`requests`) and WebSockets
(`websockets`):

| SDK behaviour | What it cost `/src/trader` | Here |
|---|---|---|
| validates every response against closed enums | one asset on an exchange the SDK did not know (TXSE) emptied the whole stock universe | every response read as JSON; fields passed through as Alpaca spells them |
| no request timeout | a stalled socket wedged every engine thread | 30 s on every request |
| replace request types qty as int | a fractional quantity could not be modified | quantities sent as strings |

And every place `/src/trader`'s adapter chose a price the caller did not
give is removed, because the daemon places what it is asked for:

| `/src/trader` adapter | Here |
|---|---|
| crypto stop sent as a stop-limit 0.5% through the stop | refused: send `STP LMT` with your own limit |
| bracket stop-limit defaulting to `stop_loss × 0.995` | the stop is a plain stop unless `stop_limit_price` is given |
| crypto bracket simulated (market buy, wait 300 s, then a stop, retried) | refused: Alpaca has no crypto bracket; the control plane's `enter` with exits holds a stop exactly as written |
| long-only check on every sell | not here: it is `/src/trader`'s policy and stays in `/src/trader` |

## The surface on Alpaca

| Tool | Alpaca |
|---|---|
| `status` | `/v2/clock`, the session's health, the feeds |
| `account` | `/v2/account` as summary tags (NetLiquidation, TotalCashValue, BuyingPower, RegTBuyingPower, DayTradingBuyingPower, InitMarginReq, MaintMarginReq, Long/ShortMarketValue, PatternDayTrader, DayTradeCount); `pnl` filled in by the daemon |
| `positions` | `/v2/positions` (a coin's position, named BTCUSD there, is reported under BTC/USD like everywhere else) |
| `search_symbols` | the active asset list: exact symbol, then symbol prefix, then name |
| `contract_details` | `/v2/assets/{symbol}` with its trading facts (tradable, shortable, easy_to_borrow, fractionable, price and size increments) and hours |
| `market_status`, `get_market_schedule` | stocks: `/v2/calendar` (session_open..session_close every session, open..close the regular one; holidays are the weekdays it omits, early closes carry their own times), in IBKR's hours format; crypto: continuous |
| `quote` | `/v2/stocks/snapshots` (quote_feed), `/v1beta3/crypto/us/snapshots` |
| `bars` | `/v2/stocks/bars` (bars_feed, unadjusted), `/v1beta3/crypto/us/bars`, paged; the window is `duration` back from `end` and the last `max_bars` are returned (Alpaca has no "last N" mode); `use_rth` keeps intraday stock bars inside the calendar's regular sessions; nothing under a minute |
| `scanner` | `TOP_PERC_GAIN` / `TOP_PERC_LOSE`: the screener's movers; `MOST_ACTIVE` / `TOP_TRADE_COUNT`: most actives by volume / trades. US stocks; no filters |
| `news` | `/v1beta1/news`: headline, summary, link and each article's source |
| `place_order` | `/v2/orders`: MKT LMT STP "STP LMT" TRAIL; tif DAY GTC IOC FOK OPG CLS, and a crypto order GTC or IOC only (any other is refused before it is sent, `close_position` included); `outside_rth` is `extended_hours`; `cash_quantity` is `notional`. A TRAIL order's `trail_stop_price` is where it now triggers and `trail_high_water` the price it trails from |
| `place_bracket_order` | stocks: Alpaca's `order_class=bracket`; answer `{entry, stop_loss, take_profit}` |
| `modify_order` | `PATCH /v2/orders/{id}` (below) |
| `cancel_order`, `cancel_my_orders` | `DELETE /v2/orders/{id}`, waited until the order has ended |
| `get_order` | `GET /v2/orders/{id}`: any order of the account, any status or age; a replaced one reads `Replaced` with `replaced_by` |
| `open_orders`, `completed_orders` | `/v2/orders` (nested: a bracket's legs follow their entry with `parent_id`); completed is today's, ET. Once a bracket's entry has filled, Alpaca's open listing shows the target leg alone and leaves out the stop it holds (`held`); the held legs are read from the entry, so `open_orders` (and `close_position`) see both |
| `executions` | `/v2/account/activities/FILL`, with realized P&L by average cost |
| `close_position` | below |
| `preview_order`, `depth`, `news_article`, options, `exercise_option` | refused: Alpaca's API has none of them here |
| `watch` (push stream) | the market-data stream: trades, quotes and daily bars merged into ticks |
| fills, order status | the trade-updates stream |

### Stops outside regular hours

Alpaca triggers stops in regular hours only and refuses `extended_hours` on any
order but a limit. A stop, stop-limit or trail asked for with `outside_rth` is sent
without the flag, so it rests and protects from the next regular session. Outside
those hours nothing at Alpaca acts on it: the control plane sends a stop-limit's
limit order itself, and only reports a plain stop traded through (`docs/control.md`).

### While an entry fills

Alpaca takes no stop on a position whose entry is still filling: it answers 403,
"potential wash trade". The control plane sends the stop again every second. Refused
so for 3 s (`ENTRY_CUT_SEC`) with part of the task's own entry filled and the rest
still working, it cancels that rest, and sends the stop for everything bought once the
entry has ended. A fill that arrives during the cancel is in the stop's size; one heard
of later resizes it. The report that the stop rests also says how much of the entry was
cancelled and what is held. A cancel that fails is sent again at the stop's next refusal.

Another order can be in the way too: a buy the trader placed itself, or the entry of a
task a `manage` took over from. The plane cancels neither. The stop is sent again until
it is taken, every 10 s after 20 tries, and the trader is told once after five refusals.
Until a stop is taken nothing rests at Alpaca; a stop-limit written with `outside_rth`
is still acted on by the plane.

### Before the open

Alpaca holds a stop written before 09:30 ET (`accepted`) and refuses to replace it
until the exchange has it. `modify_order` then cancels it and places it again with
the changes, and the old order reads `Replaced`, as after a replace. If the new one
is refused the old terms are placed again; if those are too, the call says the order
is no longer working and it reads `Cancelled`.

### Who placed an order

One key serves every role. Each order this broker places carries
`client_order_id = ai<client id>:<order_ref>:<8 hex>`, so an order's role
and order_ref are read off the order itself and survive a restart with
nothing kept locally. A bracket's legs carry ids Alpaca generates; they are
kept under their entry's id in `<state_dir>/alpaca/legs.json`. Orders placed
by anything else are listed (`mine: false`) and never modified or cancelled.

A leg's first event on the trade stream can arrive before the placement's
answer has recorded the legs; looked up then, the leg reads as nobody's.
That answer is never cached for a bracket-class order, so the leg is known as
its entry's from the next lookup on (a paper run, 2026-12-14, had both legs of
a bracket stuck as nobody's: listed with no order_ref, its stop refused for
modify).

### A modify is a replacement

Alpaca replaces a modified order: the replacement has a new id and the old
one ends `replaced`. The answer is the replacement, with a new
client_order_id carrying the **same** order_ref; the old order reads
`Replaced` with **no** order_ref. The control plane tracks its stop by
order_ref and resets it to the answer's perm_id (`after_stop`); had the old
order read Cancelled under the stop's tag, the plane would have taken a
trailed stop for a cancelled one and placed a second.

Alpaca answers the replace 2 to 3 s before the old order lets go of its shares.
Until then another exit for them is refused (403, insufficient qty) and so is a
second change (422, order chain not fully replaced). `modify_order` answers once the
old order reads replaced, 5 s at most, and the control plane takes either refusal as
"not yet" and sends again.

A bracket leg's replacement stays under the same entry (`parent_id`) with
the entry's order_ref.

A trailing stop's trail is changed in the unit it trails by. Alpaca's
replace takes one `trail` value and reads it in the order's own unit, so
`trail_amount=0.50` sent to a 5% trail became a 0.5% trail on paper
(2026-12-14). A percent trail takes `trail_percent`, an amount trail
`trail_amount`; the other is refused, naming the right one (changing the
unit means cancelling and placing a new order).

### Closing

Alpaca holds a position's quantity against its resting orders and refuses a
close with 40310000 ("insufficient qty") while a stop is working. So
`close_position` first builds the closing order (a refusal, such as a crypto
close at DAY, comes before anything is cancelled and leaves the stop
working), then cancels this connection's own orders on the symbol and
waits up to 5 s for Alpaca to show them ended; if any is still working it
sends nothing and says so. The closing order is an ordinary order (MKT or
LMT, `outside_rth` allowed) for the position's exact quantity as Alpaca
states it, so a coin's fee-reduced quantity closes in full. Others' orders
are listed, never cancelled.

### Fills and fees

Fills are read from one place, the FILL activities, so the stream and the
recorder give a fill one exec_id; a trade-update fill is pushed once its
activity is readable (they trail the stream by a moment). Alpaca reports no
realized P&L; it is computed by average cost (`cost_basis.py`), the basis
seeded from the positions the first time the ledger runs.

A new fill is pushed by whichever read finds it first, the stream's or an
`executions` call's; the daemon takes each exec_id once. The event carries the
realized P&L of a fill that closed or reduced a position, and the fill is in
`account_fills` with it at once.

Alpaca charges no commission on stocks. Its regulatory fees (`FEE`) and its
crypto fees (`CFEE`, taken in the coin) are separate activities tied to no
fill, so they are in neither an execution's commission nor its realized
P&L.

## Proving it

- `tests/alpaca_readonly.py --keys FILE`: every read tool and both streams
  through `Backend`, on a real account; refuses any order tool.
- `tests/alpaca_daemon_readonly.py --keys FILE`: `aitrader-broker` on this
  backend in a temporary home: instrument ids, the push stream, the
  recorder, and a search of every column of `broker.db` for the account's
  number.
- `tests/alpaca_paper_orders.py --keys FILE [--fill] [--extended]`: the
  order path on a paper account: tagging, modify-as-replacement, cancel, the
  refusals; with `--fill` a one-share round trip through a resting stop and
  `close_position`; with `--extended` a bracket (legs, held stop, the stop
  modified, the close), a trailing stop (percent, modified, the close),
  partial fills (a 1,500-share marketable limit: each piece its own
  execution, the close's realized P&L the average-cost arithmetic), and
  crypto (a $25 BTC buy, a STP LMT stop, a refused DAY close leaving it
  working, the GTC close). All passed on paper, 2026-12-14.
- `tests/alpaca_paper_inspect.py`, `tests/alpaca_bracket_owner_probe.py`:
  Alpaca's raw view of orders beside the backend's, and the leg-ownership
  probe, for diagnosing.

There is no simulated broker; the order path is proved on a paper account.

## Open

- **The stream's fill timing**: a trade-update fill waits for its activity
  (up to 5 s). Whether the control plane needs it faster on Alpaca has not
  been measured.
- **Fees** (`FEE`, `CFEE`) are not attributed to fills.
