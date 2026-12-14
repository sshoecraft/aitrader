---
name: compiled-install-packaging-deploy
description: aitrader 1.0.0-1.7.4 packaging/install/deploy: ports and portd-name collisions, gateway repo merge, IBC layout, node/pip/ib_async bootstrap traps.
metadata:
  type: project
tags: [compiled, packaging, install, deploy, ports, gateway, portd]
---

# Packaging, install, and deploy history

Chronological record of how aitrader went from a dev checkout to a one-command-installable product, and the recurring failure modes: source-vs-installed confusion, port/name collisions on shared hosts, dependency-bootstrap edge cases.

## 1.0.0 (2026-06-18) — one shippable product `aitrader-product-packaging-1.0`

- `/src/aitrader` is the whole product: `aitrader/` (3 MCP servers + API backend + brokers + journal), `ui/`, `systemd/`, `bin/`, `prompts/`, `skills/`, `install.sh`. The IBKR **gateway server** was the ONLY thing split out, into `/src/aitrader-ibkr-gateway`, per the user's explicit instruction (needs paper/live + credential + consent decisions); reversed at 1.6.0. aitrader shipped only the IBKR *client* (`brokers/ibkr*.py`, `[ibkr]` extra, `aitrader-gateway-wait`, `ibgateway-ready.service`). Contract: that repo's unit MUST be `ibgateway.service` on `ibkr_host:ibkr_port`.
- `ui/` was de-vendored (it was a fork of a standalone trader-ui project). Removed: `ui/Makefile`, `ui/systemd/`, `ui/docs/`, `ui/.ccmemory/`, `ui/README.md`, `ui/state.md`, `ui/CLAUDE.md`, stray `ui/{p,ledger-check.png,.playwright-mcp}`. `ui/` is now JUST the SPA (src/, public/, bin/trader_ui, dist/, package.json, node_modules, configs). UI doc moved to top-level `docs/ui.md`. Build: top-level `make ui` or `install.sh` (build from `ui/`, serve `~/.local/share/aitrader/ui`).
- `install.sh` default = NO prompts: install + seed `settings.toml` (broker=alpaca, ports 7500/7501 at the time; were 7099/7100 before; config.py `api_port`=7500) + a templated `secrets.toml`, then say "edit those two files, then `systemctl --user enable --now …`". It does NOT auto-enable while keys are templated. `--wizard` = prompts + auto-enable; `-y --broker X --…keys` = fully non-interactive + auto-enable. The user finds prompt-by-default a waste of time; keep template-seed default.
- Snapshot = systemd timer (`aitrader-snapshot.{service,timer}`), not cron.
- Makefile is DEV-only (build/install/ui); users use `install.sh`. Realigned (no gateway unit, UI from `ui/`, snapshot timer, broker-scoped pip extra).
- LICENSE holder "Steve Shoecraft" — inferred, confirm.
- Still paper-only (`allow_live=false`, `aitrader/fuses.py`); real money = one flag, not blocked. See [[constitution-stops-and-tool-mechanics]].

### UI deploy `aitrader-ui-build-deploy`
- Source `/src/aitrader/ui` (React+TS+Vite), NOT `/src/trader-ui` (see `no-find-on-src-ui-location`). Served from `~/.local/share/aitrader/ui` (renamed in 1.0.0 from legacy `~/.local/share/trader/ui`): `aitrader-ui.service` → `~/.local/bin/aitrader-ui` → `~/.local/bin/trader_ui` (stdlib http.server SPA server, `INSTALL_DIR` now the aitrader dir).
- Ports come from settings.toml at runtime via a `/config.js` route (api_port default 7500, ui_port=api_port+1=7501 at the time). Port-only changes need no rebuild; asset/CSS changes do.
- Installer copies prebuilt `ui/dist` → serve dir and installs `ui/bin/trader_ui`. Manual rebuild: `cd /src/aitrader/ui && . ~/.nvm/nvm.sh && npm run build -- --outDir ~/.local/share/aitrader/ui --emptyOutDir`, then `systemctl --user restart aitrader-ui` (hard-refresh; assets content-hashed). Or `make ui` from repo root.
- Fixed in 1.0.0: main Makefile `ui` target builds from `UI_SRC := ui` (no longer the stale `/src/trader-ui` that would clobber with the wrong source); `ui/CLAUDE.md` rewritten for aitrader (was the stale trader-ui copy with :7000).
- Note: live clyde box still served old `~/.local/share/trader/ui` on 7099/7100 until redeployed with the 1.0.0 installer. Relates to [[aitrader-services]].

## 1.1.2 — pip force-reinstall leaves stale backups `install-tilde-leftover-pip-purge`

Symptom on a tester `./install`:
```
WARNING: Ignoring invalid distribution ~eventkit (...site-packages)   # repeated per pip call
ib-async 2.1.0 requires aeventkit<3.0.0,>=2.1.0, which is not installed.
ib-async 2.1.0 requires tzdata<2026.0,>=2025.2, but you have tzdata 2026.2 ...
```
`PIP_FLAGS="--user --break-system-packages --force-reinstall"` (install.sh:118) uninstalls/reinstalls every dep each run. pip renames a dist-info to a backup before deleting it, in two forms: `~name` and `~ame` (first char replaced). An interrupted delete or rename churn (the `eventkit`→`aeventkit` fork ib-async 2.x depends on) strands it; pip then spams `Ignoring invalid distribution ~xxx` and reports a FALSE "requires aeventkit, which is not installed" though `aeventkit-2.1.0.dist-info` is present and `import eventkit`/`import ib_async` work (`importlib.metadata` saw 2.1.0; only pip's scan was confused). Tester had `~eventkit-2.1.0.dist-info` and `~ventkit`; `grep eventkit` MISSES `~ventkit`.
Fix: install.sh purges `"$USER_SITE"/~*` (via `site.getusersitepackages()`) right before the pip install; always safe (stale copies). `pip check` dropped both lines instantly.
The `tzdata` line is cosmetic, NOT fixed: ib-async's over-tight upper pin; runs fine against 2026.2. aitrader keeps `tzdata` unpinned (fresh tz rules). Pin `tzdata>=2025.2,<2026.0` in pyproject only if a spotless `pip check` is required.

## 1.2.0 — port collision poisoned the journal `dashboard-default-ports-2499-2500`

Incident: on clyde, production aitrader (IBKR) and a leftover Alpaca tester both defaulted to `0.0.0.0:7500`. When prod's API restarted during an install, the tester grabbed the port, and `bin/aitrader-snapshot` (blindly trusts whatever answers `127.0.0.1:7500`) recorded the tester's Alpaca equity into the prod IBKR journal.
Change: defaults 7500/7501 → **2499 (api) / 2500 (ui)**. Why: 7500 is a round number in the contended 7000-9000 dev-tooling band ("round + default" maximizes collisions); 2499/2500 low, memorable, quiet; UI gets the memorable 2500 (what a human types), API 2499; both clear of privileged (<1024) and ephemeral (49152+) ranges and not on the Chrome/Firefox `ERR_UNSAFE_PORT` list (nearby 2049/NFS and 6000/X11 ARE blocked). `ui_port` became its own `config.py` DEFAULTS key (`2500`) with a real `Settings.ui_port` property, no longer `api_port + 1` (a stray service on `api_port+1` silently broke the UI).
Files: `aitrader/config.py`, `bin/aitrader-ui` (reads `s.ui_port`, no `+1`), `ui/src/api.ts` (dev fallback 2499), `install.sh` (API_PORT=2499/UI_PORT=2500; `ui_port` line only written when non-empty), `settings.toml.example`, `README.md`, `docs/ui.md`, `aitrader/api.py` docstrings, both systemd unit comments, `state.md`, `CHANGELOG.md`.
Migration: existing installs keep their explicit ports; only a fresh install without ports picks up 2499/2500. A better default lowers collision odds but does not prevent two same-defaulted stacks colliding; each must set distinct pairs. Still open: recorder/API should verify the `/status` account matches the configured execution account before recording (never trust a port you didn't bind); root issue is identity-trust, not bias (see [[no-biasing]] only loosely). Related: `aitrader-product-packaging-1.0`.

## 1.3.0 — dynamic allocation via Caddy portd `portd-dynamic-port-allocation`

`aitrader-api`/`aitrader-ui` ask local Caddy **portd** (`:2019`, `/portd/allocate`) for their port at startup, falling back to settings.toml defaults (2499/2500) if portd isn't running. SPA must work raw (`host:port`) and behind Caddy path-routing `https://host/aitrader/`.
- `aitrader/portd.py`: `allocate(name)`, `deregister(name)`, `resolve_port(name, default)`; admin API `http://127.0.0.1:2019/portd/*`; hard ~1s timeout, never raises; `allocate()` doubles as the probe → `allocate(name) or default`. portd absent = connect refused (~0.05s measured); verified live on clyde (allocate→5500 in 0.05s; unreachable→None in 0.05s→default).
- `aitrader/api.py:main()`: `port = portd.allocate("aitrader-api") or s.api_port`. `bin/aitrader-ui`: `ui_port = allocate("aitrader") or s.ui_port`; if `allocate("aitrader-api")` succeeds passes `--api-base /aitrader-api` to trader_ui, else `--api-port <default>`.
- Deregister on stop: `ExecStopPost=-/usr/bin/python3 -c "from aitrader import portd; portd.deregister('<name>')"` on both units (non-fatal, ~1s).
- Non-obvious: Caddy strips the `/aitrader` prefix before forwarding (backend gets unprefixed paths, no FastAPI root_path needed), but the BROWSER requests with the prefix, so absolute paths (`/assets/...`, `/config.js`) 404. Fixes: `ui/vite.config.ts` `base: './'` (safe ONLY because no client-side router); `ui/index.html` `<script src="config.js">` (relative); `ui/bin/trader_ui --api-base` injects `window.__API_BASE__`; `ui/src/api.ts` uses `window.__API_BASE__ ?? http://host:port` (so `fetch("/aitrader-api/status")` → Caddy → API). Requires UI rebuild (`make ui`).
- portd endpoints: `/portd/allocate` (assigns from Caddyfile `port_range`, registers `/<name>/` reverse proxy, idempotent by name), `/portd/deregister`, `/portd/services`, `/portd/register` (caller-supplied port). We use allocate, mirroring `/src/dispatcher`. Source `/src/caddy-portd` (Go; live on clyde, range starts ~5500).
- Files: `aitrader/portd.py` (new), `api.py`, `bin/aitrader-ui`, `ui/bin/trader_ui`, `ui/src/api.ts`, `ui/src/globals.d.ts`, `ui/index.html`, `ui/vite.config.ts`, both units. Deploy: `./install.sh` + `make ui` + restart aitrader-api/ui.

## 1.5.0 — portd names also collided `portd-instance-name`

1.3.0 names were hardcoded (UI `aitrader`, API `aitrader-api`). Two stacks on one host (an `alpaca` Unix user and an `ibkr` Unix user, one broker per settings.toml) registered under the same names; portd is keyed by name, so the second to start clobbered the first's reverse-proxy route (only one dashboard reachable).
Fix: new `settings.toml` `portd_name`. UI registers `<portd_name>` (path `/<portd_name>/`), API `<portd_name>-api` (`/<portd_name>-api/`), UI `--api-base` = `/<portd_name>-api`. Default (empty/absent): `config.py` `portd_name` property derives `f"{getpass.getuser()}-aitrader"` (`alpaca-aitrader`, `ibkr-aitrader`), collision-proof; a user literally named `aitrader` yields `aitrader-aitrader` (ugly, unique). Override e.g. `portd_name = "bingleboss"` → `/bingleboss/` + `/bingleboss-api/`.
Touched: `config.py` (DEFAULTS `portd_name=""`, property, `import getpass`), `api.py` (`PORTD_NAME = f"{s.portd_name}-api"`), `bin/aitrader-ui` (`ui_name=s.portd_name`, `api_name=f"{s.portd_name}-api"`), both units' `ExecStopPost` (derive from `settings().portd_name`). Deploy: `./install.sh` + `make ui` + restart aitrader-api/ui; each user sets or relies on the default.

## 1.6.0 (2026-06-20) — gateway merged back into one tree `gateway-merged-into-subdir`

`/src/aitrader-ibkr-gateway` moved wholesale into `/src/aitrader/gateway/` (README.md, install.sh, docs/, ibc/, systemd/ibgateway.service, .gitignore); old repo dir removed. Deciding reason: lockstep release model (aitrader only released after testing against a SPECIFIC gateway version, which must never update out from under it); IB Gateway (~320MB) + IBC are downloaded at install time, never shipped, so independent lifecycle was a liability. Git submodule considered and rejected (gateway need not stand alone). `./install.sh --broker ibkr` runs a "Set up IBKR gateway" step: `( cd "$SRC_DIR/gateway" && ./install.sh )`; `--no-gateway` opts out. Gateway installer is self-contained, idempotent, stops at its own credentials / paper-vs-live gate (human consent preserved). Alpaca/MYSE installs never touch `gateway/` (no X/font deps).
Docs updated: README.md, SETUP.md, docs/broker-mcp.md, gateway/README.md (`cd` paths → `/src/aitrader/gateway`). The gateway's two ccmemory notes folded into this repo's store (`install-sh-gateway-ibc-layout`, `aitrader-ibkr-extra-ib-async`). Left undone on purpose: Makefile still has 3 stale `aitrader-ibkr-gateway` comment/echo references (lines ~33, 66, 101); not edited per the standing rule, flagged to the user.

### Gateway installer `install-sh-gateway-ibc-layout`
`gateway/install.sh` changed (2026-06-20) from "checks you provided IB Gateway + IBC" to downloading both; idempotent (each step skips if present); flags `--no-deps`, `--no-app`.
- IB Gateway standalone installer installs **FLAT** into its `-dir` (launcher `ibgateway`, `jars/`, `.install4j/`, `data`, `ibgateway.vmoptions`, `uninstall`), not the classic `~/Jts/ibgateway/<build>/`.
- IBC requires **NESTED**: `scripts/ibcstart.sh` builds `gateway_program_path=${TWS_PATH}/ibgateway/${TWS_MAJOR_VRSN}` and needs `<that>/jars`. So install to a staging dir, read the build, rename staging → `~/Jts/ibgateway/<build>/`.
- Build number from `jars/jts4launch-<build>.jar` (`jts4launch-1045.jar` → `1045`, Gateway 10.45) = IBC's `TWS_MAJOR_VRSN`. install4j unattended flags: `-q -dir <path>` (no X needed).
- IBC's zip ships its own `config.ini`: `TradingMode=live`, `AcceptIncomingConnectionAction=manual`, empty `OverrideTwsApiPort` — all wrong (defaults to LIVE). install.sh deletes it on extract so the seed step installs `ibc/config.ini.example` (paper, 4002, accept); never clobbers a user-edited config.
- IBC `gatewaystart.sh` editable vars (~lines 21-28) sed-pinned: `TWS_MAJOR_VRSN`, `TWS_PATH`, `IBC_PATH`, `IBC_INI`, `LOG_PATH`.
- No `unzip` on the box: extract with `python3 -m zipfile -e`.
- Sources: `https://download2.interactivebrokers.com/installers/ibgateway/stable-standalone/ibgateway-stable-standalone-linux-x64.sh` (~320MB); IBC latest via GitHub API `repos/IbcAlpha/IBC/releases/latest`.
- Manual steps after: fill `IbLoginId`/`IbPassword`/`TradingMode` in `~/ibc/config.ini`, optionally `TrustedIPs=127.0.0.1` in `~/Jts/.../jts.ini`, then `systemctl --user enable --now ibgateway`.

### ib_async optional extra `aitrader-ibkr-extra-ib-async`
`pyproject.toml`: `[project.optional-dependencies] ibkr = ["ib_async>=2.0.0"]`. install.sh adds it only with `--broker ibkr` (`[ "$BROKER" = "ibkr" ] && EXTRAS="$EXTRAS,ibkr"`, then `pip install ${WHL}[${EXTRAS}]`). Footgun: installed with default broker (alpaca) then hand-editing `~/.config/aitrader/settings.toml` to `broker = "ibkr"` does NOT install it; the adapter fails mid-cycle with "IBKR adapter requires ib_async which isn't installed", blocking the whole cycle.
Env: runs from `/usr/bin/python3` with user site-packages; entry `~/.local/bin/aitrader` (shebang `#!/usr/bin/python3`); `pip install --user --break-system-packages` (Ubuntu 24.04 / PEP 668); package at `~/.local/lib/python3.12/site-packages/aitrader/` (installed wheel, not editable from /src).
Fix applied 2026-06-20: `python3 -m pip install --user --break-system-packages "ib_async>=2.0.0"` → ib_async 2.1.0 + aeventkit + nest_asyncio; side effect downgraded `tzdata` 2026.2 → 2025.3 (ib_async pins `tzdata<2026.0`), harmless. Verified `import ib_async`, `import aitrader.brokers.ibkr`, and a real handshake to 127.0.0.1:4002 returned paper account DU0000000 (server v178). Durable alternative: re-run `./install.sh --broker ibkr`.

## 1.7.2 / 1.7.4 — Node is build-time-only `install-node-bootstrap`

`ui/dist` is git-ignored (`ui/.gitignore`); UI needs node/npm (vite+tsc). Before 1.7.2 a node-less box silently got no dashboard (`install.sh` skipped it; `make ui` died sourcing `$HOME/.nvm/nvm.sh`).
- 1.7.2: `install.sh` `ensure_node()` (+ `fetch()` curl/wget helper, mirroring `gateway/install.sh`): if `npm` isn't on PATH, download a pinned official Node (`NODE_VERSION`, 22.21.1) for detected OS/arch (linux|darwin × x64|arm64) into `${XDG_CACHE_HOME:-~/.cache}/aitrader/node-v<ver>-<os>-<arch>/`, prepend its bin to PATH for the build only, reuse next time. Never needed at runtime. Falls back to prebuilt-`dist`/skip on no network or unsupported platform.
- 1.7.4 (with explicit user permission to edit the Makefile): `make ui` resolves npm in order system PATH → `$HOME/.nvm/nvm.sh` → install.sh cache `${XDG_CACHE_HOME:-~/.cache}/aitrader/node-v$(NODE_VERSION)-linux-x64/bin` → else error telling you to run `./install.sh` once. It builds, redeploys to `~/.local/share/aitrader/ui`, restarts `aitrader-ui` ONLY (never `aitrader.service`). Makefile has `NODE_VERSION := 22.21.1`; keep in sync with install.sh (bump both).
- Node-free UI redeploy also via `./install.sh --build-ui`; the stale-`dist` rebuild trigger (source newer than `ui/dist/index.html`) and `--build-ui` both route through `ensure_node`.

## Standing trap — source tree is not the installed package `api-service-deploy-path`

`aitrader-api.service` imports the INSTALLED wheel at `~/.local/lib/python3.12/site-packages/aitrader/`, not `/src/aitrader`. Editing `/src` and restarting does nothing. Deploy API/broker changes with `make build && make install`, then `systemctl --user restart aitrader-api`; Makefile `restart`/`full` only touch `aitrader.service`. `python3 -c "import aitrader"` from `/src/aitrader` resolves to `/src` via cwd and can report a different version than deployed; not trustworthy. Restarting the API is safe and independent of the agent: separate IBKR client id (80 vs agent's pooled 40-71), only blips the dashboard.

## Recurring failure modes

- Shared-host identity assumptions broke twice independently: port defaults (1.2.0, cross-contaminated the journal) then portd names (1.5.0); each fix addressed only its layer. The general fix (verify the account behind whatever answers the port) is still open.
- Source-vs-installed drift at process level (`api-service-deploy-path`) and interpreter level (`python3 -c` from `/src`): check what's actually running before trusting a local edit or import.
- Dependency bootstrapping holds the sharp edges: Node missing, pip force-reinstall stale `~` backups, optional extras not pulled on a config-only broker switch; each needed a dedicated fix, not a "reinstall everything" hammer.
