# thesis — a commitment that can die

> The journal holds what the agent believed. A thesis holds what would prove it
> wrong, in a form code can check without asking.

Modules: `aitrader/thesis.py` (evaluator + capture + live check),
`aitrader/own_record.py` (the symbol's own record, returned with every entry),
`theses` + `thesis_events` in `aitrader/memory_db.py`,
`memory_reconcile.settle_theses()` on the existing memory timer, and
`thesis_check` on the broker MCP.

## Why it exists

Measured on the live nodes: **217 thesis assertions against 11 records of being
wrong** on one node, with XRP restated across 61 journal entries while the
position ran red. The store cannot tell "I believed X five times" from "X was
true five times", because nothing ever checked.

The prompt has asked for a pre-registered invalidation at two separate steps for
weeks. The live result is **5 rows, ~6 pre-registrations against ~13,000 fills**.
`docs/memory.md` records the same conclusion from the other side: reconstruction
after the fact works only on closed history, and cannot work at all on a
position that is still open — which is the only time an invalidation is any use.

So the field moved onto the order primitive. A fact the agent must go and fetch
is a fact it can skip; a field on the call it is already making is not.

## The boundary

The agent writes every number. Code holds it, checks it, and reports. Nothing
here authors a thesis, judges one, scores a setup, or can refuse or resize an
order. It is the same division as a stop price: the agent chooses the level, the
broker triggers it without an opinion.

- `setup` is the agent's own label and is **never read by code except as a
  GROUP BY key**. Evidence joins on `client_tag`, so a drifting vocabulary costs
  grouping and never data.
- `thesis_check` reports four buckets and acts on none of them. A fired
  invalidation is a fact; what it means is the agent's call.
- `own_record` states the arithmetic difference between a price the agent chose
  and a price it already traded. Buying back above your own exit is sometimes
  exactly right.

## Conditions

`{kind, params}` dicts shaped after the `intent` library — `counter`, `flag`,
`line`, `all`, `any`, `manual`, and six comparison operators — so a later move
onto that package is a persistence change rather than a redesign. Three
deliberate departures, each paid for by something that has already gone wrong:

**A missing input is `cannot_evaluate`, never a default.** intent's evaluator
coerces an absent key to the condition default (`0` for a counter), so an absent
price would satisfy `price <= 47.80` and manufacture an invalidation out of a
feed outage. Nothing here guesses a price.

**Three-valued throughout**, with Kleene composition. `all` is unmet only when a
child is genuinely unmet; an unknown child yields unknown unless the others
already decide it. "I could not tell" must never arrive as "your thesis is
fine". A type mismatch is likewise `cannot_evaluate` — a quote that arrived as a
string is a broken read, not an intact thesis.

**A `line` kind.** A trendline's level moves with time, so it is interpolated
from two points the agent chose and **extended past the second** — which is what
drawing one means. Arithmetic on its own inputs; no shape is named or detected.

### tick vs close

`basis: "tick"` reads the live price; `basis: "close"` reads the last
**completed** bar on a timeframe the agent names. A wick through a trendline is
noise; a bar close beyond it is the event — the same distinction the stop
mechanics already draw when they call a stop under the last 15-minute candle a
hair-trigger.

`last_completed_bar()` will not treat a still-forming bar as a close. That is
the same fabrication class as pairing a live trade with a `dailyBar` that had
not rolled, which this project shipped once and had to fix.

`now` is a parameter, not a wall-clock read, because it decides which bars count
as closed and a run must be reproducible.

## Model

| table | one row per |
|---|---|
| `theses` | an entry — keyed on `client_tag`, immutable |
| `thesis_events` | a mechanical transition, with the price and bar that caused it |

Keyed on `client_tag` because `positions_of_record` structurally cannot hold
this: it is PK'd on symbol and upserted, so re-entering a name overwrites the
previous thesis and closing the position loses it entirely.

`thesis_events` carries `UNIQUE (thesis_id, kind, bar_t)`, so **a given
completed bar fires a given condition at most once** — re-running the evaluator
converges instead of re-firing.

### Statuses

`open` · `invalidated` · `objective_met` · `closed` · `unfilled` · `expired`

The first three are decided live by `thesis_check`; the last three by
`settle_theses` on the memory timer, because they are only visible from the
record afterwards. `closed` means the agent exited on its own judgement — a
legitimate outcome distinct from being proven wrong, and recorded as one.
`unfilled` is first-class and never folded away.

## Capture, staged

`place_market_order`, `place_limit_order` and `place_bracket_order` accept
`invalidation`, `objective`, `setup` and `timeframe`. **`place_bracket_order`
defaults invalidation to your own `stop_loss` and objective to your own
`take_profit`**, so a bracket records where it is wrong with no extra argument.

Rollout is deliberately staged — **record, surface, then require**. Today it
records what was given and surfaces what was not; it cannot refuse an order.
Omitting an invalidation returns one *positive* line naming the field with a
bare value, never a negative example, because a weak model templates off the
last example it saw. Making it mandatory waits on measured compliance from both
nodes, because a rejected argument has wedged the local model in a retry loop
before.

`capture()` and `attach()` never raise. An order that reached the broker must
not come back as an error because a bookkeeping write failed.

## Why the agent will name a setup

`setup` stays optional — demanding a label produces garbage labels. Naming one
returns **how that name has actually resolved for you**, in the same result. That
is the entire incentive, and it costs nothing in the prompt. Not naming one
returns the setup keys already in use, so reusing a key is cheaper than
inventing one.

Success here does not require the word "wedge". A key the agent settles on and
reuses, with committed geometry and measured outcomes, is the thing worth
having; the taxonomy never was.

## Where the check lives, and why

`thesis_check` is on the **broker** MCP because that is the only process holding
a feed. The journal MCP has none and says so in its own tools — which is exactly
why `price_through` intentions were evaluated by nothing at all: the string
appears four times in the repo (the enum, a schema comment, a docstring, and a
note explaining it is not evaluated).

`check_open(broker, conn, now=...)` is parameterized so the identical code runs
from two places: the agent's own tool each cycle, and **`POST /thesis/check` on
the dashboard API**, driven by `aitrader-thesis-check.timer` every 5 minutes.
The API already owns a broker connection (client_id 80), so the timer needs none
of its own — a second connection would contend for an IBKR client id, which is
why the equity recorder reads `/status` over HTTP rather than connecting.

That is what makes a level breaking mid-sleep a recorded event at the price that
broke it, rather than something noticed on the next wake at whatever the price
is by then. Stated honestly in the unit: the catch-up after downtime evaluates
against the *current* tape. It closes the window going forward; it cannot
reconstruct one that was missed.

## Campaigns — the layer above one cycle

A thesis says why one position exists. A **campaign** says what the agent is
working toward over days to months, and a thesis is filed under one
(`theses.campaign_id`).

Before this there was no plan anywhere in the system. Every store looked
backward — the journal is what it did, transactions what filled, episodes how
things ended — and the only forward structure was a flat list of one-shot
reminders. Above the cycle sat a mandate; below it, eight steps; nothing in
between. The words "multi-day", "campaign", "goal" and "milestone" do not appear
in `BRIEF.md` at all.

**Why persistence is safe here when a theme was not.** What damaged this book
was an inherited theme: it survived sessions in prose, nothing ever tested it,
and it ran the account to 51 of 78 fills in one complex over three weeks. A
campaign differs in one specific way — `failure_json` is **NOT NULL**, and code
evaluates it every cycle whether or not the agent thinks to. It is re-won on
current numbers automatically and dies on its own terms. `campaign_open()`
refuses a campaign with no failure condition, at the constructor.

The empirical basis is this project's own history, not theory. An open-ended
pattern-mining layer produced **571 observations → 6 hypotheses → zero
resolutions** and was deleted; a claim/deadline/outcome layer resolved **23
forecasts, 14 hit and 9 miss**, and was removed only for being superseded. A
commitment that cannot die never resolves.

Conditions read `progress.*` counters and the clock — no broker needed. Some
counters are **folded in by code** from the theses filed under the campaign
(`theses_total`, `theses_invalidated`, `theses_unfilled`, …), so *"take the next
three of this setup and measure it"* completes itself with no bookkeeping.
Failure is checked before success, and both before the horizon, so a campaign
that genuinely ended on its own terms is recorded that way rather than as stale.

Every status is seeded at **zero** before real counts are overlaid: a count of
things that have not happened is 0 and code knows it, unlike a price that could
not be read.

**Two hard limits.** A campaign never filters the survey — step 3 still looks at
the whole tape every wake, and the moment a goal narrows that it has become the
screener. And reading a campaign never consumes it.

Tools: `campaign_open`, `campaigns`, `campaign_progress`, `campaign_close` on the
journal MCP. Conditions are three bare scalars (`key`, `op`, `value`), because a
weak model handles bare values and mangles nested structure.
`intentions_due()` — which reconcile already calls every cycle — also returns
campaign state, so the plan arrives with no new step and no prompt characters.

## Waking up still committed

`bin/aitrader-state` fills ccloop's `<run dir>/.ccloop/state.sh` slot, which
aitrader never shipped and which therefore injected an empty string into every
new session. A fresh session now opens with **WORKING TOWARD** (each campaign,
what would end it, its progress) then **OPEN THESES** (each with its
invalidation) — around 500 characters, at zero prompt cost.

A thesis whose last check was unreadable is flagged **LAST CHECK COULD NOT READ
IT** rather than listed as intact. Nothing is ranked or suggested; the block
says so and points at `thesis_check()` for re-verification.

## Why naming a setup pays

`setup` stays optional — demanding a label produces garbage labels. The pull is
endogenous: naming one returns, in the same order result, **how that name has
actually resolved** (`setup_stats`, including `unfilled`) **and what the agent
previously concluded about it** (lessons scoped `setup:<slug>`). Not naming one
returns the keys already in use, so reuse is cheaper than invention.

## On perception, measured

The premise that the model needed to *look* at a chart was tested and did not
hold. `tests/shape_channel_probe.py`, three cases, three arms, against the local
model: bars-only named a shape **3/3** with coordinates, the chart image 2/3,
bars-plus-pivots 3/3. Given a bare CSV it returned *"Ascending Channel — Lower
Bound: (0, 90.0) to (45, 107.5)"*.

So the zero-named-patterns finding is **not blindness** — nothing ever asked,
and nothing consumed the answer. The renderer works and is kept as a cheap
capability, but nothing rests on it; the numeric path is at least as good and is
exact. Details and caveats: memory
`shape-channel-probe-perception-was-never-the-lever`.

## Verification

| suite | covers |
|---|---|
| `tests/thesis_eval.py` | the full truth table — operators, dotted paths, line interpolation *and extension*, undefined slope, all nine two-child Kleene combinations, every route by which a missing input must fail to satisfy |
| `tests/thesis_lifecycle.py` | **the load-bearing one** — a thesis written in one process, evaluated from a **separate interpreter**, surviving a simulated feed outage as `cannot_evaluate` and firing at the right price afterwards |
| `tests/thesis_check.py` | the live path against a stub broker, including the forming-bar guard and an unreadable invalidation that must not be rescued by a readable objective |
| `tests/thesis_settle.py` | unfilled / closed / expired, convergence on a second pass, and an older episode not settling a newer thesis |
| `tests/own_record.py` | the churn case: bought 189.50, stopped out 182.10, re-entry at 191.00 compared against the **sell** |
| `tests/campaigns.py` | a goal with no failure condition refused; failure fires unprompted; failure beats success beats horizon; thesis counters fold in without bookkeeping |
| `tests/state_block.py` | the session-start block, run as a subprocess the way ccloop runs it |
| `tests/setup_calibration.py` | naming a setup returns its record and prior conclusions; omitting an invalidation surfaces it and never refuses the order |
| `tests/shape_measures.py` | the measurement primitives against hand-checkable answers |
| `tests/chart_render.py` | the renderer, and a structural boundary check on what is RETURNED |

## Design invariants (don't regress)

- **A missing input never satisfies a condition.** Every other guarantee rests
  on this one.
- **A still-forming bar is not a close.**
- **One bar fires one condition once.**
- **Failure is decided before the objective, and on its own.** An invalidation
  that could not be read is `cannot_evaluate` even when the objective evaluated
  cleanly — an unchecked stop reported as "intact" is the failure this exists to
  prevent, and it was in the first draft.
- **Nothing here acts.** No exit, no order, no resize, no refusal.
- **`setup` is only ever grouped by**, never parsed or matched against a
  vocabulary this code knows.
