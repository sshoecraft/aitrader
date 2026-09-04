---
name: validationerror-is-a-warning-not-a-rejection
description: 1.69.0: IBKR validationerror is a WARNING (order still LIVE). Four defects made it read as a rejection; 19 occurrences, every one futures.
metadata:
  type: project
---

# `validationerror` is a WARNING, and the order is still live

2026-09-04. itrader opened 2 MGC, tried three times to protect it
(`place_stop_order` ×2, `place_stop_limit_order` ×1), got `validationerror` on
all three with **no reason attached**, and flattened the position rather than
carry it unprotected (out ~+$290). The House fuse worked. Everything under it
did not.

## The fact

In ib_async 2.1.0, IBKR code 321 is in `warningCodes`. `ValidationError` appears
in **both** `ActiveStates` and `WorkingStates`, and the library's own comment
reads:

> *"DO NOT delete the trade object because the order is STILL LIVE at the
> broker."*

The documented sequence is **PreSubmitted → ValidationError → Submitted**.

Across the whole cycle ledger: **19 `validationerror`s, every single one
futures** (MCL/MHG/MGC), zero on stock or forex, against 118 clean stock orders.
It is not stop-specific — `place_market_order` and `place_bracket_order` are in
there too.

## Four defects that turned a warning into "unprotected"

1. **Eleven order paths did `await asyncio.sleep(2)` then judged the status.**
   Two seconds is a sample, not a settling time, and it lands mid-transition.
   → `settle()` polls until the status leaves `TRANSIENT_STATUSES`
   (`""`, `pendingsubmit`, `validationerror`), bounded at 8s. Usually FASTER
   than the sleep. `presubmitted` is deliberately NOT transient — a resting stop
   lives there.
2. **`normalize_order` handed `validationerror` back as the state.** The
   constitution's status vocabulary has no entry for it, so the agent could only
   read it as "not protection". → `order_status()` asks `trade.isActive()` and
   reports `presubmitted`/`inactive`; the raw word returns as `broker_status`.
3. **`get_orders(status="open")` matched a hand-maintained name list** that
   omitted it — so a live order was invisible to the agent's own protection
   check AND the dashboard. → tests `trade.isActive()`. `api.py`'s
   `OPEN_ORDER_STATUSES` gained it as backstop.
4. **No logging handler existed anywhere in the package.** MCP servers are stdio
   subprocesses under tmux; stderr goes to a socket nobody reads; no systemd
   unit catches it. ib_async HAD logged IBKR's reason and it went nowhere.
   → `aitrader/logsetup.py`, wired into all four entry points.

## Still unknown, and why

**The specific IBKR warning code is unrecoverable for this incident** — see
defect 4. Candidates: 2109 (outsideRth ignored for this order type/destination
— fits 09-04, where all three carried `outsideRth=True`, but not the 07-15 and
07-27 occurrences that predate `resolve_outside_rth`), 399, or 321 itself.
1.68.1's `error` field will name it on the next futures order.

## Two hypotheses that were WRONG, both mine

- *"321 means a missing exchange field on the contract."* Plausible, and there
  IS such a latent bug (`orderable()`, 1.68.2 — `ib.positions()` contracts carry
  no `exchange`), but it is not this. It landed 2026-07-17 and the failures
  bracket that date.
- *"The three stops are resting live and could reverse the position short."*
  Checked directly with `tests/ibkr_open_orders_probe.py` on its own client id:
  IBKR had exactly ONE open order account-wide, the MU stop. They never rested.

**Ruled out with evidence:** `tif=GTC` (the MU stock stop used gtc and worked; a
07-15 retry used `day` and still warned); minTick (`round_to_tick(4365,"MGC")`
is exactly 4365.0); `eTradeOnly`/`firmQuoteOnly` (ib_async sends them on every
order, identically for the stock stop that succeeded).

## Operational note discovered while deploying

Restarting `aitrader-api` gives **Error 326 "client id already in use"** for
80/90/100 — the gateway still holds the old process's connections. It does not
always self-heal; restart the API a second time. The agent's own ids (40-67) are
unaffected. Only visible at all because logsetup now exists.
