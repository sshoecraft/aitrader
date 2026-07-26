---
name: constitution-tool-substitution-rank-instruments
description: 1.54.2: step 3's "RANK IT YOURSELF" heading + adjacent sandbox offer made the agent reimplement rank_instruments in pandas (0 tool calls). Naming a t…
metadata:
  type: project
tags: [constitution, step-3, survey, rank_instruments, 1.54.2, tool-substitution, prompt-design]
---

# Naming the tool isn't enough: "RANK IT YOURSELF" made the agent rebuild it in pandas (1.54.2)

## What happened
One session, `rank_instruments` called **zero times**. The agent went to
bash+pandas and hand-built the floored multi-lens cut — its own `lenses` dict,
its own `Unique Movers` count — then lost six shell invocations to quoting
(`python3 -c` with newlines inside strings), two `Write` calls missing
`file_path`, and a heredoc that died the same way. The tool returns all of it,
`unique_movers` included, in one call.

## Why the prompt caused it
Step 3(b) DID name `rank_instruments`. It also:
- was headed **"RANK IT YOURSELF"** — to a weak model "yourself" = *implement it
  yourself*, not *choose the parameters*;
- offered the sandbox "for any compound cut" **in the same paragraph**, making
  that reading actionable;
- bound its failure condition to the presence of an **artifact**, and a script
  can manufacture an artifact called `unique_movers`.

## The rule this establishes (third instance of the family)
[[journal-write-step6-never-named-tool]] and [[step7-wake-never-named-wait-tool]]
were steps that never named their tool. This is the variant where the tool IS
named but a substitute is available. **A step whose artifact must come from a
tool needs all four:**
1. the real call form with arguments, not the tool name in prose;
2. an explicit ban on the substitute (script / narration / hand-count),
   scoped to the REQUIRED fields only — not the whole row;
3. NOT DONE bound to a successful CALL, never to a number being present;
4. a mechanically checkable count when the step takes N calls.

## What 1.54.2 changed
Heading → **"YOU CHOOSE WHAT TO RANK BY; THE TOOL DOES THE SORTING"** (choice to
the agent, execution to the tool — the §2 boundary as a sentence). Real call
forms in (b) and (c). `by=<one of the columns below>` rather than a concrete
metric, since naming one would itself be a nudge. Sandbox permission moved out
of (b) to after the table, gated on both required calls having returned, still
an affirmative grant. `COUNT YOUR CALLS`: exactly 2×T successful calls.

## Two BLOCKING defects the review caught in MY draft — the general lesson
Both were created by the new count rule interacting with rules it never mentioned:
- **2×T vs the error path.** (a) says an errored type gets its error pasted and
  you move on; with any errored snapshot 2×T is unreachable → retry-loop or a
  false NOT DONE. Fix: define T inline (types whose snapshot returned a `path`).
- **"successful" vs zero rows.** (c)'s "zero rows is not a failure" lived
  paragraphs from the count rule → a weak model grinds floors downward retrying.
  Fix: define success where the count rule lives.

**Any new completion invariant must restate, at its own location, every
exception that lives elsewhere in the step.** A weak model will not join two
rules separated by a paragraph.

## Also worth keeping
A **state assertion** in static prompt text is a hazard: "THE TAPE IS ALREADY
PULLED" reads as a current fact on mid-cycle re-read and can re-trigger a
finished step. Phrase as procedure — "SNAPSHOTS ARE STEP 0'S OUTPUT; RANKING IS
STEP 3'S". Same reason placeholders like `<your metric>` risk literal copying.

Reviews: ask_gpt (approach — found the heading, killed my over-broad "every
number in this row"), ask_fable (final text — the two blocking defects, plus
confirmed no new behavioral nudge). Backup:
`prompts/constitution.md.backup-20260725-presurvey`.
