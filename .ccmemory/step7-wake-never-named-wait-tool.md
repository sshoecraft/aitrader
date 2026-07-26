---
name: step7-wake-never-named-wait-tool
description: 1.54.1: atrader's "won't sleep" = step 7 never told it to CALL anything ("set your next wait", tools named only in a restrictive clause, no NOT-DONE)…
metadata:
  type: project
tags: [constitution, step-7, wake, wait_seconds, atrader, tool-call, 1.54.1, gemma]
---

# Step 7 WAKE never named its tool — the "atrader won't sleep" root cause (1.54.1)

## Symptom
atrader stops sleeping and hammers the broker instead. It reaches step 7, writes

```
# 7 · WAKE
I'll wait 15 minutes.
```

as text (`stop_reason: end_turn`, 1,735 output tokens, **no `tool_use` block**),
the ccloop Stop hook nudges it, and it restarts at step 0. Ten nudges in four
minutes on 7/25.

## The defect
Old step 7: *"set your next wait; this ends the cycle"* … *"Use ONLY
`wait_seconds` / `wait_until` — never CronCreate"* … *"End every cycle with a
wait."*

- Nothing imperatively says **call** a tool. "Set your next wait" is narratable.
- The tool names appear ONLY in a *restrictive* clause — which tool if you call
  one, not that you must.
- Step 7 was the **only** step in the loop with no `= step N NOT DONE` clause.

By the literal text, a model that writes "I'll wait 15 minutes" and stops has
complied. This is exactly [[journal-write-step6-never-named-tool]] (1.49.3),
same file, same shape: the forced artifact is a tool call, the step never named
the tool. That fix — name the call, add an anti-narration line, tie NOT DONE to
the call succeeding — was verified live the day it shipped.

## Measured decay (7/25, all four sessions; wait CALLED vs announced-with-no-call)
| session | called | announced only | success |
|---|---|---|---|
| 31da230e 09:39 | 17 | 22 | 44% |
| f3bc0c01 11:54 | 9 | 14 | 39% |
| 246d9204 14:02 | 2 | 16 | 11% |
| fa7c6dbb 16:26 | 1 | 10 | 9% |

## Ruled out (do not re-chase these)
- **Harness/auto-background.** Waits that were actually called ran exactly
  (`900.000222s`, `condition_met`). The `CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0`
  pin holds on Claude Code 2.1.220.
- **Context length.** Successes at 150k tokens, failures at 49k. No threshold.
- **Sampling.** The 7/24 `--override-generation-config` (temp 0.35, top_p 0.9,
  top_k 64, repetition_penalty 1.05) is live on the server, up since 06:41.
- **ccinsight/ccprospect removal.** MCP registry clean, no missing-tool errors.
- **The Gemma 4 chat template.** `<channel|>` leaking into text looked like a
  parse-path smoking gun, but the template EMBEDDED in the 26B build is newer
  than `/home/steve/models/tool_chat_template_gemma4.jinja` (owner, 7/25). The
  "template is mandatory" note in [[atrader-model-regressed-to-4b-active-moe]]
  is stale — do not pass the on-disk jinja.

## The fix (1.54.1)
Step 7 rewritten on the step-6 pattern: header now "the cycle ends with a
RETURNED wait, not with a plan to wait"; imperative **call
`wait_seconds(seconds=N)`** / `wait_until(iso_utc=...)`; "Announcing a wait in
your text does not start one"; "Step 7 is NOT DONE, and the cycle is not over,
until one of those two calls has returned to you." Floors unchanged. Correct
call form first and last, no negative example between
([[constitution-no-malformed-tool-examples]]).

## Honest limit
Verbiage is a constant and cannot alone explain 44% → 9% in a day. It explains
why compliance was probabilistic at all; anything that pushes that fraction down
surfaces as this. Raises the floor, may not be the whole story — re-measure the
called/announced ratio after deploy before declaring it fixed.

## GENERAL RULE this makes twice
**Every step whose artifact is a tool call must NAME the call, forbid the
narrated substitute, and tie NOT DONE to the call returning.** Audit the whole
loop for any other step that only implies its tool.
