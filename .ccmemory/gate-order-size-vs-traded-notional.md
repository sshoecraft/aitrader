---
name: gate-order-size-vs-traded-notional
description: 1.54.3: WIF GATE row carried $3,657 daily venue notional next to a ~$4,960 TAKEN — 6 orders, 0 fills. A TAKEN now writes order $ vs reported traded $…
metadata:
  type: project
tags: [constitution, gate, step-4, liquidity, crypto, 1.54.3, sizing, alpaca]
---

# The GATE showed the disqualifying number and took the trade anyway (1.54.3)

## The row
```
| WIF/USD | 6.84% · $3,657.76 | Yes | TAKEN (buy · 32000) |
```
`$3,657.76` = WIF/USD's ENTIRE day of dollar volume on Alpaca's own crypto venue.
The order was ~$4,960 — 1.4× the whole day. On 2026-07-25 six WIF orders
(82,758 / 40,676 / 32,000 units, market AND limit) produced **zero fills**; they
rested at `new` for hours. Meanwhile the journal booked WIF at ~18.3% of equity
"assuming WIF fills" and listed a stop as "planned" that the broker had rejected
3× (`code 40310000, potential wash trade detected` — you cannot rest an opposite-
side stop while your own buy is working, so a fill would have been NAKED).

## Why it keeps happening
Step 3 ranks by percent move; on this venue the biggest percent movers are the
THINNEST pairs (a $0.15 token needs almost no flow to print 6.8%). The floors the
agent picks (`min_price=0.01, min_volume=1`) satisfy "at least one > 0" while
filtering nothing — the floorless top 3 that cycle was two SHIB pairs at `$nan`
notional. Same distortion `[[snapshot-day-range-pct-column]]` fixed for stocks,
except on crypto it selects for pairs the venue cannot fill.
See also `[[crypto-volume-venue-only]]`: those columns are Alpaca's OWN venue,
not market liquidity — which is exactly why they bound fill capacity here.

## The fix — SURFACE, never GATE
A TAKEN action cell must now carry the gross order notional beside the survey
row's traded figure, labeled `current|prev` and `venue|consolidated`. No ratio,
no threshold, no pass/fail — "what it means for your action or your size is your
judgment." Same family as `[[transactions-ledger-surface-not-gate]]`.

## What the review caught in MY draft (ask_gpt) — the reusable lesson
**A NOT-DONE clause needs a terminal state for missing data.** My draft required
both notionals with no case for `$notional` AND `prev_notional` both blank: row
must be TAKEN or blocked → TAKEN must carry the figures → figures don't exist →
unreachable without fabricating. **The same cycle's survey printed `$nan`**, so it
was reachable, not theoretical. Resolved with an explicit `traded: not reported`
plus "you never invent a figure to fill this cell."

That is the SECOND consecutive constitution edit where my new completion
invariant deadlocked against a data case stated elsewhere (see
`[[constitution-tool-substitution-rank-instruments]]`, where 2×T collided with the
errored-snapshot path). **Standing check before any new NOT DONE clause: enumerate
every way its required input can be absent, and give each one a written terminal
state.**

Other findings, all incorporated: "never a limit that blocks" drifted toward
nudging TAKE (a prompt may not forbid the agent from treating liquidity as
disqualifying); a TAKEN cell now holds several numbers, so state must key off the
cell BEGINNING with TAKEN, not on containing a number; order notional isn't
actually "in front of you" (size is in units) so its computation is defined, with
market orders labeled `est.`; crypto = venue book vs stocks = consolidated tape,
never both called "the tape"; and the worked dollar example was removed because
this model copies salient concrete values.

## Still open (infrastructure, not prompt)
Unfilled orders get booked as positions, and `orders_of_record` rows stay
`intended` with NULL `broker_order_id` even after the broker accepts them —
`order_record` is called before placing and never again. A position record should
update from CONFIRMED FILLS, never from a GATE `TAKEN`.
