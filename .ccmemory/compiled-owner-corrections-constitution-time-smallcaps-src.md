---
name: compiled-owner-corrections-constitution-time-smallcaps-src
description: Owner rulings: constitution not current (ask which constraint applies); times in local zone from date; smallcaps unprimed, live facts in tools; /src…
metadata:
  type: feedback
tags: [compiled, feedback, owner, constitution, time, smallcaps, src]
---

Four owner corrections sharing no single topic beyond "what the owner has ruled"; each is standalone.

## The constitution is no longer used
Source: `feedback-constitution-no-longer-used-ask-which-constraints-apply`. Owner, 2026-12-14, reading a brief from another session that said "the hard constraints from the constitution apply to every line": *"we dont use the constituion anymore! oh no that session got this project wrong"*. Asked which of the listed constraints still apply (facts-only memory text, paper/live invisible, nothing seeded, hands off trader notes), he answered: *"i dont know what still apply and thats a problem"*.

**Why:** the project CLAUDE.md and many compiled memories still describe the constitution and its §2/§8 boundary as current. A session applying them as settled rules builds on something the owner no longer stands behind.

**How to apply:** when a task leans on "the constitution" (trader prompt, its doctrine, CLAUDE.md §2 boundary text), do not treat those rules as current. Name the specific constraint you would apply and ask whether it still holds. Rulings the owner gave separately, with their own dates in feedback memories, stand on their own; still confirm when one is load-bearing. Related: [[compiled-trader-agent-ownership-and-guidance-rules]], [[compiled-constitution-prompt-doctrine]].

## Times are in the machine's current local zone
Source: `feedback-times-in-owners-local-time`. When telling the owner a time, use the current local zone of the machine you are on. Read it fresh with `date "+%Z %z"`. Never UTC. Never a fixed zone either (not Central, not Eastern): the owner moves machines between locations.

**Why:** he has corrected this many times. 2026-11-20 a survey reported fills as "18:41 UTC"; owner: *"I don't know what UTC is and I could swear I've told you on many different occasions whenever you talk about time always give it in the current local time."* I then saved the rule as "Central time" and he corrected that too: *"did I just tell you to do it in Central Time? No. ... when I moved this machine ... and I'm on Eastern Time, you're going to tell me in Central Time. I said local time."*

**How to apply:**
- Run `date` each session before stating a time; never carry the zone over from memory or an earlier session.
- Convert every time (tool output, logs, fills, order history, market hours) before reporting.
- Label each time with the zone `date` printed.
- Applies to what is said to the owner only; code still keeps UTC internally, as the constitution requires.
- When briefing a subagent, tell it to report times in the machine's local zone.

## Smallcaps trader: no priming; live per-stock facts belong in tools
Source: `feedback-smallcaps-is-not-primed-live-facts-go-in-tools`. Rulings when asked whether to prime the small-cap trader with warrior's lessons (session c22350ee, 2026-11-28 and 2026-11-30):
- **No priming before a baseline.** "It's probably too early to tell ... Let's give it a week or maybe even two of full trading on its own before we ask that question." No memory entries, prompt text or skill go into `~/smallcaps` from warrior's research until he asks again.
- **A suggestion he types into the trader's session is not priming.** 2026-11-30 he told the trader that Ross did not wait until 07:30 ET, pasting warrior's timing table; the trader wrote its own note (`smallcap-wake-time-premarket`: scan by 06:30 ET, main window 07:00-10:00). I called that "no longer unprimed" and offered to record it in the doc. Owner: "this is not a prime its more like a suggestion ... it doesnt mean it will stop trading after 10am." Do not call his corrections to the trader priming, and do not read a timing suggestion as a limit on when it trades.
- **Where such a correction lives:** the trader's own memory note, not the system prompt. The note's one-line description carries the whole rule and the trader lists memory every session, as the futures trader holds its standing rules. Move one into the prompt only if a note is seen not to bind.
- **Float, borrow availability and short-sale restriction are not memory entries.** They differ by stock and by day, so a note could only say they matter. If the trader gets them, they go in the broker tools as facts (stock quotes request no extra IBKR fields today: `generic_ticks` in `aitrader/broker/backends/ibkr.py`).
- **Nothing restricts the trader to long only.** Prompt, broker tools and control plane all accept a short entry. Do not write as if long-only by design.
- **Warrior is archived and holds nothing.** A stale comment saying warrior "holds" client ids 17 and 18 drew a sharp correction. He had its compose service, container, images and daily runner-report email (launchd `com.warrior.runner-report`) removed from the Mac the same day.

**Why:** the April–September 2026 trader was primed (constitution plus seeded `lesson-*` notes) and he ruled that a failure; see [[compiled-trader-agent-ownership-and-guidance-rules]] and [[compiled-owner-feedback-trader-hands-off-and-ops-corrections]]. Warrior's corpus is almost all negative results, the kind that made the earlier model sit in cash. The trader reads only memory's index (names and one-line descriptions), so a seeded note cannot carry a caveat.

**How to apply:**
- Before proposing any guidance for the small-cap trader, read `docs/warrior-lessons.md` (findings with numbers and sources, the decision, open questions; first: warrior measured that no stop triggers pre-market on the paper account, and aitrader has not verified it).
- Keep apart facts about broker and execution (plumbing: verify and fix in infra or tool descriptions) and findings about what to trade (the trader's business; not handed to it unasked).
- A per-instrument live fact belongs in a tool. Memory is for lessons.

Related: `feedback-control-plane-executes-the-traders-plan-and-decides-nothing`.

## /src is the owner's private tree
Source: `feedback-src-is-owners-private-tree`. The owner set up `/src` himself: his site-wide source directory, NFS-mounted on his machines, used only by him.

**Why:** 2026-11-20 I twice warned him against routing Ironbeam demo credentials through `/src` ("shared NFS tree", "visible to anything that reads it"). He said: "Yeah, I know what source is, I set it up. It's my site-wide source directory. For me only."

**How to apply:** when he asks to put credentials or other private data in a file under `/src` (e.g. a handoff file for another machine), do it without an exposure caution. The local-disk rule for the running trader (nothing runs from `/src`) is about NFS outages, not privacy, and still applies.
