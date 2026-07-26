---
name: outside-rth-missing-on-stop-and-market-orders
description: 1.53.0: "futures presubmitted stops don't fire" was NEVER diagnosed (asserted in a 1.36.2 bullet); place_stop_order/place_market_order had no outside…
metadata:
  type: project
tags: [ibkr, futures, stops, outside-rth, unverified, constitution]
---

## The claim that was never a diagnosis

`prompts/constitution.md:89` states as venue fact: *"futures stops on this node
rest `presubmitted` and DO NOT FIRE"* → futures are a self-managed-exit class.

**Sole origin: the 1.36.2 *Changed* bullet (`CHANGELOG.md:1996`, 2026-07-09).**
That entry's **Why** justifies only the STOCK half (Alpaca-flavored working-status
list; opus reading `presubmitted` charitably; fresh post-relay session declaring a
fine stop NAKED → duplicate-placement loop). The futures half has **no Why, no
journal citation, no order id, no observation**. Asserted alongside a real fix,
then carried forward as settled fact for two weeks — and it reads like a
diagnosis, which is why both the agent and Claude repeat it.

Lesson shape: a venue "fact" that rides along in the *Changed* section of an
entry whose *Why* covers a different bug is unaudited. Check whether the Why
actually covers the claim.

## The defect that plausibly explains it

Before 1.53.0, in `aitrader/brokers/ibkr.py`:

| method | `outside_rth` param | `outsideRth` set? |
|---|---|---|
| `place_limit_order` | `False` | when True |
| `place_stop_limit_order` | `False` | when True |
| `place_stop_order` | **absent** | **never** |
| `place_market_order` | **absent** | **never** |

Every stop-market/market order ever sent carried IBKR's default
`outsideRth=False`. IBKR holds a stop server-side at `PreSubmitted` and evaluates
the **trigger only during the contract's regular trading hours**. ES RTH
~09:30–16:15 ET vs a ~23h contract → the stop is inert most of its life. Same
code path on stocks is invisible (stocks barely trade outside RTH). **One missing
flag, two apparent behaviors** — explains the stock-fires/futures-doesn't
asymmetry with no venue quirk.

**The mitigation shared the defect:** the self-managed exit ("market out
YOURSELF") routes through `place_market_order`, also `outsideRth=False`. Agent
places at 03:00, gets an order dict, journals "exited", position still open.

## Fix shipped (1.53.0)

`IBKRBroker.resolve_outside_rth(symbol, outside_rth)` — `None` = AUTO → True for
`FUTURES_SPECS` + forex, False otherwise; explicit True/False wins. Applied to all
four order methods (incl. the Paxos `cashQty` crypto-BUY order object). ABC
`broker.py` 2.5.0, `alpaca.py` 0.6.1 / `myse.py` 0.3.1 accept-and-ignore for
parity, `broker_server.py` 0.11.0 exposes it on market/stop. `router.py` forwards
`**kwargs`, no change needed.

AUTO rather than "agent passes True" because nothing in the constitution tells it
to, and the signature it reads omitted the parameter. Stays infra under §2: makes
a requested order valid for the hours its contract trades; picks no price/size/
direction. Same family as forced `IOC` tif on forex/crypto market orders.

## STATUS: UNVERIFIED — do not treat as fixed

Inferred from code + IBKR's documented `outsideRth` semantics. Never observed
firing. **The test:** place an MES stop outside RTH with the flag set, watch
whether it triggers; separately confirm a market order with `outsideRth=True`
fills overnight on futures. Deploy/test is owner-run
(`[[deploys-are-owner-run]]`).

Until that runs, `constitution.md:89`'s self-managed-exit rule for futures STAYS
IN FORCE. Correcting that line is a constitution edit → needs backup +
higher-order-model review per `[[constitution-edit-protocol]]`.

**SCHEDULED: Sun 2026-07-26, 18:15 ET — run that test at the futures reopen.**
This was filed 7/24 as ccprospect contract p-0001 (expiry 2026-08-01). ccprospect
was removed 2026-07-25 ([[ccinsight-ccprospect-removed]]) and the contract went
with it, so the date lives HERE now — nothing else will ping anyone about it.

---

# THE TEST PROCEDURE

Folded in from `test_future_stop.md`, deleted from the repo root 2026-07-26
(full original recoverable at `git show 746821a:test_future_stop.md`).

CME Globex reopens 18:00 ET; **start ~18:15** — the reopen is thin and gappy and
a fill in that window is easy to misread.

## Preconditions — all four, or the result means nothing

1. **1.53.0 actually deployed to the IBKR node (`itrader`)**. Confirm LIVE
   versions, not the source tree: broker MCP `0.11.0`, `ibkr.py` `1.7.0`, and
   `get_order` returns an `outside_rth` field at all. If that key is absent you
   are talking to the old build and the test is meaningless.
2. IB Gateway connected, paper account, `broker_status` clean.
3. **`systemctl stop aitrader` for the duration — not optional.** Futures are
   open Sunday night, the agent wakes every ≤2h and reconciles broker truth. It
   WILL find an MES position it never opened and stops it never placed, and may
   flatten them, journal confusion, or inherit a phantom thesis.
4. **Place and read every test order from the SAME client connection.** IBKR
   delivers order-status updates only to the client that placed the order (the
   1.13.1 phantom-order bug). Split placing and reading across client ids and you
   read stale status and conclude the opposite. With the service stopped there is
   no contention ([[broker-clientid-lease]]).

## Instrument

**MES**, front month **Sep 2026** (`expiry`/`lastTradeDateOrContractMonth`
= `202609` — the driver rolls the front month 5 days early, so verify what came
back). $5 × index, tick 0.25 = **$1.25**, ~$1,500 margin, ~$32,500 notional at
6,500. Two contracts ≈ $65k notional on ~$3k margin; stops ~2 pts ≈ $10/contract.
Paper — **the money is irrelevant, the STATUS TRANSITIONS are the data.**

## Design: treatment vs control on the same tape

Two stops on one 2-lot position, placed seconds apart so they see identical price
action. **Arm B is what makes it conclusive** — without it, "A fired" cannot
distinguish "the fix worked" from "futures stops always worked and the
constitution's note was simply wrong."

1. **Entry** — `place_market_order(MES, qty=2, buy, asset_type=futures,
   client_tag=t_fsq_entry_1)`. Record fill, `filled_qty`, `expiry`, and the
   returned `outside_rth` (expect True via AUTO). A prompt fill at 18:15 is
   itself the first data point: market orders are not RTH-gated.
2. **Arm A (treatment)** — `place_stop_order(MES, qty=1, sell,
   stop_price=<mkt−2.00>, asset_type=futures, tif=gtc,
   client_tag=t_fsq_A_auto)`. Leave `outside_rth` unset → AUTO → True. Verify
   with `get_order`: if it reads False, the deployed build is wrong — stop.
3. **Arm B (control)** — same distance (±1 tick), within seconds, but
   `outside_rth=False` explicitly. Verify `get_order` shows False. This
   reproduces exactly what every futures stop looked like before 1.53.0.
4. **Wait** — poll both ids every ~2 min for ~60 min. **Then pull 1-minute MES
   bars over the window and record the session LOW.** If price never reached the
   triggers the test is INCONCLUSIVE, not negative — re-arm closer and wait
   again. "B didn't fire" means nothing unless price demonstrably traded through
   B's trigger.
5. **Arm C (the operationally critical one)** — flatten the remainder with a
   market order, expect a prompt fill with `outside_rth=True`. If a futures
   market order does NOT fill overnight, then the constitution's mitigation
   ("market out YOURSELF the instant price hits the level") has never worked
   either — a far more serious finding than the stop question.

## Reading it

| Arm A (AUTO/True) | Arm B (False) | conclusion |
|---|---|---|
| fills | stays `presubmitted`, price traded through | **CONFIRMED** — missing `outsideRth` was the cause; futures stops are real and `constitution.md:89` is wrong |
| fills | **also fills** | **REFUTED** — flag irrelevant to the trigger; futures stops always worked, the 1.36.2 note was wrong from the start. Correct the constitution anyway; keep 1.53.0 (still right for fills/entries) |
| stays `presubmitted` | stays `presubmitted` | something ELSE blocks futures stops. Constitution's rule right, diagnosis wrong. Escalate: `tif` handling (a DAY stop on a 23h contract), IBKR error codes on the order log, whether the paper account can hold futures stops at all |
| anything else | | record verbatim, conclude nothing, re-run |

**Record regardless:** whether Arm A showed `presubmitted` *while armed and
working*. If so, `presubmitted` is the normal armed state for futures too, and
the constitution's status list needs that — it currently grants `presubmitted`
only to STOCK stops ([[stop-verify-must-check-order-status]]).

## Cleanup before Monday's RTH open

`get_open_orders_for_symbol("MES")` → cancel every leftover → confirm
`get_positions` shows no MES → `global_cancel` if anything looks stuck →
`systemctl start aitrader` → check the agent's first cycle journals a clean
reconcile with no phantom MES thesis.

## Then, in order

1. Record results here: timestamps, order ids, stop prices, session low, both
   `outside_rth` reads, final statuses.
2. CHANGELOG entry stating what was confirmed or refuted.
3. Remove the **UNVERIFIED** label above — this test is what removes it.
4. **Only then** correct `prompts/constitution.md:89` — backup + higher-order
   review ([[constitution-edit-protocol]]), and `wc -m` under 40,000
   ([[constitution-40k-char-limit]], now at 39,976 with **24 chars free**, so
   that edit must free space first).

Until step 4 lands, the futures self-managed-exit rule STAYS IN FORCE.

## Results

_(unfilled — append below)_

Related: `[[futures-zeros-and-mcp-bypass]]`, `[[stop-verify-must-check-order-status]]`,
`[[ibkr-long-only-guard-removed]]` (another inherited guard that silently blocked orders).
