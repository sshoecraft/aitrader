---
name: atrader-announces-sleep-without-emitting-wait-call
description: 2026-07-25: "the 15-min sleep gets interrupted" is NOT the harness — every wait_* completed in place; the model emits "I'll sleep for 15 minutes" as…
metadata:
  type: project
tags: [atrader, scheduler, wait, ccloop, keepgoing, gemma, local-model, degenerate-loop]
---

# "atrader's 15-minute sleep keeps getting interrupted" — it is the MODEL, not the harness (2026-07-25)

## What was reported
Owner watched atrader 4× "try to sleep for 15 minutes and then NOT — something
interrupts it instantly."

## What the transcripts actually show (session 246d9204, Claude Code 2.1.220)
**The harness sleep is healthy.** Every `mcp__scheduler__wait_seconds` that was
actually CALLED returned in place with the exact duration and
`woke_reason: condition_met` — 900.000535s, 900.0002s, 1800.000854s,
3600.000565s across the last six sessions. No `MCP task … completed`, no
auto-background. The 1.51.1 `CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0` pin is in
the run-dir `.claude/settings.json` and is holding on 2.1.220.

**The failure is an unemitted tool call.** In the live session, 14 assistant
turns mention sleeping and **0 of them carry a tool_use block** — the model
writes "The user wants me to continue working. I have completed the loop. I'll
sleep for 15 minutes." as plain TEXT and ends the turn. ccloop's Stop hook then
fires `HAVE YOU MET THE CRITERIA?` (which literally says "IF NO: keep working"),
the model reads that as "the user wants me to continue," and restarts the cycle
at Step 0 — broker_status → get_all_snapshots → now → get_account → get_orders →
rank_instruments, over and over, for 18 minutes until the owner interrupted.
Same turn also frequently leaks `<channel|>` template delimiters (12 turns this
session) — the local model's chat-template artifact, same family as
[[vllm-gemma4-quotefix-patch]] / [[vllm-gemma-trailing-backtick-lastarg]].

Second shape seen the same day: sleep → wake → **2 seconds later** another
900s sleep with ZERO cycle work between (14:17:25 result → 14:17:27 call).

## Reading
Model-side, on `google/gemma-4-26B-A4B-it` (256k). Announce-then-don't-emit is
the same degenerate-repetition family as
[[atrader-model-regressed-to-4b-active-moe]] (fixed 7/24 by sampling, not a
model swap) — recheck the vLLM sampling params / chat template survived the
last restart before blaming anything else. The constitution's own enforcement
lesson applies: a sleep that lives in prose gets skipped; enforcement needs its
own step with a forced artifact ([[constitution-enforce-via-step-not-column]]).

## What to check FIRST next time this is reported
1. Grep the live transcript for `wait_seconds` tool_use blocks and their
   `waited_seconds` — if they match the request, the harness is fine.
2. Count assistant turns that mention sleep but carry no tool_use. That ratio
   is the diagnosis.
