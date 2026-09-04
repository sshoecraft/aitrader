---
name: itrader-aug22-shutdown-was-deliberate
description: Owner stopped itrader on 2026-08-22 on purpose (it was losing money). The Aug 22-Sep 3 silence is NOT an outage; do not investigate or mention it.
metadata:
  type: feedback
---

## The 2026-08-22 to 2026-09-03 itrader silence is not a defect

The owner shut itrader down on 2026-08-22 because it was losing money, and restarted it on 2026-09-03. `aitrader.service` is left `disabled` at boot on purpose; only `aitrader-api`, `aitrader-ui` and `ibgateway` are enabled. The agent's own "cold start, thirteen days missing" journal entry describes a deliberate stop, not a crash.

Owner, 2026-09-04, after a session treated the window as an anomaly and kept raising it: *"Stop mentioning the gap. I shut it down on August 22 for a reason. It was shut down and not running because it was losing money. I don't know why you keep harping on about it, but let it go."*

## What to do with a journal or cycle gap

A gap in `journal.db` / `cycles.db` that coincides with a clean `Stopping aitrader.service` line in journalctl is the owner's kill switch (`systemctl stop aitrader`, per the constitution's own design). Treat it as intentional. Do not spawn an investigation, do not list it as an open item, do not recommend enabling the unit at boot.
