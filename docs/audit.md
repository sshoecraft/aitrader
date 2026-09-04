# audit — `bin/aitrader-audit`

> The report says what happened. The audit asks whether the record is true.

`aitrader/audit.py` · `bin/aitrader-audit` · `prompts/audit_system_prompt.md` ·
`systemd/aitrader-audit.{service,timer}`

Ported from `/src/trader/trader/audit.py`. The harness came across whole; the
prompt was rewritten.

## What it is

An **agentic** Claude Code run, weekly. It reads the databases, greps the
source, and calls the MCP servers to reconcile the record against the broker.
That investigative reach is the product — an auditor that can only see a
fact pack assembled in advance can never find what nobody thought to include.

Monday 07:00 ET for the Monday–Sunday week that just ended. **Sunday-inclusive**:
this account trades crypto around the clock, so a Mon–Fri window would silently
drop two real sessions.

## Which binary

`audit_claude_bin` in `settings.toml`. `claude` runs it on the subscription;
`/usr/local/bin/clyde` points the same Claude Code at the local model instead.
Verified compatible — the clyde shim ends with `*sys.argv[1:]` then `execvpe`,
so every flag passes through.

| key | default | meaning |
|---|---|---|
| `audit_claude_bin` | `claude` | the binary. Validated before exec |
| `audit_model` | `""` | passed as `--model` only when set. Leave empty for clyde, which pins its own |
| `audit_timeout_seconds` | `3600` | |
| `audit_email_to` | `""` | falls back to `report_email_to` |

All four are flat keys, so they appear in the dashboard's **General** settings
with no UI work, and a change applies on the next timer fire with no restart.

> `audit_claude_bin` is editable over an unauthenticated `PUT /settings` on
> `0.0.0.0`, so a typo is plausible and a hostile value is possible on an open
> LAN. It is validated (resolved, must exist, must be executable) before exec.
> The broader exposure is pre-existing and worth addressing separately.

## The boundary

The trader's prompt scores five components. Three are trading opinion: **Return**
graded against hardcoded bands, **Risk-Adjusted** ranking by edge, and one named
**Strategy Quality**. It also hardcodes a doctrine ("We are a momentum system…
Diversification for its own sake dilutes edge") and defines the auditor's job as
emitting named threshold changes ("raise stock min_score to 7"). Its renderer
compiles `score > 7 → green` into code.

None of that ported. The prompt here says, explicitly: do not grade the week, do
not judge whether a trade was good, do not recommend a threshold or parameter,
do not rank anything, do not infer intent from outcomes. *"An audit that finds
nothing is a real result; a manufactured finding is worse than silence."*

Same cut `aitrader-report` made when it dropped its 0–10 daily score: reporting a
fact about what happened is infrastructure; grading whether it was good is not
code's call.

## What it actually checks

1. **Reconciliation** — broker fills against `transactions`, against `episodes`.
   Orphans both ways, duplicates, episodes open against a flat broker,
   positions with no record. The safest and most valuable section: pure matching.
2. **Obligations** — `cycle_validate` pass rates per check, with failing cycle
   ids. A failed obligation is a mechanical fact, reported as a count.
3. **Claims against settlements** — decisions by terminal status, how many
   carried a *pre-registered* expectation, theses by resolution including
   `unfilled`, theses whose last check was `cannot_evaluate`, campaigns past
   their horizon, lessons whose cited decisions exist.
4. **Engineering integrity** — naked positions into a wait, untagged orders,
   snapshot gaps, timers that did not fire, exit labels that disagree with the
   order type.
5. **Activity** — plain counts.
6. **Week over week** — read from prior audits, with `CHANGELOG.md` checked
   first so it never re-raises something already fixed.

## Three fixes applied while porting

**`--allowedTools` is passed.** The flag exists in the trader's runner and its
audit never uses it, so the auditor inherits `--dangerously-skip-permissions`
against a broker MCP carrying `place_market_order`, `close_position` and
`global_cancel`. An auditor that can accidentally trade is restrained only by
prose. Here the allowlist is **explicit** — 25 read-only tools — rather than a
deny list, so an order tool added later cannot silently become reachable. A test
asserts none is present.

**The return code is checked.** The original captures it and never looks, so a
run that timed out after writing a partial file earlier reads as a clean audit.
Success requires exit 0 **and** an output file newer than the run start.

**The binary is validated** before exec, failing with the resolved path rather
than somewhere far from the cause.

## What was kept deliberately

- **Prompt on stdin, system prompt by path.** stdin keeps the corpus out of `ps`
  and clear of the ~128KB single-argument limit.
- **The model writes its own JSON to disk** rather than returning it. `clyde`
  pins `CLAUDE_CODE_MAX_OUTPUT_TOKENS=8000` and a whole audit will not fit in
  one response — which is exactly why the original was built this way.
- **`--from-file`.** Re-render and re-email an existing audit with **no model
  call**. Rendering decoupled from generation is the best idea in the original:
  a mail failure or a formatting change never costs another run.

## The agent never reads it

Output goes to `state_dir/audit/` and to email. Never the run dir, never
`.ccmemory`, never the journal. A model-written assessment of the agent, fed
back to the agent, is an unaudited prompt surface — and self-authored notes here
already have a 2-for-2 record of steering behaviour wrongly.

`grep -rn audit prompts/constitution.md aitrader/mcp/` returns nothing, and
should keep returning nothing.

## Usage

```
aitrader-audit                  # last complete ET week, render + email
aitrader-audit --no-email       # same, printed
aitrader-audit --json-only      # raw JSON
aitrader-audit --dry-run        # show the command; make NO model call
aitrader-audit --from-file P    # re-render an existing audit, no model call
aitrader-audit --start 2026-09-01 --end 2026-09-07
```

## Verification — `tests/audit_harness.py`

30 checks, no model call and no network. No order tool in the allowlist; a bad
or non-executable binary refused; `week_range` correct including when run on a
Sunday; stale, missing and unparseable output all refused; every `{{TOKEN}}`
substituted; the prohibitions present and every one of the trader's doctrine
words absent; no score rendered; `--from-file` and `--dry-run` make no call.

## Design invariants (don't regress)

- **No score, no grade, no composite verdict.** If you are tempted to rate the
  week, that belongs to the person reading it.
- **Allowlist, never a deny list.** New tools must be opted in.
- **Check the return code and the file's mtime.** "The file exists" is not
  success.
- **The agent never reads the output.**
- **`--from-file` must never make a model call.**
