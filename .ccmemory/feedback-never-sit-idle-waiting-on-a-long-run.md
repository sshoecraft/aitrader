---
name: feedback-never-sit-idle-waiting-on-a-long-run
description: Owner 2026-12-14: angry I spent ~30 min in blocking waits on a probe while he was away. Never idle on a long run; hand back or keep working.
metadata:
  type: feedback
tags: [feedback, owner, waiting, workflow]
---

2026-12-14: with a 1,900 s hook probe running, I chained foreground ~10-minute wait loops for it while the owner was away, with everything else already done except questions only he could answer. Owner: *"What are you doing? I go afk for 30 minutes and you are just sitting there?"*

**Why:** a blocking wait produces nothing, and it holds back the questions and the report the owner needs to act on when he returns. The global rule against ending a turn to wait (no CCLOOP_RUN_ID) does not make chained blocking sleeps acceptable.

**How to apply:** when a long run (probe, soak, build) is the only thing left, do not block on it. Put the decisions and status in front of the owner now, say the run is still going and when it ends, and read its result when it finishes or on the next turn. If there is other work, do that instead. Never chain foreground wait loops past a couple of minutes.
