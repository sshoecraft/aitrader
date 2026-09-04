---
name: compiled-local-model-vllm-gemma
description: Local vLLM/gemma model choice, its gemma4 tool-parser corruption family, and the MCP tolerance fixes each one drove.
metadata:
  type: project
tags: [compiled, vllm, gemma, local-model, tool-parser, mcp-tolerance]
---

# Local vLLM/gemma model: architecture choice, tool-parser corruption, and infra tolerance

atrader (unlike itrader, which runs Anthropic opus) serves its agent from a LOCAL vLLM node
(`:8000`, `clyde`/`CCLOOP_CLAUDE_BIN`). Every incident below traces to one of two independent
sources: the served model's own reasoning/sampling behavior, or vLLM's gemma4 tool-call
PARSER mangling the arguments a correct model call already contained. Conflating the two
wastes hours — the parser corrupts syntax after the model is already right; the model
picks wrong content on its own. Recurring doctrine: fix corruption at the layer that
causes it (parser, not a patch-over), but make MCP tool boundaries generally tolerant of
however models actually call them, since even a fixed parser will drift again.

## Model/architecture choice (2026-06-23)

[[local-model-gemma31b-dense-validated]]: Qwen3.6-35B-A3B (35B total, only 3B active/token,
MoE) aced single-turn benchmarks (96% finance MMLU) but failed the live agentic loop —
clung to a losing BTC position across cycles, refused to use ~$34K buying power, reactive
only when badgered. Swapped to gemma-4-31B-it-INT8 (DENSE, full 31B active) on the identical
constitution + clean memory: cut the losing position on its first clean cycle, redeployed
into defensive momentum. Conclusion: dense beats few-active-param MoE for multi-step
agentic judgment/instruction-following, independent of single-turn benchmark score. Serving
config that made this work: INT8 quant required to fit the full 262144 ctx (full precision
only ~155k, too small for Claude Code); `--tool-call-parser gemma4 --reasoning-parser
gemma4` (both correct for this family; hermes/pythonic are wrong).

This finding was later partially reopened: [[atrader-model-regressed-to-4b-active-moe]]
(2026-07-24) found that gemma-4-26B-A4B-it (a DIFFERENT, 4B-active MoE build, not the
Qwen3.6-35B-A3B originally tested) wedged in degenerate loops — but root cause there was
Google's card sampling defaults (temperature 1.0, no `repetition_penalty`), not the
active-param count. Fixed with `--override-generation-config
'{"temperature":0.35,"top_p":0.9,"top_k":64,"repetition_penalty":1.05}'`; one clean 38-call
constitution cycle end to end, n=1. The dense-vs-MoE *judgment* finding stands (different
axis: multi-step instruction-following/persistence vs single-turn decode-level
degeneration) — do not treat the sampling fix as evidence the MoE conclusion was wrong, and
do not treat the MoE conclusion as an explanation for a degenerate-loop symptom without
first checking sampling. vLLM specifics learned fixing this: `--override-generation-config`
merges on top of `generation_config.json`; the whitelist is only `repetition_penalty,
temperature, top_k, top_p, min_p, max_new_tokens` — `repetition_detection`
(scheduler-level stop) exists in `SamplingParams` but is NOT in that whitelist, so it can't
be set as a server default and Claude Code won't send it per-request; Claude Code itself
exposes no temperature knob (`temperatureOverride ?? 1`, no CLI/settings/env override) — all
sampling control is server-side. Also closed here: a `--chat-template
tool_chat_template_gemma4.jinja` flag some earlier notes called mandatory is STALE for the
26B-A4B build — its embedded template is newer than the on-disk jinja; do not pass it.
Operational gotcha found the same session: a killed `vllm serve` can leave
`VLLM::Worker_TP*` children reparented to init, still holding ~18.75 GiB/card — the next
launch fails with a GPU-memory-utilization error that looks like a config problem;
`pkill -f 'VLLM::Worker_TP'` before relaunching. `--gpu-memory-utilization 0.97` leaves only
~0.7 GiB slack on a 23.56 GiB card — brittle, don't push higher.

[[local-claude-opus-pin-tool-call-visibility]] (2026-07-11): serving via `ANTHROPIC_MODEL=<raw
vllm model id>` left the Claude Code TUI showing only one collapsed
"Thought for Nm, called X Y times" line per turn with no visible final answer — because
Claude Code enables thinking/interleaved-tool-call rendering by pattern-matching the model
ID against known Claude signatures, and a raw vLLM id matches nothing. Fix (verified live,
`extras/local_claude`): set `ANTHROPIC_DEFAULT_OPUS_MODEL` (not bare `ANTHROPIC_MODEL`) plus
`ANTHROPIC_DEFAULT_OPUS_MODEL_SUPPORTED_CAPABILITIES=
"effort,xhigh_effort,max_effort,thinking,adaptive_thinking,interleaved_thinking"`, and pass
`--model opus` to the `claude` invocation — the capability override only takes effect on
pinned model slots (`ANTHROPIC_DEFAULT_OPUS_MODEL`/`_SONNET_MODEL`/`_HAIKU_MODEL`/
`_FABLE_MODEL`, or `ANTHROPIC_CUSTOM_MODEL_OPTION`), never on a bare `ANTHROPIC_MODEL`
string. As of that note, only `extras/local_claude` (repo source) had the fix — the live
`/usr/local/bin/clyde` was deliberately left untouched pending an owner-run deploy.

## Tool-parser corruption family (vLLM's gemma4 tool-call parser)

All of the following are the SAME underlying class: gemma4's native tool-call wire format
uses the 5-char delimiter `<|"|>` around string values, not JSON double-quotes
([[gemma4-native-format-quoted-docstring-examples]]) — `vllm/tool_parsers/
gemma4_tool_parser.py` (and `vllm/parser/gemma4.py` for the native/"engine" variant) has to
parse whichever convention the model actually emitted, and repeatedly got it wrong in
different ways:

- **Quote/comma truncation (fixed 2026-06-23, [[vllm-gemma4-quotefix-patch]]).** A model
  value wrapped in ordinary `"..."` quotes (rather than the recognized `<|"|>` delimiter)
  fell through to the BARE-value parse branch, which reads only up to the first comma —
  so `body:"End of day. Holding GIS, MRK, PM..."` truncated at `GIS` and the rest became
  garbage keys; `kind:"reconcile"` stored the literal quote marks. Fix: added a
  `elif args_str[i] == '"':` branch to `_parse_gemma4_args` (and `_parse_gemma4_array`)
  that reads a real double-quoted string to its closing unescaped quote, honoring `\"`
  escapes and preserving internal commas/colons. Verified live post-restart: pre-restart
  journal rows still mangled, first post-restart row clean, full mangle-scan of all
  post-restart rows empty. **Patch must be reapplied after any vLLM upgrade/reinstall**
  (`patch -p0 < /home/steve/models/gemma4-quotefix.patch` from `site-packages/vllm/`,
  needs a vLLM restart to load — running processes don't pick up a patched file).

- **`kind`-field corruption, live incident (2026-06-29, [[journal-malformed-toolcall-kind-corruption]]).**
  Downstream symptom of the same parser bug, caught via the dashboard: journal entry 92's
  `kind` field held 31KB of literal `}` characters (a runaway-brace flood that should have
  gone into `symbol`/`body`), breaking the UI badge and bloating `journal_read` to 66KB;
  milder versions on entries 40-43, 57. Deliberately did NOT add MCP-side sanitization to
  `journal_write` — fixed at the parser layer only (a `sanitize_tag` clamp was tried, then
  reverted once the parser fix was confirmed). Live DB rows repaired in place (UPDATE, not
  rm+recreate), originals backed up to `~/.local/state/aitrader/journal-row92.backup` and
  `journal-malformed-kinds.backup`. Triage query for recurrence: `SELECT DISTINCT kind,
  length(kind) FROM journal` — sane kinds are short tags (entry/note/reconcile/thesis/
  trade_plan); a huge or garbled `kind` means the parser regressed again.

- **Trailing backtick on the LAST string arg (2026-07-04, [[vllm-gemma-trailing-backtick-lastarg]]).**
  The parser appends a stray backtick to whichever argument the model emits LAST
  (positional to arg order, not to the function signature) — e.g. `get_snapshots(...,
  BNB/USD\`)`, which Alpaca's symbol validator rejects, wedging the agent in an
  unbreakable ~12x retry loop; the model could see the backtick in the tool call but not
  in its own reasoning, and could not fix it. Root fix (parser-side) not done here — the
  model server is a separate host/venv from atrader's, unreachable/unwritable from that
  session; owner's infra call, same precedent path as the quotefix patch. In-repo defense
  shipped instead (1.32.2): `aitrader/asset_types.py:clean_symbol()` strips backticks/
  quotes/whitespace from every symbol arg across broker_server and journal_server (a
  backtick is never valid in a symbol, so stripping it is pure lenience, not guessing
  intent); `parse_asset_type` also cleans its input. Explicitly scoped: only symbol/
  asset_type args are covered — journal body/tags, order intent, and client_tag remain
  exposed to the same corruption on their last argument if it recurs.

- **UUID character-dropping on long order ids (2026-07-10, [[order-id-mangling-prefix-resolver]]).**
  Overnight the model tried to raise its own AMD stop and passed a broker order id with
  ONE hex character dropped from an 11-char group; `modify_order`/`cancel_order` both
  rejected it, the corrupted id then sat in the journal tail and was reused verbatim every
  cycle (never re-read fresh from `get_orders`) — the position stayed protected (stop
  resting broker-side) but unmanageable all night. Fix (1.36.4): `broker_server.py
  resolve_order_id()`, used in `modify_order`/`cancel_order`/`wait_for_fill`, strips
  parser junk (backticks/quotes/trailing dots), then fuzzy-resolves ONLY ids that are
  UUID-shaped or the journal's bare hex-prefix display form (never IBKR's all-digit
  integer ids, so `"35"` can never resolve to `"356"`) via unique first-group-prefix match
  (≥8 chars) against live `list_all_open_orders()`; ambiguous/unknown ids pass through
  untouched so the broker reports the real error.

- **Blended-quoting-convention corruption from docstring examples (1.49.2, 2026-07-13,
  [[gemma4-native-format-quoted-docstring-examples]]).** `rank_instruments` calls arrived
  garbled in two different shapes on the same day (one merged two args behind a stray
  `**,` boundary; the other swallowed an entire call into one ordinary-quoted string) —
  correctly rejected by AssetType validation both times, never executed wrong. Root cause
  confirmed by extracting `_parse_gemma4_args` into a standalone repro script (no raw
  request logging exists on the vLLM service unit) and reproducing the exact garbage
  string: the model intermittently blends the native `<|"|>` convention with ordinary
  `"..."` quotes when the tool's OWN docstring shows example values in ordinary quotes
  (`'up'`/`'down'`/`'abs'`, `lenses="pct_1d:up,..."`) — direct pattern-matching from
  documented example into constructed call. Deliberately NOT patched at the parser/
  tool-call level (unlike the three fixes above): the malformation shape varies call to
  call, so post-hoc JSON repair means guessing intent from ambiguous garbage — riskier than
  the current loud, safe rejection, and both observed cases self-recovered with a clean
  retry within 5-10 seconds. Fix instead: rewrote the `rank_instruments` docstring
  (0.10.1→0.10.2) to remove every quoted-literal example, using prose or backtick code-spans
  instead. If this recurs, audit other MCP tool docstrings for the same quoted-example
  pattern (only `rank_instruments` was covered this pass), and enable vLLM request-level
  debug logging before the next occurrence rather than reconstructing raw text after.

## Model reasoning failures distinct from parser corruption

- **Crypto floor self-blinding (2026-07-10, [[gemma-crypto-floor-self-blinding]]).** Not a
  parser bug — the model itself ratcheted `rank_instruments(crypto, ...)` filter floors
  from a working `min_price=0.1, min_volume=100000` to a copy of the SAME cycle's stock
  filter (`min_price=1, min_volume=1000000`), scaled price 10→1 but volume copied verbatim.
  Those floors are structurally near-empty on Alpaca's venue COIN units (≥1M-unit pairs are
  all sub-$1 memes, killed by the price floor; every ≥$1 coin trades at most hundreds of
  units, killed by the volume floor) — real output was "None meeting filters" for three
  straight hourly cycles while PEPE/AAVE/DOT were actively moving. The self-imposed filter
  args were the honest channel that broke — docstring/notes/card never fired because the
  model pre-filtered itself blind before reaching them. Fixed at three layers (1.40.0): a
  `day_notional` = price×day_volume column (dollars, not venue-native units, so activity
  ranking isn't coin-unit-inverted); `rank_instruments` returns per-filter exclusion tallies
  (`excluded: {no_data,min_price,min_volume,stale,held}`) so a zero-result count names its
  own cause; and a constitution rule that the first ranked call per asset type each session
  must be FLOORLESS, quoting top-3 by symbol/%move/$notional, with any floored zero-result
  required to paste the `excluded` breakdown.

## MCP tool-boundary tolerance (infra-side lessons, not parser bugs)

- **[[mcp-tools-tolerate-comma-strings]] (2026-06-23, itrader/opus — the SAME infra fix
  matters for gemma too).** `get_snapshots` was typed `symbols: list`, hard-rejecting a
  comma-separated string like `"ES,NQ,GC,CL"` (pydantic doesn't coerce string→list); the
  agent's bad recovery was to skip the entire futures asset class rather than resend clean.
  Fixed (1.9.1) by accepting `list | str` and splitting comma-strings at the MCP boundary
  (one chokepoint, not duplicated per broker) — doctrine: both weak and strong models pass
  comma-strings, so the tool layer must tolerate the input shape models actually produce,
  the same principle later applied to symbol-cleaning in
  [[vllm-gemma-trailing-backtick-lastarg]] and to id-cleaning in
  [[order-id-mangling-prefix-resolver]].

- **[[mcp-list-results-render-per-element]] (2026-07-10).** Separately from any parser bug,
  the MCP SDK itself (fastmcp `_convert_to_content`) renders a Python list return as ONE
  content block PER ELEMENT — a single-position `get_positions` list therefore arrived as a
  bare object with no array brackets, and the model correctly could not tell "one row" from
  "wrong shape." Fixed (1.37.1) across all 14 list-returning MCP tools (8 broker, 6 journal)
  by always returning a self-describing dict `{count, <plural-key>: [...]}` — one content
  block at any count, `count==0` the only valid "no rows" signal. Standing rule: no MCP tool
  may ever return a bare list.

## Cross-cutting doctrine

Fix corruption at the layer that produces it — parser bugs get parser patches
([[vllm-gemma4-quotefix-patch]]), not MCP-side sanitization
([[journal-malformed-toolcall-kind-corruption]] explicitly reverted a sanitize-on-write
attempt once the real fix landed). But independently, make every MCP tool boundary tolerant
of the argument shapes models actually emit — comma-strings, stray quote/backtick
punctuation, corrupted ids — because even a fixed parser drifts again with the next model
swap or vLLM upgrade, and because this tolerance also helps well-behaved models
([[mcp-tools-tolerate-comma-strings]]). When a call is rejected outright (bad AssetType,
bad UUID, schema mismatch), that is the SAFE failure mode — the dangerous case is
corruption that still parses into something plausible and executes wrong; several fixes
above (docstring rewrite, exclusion tallies) deliberately chose to keep failing loudly
rather than guess intent from garbage.
