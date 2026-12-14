---
name: compiled-trader-memory-location-and-ibkr-premarket-stops
description: Assorted traps: where a trader's live memory lives (<home>/.ccmemory), and IBKR paper pre-market stop-limits fill erratically (8/24 in 30 s)
metadata:
  type: project
tags: [compiled, trap, ccmemory, trader, ibkr, stops, premarket]
---

Assorted: two unrelated traps (trader memory location; IBKR paper pre-market stop behaviour) that the clusterer could not fit to a shared topic.

## Trader memory lives in `<home>/.ccmemory/` (`trap-trader-memory-lives-in-home-ccmemory-not-claude-projects`)

- Found 2026-12-02. The small-cap trader (and the futures trader, same ccenv setup) runs ccmemory: its `.claude/settings.json` hooks call `/home/aitrader/.local/bin/ccmemory hook ...`, and its notes live in `~/smallcaps/.ccmemory/` (Mac path). Claude Code's built-in store, `~/smallcaps/.claude/projects/-home-aitrader/memory/`, held older copies of three notes.
- What went wrong: on 2026-11-30 the "Fewer trades. Flat is valid." line was removed from the copy under `.claude/projects/.../memory/` (the stale one) and reported done. The trader reads `.ccmemory/`. The line was gone from the live note only after the trader rewrote it on 2026-12-01.
- Done: the owner had the stale smallcaps directory deleted (2026-12-02). The futures home `~/aitrader/.claude/projects/-home-aitrader/memory/` still has a MEMORY.md and index.db and no notes.
- How to apply: to read or change what a trader remembers, use `<home>/.ccmemory/<name>.md`. Never hand-edit a trader's notes unasked: owner corrections go into its session as text and it rewrites its own notes (`feedback-smallcaps-is-not-primed-live-facts-go-in-tools`).

## IBKR paper pre-market stops fill erratically, not never (`trap-ibkr-paper-premarket-stops-fill-erratically-not-never`)

Measured 2026-11-30, 07:08-07:22 ET, IBKR paper via clyde's relay, `tests/control_paper.py --stop-timing 4 --watch 30 --symbol SYM` (run twice each on SPY, F, PLUG): a sell STP LMT with outside_rth placed 10c ABOVE the bid (so it is through at once), one share, nothing but the broker able to act.

- 8 of 24 filled within 30 s: 0.8, 1.7, 4.7, 5.4, 5.8, 7.4, 15.0, 28.0 s. SPY 5 of 8, F 1 of 8, PLUG 2 of 8. The other 16 were still `PreSubmitted` at 30 s.
- A plain STP pre-market: IBKR warning 399, "will not be placed at the exchange until 09:30".
- Regular hours (warrior, 2026-10-05): the same stop fills in about 2.4 s.

What I got wrong, in order:
1. Took warrior's "no stop shape triggers pre-market on paper" as settled (its own session said re-running "would mostly confirm"). Warrior saw 0 fills on a handful of 30-60 s trials on F and PLUG: same behaviour, too few stops to catch the one in three that fill.
2. After the first 12 trials, proposed "the broker fills on the next trade print after the order is placed" because in every miss the last price was unchanged before and after. The next 12, with the tape recorded while each stop rested, killed it: stops unfilled through 14 changes of the last price and 13,136 shares traded through them; three fills with NO change of the last price. What decides a fill is not known.

How to apply:
- Do not write or act on "pre-market stops never fire" or "they work". They are unreliable: design for a stop that may or may not fill.
- aitrader's answer (2.12.0): the control plane watches every stop; through + 5 s unfilled, it sends a stop-limit-with-outside_rth itself as its limit order via `close_position`, and only reports (`stop_unfilled`) any other stop. `docs/control.md`, "The stop outside regular hours". It keys on what the broker did, so it needs no answer to the mechanism.
- A before/after snapshot of `last` is not a tape. Record every change during the window before explaining a broker behaviour by prints.
- A probe that puts a stop above a moving bid is only valid while the bid stays under it: on SPY two misses had the bid rise through the stop level during the 30 s.
- Never measured on a live account (paper stops are IBKR's simulation).

Related: [[compiled-ibkr-broker-order-session-bugs]], [[compiled-ibkr-outside-rth-futures-stop-fix]], `feedback-control-plane-executes-the-traders-plan-and-decides-nothing`.
