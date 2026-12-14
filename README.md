# aitrader

A persistent AI agent (Claude Code under ccloop) is the entire decision-maker
for a trading account. Everything in this repo is infrastructure: a broker, a
clock, a dashboard. None of it decides what to trade, when, how much, or when
to exit.

Licensed under PolyForm Noncommercial 1.0.0 (`LICENSE`).

**Building another project on aitrader** (a new AI trader, or a program that
trades through the broker daemon): start at `docs/integrating.md`.

## What runs

One image (`Dockerfile`), four services in the trading stack
(`~/trading/docker-compose.yml`, beside the IB Gateway):

| Service | What it is | Docs |
|---|---|---|
| `aitrader-broker` | the broker daemon: every connection to the configured backend (IBKR today), `broker.db`, the action log | `docs/broker.md` |
| `aitrader` | the trader: Claude Code as an interactive TUI under ccloop, in tmux; its tools are `broker-mcp` from this package (broker tools, market hours, the clock and the waits) | `docs/docker.md` |
| `aitrader-api` | the dashboard backend: read-only views of `broker.db` | `docs/api.md` |
| `aitrader-ui` | the dashboard (React) | `docs/ui.md` |

```
docker compose -f ~/trading/docker-compose.yml up -d --build   # gateway, broker, api, ui
docker compose -f ~/trading/docker-compose.yml up -d aitrader  # the trader, by name only
docker exec -it aitrader tmux attach -t aitrader               # watch it (detach: Ctrl-B d)
docker compose -f ~/trading/docker-compose.yml stop aitrader   # stop trading
```

## Layout

```
aitrader/
  broker/        the broker daemon, its database, its client, broker-mcp
                 (with the clock, market hours and blocking waits)
    backends/    one module per broker (ibkr.py, ironbeam.py, tradestation.py,
                 alpaca.py)
  sessions.py    exchange calendars for the dashboard's market flags
  api.py         the dashboard backend
docker/agent-run the trader's launcher inside the image
ui/              the dashboard frontend
docs/            design, one file per part
tests/           version_consistency.py
```

## Configuration

- `~/.config/aitrader/broker.toml` — the broker's backend, its connection per
  role (IBKR: fixed client ids), and the address its clients reach it at.
  The Gateway port in it picks the account; nothing else in the stack knows
  or shows whether that account is paper or live.
- `~/.config/aitrader/settings.toml` — the dashboard's ports and portd name.
- `~/aitrader/system-prompt.md` — the trader's system prompt (its home is
  `~/aitrader`).
