# aitrader

A persistent AI agent (Claude Code under ccloop) is the entire decision-maker
for a trading account. Everything in this repo is infrastructure: a broker, a
control plane that carries out what the agent wrote, a memory of what happened
to it, a clock, a dashboard. None of it decides what to trade, when, how much,
or when to exit.

aitrader is a **base**: it names no trader. A trader is its own project, with
its prompt, config and compose services, on an image built from this one.

Licensed under PolyForm Noncommercial 1.0.0 (`LICENSE`).

**Building another project on aitrader** (a new AI trader, or a program that
trades through the broker daemon): start at `docs/integrating.md`.

## What runs

One image (`Dockerfile`, `aitrader-base`). Each trader is an **instance**: one
home directory and one set of these services, with ports of its own.

| Service | What it is | Docs |
|---|---|---|
| `aitrader-broker` | the broker daemon: every connection to the broker, `broker.db` (orders, fills, equity, the action log), a push stream of fills and ticks | `docs/broker.md` |
| `aitrader-control` | the control plane: holds the tasks the trader wrote, tests their conditions on every tick and sends each order exactly as written. Runs where `broker.toml` has a `[control]` table | `docs/control.md` |
| `aitrader-memory` | the trader's memory: what happened on its own trades, recorded by code and put in front of it before it enters or changes one. Runs where `broker.toml` has a `[memory]` table | `docs/memory.md` |
| `aitrader-api`, `aitrader-ui-run` | the dashboard: account, positions, ledger, equity curve, log; the owner's Sell and Cancel | `docs/api.md`, `docs/ui.md` |
| `aitrader-watchdog` | texts and mails the owner when the broker, the API or the control plane stops answering | `docs/watchdog.md` |
| `aitrader-run` (`docker/agent-run`) | the trader: Claude Code as an interactive TUI under ccloop, in tmux. Its tools are `broker-mcp` (broker, market hours, the clock, the waits) and `control-mcp` | `docs/docker.md` |

## Brokers

| Backend | Trades | Docs |
|---|---|---|
| `ibkr` | stocks, options, futures, forex, crypto, through an IB Gateway | `docs/broker.md` |
| `alpaca` | US stocks and crypto | `docs/alpaca.md` |
| `ironbeam` | futures | `docs/ironbeam.md` |
| `tradestation` | stocks and futures | `docs/tradestation.md` |

One key in `broker.toml`, `backend`, picks the broker that holds the account.
A second, `data_backend`, reads the market from another one: orders, fills and
positions at Alpaca, say, with quotes, bars, scanners, news and depth from
IBKR. The data backend is never sent an order.

## Install

As the image, built by a trader's own project (`docs/packaging.md`), or as a
package with only the parts used:

```
pip install "aitrader[alpaca,control,dashboard] @ git+https://github.com/sshoecraft/aitrader"
```

Extras: `ibkr`, `alpaca`, `ironbeam`, `tradestation`, `control`, `memory`,
`dashboard`, `watchdog`, or `all`.

## Running an instance

The services come up with the stack. The trader is in the `trader` profile and
trades only when started by name.

```
docker compose -f ~/trading/docker-compose.yml up -d           # every service but the traders
docker compose -f ~/trading/docker-compose.yml up -d <name>    # the trader
docker exec -it <name> tmux attach -t <name>                   # watch it (detach: Ctrl-B d)
docker compose -f ~/trading/docker-compose.yml stop <name>     # stop trading
```

## Configuration

In the instance's home, which is `/home/aitrader` inside its containers:

- `~/.config/aitrader/broker.toml` — the backend (and the data backend), its
  connection per role, and the `[control]` and `[memory]` tables. The keys are
  in the docstring of `aitrader/broker/config.py`. What it points at picks the
  account; nothing the trader is shown says whether that is paper or live.
- `~/.config/aitrader/settings.toml` — the dashboard's ports, portd name and
  title, and who the watchdog tells.
- `~/.config/aitrader/secrets.toml` — broker keys (mode 600). Never in a repo.
- `~/system-prompt.md` — the trader's system prompt, from its own project.

## Layout

```
aitrader/
  broker/          the broker daemon, its database, its client, broker-mcp
    backends/      one module per broker
    barstore.py    every bar downloaded, kept and answered from (bars.db)
  control/         the control plane, its client, control-mcp
  memory/          the memory service and the hook Claude Code runs
  api.py           the dashboard backend
  watchdog.py      tells the owner when something stops answering
  report.py        what the traders' own reports share
docker/            the launchers inside the image (agent-run, ui-run)
ui/                the dashboard frontend (React)
scripts/           tools run by hand
tests/             *_offline.py needs no broker; the probes and paper tests
                   say in their docstrings what they connect to
docs/              design, one file per part
```

`CHANGELOG.md` holds what changed and why.
