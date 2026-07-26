---
name: ask-api-fable-adaptive-thinking
description: ask_* MCP servers wrap the Anthropic/OpenAI APIs; claude-fable-5 uses ADAPTIVE thinking + output_config.effort and returns EMPTY if max_tokens is too…
metadata:
  type: reference
tags: [ask_fable, ask_gpt, api, cost, anthropic, openai, constitution-edit-protocol, tooling]
---

The `constitution-edit-protocol` requires an `ask_fable` / `ask_gpt` review on
every constitution and card edit. Those MCP servers are thin wrappers
(`ask-smcp-server`) over the vendor REST APIs, configured in `~/.claude.json`:

| server | ASK_TYPE | model |
|---|---|---|
| `ask_fable` | anthropic | `claude-fable-5` |
| `ask_gpt` | openai | `gpt-5.6-sol` |
| `ask_gemini` | gemini | `gemini-pro-latest` |

**These calls cost real money.** Do not fire speculatively, and do not iterate
by trial and error on a large prompt — see the wasted-spend note below.

## Driving the APIs directly (when the payload is large)

For a large review the MCP tool is the wrong vehicle: the prompt is a single
string parameter, so every source document has to be retyped into the tool call
— expensive and a transcription-fidelity risk. Instead call the REST API from a
script that reads the files off disk, so every document goes over byte-exact.
The 2026-07-23 constitution condensation used exactly this (207k-char corpus).

## claude-fable-5: ADAPTIVE thinking — the empty-response trap

Fable 5 does **not** accept the classic extended-thinking parameter:

```
"thinking": {"type": "enabled", "budget_tokens": N}
  -> 400: "thinking.type.enabled" is not supported for this model.
          Use "thinking.type.adaptive" and "output_config.effort".
```

Correct shape:

```json
"thinking": {"type": "adaptive"},
"output_config": {"effort": "medium"}
```

`effort` accepts `low` | `medium` | `high` | `xhigh` | `max` (all verified
accepted). `max_tokens` up to at least 64000 is accepted.

**The trap that cost real money:** thinking tokens are billed as OUTPUT and are
drawn from the SAME `max_tokens` budget as the answer. On a ~78k-token input
with `max_tokens: 32000`, the model spent the *entire* budget thinking and
returned **zero text** — `stop_reason: max_tokens`,
`output_tokens_details.thinking_tokens: 32000`. A naive SSE parser that only
collects `text_delta` sees this as a successful empty response and exits 0.

Rules:
- **Set `max_tokens` high (64000).** You are billed for tokens *generated*, not
  for the ceiling, so a high ceiling is free insurance against this failure.
- **Cap spend with `effort`, not with `max_tokens`.** That is the actual knob.
- **Treat an empty response as an ERROR**, and always capture `stop_reason` and
  `usage`. Warn loudly on `stop_reason == "max_tokens"` (truncated answer).
- Handle stream `error` events; do not silently skip unrecognized event types.
- Working figures for the constitution corpus: 78,796 input tokens, `effort:
  medium` → 38,519 output tokens (18,718 thinking + ~19,800 text),
  `stop_reason: end_turn`.

## Cost control

Put `"cache_control": {"type": "ephemeral"}` on the prompt block (content must
be a list of blocks, not a bare string). A revision round then re-reads the big
corpus at cache rates instead of full price. Check `cache_read_input_tokens` vs
`cache_creation_input_tokens` in the `message_delta` usage to confirm it hit.

Smoke-test parameter shapes with a 2-token `hi` prompt before spending a large
input on an unverified request shape — a 400 costs nothing, a wrong-shaped
78k-token call costs real money.
