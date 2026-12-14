---
name: compiled-metered-api-billing-and-headless-claude
description: Headless claude -p and ask_* MCP calls bill metered API credits, not Max; tmux+TTY forces subscription; audit leak defects; Fable-5 adaptive-thinking…
metadata:
  type: project
tags: [compiled, billing, ccloop, audit, ask-fable, tmux, metered-api]
---

# Metered API billing: headless `claude -p`, `ask_*`, and where the leaks were

Central fact: Anthropic is moving headless `claude -p` / Agent-SDK usage OFF the subscription onto a **metered API credit pool**, separate from the Max subscription aitrader runs on. Every path that can reach a model must be classified against that line. Two defect classes follow from getting it wrong: wrong billing path, and resource leaks in the one place headless calls are deliberately kept.

## The rule and its one deliberate exception

`runtime-no-headless-p-tmux`: **never** add `-p`/`--print`/`--headless` to any `claude`/`ccloop` call. ccloop 0.5.0+ (`/src/ccenv/ccloop`) never selects headless implicitly; it needs BOTH `--headless --accept-api-cost`. Auto-detect = `sys.stdin.isatty() and sys.stdout.isatty()`: TTY -> interactive TUI; no TTY and no opt-in -> refuses (exit 2).

Service `systemd/aitrader.service` (user unit) runs ccloop inside tmux for a real PTY: `ExecStart=/usr/bin/tmux -L aitrader new-session -d -s main .../aitrader`, `Type=forking`, `ExecStop=tmux -L aitrader kill-server`. Attach: `tmux -L aitrader attach`. Two crash-loop gotchas, both load-bearing (ccloop v0.6.1):
1. PATH: systemd's user-manager PATH omits `~/.local/bin` (ccloop + claude live there). Without `Environment=PATH=/home/aitrader/.local/bin:...`, `execvp("ccloop")` fails ("ccloop not found on PATH"), exit 1, crash-loop; works from a terminal only because the login shell has it.
2. No TTY: never revert to bare `Type=simple ExecStart=.../aitrader` - ccloop 0.5.0 refuses (exit 2). The tmux PTY is required, not cosmetic.

aitrader / aitrader-api / aitrader-ui are all `enable`d user services (lingering on) so the stack auto-recovers after reboot/power-loss. Any always-on path needs a PTY (tmux, or `script -qfec`) AND `~/.local/bin` on PATH. Open ccloop gap: interactive `_confirm_relaunch()` Y/n prompt blocks on an abnormal (non-relay) exit inside detached tmux; wants auto-relaunch-when-unattended. Relates to [[runtime-ccloop]], [[model-choice]].

`audit-works-metered-billing-and-leaks` is the deliberate exception: `aitrader/audit.py` invokes `claude -p --output-format stream-json` directly, so ccloop's `--accept-api-cost` refusal never applies. It is a one-shot batch job that must terminate and leave a file; the interactive TUI cannot be driven to do that. Mitigation: it prints its cost on every run instead of leaving it to a bill; `audit_claude_bin` can point at a local-model shim (clyde) for zero API cost, at the price of loading GPUs the trading node may use.

`ask-api-fable-adaptive-thinking` is the third path: `ask_fable`/`ask_gpt`/`ask_gemini` MCP servers (`ask-smcp-server`, `~/.claude.json`) wrap vendor REST APIs for the `constitution-edit-protocol`'s mandatory review on every constitution and card edit:

| server | ASK_TYPE | model |
|---|---|---|
| `ask_fable` | anthropic | `claude-fable-5` |
| `ask_gpt` | openai | `gpt-5.6-sol` |
| `ask_gemini` | gemini | `gemini-pro-latest` |

Each call costs real money: never fire speculatively, never iterate by trial and error on a large prompt. For a large review the MCP tool is the wrong vehicle (prompt is one string parameter, every source doc retyped: expensive, transcription-fidelity risk); call the REST API from a script reading files off disk so documents go byte-exact. The 2026-07-23 constitution condensation did this (207k-char corpus).

## Audit run (2026-09-04, first real end-to-end run)

`bin/aitrader-audit` had only been unit-tested with no model call. Real run produced a valid 25,598-byte audit JSON: `window`, `audit_scope_caveat`, `reconciliation`, `obligations`, `claims_vs_settlements`, `engineering_integrity`, `activity`, 14 findings, `changed_since_last_audit`, 7 `could_not_determine`, and a 5,902-char narrative. Quality bar held: on a host with empty databases it filed "empty database" as `could_not_determine`, not a flat week. Its caveat: "All zero counts below describe the emptiness of the record available to this auditor. They are NOT a measurement of what the trading system did during the window, and must not be read as one." Broker fills, obligation pass rates and "does a populated instance exist elsewhere" went to could-not-determine with exact source lines cited; the rewritten prompt's "an audit that finds nothing is a real result; a manufactured finding is worse than silence" held.

Three defects specific to a `claude -p` subprocess as a long-lived batch job:
1. Staged system prompt leaked on every early return: `os.unlink` ran after `run_auditor` returned, so `--dry-run` (returns before) leaked a file every run, as did any early-killed run. Ten piled up in one evening; the audit found them itself (it reads its own output directory) and filed a finding against the tool that wrote them. Fixed: `finally`.
2. Bare SIGTERM skips `finally` (outer `timeout` and systemd `TimeoutStopSec` send it). Fixed: SIGTERM handler raises `SystemExit`. Verified 0 leaks on dry-run, SIGTERM, `--from-file`.
3. Unflushed stdout under piping: Python fully buffers piped stdout, so a succeeded run that wrote its JSON printed nothing and read as total failure. Fixed: `flush=True`.

Open, not fixed: the `claude -p` child keeps running for minutes after writing its output file, so `proc.wait()` doesn't return promptly and an outer timeout can reap the wrapper before its success print. `audit_timeout_seconds` defaults to 3600, so weekly runs idle long after real work; latent false-failure source.

Operational: `--from-file` re-renders the narrative with no model call, exit 0, instantly (the original's best idea, survived the port intact). On a host without the broker/journal MCP servers registered (build user `steve`), the auditor falls back to Bash reconnaissance and reports the broker unreachable; those servers are user-scope for trader accounts only, so a meaningful audit must run AS the trader user.

## Fable-5 adaptive-thinking trap (cost bug)

`claude-fable-5` rejects classic extended thinking:
```
"thinking": {"type": "enabled", "budget_tokens": N}
  -> 400: "thinking.type.enabled" is not supported for this model.
          Use "thinking.type.adaptive" and "output_config.effort".
```
Correct: `"thinking": {"type": "adaptive"}, "output_config": {"effort": "medium"}`. `effort` accepts `low|medium|high|xhigh|max` (all verified); `max_tokens` up to at least 64000 accepted.

Trap: thinking tokens bill as OUTPUT and draw from the SAME `max_tokens` as the answer. A ~78k-token input with `max_tokens: 32000` spent the whole budget thinking and returned zero text (`stop_reason: max_tokens`, `output_tokens_details.thinking_tokens: 32000`); a naive SSE parser collecting only `text_delta` sees a successful empty response and exits 0. Rules: set `max_tokens` high (64000; billed on tokens generated, not ceiling); cap spend with `effort`, not `max_tokens`; treat empty response as an ERROR and always capture `stop_reason`/`usage`, warn loudly on `stop_reason == "max_tokens"`; handle stream `error` events and don't silently skip unrecognized event types; smoke-test new request shapes with a 2-token `hi` prompt (a 400 costs nothing, a wrong-shaped 78k call costs real money). Reference: 78,796 input tokens at `effort: medium` -> 38,519 output (18,718 thinking + ~19,800 text), `stop_reason: end_turn`. Repeat reviews: `"cache_control": {"type": "ephemeral"}` on the prompt block (content must be a list of blocks, not a bare string); confirm via `cache_read_input_tokens` vs `cache_creation_input_tokens` in `message_delta` usage.

## Takeaway
Treat every direct-to-model path (`claude -p` in audit.py, ask_* wrappers, future batch tooling) as metered-cost surface: print cost per run, no speculative calls, cheap smoke tests for shape changes, and keep the always-on trading loop on the TTY-forced subscription path via tmux.
