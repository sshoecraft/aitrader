# broker — one daemon for every backend (`aitrader/broker/`)

## What it is

| Part | Module | Lifetime |
|---|---|---|
| `aitrader-broker` | `daemon.py` | always running (its own compose service) |
| `broker-mcp` | `mcp_server.py` | one per trader Claude session (stdio): the broker tools, the clock and the waits |
| client | `client.py` | used by `broker-mcp` and by the dashboard API |
| `aitrader-import-statement` | `statement.py` | run by hand: an account statement's trades into the ledger |

The daemon owns every connection to the configured backend, the broker
database (`db.py`) and the action log. `broker-mcp` holds nothing: each tool
call is forwarded to the daemon. The trader's sessions come and go — ccloop
relays to a fresh session every time a context window fills — and the broker
never reconnects for it.

Why a daemon and not one stdio server per session (the design it replaced,
`ibkr_mcp`): IBKR lets only the client id that placed an order modify or
cancel it, and refuses a client id another program holds (error 326). With
one server per session, every relay reconnected, client ids had to be leased,
and nothing but the session that placed an order could ever cancel it. One
long-lived process holds every connection on fixed ids, so any client can ask
it to act on any order it placed.

The broker places, modifies and cancels only what a client asks for. It
decides nothing.

## Configuration: `~/.config/aitrader/broker.toml`

```toml
[broker]
backend   = "ibkr"
listen    = "127.0.0.1:2498"
state_dir = "~/.local/state/aitrader/broker"
wake_floor_seconds = 5          # the shortest wait_seconds broker-mcp honours

[ibkr]
host = "127.0.0.1"
port = 4001
jts_ini = "/etc/ib-gateway/jts.ini"
market_data_type = 4
crypto_exchange = "ZEROHASH"   # the crypto venue the account is permitted on
                               # (PAXOS or ZEROHASH; IBKR lists a coin at each
                               # under its own con_id), used when a spec names none

[ibkr.roles]
trader    = 30
dashboard = 80
```

The daemon and its clients read the same file, so the address is written
once. `[broker]` keys are checked; a backend's section is passed to it whole.

### The market read at another broker: `data_backend`

```toml
[broker]
backend      = "alpaca"     # the account: orders, positions, fills, balances
data_backend = "ibkr"       # the market: tools.py MARKET_DATA, and the ticks
```

Left out, one backend does both. Each has its own section and roles; every role of
the account's needs a connection at the data backend too. The IBKR client ids there
should be ordinary ones, not the Gateway's Master API id: that one is sent the
executions of whatever else trades the account behind that Gateway.

- **The data backend is never sent an order.** That account belongs to other
  programs. Its order tools refuse, IBKR completes no bracket on it, its state is
  kept in `<state_dir>/data`, and a fill or order status it pushes is dropped.
- **Nothing falls back.** With the data backend down, quotes are refused and the
  control plane holds its conditions unread, as when a single backend is down.
  Exits resting at the account's broker stay there.
- **One instrument.** Both backends' contracts map to the same row, a stock by its
  symbol whatever exchange it was first seen on, so what is quoted
  at one is ordered at the other by `instrument_id`, by symbol, or by a `con_id`
  already seen. A share class is `BRK.B` at Alpaca and `BRK B` at IBKR.
- `/health` lists the data connections as `ibkr:<role>`; `healthy` needs both.

## Roles and connections

A request names its **role** (`trader`, `dashboard`). The backend maps each
role to one of its connections; what a connection is belongs to the backend:

| Backend | A connection |
|---|---|
| IBKR | a Gateway session on a fixed client id (`[ibkr.roles]`) |
| TradeStation | one signed-in OAuth session shared by every role; each role keeps a fixed number (`[tradestation.roles]`) on the orders it places (`docs/tradestation.md`) |
| Ironbeam | one API token shared by every role; each role keeps a fixed number (`[ironbeam.roles]`) on the orders it places (`docs/ironbeam.md`) |
| Alpaca | one API key shared by every role; each role's number is in the client_order_id of the orders it places (`docs/alpaca.md`) |

IBKR ids are **fixed**, never leased. A connection that came back on a
different id would orphan every order it placed. A refused id (326) on the
first connect stops the daemon from starting; on a reconnect the same id is
retried. The `dashboard` role is the Gateway's **Master API client id**, the
one connection the Gateway sends every client's executions, so the recorder
uses it.

`broker-mcp` calls as `trader`; the dashboard API calls as `dashboard`.

## Order reasons

`place_order`, `place_bracket_order` and `close_position` take `reason`: why,
in at most 30 characters (the daemon cuts longer text; it never refuses an
order over it). The daemon keeps it (never sent to the backend) and stores
it on the order the call placed — for a bracket, on its entry only. The
dashboard's ledger shows it beside the fill, except that a stop whose fill
closed or reduced a position reads "stopped out" and a bracket's target
"take profit", whatever was said when they were placed (a stop that opened a
position is an entry and keeps its reason). The dashboard's own Sell reads "manual sell".

## Protocol (loopback HTTP, JSON, no auth)

| Request | Answer |
|---|---|
| `POST /call/<tool>` `{"role": ..., "args": {...}}` | `{"result": ...}`, or 422 `{"error": "..."}` (the backend's refusal) |
| `POST /tradable` `{"contract": {...}}` | `{"tradable": true \| false \| null}`: whether the account's own broker marks the contract tradable, whichever backend the market is read from; null where that backend cannot say; 422 when it could not be read. The control plane asks it before it arms an `enter` |
| `GET /health` | each connection's state, the recorder's last runs |
| `GET /events?since=<id>&include_reads=0` | server-sent events: action-log rows as written |
| `GET /stream?role=<role>&instruments=<ids>` | server-sent events pushed from memory as they happen (below) |
| `POST /stream/<id>/instruments` `{"add": [...], "remove": [...]}` | what became of each instrument added |

It listens on loopback only: anything on the host can call it, as anything
on the host can reach the Gateway.

## The push stream (`GET /stream`)

For a reader that reacts to a price or a fill instead of asking for one: the
control plane (`docs/control.md`). `quote` cannot serve it: IBKR's subscribes,
waits up to 4 s and cancels on every call, and Ironbeam's is a REST read
behind a 4-a-second pacer. `/events` cannot either: it polls the sqlite
action log once a second.

Each event is one `data:` line of JSON with a `kind` and `received`, the
daemon's clock (epoch seconds) when it had the event:

| kind | when | carries |
|---|---|---|
| `hello` | first | `stream` (its id), `backend`, `instruments`: for each asked for, `watching: true` or `error` |
| `tick` | a quote update of an instrument the reader asked for | `instrument_id`, `bid`, `bid_size`, `ask`, `ask_size`, `last`, `last_size`, `high`, `low`, `prior_close`, `volume` (the session's, cumulative); IBKR adds `vwap` (its own, from RTVolume), `halted` and `data` (live, delayed) |
| `tick_error` | an instrument's quote became unreadable | `instrument_id`, `error` |
| `fill`, `order_status`, `connection` | every one, whatever instruments were asked for | what the action log records |
| `heartbeat` | after 5 s with nothing else | |
| `overflow` | the reader fell 20,000 events behind; the stream then closes | `error` |

- **Nothing is logged and nothing is replayed.** Ticks never reach the
  `actions` table. A reader that reconnects has missed what happened
  meanwhile and reads the account again (`open_orders`, `positions`,
  `executions`).
- **`received` is the only time on a tick.** IBKR's ticker time is not an
  exchange time and Ironbeam's is the last trade's, so neither says how old a
  quote is. A quiet contract is not a stale one: what makes a quote
  unreadable is a `tick_error`, a `connection` down, or the stream ending.
- **Subscriptions belong to the reader.** The daemon holds one backend
  subscription per instrument however many readers want it, and gives it
  back when the last reader goes. A new reader of an instrument already held
  is sent its last tick at once.
- **IBKR** holds a `reqMktData` line per instrument on the connection of the
  role that first asked (`backends/ibkr.py` `watch`), with generic tick 233
  for IBKR's VWAP. A reconnect is a fresh `IB()`, so every held line is
  subscribed again on connect. `quote` on a held instrument is answered from
  the held line (8 ms on paper against 0.1–4 s) and never cancels it. Each
  line counts against the login's ~100, shared with every other program on
  the login.
- **Ironbeam** forwards the quote frames of its one stream. v3 sends only the
  fields that changed, so each frame is merged into what is known of the
  symbol and the merged quote is pushed. v2 carries 10 symbols a stream, and
  a watch past that is refused; v3's documented cap is 1,000 a user. When the
  socket drops, every watched symbol gets a `tick_error`.
- **TradeStation** has no `watch`; an instrument asked for answers with that
  error.

Measured on IBKR paper, 2026-11-27 (`tests/stream_ibkr_paper.py`): 484 ticks
over five small caps, up to 8.8 a second on one name, each with the reader
1.5–4 ms after the daemon had it.

## One call

1. Arguments bound against the tool surface (`tools.py`): unknown or missing
   arguments are refused, defaults filled.
2. Every `{"instrument_id": N}` replaced by the backend's own contract spec.
3. Run on the role's connection — or, for `modify_order` / `cancel_order` by
   `perm_id`, on the connection the `orders` table says placed it, when the
   daemon holds that connection.
4. Every contract in the result given its `instrument_id` (created on first
   sight); every order recorded with its connection.
5. **No account id leaves the broker.** Any string holding one of the
   backend's account ids is rewritten and `account` / `account_id` keys are
   dropped. IBKR's account prefix says paper or live, and the trader acts the
   same on either without being told which.
6. One row in the action log.

## The tool surface (`tools.py`)

28 tools, ibkr_mcp 0.2.0's signatures and descriptions plus `market_status`,
`get_market_schedule` and `get_order`, defined once: `broker-mcp` registers these
signatures with Claude, and the daemon binds arguments against the same ones.
A backend implements each by name. The surface still speaks IBKR's
vocabulary (sec types, order types, `con_id`), which a second backend has to
accept or translate.

- **`get_order`** looks up one order by `perm_id` (or `order_id`), whoever
  placed it and whatever its status, so a caller that lost an answer or polls
  for a fill needs no listing. How far back is the broker's: IBKR, open
  orders and those completed today; Ironbeam, the current session's;
  TradeStation, 90 days; Alpaca, any order of the account.
- **Order ids are numbers or strings** (`order_id`, `perm_id` are `int | str`
  on `modify_order`, `cancel_order`, `get_order`): IBKR's are numbers,
  Alpaca's are UUIDs, an Ironbeam v3 bracket's exit is `<orderId>.SL`.
  broker-mcp builds the trader's tool schema from these annotations and
  validates each call against it, so an `int` there refused every id that is
  not a number before it reached the daemon.

## Market hours, the clock and the waits

The broker answers when a market trades from the broker's own hours for the
contract, not from a calendar library. IBKR's contract details carry
`trading_hours` (every session, a stock's pre-market and after-hours
included) and `liquid_hours` (the regular session), in the contract's time
zone, about a week ahead, holidays and early closes in them
(`backends/session_hours.py` parses them). A contract's hours are fetched once
per exchange day: kept until the next midnight in the contract's time zone,
then read again by the first call that needs them. Open-now and next-open
are computed from the kept windows on every call, so they stay current
between fetches; a failed lookup is not kept.

- **`market_status(contracts, asset_classes)`**: per contract or class, open
  now, the current session's close and the next open, for all sessions and
  for the regular one. A class is answered with a reference contract's hours
  (stock SPY, futures ES, forex EUR.USD, crypto BTC). Futures hours differ by
  product, so a future is asked about by contract.
- **`get_market_schedule(days, ...)`**: the same plus each session over the
  coming days and the days IBKR lists closed. Nothing past the hours IBKR
  gives is guessed.
- **`now`, `wait_seconds`, `wait_until`, `wait_until_market_open`,
  `wait_until_session_close`** are answered by `broker-mcp` itself, not
  forwarded: a wait blocks the tool call until its time (the trader's
  sleep), longer than any daemon call may take. A market wait asks the
  daemon's `market_status` for the target, for a named contract or US stocks
  by default, then sleeps locally, reporting progress every 60 s so Claude
  Code's 1800 s silent-call abort never fires. `wait_seconds` is raised to
  `[broker] wake_floor_seconds` (default 5).

This replaced the scheduler MCP server, which answered from
`pandas_market_calendars`: NYSE's regular session only for stocks, and CME's
equity-index hours for every future, which the grains, energy and metals do
not keep. The dashboard's open/closed flags still use that library
(`aitrader/sessions.py`).

## Database: `<state_dir>/broker.db`

The daemon is its only writer; the dashboard opens it read-only.

- **`instruments`** — the broker's own ids. A future has two levels: a root
  row (sec type FUT, no expiry) and a row per dated contract under it, so a
  roll is a new contract row and an id never changes meaning. `key` is the
  canonical identity (`sec_type|symbol|exchange|currency|expiry|strike|right`,
  a future keyed on its contract month) that two backends must produce
  alike for one row to serve both. `price_magnifier` comes from the
  contract's details (IBKR: 100 for a future quoted in cents, whose
  multiplier is in dollars); the daemon stores it whenever it reads them, and
  the recorder reads them for any instrument that filled without one, so the
  ledger can turn a fill into dollars after the position is gone.
- **`instrument_map`** — `(backend, native_id) → instrument`: IBKR's `con_id`. A
  stock given a new one has both, and is asked for by the newest.
  Filled the first time a backend reports or resolves the contract, and read
  in reverse for positions, orders and fills.
- **`orders`** — every order seen, with the connection that placed it.
- **`live_state`** — the recorder's latest account / positions / orders, and
  the last error when a read failed (the last good data is kept).
- **`equity_snapshots`**, **`account_fills`** — history for the dashboard,
  written only by the recorder, from the backend the daemon runs. Nothing is
  copied in from another database: neither table records which broker or
  account a row came from, so a copied history becomes indistinguishable
  from this account's. Fills from before the recorder's first one come from
  an account statement (below), and only when one is posted. Switching a
  node to another broker or account means archiving `broker.db` and
  starting an empty one.
- **`actions`** — one row per call (role, tool, instrument, args, result for
  calls that change the account and for the scanner, error, latency) and per
  event a backend pushes (fills, order status, connection up/down). The
  dashboard's log. A scanner's rows are kept because they say which stocks
  were put in front of the trader and when, which the movers report reads
  (the movers report, `/src/smallcaps/docs/movers-report.md`).
- Bars are not here: they are the market's, not the account's, and are kept
  in their own file, `bars.db` (below). A `broker.db` from before 2.24.0 may
  still hold the tables `bars` and `bar_spans`; nothing reads them now.

### bars.db (`barstore.py`)

Every bar the daemon downloads, whoever asked (the trader, its scripts, the
memory service, the dashboard, a report), in `broker.toml [broker] bars_db`
(default `~/.local/share/aitrader/bars.db` in the instance's home). It is
apart from `broker.db` so that archiving that file, as a change of broker
does, leaves the bars.

- **Kept by the market**, not the broker: a stock by its symbol, a future by
  exchange, root and month (`FUT:CME:MES:202703`), with bar size, what was
  shown, and whether the regular session only was asked. Each bar is kept
  exactly as the broker gave it, with the backend that served it. Only
  completed bars are kept; each answer also keeps the span it covered in full.
- **Times:** intraday bars by their start. A daily bar by its session's date:
  IBKR gives the date, Ironbeam a stamp at the session's end
  (`2026-12-16T22:00:05+00:00`), so the store keys that by its date.
- **A past window** (an explicit `end`) is answered from the store when kept
  spans cover it (`"kept"`: how many bars came from it). On a backend that
  takes no end (Ironbeam), a window not kept is read up to now, kept, and
  then answered. A daily window ending on a weekend is the run kept to the
  Friday before. A run that began at the contract's first bar (the broker
  had fewer sessions than asked) serves a longer window whole.
- **A live read** (no `end`) still goes to the broker, for only the bars since
  those kept (two kept bars are read again). The kept history and the
  fresh bars come back as one answer, and its last bar is always the
  broker's.
- **Left to the broker as before:** IBKR's daily windows, and IBKR's
  intraday windows given in days (IBKR counts sessions). They are kept all
  the same.

The cost it saves is the request. IBKR allows ~60 historical requests per 10
minutes; Ironbeam's bars cost about 2.3 s a request, whatever their length,
one request at a time.

## The recorder

In the daemon, on the `dashboard` role's connection: account, positions (each
with its contract details: category, industry, price magnifier, trading
hours) and open orders every 30 s; executions for the last 7 days every
5 min; an equity snapshot every 15 min. A failed run is retried on the next
tick. Its reads are not written to the action log.

A fill does not wait for that round: a `fill` event puts it in `account_fills`
at once, with its P&L where the backend knows it. IBKR sends the P&L in a
commission report of its own after the execution, which goes into the fill's
row as a `fill_report`. The round adds what no event told: a fill made while
the connection was down, or one placed in another program.

## Fills from before the recorder: `aitrader-import-statement`

The recorder's executions reach back days at most (an IB Gateway answers
for little more than the current day), so `account_fills` starts when the
daemon first ran. An IBKR Activity Statement (Client Portal → Reporting →
Statements, CSV) has every trade since the account opened or was reset:

    aitrader-import-statement statement.csv      # or - for stdin
    aitrader-import-statement --parse-only statement.csv

`statement.py` parses the Trades section (stocks, futures, forex, options)
into fills, times converted from the zone the statement was generated in.
It sends them to the daemon (`POST /import/statement`), which keeps the
database's single writer:

- Only fills from before the recorder's first fill are imported, or before
  its reach (7 days) when it has none yet. From there on the table holds
  the executions themselves, and a statement's rows (orders, an order's
  executions combined at their average price) would duplicate them.
- Each contract is resolved through the backend's `contract_details` (by
  `con_id`, expired contracts included; a forex pair by its symbol), so the
  fill lands on the instrument the backend's own fills do, and its price
  magnifier is stored. A statement prices a future in dollars; the fill is
  stored as IBKR's executions report it, times the magnifier. A contract the
  backend cannot resolve is reported, not guessed.
- A statement has no execution id: each row is `statement:<hash of the
  row>`, so the same statement imported twice adds nothing. It has no perm
  id, order ref, client or exchange either, so an imported fill has no
  reason. Realized P&L and commission are the statement's (net, and
  positive, as the executions report them).

## The backend contract

A backend is a module in `aitrader/broker/backends/` with `Backend(cfg,
state_dir, emit)` and:

| Member | What it does |
|---|---|
| `name` | the `instrument_map` backend name |
| `conns` | role → connection |
| `start()` / `stop()` | connect every role; raise `ConnectionInUse` when a connection is held elsewhere |
| `call_tool(role, tool, args, client_id=None)` | run one tool of the surface |
| `identify(d)` | `(native_id, canonical fields)` for a contract dict in a result, else None |
| `native_spec(instrument, native_id)` | the backend's own spec for a broker instrument |
| `order_identity(d)` | `(perm_id, order_id, connection)` for an order dict, else None |
| executions' `realized_pnl` | the P&L of a fill that closed or reduced a position, **net of commissions**; null for a fill that opened one. Every consumer (the trader, the ledger) reads it as is, so a backend whose broker reports it gross subtracts the commissions itself |
| `account`'s `pnl` | left `None` (`daily`, `realized`, `unrealized`): the daemon fills each in from what it records, the day starting at ET midnight. `daily` is net liquidation now minus the day's first equity snapshot (the dashboard's `day_pl`), `realized` the day's fills, `unrealized` the positions the recorder last read. No backend subscribes to anything to answer one call: IBKR's `reqPnL` exists only as a subscription, and reading it per call created and cancelled one on the Gateway every 30 s. IBKR's account summary has no P&L tags |
| `account_ids()` | the account ids to scrub |
| `health()` | per role: connection id, healthy, reconnects, last error |
| `emit(kind, data)` | (given to it) push `fill`, `order_status`, `connection` events, and `tick` / `tick_error` (each with `native_id`) for watched contracts. A backend that learns a fill's P&L after the fill pushes the fill again with it as `fill_report`: it completes the fill's row and is not told to the stream or the action log |
| `watch(role, specs)` / `unwatch(role, native_ids)` | optional: hold a quote subscription per native spec and push its updates as `tick`. Per spec `{"native_id", "contract"}` or `{"error"}` |
| `tradable(spec)` | optional: whether the broker marks the contract tradable, None when it does not say (Alpaca has it) |
| `close_position` | builds (and so checks) the closing order **before** cancelling the role's own orders on the contract. Every backend once cancelled first, so a close refused for its arguments (an order type, a missing limit, a crypto close at DAY on Alpaca) left the position without the stop that had been resting on it (found on Alpaca paper, 2026-12-14; fixed in all four) |

`backends/ibkr.py` is ported from ibkr_mcp 0.2.0 (`ibkr_connection.py`,
`ibkr_contracts.py` beside it); its tool bodies are unchanged except that each
runs on the connection it is handed. Stock-bracket exits are completed on the
trader's connection, whose plans live in `<state_dir>/ibkr/brackets-<id>.json`.

## Open

- The tool surface's descriptions still speak IBKR's vocabulary (con_id,
  "IBKR's error", IBKR order types). The TradeStation backend translates the
  arguments and refuses what it cannot place, but the descriptions the
  trader reads have not been made backend-neutral.

## Settled

- TradeStation fits the IBKR-shaped surface by translation
  (`docs/tradestation.md`). Its symbol is the native id, a stock reports
  SMART, and a future's expiry is its contract month. A stock bracket needs
  none of IBKR's workaround, because TradeStation's BRK group reduces both
  exits together.

- IBKR's `realizedPNL` (its commission report) is already **net of both
  fills' commissions**, so the IBKR backend passes it through. Paper round
  trip 2026-10-29: 1 MESZ6 bought 7706.25, sold 7708.25: (7708.25 − 7706.25)
  × 1 × 5 = $10.00 gross, commissions $0.61 + $0.61, IBKR's realized P&L
  $8.78.
- The `dashboard` role's connection is sent every client's executions: on the
  same paper round trip, connection 80 listed the fill client 30 placed.
