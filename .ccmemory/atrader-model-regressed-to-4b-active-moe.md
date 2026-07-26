---
name: atrader-model-regressed-to-4b-active-moe
description: RESOLVED 2026-07-24 by SAMPLING, not a model swap: gemma-4-26B-A4B-it wedged in degenerate loops on Google's card defaults (temp 1.0, NO repetition_p…
metadata:
  type: project
tags: [atrader, vllm, local-model, sampling, repetition-penalty, degenerate-loop, gemma4, moe]
---

## CHECK SAMPLING BEFORE BLAMING THE CONSTITUTION OR THE MODEL

On 2026-07-24 atrader wedged in two spectacular ways that both *looked* like
prompt bugs. Roughly two hours went into constitution analysis first. The actual
cause was **sampling parameters**, fixed in one relaunch flag.

## The two failure shapes

**1. Non-convergent planning.** Flipped "one turn" vs "two turns" six times,
growing the plan each pass, never emitting a call. Rationalized in persona voice
("I'm an engineer. I can handle a burst of 3 calls.").

**2. Verbatim repetition loop.** Period-2 cycle, indefinitely, never emitting the
call it kept announcing:
```
Let's go.
Actually, I'll call mcp__broker__get_orders() and mcp__broker__get_positions().
```
Tool names were CORRECT here — generation-level degeneration, not naming.

## Root cause: Google's card defaults have NO repetition damping

`generation_config.json` for `google/gemma-4-26B-A4B-it` ships:
```json
{ "temperature": 1.0, "top_k": 64, "top_p": 0.95 }   // no repetition_penalty
```
That is Google's published recommendation (matches Ollama/HF/Replicate) and it
is fine for chat. For a long agentic tool-calling loop it is high-entropy with
**nothing at all damping repetition** — `repetition_penalty` defaults to 1.0.

## THE FIX (verified live)

```
--override-generation-config '{"temperature":0.35,"top_p":0.9,"top_k":64,"repetition_penalty":1.05}'
```

**Only this changed.** Model stayed `google/gemma-4-26B-A4B-it` (4B active) —
no revert to the 31B dense build. Chat template still absent. Result, session
`2b947094` (00:12:45–00:21:59 UTC, ~9 min): the **entire constitution loop
executed end to end**, 38 tool calls, all correctly server-prefixed:

```
memory_list ×3 -> journal_read -> get_market_schedule -> broker_status(READY)
-> get_all_snapshots -> get_account/positions/orders -> get_fill_activities
-> get_available_types -> prospect_inbox(2A) -> searxng ×4 -> insight_survey(2C)
-> rank_instruments ×3 -> get_bars/get_bars_csv -> Bash/Write/Bash
-> journal_write ×2 -> wait_seconds
```

Longest generated text block 9.5 KB, no runaway. Notably it called
`mcp__scheduler__get_market_schedule` — the exact call it previously got wrong
as `mcp__broker__get_market_schedule`.

**Caveat: n=1.** One clean cycle, not a proof. Re-check across a full day.

## What this corrects

- The 4B-active MoE architecture was NOT the cause. `local-model-gemma31b-dense-validated`
  remains true about Qwen3.6-A3B's *judgment* failures (clinging to losers, refusing
  margin) — a different axis from decode-level degeneration. Do not conflate them.
- A HuggingFace report that the loop "repros across temperatures" is about
  **gemma-4-12B-it**, NOT 26B-A4B — and that same report says 26B-A4B ran clean in
  their harness. Do not cite it as evidence sampling won't help this model.

## How to set it (vLLM specifics, verified in 0.22.1rc1)

- `--override-generation-config` merges ON TOP of `generation_config.json`.
- vLLM's `get_diff_sampling_param` whitelists ONLY:
  `repetition_penalty, temperature, top_k, top_p, min_p, max_new_tokens`.
- `repetition_detection` (`RepetitionDetectionParams`, the scheduler-level
  FINISHED_REPETITION stop) EXISTS in SamplingParams but is **NOT** in that
  whitelist — it cannot be a server default, and Claude Code will not send it
  per-request. Out of reach in this setup.
- **Claude Code exposes no temperature knob** (internal `temperatureOverride ?? 1`,
  no CLI flag / settings key / env var). All sampling control is server-side.
- The startup WARNING "Default vLLM sampling parameters have been overridden by
  the model's generation_config.json: {...}" is CONFIRMATION the flag took, not
  an error — the values it prints are yours.

## Still open

- **ccmemory first-call race persists** (1 failure, self-recovered 19s later).
  Unrelated to sampling — see `mcp-startup-race-no-such-tool-available`.
- ~~**`--chat-template /home/steve/models/tool_chat_template_gemma4.jinja` is still
  absent.**~~ **CLOSED 2026-07-25 — do NOT pass it.** The template EMBEDDED in the
  26B build is NEWER than that on-disk jinja (owner). The "mandatory" line in
  `local-model-gemma31b-dense-validated` is stale for this build. `<channel|>`
  leaking into assistant text is therefore NOT a missing-template symptom — see
  [[step7-wake-never-named-wait-tool]] for what the real cause turned out to be.

## Operational gotcha: leaked vLLM workers pin the GPUs

When `vllm serve` dies, its `VLLM::Worker_TP*` children can be reparented to
init (`ppid=1`) and keep holding ~18.75 GiB per card. The next start then fails
with `ValueError: Free memory on device cuda:N ... less than desired GPU memory
utilization`, which points at memory settings instead of the real cause. Fix:
`pkill -f 'VLLM::Worker_TP'` before relaunching. Same class of orphan bug ccenv
fixed in ccloop with `PR_SET_PDEATHSIG`. Also note `--gpu-memory-utilization
0.97` leaves only ~0.7 GiB slack on a 23.56 GiB card — brittle.

> **HISTORICAL — ccprospect and ccinsight were REMOVED from aitrader on 2026-07-25.**
> Step letters, tool names, and inbox/synthesis mechanics named above describe the
> constitution as it stood BEFORE that removal. See [[ccinsight-ccprospect-removed]].
