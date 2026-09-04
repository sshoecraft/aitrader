---
name: plan-layer-campaigns-and-ccloop-state-hook
description: 1.60-1.62: the system had NO forward layer. Campaigns + ccloop's unused .ccloop/state.sh hook fix cold starts at zero prompt cost.
metadata:
  type: project
tags: [campaigns, plan-layer, ccloop, state-hook, cold-start, anti-inheritance, 1.62.0]
---

# The plan layer, and the injection point nobody used

## The diagnosis, in one line

**Every store in this system looked backward.** Journal = what it did.
transactions = what filled. episodes = how it ended. lessons = what it
concluded. The only forward structure was `intentions` — a flat, unordered list
of one-shot reminders with a 3-fire budget, **two of whose three trigger kinds
were evaluated by nothing at all**.

Above the cycle: a mandate. Below it: eight steps. Nothing in between. The words
"multi-day", "campaign", "goal", "objective" and "milestone" appear **nowhere in
BRIEF.md**. The loop ends "Then repeat from step 0. This never ends."

That is why every session opened as if it were the first.

## `<run dir>/.ccloop/state.sh` — free, built, and unused

ccloop composes each new session's prompt as
`preamble + prior-session pointer + resume.md + state_block()`, where
`state_block()` is the **stdout of `<run dir>/.ccloop/state.sh`**
(`ccloop/state.py`). aitrader ships no such file, so ccloop's designated FORWARD
half of the handoff has always injected an empty string.

`bin/aitrader-state` fills it: open campaigns with what would end them, open
theses with their invalidations, what is being waited on. ~500 chars.
**Zero constitution characters** — which is the only reason it could be added at
all, with the prompt at 39,984/40,000.

install.sh writes the hook. **NOT in the Makefile** — editing that is the
owner's call, so `make run-dir` does not create it.

## Why persistence is safe here when a THEME was not

The anti-inheritance rules exist because an inherited theme ran the book to 51
of 78 fills in one complex over three weeks
([[constitution-thesis-inheritance-loop-break]]). A campaign is a different
object in exactly one way that matters: **`failure_json` is NOT NULL and code
evaluates it every cycle**, so it is re-won on current numbers automatically and
dies on its own terms. `campaign_open()` refuses one without a failure
condition, at the constructor.

The evidence is this project's own history, not theory
([[ccinsight-ccprospect-removed]]): ccinsight (open-ended mining, no oracle) =
571 observations → 6 hypotheses → **zero resolutions**, deleted. ccprospect
(claim → deadline → outcome) = **23 resolved, 14 hit / 9 miss**, removed only
for being superseded. **A commitment that cannot die never resolves.**

## Design points worth keeping

- **Consumed where the agent already looks.** `intentions_due()` — called at
  reconcile every cycle — also returns campaign state. No new step, no prompt.
- **A campaign never filters the survey.** Step 3 still sees the whole tape. The
  moment a goal narrows what gets looked at, it is the screener again.
- **Counters fold in from theses by code** (`theses_total`,
  `theses_invalidated`, …), so "take the next 3 of this setup and measure it"
  completes itself with no agent bookkeeping.
- **Seed every count at ZERO before overlaying real ones.** Leaving them absent
  made "no thesis invalidated yet" evaluate as `cannot_evaluate` and stranded
  every campaign as unreadable from the moment it was filed. A count of things
  that have not happened is 0 and code knows it — unlike a price that could not
  be read, which is genuinely unknown.
- **Three bare scalars, not a nested dict**, for agent-facing conditions
  (`key`, `op`, `value`). Weak models handle bare values and mangle structure.

## `intent` / `intent-mcp`: evaluated, not adopted

The server exists and its persistence is genuinely sound (append-only journal,
atomic snapshots, replay on restart, proven by its own tests). Two blockers:
its dependency pin is `file:///Users/steve/src/intent`, a macOS path that cannot
resolve here; and it has **no multi-process safety** — with stdio each client
spawns its own process and two overlapping ones corrupt the journal. **A relay
is two overlapping sessions.** It would need `--transport streamable-http` under
supervision.

Conditions are stored in its `{kind, params}` shape regardless, so adopting it
later is a persistence swap, not a redesign.
