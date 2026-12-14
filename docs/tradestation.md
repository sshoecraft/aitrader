# TradeStation backend (`aitrader/broker/backends/tradestation*.py`)

A second backend for the broker daemon (`docs/broker.md`): a TradeStation
account through its WebAPI v3. It serves the same 27-tool surface as the
IBKR backend, in the same IBKR-shaped dicts. The trader, the recorder, the
dashboard and the watchdog cannot tell which backend is behind them.

| Module | What |
|---|---|
| `tradestation.py` | the backend: the session, contracts, every tool, the order stream, the fill ledger |
| `tradestation_auth.py` | OAuth tokens, and `aitrader-tradestation-login` (the one browser sign-in) |
| `exchange_hours.py` | market hours from exchange calendars |

## Configuration

`broker.toml`:

```toml
[broker]
backend = "tradestation"

[tradestation]
environment = "sim"        # "sim" (fake money) or "live": the API this talks to
accounts = []              # account ids to use; [] = every open account on the login

[tradestation.roles]       # a number per role, kept on the orders it places
trader    = 30
dashboard = 80
```

`secrets.toml` (mounted into the broker container only; broker.toml is also
mounted into the trader's):

```toml
[tradestation]
client_id     = "..."
client_secret = "..."
```

The environment decides which money is at stake, the way the Gateway's port
does for IBKR. Nothing the trader sees says which it is: `status` has no
URL or account id, and the daemon scrubs every account id
(`account_ids()`).

## Signing in

TradeStation signs in only through the authorization-code flow (Auth0 at
`signin.tradestation.com`). It has no password or client-credentials grant,
so a server needs one interactive browser login:

    docker exec -it aitrader-broker aitrader-tradestation-login

It prints the sign-in URL. TradeStation then sends the browser to
`http://localhost:3000/?code=…`, one of the callbacks every API key allows.
On a machine where nothing listens there the page fails to load, and that is
expected: the address bar holds the code, and the address is pasted back.

| Token | Lifetime | Here |
|---|---|---|
| access | 20 min | refreshed 2 min before it expires, under a lock (recorder and trader call at once) |
| refresh | **never expires, not rotated** (the default) | kept in `<state_dir>/tradestation/tokens.json`, mode 600, written atomically |

If the API key is set to rotating refresh tokens (24-hour absolute
lifetime), each refresh returns a new one and it is saved at once. A spent
token that was never saved would leave the daemon unable to sign in. A
refresh TradeStation refuses is reported as an error that names the login
command.

The scopes are `openid offline_access profile MarketData ReadAccount Trade
OptionSpreads Matrix`. `offline_access` is what returns a refresh token;
`Matrix` is market depth.

## Accounts and roles

TradeStation keeps equities and futures in **separate accounts** under one
login. The backend reads every open account:

- An order goes to the account for its asset: Futures for FUT/FOP, Margin or
  Cash for the rest.
- `account` sums the balances over all of them in IBKR's summary tags
  (`NetLiquidation`, `TotalCashValue`, `BuyingPower`, `InitMarginReq` …),
  with a breakdown by account type and no ids.

TradeStation has **no client ids**: one signed-in session serves every role.
Each role keeps a fixed number from `[tradestation.roles]`, and every order
the broker places is remembered with it (`<state_dir>/tradestation/orders.json`).
That is how an order is known as ours:

- `open_orders(all_clients=false)`, `cancel_my_orders` and `mine` use it;
- `modify_order` and `cancel_order` refuse an order placed elsewhere
  (TradeStation's own platform, another program);
- the daemon routes a modify or cancel by `perm_id` to the role that placed
  it, as it does for IBKR.

## Contracts

TradeStation names an instrument by one symbol string. That symbol is this
backend's native id (`ts_symbol` in every contract dict, `instrument_map` in
broker.db).

| Spec | TradeStation symbol |
|---|---|
| `{"symbol": "AAPL"}` | `AAPL` |
| `{"symbol": "MES", "sec_type": "FUT", "expiry": "202612"}` | `MESZ26` (root + month code + 2-digit year) |
| `{"symbol": "MES", "sec_type": "FUT"}` | the front month: `@MES`'s `Underlying` |
| `{"symbol": "ES", "sec_type": "CONTFUT"}` | `@ES` (continuous; data only, orders go to the dated contract) |
| `{"symbol": "MSFT", "sec_type": "OPT", "expiry": "20261218", "strike": 450, "right": "P"}` | `MSFT 261218P450` |
| `{"symbol": "BTC", "sec_type": "CRYPTO"}` | `BTCUSD` (data only) |
| `{"local_symbol": …}` / `{"ts_symbol": …}` | used as given |

A `con_id` is IBKR's and is refused. Forex is refused: TradeStation's API
documents no forex symbols or trade actions.

So one instrument keeps one id across backends (broker.db's canonical key):

- **A stock reports `exchange: SMART`**, IBKR's word, with the listing venue
  as `primary_exchange`.
- **A future's `expiry` is its contract month**, read from the symbol's month
  code (`MCLZ26` → `202612`). TradeStation's `ExpirationDate` is the last
  trading day, which for some products falls in the month before (crude's
  December contract expires in November); it is kept as `last_trade_date`.
- **A future's `multiplier` is TradeStation's `PointValue`**, and its price
  magnifier is 1: TradeStation quotes a future so that price × PointValue is
  dollars.

## Orders

| Surface | TradeStation |
|---|---|
| MKT LMT STP "STP LMT" | Market Limit StopMarket StopLimit |
| TRAIL (trail_amount or trail_percent) | StopMarket + `AdvancedOptions.TrailingStop` |
| MOC / LOC | Market / Limit with duration `CLO` |
| tif DAY GTC GTD IOC FOK OPG | the same durations; GTD's `good_till` becomes `Expiration` |
| outside_rth (stocks) | the "plus" durations DYP GCP GDP; futures trade Globex hours anyway |

Refused, each with the reason:

- TRAIL LIMIT;
- trail_stop_price and limit_offset;
- oca_group (TradeStation links one-cancels-other orders only when they are
  placed together);
- cash_quantity;
- a time-in-force change in `modify_order`;
- other IBKR order types.

**TradeAction depends on the position.** A future is BUY or SELL. A stock is
BUY, SELL, SELLSHORT or BUYTOCOVER. An option is BUYTOOPEN, BUYTOCLOSE,
SELLTOOPEN or SELLTOCLOSE. The backend reads the position held and picks the
action. An order that would turn a position the other way (sell 15 of a
10-share long) is refused: TradeStation takes that as two orders, so close
first.

**Brackets** are TradeStation's own. The entry carries an OSO group of type
BRK holding the take-profit limit and the stop. TradeStation sends the exits
when the entry fills, cancels one when the other fills, and reduces both on a
partial fill. The IBKR backend's stock-bracket workaround is not needed here:
that was an IBKR rule about exits counting against the account-wide position.

**Idempotency:** every placement carries an `OrderConfirmID` (random, 20
hex). TradeStation drops a second order bearing one it has already seen.

After a placement the backend reads the order back and returns it in IBKR's
shape:

- `order_id` and `perm_id` are both the OrderID;
- `status` is Submitted, Filled, Cancelled or Inactive (rejected), with
  TradeStation's own code beside it as `ts_status`;
- `linked` lists the bracket's other orders.

## Fills and realized P&L

TradeStation's v3 has **no executions endpoint**. A fill is an order's filled
quantity at its average price (`FilledPrice`), with the order's commission
(`CommissionFee` + `UnbundledRouteFee`). It is recorded once the order is
done (filled, or cancelled after a partial fill), as `exec_id
ts-<OrderID>`. A partial fill shows in `positions` at once; the ledger gets
the order when it finishes. This fits the recorder's `account_fills`, which
writes a fill's quantity and price once and never updates them.

`realized_pnl` is computed here, by average cost per symbol:

    (exit − average cost) × closed qty × point value   (sign flipped for a short)
    − the closing fill's commission share
    − the commission paid opening the closed units

That is net of both sides' commissions, which is what the broker's contract
asks of a backend. A fill that opens or adds to a position has none.

The cost basis starts from the account's positions the first time the ledger
runs. Orders that filled before then are recorded without realized P&L,
because their opening prices are not known here. The ledger is kept in
`<state_dir>/tradestation/fills.json`, with 35 days of fills.

## Events

`Backend.start()` signs in, reads the accounts, and starts a thread on
TradeStation's order stream (`/v3/brokerage/stream/accounts/{ids}/orders`):

- every status change is an `order_status` event;
- an order that finishes with a fill syncs the ledger and is a `fill` event;
- a GoAway, an error or a drop reconnects, backing off up to 60 s;
- heartbeats are ignored.

The session's health is the last request's outcome. The watchdog's
connection check and the recorder's `live_at` both see a TradeStation that
stops answering.

## Market hours

The API publishes no session hours. `exchange_hours.py` builds them from
`pandas_market_calendars`:

- **Stocks and options:** NYSE, with pre-market (04:00), regular
  (09:30–16:00) and after-hours (to 20:00 ET).
- **A future:** the CME Group calendar of its own product, chosen by root:
  - equity index (CME, CBOT)
  - crude, natural gas, RBOB, heating oil
  - gold, silver, copper, platinum
  - grains, with their midday break
  - currencies
  - rates
  - crypto futures
  - livestock (day session)

  For futures the calendars give the Globex session, so the regular session
  equals the full one.

A root not in `ROOT_CALENDARS` has no hours. It is refused with that
reason and never answered with another product's.

The windows are rendered in IBKR's trading-hours string format, so
`market_status`, `get_market_schedule`, the trader's market waits and the
dashboard parse them exactly as they parse IBKR's. `forex` and `crypto` as
asset classes answer that TradeStation trades neither.

## What TradeStation's API does not offer

Answered as such, never imitated:

- news and news_article (use web search);
- the scanner;
- option_calc (option_quotes carries TradeStation's greeks and theoretical
  value);
- exercise_option;
- seconds bars (the smallest time bar is one minute);
- bars other than trades.

## API access, data and limits

- **API key:** TradeStation issues one once the account holds **$10,000**,
  through ClientExperience@tradestation.com.
- **SIM:** `sim-api.tradestation.com`, identical to live but with fake
  accounts and simulated, instant fills.
- **Market data:** "real-time data is required for each market that you wish
  to trade". CME, CBOT, NYMEX and COMEX data is free for 90 days. After that
  it costs $40/month, waived for a non-professional after a month with $40
  or more in futures commissions. Quotes carry `MarketFlags.IsDelayed`, so
  `quote` says `delayed` when that is what came back.
- **Rate limits:** per user per key, over a 5-minute rolling window: 320
  each for accounts, balances, positions and order details; 500 for quote
  snapshots; 500 bar-chart requests. The recorder's 30 s cycle uses a small
  fraction.
