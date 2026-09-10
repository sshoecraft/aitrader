---
name: compiled-install-packaging-deploy
description: History of aitrader's 1.0.0-1.7.4 packaging/install/deploy: port+portd-name collisions, gateway repo merge, node/pip/ib_async bootstrap traps.
metadata:
  type: project
tags: [compiled, packaging, install, deploy, ports, gateway]
---

# Packaging, install, and deploy history

Chronological record of how aitrader went from a dev checkout to a
one-command-installable product, and the recurring failure modes that
surfaced along the way: source-vs-installed confusion, port/name collisions
on shared hosts, and dependency-bootstrap edge cases.

## 1.0.0 (2026-06-18) — one shippable product

`/src/aitrader` became the whole product: the Python package (3 MCP servers +
API + brokers + journal), `ui/`, `systemd/`, `bin/`, `prompts/`, `skills/`,
`install.sh`. `ui/` was de-vendored (stripped of its parallel
Makefile/systemd/docs/README/CLAUDE.md — it forked from a standalone
trader-ui project); the UI doc moved to top-level `docs/ui.md`.

`install.sh` defaults to **no prompts**: install + seed `settings.toml`
(broker=alpaca, ports 7500/7501 at the time) + a templated `secrets.toml`,
then tell the user to edit and `systemctl --user enable --now`. It does not
auto-enable when secrets are still templated. `--wizard` prompts and
auto-enables; `-y --broker X --...keys` is fully non-interactive and
auto-enables. Prompt-by-default was explicitly rejected by the owner.

Snapshot became a systemd timer (`aitrader-snapshot.{service,timer}`), not
cron. The IBKR gateway server was split into its own repo at this point
(revisited and reversed at 1.6.0, below). `[[aitrader-product-packaging-1.0]]`

Deploying UI changes: source is `/src/aitrader/ui` (React+TS+Vite, NOT
`/src/trader-ui`), served from `~/.local/share/aitrader/ui`
(`aitrader-ui.service` → `trader_ui`, a stdlib `http.server`). Ports come
from `settings.toml` at runtime via a `/config.js` route — port-only changes
need no rebuild, asset/CSS changes do. Initial build path hard-assumed nvm
(`. ~/.nvm/nvm.sh`), fixed later at 1.7.2 (below). `[[aitrader-ui-build-deploy]]`

## 1.1.2 — pip force-reinstall leaves stale backups

`install.sh`'s `PIP_FLAGS="--user --break-system-packages --force-reinstall"`
uninstalls and reinstalls every dependency on every run. pip renames a
dist-info to a backup before deleting it, in one of two forms: `~name` or
`~ame` (first char replaced) — `grep eventkit` misses the second form. An
interrupted delete strands the backup, and pip then spams
`Ignoring invalid distribution ~xxx` on every invocation and reports a
**false** "requires X, which is not installed" conflict even though
`importlib.metadata` sees the real dist-info fine — only pip's directory scan
is confused. Fix: `install.sh` now purges `"$USER_SITE"/~*` right before the
pip install; safe unconditionally since these are always stale copies. A
related `tzdata` upper-pin warning from `ib-async` is cosmetic and
deliberately left unfixed — aitrader keeps `tzdata` unpinned so the trader
gets fresh tz rules rather than being held back for a transitive cap.
`[[install-tilde-leftover-pip-purge]]`

## 1.2.0 — port collision poisoned the journal

Root incident: on the same host, production aitrader (IBKR) and a leftover
Alpaca tester instance both defaulted to `0.0.0.0:7500`. When prod's API
restarted during an install, the tester grabbed the port, and
`bin/aitrader-snapshot` — which blindly trusts whatever answers
`127.0.0.1:7500` — recorded the tester's Alpaca equity into the prod IBKR
journal. Fix: defaults moved 7500/7501 → **2499 (api) / 2500 (ui)**, chosen to
avoid the contended 7000-9000 dev-tooling band and the browser
`ERR_UNSAFE_PORT` block list (2049/NFS and 6000/X11 are blocked; 2499/2500
are not). `ui_port` became its own `config.py` DEFAULTS key with a real
`Settings.ui_port` property, no longer derived as `api_port + 1` (that
hidden coupling let a stray service on `api_port+1` silently break the UI).
A better default lowers collision odds but does not prevent it — two stacks
on one host must still set distinct pairs. Still open: the
snapshot-recorder/API should verify the `/status` account matches the
configured execution account before recording, rather than trusting
whatever answers the port. `[[dashboard-default-ports-2499-2500]]`

## 1.3.0 — dynamic allocation via Caddy portd

To make the collision structurally harder, `aitrader-api`/`aitrader-ui` now
ask the local Caddy **portd** plugin (`:2019`, `/portd/allocate`) for their
port at startup, falling back to the settings.toml default if portd isn't
running (~1s timeout, never raises, so absence never hangs startup). The SPA
must work both raw (`host:port`) and behind Caddy path-routing
(`https://host/aitrader/`) — the non-obvious part: Caddy strips the
`/aitrader` prefix before forwarding to the backend, but the **browser**
still requests with the prefix, so absolute asset paths 404 under the
prefix. Fixed via `vite.config.ts` `base: './'` (relative asset paths — safe
only because the dashboard has no client-side router) and a relative
`config.js` script tag. `ExecStopPost` deregisters on both systemd units so
a stopped service doesn't leave a stale route. `[[portd-dynamic-port-allocation]]`

## 1.5.0 — portd names also collided

The 1.3.0 registration names were still hardcoded (`aitrader` / `aitrader-api`),
so two stacks on one host (e.g. separate `alpaca` and `ibkr` Unix users, one
broker per settings.toml) both registered under the same portd name —
whichever started second clobbered the first's reverse-proxy route. Fix: new
`portd_name` setting; UI registers as `<portd_name>`, API as
`<portd_name>-api`. Default derives as `<unix-user>-aitrader`
(collision-proof since one user runs one stack), override via explicit
`portd_name` in settings.toml. `[[portd-instance-name]]`

## 1.6.0 (2026-06-20) — gateway server merged back into one tree

The standalone `aitrader-ibkr-gateway` repo (split out at 1.0.0) was merged
into `/src/aitrader/gateway/`. Deciding reason: the release model is
lockstep — aitrader is only tested against a specific gateway version, and
the gateway must never drift out from under it. A sibling repo with an
independent lifecycle fought that; a single tree pins them together by
construction. A submodule was considered (same lockstep argument, plus
letting the gateway stand alone) and rejected as unnecessary ceremony — the
gateway doesn't need to stand alone, since IB Gateway (~320MB) and IBC are
downloaded at install time and never shipped in the tree.
`./install.sh --broker ibkr` now descends into `gateway/install.sh`
(`--no-gateway` opts out); Alpaca installs never touch `gateway/` at all,
preserving dependency isolation (no X/font deps pulled in). Left deliberately
undone: 3 stale `aitrader-ibkr-gateway` references in Makefile comments —
not touched, per the standing rule against editing the Makefile without
explicit direction. `[[gateway-merged-into-subdir]]`

Same date — the gateway installer itself (`gateway/install.sh`) was changed
from "checks you provided IB Gateway + IBC" to downloading and installing
both, idempotently. Facts that took real digging: the IB Gateway standalone
installer installs **flat** into its target dir, but IBC's
`ibcstart.sh` requires the **nested** `~/Jts/ibgateway/<build>/` layout — so
install.sh installs to staging, reads the build number out of
`jars/jts4launch-<build>.jar`, then renames staging into place. IBC's release
zip ships its own `config.ini` defaulting to **live** trading mode — wrong
in every way for this project — so install.sh deletes it and seeds the
paper/4002/accept example config instead, never clobbering a user-edited
one. No `unzip` on the box, so the IBC zip is extracted via
`python3 -m zipfile -e`. `[[install-sh-gateway-ibc-layout]]`

Related footgun on the aitrader (client) side: `ib_async` is declared as an
**optional** `ibkr` extra, added only when `install.sh` runs with
`--broker ibkr`. Switching `broker = "ibkr"` later by hand-editing
settings.toml does **not** retroactively install it — the IBKR adapter then
fails at runtime with a missing-dependency error mid-cycle. Fix is either a
direct `pip install --user --break-system-packages "ib_async>=2.0.0"` or
re-running `install.sh --broker ibkr`. `[[aitrader-ibkr-extra-ib-async]]`

## 1.7.2 / 1.7.4 — Node is a build-time-only dependency the installer now satisfies

`ui/dist` is git-ignored, so the dashboard must be built with node/npm on
every fresh checkout; before 1.7.2 a node-less box silently got no dashboard
(`install.sh` skipped the build, `make ui` died sourcing `~/.nvm/nvm.sh`).
Fix: `ensure_node()` in `install.sh` auto-downloads a **pinned** official
Node build into `${XDG_CACHE_HOME:-~/.cache}/aitrader/node-v<ver>-<os>-<arch>/`
when `npm` isn't on PATH, prepends its bin to PATH for the build only. Node
is never needed at runtime — agent/MCP/API are pure Python. `make ui` (1.7.4)
now resolves npm in order: system PATH → `~/.nvm/nvm.sh` if present → the
install.sh node cache → error telling the user to run `install.sh` once.
`NODE_VERSION` must be kept in sync between `install.sh` and the `Makefile`.
`[[install-node-bootstrap]]`

## Standing operational trap — source tree is not the installed package

`aitrader-api.service` imports the **installed** wheel at
`~/.local/lib/python3.12/site-packages/aitrader/`, not `/src/aitrader`.
Editing files under `/src` and restarting the service does nothing; the
process still reports the old version. Deploying an API/broker code change
requires `make build && make install`, then an explicit
`systemctl --user restart aitrader-api` — the Makefile's `restart`/`full`
targets only touch `aitrader.service` (the trading agent), not the API. A
bare `python3 -c "import aitrader"` run from `/src/aitrader` resolves to the
`/src` tree via cwd-on-sys.path and can report a different version than
what's actually deployed — it is not a trustworthy check. Restarting the API
is safe and independent of the agent: it runs as a separate IBKR client id
(80, vs. the agent's pooled 40-71), so it only blips the dashboard.
`[[api-service-deploy-path]]`

## Recurring failure modes across this history

- **Shared-host identity assumptions break twice, independently**: raw port
  defaults collided (1.2.0, cross-contaminated the journal) and then portd
  registration *names* collided the same way (1.5.0) even after the port fix
  — each fix only addressed the layer it was applied at, not the underlying
  "no host-unique identity" gap. The 1.2.0 note explicitly flags the fully
  general fix (verify the account behind whatever answers the port) as still
  open.
- **Source-vs-installed drift** recurs at the process level
  (`api-service-deploy-path`) and at the interpreter level (`python3 -c`
  from `/src` resolving to the wrong tree) — always check what's actually
  running before trusting a local edit or a local import.
- **Dependency bootstrapping is where the sharp edges are**: Node (missing
  entirely), pip force-reinstall (stale `~`-backup dist-info), and optional
  extras (`ib_async` not retroactively pulled on a config-only broker
  switch) each needed a dedicated, non-obvious fix rather than a generic
  "reinstall everything" hammer.
