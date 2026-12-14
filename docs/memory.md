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
| hook client | `aitrader-memory-hook` (`hook.py`), run by Claude Code in the trader's container | one HTTP call to the service per firing, a 3 s timeout; on any failure it prints nothing and exits 0 |
| store | `<home>/.local/state/aitrader/memory/memory.db` | one file per instance, inside its home; two instances never share one |

Turned on per instance by a `[memory]` table in `broker.toml` (`listen`, a
port of its own per instance; `state_dir`). Without it the service refuses to
start and `docker/agent-run` registers no hooks; with it, agent-run writes
the two hooks into the trader's `~/.claude/settings.json` on every start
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

One changing fact is kept under a key: each contract root's running record,
`record:<root>` — `MES: 9 trades closed since 2026-11-23, 4 with a gain, 5
with a loss, net realized -212.40 USD.` It is arithmetic on the fills; it
ranks nothing against anything.

## The episode

One episode per trade: a position in one contract from flat back to flat.
Its id is `trade:<instrument_id>:<n>`, n counting that instrument's trades. A
fill that flips the position closes one episode and opens the next.

- Every block the hooks ask for on an instrument passes that instrument's
  open episode; while it is flat, the next one's number, so what the trader
  was shown before it opened a trade belongs to that trade.
- When the position goes flat the service writes the closed-trade event and
  records the outcome: `success` when the trade's realized P&L, net of
  commissions, is above zero, `failure` otherwise; the evidence is the
  closed-trade text.
- The order tags (`order_ref`, the control plane's `cp:<task>:<step>`) are
  kept in the event's data, never in its text: they are the trader's own
  words, and aimemory stores no model-written text.

## How a block reaches the trader

Measured in a ccloop session (`tests/hook_events_probe.py`, Claude Code
2.1.346 and 2.1.332): `PreToolUse` and `PostToolUse` fire on every MCP call,
`PostToolUse` fires when a blocking wait returns (150 s and 1,900 s), and
`additionalContext` a hook returns reaches the model. The transcripts cannot
show this: a hook that succeeds leaves no record in them.

The block is pushed by `PostToolUse` on the reads that put an instrument in
front of the trader: `bars`, `quote`, `contract_details`, `news`,
`get_market_schedule` on a contract, and the control plane's `watch`. The
cue is the instrument (root, symbol, expiry) and the read; `present` is the
session's transcript text, so nothing already in the trader's context comes
back. One block per instrument per session until a new memory about it is
written.

Not at `PreToolUse` on `place_order` or the control plane's `enter`: by then
the call is made, the hook's context arrives with its result, and nothing in
it can change the order it rides on.

## How replies are labelled

`aitrader-memory` labels after the fact, from the transcript, never inside a
hook. For each block it injected it keeps the request id, the transcript path
and the tool call it rode on. Once the trader has moved on (its next wait,
or ten tool calls later), the service reads that span of the transcript and
calls

    reply(request_id, text, present=<the transcript before the block, without the block>,
          tool_args=[<the arguments of each tool call in the span>])

`text` is the trader's own text in the span. `present` for `reply` is not
the `present` given to `context`: that one is the whole context, block
included, so that nothing is shown twice; this one leaves the block out, or
every memory's words would count as already shown and nothing could ever be
labelled used (the defect smartbot shipped: 15 labels in 4,222 requests).

No `feedback()`: nothing here knows which memory a decision used better than
the reply does.

The reranker this trains is unproven on real traffic anywhere (aimemory's own
note; smartbot has not yet shown one promoted). Until one is promoted the
block is similarity order, and that is all this design relies on.

## What is deliberately not written

- **State the trader reads every wake**: positions, open orders, account
  values, quotes, bars. The broker is the truth for them; a stored copy is the
  same or stale.
- **Anything the trader wrote**: its order reasons and tags, its journal, its
  ccmemory notes, its text. aimemory stores no model-written text, and this
  does not work around that (no MCP write tool is registered).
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

The owner's own dated rulings: facts only (aimemory's design), paper and live
invisible (2026-10-28), nothing seeded (2026-11-28), the traders' own notes
left alone. No MCP recall tool is registered: the trader would have to
choose to look (the failure ccmemory shows), and aimemory's MCP server has
write tools that would store the trader's own text.

## Proving it

- `tests/memory_offline.py`: the writer over snapshots of each instance's
  `broker.db` and `control.db` into a real store: one memory per fill, a
  closed trade and an outcome per round trip, a restart writes nothing, no
  trader-written tag or reason and no paper/demo/live word in any text, a
  block for a traded contract, the labeller's span read from the instance's
  own newest transcript.
- `tests/memory_service_probe.py`: `aitrader-memory` and the hook end to end
  in a temporary home with the real embedder: a `bars` PostToolUse brings
  that contract's memories, `begin` is not kept, an owner line is kept
  verbatim as the user's, a read naming no instrument brings nothing, the
  block waits to be labelled, and with the service down the hook is silent.

## Open

- **aimemory findings** (written down, not patched there): its service routes
  have no `remember`, `reply` or `feedback`, so an app that keeps the store
  in a service of its own, as this one must for hooks, writes that service
  itself; and an outcome cannot be credited to requests made before their
  episode existed, which is why the episode numbering above gives a flat
  instrument's blocks the next trade's id in advance.
- **The control plane passes IBKR's "competing live session" to the trader**
  verbatim in its reports; memory neutralizes it, the plane does not yet.
