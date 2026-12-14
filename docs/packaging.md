# packaging — aitrader as a base that trading apps install

## What it is

aitrader is the **base**: the infrastructure a trading app runs on. It is not
an app. An app is a trader with its own prompt, account and market:
`/src/futures` (the futures trader) and `/src/smallcaps` (the small-cap
trader). Each app installs the parts of the base it uses, and nothing in the
base names an app.

```
reports ──► control ──► broker core ◄── backends
watchdog ─┘    ▲            ▲
dashboard ─────┴────────────┘
```

Every arrow points one way. That is measured, not intended: it is the import
graph of `aitrader/` (no module imports a report, nothing in the broker core
imports the control plane or the dashboard).

## One repo, one distribution, extras per component

`/src/aitrader` publishes one distribution, `aitrader`, installable from git
and publishable to PyPI unchanged. Each
component is an **extra**, so an app installs exactly the dependencies of what
it runs:

```
pip install "aitrader[ironbeam,control,dashboard,watchdog] @ git+https://github.com/sshoecraft/aitrader"   # futures
pip install "aitrader[ibkr,control,dashboard,watchdog] @ git+https://github.com/sshoecraft/aitrader"       # smallcaps
pip install "aitrader[alpaca,control,dashboard,watchdog] @ git+https://github.com/sshoecraft/aitrader"     # a trader on Alpaca
pip install "aitrader[all] @ git+https://github.com/sshoecraft/aitrader"                                   # every component
```

| Component | Modules | Extra | Its own dependencies |
|---|---|---|---|
| broker core | `broker/daemon.py`, `db.py`, `client.py`, `tools.py`, `config.py`, `mcp_server.py` (broker-mcp: tools, clock, waits), `statement.py` (fills from a statement into the ledger; the daemon serves it), `backends/__init__.py`, `backends/session_hours.py` (the hours format every backend speaks), `backends/cost_basis.py`; `timeutil.py`, `logsetup.py`, `config.py`, `report.py` (what any report for the owner shares) | (base) | `mcp>=1.2,<2`, fastapi, uvicorn, tzdata |
| IBKR backend | `backends/ibkr.py`, `ibkr_connection.py`, `ibkr_contracts.py` | `ibkr` | `ib_async==2.1.0` |
| Ironbeam backend | `backends/ironbeam.py`, `backends/exchange_hours.py` | `ironbeam` | `requests`, `websockets`, `pandas_market_calendars` |
| TradeStation backend | `backends/tradestation.py`, `tradestation_auth.py`, `backends/exchange_hours.py` | `tradestation` | `requests`, `pandas_market_calendars` |
| Alpaca backend | `backends/alpaca.py` | `alpaca` | `requests`, `websockets` |
| control plane | `control/` (service, plane, `control-mcp`) | `control` | none beyond the core |
| dashboard | `api.py`, `sessions.py`, `portd.py`, the built UI, `aitrader-ui` | `dashboard` | `pandas_market_calendars`, `tomli-w`, `requests` |
| watchdog | `watchdog.py` | `watchdog` | none beyond the core |

Every module is in the one wheel; an extra brings only the third-party
libraries its component imports. `backends.load` imports a backend only when
`broker.toml` names it, so a missing extra fails exactly one thing: the
daemon refuses to start with that backend, naming the extra to install
(`MissingExtra`). Checked 2026-12-14 in a clean venv: the base alone imports
the daemon, broker-mcp, the control plane and the watchdog, and `ibkr`,
`ironbeam` and `alpaca` each stop naming their extra; each extra's dry-run
resolves exactly its libraries. The image installs `aitrader[all]`.

(From a `/src` checkout on the Mac, pip's wheel build fails on the NFS
mount's `._` AppleDouble files; build from a copy made with
`COPYFILE_DISABLE=1 tar --exclude '._*'`, as `scripts/run-in-image` does.)

### Why one repo and not a repo per component

The components change together. The tool surface (`broker/tools.py`) is what
broker-mcp registers with Claude, what the daemon binds arguments against, and
what the control plane's orders are written in; the dashboard opens
`broker.db` and `control.db` directly through `broker.db`, `control.store` and
`control.tasks`. Separate repos would turn each of those seams into a version
pin and a compatibility table between packages with one maintainer and one
release pace. A component earns its own repo when it gains a consumer outside
this family and starts changing at its own pace; then it leaves by a subtree
split of one directory.

### Why the extras rather than one install of everything

A futures app has no reason to install `ib_async`, and an app on Alpaca no
reason to install pandas for its broker. The extras are also the documentation of what each app
depends on: `aitrader[ironbeam,control,dashboard]` says what the futures trader
runs.

## What is not in the base

Everything that belongs to one trader lives in that app's project:

| In the app | Why it is the app's |
|---|---|
| the system prompt | the trader's instructions, the owner's to write |
| compose services and the non-secret config templates (`broker.toml`, `settings.toml`) | which backend, which ports, which roles, whether a control plane runs: that is the instance |
| its report (`aitrader_smallcaps/movers_report.py`, `aitrader_futures/futures_report.py`) | each answers a question about one trader's market |
| its ccimprove adapter | one adapter per app |
| app-specific policy (a long-only rule, a strategy) | the base places what it is asked for and decides nothing |

The helpers both reports use (the report config, read-only database access,
time and money formatting, the mail) are in the base as `aitrader/report.py`;
the reports themselves are in their apps.

## The app projects

| | `/src/smallcaps` | `/src/futures` |
|---|---|---|
| package | `aitrader_smallcaps` (`aitrader-movers-report`) | `aitrader_futures` (`aitrader-futures-report`) |
| installs | `aitrader[ibkr,control,dashboard,watchdog]` | `aitrader[ironbeam,control,dashboard,watchdog]` |
| image | `smallcaps:latest` `FROM aitrader-base`; `smallcaps-codex:local` on it | `aitrader:latest` `FROM aitrader-base` |
| home | `~/smallcaps` | `~/aitrader` |
| holds | its report, prompt, compose services, config templates, the Codex runtime | its report, prompt and trading rules (`CLAUDE.md`), compose services, config templates |

The image tags and console-script names are the ones the stack and the
owner's report jobs already use, so moving the code changed nothing that
runs. The homes still hold what each trader reads at run time (its prompt,
its config, its secrets); the app holds the versioned copy.

## The base image

The trader's runtime is the same for every Claude Code trader: Python, Node,
the Claude CLI, ccenv (ccloop, ccmemory), tmux, and `docker/agent-run`. That is
the base image, built here. An app's image is `FROM` it and adds the app's
extras and files. `docker/agent-run` stays in the base because nothing in it
names an app: the prompt path, the home and the MCP registrations are the
same shape for every app.

## Versioning

One version for the distribution (`aitrader.__version__`, `CHANGELOG.md`). An
app pins nothing by default and takes the base's newest commit at its next
image build, as it takes ccenv's; an app that must hold a base version pins a
commit in its own install line.

## The Alpaca backend

The base trades on Alpaca as on any other broker:
`aitrader/broker/backends/alpaca.py`, under the `alpaca` extra, written to the
backend contract in `docs/broker.md` like the other three, so an instance on
Alpaca gets the daemon, broker-mcp, the control plane and the dashboard.

Its method bodies are `/src/trader`'s `trader/brokers/alpaca.py`, moved off
the alpaca-py SDK onto plain REST, with every default that chose a price
removed (a crypto stop-limit 0.5% through the stop, a bracket's stop-limit at
`stop_loss × 0.995`, a simulated crypto bracket): the daemon places what it
is asked for. The mapping of the tool surface, the modify-as-replacement
rule, the close and the fills are in `docs/alpaca.md`.

`/src/trader` is not an app of the base: it keeps its own broker layer and is
not changed (owner, 2026-12-14). Its adapter is where the Alpaca backend's
bodies came from, nothing more.

## Open

- **Three reads `/src/trader`'s adapter has that the tool surface does not**:
  an equity curve, the whole tradeable asset list, and a data feed chosen per
  call. With `/src/trader` unchanged, nothing calls them. The base already
  records the equity curve for every backend (`equity_snapshots`); the feed
  is chosen per instance (`[alpaca] quote_feed`, `bars_feed`); an asset list
  is a fact a trader could survey from, which IBKR's API does not offer. Add
  one when a trader on the base needs it.
- **`~/trading/docker-compose.yml`** still builds both instances from this
  tree. Pointing it at the apps (`include:` of each app's `compose.yml`, the
  builds through each app's `scripts/build-image`) is the owner's deploy; until
  then a `compose build` here would produce images with no report in them.
