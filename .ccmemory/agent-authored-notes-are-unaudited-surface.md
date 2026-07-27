---
name: agent-authored-notes-are-unaudited-surface
description: 2 of 2 behaviour failures traced to confidently-WRONG self-authored ccmemory notes (energy tunnel-vision; a fake 4h wait ceiling that was really host…
metadata:
  type: project
tags: [ccmemory, tunnel-vision, confounded-measurement, audit-surface, wait, reboot]
---

## The finding (2026-07-26)

Both behaviour problems investigated this day traced to a note the AGENT wrote
about itself, held as settled fact, never re-verified:

| note (itrader run-dir `.ccmemory/`) | what it caused |
|---|---|
| `rank-the-complex-not-the-universe` | Concluded the universe survey is "not a search for the trade… noise-detection, not idea-generation," and that the trade is found by ranking a named peer complex. The complex was named by the NEWS. Result: 3 weeks of energy, 51 of 78 fills in the oil complex. Written day 23 of the agent's life. |
| `wait-until-ceiling-is-four-hours` | Asserted a technical ceiling between 4h and 5h on `wait_until`/`wait_seconds`, so the agent chained 2–4h hops across a shut weekend: **22 wakes, 177,692 journal chars, zero tradeable instruments** Fri 22:00Z → Sun 18:44Z. |

## The wait ceiling was a REBOOT. Disproof, for the record

- Note's own row: "~5h wait scheduled 2026-07-25T10:31Z; session woke via ccloop
  relay at 11:25Z (~54 min in)."
- `last -x reboot`: **Sat Jul 25 06:24 CDT = 11:24Z.** One minute apart.
- The note was ALSO self-refuting before anyone checked the log: a *duration*
  ceiling between 4h and 5h cannot end a wait **54 minutes** in.
- The "12h died twice" rows are equally unsafe — Jul 23–24 alone had four host
  reboots. Owner interrupts and `systemctl restart` end waits identically.
- **There is no cap in the code.** `wait_until` has no ceiling; `wait_seconds`
  clamps only a FLOOR (`WAKE_FLOOR_SECONDS`, default 5); `_sleep_until` chunks at
  1s and emits `report_progress` every 60s, which already fixed the one real limit
  (the client's ~1800s idle-abort, [[scheduler-wait-1800s-progress-heartbeat]]).

Note retracted in place 2026-07-26 (same filename, so journal wikilinks still
resolve — the convention [[constitution-trail-forced-table-9e]] uses). Backup:
`wait-until-ceiling-is-four-hours.md.backup-20260726-retraction`.

## Why this is a class, not two accidents

The constitution gets a backup, higher-order review, a char count and a 40-record
incident ledger. **Agent-authored memory notes get none of that** — and they are
read FIRST, at every session start, via `memory_list`. Fable named the
harness-injected strings (ccloop criteria echo, relay seed) as an unaudited prompt
surface; agent notes are a third one, and the only one with a demonstrated 2-for-2
record of steering behaviour wrongly.

Session-start step A already says: *"Treat any recorded 'bug'/'constraint' as a
hypothesis to re-verify live, never settled fact."* The agent cited
`wait-until-ceiling-is-four-hours` as settled fact in journal entry 652 and sized
its wait to it. **So that instruction does not bind** — a data point for the whole
prose-enforcement question.

## Before recording an infrastructure limit

1. Check `last -x reboot` for the window.
2. Check whether the owner interrupted or a deploy restarted the service.
3. Check whether the limit exists in the SOURCE. A constraint that lives in a note
   but not in the code is a hypothesis, not a fact.

## What does NOT fix a 2-day sleep

Retracting the note removes a self-imposed cap; it does not deliver one long
sleep. A blocked in-session MCP wait is coupled to the host staying up — every
reboot, deploy or interrupt relays the session and starts a fresh cycle. The
robust fix is harness-sleep (write the wake time, EXIT, let systemd relaunch),
which makes a reboot harmless instead of session-ending. That fights ccloop's
never-stop premise and is unbuilt. See [[aitrader-deployment-topology]].

## Tooling note found doing this

`memory_write` fails with `TypeError: sequence item N: expected str instance,
datetime.date found` when a TAG looks like a bare date (`2026-07-26`) — YAML
coerces it to a `datetime.date` and the frontmatter join then dies. Quote it or
leave dates out of tags.
