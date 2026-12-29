# control — the control plane (`aitrader/control/`)

## What it is

Two tiers. The **strategy tier** is the trader, the model: it makes every
decision and writes each one down as a **task**. The **control tier** is this
package: it tests each task's conditions on every tick and, when they hold,
sends the task's order exactly as written. It decides nothing.

It exists because some trading is faster than a model turn. A small-cap break
in the pre-market fires and is gone in seconds; a model asked at that moment
answers after it. A task is the model's decision made in advance, the same
kind of object as a broker-native stop or bracket, held by our code.

| Part | Module | Lifetime |
|---|---|---|
| `aitrader-control` | `service.py`, `plane.py` | always running, where `broker.toml` has a `[control]` table |
| `control-mcp` | `mcp_server.py` | one per trader Claude session (stdio): the tools, and the blocking wait |
| client | `client.py` | used by `control-mcp` and the watchdog |

It reaches the broker only through the broker daemon's HTTP surface
(`aitrader.broker.client`: `POST /call/<tool>` and the push stream,
`docs/broker.md`), so it is the same on every backend.

## The line

One test for every line of code here: **could it ever produce a different
action than the one the trader wrote?**

- It may **withhold**, and says so every time: a condition it cannot evaluate,
  the broker's refusal, the task's own expiry.
- It never **substitutes**: no default stop, size or price, no built-in setup,
  no choice between tasks, no retry at a price the trader did not give.

What it computes is arithmetic on the trader's own numbers and a published
quote: a trailing stop is the trader's offset from the best bid since the
fill; a stop's quantity is the position; a close "0.05 through the market" is
the bid less 0.05.

`CLAUDE.md` §2 carries this as the executor test.

## Why two processes

The control thread has to outlive the trader's sessions: ccloop starts a fresh
Claude session every time a context window fills, and a stdio MCP server dies
with its session. A thread inside the MCP server would stop executing at
every relay. So the split is the broker's (`broker-mcp` + `aitrader-broker`):
a stateless stdio shim per session, a long-lived service beside it.

A long-lived MCP server over loopback HTTP was the other way to keep the
thread literally inside the MCP. Claude Code's documented behaviour ruled it
out for an unattended trader (code.claude.com/docs/en/mcp.md, env-vars.md,
read 2026-11-27): an HTTP server gets a 60 s per-request default and a
5-minute idle abort, and after the server restarts Claude Code retries for
about 31 s and then leaves it failed until someone runs `/mcp` reconnect.
With the shim, each tool call is one loopback request, so a restarted service
is simply reached by the next call.

## Configuration: `~/.config/aitrader/broker.toml`

```toml
[control]
listen    = "127.0.0.1:2497"                   # aitrader-control's HTTP API
state_dir = "~/.local/state/aitrader/control"  # control.db
```

The table's presence turns the control plane on for an instance:
`aitrader-control` refuses to start without it, and `docker/agent-run`
registers `control-mcp` with the trader only when it is there (and removes
the registration when it is not). It lives in `broker.toml` because the
control plane reads the daemon's address from the same file.

## The tools (`tools.py`)

Defined once, as the broker's are: `control-mcp` registers the signatures
with Claude, and the service binds arguments against the same ones.

| Tool | The trader says | The control plane does |
|---|---|---|
| `watch` | contract, conditions, expires | nothing at the broker; reports when the conditions hold |
| `enter` | contract, conditions, window, the exact order, optional exits | sends that order once, the first moment every condition holds; on its fill puts the exits in force |
| `manage` | contract, exits | holds those exits for the position; takes over from any task holding exits for the contract |
| `flatten` | contract, optional quantity and conditions | cancels the trader's working orders on it and closes |
| `cancel_task` | task id | stops the task; cancels an unfilled entry; leaves a position and its resting stop, and lists them (`left_working`); lists the entry whose cancel it sent apart (`cancelling`), and reports `refused` if the broker does not confirm it |
| `tasks` | (state) | every task: state, each condition with its value now or why it is not known |
| `reports` | (after id) | the history of what the control plane did |
| `wait_for_report` | a time limit | blocks until the next report, or the limit |

An order's fields carry the broker tools' own names and are passed to
`place_order` as written. The control plane calls the daemon as role
**`trader`**, so its orders read `mine: true` to the trader, and the trader's
`cancel_my_orders` and `close_position` cover them. A separate role would
have read `mine: false`, been skipped by both, and could not place an IBKR
stock bracket. Each order is tagged `order_ref = cp:<task id>:<step>` (`entry`,
`stop`, `target1`…); a closing order sent through `close_position` carries no
tag and is known by its perm id.

A report written while the trader's own call is being answered goes back in
that answer and is born delivered. The first build woke the trader at once
with the `armed` report of the task it had just set.

## Conditions and facts (`conditions.py`, `facts.py`)

A condition is `fact op value`, `op` one of `>= <= > <`; all of a task's must
hold. The value is a number or another fact (`last > vwap`). `ALIAS.fact`
reads another contract, named in the tool's `others`. Anything not read
exactly is refused when the task is set, with the reason.

| Fact | What it is |
|---|---|
| `last`, `bid`, `ask` | the tick's |
| `spread` | ask − bid |
| `volume` | the session's traded volume, as the feed counts it |
| `volume_<N>s`, `volume_<N>m` | volume now minus volume N seconds ago, to the tick; up to 60 minutes |
| `vwap` | the broker's own VWAP for the day, where its feed carries one (IBKR does; Ironbeam does not) |
| `high`, `low` | the session's, as the feed publishes them |
| `premarket_high`, `premarket_low` | the range before the regular session opened: today's 1-minute bars up to the open, then ticks |

**Three values.** A condition holds, does not hold, or **cannot be
evaluated**: no quote yet, the daemon's stream down, the broker's connection
down, a halt, delayed data, a window with too little history, a VWAP the feed
does not carry. An unknown fact is never taken as 0 and never as the last
value seen: an absent price would otherwise satisfy `last <= 3.95` and sell a
position on a feed outage. Terms combine as Kleene's AND. A task that cannot
be evaluated for 30 s is reported (`cannot_evaluate`), and again when it can
(`readable`). In between it is reported again only when the reason's text
changes, so a reason never carries a running count: a window still filling
says since when volume has been seen, not for how many seconds.

**A quiet contract is not a stale one.** What makes an instrument unreadable
is the daemon saying so, never the age of its last tick.

**IBKR's volume count steps backwards now and then** by a round lot (two of
its tick types disagreeing: 420,187 then 420,019 on SPRC, 2026-11-27), and
restarts with a session. Every change is kept; a window that would come out
negative is not known.

## A task's life (`tasks.py`, `plane.py`)

```
 armed ──conditions hold──▶ firing ──broker answers──▶ working ──first fill──▶ holding ──flat──▶ done
   │                           └── refused                 └── ended unfilled ▶ done       └─▶ closing ─▶ done
   └── expired / cancelled                                          superseded (a manage or flatten took over)
```

- **Checked when set.** Everything that needs no broker is checked in
  `tasks.build`: a task that would fail when it fires has already missed the
  moment. The contract is resolved through one `quote`, which also says
  whether the account has data for it. An `enter` on a contract the account's
  broker marks not tradable is refused, saying so: the quote can be another
  broker's (`data_backend`), and NLST was armed on one and refused by Alpaca
  a second later (2026-12-28). When that cannot be read the entry is armed.
  Nothing is filled in: a needed field that is missing is a refusal.
- **Every task can die.** `expires` is required (a `flatten` with no
  conditions fires at once and needs none).
- **An entry is sent once.** A broker refusal ends the task and is reported
  with the broker's words. Nothing else is tried.

## Where exits live

Protection rests at the broker; everything else is held here.

- **The stop** is a resting order at the broker (`STP`, or `STP LMT` with
  `stop_limit_price`), placed when the entry fills and kept at exactly the
  position's size. It protects the position if the control plane stops.
  The size is what the stop has not yet filled: a broker takes an order's
  quantity as its total, filled shares included, so a resize sends what
  the stop has filled plus the position, and a stop that is filling is
  left alone, its rest already being the position.
- **An entry still filling at a broker that takes no stop beside it** (Alpaca): after
  3 s of refusals the plane cancels the rest of the entry, so that what was bought
  gets its stop (`cut_entry`; `docs/alpaca.md`, "While an entry fills"). Where the
  stop is taken beside the open entry, the entry goes on.
- **A stop the broker does not fill** (see "The stop outside regular hours").
- **Targets** are held here unless they rest (below): when the bid (the ask, for a short) reaches a
  target, the target is due. The stop first gives up the target's shares:
  it is resized to what the targets out leave, or cancelled ("stood down")
  when they sell the whole position. Only then is a limit at the target's
  price sent. So the broker never holds more exit quantity than the
  position, and nothing depends on OCA groups, which Ironbeam lacks. A stop
  and a target that together sell more than is held are, to IBKR, a short
  sale waiting to happen. It margins the excess as one and refuses the
  target when the account cannot carry it: YAAS (1,250 at 4.80 beside a
  stop for 2,500) and PPCB (1,500 at 5.10 beside 3,000), 2026-12-15, both
  201 "Available Funds are insufficient". Its what-if on PPCB, long 1,500
  with a stop for 1,500: a further SELL 1,500 raised initial margin by
  $105,697. The fifteen targets it had accepted before were 400 shares or
  fewer.
- **Resting targets** (`[control] targets = "resting"`, Ironbeam v3). The
  owner, 2026-12-22: a target must rest at the broker, as it did on IBKR.
  - The stop is an exit on the position (`place_order` with `oca_group`):
    Ironbeam sizes it to the position and cancels it when the position is
    flat. One target for the whole position is the same kind of order, so
    either filling cancels the other, with the plane up or down.
  - Several targets are plain limits that together sell no more than is held.
    Two whole-position targets could both fill in one fast move and turn the
    position over. When the stop fills, the plane cancels them; with the
    plane down they would stay.
  - The stop goes first. No target is placed until a linked stop rests.
  - A linked stop the broker refuses is replaced at once by a plain one, and
    the task's targets are held here (below) until the next session.
  - These orders last one session. Each that ends `EXPIRED` is placed again,
    every session. One cancelled any other way is placed again once.
  - A linked exit cancelled is left alone for 5 s: the other one's fill can be
    heard after it. A linked stop refused because the account shows no such
    position is tried again, never replaced by a plain one, which could open
    a position of its own.
  - A target the broker refuses is tried every 10 minutes, 60 times.
  - A `manage` moves the linked target in place, as it does the stop, and
    cancels any other target of the task it takes over.
- **A target that does not fill** within `TARGET_LIFE_SEC` (5 s) of being
  sent is cancelled: it was sent with the market at its price, so the
  market has left it, and while it is out its shares are not under the
  stop. When it ends, what it did not sell goes back under the stop at
  once, and the target is sent again the next time the market reaches it
  (`target_ended`). A stop placed again after standing down is the plane's
  own and does not count as a stop the broker cancelled. A target the
  broker refuses, or ends `Inactive`, is not sent again.
- **The second stop price** (`protect_from`, `protect_stop`): once the quote
  has reached the first, the resting stop is moved to the second and never
  back. Both are the trader's prices: an average fill is seldom one an order
  can carry (NUAI's was 6.093). Beside a trail the better of the two holds.
- **The trail** moves the resting stop to the trader's offset from the best
  bid (ask) since the fill, never back, at most once a second. The quote and
  not the last trade: a bid is always a price an order can be placed at, a
  print can be a fraction of a tick.
- **`flatten_at`** sends one closing order through `close_position`, at
  market or a limit the trader's offset through the market. It is sent once
  and not chased. With no readable quote to price that limit from, nothing
  is sent and the trader is told: a market order was not what it wrote.
- **A stop cancelled at the broker with the position open is placed again,
  once**, or every time when the broker ended it with its session (Ironbeam
  expires `GTC` stops at each session close, status `EXPIRED`). Cancelled a
  second time it is not placed a third, and the report says the position has
  no stop. First the account is read, a second after the cancel: a program
  that closes a position cancels its stop first, and a stop put back at once
  stood beside that sale (UAMY, 2026-12-22). Shares another order is selling
  now, at market or at a limit the market is at, get no stop while it works
  (`foreign_order`); with nothing held, in two reads, the task ends; else, or
  with no answer from the broker, the stop is placed. A linked exit keeps its
  own wait.
- **A flatten that does not close the position gives it back.** Its close
  refused, or ended with shares unsold, the tasks it took over hold their exits
  again (`restored`) and a stop the close had cancelled is placed again, once a
  closing order still working is seen cancelled. What their own orders filled
  meanwhile is taken into their fills first, once: the flatten read the account
  after some of those fills and before others, and only what it had not seen
  changes the position given back. A stop that may have been cancelled is not
  resized until the broker's orders have been read.
- **`manage` moves the resting stop in place** (one `modify_order`) when the
  task it takes over holds a stop of the same kind, so there is never a gap
  and never two stops.
  A stop that a cancelled or expired task left is not taken over: it keeps the shares,
  and the report names it for the trader to cancel.
- **A refused move leaves the stop where it was.** When the broker refuses a
  change to a working stop (a price off the tick, say), the order still rests
  at its old price and the report says so; it is not reported as no stop. The
  same move is not sent again; a new stop price or position size moves it.
  Only a stop refused when first placed means the position has none.
- **A move the broker did not confirm is no refusal.** IBKR can have taken a
  change it did not confirm in time (CRML, 2026-12-23). Its open orders are read,
  and the stop is recorded and reported as they have it: moved, or
  `stop_unconfirmed`, told once, with the price it is listed at or that this is
  not known. The move then stays due and the same change to the same order is
  sent again until it is taken or refused.

### The stop outside regular hours

A stop resting at the broker is not enough for a trader who works before the
open. On the IBKR paper account a stop-limit with `outside_rth` that the
market is already through is filled only some of the time
(`tests/control_paper.py --stop-timing`, 2026-11-30, 07:08–07:22 ET, 24
stops on SPY, F and PLUG, each watched for 30 s with nothing but the broker
able to act): **8 of 24 filled**, after 0.8, 1.7, 4.7, 5.4, 5.8, 7.4, 15.0
and 28.0 s; the other 16 were still `PreSubmitted` at 30 s. A plain stop
there is not placed at the exchange until 09:30 (IBKR's warning 399). In
regular hours the same stop fills in about 2.4 s.

What decides whether one fills is not known. It is not the next trade:
stops stayed unfilled through as many as 14 changes of the last price and
13,136 shares traded at prices through them, and others filled with no
change of the last price at all. Warrior's finding that none fire
(2026-10-05, F and PLUG, 30–60 s each) was the same behaviour seen on few
enough stops to miss the ones that do.

Nothing else noticed an unfilled stop: a position fell through it with the
trader asleep on `wait_for_report`.

So the plane watches every stop as well (`through`, `stop_overdue`):

- **Through** is a trade at or beyond the stop, which is what triggers a stop
  at the broker, with the quote there too (the bid for a long, the ask for a
  short). The second half keeps a print from before the stop existed from
  counting. It is noted once for a stop price and stays noted, as a triggered
  stop stays triggered; a stop that moves is a new stop.
- **The broker goes first.** It has `STOP_GRACE_SEC` (5 s) to fill its own
  stop. A stop it is filling is left to it.
- **A stop-limit written with `outside_rth` is then sent from here**: the
  limit order a triggered stop-limit becomes, at the trader's limit (carried
  along with a trail), for the position, through `close_position`, which
  cancels the resting stop first so the two can never both fill. A fast drop
  can leave that limit resting unfilled, exactly as it would a triggered
  stop-limit at the broker; the task's `flatten_at` still closes it then.
- **Any other stop is reported (`stop_unfilled`) and nothing is sent.** A
  plain stop becomes a market order, for which the trader gave no price, and
  a market order does not work outside regular hours. A stop-limit without
  `outside_rth` was written for regular hours; sent before the open it would
  wait there and sell at the bell whatever the price had done since.

It keys on what the broker did, not on the clock or the account: no session
calendar is read, and the rule is the same wherever the stop goes unfilled.
Where the broker's stops work, the plane never acts.

A task's position is the fills of its own orders (for `manage`, the account's
position when it was set). A fill on the contract from anything else is
reported once an order (`foreign_fill`) and has the account read, as every
reconnect does: when less is held than the task's exits are for, they follow it
down. Nothing is worked out from the fill itself, which can be of shares the
task never held. The trader changes a managed position through `manage`,
`flatten` or `cancel_task`.

## The control thread (`plane.py`)

One thread is the only writer of task state. Everything arrives on one
queue: the trader's commands, the daemon's stream events, the answers to
broker calls, the stream going up or down.

- **Woken by change.** A tick re-tests only the tasks that read that
  instrument. A once-a-second pass covers what no event announces: a window
  opening, an expiry, a flatten time.
- **Broker calls run on workers**, one in flight per task. A call can take
  seconds to be acknowledged (IBKR's `modify_order` waits up to 8 s for its
  echo, then asks IBKR for its open orders), and other tasks keep being tested meanwhile.
- **The stream is faster than the call.** A fill often arrives before the
  call that placed its order has answered (on paper, the entry's fill 19 ms
  before `place_order` returned). Fills are matched by tag; a fill with no
  tag yet (a `close_position` order) waits and is matched when the call
  answers with the perm id.
- **A call with no answer is looked up**, by tag in `open_orders`, before
  anything is concluded. The order is never sent a second time.
- **After every (re)connect of the stream, and at start, the account is read
  again** (`open_orders`, `completed_orders`, `executions`): the stream
  replays nothing. A task whose order was on its way when the plane stopped,
  and that the broker does not have, is reported refused and not sent again.

## Reports and the wait

Every step of a task is a row in `control.db`'s `reports`: `armed`, `fired`,
`placed`, `filled`, `stop_moved`, `stop_replaced`, `stop_unfilled`, `stop_unconfirmed`, `target_ended`, `refused`,
`cannot_evaluate`, `readable`, `foreign_fill`, `foreign_order`, `restored`, `expired`, `superseded`,
`cancelled`, `done`. Each carries the quote at that moment.

**Alerts.** Another service of the instance can have something to tell the
trader: `POST /alert {"source", "text", "data"}` (`control/client.py`
`alert()`). It is kept as a report of kind `alert` with no task, and handed
over like any other. It comes in here because the trader can sleep in one
call at a time: waiting on a second server for alerts would leave it deaf to
its own orders. The control plane does nothing with an alert, and ranks and
filters none: what is worth waking the trader for is the sender's to decide,
and what to do about it the trader's. Every report handed over by a wait
carries `age_seconds`, since one written while the trader was busy waits for
its next wait. First used by the small-cap trader's bell (2026-12-18).

**The owner's Sell.** `POST /sell {"contract"}` is the dashboard's button: a
`flatten` of the whole position, sent as the trader's own, so its exits stand
down first and the trade closes in every record. The trader is told by an
alert from `dashboard`. Outside regular hours a stock is sold at a limit 2%
through the quote: a market order would wait for the open with its stop
already cancelled. The session is the exchange's calendar's, early closes
included. When the market leaves that limit it is sent again at the quote of
the moment, every 5 seconds at most, until it is filled. It is not one of the trader's tools.

`wait_for_report` is the trader's sleep while tasks are in force. It is
answered in `control-mcp`, as `broker-mcp` answers its waits: one tool call
that long-polls the service for a report not yet delivered, pings progress to
Claude Code every 60 s, and returns at the first report or at the limit.
Delivery is tracked in the database, so a report raised between two sessions
is handed to the next. If the service is unreachable for 90 s the wait ends
with an error: a trader asleep on a dead control plane would be waiting for
reports that cannot come.

A report the trader read with `reports` is delivered too, and does not end
its next wait. `control-mcp` marks exactly the rows it handed over, by id: an
undelivered report older than the `after` the trader gave still wakes it. The
service marks nothing when it is read, so any other reader (the dashboard, the
memory service, a script) leaves the trader's reports as they were.

## Database: `<state_dir>/control.db`

`aitrader-control` is its only writer.

- **`tasks`**: one row per task; `body` is the whole task as JSON (what the
  trader wrote and what has happened to it since).
- **`reports`**: what the control plane did, in order, and whether each has
  been delivered.

## The watchdog

Where `[control]` is configured, `aitrader-watchdog` also checks that the
control plane answers, that its thread is alive and that it has the broker's
stream. Down, it executes no task; only orders resting at the broker work.

## Proving it

- `tests/control_offline.py`: the grammar and its refusals, three-valued
  evaluation, a task's checks when set. The facts are replayed on a recording
  of the daemon's real stream (`tests/data/ticks-*.jsonl`, written by
  `tests/control_record.py`) and compared with the recording itself.
- `tests/control_paper.py`: end to end on a paper Gateway, with a broker
  daemon and an `aitrader-control` of its own in a temporary home.
  `--fill` and `--more` trade one or two shares and close them; `--shim`
  speaks to `control-mcp` over stdio as Claude Code does; `--stop-through`
  holds a stop the market is already through, in any session, and says
  whether the broker filled it or the plane had to (`--cases` picks among a
  long stop-limit, a plain stop, a short's buy stop-limit, a trailing
  stop-limit traded back through, and a stop-limit whose limit cannot fill
  so the task's `flatten_at` must take over); `--stop-timing N` times the
  broker alone on N such stops, with the tape while each rests.

There is no simulated broker. Order paths are proved on the paper account.

## Open

- **Not yet run on Ironbeam.** Everything above was proved on IBKR paper.
  The Ironbeam backend's `watch` is checked offline only.
- **Partial fills** are written for and not yet seen: every paper run was
  one or two shares filled in one piece. A short's stop has been seen both
  ways (the broker filling it, and its buy limit sent from here), pre-market
  only.
- **A trailing stop the broker leaves unfilled.** The trail has been traded
  through three times pre-market and the broker filled it each time; the
  plane sending a trailed stop's limit is not yet seen.
- **A stop on a live account outside regular hours.** Every measurement is
  the paper account's, where IBKR simulates stops. Whether a live account's
  stop-limit with `outside_rth` triggers before the open is not known; the
  plane's rule does not depend on the answer.
- **The wait through a real Claude session** (over 30 minutes, returned in
  place, a report ending it early). The shim is proved over stdio with an MCP
  client; the client-side limits it must survive are Claude Code's.
- **Account-level facts** (a position's P&L, net liquidation) are not facts
  a condition can test.
