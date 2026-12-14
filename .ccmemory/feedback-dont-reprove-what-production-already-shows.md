---
name: feedback-dont-reprove-what-production-already-shows
description: Owner 2026-12-14: a 30-min probe of whether long broker waits survive was pointless; the live trader already proves it daily. Don't re-measure the kn…
metadata:
  type: feedback
tags: [feedback, owner, probes, scope]
---

2026-12-14 I ran a 1,900 s hook probe to show that a blocking MCP wait survives Claude Code's 30-minute idle abort and that PostToolUse fires after it. Owner: *"What are you doing a 30 minute probe for? We already know that the broker waits work perfectly. Stop wasting time on things you shouldn't be touching."*

The evidence was already in hand: the futures trader's transcripts show 47 completed `wait_until` calls in one session, most of them about 30 min and one of 21 h, and the measurement had already shown PostToolUse firing after a 150 s wait.

**Why:** time spent re-proving what production shows every day is time not spent on the owner's actual task, and it reads as stalling.

**How to apply:** before building a probe, check whether the live system's records (transcripts, broker.db, logs) or an earlier measurement already answer the question. Probe only what is genuinely unknown, at the smallest size that answers it. Related: [[feedback-never-sit-idle-waiting-on-a-long-run]].
