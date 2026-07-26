# Test: do futures stops actually fire outside RTH?

**Run: Sunday 2026-07-26, from ~18:15 ET** (CME Globex reopens 18:00 ET; give the
first 15 min to settle — the reopen is thin and gappy, and a fill in that window
is easy to misread).

**Question.** `prompts/constitution.md:89` asserts that futures stops on this node
rest `presubmitted` and DO NOT FIRE, so futures are a self-managed-exit class.
**That claim was never diagnosed** — its only origin is the 1.36.2 *Changed*
bullet (`CHANGELOG.md:1996`), whose *Why* section justifies only the unrelated
stock half. 1.53.0 ships a plausible cause and a fix. This test decides whether
the cause was right.

**Hypothesis.** `place_stop_order` had no `outside_rth` parameter at all, so every
stop-market ever sent carried IBKR's default `outsideRth=False`. IBKR holds a stop
server-side at `PreSubmitted` and evaluates the **trigger** only inside the
contract's regular trading hours (ES/MES RTH ≈ 09:30–16:15 ET) — against a
contract that trades ~23h. If true, a futures stop was inert for most of its life,
and the same missing flag was invisible on stocks because stocks barely trade
outside RTH.

---

## Preconditions (all must hold before starting)

1. **1.53.0 deployed to the IBKR node** (`itrader`) — `make build` + install +
   restart. Owner-run per `[[deploys-are-owner-run]]`. **The test is meaningless
   against the old code**; confirm live versions first:
   - broker MCP `__version__` = `0.11.0`
   - `aitrader/brokers/ibkr.py` `__version__` = `1.7.0`
   - `get_order` returns an `outside_rth` field at all (added in 1.7.0 — if the
     key is absent, you are talking to the old build)
2. **IB Gateway connected, paper account.** `broker_status` clean.
3. **STOP THE TRADER for the duration:** `systemctl stop aitrader`.
   Not optional. Futures are open Sunday night, the agent wakes every ≤2h, and it
   reconciles broker truth every wake. It *will* find an MES position it never
   opened and stops it never placed, and it may flatten them, journal confusion,
   or inherit a phantom thesis. Restart only after cleanup.
4. **Place and monitor every test order from the SAME client connection.** IBKR
   delivers order-status updates *only to the client that placed the order*
   (`CHANGELOG.md:3155`, the 1.13.1 phantom-order bug). Split the placing and the
   reading across two client ids and you will read stale status and draw the wrong
   conclusion. Interactive sessions lease client id 110+, the agent pins 40
   (`[[broker-clientid-lease]]`) — with the service stopped there is no contention.

## Instrument

**MES** (Micro E-mini S&P 500), front month **September 2026** — expect
`expiry` / `lastTradeDateOrContractMonth` = `202609`. Note the driver rolls the
front month 5 days early on purpose, so verify what actually came back rather than
assuming.

| | |
|---|---|
| multiplier | $5 × index |
| tick | 0.25 = **$1.25** |
| approx. margin | ~$1,500/contract |
| notional @ 6,500 | ~$32,500/contract |

2 contracts ≈ $65k notional on ~$3,000 margin. Paper account, and the stops below
are ~2 points ≈ $10/contract — the money is irrelevant; the *status transitions*
are the data.

---

## The design: treatment vs. control, same tape

Two stops on one 2-lot position, placed within seconds of each other so they see
identical price action. **Arm B is what makes this conclusive** — without it, "A
fired" cannot distinguish "the fix worked" from "futures stops always worked and
the constitution's note was simply wrong."

### Step 1 — establish the position

```
place_market_order(symbol="MES", qty=2, side="buy", asset_type="futures",
                   client_tag="t_fsq_entry_1")
```

Record: fill price, `filled_qty`, `expiry`, and the returned `outside_rth`
(expect **True** — AUTO resolves futures to True). Confirm via `get_positions`
that 2 contracts are held.

> This entry is itself the first data point: a market order filling promptly at
> 18:15 ET already tells you market orders are not RTH-gated.

### Step 2 — Arm A (treatment): stop with AUTO

Read the current MES price, then place ~2 points **below** it:

```
place_stop_order(symbol="MES", qty=1, side="sell", stop_price=<mkt - 2.00>,
                 asset_type="futures", tif="gtc", client_tag="t_fsq_A_auto")
```

`outside_rth` left unset → AUTO → **True**. Verify immediately with
`get_order(<id>)`: `outside_rth` must read **True**. If it reads False, the
deployed build is wrong — stop and fix that first.

### Step 3 — Arm B (control): stop with the old behavior, explicitly

Same distance below market, placed within seconds of Arm A:

```
place_stop_order(symbol="MES", qty=1, side="sell", stop_price=<same or ±1 tick>,
                 asset_type="futures", tif="gtc", outside_rth=False,
                 client_tag="t_fsq_B_false")
```

Verify `get_order(<id>)` shows `outside_rth` = **False**. This reproduces exactly
what every futures stop looked like before 1.53.0.

Record both order ids, both stop prices, and the timestamp.

### Step 4 — wait, and prove price traded through

Poll every ~2 min for up to ~60 min: `get_order` on both ids (`status`,
`filled_qty`, `filled_avg_price`).

**Do not skip this:** pull 1-minute MES bars over the wait window
(`get_bars(symbol="MES", timeframe="1Min", asset_type="futures")`) and record the
session **low**. If the low never reached the stop prices, the test is
**inconclusive, not negative** — re-arm closer to market and wait again. "B didn't
fire" means nothing unless price demonstrably traded through B's trigger.

### Step 5 — Arm C: the self-managed-exit path

This is the arm that matters most operationally, because the constitution's
mitigation for unreliable futures stops routes through it. Flatten whatever
remains:

```
place_market_order(symbol="MES", qty=<remaining>, side="sell",
                   asset_type="futures", client_tag="t_fsq_C_exit")
```

Expect a prompt fill with `outside_rth` = True. If a market order does **not**
fill overnight on futures, the written self-managed exit — "market out YOURSELF
the instant price hits the level" — has never worked either, and that is a far
more serious finding than the stop question.

*(Optional C2, only if C fills cleanly: repeat with `outside_rth=False` on a fresh
1-lot to see whether the old default held market orders too. If it hangs, you now
have an open position — recover by re-placing with AUTO, and don't leave the desk
until flat.)*

---

## Reading the result

| Arm A (AUTO/True) | Arm B (False) | Conclusion |
|---|---|---|
| **fills** | stays `presubmitted`, price traded through | **Hypothesis CONFIRMED.** Missing `outsideRth` was the cause; 1.53.0 fixes it. Futures stops become real, and `constitution.md:89` is wrong and must be corrected. |
| **fills** | **also fills** | Hypothesis **REFUTED** — the flag is irrelevant to the trigger. Futures stops work and always did; the 1.36.2 note was wrong from the start. Correct the constitution anyway, and keep 1.53.0 (still correct for fills/entries). |
| stays `presubmitted` | stays `presubmitted` | Something *else* blocks futures stops entirely. The constitution's rule is right, the diagnosis is not. Escalate: check `tif` handling (a DAY stop on a 23h contract), IBKR error/warning codes on the order log, and whether the paper account can hold futures stops at all. |
| any other combination | | Record verbatim, conclude nothing, re-run. |

Also worth recording regardless of outcome: whether Arm A's stop showed
`presubmitted` *while armed and working*. If it does, then `presubmitted` genuinely
is the normal armed state for futures too, and the constitution's status list needs
that clarified — currently it grants `presubmitted` only to **stock** stops.

## Cleanup (before Monday's RTH open)

1. `get_open_orders_for_symbol("MES")` → `cancel_order` on every leftover.
2. Confirm flat: `get_positions` shows no MES.
3. `global_cancel` if anything looks stuck.
4. `systemctl start aitrader` — and check the agent's first cycle journals a clean
   reconcile with no phantom MES thesis.

## Recording the outcome

1. Append results to this file: timestamps, order ids, stop prices, session low,
   both `outside_rth` reads, final statuses.
2. CHANGELOG entry (1.53.1 or 1.54.0) stating what was confirmed or refuted.
3. Update memory `[[outside-rth-missing-on-stop-and-market-orders]]` — it is
   currently marked **UNVERIFIED**; this test is what removes that label.
4. **Then** correct `prompts/constitution.md:89`. That edit needs a backup plus
   higher-order-model review per `[[constitution-edit-protocol]]`, and `make const`
   must keep `CLAUDE.md` under the **40,000-character** ceiling
   (`wc -m`, not `wc -c` — `[[constitution-40k-char-limit]]`).

Until step 4 lands, the futures self-managed-exit rule stays in force.

## Results

_(unfilled — append below)_
