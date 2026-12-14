# api — the dashboard backend (`aitrader/api.py`, `aitrader-api`)

## What it is

A FastAPI app the dashboard UI (`ui/`) reads. Everything it shows comes from
the broker daemon's database (`broker.db`, opened read-only; see
`docs/broker.md`), which the daemon's recorder keeps current. Its two
controls — close a position, cancel an order — are the owner's hands on the
account. They go through the same broker daemon the trader uses, as the
`dashboard` role, and decide nothing.

## Endpoints

| Endpoint | Source |
|---|---|
| `GET /status` | `live_state` (account, positions, open orders) mapped to the UI's shapes; `as_of` = when the broker recorded them, `error` = the last read's failure (the data is then the last good read) |
| `GET /health` | the broker daemon's `/health` |
| `GET /portfolio_history?period&timeframe` | `equity_snapshots`, ending at the latest recorded equity |
| `GET /trades?period` | the ledger: every fill in the period as a trade — time, side, symbol, qty, price, total (qty × price × multiplier / price magnifier; null for a future whose magnifier is not known yet) and its currency (the instrument's: yen for USD.JPY, never converted, since no fill carries a conversion rate), reason (the trader's, or what happened: stopped out / take profit / manual sell ...), realized P&L — plus the period's realized P&L and commissions |
| `GET /benchmark?symbol&period` | Yahoo (broker-independent) |
| `GET/PUT/DELETE /settings` | `settings.toml` |
| `GET /log?bytes&include_reads` | the broker's action log (`actions`), rendered as text, newest last |
| `GET /tasks?reports` | the control plane's open tasks, each in the words the trader was answered with, and its newest reports, read from `control.db` read-only (`docs/control.md`). `enabled` is false in an instance with no `[control]` table, and the UI then shows no tasks panel |
| `POST /cancel/{perm_id}` | `cancel_order` through the daemon, sent on the connection that placed the order |
| `POST /sell?instrument_id` | cancel every working order on the instrument, then `close_position` at market |

## Controls

**Cancel** names an order by perm_id. IBKR lets only the client id that
placed an order cancel it. The daemon holds the trader's connection and
records which connection placed each order, so it sends the cancel there.
Under 2.0.0's predecessor the dashboard had its own connection, and the same
button returned 200 and cancelled nothing.

**Sell** closes the whole position in one instrument. Every working order on
it is cancelled first, each on its own connection: a stop left behind would
fill after the close and open a position the other way. If any of them
cannot be cancelled (placed by a program the broker holds no connection for),
nothing is closed and the response (409) lists what was refused. After
either action the API asks the daemon to record at once (`POST /record`), so
the next `/status` shows the effect.

## `/status`

- **Positions.** Each recorded position carries its contract details, so
  prices are restated in the units the contract is **quoted** in: for a
  future, the price is market value over dollars per quoted point
  (multiplier / price magnifier) and the entry is average cost over the same.
  IBKR's portfolio price for a cents-quoted future (grains, softs,
  livestock) is dollars per unit, and its average cost is dollars per
  contract; shown raw, a short MZW read 6.2715 beside a 646 stop.
- **`sector` / `industry`** are the contract's category and industry.
- **`open_now`** is whether now falls inside the contract's own published
  trading hours; **`available_types`** (the header's market flags) is
  whether each asset class's market is open, from the exchange calendars
  (`aitrader.sessions`).
- **Protective orders.** Each open stop or limit is matched to its position
  (same symbol, opposite side, same expiry; FX pairs inverted), which fills
  the Stop / Limit / % columns and the heat: risk at the stop as a share of
  equity, or the whole market value when there is no live stop. Display
  only — nothing reads it to decide anything.
- **`day_pl`**: equity now minus the first snapshot of the ET day.

## Run

`aitrader-api` binds the port portd allocates it (`<portd_name>-api`), else
`settings.toml` `api_port`, and writes the bound port to
`<state_dir>/api_port`. `api_host` must stay loopback: nothing here has auth.
