---
name: crypto-bracket-is-the-wash-trade-answer
description: 1.55.0 BOTH PATHS LIVE-VERIFIED: crypto bracket fill path (stop 184ms after fill, no wash-trade reject) + timeout path (300.6s, cancelled, no orphan).
metadata:
  type: project
tags: [alpaca, crypto, bracket, wash-trade, stops, 1.55.0, broker-mcp, live-verified]
---

# The crypto bracket IS the answer to the wash-trade rejection — both paths verified live (1.55.0)

## The problem it solves
Alpaca refuses a resting opposite-side stop while your OWN entry is still
working: `code 40310000, "potential wash trade detected. use complex orders"`,
`reject_reason: opposite side`, `existing_order_id` = your entry. So the
constitution's entry-then-stop pattern is **structurally broken on crypto**: on
2026-07-25 a WIF stop was rejected 3× and the journal reported it "planned."

`place_bracket_order` sequences the legs — entry → wait for fill → THEN the stop
— so the two never coexist. The constitution names it once, in a bare signature
list at line 120, with no guidance; a model that reached for it was using general
trading knowledge, not this prompt.

## LIVE PROOF — fill path (2026-07-26 03:33 UTC, BTC/USD paper, driver 0.7.0 from /src)
```
03:33:03.574  buy  0.001      limit       -> FILLED 0.001     @ 64539.23
03:33:03.758  sell 0.0009978  stop_limit  -> resting `new` at the broker
03:33:25.654  sell 0.0009978  market      -> FILLED @ 64478.218  (unwind)
```
- Stop attached **184 ms after the fill, NO wash-trade rejection**. Observed, not
  inferred.
- `stop_qty 0.0009978` ≠ requested `0.001`: the crypto fee comes out of the
  ASSET, and the code stops the real position qty. Using the requested figure
  would have been rejected for insufficient quantity — that `get_position`
  adjustment is load-bearing.
- `entry_type: "limit"` — `limit_price` honored, not silently market.
- `take_profit_order_id: null` + notice.

Pick BTC for this test, not AVAX (already held → a second stop contends for the
same units) and not WIF (never fills → only the timeout branch runs).

## LIVE PROOF — timeout path (2026-07-26 13:27:54 UTC, BTC/USD paper, same driver)
Entry priced where it CANNOT fill: BTC last 64,415.59, `buy 0.001 @ 57,974.03`
(-10%), `stop_loss=56,685.72`, `take_profit=67,636.37` both requested.
```
13:27:54.855  buy 0.001 limit 57974.03 -> rested `new`, filled_qty 0
13:32:55.426  returns, elapsed 300.6s; broker status `canceled`, filled_qty 0
{"entry_filled": false, "entry_cancelled": true, "stop_order_id": null,
 "take_profit_order_id": null, "notice": "entry did not fill within 300s and
 was cancelled — no position was opened and no stop was placed"}
```
- The 300s wait is real and returns on its own — no hang, no exception. The agent
  gets a VALUE, not a tool failure (the whole point of removing the `raise`).
- Entry genuinely cancelled at the broker; open orders empty after; positions
  empty before AND after. No orphan.
- `stop_order_id: null` here means "no stop needed", and the notice says so —
  distinguishable from the naked-position case only because the notice differs.
  Read the notice, not just the ids.

**Verifier's trap:** `normalize_order` carries neither `canceled_at` nor
`updated_at`, so both read `None` on an order the broker has plainly cancelled.
Do not use them to time the cancel — use elapsed wall clock + terminal status.

## What was wrong with it (fixed 1.55.0, alpaca.py 0.7.0)
`_place_crypto_bracket` referenced `take_profit` and `limit_price` **only in its
signature line**: entries were always MARKET, no target was ever placed while the
caller believed it had one, a non-fill `raise`d (reads as a tool failure → retry
burst), a failed stop was swallowed by `except: pass`, the protective side was
hardcoded `"sell"`, and **`pround(x, 2)`** turned a $0.153 pair's stop-limit into
`0.15` (sub-penny → `0.00`) — the same 2dp crypto rounding as
[[modify-order-crypto-rounding-churn]], living in a second function. Now
`round_price(..., symbol)`.

## Live-test recipe (reusable — `tests/bracket_live.py`)
Run as the `atrader` user with `PYTHONPATH=/src/aitrader` so the driver comes
from the tree, not the installed package. Fill path = marketable limit
(`last*1.002`); timeout path = `last*0.90`, which cannot fill and must be given
the full 300s + margin (a Bash timeout under ~320s kills the cleanup). Unwind
after the fill path; the timeout path leaves nothing behind. **Do not interrupt
it mid-wait** — see the design note below.

## DONE — the constitution now points at it (1.55.1)
One bullet in Stop/protection mechanics, scoped to "a new crypto position from
flat" (backup `constitution.md.backup-20260726-prebracket`, reviewed by
gpt-5.6-sol per [[constitution-edit-protocol]]). Three drafting lessons:
- Scope the bullet to opening FROM FLAT. The first draft ("an entry and its stop
  cannot coexist") reads as though any crypto stop conflicts with any working
  order — it would have discouraged stopping an already-open position.
- Say **"wait for it, do not retry."** A 300s blocking call is indistinguishable
  from a hang, and this agent's failure mode on this exact call was a retry burst.
- **`entry_filled: false` does NOT mean nothing is resting.** Both my draft and
  the reviewer's replacement claimed "no order remains"; the cancel-failed branch
  leaves the entry WORKING. Send the agent to the `notice`, not to the ids.
  A reviewer LLM will confidently keep an error that came from your own prompt.

Prompt budget after this: **698 characters** left under the hard 40,000-CHARACTER
ceiling ([[constitution-40k-char-limit]] — `wc -m`, not `wc -c`). The next
addition almost certainly has to remove something first.

Deploy is the owner's ([[deploys-are-owner-run]]) — the edit is in `/src` only.

## Design note (unchanged, still true)
**Cleanup lives INSIDE the 300s blocking call, so any interruption strands the
entry.** Demonstrated: the first timeout attempt was interrupted
mid-`wait_for_fill`, killing the process before its own cancel step and leaving a
500-unit WIF limit resting orphaned ~3 min (`filled_qty: 0`, cancelled by hand,
no position). Worth considering whether the entry should be cancel-on-disconnect
or recorded before waiting.

## Method notes worth reusing
- The rounding bug was found by a **control-flow test**, not by reading: extract
  the function source, exec with helpers, stub broker methods to record call
  order. Then check every stubbed method's real signature — hand-written stubs
  pass while production throws `TypeError`.
- **Check `order_ref` before attributing an order.** I saw the orphaned WIF order
  in the account and told the owner it was the agent's; it carried my own test
  tag. Same "confirm before asserting" rule the agent is held to.
