---
name: mcp-startup-race-no-such-tool-available
description: "No such tool available" for CORRECT tool names = MCP startup race, not naming. First call of every atrader session failed, identical name succeeded…
metadata:
  type: project
tags: [mcp, ccmemory, atrader, ccloop, tool-calls, startup-race, constitution]
---

## Symptom

Agent calls `mcp__ccmemory__memory_list` → `No such tool available:
mcp__ccmemory__memory_list`. Model then burns a large block of reasoning
inventing naming theories ("maybe the prefix is wrong? maybe it's bare
`memory_list`?") and permuting prefixes.

## Root cause — a RACE, not a naming problem

Verified 2026-07-24 from atrader's own transcripts
(`/home/atrader/.claude/projects/-home-atrader--local-share-aitrader-run/*.jsonl`).
The **first** call of every session failed and the **byte-identical name**
succeeded 17-37s later:

| session | FAIL | OK | gap |
|---|---|---|---|
| 4cab8217 | 16:13:08 | 16:13:25 | 17s |
| e1f43c44 | 21:42:10 | 21:42:47 | 37s |
| 4b8383da | 22:14:58 | 22:15:19 | 21s |

The name was right. The tool exists. The server had not registered yet.
`ccmemory mcp` handshakes in **0.17s** spawned directly as atrader, so the
server is not slow — the 17-37s is Claude Code's overall MCP registration
under ccloop, likely dominated by the broker MCP's IB Gateway connect.

## Why the existing mitigations did not cover it

- `alwaysLoad: true` (ccenv v0.6.0) IS already set on ccmemory + ccteam on both
  trader nodes — NOT a missing flag or stale install. Its gate caps at
  ~5s/server; these take 17-37s, the cap expires, the turn starts anyway.
- The constitution's **step 0 READY gate** (`broker_status`, retry until
  `connected: true`) is well-built and anticipates this exact window — but it
  never ran first. ccmemory's SessionStart hook injects its own competing
  "**REQUIRED first action of every session** — call `memory_list()` once"
  (`ccmemory/hooks.py:177`), which is more proximate than CLAUDE.md and wins.
  Measured call order: `memory_list` was call #1 in all 3 recent sessions;
  `broker_status` landed at #2, #4, #6.

## Why atrader and not itrader

Same Claude Code (2.1.219) on steve/atrader/itrader. Error counts: **atrader
200+, ongoing. itrader 2, ever.** A race the *fast* model loses — local vLLM
emits its first tool call within seconds; Opus's time-to-first-token pushes it
past the window. Model quality is not the variable, latency is.

## Second-order damage

Once a correct name is rejected, the model concludes the name is wrong and
permutes: `mcp__scheduler::now`, `mcp__broker__place_stop_order:`,
`mcp__broker__get_market_schedule` (real tool, wrong server — it is on
scheduler), `mcp__prospect__prospect_file` (server is `ccprospect`),
`mcp__broker__get_open_orders` (actual: `get_open_orders_for_symbol`), and bare
`memory_list` (which also fails, 18x — the model's claim that the bare name
"worked" was confabulated). **Its wrong guesses default to `mcp__broker__`.**

## RESOLUTION (2026-07-26) — `CCMEMORY_MCP_SETTLE_SECONDS`

**Still recurring on 2026-07-26** (live: `memory_list` missing on the first turn
again), so the 7/24 plan below was not sufficient on its own. The owner then
added an opt-in SessionStart stall to ccenv, and aitrader 1.56.1 seeds it:

```
<run dir>/.claude/settings.json  ->  env.CCMEMORY_MCP_SETTLE_SECONDS = "12"
```

Written by BOTH run-dir seeders (`install.sh` and the Makefile's `run-dir`
target) via `setdefault`, so an operator value is never overwritten and existing
installs self-heal on re-run.

**Why wall-clock is the only lever** (from `ccenv/ccmemory/hooks.py`): no hook
can *gate* on MCP status — SessionStart completes BEFORE the init event that
reports `mcp_servers`, and there is no post-MCP-connect hook phase
(anthropics/claude-code#26112). It buys a probability, not a guarantee.
Constraints: applies only to `startup`/`resume` sources (a fresh process);
`compact`/`clear` reuse a live process and never stall; keep the value well
under Claude Code's **60s hook timeout** — a timed-out hook is killed and takes
ccmemory's protocol injection with it.

Do NOT reach for a run-dir `SessionStart: sleep N` hook instead. Three
SessionStart hooks already exist at user scope on both nodes (project-awareness
`status`, `check_sync_status.sh`, `ccmemory hook session`) and the race happened
anyway, which is evidence a naive added hook may not gate the first turn.

### Earlier plan (2026-07-24, superseded above)

Fixed at the source: **ccmemory's startup is being reworked so the memory load
is required in ccloop's startup hook, before the model starts.** Not fixed by
constitution retry prose and not by a ccmemory hooks.py retry rule — both were
proposed and dropped in favor of this.

Consequently `prompts/constitution.md` step A had its trailing *"If a memory
tool errors, proceed anyway"* clause **removed** (39,326 → 39,285 chars).
Do not re-add a ccmemory availability check to the constitution — availability
is now guaranteed before the model's first turn.

Still in place deliberately (different servers, unaffected by the ccmemory
change): step 0's `broker_status` READY gate, and the `TOOL_ERROR`-and-continue
clauses for ccprospect (step 2A) and ccinsight (step 2C).

## Do NOT re-diagnose this as

- a missing/stale `alwaysLoad` flag (set — checked on both nodes)
- a stale ccenv install (v0.10.0; alwaysLoad landed v0.6.0)
- a slow ccmemory server (0.17s handshake)
- a Claude Code version difference (2.1.219 everywhere)
- weak-model naming confusion (the *first* failure is always a correct name)

## Constitution tool names — audited 2026-07-24, all correct

All 72 tool mentions across 36 distinct tools were AST-diffed against the live
registry (broker 35, scheduler 7, journal 13, ccmemory 6, ccprospect 7,
ccinsight 10). **Every name resolves — nothing misspelled, nothing dead.** They
are all *bare* (`memory_list`) rather than callable
(`mcp__ccmemory__memory_list`). Prefixing all 72 costs ~1,050 chars against
715 of headroom, so it does not fit today. If it is ever done, prefix only the
~30 non-broker mentions and state once that bare = `mcp__broker__` (~510
chars) — that matches the model's observed default guess.

## CLAUDE.md size limit is PER-FILE, not aggregate

Proven: trader nodes load `~/.claude/CLAUDE.md` (7,770 chars, **ccenv-managed**
— do not put project content there, `ccenv install.sh` overwrites it) PLUS the
run-dir `CLAUDE.md` (39,285) = ~47k total, while the 40k warning reported
"40.2k" = the run-dir file alone. Claude Code 2.1.219 also supports
`@`-imported CLAUDE.md files (first-class, labeled `@-imported`). Whether an
import gets its own 40k budget or counts toward its parent was NOT verified.

> **HISTORICAL — ccprospect and ccinsight were REMOVED from aitrader on 2026-07-25.**
> Step letters, tool names, and inbox/synthesis mechanics named above describe the
> constitution as it stood BEFORE that removal. See [[ccinsight-ccprospect-removed]].
