# memory — the traders' memory of what happened (aimemory)

## What it is

Each trader instance (futures `~/aitrader`, small caps `~/smallcaps`) keeps an
aimemory store of what actually happened to it: fills, closed trades and
their results, orders the broker refused, conditions the control plane could
not act on, outages, and what the owner typed into its session. Code writes
it; the trader never does. When the trader looks at an instrument, the
memories that bear on it are put in front of it.

aimemory (`/src/aimemory`, `docs/embedding.md` there) is used as a library,
the way an app that writes its own prompts uses it: aitrader decides what to
write, what to search with, and where the block goes. Not the proxy: the
trader's prompt is Claude Code's, and nothing sits between it and its model.

This is designed for traders that are Claude Code sessions under ccloop. The
delivery and the labelling below are Claude Code hooks.

## The pieces

| Part | Where | What |
|---|---|---|
| `aitrader-memory` | its own service in each instance (`aitrader/memory/service.py`) | the one process that opens the store: writes what happened (`writer.py`, `facts.py`), answers the hooks, labels replies (`transcript.py`) |
| hook client | `aitrader-memory-hook` (`hook.py`), run by Claude Code in the trader's container | one HTTP call to the service per firing, a 3 s timeout (6 s at the gate); on any failure it prints nothing and exits 0, and a held call goes through |
| store | `<home>/.local/state/aitrader/memory/memory.db` | one file per instance, inside its home; two instances never share one |

Turned on per instance by a `[memory]` table in `broker.toml` (`listen`, a
port of its own per instance; `state_dir`). Without it the service refuses to
start and `docker/agent-run` registers no hooks; with it, agent-run writes
the hooks (PreToolUse for the gate, PostToolUse, UserPromptSubmit) into the trader's `~/.claude/settings.json` on every start
(after ccenv's install rewrites that file) and takes them out when the table
goes. The library is the `memory` extra (`aitrader[memory]`, in `all`).

Why a service and not the library in each process: a hook is a new process on
every firing, and aimemory's embedder takes about 9 s to load. Why not the
broker daemon: the daemon owns the broker connections and must never stop or
slow for anything else; memory is a reader of what the daemon records.

The service reads; it never calls the broker or the control plane to act,
and a stopped or broken memory service changes nothing about trading: the
hooks inject nothing and the trader goes on.

aimemory comes into the image from `git+https://github.com/sshoecraft/aimemory`
at its newest commit (the owner's ruling: no version cap). Its embedder's
model cache is in the home (`FASTEMBED_CACHE_PATH` under
`<home>/.cache/aimemory`), so a container rebuild does not download it again.
Services run from the image, never from `/src`.

## What is written, by what, and when

All of it by `aitrader-memory`, from the instance's own records, read-only:
`broker.db` (fills, orders, the action log) and `control.db` (the control
plane's reports), each read from a cursor kept in the service's state, every
few seconds. Reading the databases rather than the push stream means a
restart misses nothing: the cursor resumes where it stopped, and
`observed_at` is always the event's own time, so late writing never changes
what a memory says or when.

Every row: `kind="event"`, `attribution="observed"`, `observed_at` = the
event's time, text with absolute times only (UTC, to the minute), the
instrument named by its symbol and expiry. No account id, and no word that
says which kind of account it is: the text is built from fields the daemon
has already scrubbed, and from nothing else.

| Event | Source | Example text |
|---|---|---|
| a fill | `account_fills` | `Bought 2 MNQZ26 (MNQ) at 26600 (2026-12-08 02:09:23 UTC).` (to the second; a second or later fill of one order says `, fill 2 of the order`, since aimemory keeps identical lines as one row) |
| a trade closed (the position back to flat) | `account_fills`, the closing fill | `Closed a short of 2 MNQZ26 (MNQ): opened 2026-12-07 13:45 UTC at 26591.375, closed 2026-12-08 02:09 UTC at 26600, held 12 h 23 min; realized -38.66 USD net of commissions.` |
| an order the broker rejected | the action log's `order_status` with status `Inactive`, in the broker's words where it gave any | `The broker rejected an order to sell 1 6JZ26 STP stop 0.0062195 (2026-12-01 23:02 UTC): Exchange Trading Pause.` |
| the control plane withheld | `control.db` reports `refused`, `cannot_evaluate`, `expired`, `foreign_fill`, the plane's own sentence (a raw order dump it appends is left off) | `Control plane, 2026-12-14 14:12 UTC: task 247 expired without acting: watch XLAB: report when bid >= 2.66 and spread <= 0.035 and volume_30s >= 90000 until 09:12 ET.` |
| an outage | the action log's `connection` events, down then up | `The broker connection was down from 2026-12-14 05:45:04 UTC to 2026-12-14 05:45:34 UTC (30 s).` |
| what the owner typed | the `UserPromptSubmit` hook (not ccloop's own `begin` / `continue`) | the owner's words verbatim (`kind="utterance"`, `attribution="user"`) |

Broker words that name the kind of account are neutralized in the text (IBKR's
"No market data during competing live session" is kept as "competing
session"); the fact stays.

Two changing facts are kept under a key. One is each contract root's running
record, `record:<root>` — `MES: 9 trades closed since 2026-11-23, 4 with a
gain, 5 with a loss, net realized -212.40 USD.` It is arithmetic on the fills;
it ranks nothing against anything. A trade that came out at $0 is neither: it
is counted apart (`1 with neither`), said only where there is one. The other is a closed trade's line,
`trade:<its last fill's exec_id>`: IBKR's P&L comes after the fill, so a trade
can be closed before its result is known. Its line is then written without
one, and the trade is kept in the writer's state (`waiting`). Once every fill
that closed it has a P&L, the line with the result replaces the first, and
the outcome and the record are written. A trade whose P&L never comes keeps
its line without one and is not counted in the record.

## The episode

One episode per trade: a position in one contract from flat back to flat.
Its id is `trade:<instrument_id>:<n>`, n counting that instrument's trades. A
fill that flips the position closes one episode and opens the next.

- Every hold at the gate on an instrument passes that instrument's open
  episode; while it is flat, the next one's number, so what the trader was
  shown before it opened a trade belongs to that trade.
- When the position goes flat the service writes the closed-trade event and,
  once its P&L is known, records the outcome: `success` when the trade's realized P&L, net of
  commissions, is above zero, `failure` when it is below; the evidence is the
  closed-trade text. A trade that came out at $0 is given no outcome.
- The order tags (`order_ref`, the control plane's `cp:<task>:<step>`) are
  kept in the event's data, never in its text: they are the trader's own
  words, and aimemory stores no model-written text.

## Where memory speaks: only at the gate

Measured in a ccloop session (`tests/hook_events_probe.py`, Claude Code
2.1.346 and 2.1.332): `PreToolUse` and `PostToolUse` fire on every MCP call,
`PostToolUse` fires when a blocking wait returns (150 s and 1,900 s), and
`additionalContext` a hook returns reaches the model.

Memory says nothing at a read. Until 2.23.0, `PostToolUse` pushed a block
after every read of an instrument (bars, quote, news, depth, contract
details, the control calls). That was memory beside the trader: 33 blocks
in 90 minutes on 2026-12-16, none named, and a read is not a decision. The
trader reads dozens of stocks to enter one. Now `PostToolUse` fires only on
`bars` and `quote` (`hook.MATCHER`). It prints nothing: what the read tells
of the stock's situation (its price, its gap over the prior close) is
observed and kept for the gate's next hold on that stock.

The main store's memories of a stock are recalled only at a hold, and only
those that name it (its symbol or local symbol as a whole word), with the
owner's words, which name none (aimemory's `mentions` and
`mention_exempt_kinds`, 0.18.0). Outages name no stock and are dropped.

## The gate: memory in the path of a decision

A read is not a decision. Beside the trader, memory guessed when it was
deciding (a watch had fired, an entry was armed, a position was held) and
missed whenever it decided another way. On SKIL and FRVO (2026-12-16), the
closest past trade reached it after the fill. Even when it spoke, its block
was one more among the session's reads (33 in 90 minutes that day, none
named). The owner judged that the wrong design and asked for memory in the
trader's path.

Every entry and every stop change the trader makes goes through the control
plane's `enter` or `manage`. So `PreToolUse` on those two
(`hook.GATE_MATCHER`) asks the service's `POST /gate`:

- **Held once.** The first such call on a stock in a session comes back
  denied (`permissionDecision: "deny"`). Its reason is the trader's memory
  of that decision:
  - **Its trades in this stock.** Its closed trades in the stock are
    counted (n, won, net), and the newest 5 are given in its own words (the
    experience), or as their numbers where no words were kept. They are
    shown, not searched: a search for the closest trade need not return the
    same stock, and SKIL was traded three times on 2026-12-16.
  - **For an entry:** the stock's situation records and its records by how
    it enters. **For a stop change:** how moving its stop by hand has gone
    for it.
  - **The 3 closest of its other past trades,** by search, in its own words,
    with the stock's own trades left out. One was too few: the trades read
    alike to the embedder, and at SKIL's entry the one shown was LIDR's, not
    NWGL's, whose lesson bore on it. **For a stop change** the trades whose
    stop it moved by hand come first, those entered most like this one before
    others, and the search fills what they leave of the 3.
  - **A review, or its own words at a hold, is printed once.** Said again
    under another trade, it points to the first. Its words at a hold are quoted
    in two places, the experience of the trade the hold led to and the history
    of each trade shown at it; whichever comes first in the text prints them.
  - **What else the main store holds of the stock:** the broker's refusals,
    the control plane's reports, the owner's words.
  - **Then the steps:** name what applies, and call again as it was,
    changed or not at all.
  - Every line is shown at every hold: at the decision, the whole record is
    what it decides on.
- **Then through.** For 10 minutes a call of the same kind on that stock in
  that session goes straight through. That covers the call made again and a
  replacement soon after. A new session is held again.
- **Cover for unprotected shares is not held.** A `manage` call goes through
  at once, and its memory is not shown, in two cases:
  - the position has no stop at the broker and the call gives one
    (`stop_loss` or `trail`);
  - its `stop_loss` is the price of the stop resting there, and that stop
    covers less than is held.
  - Why: NUAI, 2026-12-23. An add-on filled 3,200 shares, the only stop
    covered the 274 held before, and the call putting the same stop under all
    of them was held for 5 s.
  - What is held and what rests is read from `broker.db`: the recorder's last
    read (`live_state`, up to 30 s old), with the fills and orders the action
    log has had since. When that read failed or is over 90 s old, the call is
    held.
  - Each is a line in `let_through.jsonl` (the call, the stock, the time and
    why), and `/health` counts them (`gate_let_through`).
  - It opens no 10 minutes: the next stop change is held.
- **Never in the way of an exit, or of trading.** `flatten` is not held. A
  hook that fails, times out (6 s), or finds the service down prints
  nothing, and the call goes through. Nothing here decides the trade.
- **Which stock.** The call names it as the trader wrote it (`{"symbol":
  "FRVO"}`, or an instrument id). It is resolved against the broker's
  instruments, a stock first.
- **Measured** (`tests/gate_deny_probe.py`, Claude Code 2.1.346 under
  bypassPermissions, as ccloop runs the trader):
  - the held call is not made;
  - the model is handed the reason and calls again;
  - the second call goes through;
  - the transcript records the held call as a `tool_result` with
    `is_error: true`, reading "PreToolUse:<tool> hook error: <reason>". The
    trader's prompt tells it a hold is its memory, not a fault.

The cost is one model turn per held decision. Most entries are armed tasks
whose conditions fire later, so the turn rarely stands between a decision
and its fill.

## Situations: the record by situation

Remembering what happened is half of learning; the other half is seeing,
before the next decision, how decisions like it turned out. Where the app
defines its trader's situations (`[memory] situations = "<module>"`, for the
small-cap trader `aitrader_smallcaps.situations`), the service keeps the
trader's record of closed trades in each one and shows it at the moment of
the next entry (`situations.py`).

- **Counted from when the system was what it is** (`[memory] count_from`,
  an ISO time with its offset; unset, every trade counts). The trader's
  record counts only the closed trades opened at or after it: its records
  by situation, its stop-move counts, and its trades in a stock at the gate.
  What a trader did before a fundamental change to its system says nothing
  of how it trades now. smallcaps counts from 2026-12-16 14:38 EST, the
  restart with its trades kept in its own words and the review loop
  running; before that it had no memory, no reflection, no review (the
  owner, 2026-12-17). Nothing is deleted: the trades before stay in the
  account's fills, and their experiences, already written, can still be
  recalled at the gate. It is a setting, not code, so moving it is a line
  in `broker.toml`.

- **What a situation is belongs to the app**: what was known when an entry
  was set (the small-cap trader's: when in the day, how far over the prior
  close, how far over the low of the 30 minutes before, how it entered, its
  stop distance, its share price). It is trading knowledge and differs by
  market, so it is not in the base. Only what was known at the entry may
  define one: how a trade ended describes the trade, and "closed by its stop:
  0 won" is true by definition.
- **Per trader.** The module says who made the decisions when (Codex, then
  Opus); one trader's record says nothing about another's, so every record is
  kept per trader and the block shows the current one's.
- **Counted by code, kept in aimemory.** Every 30 s, when the trader's fills
  have changed, every record is recounted from `broker.db`'s fills (a round
  trip from flat to flat, IBKR's realized P&L net of commissions) and
  `control.db`'s tasks. Each record that changed is written as a keyed fact,
  `situation:<trader>:<feature>=<value>`, attribution `observed`, with
  `observed_at` the close of the newest trade it counts: aimemory keeps an
  older value as history and never lets it replace a newer one. A trade's
  features are computed once, the bars for them asked of the broker daemon
  as the dashboard, and kept in `<state_dir>/situations.json`; if the store
  is replaced, every record is written to it again.
- **Counted again at every hold** (`recount()`), from the fills as they are
  then, asking the broker nothing: a trade that closed seconds before is in
  the counts, without the features that need bars until those are read. The
  trader often decides within a minute of a close, and on 2026-12-23 two holds
  on MDXG left out the trades that had closed 65 s and 50 s before. A closed
  trade whose P&L the broker has not given yet cannot be counted: the hold
  names it first, and says it is not in the counts.
- **Paced.** The login's ~60 historical requests per 10 minutes are the
  trader's too: the bars are asked under a budget of their own, 6 per 10
  minutes in the regular session and 30 outside it. A trade not yet asked
  for, or whose bars failed, is counted without the features that need them
  and asked again on a later pass, at most three times; a first count of a
  long history is spread over the hours the budget allows. Daily bars are the
  regular session's, as a quote's prior close is; the run before an entry
  ends at the minute before it.
- **Shown at the entry, at the gate.** The stock's situation now is what
  its reads told:
  - A quote gives its phase of the day, its gap over the prior close and its
    price band. A quote's situation stands for 15 minutes.
  - A live bars read (no `end` asked) stands for the quote it implies: its
    last bar's close is the price, and the prior close is the one the day's
    quotes gave, or else daily bars read for regular hours. Daily bars read
    without `use_rth` end on the after-hours price, which is not the prior
    close: they give none. A past window tells nothing of now.
  - Read only by bars, FRVO was in no situation but its phase before its
    2026-12-16 14:39 ET entry.
  - When its enter call is held, the trader's record in that situation is
    shown, every line.
  - A record over fewer than ten trades says it is too few to be a finding.
- **And its record by how it enters.** The features no read can tell of a
  stock (for the small-cap trader: how it entered, its stop's distance, how
  far the stock had run over the low of the 30 minutes before) are decided
  by the entry the trader writes, so they are in no stock's situation. Beside
  the stock's records, every value of each is shown, under its own heading:
  the trader sets one way of entering against another before it writes one. Which features those are is learned
  from the reads (every feature a read has given a stock is the stock's), so
  none is shown before the first read that tells them. Before this, the
  records of how it entered reached it at no read: FRVO-20261216165001 was
  entered on a break by a control task when that record stood at 10 trades,
  2 won, -$1,835.92, against 20 with a resting buy-stop at +$6.74
  (`tests/memory_situations_probe.py`).

## Experiences: each trade in the trader's own words

Facts by ticker bring a trade back only when the same stock is read again,
and the record by situation counts outcomes without saying why one was lost.
Neither carried NWGL's lesson to SKIL. On 2026-12-15 the trader wrote, after
a stop inside the noise, "on a name swinging 0.4 in 3 seconds a 5% stop is
inside the noise". On 2026-12-16, in the same never-compacted session, it
set a stop inside swings it had just measured on SKIL and lost $468. The
lesson was in its context, 19 hours back, and nothing brought it forward.
A trader learns from experience, not from a rule written per mistake (the
owner, 2026-12-16), so the service keeps each closed trade as one
(`experiences.py`), where the app defines situations:

- **What one holds.** The trade (entry, first stop and its distance, exit,
  P&L, the reason it gave the entry task), what the trader wrote naming the
  stock in the 20 minutes before its entry ("what you saw"), its lesson
  after the close (the note it saved, from its "Why" on; else what it wrote
  until its next entry or 30 minutes: the sentences that name the stock and
  those that follow one, up to a sentence that names another stock), and the
  situation's words. A note
  whose description or name names this stock before any other traded one is
  read for three days, past an entry on another stock, until this stock is
  entered again: the trader writes its notes when it is free. A trade with no
  note of its own is given the one written after the next trade in its stock
  closed when that note gives this trade's result, and says so. A note about another trade that only mentions this
  stock is never its lesson: the lines that name it are shown as said in
  passing. Nor is a note of the owner's rule, whose lines are shown the same
  way: one tagged `owner-rule`, or of type `feedback` with no traded stock in
  its description or name (the trader has saved its own lesson on a trade as
  `feedback` too, under the stock's name). (XE's
  of 2026-12-21, saved 24 minutes after its close, was lost to an entry on
  SANA in between, until 2.30.6.) Of several
  notes in that time it keeps the one about this trade, by the note's
  description and name: one where either names the stock and no other traded
  stock; else one that names it there before any other, or names no traded
  stock there; else one that names it there after another (a note for several
  trades); else one that only mentions it in its body. Of equals, the last.
  (JUNS's trade of 2026-12-18 carried the note on CABO's, saved 24 minutes
  after its own, until 2.30.3; AIIO's of 2026-12-23 one on three trades that
  listed it first, saved two hours after its own, until 2.34.14.) Its words
  come from its own transcripts, its thinking included (it often judges a
  closed trade only there), read by time; the numbers from the fills
  and the control plane's tasks. Written once a trade's review window has
  passed, for the current decision-maker's trades only. A trade with no
  words of the trader's own is not written.
- **Where.** A store of its own (`<state_dir>/experience.db`, identity
  `experience`), attributed `agent`, keyed `experience:<trade id>`, so a
  search there returns only experiences and the block marks them as the
  trader's, not the owner's.
- **Short.** Every experience reads alike to the embedder: against SKIL's
  cue they scored 0.73-0.83. Written long, with the session's narration,
  three filled a block and NWGL's ranked fifth; written as the trade, what
  it saw and its lesson, four fit and NWGL's ranked second.
- **Shown at its decisions only, at the gate.** Shown at every read, four a
  block, the experiences reached the trader 33 times in 90 minutes
  (2026-12-16, 11:07-12:37 EST), 15 past trades over and over, and it named
  none of them; it named the one short count it was shown ("under $2, where
  my record is weak"). And a read is not when it decides. So an experience is
  shown only when an enter or manage call is held (the gate, above): the
  one past trade closest to it, searched with its own sentences about the
  stock from the last 30 minutes and the stock's situation, not its ticker,
  beside the count of how that decision has gone for it (its entries by how
  it entered; its trades by how it moved its stop by hand: never, raised
  while still under the entry, raised only to the entry or past it).
- **Counted by the decision, not by how the trade ended.** "Stopped at a
  stop raised under the entry: 6, 0 won" is true by definition. Counted by
  the decision, the trades where it raised its stop while still under the
  entry stood at 10, 6 won, +$471.66 at FRVO-20261216165001's raise, and
  those where it never moved its stop at 18, 4 won, -$3,256.85.
- **Proved on the live record** (`tests/memory_experiences_probe.py`): at
  FRVO's stop raise the block holds the count of stops raised under the
  entry; at SKIL-20261216145515's entry, its entries by how it entered. The
  one closest trade is printed, not asserted: recall separates the trader's
  trades weakly (cosines 0.73-0.83), and at SKIL it is LIDR-20261216130339,
  not NWGL-20261215195007's lesson.
- **The gate, on the live record** (`tests/memory_decisions_probe.py`):
  FRVO-20261216194402's recorded enter call is held with its earlier FRVO
  trades (counted, in its own words), FRVO's situation records, its records
  by how it enters and its closest other trades, and goes through when made
  again; its manage call is held with how moving its stop
  has gone; a flatten never is; the reads before the entry told FRVO's
  price and gap.

## What learning takes, and where each part is

The owner, 2026-12-17: the one goal is a system that learns from its
mistakes, and it does not matter what it trades. A system learns only if each
of these holds, and the chain breaks at any missing link:

| # | It must | Here |
|---|---|---|
| 1 | record the truth | the broker's fills and the control plane's tasks (the writer) |
| 2 | record the decision with its context | the transcript; "what you saw" and what it wrote at the hold, in each experience |
| 3 | tie the outcome to the decision | a trip, its tasks, and the hold before it |
| 4 | judge the decision, not the outcome | hindsight measured by code, and the review loop's verdicts (below) |
| 5 | turn the mistake into a lesson | the trader's own words after a close |
| 6 | keep it | the experiences, keyed per trip; counts from `count_from` |
| 7 | recognise the situation again | its trades in the stock, those in the same situation, the closest by search |
| 8 | bring the lesson to the decision | the gate |
| 9 | act on it | the hold's steps; measured, not forced |
| 10 | measure whether it worked | the app's review loop counts repeated mistakes per trade |
| 11 | revise what it knows | each lesson's history and its reviews, shown with it (below) |

## Hindsight: what the price did, measured by code

A trader reads a trade by how it ended. Hindsight puts what the price did
beside it, as facts:
- Once the 30 minutes after a trip's exit have passed, one bars request
  under the situations' budget covers the trip from 30 minutes before its
  entry to 30 minutes after its exit. The bar size is the finest that keeps
  the window under 480 bars.
- One or two more requests read 5-second bars where the entry and the exit
  fall, so that only what traded between the two fills counts as while held,
  and what came right after the exit counts as after it. The bar a fill falls
  in holds prices from both sides of it, and counts as neither. The entry and
  exit prices always count as held. The line says how long that bar is: 5
  seconds, or the whole 1-minute bar (a longer one for a long trade) where the
  backend has no 5-second bars (Ironbeam, TradeStation, Alpaca) or they failed
  on all three tries.
- It is kept once got. When how it is measured changes (`HINDSIGHT_VERSION`),
  every trip's is measured again.
- The experience gains a line with:
  - the best and worst price while held, for its side;
  - the range in the 30 minutes after the exit;
  - from 1-minute bars only, the widest bar range in the 30 minutes before
    the entry, beside the first stop's distance.
- It holds no verdict. A stop inside that range is the trader's to see.
- The contract comes from the app's optional `bars_contract(trip)`. Without
  it, the bars are asked for by the trip's symbol. A futures trip is named by
  its root, which resolves to the front month, not the month traded.
- A miss never delays the experience: it is written without the line, and the
  bars are asked again on later passes, at most three times. When they
  arrive, the experience is written again under its key.

## The review in memory

The app's review loop judges each decision by what was known when it was
made and against the trader's own earlier lessons. The owner ruled,
2026-12-17, that this judgment reaches the trader's memory: the trader cannot
judge its own decisions apart from how they ended. OCC's second trade, a
re-entry, made +$779.89 and left the lesson "re-entering the same name after
a winning exit is fine".

- **The route.** `POST /review` takes one verdict or a list:
  `{"trade", "decision", "at", "verdict", "lessons": [{"from", "lesson",
  "outcome"}], "repeated", "contradicts"}`.
- **Where it is kept.** Each verdict is kept once, in a store of its own
  (`review.db`, identity `review`, attribution `external`, keyed
  `review:<trade>:<decision>:<at>`) and in `reviews.json`.
- **Idempotent.** A verdict posted again as it is writes nothing, so an app
  posts its whole ledger every time (smallcaps: `scripts/loop_verdicts.py`).
- **Labelled.** It is shown under the trade it judged, wherever that trade is
  shown at a hold: "The review of it (the review loop's verdict, not your
  words): ...". The lessons it quotes are printed whole.
- **Never in the trader's own words.** It is never written into an
  experience. The experiences store holds only the trader's own words and the
  trade's numbers.

## Passes: what the trader turned down

A trade leaves a record and a stock turned down leaves none, so a lesson that
says "don't" collects evidence only when it is broken: followed, it stays
right for ever, and the trader grows more cautious whether that pays or not.

- **What is kept.** The app's daily audit posts each stock the trader turned
  down to `POST /pass`: its words, its reasons, the review's verdict, what
  buying there would have paid, and the features that say what kind of stock
  it was. Stocks it bought are posted with the same features and their P&L. Kept by id in `passes.json`, and each
  pass in the review store (`pass:<id>`, attribution `external`).
- **Judged on what was known.** That a stock ran does not make the pass a
  mistake (the owner, 2026-12-18). The app writes the verdict before it reads
  the outcome; the outcome goes only into the count.
- **Shown where a pass is decided.** The gate holds enter and manage calls,
  and a pass is neither. So whatever tells the trader of a stock asks
  `POST /passes/like` with the stock's features and carries the answer: for
  the small-cap trader, the bell's alert. At an entry's hold it is also shown
  its earlier passes on that stock.
- **Its buys beside them.** The count sets its passes against its buys. The buys
  are the closed trades its record counts, the same ones a hold counts, where
  they carry the features asked; the audit's own buys stand in where they do
  not. Each count says since what day it runs, since the audit began later than
  the record.
- **A count, not a story.** The line is the count over every stock alike, with
  "too few to be a finding" under ten. One pass follows it whole, the last, on
  the same stock when there is one; whichever it is, it was not picked for
  how it ended.
- **What makes stocks alike is the app's**, as situations are.

## A lesson's history

A lesson that only accumulates eventually teaches the wrong thing, so every
past trade shown carries how it has fared since it was written.

- **Each hold is kept** in `holds.json`: the stock, the call, the time, the
  session, the transcript and every past trade it showed.
- **What the trader wrote at the hold.** Once it has moved on (its next wait,
  or ten calls), what it wrote after the hold is read from the transcript.
  - It goes into the experience of the trade the call led to: "At the hold
    before it you wrote ...". The sentences quoted there are left out of "what
    you saw", which reads the same minutes.
  - That is the decision with its context, and how the trader read its
    lessons (OCC's second trade named NWGL's).
- **Under each past trade at a later hold:**
  - how many of the trader's decisions it was in front of since;
  - at those on other stocks, how many named it;
  - what the reviews of those decisions say the trader did with its lesson:
    followed, broke, misread;
  - the net P&L where it followed it and where it went against it, each later
    trade once, however many of its decisions it was shown at;
  - the last time it was shown, what the trader wrote then, how that trade
    went, and the review of that decision: an entry's for an entry, a stop
    change's for that stop change, none where it has none.
- **Revising stays the trader's.** Code counts and the reviewer judges. The
  trader rewrites its reading in its own words, and memory keeps that as its
  next experience, newer than the lesson it revises.

## Recognition by situation

The stock's own trades are shown, not searched. The others came only from a
search whose scores barely separate them (0.73-0.83). So at an entry hold:

- **Up to two by situation.** Up to two of the trader's other past trades are
  shown whose entry features match the most of what is known of the stock
  now. Only features known both now and for the trade are compared, and at
  least min(2, those known now) must match. That is generic: whatever
  features the app's reads tell. Under each trade is what it shares with the
  stock now; the heading names no feature, since two trades can share
  different ones.
- **The enter call's own features.** The app's optional
  `features_of_call(tool_input)` adds what the enter call itself tells (the
  side; how it enters), which no read can.
- **Then the closest three by search.** The search brings the three closest
  of the rest.

## How replies are labelled

`aitrader-memory` labels after the fact, from the transcript, never inside a
hook. For each hold it keeps the request id of the experiences it showed,
the transcript path and the held call. Once the trader has moved on (its next wait,
or ten tool calls later), the service reads that span of the transcript and
calls

    reply(request_id, text, present=<the transcript before the block, without the block>,
          tool_args=[<the arguments of each tool call in the span>])

`text` is the trader's own text in the span. `present` for `reply` is not
the `present` given to `context`: that one is the whole context, block
included, so that nothing is shown twice; this one leaves the block out, or
every memory's words would count as already shown and nothing could ever be
labelled used (the defect smartbot shipped: 15 labels in 4,222 requests).

Then `feedback()`, from the trader's words at the hold with its thinking
included: a recalled trade whose stock they name is used, the others shown are
not, and one in the held stock is left out, since its ticker is written
anyway. The reply alone never labelled one used in 115: the trader answers
most holds in its thinking and names a trade by its ticker, and `reply()`
looks for several rare words of the memory. Words that name none say nothing.

The reranker this trains is unproven on real traffic anywhere (aimemory's own
note; smartbot has not yet shown one promoted). Until one is promoted the
block is similarity order, and that is all this design relies on.

## Whose trades they are

`fills.py` reads the trader's fills for everything that counts its trades. A
position it opened can be closed by another program of the account, the
dashboard's Sell first of all: such a fill counts as the trade's close, up to
what the trader held, marked `closed_elsewhere` so that the exit is not judged
as the trader's. Read by client id alone the trade never closed, and the next
ones in the stock were added to it.

## What is deliberately not written

- **State the trader reads every wake**: positions, open orders, account
  values, quotes, bars. The broker is the truth for them; a stored copy is the
  same or stale.
- **The trader's words outside its experiences.** Its words are kept only
  in an experience, tied to the trade they were about and to that trade's
  numbers, in a store of their own and attributed to it (above); never as
  loose lessons in the main store. What it wrote at a hold is kept with the
  hold and with the trade it led to. No MCP write tool is registered: what it
  writes is read from its transcript, not chosen by it.
- **A reviewer's words as the trader's.** The review loop's verdicts are
  kept in their own store, attributed to the reviewer, and shown labelled as
  the review's (the owner, 2026-12-17); never inside an experience.
- **Anything seeded**: no warrior material, no lessons written in advance, no
  backfill of opinion. A store starts empty; a backfill from `broker.db` is
  the instance's own fills and nothing else.
- **Rankings, scores, opinions of edge.** The running record is counts and
  sums.
- **Which account it is.** Nothing in any text says paper, demo or live.
- **The trader's own memory.** Its ccmemory notes and the futures trader's
  `CLAUDE.md` are not read, moved or changed.

## Procedures: off

aimemory stores a successful episode's tool sequence and recalls it for the
next similar request (`procedures`, on by default). Here it is off
(`AIMEM_PROCEDURES=0`). With about ten trades per instance a month, whether
one made money is mostly noise, and a stored sequence of the winners is a
playbook chosen by survivorship: a strategy written by code and handed back
to the trader as its own experience.

## The rules it keeps

The owner's own dated rulings: facts in the main store (aimemory's design),
the trader's own words about its own trades kept as its experience
(2026-12-16), paper and live invisible (2026-10-28), nothing seeded
(2026-11-28), the traders' own notes left alone (read, never changed). No MCP recall tool is registered: the trader would have to
choose to look (the failure ccmemory shows), and aimemory's MCP server has
write tools that would store the trader's own text.

## Health

`/health` is `healthy: false` while the writer is failing, or once the
situations or the experiences have failed 5 passes running. One failed pass is
shown in `<job>_error` and does not count, since the next usually works. The
labeller's failures never count: it asks a model outside the instance.

Each read of `broker.db` or `control.db` opens it and closes it
(`writer.readonly()`). A connection left open keeps two or more files, and a
service that runs for days reaches the limit of 1024.

## Proving it

- `tests/memory_offline.py`: the writer over snapshots of each instance's
  `broker.db` and `control.db` into a real store: one memory per fill, a
  closed trade and an outcome per round trip, a restart writes nothing, no
  trader-written tag or reason and no paper/demo/live word in any text, a
  block for a traded contract, the labeller's span read from the instance's
  own newest transcript.
- `tests/memory_service_probe.py`: `aitrader-memory` and the hook end to end
  in a temporary home with the real embedder: a `bars` PostToolUse prints
  nothing, `begin` is not kept, an owner line is kept verbatim as the
  user's, an enter call goes through when no situations are configured and
  when the service is down, and nothing waits to be labelled.

## Open

- **aimemory findings** (written down, not patched there): its service routes
  have no `remember`, `reply` or `feedback`, so an app that keeps the store
  in a service of its own, as this one must for hooks, writes that service
  itself; and an outcome cannot be credited to requests made before their
  episode existed, which is why the episode numbering above gives a flat
  instrument's blocks the next trade's id in advance.
- **The control plane passes IBKR's "competing live session" to the trader**
  verbatim in its reports; memory neutralizes it, the plane does not yet.
