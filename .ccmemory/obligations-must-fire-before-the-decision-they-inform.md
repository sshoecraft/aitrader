---
name: obligations-must-fire-before-the-decision-they-inform
description: Twice in one release: a fact wired to arrive AFTER the decision it was meant to inform. Check WHEN a trigger fires, not just that it exists.
metadata:
  type: project
---

# A trigger placed after the decision it informs is not a trigger

The same design error, made **twice in one release, hours apart**, the second
time immediately after diagnosing and fixing the first.

## Instance 1 — `own_record`

`own_record.attach()` hangs the agent's record off a **placed order's result**.
Its own docstring says it: *"This runs AFTER the order is away."* So it informs
the NEXT decision in that name and cannot inform the one being made.

Caught before shipping, by reading all three call sites (every one a `place_*`
tool) instead of trusting the claim that step 4(f) had been "migrated into code".
Fixed with `attach_to_bars()` — bars are the call that happens FIRST.

## Instance 2 — the shape read (1.67.0 → 1.68.0)

The shape requirement went into step 4's **TAKEN cell**, which fires only when
the agent opens a position. Shape is what you look at to decide **whether** to
enter; behind the entry it is an annotation on a decision already taken.

**The evidence was visible and misread.** itrader post-deploy: flat, all cash,
cycling normally, and across every cycle zero `measure` calls, zero `fit_line`
calls, zero rows in `theses`. That was reported to the owner as *"expected,
waiting for an entry."* It was not expected. The trigger was in the wrong place.

Owner: *"You don't need to hold an open position for pattern detection."*

Fixed by moving it to **4(b) RANK**, which runs every cycle regardless of what is
held or taken.

## The check to run

When placing any forced artifact, obligation, or fact-injection, ask **WHEN does
this fire, relative to the decision it exists to inform?** Existence is not
enough and neither is correctness of content.

Concretely, in this loop:

| fires | where |
|---|---|
| every cycle, unconditionally | steps 0-3, 3A, 4(a) REVIEW, **4(b) RANK** |
| every cycle, per surveyed name | 4(c) GATE |
| **only when entering** | the TAKEN cell |
| **only after an order is away** | anything on a `place_*` result |

Anything that must inform *selection* belongs in the first two rows. Only
record-keeping about a committed position belongs in the last two.

## The tell

**Zero usage of a new mechanism is a placement question before it is a
compliance question.** The instinct is "the agent is not complying yet, give it
time." Check first whether the code path can fire at all in the state the agent
is actually in. A flat book cannot trip an entry-gated artifact, ever.
