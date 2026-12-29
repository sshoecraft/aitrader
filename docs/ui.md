# ui — the aitrader dashboard frontend

`ui/` is the React + TypeScript + Vite single-page app for aitrader. It is part of
this one project (not a separate repo) — just the frontend half, the way
`aitrader/` is the backend half. It shows account, positions, orders, the
ledger, the equity curve and the broker's action log, and offers the owner's
controls: Sell (close a position, through the control plane where one runs,
else straight at the broker; its working orders are cancelled first)
and Cancel (one order, whoever placed it), both behind a Yes/No confirm, plus
a settings editor. No trading cognition lives here — see `docs/api.md` for
how the controls reach the broker.

## How it connects to the backend

- The SPA talks to the dashboard API (`aitrader/api.py`, the `aitrader-api`
  service) over HTTP.
- The API base is injected at **runtime** via the static server's `/config.js`
  route (`window.__API_PORT__` / `__API_HOST__`), so the same build points at any
  API port with no rebuild. Default API port **2499** (`aitrader/config.py`);
  fallback in `ui/src/api.ts` is also 2499. See `docs/api.md` for endpoints.
- The dashboard's name comes the same way: `settings.toml` `ui_title` (default
  `AITrader`) is passed to the static server as `--title` and reaches the page
  in `/config.js` as `window.uiTitle`. The browser tab reads the name and the
  day's P&L (`App.tsx`). Two instances on one host each set their own, so
  their tabs can be told apart; nothing else on the page names the instance.

## Build & serve

- Built in the image's `ui` stage (`npm ci && npm run build`, which runs `tsc`);
  `dist/` lands at `~/.local/share/aitrader/ui` in the image.
- Served by **`ui/bin/trader_ui`** — a small stdlib `http.server` that serves the
  SPA (with index.html fallback) and emits `/config.js`. The `aitrader-ui` launcher
  (`bin/aitrader-ui`) execs it with `--port`/`--api-port`/`--title` from `settings.toml`;
  the `aitrader-ui` compose service runs that launcher.

## Source layout (`ui/`)

```
src/
  main.tsx            React entry point
  App.tsx             root component, data refresh loop
  api.ts              all HTTP calls + runtime API-base resolution
  types.ts            response interfaces
  App.css             styles
  components/
    Header.tsx        connection/equity/cash/P&L/heat + equity chart (VTI overlay)
    PositionsTable.tsx open positions (stop/limit/heat), with Sell
    AllocationPanel.tsx sidebar donuts (cash vs invested, by position/sector/
                      class, heat, P&L). Every position held counts, long or
                      short, sized by |market value| (a short's is negative);
                      heat is a fraction of equity and prints as a percent.
    OrdersTable.tsx   open orders, with Cancel
    TasksPanel.tsx    the control plane's open tasks and newest reports (GET /tasks);
                      renders nothing in an instance with no control plane
    LedgerTable.tsx   every fill as a trade, with its kind, the trader's reason and P&L (period buttons)
    LogPeek.tsx       tail of the broker's action log (LogViewer.tsx: the full log)
    SettingsPanel.tsx dynamic settings editor (renders from /settings JSON)
bin/trader_ui         static server (SPA + /config.js port injection)
dist/                 built output (deployed to ~/.local/share/aitrader/ui)
public/  index.html  vite.config.ts  tsconfig*.json  package.json  node_modules/
```

## Market flags and the Sell button

The header's per-class flags render `/status.available_types`: whether each
asset class's market is open now, from the exchange calendars (Open, Closed,
or Unknown when a class's value is `null`). A position's Sell button takes
the position's own `open_now` first (that contract's published trading hours)
and the class flag only when that is null: the futures flag is CME equity
futures' session, so a grain or livestock position can be shut while Futures
reads Open.

## Equity chart VTI benchmark (Header.tsx)

Range selector: `1D / 1W / 2W / 1M / 3M / 6M / 1Y`. Each range maps to a
`portfolio_history` period (equity line, from the broker's equity snapshots
via `portfolio_since` → `PORTFOLIO_PERIOD_DAYS` in `api.py`) and a `/benchmark`
period for the VTI overlay (Yahoo, broker-independent). Adding a range is
front-end + (if a new day-window) one `PORTFOLIO_PERIOD_DAYS` entry.

The masthead equity sparkline overlays a VTI benchmark (amber dashed). Equity
comes from `/portfolio_history` (the broker's snapshots, **24/7**: the recorder
runs around the clock); VTI comes from `/benchmark` and only exists during
equity-market sessions. The two grids don't always overlap, so the overlay has **two modes**:

- **Mode A — windows overlap** (the normal case, incl. weekday intraday): VTI is
  sampled at each equity timestamp via nearest-bar (`alignBars`) and rebased to
  the first sample. It shares the equity x-grid, so the crosshair tooltip can
  report VTI% at every hovered equity point (`benchVals`).
- **Mode B — windows don't overlap** (1D on a **weekend/overnight**: equity is
  today's 24/7 crypto snapshots while VTI's latest bars are a prior session):
  nearest-bar would snap *every* equity point onto a single VTI bar → a flat 0%
  line hidden behind the (also-flat) equity line — the "VTI line missing on 1D"
  bug. Instead, plot VTI's own **most-recent session** (`lastSessionBars`) on its
  own time axis, rebased to that session's first bar, spanning the chart width.
  The VTI session is then resampled onto the equity x-grid (`resampleByX`) so the
  crosshair tooltip + amber dot still report a VTI% at the hovered screen position
  (matching the line at that x); the footer VTI% / Δ stats render too. Mode chosen
  by `windowsOverlap` (epoch-range intersection of the equity timestamps vs the VTI
  bars). Added in UI 1.4.3; Mode-B tooltip restored in UI 1.5.1.
