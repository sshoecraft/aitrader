---
name: compiled-aitrader-infra-and-data-integrity-notes
description: aitrader deployment topology (clyde, per-node model, systemd stack), API deploy path, boot-enable trap, MCP SDK 2 pin, MCP startup race.
metadata:
  type: project
tags: [compiled, deployment, mcp, systemd, aitrader]
---

Assorted-tail group (originally `kind: assorted`), split by subtopic. This part: deployment/runtime ops and MCP reliability. Siblings: [[compiled-aitrader-memory-journal-integrity]], [[compiled-aitrader-market-data-feeds]], [[compiled-aitrader-research-corpus-index]].

## Deployment topology (clyde) — `aitrader-deployment-topology`

Migrated from the retired state.md (retired 2026-07-09 in 1.34.0; changelog role -> CHANGELOG.md, living-status role -> here). Everything runs from `~/.local` on **clyde** (gateway + brain co-located). `/src` is NFS, build-time only.

### Model is set PER-INSTANCE by each user's `~/.config/environment.d/ccloop.conf`
**OWNER RULE (2026-07-11, after a stale "switch atrader to opus for the weekend" plan contaminated advice): per-node model assignment is FIXED — atrader IS the gemma node, itrader IS the opus node. Never propose swapping a node's model; fix behavior on a node within its own model. Any memory claiming a cross-swap plan is wrong — delete it.**
- **atrader -> local vLLM.** ccloop.conf sets `CCLOOP_CLAUDE_BIN=/usr/local/bin/clyde` (+ `CCLOOP_EFFORT=max`). `clyde` = repo `extras/local_claude` (owner-copied to /usr/local/bin/clyde; see extras/local_claude.md): GETs `/v1/models` from the local vLLM (HOST in the shim, localhost:8000 as of 7/11), takes `models[0]`, execs `claude` with `ANTHROPIC_BASE_URL=<host>`, `ANTHROPIC_AUTH_TOKEN=local`, the served id PINNED into the opus slot — `ANTHROPIC_DEFAULT_OPUS_MODEL=<served>` + `..._SUPPORTED_CAPABILITIES=effort,...,thinking,adaptive_thinking,interleaved_thinking` + `--model opus` (a bare `ANTHROPIC_MODEL` gives CC no capability data -> the whole turn renders as a collapsed post-hoc digest; NEVER strip interleaved_thinking from the string) — plus `CLAUDE_CODE_SUBAGENT_MODEL=<same>` and `CLAUDE_CODE_MAX_CONTEXT_TOKENS` from the server's `max_model_len` (needs `DISABLE_COMPACT=1`). TUI: a ccloop cycle is ONE interleaved turn -> collapsed "(ctrl+o to expand)" digest in the tmux attach; ctrl+o toggles live (the `"verbose": true` default-expanded seed was tried 1.41.3 and REVERTED 1.42.4 — owner judged it worse; grouping is stream-shape, text blocks segment it). atrader's run-dir `.claude/` was removed by the owner 7/11 — harmless THERE because clyde forces `--model opus` + the env pin; itrader has NO clyde and its run-dir `settings.json {"model":"opus"}` IS its model selection — never delete it on itrader. Served model: `curl http://192.168.1.166:8000/v1/models`.
- **itrader -> opus (Claude subscription).** NO `CCLOOP_CLAUDE_BIN` (just `CCLOOP_EFFORT=max` + commented `#CCLOOP_MODEL=opus`), so ccloop runs plain `claude`, honoring run-dir `.claude/settings.json {"model":"opus"}`.
- **trader / warden:** no ccloop.conf and no aitrader run-dir `.claude/settings.json` — legacy/other, not aitrader-agent instances; don't assume they run the constitution.
- CLAUDE.md §3's "single model, opus/Fable" is TRUE for itrader; atrader is the deliberate local-model variant — effectively a live opus-vs-vLLM A/B on the same constitution; the churn that drove 1.34.0 (`constitution-stripped-to-mechanics`) is on the vLLM side. Forced-artifact memories (`constitution-steps-not-prose`, `constitution-enforce-via-step-not-column`) still bind atrader.

### Install / config
- `make build && make install` -> pkg in `~/.local/lib`, MCP scripts + `aitrader` wrapper in `~/.local/bin`, prompts + run-dir in `~/.local/share/aitrader`. No venv; nothing runs from /src.
- Config `~/.config/aitrader/settings.toml` (+ `secrets.toml`). No env vars for app config (env.d carries ONLY the clyde/ccloop knobs).
- Run dir `~/.local/share/aitrader/run/` = `CLAUDE.md` (constitution, deployed via `make const`) + `.claude/settings.json`. The 3 MCP servers are registered user-scope in `~/.claude.json`, NOT a run-dir `.mcp.json`.

### Billing-safe runtime
ccloop NEVER uses headless `claude -p` (metered) — the service runs ccloop **inside tmux** (socket `-L aitrader`) to supply a PTY -> interactive TUI -> subscription. Attach: `tmux -L aitrader attach`. Stop: `systemctl --user stop aitrader`. See `runtime-no-headless-p-tmux`. An instance on local vLLM via clyde (atrader) isn't on the subscription at all; the tmux/PTY path still applies.

### Service stack (all `--user`, enabled, lingering on)
`ibgateway` (broker=ibkr only, bundled `gateway/` subdir) -> `ibgateway-ready` (oneshot readiness gate `bin/aitrader-gateway-wait`; blocks until the gateway API accepts a login — exists because `After=ibgateway` only waits for the PROCESS not its ~10-90s login; connecting early caused an `Error 326` reconnect storm that wedged the dashboard after a reboot) -> `aitrader` (agent, in tmux), `aitrader-api` (dashboard, default :2499, client id 80/90/100), `aitrader-ui` (default :2500), `aitrader-snapshot.timer` (equity recorder), `aitrader-report@{daily,weekly,monthly,yearly}.timer` (added 1.33.0). `aitrader.service` needs `Environment=PATH=~/.local/bin:...` or `execvp("ccloop")` fails -> crash-loop.

### Instances
Multiple stacks on clyde: home dirs `atrader`, `itrader`, `trader`, `warden` — per-instance ports/settings.toml; `report_name` defaults to the unix user. `atrader` has passwordless sudo on clyde (gateway upkeep). IB Gateway (paper) co-located as `ibgateway.service` (IBC 3.23.0 + GW 1044, headless Xvfb, localhost API 4002). `infra` (QNAP VM) decommissioned.

## API service deploy path — `api-service-deploy-path`
`aitrader-api.service` (FastAPI :7099) and `aitrader-ui.service` (:7100) are `systemctl --user` units (ports as recorded in that note; topology note above says :2499/:2500 defaults — per-instance config). API ExecStart is `~/.local/bin/aitrader-api`, importing the **installed** package at `~/.local/lib/python3.12/site-packages/aitrader/`, NOT `/src/aitrader`. Editing /src and restarting does nothing; the process still reports the old `__version__`.
- Deploy: `make build && make install` (wheel, force-reinstall to `~/.local`), then `systemctl --user restart aitrader-api`. Makefile `restart`/`full` targets only touch `aitrader.service` (agent), not the API.
- Restarting `aitrader-api` is safe and independent of the agent: separate IBKR client (id 80; agent uses base 40, pools 40-71); only blips the dashboard.
- A bare `python3 -c "import aitrader"` from `/src/aitrader` resolves to the /src tree (cwd on sys.path) and can show a different version than the running service — don't trust it for what's deployed. Same for MCP servers: they run the INSTALLED package.

## Boot-enable trap — `itrader-aitrader-service-was-disabled-not-enabled-at-boot`
clyde rebooted 2026-09-06 13:37; itrader's agent stayed down until the owner started it by hand 2026-09-08 10:04. Cause: `aitrader.service` was `disabled` (no symlink in `~/.config/systemd/user/default.target.wants/`, dir mtime Aug 22 20:37 — the deliberate Aug 22 stop used `disable`, the Sep 4 resume used `start`, not `enable --now`). Linger on; all 10 timers + api/ui/ibgateway enabled — only the agent unit lacked a boot hook. Fix (owner-directed): `systemctl --user enable aitrader.service ibgateway-ready.service` as itrader. `ibgateway-ready` had also been disabled; pulled in by `Wants=` from aitrader/aitrader-api so it still ran, but its [Install] intends WantedBy=default.target and install.sh's ENABLE list omits it — enabling it is harmless and matches intent. Installed units in ~itrader matched repo `systemd/` byte-for-byte. Lesson: after a deliberate `disable --now`, resume with `enable --now`; check `systemctl --user is-enabled aitrader`, never `is-active` alone.

## MCP SDK 2.0.0 removed FastMCP — pin `mcp<2` (1.57.3) — `mcp-sdk-2-removed-fastmcp-pin-below-2`
Symptom (atrader, 2026-08-07, after routine `./install.sh`): broker/scheduler/journal each `✘ Failed to connect — -32000: MCP error -32000: Connection closed`. `clyde mcp list` / `claude mcp list` say nothing more. Debug move for any MCP that won't connect — run the binary by hand:
```
sudo -u atrader /home/atrader/.local/bin/aitrader-broker-mcp < /dev/null
  from mcp.server.fastmcp import FastMCP
  ModuleNotFoundError: No module named 'mcp.server.fastmcp'
```
Cause: MCP SDK **2.0.0** removed `mcp.server.fastmcp` (`FastMCP` became `mcp.server.mcpserver.MCPServer`, no compat alias). Dep was `mcp>=1.2.0` (no upper bound) and `install.sh` uses `--user --break-system-packages --force-reinstall`, so the first install after 2.0.0 pulled it. All three servers are FastMCP -> all die at import. 2.0 layout: `mcp/server/` gains `mcpserver/`, `apps.py`, `caching.py`, `connection.py`, `_otel.py`. Worst-shaped failure: the agent still LAUNCHES with NO broker, scheduler, or journal.
Fix 1.57.3: `pyproject.toml` -> `mcp>=1.2.0,<2`; `aitrader/mcp/__init__.py` checks `importlib.util.find_spec("mcp.server.fastmcp")` at import and raises an ImportError naming installed version and fix (one place, all three servers). Lifting the cap = porting all three servers to 2.0 API. Recovery on a node carrying 2.0.0: re-run `./install.sh` (pin downgrades under `--force-reinstall`) or `pip install --user --break-system-packages 'mcp<2'`. Drift: atrader got 2.0.0; itrader was on 1.28.1, unaffected until next install; check `ls -d ~/.local/lib/python3.12/site-packages/mcp-*.dist-info`. Lesson: unpinned major on a dep the whole tool surface is built on = silent outage at next install. Same class as `aitrader-ibkr-extra-ib-async`.

## MCP startup race: "No such tool available" for correct names — `mcp-startup-race-no-such-tool-available`
Symptom: agent calls `mcp__ccmemory__memory_list` -> `No such tool available: mcp__ccmemory__memory_list`, then burns reasoning on naming theories.
Root cause: a RACE. Verified 2026-07-24 from atrader transcripts (`/home/atrader/.claude/projects/-home-atrader--local-share-aitrader-run/*.jsonl`): first call of every session failed, byte-identical name succeeded later:

| session | FAIL | OK | gap |
|---|---|---|---|
| 4cab8217 | 16:13:08 | 16:13:25 | 17s |
| e1f43c44 | 21:42:10 | 21:42:47 | 37s |
| 4b8383da | 22:14:58 | 22:15:19 | 21s |

`ccmemory mcp` handshakes in 0.17s spawned directly as atrader, so the 17-37s is Claude Code's overall MCP registration under ccloop, likely dominated by the broker MCP's IB Gateway connect.
Why existing mitigations missed it: `alwaysLoad: true` (ccenv v0.6.0) IS set on ccmemory + ccteam on both nodes, but its gate caps at ~5s/server. The constitution's step 0 READY gate (`broker_status`, retry until `connected: true`) never ran first: ccmemory's SessionStart hook injects "**REQUIRED first action of every session** — call `memory_list()` once" (`ccmemory/hooks.py:177`), more proximate than CLAUDE.md. Call order measured: `memory_list` #1 in 3 recent sessions; `broker_status` at #2, #4, #6.
Why atrader not itrader: same Claude Code 2.1.219 on steve/atrader/itrader; errors atrader 200+ ongoing, itrader 2 ever. Fast local vLLM emits its first tool call within seconds; Opus time-to-first-token clears the window. Latency, not model quality.
Second-order damage: model concludes the name is wrong and permutes: `mcp__scheduler::now`, `mcp__broker__place_stop_order:`, `mcp__broker__get_market_schedule` (real tool, wrong server — on scheduler), `mcp__prospect__prospect_file` (server is `ccprospect`), `mcp__broker__get_open_orders` (actual: `get_open_orders_for_symbol`), bare `memory_list` (fails, 18x; the model's claim that it "worked" was confabulated). Wrong guesses default to `mcp__broker__`.
RESOLUTION 2026-07-26: still recurring that day, so the 7/24 plan was insufficient. Owner added an opt-in SessionStart stall to ccenv; aitrader 1.56.1 seeds `<run dir>/.claude/settings.json -> env.CCMEMORY_MCP_SETTLE_SECONDS = "12"`, written by BOTH run-dir seeders (`install.sh` and Makefile `run-dir` target) via `setdefault` (operator value never overwritten; installs self-heal on re-run). Wall-clock is the only lever (`ccenv/ccmemory/hooks.py`): no hook can gate on MCP status — SessionStart completes BEFORE the init event reporting `mcp_servers`, no post-MCP-connect hook phase (anthropics/claude-code#26112). Buys probability, not guarantee. Applies only to `startup`/`resume` sources; `compact`/`clear` never stall; keep well under Claude Code's 60s hook timeout (timed-out hook is killed and takes ccmemory's protocol injection with it). Do NOT add a run-dir `SessionStart: sleep N` hook: three SessionStart hooks already exist at user scope on both nodes (project-awareness `status`, `check_sync_status.sh`, `ccmemory hook session`) and the race happened anyway.
Earlier plan (7/24, superseded): ccmemory startup reworked so memory load is required in ccloop's startup hook before the model starts; not constitution retry prose, not a hooks.py retry rule (both dropped). So `prompts/constitution.md` step A had its trailing "If a memory tool errors, proceed anyway" REMOVED (39,326 -> 39,285 chars); do not re-add a ccmemory availability check. Still deliberately in place: step 0 `broker_status` READY gate, and `TOOL_ERROR`-and-continue clauses for ccprospect (step 2A) and ccinsight (step 2C).
Do NOT re-diagnose as: missing/stale `alwaysLoad` (set, checked both nodes); stale ccenv (v0.10.0; alwaysLoad landed v0.6.0); slow ccmemory (0.17s); CC version skew (2.1.219 everywhere); weak-model naming confusion (first failure is always a correct name).
Constitution tool names audited 2026-07-24: all 72 mentions across 36 distinct tools AST-diffed against the live registry (broker 35, scheduler 7, journal 13, ccmemory 6, ccprospect 7, ccinsight 10); every name resolves. All bare (`memory_list`) not callable form. Prefixing all 72 costs ~1,050 chars against 715 headroom (doesn't fit); if done, prefix only ~30 non-broker mentions and state once that bare = `mcp__broker__` (~510 chars).
CLAUDE.md size limit is PER-FILE, not aggregate: trader nodes load `~/.claude/CLAUDE.md` (7,770 chars, ccenv-managed — do not put project content there, install.sh overwrites it) PLUS run-dir `CLAUDE.md` (39,285) = ~47k, while the 40k warning said "40.2k" = run-dir file alone. CC 2.1.219 supports `@`-imported CLAUDE.md files; whether an import gets its own 40k budget was NOT verified.
HISTORICAL: ccprospect and ccinsight were REMOVED from aitrader on 2026-07-25; step letters/tool names above describe the constitution before that. See `ccinsight-ccprospect-removed`.
