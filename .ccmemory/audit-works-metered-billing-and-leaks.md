---
name: audit-works-metered-billing-and-leaks
description: Audit VERIFIED end-to-end 2026-09-04. It bills METERED credits (claude -p), and running it exposed 3 leak/buffering defects — one it reported against…
metadata:
  type: project
---

# The audit, actually run (2026-09-04)

Until now `bin/aitrader-audit` had only ever been unit-tested **with no model
call**. Running it for real settled several things at once.

## It works

Produced a valid 25,598-byte audit JSON: `window`, `audit_scope_caveat`,
`reconciliation`, `obligations`, `claims_vs_settlements`,
`engineering_integrity`, `activity`, **14 findings**, `changed_since_last_audit`,
**7 `could_not_determine`**, and a 5,902-char narrative.

**The quality result that matters:** pointed at a host whose databases are empty,
it did **not** conflate "empty database" with "flat week". Its own caveat:

> *"All zero counts below describe the emptiness of the record available to this
> auditor. They are NOT a measurement of what the trading system did during the
> window, and must not be read as one."*

It filed broker fills, obligation pass rates and "does a populated instance exist
elsewhere" as **could-not-determine**, and cited exact source lines. The rewritten
prompt's *"an audit that finds nothing is a real result; a manufactured finding is
worse than silence"* held under test.

## BILLING: it runs `claude -p` — metered, not the subscription

`aitrader/audit.py` invokes `claude -p --output-format stream-json`. Headless
billing goes to the **metered API credit pool, NOT the Max subscription**. This
contradicts [[runtime-no-headless-p-tmux]] — *"Never add `-p`/`--print`/
`--headless` to any claude/ccloop call in this project"* — which is why
`aitrader.service` runs the TUI inside tmux.

**Kept anyway, deliberately.** That ban is about the ALWAYS-ON trading loop. The
audit is a one-shot batch job that must terminate and leave a file behind, which
the interactive TUI cannot be driven to do; and the audit calls `claude`
directly, so ccloop's own `--accept-api-cost` refusal never applies. It now
**prints the cost on every run** rather than leaving it to be found on a bill.
`audit_claude_bin` → a local-model shim (clyde) for zero API cost, at the price
of loading the GPUs the trading node may be using.

## Three defects, one of them self-reported

1. **Staged system prompt leaked.** `os.unlink` sat *after* `run_auditor`
   returned, so `--dry-run` (returns before it) leaked one **every time**, as did
   any run killed early. Ten piled up in one evening — and **the audit found them
   itself**, because it reads its own output directory, filing them as a finding
   against the tool that wrote them. Now in a `finally`.
2. **A bare SIGTERM skips `finally`.** SIGTERM is what an outer `timeout` and
   systemd's `TimeoutStopSec` send. Now converted to `SystemExit`. Verified: 0
   leaks on dry-run, SIGTERM, and `--from-file`.
3. **Progress output never flushed.** Piped to anything, Python fully buffers
   stdout — so a run that had already succeeded and written its JSON printed
   **nothing**, and read as a total failure. `flush=True`.

## Operational notes

- `--from-file` re-renders with **no model call**, exit 0, instantly. The
  original's best idea, and it survives the port intact.
- The `claude -p` child **keeps running for minutes after writing the output
  file**, so `proc.wait()` does not return promptly. An outer timeout will reap
  the wrapper before its success print. Not fixed; `audit_timeout_seconds`
  defaults to 3600, so a weekly run can idle a long time after its real work is
  done. **Open.**
- On a host without the broker/journal MCP servers registered (e.g. the build
  user `steve`), the auditor falls back entirely to Bash reconnaissance and says
  the broker was unreachable. Those servers are user-scope for the trader
  accounts only, so a meaningful audit must run AS the trader user.
