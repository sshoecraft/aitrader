# integrating — building a project on aitrader

For a Claude Code session working in **another project's** source
(`/src/largecaps`, `/src/futures`, `/src/trader`, anything) that is to trade
through aitrader. Read this first, then the pages it points to. Nothing in
aitrader names your project, and building on it never requires changing
aitrader: an instance is configuration, a program is a caller. If something
seems to need a change in aitrader, stop and say so to the owner; do not
patch `/src/aitrader` from another project's session.

## First decide which of two things you are building

| | **A. An AI trader** | **B. A program that trades** |
|---|---|---|
| Who decides | Claude, by reasoning, every decision | your program's code |
| How it reaches the broker | aitrader's MCP tools (`broker-mcp`, `control-mcp`) inside a Claude Code session aitrader runs | HTTP calls to the broker daemon |
| What your project holds | a prompt, config, a compose block, its own reports | your program, plus a driver that calls the daemon |
| Examples | the futures trader (`~/aitrader`), the small-cap trader (`~/smallcaps`) | `/src/trader` (worked example at the end) |

Both get the same base: one broker daemon per account that owns the
connection and records everything, the dashboard, the watchdog, and (if
asked for) the control plane.

## What aitrader provides

| Service (console script) | What it does | Docs |
|---|---|---|
| `aitrader-broker` | the broker daemon: the one connection to the broker; places, modifies and cancels exactly what it is asked; `broker.db` (orders, fills, equity, every call); a push stream of fills, order status and ticks | `docs/broker.md` |
| `broker-mcp` | the trader's broker tools, the clock and the blocking waits (its sleep), forwarding to the daemon | `docs/broker.md` |
| `aitrader-control` + `control-mcp` | the control plane: holds the tasks a trader wrote (conditions and the exact order) and sends each order when its conditions hold | `docs/control.md` |
| `aitrader-api`, `aitrader-ui-run` | the dashboard: account, positions, ledger, equity curve, log | `docs/api.md`, `docs/ui.md` |
| `aitrader-watchdog` | texts and mails the owner when the broker, the backend, the API or the control plane stops answering | `docs/watchdog.md` |
| `aitrader-run` (`docker/agent-run`) | the AI trader's runtime: Claude Code as an interactive TUI under ccloop, in tmux | `docs/docker.md` |

Backends: IBKR (`docs/broker.md`), Ironbeam (`docs/ironbeam.md`),
TradeStation (`docs/tradestation.md`), Alpaca (`docs/alpaca.md`). One
`broker.toml` key picks one.

**aitrader decides nothing.** No default stop, size or price; no retry at
a price nobody gave; no filter of what is worth trading. Every one of those,
for an AI trader, is the model's; for a program, is the program's. A tool
that refuses says why and what it would take.

---

## A. A new AI trader

An AI trader is an **instance**: one home directory and one set of services
from the aitrader image, on the host's network. Two instances share the
Dockerfile and nothing else.

### A1. The project

`/src/<name>` holds what is this trader's and nothing of aitrader's:

| File | What |
|---|---|
| `system-prompt.md` | the trader's instructions: the source of the copy in its home. The owner's to write and approve |
| `config/broker.toml`, `config/settings.toml` | templates of the home's config, no secrets |
| `compose.yml` (or the block to add to `~/trading/docker-compose.yml`) | the instance's services |
| its own reports, tools for the owner | anything only this trader needs |
| `docs/` | what this trader is and why |

### A2. The home

`~/<name>` on the host, mounted at `/home/aitrader` in every one of the
instance's containers (so nothing inside names the instance):

| Path | What | Written by |
|---|---|---|
| `.config/aitrader/broker.toml` | the backend, the daemon's port, roles, `[control]` | you |
| `.config/aitrader/settings.toml` | the dashboard's ports, portd name, title; the watchdog's alert addresses | you |
| `.config/aitrader/secrets.toml` | broker keys (mode 600; IBKR needs none: the Gateway holds the login) | the owner |
| `system-prompt.md` | the trader's prompt (from the project) | deploy step |
| `.claude/.credentials.json` | **its own Claude login**, used by nothing else | the owner, once (`/login` in the trader's tmux) |
| `.local/state/aitrader/` | `broker/broker.db`, `control/control.db`, logs | the services |
| `.claude/`, `.claude.json`, `.ccloop/`, `.ccmemory/` | Claude Code's state, ccloop's runs, the trader's memory | the runtime; never edited by hand from another session |

**Nothing else runs Claude Code in the home.** Every container mounts it as
the trader's working dir.

### A3. What must differ from every instance already on the host

Every service is on the host's network, so names and ports collide. Before
choosing, read every other home's `broker.toml` and `settings.toml` on the
host (`~/aitrader`, `~/smallcaps`, ...) and `~/trading/docker-compose.yml`.

| Must differ | Where |
|---|---|
| image tag (`<name>:latest`) | compose `image`, with a `build` of its own |
| container names (`<name>-broker`, `<name>-api`, ...) | compose `container_name` |
| the broker daemon's port | `broker.toml` `[broker] listen` |
| the control plane's port | `broker.toml` `[control] listen` |
| the dashboard's ports, portd name, tab title | `settings.toml` `api_port`, `ui_port`, `portd_name`, `ui_title` |
| IBKR client ids, when two instances share one Gateway | `broker.toml` `[ibkr.roles]` |
| the tmux session's name | compose `command` |
| the Claude login | the home's `.claude/.credentials.json` |
| the account, or else the roles on it | two daemons on one account each see the other's orders as foreign and never touch them |

### A4. Config

`broker.toml` (all keys: `aitrader/broker/config.py`'s docstring; a
backend's own keys: its page):

```toml
[broker]
backend   = "alpaca"                         # ibkr | ironbeam | tradestation | alpaca
listen    = "127.0.0.1:<broker port>"
state_dir = "~/.local/state/aitrader/broker"

[alpaca]                                     # the backend's own section
environment = "paper"

[alpaca.roles]
trader    = 30                               # broker-mcp and the control plane call as "trader"
dashboard = 80                               # the recorder and the dashboard

[control]                                    # present = the control plane runs, and the
listen    = "127.0.0.1:<control port>"       # trader gets its tools; absent = neither
state_dir = "~/.local/state/aitrader/control"
```

`settings.toml` (keys and defaults: `aitrader/config.py` `DEFAULTS`):

```toml
api_host    = "127.0.0.1"
api_port    = <api port>
ui_port     = <ui port>
portd_name  = "<name>"                       # the dashboard at /<name>/
portd_admin = "http://host.lima.internal:2019"   # on the Mac (Colima); http://127.0.0.1:2019 on clyde
ui_title    = "<Name>"
```

Paper or live is decided **only** by which account the config points at (the
IBKR Gateway's port, a backend's `environment` and keys). No tool answer,
prompt line or account id tells the trader which; keep it that way in the
prompt you write.

### A5. Services

Copy the shape of an existing instance's block in
`~/trading/docker-compose.yml` with your names. Per service:

| Service | `command` | Notes |
|---|---|---|
| `<name>-broker` | `["aitrader-broker"]` | carries the `build` (context `${HOME}/src/aitrader`, `additional_contexts: ccenv: https://github.com/sshoecraft/ccenv.git#main`, arg `UID`); IBKR adds the Gateway's `jts.ini` read-only at `/etc/ib-gateway/jts.ini` |
| `<name>-control` | `["aitrader-control"]` | only with `[control]` |
| `<name>-api` | `["aitrader-api"]` | |
| `<name>-ui` | `["aitrader-ui-run"]` | |
| `<name>` (the trader) | `["tmux", "new-session", "-s", "<name>", "aitrader-run"]` | `profiles: ["trader"]` (it trades only when started by name), `tty: true`, `stdin_open: true`, a `mem_limit` |

All: `image: <name>:latest`, `network_mode: host`, `restart:
unless-stopped`, the home mounted at `/home/aitrader`, `depends_on` the
broker (and the control plane, for the trader).

### A6. What the runtime does by itself

`aitrader-run` (`docker/agent-run`, `docs/docker.md`), on every start, so do
not do any of it in your project:

- installs ccenv into the home (ccloop, ccmemory, hooks, agents);
- registers `broker-mcp` (and `control-mcp` when `[control]` exists) at user
  scope;
- sets Claude Code's onboarding and folder-trust flags, and excludes the
  owner's global coding `CLAUDE.md` from the trader's sessions;
- runs Claude Code under ccloop with `--system-prompt-file
  ~/system-prompt.md`, `--model=opus --effort=high`, a criterion that is never
  met (the trader never "finishes"), resuming its run after a restart; MCP
  auto-backgrounding off, so a `wait_*` call is a real sleep.

### A7. The prompt

The prompt is the trader. It tells the model what it trades and how to run
its day; it never contains a strategy for code to execute. What the model can
do is exactly its tools:

- `broker-mcp`: `aitrader/broker/tools.py` (account, positions, contracts,
  hours, quotes, bars, scanner, news, orders, executions) plus the clock and
  the waits (`now`, `wait_seconds`, `wait_until`, `wait_until_market_open`,
  `wait_until_session_close`), in `aitrader/broker/mcp_server.py`;
- `control-mcp`: `aitrader/control/tools.py` (`watch`, `enter`, `manage`,
  `flatten`, `cancel_task`, `tasks`, `reports`) plus its blocking wait for
  the next report, `wait_for_report`, in `aitrader/control/mcp_server.py`;
- web search, and a shell, which Claude Code has natively.

Read the tool descriptions before writing a prompt line about a tool: they
are what the model reads.

### A8. Build, start, check

```
docker compose -f ~/trading/docker-compose.yml build <name>-broker          # builds <name>:latest only
docker compose -f ~/trading/docker-compose.yml up -d <name>-broker <name>-api <name>-ui [<name>-control]
docker compose -f ~/trading/docker-compose.yml up -d <name>                  # the trader, by name
docker exec -it <name> tmux attach -t <name>                                 # watch it; Ctrl-B d to leave
```

On the Mac: use `docker --context colima-ib` (plain `docker` is another
VM); the Colima VM cannot see `/src`, so builds go through `~/src/aitrader`
(a symlink the compose file names) and test scripts run in the image through
`scripts/run-in-image`; a failed build followed by `up -d` silently recreates
containers on the old image, so check the build succeeded.

Check: `curl 127.0.0.1:<broker port>/health` answers healthy; the dashboard
shows the account; the trader's first turn calls the broker's tools. Starting
and stopping traders, and deploys, are the owner's to run unless the owner
says otherwise.

---

## B. A program that trades through the daemon

### B1. Install and run

```
pip install "aitrader[alpaca,dashboard] @ git+https://github.com/sshoecraft/aitrader"
```

The base install is the broker core; your broker's backend is an extra
(`ibkr`, `ironbeam`, `tradestation`, `alpaca`), as are `control`,
`dashboard` and `watchdog` (`docs/packaging.md`). A daemon started for a
backend whose extra is missing stops at once, naming the extra to install.
Write `broker.toml` and `secrets.toml` as
in A4, with a role of your program's own:

```toml
[alpaca.roles]
engine    = 31        # your program calls as "engine"
dashboard = 80
```

Run `aitrader-broker` (and `aitrader-api` if you want the equity curve or
the dashboard) as services from local disk, never from `/src`. One daemon
per account. Every order your program places goes through the daemon: an
order placed on the same account by any other path is "not mine" to the
daemon, and the daemon never modifies or cancels it.

### B2. The protocol

Loopback HTTP, JSON, no auth:

| Request | Answer |
|---|---|
| `POST /call/<tool>` `{"role": "engine", "args": {...}}` | `{"result": ...}`, or HTTP 422 `{"error": "<the reason>"}` |
| `GET /health` | `{"healthy", "connections": {role: {"client_id", "healthy", ...}}, ...}` |
| `GET /stream?role=engine&instruments=<ids>` | server-sent events: `fill`, `order_status`, `connection` for every order; `tick` for the instruments asked |

The tools and their arguments are `aitrader/broker/tools.py`; unknown or
missing arguments are refused. With aitrader installed,
`aitrader.broker.client` has `call(tool, args, role, url)`, `stream(...)`,
`health(...)`; `requests` is enough otherwise.

**Never resend a placement whose answer was lost.** Look it up first, by the
`order_ref` you gave it (`open_orders`, `completed_orders`). The daemon never
sends an order twice; your program must not either. One order you hold the id
of is `get_order(perm_id=...)`, whatever its status. Order ids are numbers on
IBKR and strings elsewhere (Alpaca UUIDs, Ironbeam's `<id>.SL`): keep them as
the daemon gives them.

### B3. Contracts

| You want | Spec |
|---|---|
| anything already seen | `{"instrument_id": 12}`: every contract in every answer carries one, stable for the life of `broker.db` |
| a stock | `{"symbol": "AAPL"}` (IBKR adds `sec_type`, `exchange` as it needs) |
| a coin | IBKR `{"symbol": "BTC", "sec_type": "CRYPTO"}`; Alpaca also `{"symbol": "BTC/USD"}` |
| a future | `{"symbol": "MES", "sec_type": "FUT", "exchange": "CME"}` (the front month) |

Key your own records on the backend's native symbol in the contract
(`alpaca_symbol` on Alpaca, `exch_sym` on Ironbeam, `con_id` on IBKR) or on
`instrument_id`.

### B4. What answers look like

The same shapes from every backend; each backend's page lists what it adds
or cannot give.

**Order**: `order_id`, `perm_id` (act on an order by `perm_id`), `status`
(`Submitted`, `PreSubmitted`, `Filled`, `Cancelled`, `Inactive` = rejected;
Alpaca adds `Replaced`), `ib_status` (the broker's own word), `action`
(`BUY`/`SELL`), `quantity`, `filled`, `remaining`, `avg_fill_price`,
`order_type` (`MKT` `LMT` `STP` `STP LMT` `TRAIL` ...), `limit_price`,
`stop_price`, `tif`, `order_ref` (your tag), `mine`, `contract`.

**Position**: `contract`, `position` (negative short), `avg_cost`,
`market_price`, `market_value`, `unrealized_pnl`.

**Account**: `summary` in IBKR's tags (`NetLiquidation`, `TotalCashValue`,
`BuyingPower`, `InitMarginReq`, ...; which tags exist depends on the
backend), `pnl` (`daily`, `realized`, `unrealized` since ET midnight).

**Quote**: `bid`, `bid_size`, `ask`, `ask_size`, `last`, `last_size`, `open`,
`high`, `low`, `volume`, `prior_close`, `time`, `data` (`live`/`delayed`), or
`errors`.

**Bar**: `time`, `open`, `high`, `low`, `close`, `volume` (`wap`, `count`
where the backend has them). One contract per call; the last `max_bars` of
`duration` back from `end`.

**Execution**: `exec_id`, `time`, `contract`, `side` (`BOT`/`SLD`), `shares`,
`price`, `perm_id`, `order_ref`, `mine`, `commission`, `realized_pnl` (net,
on a fill that closed or reduced; absent on one that opened).

### B5. Behaviour to expect

- **Tag every order** with `order_ref`: it comes back on the order, its
  fills, and (on Alpaca) the replacement after a modify.
- **`close_position` cancels your own working orders on the contract first**
  (so a resting stop cannot fill on top of the close), then closes;
  others' orders are listed in the answer, never cancelled.
- **A modify may return a different order.** On Alpaca it is a replacement
  (new id, same `order_ref`, the old one `Replaced`): store the new id. On
  IBKR the id stays.
- **Refusals are answers.** A broker that cannot do something (a crypto
  stop-market on Alpaca, a trailing stop on Ironbeam, options outside IBKR)
  refuses with the reason; nothing is quietly altered into something it can
  do.
- **No account number or id** appears in any answer.
- Fills realize P&L from the day the daemon first ran (`executions`'
  reach is the backend's: IBKR about 7 days, Ironbeam and Alpaca 35).

---

## Worked example of B: `/src/trader` on Alpaca

`/src/trader` has its own `Broker` ABC (`trader/broker.py`) and an Alpaca
adapter (`trader/brokers/alpaca.py`); everything above them goes through
`trader/command.py`, which routes each call by method name to the execution
broker, or to a separate data broker for the data methods. The fit:

- a new execution-broker driver, `trader/brokers/aitrader.py` (`broker =
  "aitrader"` in `broker_factory.build_execution_broker`), implementing the
  ABC by calling the daemon and returning `/src/trader`'s own dict shapes, so
  nothing above `Command` changes;
- **market data stays on the existing `AlpacaBroker`** through `Command`'s
  data-broker tier (`data_broker = "alpaca"`, `data_broker_methods` =
  `get_snapshot`, `get_snapshots`, `get_bars`, `get_tradeable_assets`,
  `get_market_movers`, `get_most_actives`, `get_news`): bulk bars over
  hundreds of symbols, a feed chosen per call (SIP or delayed SIP for volume
  questions), the full asset list. The daemon takes one contract per bars
  call and one feed per instance;
- `/src/trader`'s policy stays in `/src/trader`: its long-only check in
  front of every sell, its 0.5% limit for a crypto stop (sent as `STP LMT`),
  its simulated crypto bracket (built from `place_order` calls).

| `Broker` method | Daemon | Into `/src/trader`'s shape |
|---|---|---|
| `connect` / `reconnect` | `GET /health` | healthy and the role present, else raise |
| `wait` | — | `time.sleep(0.1)` |
| `submit_async` | — | a thread pool, as `AlpacaBroker` |
| `get_account` | `account` | `cash`←`TotalCashValue`; `equity`, `portfolio_value`←`NetLiquidation`; `buying_power`←`BuyingPower`; `long_market_value`←`LongMarketValue`; `short_market_value`←`ShortMarketValue`; `pattern_day_trader`←`PatternDayTrader`; `daytrade_count`←`DayTradeCount`; `daytrading_buying_power`←`DayTradingBuyingPower` |
| `get_portfolio_history(period, timeframe)` | `aitrader-api` `GET /portfolio_history?period=&timeframe=` | already `base_value`, `equity`, `profit_loss`, `profit_loss_pct`, `timestamp` (from the daemon's 15-minute equity snapshots) |
| `get_positions`, `get_position`, `get_position_qty` | `positions`, filtered by `alpaca_symbol` | `symbol`←`alpaca_symbol`; `qty`←`position`; `side`←its sign; `avg_entry_price`←`avg_cost`; `current_price`←`market_price`; `market_value`; `unrealized_pl`←`unrealized_pnl`; `cost_basis` = `avg_cost × |qty|`; `unrealized_plpc` = `unrealized_pnl / cost_basis`; `asset_class` from `sec_type` (`STK`→`us_equity`, `CRYPTO`→`crypto`) |
| `place_limit_order`, `place_market_order`, `place_stop_order`, `place_stop_limit_order` | `place_order` (`order_type` `LMT`/`MKT`/`STP`/`STP LMT`; notional as `cash_quantity`; `outside_rth` for extended hours) | the order dict below |
| `place_bracket_order` (stocks) | `place_bracket_order` (`stop_limit_price` for a stop-limit stop) | the answer's `entry` |
| `modify_order` | `modify_order(perm_id=..., ...)` | the answer is the new order: store its id |
| `get_order(id)` | `get_order(perm_id=id)`: any order of the account, any status or age | the order dict below; a `Replaced` order's `replaced_by` names its replacement |
| `get_orders(status, after, until, limit)` | `open_orders` (open); `completed_orders` (closed, today ET) | before today: see the gaps |
| `get_open_orders_for_symbol` | `open_orders(all_clients=True)` filtered | |
| `cancel_order` | `cancel_order(perm_id=...)` | |
| `close_position(symbol)` | `close_position(contract)` | the answer's `close_order` |
| `get_fill_activities(after)` | `executions(since="YYYYMMDD HH:MM:SS")` | `id`←`exec_id`; `symbol`←`alpaca_symbol`; `side` `BOT`→`buy`, `SLD`→`sell`; `qty`←`shares`; `price`; `transaction_time`←`time`; `order_id`; `type`=`fill`. Fills belong to the account: keep this on the execution driver, out of `data_broker_methods` |
| `get_available_types` | `market_status(asset_classes=["stock","crypto"])` | `{class: open_now}`, `stock` outside the regular session only with `extended_hours` set |
| `get_market_session` | `market_status(asset_classes=["stock"])` | `regular` if `regular_open_now`, `extended` if `open_now`, else `closed` |
| `get_trading_hours(class)` | `get_market_schedule(days=7, asset_classes=[class])` | `regular`←`regular_sessions`, `sessions`←`sessions` (`open_utc`/`close_utc`); crypto `{"continuous": True}` |
| `get_session_close(date)` | `get_market_schedule` | that ET date's `regular_sessions` `close_utc` |
| `wait_for_fill` | poll `get_order`, or read `fill`/`order_status` events on `GET /stream` | |
| `get_currency_balances`, `flatten_*` | — | Alpaca is USD-only: the ABC's defaults |

Order dict into `normalize_order`'s shape: `id`←`order_id`, `symbol`←
`contract.alpaca_symbol`, `side`←`action` lower case, `qty`←`quantity`,
`filled_qty`←`filled`, `filled_avg_price`←`avg_fill_price`, **`status`←
`ib_status`** (Alpaca's own word, which `/src/trader` already compares
against), `type`←`order_type` (`MKT`→`market`, `LMT`→`limit`, `STP`→`stop`,
`STP LMT`→`stop_limit`, `TRAIL`→`trailing_stop`), `time_in_force`←`tif`
lower case, `order_class`←`bracket` when it has `linked` or `parent_id`,
`limit_price`, `stop_price`, `created_at`←`submitted_at`; strings, `""` for
none.

**Gaps** (what `/src/trader` uses that the daemon has no tool for):

| Used for | Missing |
|---|---|
| `get_orders(after, until)` | a listing of completed orders before today (one order of any age is `get_order`) |
| a position's `qty_available` | not reported |
| the account's `status` | not reported |

Until the base has them, the driver reads these from Alpaca through the
existing `AlpacaBroker`, **read-only** (`get_orders`, `get_position`,
`get_account`): every placement, modify and cancel goes through the daemon
so it is tagged, recorded, and seen by the dashboard and the control plane.

**Proving it**, on a paper account before live: aitrader's
`tests/alpaca_readonly.py`, `tests/alpaca_daemon_readonly.py` and
`tests/alpaca_paper_orders.py --fill` prove the daemon on the account's keys;
the driver's own test (in `/src/trader`) runs the same round trip through the
`Broker` ABC and compares each field with what `AlpacaBroker` returns.
