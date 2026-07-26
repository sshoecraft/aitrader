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

Related: `[[futures-zeros-and-mcp-bypass]]`, `[[stop-verify-must-check-order-status]]`,
`[[ibkr-long-only-guard-removed]]` (another inherited guard that silently blocked orders).
