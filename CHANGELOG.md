# Changelog

All notable changes to aitrader. Each entry records *what* and *why*.

## [2.34.22] — 2026-12-28 — the words at a hold are not given again as what the trader saw

### Why

13 of the 18 holds of 2026-12-28 printed one quote of the trader's twice within the same
past trade (F53, after F43). XTND-20261224155727 had 'At the hold before it you wrote: "I
bought XRX's "retest" at a range top ..."', and its "What you saw" ended with the same
sentence. The trader answers a hold in its thinking, before the call that goes through.
Since 2.34.13 its thinking is read as its words, so the answer is in what it wrote before
the entry too. "What you saw" keeps the last 350 characters, so the repeat pushed out what
it had seen of the stock. `quoted_once()` replaces only the sentence that quotes a hold.

### Fixed

- `memory/experiences.py`, `text()`, `quoted_whole()`: the sentences the quote of the hold
  gives whole are left out of "What you saw", before it is cut to `SAW_MAX`. With no hold
  quoted nothing is left out, and a sentence the quote's own cut at 400 characters lost or
  broke stays.
- `FORMAT` stays: an experience whose text this changes is written again by the service.
- `tests/memory_gate_offline.py`, `hold_words_apart_from_what_it_saw()`; `docs/memory.md`.

## [2.34.21] — 2026-12-28 — an entry the account's broker does not trade is refused when written

### Why

NLST, 2026-12-28: the trader armed an entry at 17:36:29 UTC and Alpaca refused its order a
second later, "asset NLST is not tradable". With the market read at IBKR (`data_backend`)
every question about a stock is answered there, and IBKR does not know what Alpaca trades.
`prepare()` checked an enter with one such quote, so nothing said it before the order (F50).

### Fixed

- `broker/daemon.py`, `POST /tradable`: whether the account's own broker marks a contract
  tradable, whichever backend the market is read from. Not a tool of the trader's.
  `broker/client.py`, `tradable()`.
- `broker/backends/alpaca.py`, `Backend.tradable()`: from the asset row kept. One that says
  not tradable is read again, since a row is kept 6 hours and an entry is refused on it.
  Other backends do not say, and nothing changes on them.
- `control/service.py`, `prepare()`: an `enter` on a contract marked not tradable is refused
  with that reason. When it cannot be read the entry is armed as before. A watch, manage or
  flatten is not asked about.
- `tests/control_offline.py`, `tests/data_backend_offline.py`; `docs/broker.md`,
  `docs/control.md`.

### Found

- A stock Alpaca does not list at all is an error there and not a mark, so an entry on one is
  still armed and refused by the broker.

## [2.34.20] — 2026-12-28 — what the trader resolved from a trade is kept with it

### Why

DRTS, 2026-12-28: after the stop filled the trader wrote "DRTS is closed at about -$880 ...
after a stop filled into a thin book. I'm halving risk per trade, trading only liquid names
with tight spreads, and holding off until 10:30 ET." The trade's experience kept the first
sentence alone. `said()` kept of each message only the sentences that hold the ticker
(`about()`), and a resolution usually stands in the next one. CLRB's of the same day and
NUCL's of 2026-12-24 were lost the same way: 3 of the 15 trades closed since 2026-12-24
(F49).

### Fixed

- `memory/experiences.py`, `about_closed()`: of what is written after a close, the sentences
  that follow one naming the stock are kept with it, up to one that names another stock.
  After a sentence that names both, nothing more is taken: what follows "... the $880 I lost
  on DRTS" is the order for AREC. What it saw before an entry, and the search, go by the
  sentences with the ticker as before.
- `names_another()`: a word in the form of a ticker names a stock, traded or not (JDZG, QXL),
  unless it is one of `ABBREVIATIONS` (ET, FDA).
- `AFTER_MAX`, 450 characters, for what it wrote after a close, which shared the 350 of what
  it saw. The narration that comes in too ("I'm confirming the rest is out and looking for a
  cause.") would have cut the end off XRX-20261228191055's lesson, whole until now. On the 15
  trades every resolution comes through whole.
- `FORMAT` stays: an experience whose text this changes is written again by the service.
- `tests/memory_gate_offline.py`, `resolutions_after_a_close()`; `docs/memory.md`.

### Found

- A resolution in a sentence that names another stock is still left out: CRML-20261228161426's
  "I'm opening nothing new until roughly 13:30 ET, with CNDT kept on at a 0.99 stop".

## [2.34.19] — 2026-12-28 — a trade that came out at $0 is not a loss

### Why

XRX-20261224144616 and EOSE-20261224153036 both closed at $0.00 on 2026-12-24. The trader's
memory kept each as a loss in the stock's record and as a failure of the trade, so the
records held 5 losses for a day on which 3 trades lost (F47). `result()` asked only whether
the P&L was above zero, and took everything else for a loss.

### Fixed

- `memory/writer.py`, `result()`: a trade that came out at $0 has a count of its own and is
  given no outcome. Fills whose P&L adds up to nothing but a binary remainder are $0 too.
- `memory/facts.py`, `record_text()`: that count is said, "1 with neither", where there is one.
- `memory/writer.py`, `count_even()`: the records already kept are counted again once, on the
  first pass, from the fills. A `failure` the store already holds for such a trade stays there.
- `tests/memory_gate_offline.py`, `closed_at_nothing()`; `tests/memory_offline.py` expects no
  outcome for such a trade; `docs/memory.md`.

## [2.34.18] — 2026-12-28 — a task given back takes in what its orders filled meanwhile

### Why

RGP, 2026-12-24. Task 28's stop was selling its 5,500 when a flatten took the position
over. 890 more filled at 16:10:38.216 UTC, the flatten read the account at 57, its close
was refused, and task 28 was restored for 57. It never heard of the 890: a fill whose task
has stood down has no owner, goes to `orphans`, and `stand_up()` did not look there. The
closing report said 4,610 of 5,500 sold, and the stop was asked to a total of 4,610 when
5,443 of it had filled (F40). The read of all executions that follows a restore could not
mend it: there the 890 would have come off a position that was already without it.

### Fixed

- `control/plane.py`, `stand_up()`, `late_fills()`: the orphans of a restored task's own
  orders go into its fills, each reported as `filled`, before any order is sized. The
  position is the task's own count with them, and no more than the account's, moved by
  what the account had not seen when the flatten read it (`account_read`). So a sale is
  not taken off twice, and shares its entry bought after the read are not left out.
- A task whose orders sold everything meanwhile ends with its closing report.
- `stop_due()`: a restored stop is not resized before the broker's orders have been read.
  With the late fills in at once, a tick could ask a change of a stop the close had
  cancelled.
- `tests/control_handover_offline.py`, `filled_while_stood_down()`; `docs/control.md`.

## [2.34.17] — 2026-12-28 — hindsight counts only what traded while the shares were held

### Why

JUNS, 2026-12-24: bought at 13:00:06.518 UTC, and its experience said "while held it went
to ... 3.6 at worst". 3.60 traded only in the 5 seconds before the fill's. NUCL, the same
day, was closed at 15:30:27.149, and the lowest it was held at was 3.1813. Its hindsight
gave 3.10, first traded over 20 s after the exit, and under a first stop of 3.13 that was
never reached (F39). `hindsight()` counted every 1-minute bar that touches the trade as
held, whole: the entry's minute brought in what traded before the fill, the exit's what
traded after it. The 30 minutes after the exit began at the next whole minute, so 3.10 was
missing there.

### Fixed

- `memory/situations.py`, `look_back()`, `hindsight()`: where the entry and the exit fall,
  5-second bars are read too, one or two more requests under the same budget. Only bars
  wholly between the two fills count as held, with the entry and exit prices, and the time
  after the exit starts with the first bar after it. The bar a fill falls in counts as
  neither. Where three tries get no 5-second bars, that is the whole 1-minute bar.
- `memory/experiences.py`, `hindsight_line()`: it says for how long at the entry and the
  exit only the trade's own prices are counted.
- `HINDSIGHT_VERSION`: hindsight is kept once got, so every trip's is measured again,
  JUNS's among them. Until its bars are read, a trade is shown without the line.
- `tests/memory_gate_offline.py`, `hindsight_between_the_fills()`; `docs/memory.md`.

## [2.34.16] — 2026-12-28 — a hold counts the trade that has just closed

### Why

MDXG, 2026-12-23. Its entry was held at 14:49:07 UTC, 65 s after NUAI closed at
-$1,105.07, and the hold counted 22 closed trades, net -$2,299.55, where there were 23,
net -$3,404.62. Its stop change was held 50 s after CRML closed at -$300.34, and that hold
left out CRML. Neither said so (F31). The app leaves out a closed trade while a closing
fill has no P&L. IBKR sends the P&L in a commission report just after the execution, but
the backend did not pass that report on, so the P&L reached `account_fills` only with the
recorder's sync, every 5 minutes. The counts themselves were made every 30 s, so a trade
could also be missing for that long with its P&L there, at Alpaca too (whose fills have
carried theirs since 2.34.9).

### Fixed

- `broker/backends/ibkr.py`, `watcher()`: a commission report is pushed as `fill_report`,
  the fill with its commission and P&L. `broker/daemon.py`, `on_event()`: it completes the
  fill's row at once. The stream and the action log are not told of the fill again. The
  5-minute sync stays, for what no event told.
- `memory/situations.py`, `recount()`: the closed trades are counted from the fills as
  they are, asking the broker nothing. Every hold does it first, and the situations thread
  after its bars, so that its older fills never take a trade out again. A trade whose bars
  are not read yet is counted without the features that need them.
- `memory/service.py`: a closed trade whose P&L has still not come is named at the top of
  the hold, as not in the counts.
- The comment in `refresh()` that IBKR's P&L comes "a minute or two" after the fill.
- `tests/memory_gate_offline.py`, `closed_seconds_before_a_hold()`;
  `tests/ibkr_quotes_offline.py`, `a_fill_and_its_report()`;
  `tests/data_backend_offline.py`; `docs/memory.md`, `docs/broker.md`.

### Found

- The small-cap app's `situations.py`, `trips()`, has the same "a minute or two" comment.
  Not changed here: that file was closed to this fix. What it does is right.
- How moving its stop has gone is counted with the experiences. A hold waits 1.5 s for the
  thread that writes them; when that thread is busy for longer, those counts are the ones
  of its last pass, as before.

## [2.34.15] — 2026-12-28 — a stop IBKR moved is not told as refused

### Why

CRML, 2026-12-23 14:48:44 UTC: task 518's stop was moved from 2.83 to 2.97 while an
`open_orders` call was running on the same connection. IBKR took the change. ib_async adds
an order's echo to the answer of an open-orders request in flight and emits no
`openOrderEvent` for it, and `modify_order` waited for that event alone: after 8 s it said
the change was not confirmed. The control plane took that for a refusal. It told the
trader the stop at 2.83 was still working, kept 2.83 in its record, and did not look again
(F27). The listing gave the order twice, the echo and the answer.

### Fixed

- `broker/backends/ibkr.py`, `modify_order()`: a change of quantity, limit or stop price
  with no echo in 8 s is looked for in IBKR's own list of open orders before it is called
  not confirmed. Those are the fields ib_async copies from IBKR; a change of any other is
  confirmed as before.
- `all_open_orders()`: every request for all clients' open orders goes through it, one at a
  time and for at most 20 s. Two at once took each other's answer, and the first never
  ended. An order is listed once.
- `control/plane.py`, `after_stop()`, `after_moved()`: a stop's change the broker did not
  confirm is looked up in its open orders, and recorded and reported as they have it. Not
  moved, or not known, is told once (`stop_unconfirmed`), and the same change is sent again
  until it is taken or refused.
- `tests/ibkr_quotes_offline.py`, `tests/control_offline.py`; `docs/control.md`.

### Found

- A resting target's change that is not confirmed is still told as refused
  (`after_resting_target()`). Not changed here: with the look in `modify_order` it is
  reached only when IBKR's own list does not show the change.

## [2.34.14] — 2026-12-28 — a trade keeps its own note when a later one lists its stock first

### Why

AIIO, 2026-12-23: the trader saved a note on the trade as it closed, at 11:14 UTC. About
13:17, after NUAI closed, it saved one on three losses, whose headline lists "(AIIO, HTCR,
NUAI)". Both ranked as closest to AIIO's trade, the first because it names AIIO alone, the
second because it names it first, and of equals the latest is kept. AIIO's experience lost
its own lesson to the later note (F26).

### Fixed

- `memory/experiences.py`, `closeness()`: a note whose description or name names the stock
  and no other traded one ranks above one that names it first of several, or names no
  traded stock. The latest is kept only among equals of that kind. A trade with no note of
  its own is still given the one for several trades. An experience whose text this changes
  is written again by the service, AIIO's among them.
- `tests/memory_gate_offline.py`, `lesson_kept_from_a_later_list()`; `docs/memory.md`.

## [2.34.13] — 2026-12-28 — memory shows the lessons the trader wrote in its thinking

### Why

SPPL, 2026-12-28: 12 s after it closed at -$908.11 the trader wrote in its thinking "I
entered too early, two minutes into a pullback". At its next entry, RFL, the hold showed
that trade with "You wrote nothing about it afterwards." (F34; JUNS and XRX of 12-24 the
same). RFL and CLRB were lost in the next half hour. Whether the lesson would have
changed either order is not known: the trader named it itself between the two trades.

CLRB, the same morning: a daily-bars read without `use_rth` ends on the after-hours
price, and that close (1.11) replaced the quote's prior close (1.20). The hold showed the
record of 10-25% over the prior close for a stock up 9%, and left out RFL, the closest
trade it had (F48).

### Fixed

- `memory/experiences.py`, `Transcripts`: the trader's thinking is read as its words, as
  its words at a hold already were. Only the sentences that name the stock are kept.
- `memory/situations.py`, `quotes_of_bars()`: a daily bar's close is the prior close only
  when the read asked for regular hours, and never over the one a quote gave that day.
- `tests/memory_gate_offline.py`.

## [2.34.12] — 2026-12-28 — a stop in the way of a new one is named

### Why

XRX, 2026-12-24: the trader cancelled a task, which leaves its stop at the broker, and
wrote a `manage`. Alpaca refused the new stop 12 times, for the shares the first still
held, and the trader was told that 11,000 shares had no stop (F37).

### Fixed

- `control/plane.py`: a stop refused because other orders hold the shares is told as that,
  and not as a position with no stop. The stop a cancelled or expired task left is named
  (`left_stop()`), at the first refusal, with what to do. Only the report changes: no
  order is sent, moved or cancelled that was not before.
- `control/store.py`, `finished_on()`. `tests/control_handover_offline.py`.

### Found

- Having the `manage` take that stop over itself was tried and left out: each version had
  a sequence that left the shares with no stop.
- A `manage` that takes over a part-filled stop of a task still open does not take its
  fills with it: read again after a reconnect or a restart they come off the position a
  second time, and the stop can be cancelled with shares still held. Not fixed here.

## [2.34.11] — 2026-12-26 — a close at Alpaca sells what is left; the broker lets go of its scans

### Why

Two faults to have right before the next session. `close_position` at Alpaca read the
position, waited up to 5 seconds for the resting stop's cancel, and sent the quantity it
had read first (F46, found by the weekly Codex audit). A stop that filled in that wait
was sold a second time: at worst the account is left short. The IBKR backend reads again.

The broker daemon grew about 110 kB with every market scan until the kernel killed it,
four times in a week, twice in regular hours (F44). ib_async's `reqScannerDataAsync`
registers each answer as a live subscription and never drops it.

### Fixed

- `broker/backends/alpaca.py`, `left_to_close()`: after the cancels, what the cancelled
  orders filled and the position as it is now decide the quantity; nothing left sends
  nothing. A partial close counts the shares its own stop sold.
- `broker/backends/ibkr.py`, `scanner()`: makes the request itself, and drops the
  library's hold on it however it ends.
- `tests/alpaca_close_offline.py`, `tests/ibkr_scanner_offline.py`.

## [2.34.10] — 2026-12-24 — a hold quotes the trader's words once, wherever they stand

### Why

11 of the 24 holds of 2026-12-24 printed 120 to 228 characters of the trader's own words
twice (F43, after F12). They are quoted in two places: in the experience of the trade a
hold led to ("At the hold before it you wrote"), and in the history of each trade shown
at that hold ("The last time ... you wrote"). 2.32.0 kept only the second kind to one
copy. In 8 of the 11 the experience came first; in 3 (15:16:44, 16:22:06 and 16:57:18
UTC) the history did, and the experience repeated it.

### Fixed

- `memory/service.py`, `quoted_once()`: an experience about to be shown counts what it
  quotes as printed, and points above where the hold has quoted it already.
  `history_lines()` points to an experience's quote as to its own. Quotes are told
  apart by their words, so one reply to two holds is printed once too.
- `memory/experiences.py`: the sentence and the cut of the quote are named once
  (`SAID_AT_HOLD`, `hold_quote()`), for the experience and the gate. The experiences
  kept are unchanged.
- `tests/memory_gate_offline.py`, `quoted_once_at_a_hold()`; `docs/memory.md`.

## [2.34.9] — 2026-12-24 — a closed trade is kept with its result

### Why

None of the ten trades closed at Alpaca had a result in the trader's memory, and no
stock had its running record: BIOA's -$75.00 of 2026-12-24 was kept as "Closed a long of
2500 BIOA ..., held 1 h 58 min." The fill's event carried its P&L, but the daemon
recorded the fill without it, and the recorder added it up to 5 minutes later. The
writer reads a fill once, within seconds, and never looked again. At IBKR the P&L always
comes after the fill, so the same was true there.

### Fixed

- `broker/daemon.py`, `on_event()`: a fill is recorded with the P&L, commission and
  exchange its event carries. At Alpaca a trade's P&L is in `account_fills` at once, so
  the counts at a hold no longer wait for the recorder. IBKR's event has none, as before.
  `tests/data_backend_offline.py`.
- `memory/writer.py`: a trade closed before its P&L is known is written without it, and
  waited for. Once every fill that closed it has one, its line is replaced by the one
  with the result, and its outcome and the stock's record are written. The trades already
  kept without a result are given theirs on the first pass.
  `tests/memory_gate_offline.py`, `results_that_come_later()`; `docs/memory.md`,
  `docs/alpaca.md`.

## [2.34.8] — 2026-12-24 — a past trade is said to share only what it shares

### Why

An entry's hold shows up to two past trades that match the most of the stock's
situation, and named over both every feature that either one shared. On 2026-12-24
three holds gave a trade a feature it did not have: XTND's and NUCL's said "priced
$2-5" over an XRX trade bought at 1.52, RGP's and NUCL's "opened in the morning
session" over a JUNS trade opened premarket.

### Fixed

- `memory/service.py`, `situation_trades()`: what each trade shares with the stock now
  is said under that trade, and the heading names no feature. Which trades are shown,
  and the features compared, are as before. `tests/memory_gate_offline.py`,
  `told_at_a_hold()`; `docs/memory.md`.

## [2.34.7] — 2026-12-24 — an entry that does not finish filling no longer keeps its stop out

### Why

Alpaca refuses a stop while the entry it protects is still working, and the control
plane only sent the stop again: nothing ended the entry. On 2026-12-24 the first 2,048
BIOA had no stop for 6.5 s and NUCL's first shares none for 7.5 s, until both entries
happened to fill in full. One whose last shares never fill would have left the
position without a stop for as long as the order lived.

### Fixed

- `control/plane.py`, `cut_entry()`: a stop refused as a wash trade for 3 s, with part
  of the task's own entry filled, has the rest of that entry cancelled. The stop is
  then sent for everything bought, fills during the cancel included, and the report
  that it rests says what was cancelled and what is held. Where the broker takes the
  stop beside the open entry nothing changes. `tests/control_offline.py`,
  `the_entry_never_fills()`; `docs/alpaca.md`, `docs/control.md`.
- `control/tools.py`: `enter` says so.

## [2.34.6] — 2026-12-24 — the owner's rule is not a trade's lesson

### Why

The trader saved the owner's rule on holding overnight two minutes after UAMY closed
on 2026-12-22. The note's headline names no stock and its last paragraph names UAMY,
so it was ranked as written about that trade. Two holds of 2026-12-23, on CRML and
MDXG, showed "Be flat in every small cap by 16:00 ET" as the lesson of UAMY's +$459.87.

### Fixed

- `memory/experiences.py`, `owners_rule()`: a note tagged `owner-rule`, or of type
  `feedback` with no traded stock in its headline, is never a trade's lesson. The lines
  that name the stock are shown as said in passing, in the note on the owner's rule.
  The type alone does not decide: the trader saved its own lesson on FRVO as
  `feedback`. An experience already written is written again on the next pass.
  `tests/memory_gate_offline.py`, `lesson_checks()`; `docs/memory.md`.

## [2.34.5] — 2026-12-24 — a lesson a review quotes is printed whole

### Why

A hold cut each lesson under "your lessons that applied" at 160 characters. On
2026-12-23 the trader's lesson from XRX-20261222131134 ended at "Put trail_from just
above t..." in the holds on CRML and MDXG, without the end of its rule.

### Fixed

- `memory/service.py`, `review_line()`: the quoted lesson is printed whole. Verdicts
  already kept show it whole too: `reviews.json` never held it cut.
  `tests/memory_gate_offline.py`, `told_at_a_hold()`; `docs/memory.md`.

## [2.34.4] — 2026-12-24 — cover for shares with no stop is not held at the gate

### Why

The gate held the first manage call on a stock whatever it asked. On 2026-12-23 an
add-on filled 3,200 NUAI with no exits, and the call that put the stop already under
the other 274 under all of them was held: 5 of the 11 to 16 s they had no stop.

### Fixed

- `memory/service.py`: a manage call goes through at once when the position has no stop
  at the broker, or when it asks for the price of the resting stop and that stop covers
  less than is held. Every other one is held as before, also when the account cannot be
  read. Each one let through is a line in `let_through.jsonl` with why, counted in
  `/health`. `tests/memory_gate_offline.py`, `covering_unprotected_shares()`;
  `docs/memory.md`.

## [2.34.3] — 2026-12-24 — every Alpaca fill reaches the control plane

### Why

The trader's own `executions` call read a fill of 370 XRX before the trade stream
did, and the stream then found nothing new to push. The control plane went on closing
370 shares that were sold. On an entry, those shares would have had no stop.

### Fixed

- `backends/alpaca.py`: a new fill is pushed once by whichever read finds it.
  `tests/data_backend_offline.py`, `every_fill_is_pushed()`; `docs/alpaca.md`.

## [2.34.2] — 2026-12-24 — a target reached in regular hours at Alpaca

### Why

RGP's target was reached at 09:30:24 ET. The stop was halved to make room, and the
target sent at once was refused: Alpaca answers a replace 2 to 3 s before the old
order lets go of its shares. Putting the stop back was refused too, and both were
taken as final: 4,000 shares had no exit for 28 s.

### Fixed

- `backends/alpaca.py`: `modify_order` answers once the old order is replaced.
- `control/plane.py`: a refusal of the moment (a wash trade, a replace under way,
  shares still held) is not final. The stop is sent again until it is taken, the
  target eight times. `tests/control_offline.py`, `tests/data_backend_offline.py`.

## [2.34.1] — 2026-12-24 — a stop refused while its entry is still filling

### Why

Alpaca refuses a stop as a wash trade while the buy it protects is still filling.
The control plane took that refusal as final, and RGP's first 8,000 shares had no
stop for 9 s on 2026-12-24, until the trader wrote one.

### Fixed

- `control/plane.py`: the stop is sent again every second until Alpaca takes it, for
  all that has filled by then. The trader is told if it is still refused after five.
  `tests/control_offline.py`, `stop_while_the_entry_fills()`; `docs/alpaca.md`.

## [2.34.0] — 2026-12-23 — the account at one broker, the market read at another

### Why

The small-cap trader's IBKR paper account went to another trader. It has an Alpaca
paper account now, but Alpaca's free quotes are one exchange's, and it has no
scanner filters, order book or halts. The daemon had one backend for everything.

### Added

- `broker.toml` `[broker] data_backend`: quotes, bars, scanners, news, depth,
  contracts, hours and the pushed ticks come from that backend, the account and its
  orders from `backend`. `daemon.py`, `config.py`, `tools.py` (`MARKET_DATA`), `db.py`.
  It is never sent an order: its order tools refuse, no bracket is completed on it,
  and fills and orders seen there are dropped, since they are another program's.
- A stock is one instrument at both, share classes included, and an order naming
  IBKR's `con_id` finds it at Alpaca.
- `status` and `/health` tell both. `tests/data_backend_offline.py`; `docs/broker.md`.

### Fixed

- `backends/alpaca.py`: a stop written to work outside regular hours is sent without
  `extended_hours`. Alpaca takes that on a limit order alone, so it refused the stop
  and the position had none.
- A stop can be moved before 09:30 ET: Alpaca will not replace an order it holds for
  the open, so it is cancelled and placed again. `docs/alpaca.md`.

## [2.33.0] — 2026-12-23 — a stop that moves once the trade is ahead

### Why

On 2026-12-23 the small-cap trader's NUAI was up $1,240 and its CRML about
$1,000, each about what it had risked, and both closed at a loss: their trails
were to start further up and never did. Between the first stop and the trail
nothing protected a gain unless the trader was awake to move the stop. Replayed,
a stop at the entry from there on did better on its 24 counted trades (-$585
against -$2,049), on the 19 before that day, and on the 30 older ones.

### Added

- `enter` and `manage`: `protect_from`, `protect_stop`. When the quote reaches the
  first price the resting stop is moved to the second. A task that gives neither
  is held as before. `control/tasks.py`, `plane.py`, `tools.py`, `service.py`;
  `docs/control.md`; `tests/control_offline.py`, `a_gain_is_protected()`.

## [2.32.3] — 2026-12-23 — memory closes the databases it reads

### Why

Found by the futures review. After 15 hours the memory service had about 975
files open of the 1024 it may have, nearly all broker.db, and could no longer
save an experience: "Too many open files". /health said healthy all the while.
A hold that cannot open broker.db lets the trader's call through with nothing
shown. `with` on a sqlite3 connection ends its transaction and does not close it.

### Fixed

- `memory/writer.py`, `readonly()`: closes the database at the block's end, on a
  return and on an error too. `memory/situations.py` uses it, not a copy.
- `memory/service.py`, `/health`: not healthy once the situations or the
  experiences have failed 5 passes running. One failure does not count, and the
  labeller's never do: it asks a model outside.
- `tests/memory_gate_offline.py`; `docs/memory.md`.

## [2.32.2] — 2026-12-23 — what memory counts and quotes of past trades is right

### Why

Found by smallcaps' reviews (F23 to F25). An alert on AIIO said the trader's buys
of stocks up 25-50% had lost $879.98; the hold five seconds later said the same
kind had made $501.81. The alert counted from the audit's first day and did not
say so, and the trader wrote that its record there was weak. A hold quoted the
review of UAMY's last stop change as the review of its entry. CSBR's
+$1,242.41 was counted twice in what following a lesson had paid.

### Fixed

- `memory/passes.py`, `POST /passes/like`: the buys are the closed trades the
  record counts. Passes and buys each say since what day they are counted.
- `memory/service.py`: "the last time" quotes the verdict on the decision it
  names, and none where that decision has none. A later trade counts once in a
  lesson's history. What a hold has already printed is kept by verdict, not by
  trade.
- `tests/memory_passes_offline.py`, `tests/memory_gate_offline.py`,
  `docs/memory.md`.

## [2.32.1] — 2026-12-22 — a close that fails never leaves two orders selling

### Why

Found by a review of 2.32.0 the evening it was installed, with nothing held. A
Sell priced again off hours could fail before its first limit was cancelled: the
task it stood down then placed a full stop beside that limit, and both could
sell. A reconcile that had read the orders before a Sell was sent took it for
cancelled, to the same end.

### Fixed

- `control/plane.py`: a flatten's closing order still working is cancelled, and
  seen cancelled, before the exits it stood down go out; a flatten over a flatten
  carries it along; what was sent after a reconcile began is not judged by it. A
  stop left off for another program's sale is back as soon as that sale ends.
- `broker/backends/ibkr.py`, `close_position`: refuses when an order of its own is
  still working 8 s after its cancel. It sent the close beside it.

## [2.32.0] — 2026-12-22 — the owner's Sell goes through the control plane; what the small-cap day found

### Why

The owner sold UAMY from the dashboard. The control plane saw its stop
cancelled and put a second one, for all 2,000 shares, beside the sale, where it
stayed 2.6 s after nothing was held; and the trade, closed by another client,
closed in no record, with every later UAMY trade to be added to it. The other
changes are faults smallcaps' reviews found that day (F10, F12 to F18).

### Added

- Control plane `POST /sell`, `control.client.sell()`: the dashboard's Sell as a
  `flatten` of the trader's own. The API uses it where the plane is healthy and
  goes straight to the broker where it is not.
- `memory/fills.py`: the trader's fills with those of other programs that closed
  its positions, for everything that counts its trades.

### Changed

- `control/plane.py`: a stop someone else cancelled is put back once the account
  has been read, a second later, and not for shares another order is selling
  now. After another program's fill, and every reconnect, the account is read
  and a task's exits follow it down.
- A `flatten` whose close is refused, or ends unsold, gives the position back to
  the tasks it took over, with their stop. It had none until now.
- Memory, a stop change: the trades whose stop was moved by hand come first.
- Memory, labels: a recalled trade the trader names at the hold, in its thinking
  too, is used. None of 115 ever was.
- `quote`: one symbol of several that the broker does not know comes back with
  its error (`unresolved`), and the others with their prices.

### Fixed

- `broker/db.py`: a stock given a new IBKR id is asked for by the new one. PMAX
  could not be watched.
- `memory/experiences.py`: a note headed with the stock is its trade's lesson for
  three days, not 30 minutes, and serves an earlier trade in it that has none;
  another trade's note never is.
- `memory/service.py`: a hold prints one review, and one quote, once.
- `scripts/session-transcript` prints the thinking.
- `tests/`: `control_offline.py`, `memory_gate_offline.py`,
  `ibkr_quotes_offline.py`.

## [2.31.3] — 2026-12-22 — an entry being cancelled is not listed as left working

### Why

Found by smallcaps' day audit (F11). `cancel_task` sent the cancel of an
unfilled entry, marked it `PendingCancel`, then listed every order that had not
ended, so its answer named the entry as left at the broker. On 2026-12-22 task
461 (WYY, BUY 300 at 12.40) was reported so at 13:18:54.078 UTC and the order was
cancelled at 13:18:54.180. The trader noted that the field is wrong, and the
same field is how it hears of a stop really left there. A cancel the broker
refused was only logged: that wrong line was all the trader had of it.

### Fixed

- `control/plane.py`, `do_cancel_task()`: the entry whose cancel was sent is
  listed under `cancelling`, in the answer and the report, and not in
  `left_working`. Stops and targets still resting are listed as before.
- When the broker's answer to that cancel is an error, or an order that is not
  cancelled, a `refused` report gives the trader the broker's words.
- `control/tools.py`, `cancel_task`: its description names both.
- `tests/control_offline.py`, `cancelled_entry()`; `docs/control.md`.

## [2.31.2] — 2026-12-22 — a volume window still filling is reported once

### Why

Found by smallcaps' day audit (F9). The plane reports a condition it cannot
evaluate again when the reason's text changes, and a filling window's text held
the seconds seen so far, so it changed every second. On 2026-12-21 a watch on
CGEM with `volume_5m` was reported 120 times from 23:15:59 to 23:18:07 UTC, each
report waking the trader. It slept on a plain timer for 4 minutes instead, where
no report or alert could wake it.

### Fixed

- `control/facts.py`: the reason says since when volume has been seen, which
  stays the same while the window fills, not for how many seconds. A different
  reason is still reported, and `readable` still follows.
- `tests/control_offline.py`, `told_once()`; `docs/control.md`.

## [2.31.1] — 2026-12-22 — a position is counted once while it is being sold

### Why

The owner sold UAMY from the small caps dashboard on 2026-12-22 and it showed
ten rows of it. IBKR sends the position again at each fill, and the library adds
each to an answer still being gathered. `close_position` summed the same rows: a
second Sell during the fill would have sold thousands more than was held.

### Fixed

- `broker/backends/ibkr.py`: `held_positions()` keeps the last count of each
  contract, for `positions`, `close_position` and `exercise_option`.
  `close_position` reads the position again after its cancels, sells no more
  than is left then, and sends nothing when none is.
- `tests/ibkr_quotes_offline.py`, `one_position_each()`.

## [2.31.0] — 2026-12-22 — targets that rest at the broker

### Why

The owner: the futures trader made its money on IBKR from targets resting
beside the stop (12 limit closes, +$4,563), and lost them on Ironbeam, which
has no OCA groups. The control plane held targets and sent them on touch. On
Ironbeam v3 a stop and a target can both close the position and follow it:
either filling ends the other.

### Added

- `broker.toml` `[control] targets = "resting"`: the stop and the targets rest
  at the broker from the fill, linked. The default, `"held"`, changes nothing.
  Every service of an instance that sets it must run this version: an older
  one refuses the key.
- Ironbeam v3 `place_order` takes `oca_group`: an exit on the whole position.
- `tests/ironbeam_position_exits.py` (demo money) shows what Ironbeam does.

### Changed

- An exit the broker ends `EXPIRED` with its session is placed again every
  session, not once. On Ironbeam a stop held over a second close had none
  until the trader set it again.

## [2.30.6] — 2026-12-21 — experiences: an entry on another stock does not cut off a trade's note

### Why

Found by smallcaps' day audit (F8). A trade's review window ended at the
trader's next entry call on any stock, and its notes were read only inside it.
On 2026-12-21 XE closed at 14:28 UTC, the trader entered SANA at 14:37:22 and
saved XE's note at 14:52:29. XE's experience was left with "After it you wrote:"
and a fill report where the trader's own lesson should be.

### Fixed

- `memory/experiences.py`: a note whose headline (description or name) names the
  stock before any other traded one is read for the whole 30 minutes after the
  close, or until the stock itself is entered again, whose note it could then
  be. The trader's other words, and notes not headed with the stock, still end
  at its next entry on any stock. An experience whose text this changes is
  written again by the service, XE's among them.
- `tests/memory_gate_offline.py`, `lesson_checks()`; `docs/memory.md`.

## [2.30.5] — 2026-12-21 — the trader's Claude Code updates itself

### Why

The owner, 2026-12-21: Claude Code in the container should update by itself, as
it does on the Mac. In the image it is root's, and the trader is not, so it
could not; and an update there would have gone with the container.

### Changed

- `docker/agent-run`: Claude Code is installed in the trader's home, where it
  updates itself, and is updated on every start. The image's copy is used when
  the home's cannot run.
- `Dockerfile`: the second install, `CLAUDE_CODE_VERSION`, is gone. It added
  about 1 GB to the image and the home's copy replaces it. `docs/docker.md`.

## [2.30.4] — 2026-12-21 — the image's Claude Code is a named version

### Why

Opus 5.6 was not in `/model` in the small-cap trader's container. It ran Claude
Code 2.1.346, and a rebuild would not have changed that: the image installed it
with no version, in a cached layer that every later build reused.

### Changed

- `Dockerfile`: `CLAUDE_CODE_VERSION` (2.1.354) names the Claude Code installed,
  in a step near the end, so changing it does not install the Python
  dependencies again. The build fails if another version is what runs.

## [2.30.3] — 2026-12-18 — experiences: a trade keeps the note written about it

### Why

Found by smallcaps' day audit (F6). An experience's "Your lesson after it" was
the last note in the review window that named the stock anywhere. On 2026-12-18
the trader saved JUNS's note at 17:55:56 UTC and CABO's at 18:19:58, which says
"Same day JUNS lost the same way". Both were within 30 minutes of JUNS's close,
so JUNS's experience carried CABO's lesson, shown at both holds before the LAES
entry, and its own was lost.

### Fixed

- `memory/experiences.py`: of the notes in the window, the one kept is the one
  most about the trade by its headline (description and name): the stock named
  there before any other traded one, or no traded stock named there; then the
  stock named there after another, as in a note for several trades; then one
  that only mentions it in its body. Of equals, the last. An experience whose
  text this changes is written again by the service, JUNS's among them.
- `tests/memory_gate_offline.py`, `lesson_checks()`; `docs/memory.md`.

## [2.30.2] — 2026-12-18 — reports: one the trader has read does not wake it

### Why

Found by smallcaps' day audit (F5). Only `wait_for_report` marked reports
delivered. Those the trader fetched with `reports` stayed undelivered, so its
next wait returned at once with them: on 2026-12-18 it read 2245 to 2253 and
the wait begun at 17:09:39 UTC came back in 0.06 s with the same nine. 7 of
the 64 waits a report ended in its last 4 transcripts brought nothing new,
each one a wasted wake and model call.

### Fixed

- `control/mcp_server.py`: when the trader's `reports` tool hands rows over,
  exactly those are marked delivered, by id. Not up to the last one: an
  undelivered report older than the `after` the trader gave would be lost.
- `control/service.py` `POST /delivered` also takes `{"ids": [...]}`;
  `client.py` and `store.py` `delivered_ids()`. Reading marks nothing, so the
  dashboard, the memory service and any other caller change nothing.
- `tests/control_offline.py`, `read_reports()`; `docs/control.md`.

## [2.30.1] — 2026-12-18 — quotes: never an earlier call's prices

### Why

Found by smallcaps' cycle 33. ib_async keeps a contract's Ticker after its
subscription is cancelled and gives it to the next request, so a contract
quoted twice on a connection had a price before any tick came: `quote`
answered in about 1 ms with the earlier call's prices, marked live. JUNS came
back 3.67 at 08:45 ET, its 08:37 price, while it traded at 2.93 to 3.18.

### Fixed

- `broker/backends/ibkr.py`: every quote and every watch subscribes with a
  Ticker that holds nothing, so what is answered arrived for this request. A
  quote waits up to 1 s more for the last price and the volume, which come
  after the bid, cancels the line it took and no other's, and says so when no
  price arrived in time.
- `memory/service.py` `owner_typed()`: a prompt with no letter or digit (".")
  is not kept as the owner's words; those kept are retired at the start.
- `tests/ibkr_quotes_offline.py`.

## [2.30.0] — 2026-12-18 — passes: what the trader turned down, in memory

### Why

Memory learned only from trades taken, so a lesson that says "don't" was
tested only when it was broken. On 2026-12-17 the small-cap trader passed on
XPON, SKIL and TMCR as no-news runners, they rose 56 to 69%, and nothing kept
it. One that ran is not a mistake either: a pass is judged on what was known
when it was made, and its outcome only counts.

### Added

- `memory/passes.py`: the count over every stock alike (passed, would have
  paid, too thin, bought and won), and the last such pass whole: the trader's
  words, the review's verdict labelled as the review's, what the price did.
- `memory/service.py` `POST /pass` (idempotent by id) and
  `POST /passes/like`. What makes two stocks alike is the app's to say.
- At an entry's hold, the trader's earlier passes on that stock.
- `tests/memory_passes_offline.py`; `docs/memory.md`, "Passes".

An instance whose app posts none sees no difference.

## [2.29.0] — 2026-12-18 — alerts: another service can wake the trader

### Why

The small-cap trader found stocks by scanning every 8 to 15 minutes, and a
service that watches the market all the time had no way to tell it. The
trader hears only what ends the call it is sleeping in, `wait_for_report`.

### Added

- `control/service.py` `POST /alert`, `plane.py` `alert()`, `client.py`
  `alert()`: another service's `{"source", "text", "data"}` is kept as a
  report of kind `alert`, with no task, and wakes the trader's wait.
- `wait_for_report` gives each report's `age_seconds`, and its description
  says an alert wakes it.
- `docs/control.md`, "Alerts"; `tests/control_offline.py` `alerts()`.

An instance that sends none sees no difference but `age_seconds`.

## [2.28.1] — 2026-12-18 — recall: a held call's prices and its quote

### Why

Found by the futures session reading 2.28.0. The hook sees an enter call as
the model wrote it, so a price can arrive as text. Formatting it raised, the
gate's catch let the call through, and the entry went out without its
memory. And two months of a future share a symbol, so a limit could be set
against the other month's quote.

### Fixed

- `memory/experiences.py` `call_words()` reads prices as numbers, leaves out
  what is not one, and prints them whole (26591.25, not 26591.2).
- `memory/service.py`, `situations.py`: `quote_now` is given only when the
  quote is of the instrument being entered, where both ids are known.
- `tests/memory_gate_offline.py` (new) holds both.

## [2.28.0] — 2026-12-18 — recall: what a hold searches and matches on

### Why

Smallcaps' cycle 31: TKLF (-$315.05) was bought with its stop inside one
minute's swing, and the past trades whose lessons bore on it were not shown.
All three mistakes repeated since 2026-12-16 came with the lesson not shown.
- The search had one sentence about the stock: the trader's thinking and the
  held call itself were left out of the cue.
- Trades were matched by situation only among the counted ones.
- Experiences from before count_from were never written again, so two kept a
  note cut before its lesson.
- The owner's "scan again" was shown as what memory held about TKLF.

### Changed

- `memory/experiences.py`, `service.py`: the cue carries the held entry call
  in words (side, order, stop distance, reason) and the trader's thinking
  about the stock.
- `memory/situations.py`, `service.py`: every trip of the current trader
  keeps its features, hindsight and experience (`all_trips`), and can be
  matched by situation. Only those from count_from are counted. At most 2
  older trips get bars in a pass.
- `features_of_call` is given the stock's last quote as `quote_now` when it
  was read within 15 minutes.

### Fixed

- The owner's words that do not name the stock are shown under their own
  heading, not as what memory holds about it.

## [2.27.6] — 2026-12-17 — the owner's words are only what a person typed

### Why

Smallcaps' cycle 29 found memory showing machine text as the owner's words.
`/utterance` kept every UserPromptSubmit prompt except "begin" and
"continue". A task notification from the trader's own background compaction
agent, about 1,200 characters, was kept as the owner's utterance. MEI's
manage hold (2026-12-17 19:45 UTC) showed it as "The owner said", and every
later hold on every stock would have too. Memory must never present what a
model or the harness wrote as someone else's words.

### Fixed

- `memory/service.py`:
  - `/utterance` keeps only what a person typed. A prompt the harness wrote
    is dropped: a task notification, a system reminder, a command's or a
    hook's output, another session's message, or an interrupt.
  - At start, utterances already kept that match those are revoked: the row
    stays, out of every block. The count is logged.

## [2.27.5] — 2026-12-17 — experiences: entries that rested for hours

### Why

Two futures trips stayed unwritten after 2.27.4, with nothing logged:
- 6JZ26-20261202080840: a GTC sell-stop placed 12-01 23:02 UTC, filled about
  9 h later;
- M6EZ26-20261130150107: one placed 11-30 00:01 UTC, filled about 15 h
  later.

The entry call was looked for only in the 8 h before the fill, and with no
call and no words the trip was not written.

### Fixed

- `memory/experiences.py`:
  - The call whose order_ref the opening fill carries is the entry if it was
    made up to 14 days before the fill (`TAGGED_UP_TO`). Untagged calls keep
    the 8 h window.
  - A trip left unwritten logs why, once per trip per run: no entry call
    found (with the fill's refs) and none of the trader's words naming it.

## [2.27.4] — 2026-12-17 — experiences: trades opened with a bracket

### Why

Futures' review cycle 2 found 7 of its 17 closed trips with no experience.
The trader had opened them with place_bracket_order (M6E 2026-11-23: SELL 3
LMT 1.0946, stop_loss 1.1022). The experiences looked for the opening call
only among enter and place_order. They found none, and with no call and no
words the trip was left unwritten.

### Fixed

- `memory/experiences.py`: `ENTRY_TOOLS` includes `place_bracket_order`.
  The bracket's `stop_loss` is the trip's first stop, and its `reason` the
  entry's.
- A trip once found without words of the trader's own is tried again on
  every pass, not marked and skipped for good, so a fix to how its words are
  found reaches the trips already closed.

## [2.27.3] — 2026-12-17 — Ironbeam bars

### Why

With 2.27.2 the torn bars were gone from the futures bars.db, but memory's
hindsight then got no bars at all ("0 15 mins bars in the window"). Ironbeam
takes no end, so `bars.db` answers a past window by reading up to now
(2.24.0). That read kept the caller's `max_bars`, 500. A 1-minute window two
weeks back is about 23,000 bars from now, so the read stopped days short and
the window came back empty.

Ironbeam delivers that much: 24,000 one-minute MGC G27 bars arrived in under
20 s (`tests/ironbeam_v3_probe.py --stream-bars --minutes 1 --load 24000`),
as six passes of one field each, which 2.27.2's merge puts together.

### Changed

- **`barstore.py plan`:** a read up to now asks for as many bars as reach
  back to the window (`REFILL_MOST` 30,000 at most), not the caller's cap.

### Tests

- `tests/barstore_offline.py`: a past window two weeks back is read with
  enough bars to reach it.

## [2.27.2] — 2026-12-17 — Ironbeam bars

### Why

Memory's hindsight kept nothing for the futures trader's trips. The bars it
read had no high or close: every 15-minute MCL F27 bar from 11-10 to 12-17,
and other whole reads of MGC, MHG, ZL, 6J and MBT. Other reads of the same
markets and days were complete.

Ironbeam's own frames show why
(`tests/ironbeam_v3_probe.py --stream-bars --symbol XNYM:MCL.F27 --minutes 15`):
- **12 bars come in one frame, whole.**
- **1,500 bars come as two passes over the same bars, each pass carrying
  only some fields:** `c,d,o,v` in one and `c,h,l,tc` in the other. The
  split differs from read to read.

`bars_v3` replaced a bar whole with every frame, so each bar kept only the
last pass's fields, and `bars.db` stored them that way.

### Changed

- **`ironbeam.py bars_v3`** merges a bar's fields across frames (`FIELDS_V3`)
  instead of replacing the bar.
- **`barstore.py keep`** keeps only whole bars (open, high, low and close).
  A read that left a bar out records no span, so its window is never served
  from the store with that bar missing, and the next read goes to the
  broker.
- **`tests/ironbeam_v3_probe.py --stream-bars`** takes `--symbol`,
  `--minutes`, `--load` and `--dump FILE`. It summarises each frame's bar
  fields and can write every frame whole.

### Added

- **`scripts/bars-drop-torn BARS_DB [--apply]`** removes bars kept without
  open, high, low or close, and every span of their kind, so those windows
  are read again whole. On a copy of the futures instance's bars.db it
  removed 25,902 such bars in 11 kinds and left none.

### Tests

- `tests/ironbeam_offline.py` replays Ironbeam's own frames of a 1,500-bar
  15-minute MCL F27 read
  (`tests/data/ironbeam-bars-MCLF27-15min-two-pass-20261217.jsonl`). The two
  passes hold 1,510 bars each, with different fields. All 1,510 come out
  whole, with Ironbeam's values.
- `tests/barstore_offline.py`: a bar without high or close is never kept,
  and a read that left one out covers no span.

## [2.27.1] — 2026-12-17 — why a hindsight read missed

### Why

On futures every hindsight read missed in silence. The cause, found by the
futures session: Ironbeam's 15-minute (and some 5-minute) bars came back
with high and close null (MCLF27: 148 bars, none usable). A miss logged
nothing, so nobody could tell no bars from unusable ones.

### Changed

- `memory/situations.py` `look_back()` logs a miss: how many bars of which
  size came back, and how many had a high and a low.

## [2.27.0] — 2026-12-17 — situation features computed again when the app changes them

### Why

Cycle 28 found two of the small-cap trader's situation features wrong on
every affected trade. A trip's features are computed once and kept, so a
fix to how one is computed would have left every stored value wrong for
good. Telling a limit from a break needs where the order sat when its task
fired, which the tasks' bodies do not hold.

### Added

- `memory/situations.py`:
  - **Recomputed on a new FEATURES_VERSION.** An app's optional
    `FEATURES_VERSION`, when it differs from the one the state was computed
    with, makes every trip's features be computed again under the bars
    budget. The records and experiences then follow.
  - **The quote at fire.** `Situations.tasks()` gives each task the quote
    the control plane reported when it fired, as `fired_quote`.

## [2.26.0] — 2026-12-17 — learning: judgment and revision in memory

### Why

The owner, 2026-12-17: the one goal is a system that learns from its
mistakes, whatever it trades, and how that is made to work carries to other
projects. Of what learning takes, memory recorded, kept, recognised and
delivered. It did not carry judgment, and nothing revised a lesson:
- The review loop's verdicts stayed in its reports. The trader learned only
  from its own reading of a trade, which is by how it ended.
- A lesson never learned how it fared after it was written. OCC's second
  trade (2026-12-17) re-entered a stock after a win and wrote "re-entering
  the same name after a winning exit is fine". It stands beside NWGL's lesson
  against chasing the same leg, with nothing between them.
- Capture had defects that the live record shows:
  - an experience said "You moved the stop by hand ... you never moved the
    stop by hand";
  - OCC's second trade's "what you saw" was the first trade's trail;
  - a note's lesson written last was cut off at "- S...";
  - a futures trade's reason was its protective stop's ("MNQ short
    protective stop");
  - a trader that moves stops with its own orders was told it "never moved
    the stop by hand: 16, 10 won";
  - a re-entry minutes after a close saw "its experience is not written
    yet".
- Past trades other than the stock's own came only from an embedding search,
  where every experience scores 0.73-0.83.

Agreed with the futures session: all of it is on by default, and the app
hooks below are optional.

### Added

- **Hindsight** (`memory/situations.py`, `experiences.py`). Once the 30
  minutes after a trip's exit have passed, one bars request under the
  existing budget covers the trip from 30 min before its entry to 30 min
  after its exit. The bar size keeps the window under 480 bars. The
  experience gains a "Hindsight:" line:
  - the best and worst price while held, for its side;
  - the range in the 30 minutes after the exit;
  - from 1-minute bars only, the widest bar range in the 30 minutes before
    the entry, beside the first stop's distance.

  These are facts, not verdicts. A miss never delays an experience: it is
  written without the line, and the bars are tried again, up to 3 times.
  The app's optional `bars_contract(trip) -> contract spec` names the
  contract. Futures name trips by root, and the root resolves to the front
  month, not the month traded.
- **The review in memory** (`service.py`, `POST /review`). The owner,
  2026-12-17: the review loop's verdicts reach the trader's memory.
  - Each verdict per decision is kept once: in a store of its own
    (`review.db`, identity `review`, attribution `external`, keyed
    `review:<trade>:<decision>:<at>`) and in `reviews.json`.
  - It is shown under the trade it judged, labelled "the review loop's
    verdict, not your words".
  - Posting the same verdict again writes nothing.
- **A lesson's history** (`service.py`). Every hold is kept in `holds.json`
  with the past trades it showed. What the trader wrote after the hold is
  read from its transcript once it moves on, its thinking included. At OCC's
  re-entry hold it named NWGL only in its thinking, and its visible text was
  a status line.
  - That text goes into the experience of the trade the call led to, as "At
    the hold before it you wrote".
  - Under each past trade it is shown again:
    - the decisions it was in front of since, and at those on other stocks
      whether the trader named it;
    - what the reviews say it did with its lesson (followed, broke,
      misread);
    - net P&L where it followed it and where it went against it;
    - the last time it was shown: what the trader wrote and how that trade
      went.

  The counts are code's and the verdicts the reviewer's. Revising the lesson
  stays the trader's, and its new reading is kept as its next experience.
- **Recognition by situation** (`service.py`). At an entry hold, up to 2 of
  the trader's other past trades whose entry features match the most of
  what is known of the stock now.
  - Only features known both now and for the trade are compared, and
    min(2, known) must match.
  - The app's optional `features_of_call(tool_input) -> {feature: value}`
    adds what the enter call itself tells, such as the side.

### Fixed

- **Stop moves** (`experiences.py`):
  - A stop set where the stop already was is no move.
  - The trader's own stop orders count: place_order on the closing side
    with a stop price, and modify_order matched to its order through
    broker.db. A trip with no stop memory can read is "had no stop memory
    could read", never "never moved".
- **The entry's reason** comes from the call whose order_ref the opening
  fill carries, else the last on the opening side.
- **"What you saw"** starts no earlier than the stock's previous trip closed.
- **A note's lesson** is also found by a "Lesson" heading. Without any
  heading, it is kept from the note's end, where the lesson is written after
  the numbers.
- **A trip that closed minutes before a hold** is written at the hold: the
  held entry ends its review window.
- **An experience whose text changes is written again under its key.** The
  text changes when hindsight arrives, when the trader's words at a hold are
  read, or when the format changes (FORMAT 4 rewrites every one).
- **`instrument_of` resolves a contract given only by local symbol.**

## [2.25.0] — 2026-12-17 — the trader's record from a start

### Why

The small-cap trader's record counted every trade since Opus took over
(2026-12-14). Through 2026-12-16 the system had no memory of its trades in
its own words, no reflection and no review. Since then it has all three,
and since 2026-12-17 a gate that holds its decisions. The owner ruled that
what it did before should not be counted. Those counts were evidence the
trader acted on: on OCC (2026-12-17) it changed its order because "break
entries by a control task: 11, 2 won, -$1,967", nearly all of them from
before. The owner chose a setting over a start date written into code or
archived data. Archiving memory's files would not remove the old trades,
because the records are recounted from the account's fills. Archiving the
fills would rewrite the account's history, which the dashboard and the
review read.

### Added

- `[memory] count_from`, an ISO time with its offset (`memory/config.py`,
  refused when it has no offset). `Situations.counted()` keeps only the
  closed trades opened at or after it. Everything counted from those trades
  starts there:
  - the records by situation and by how it enters;
  - the stop-move counts;
  - the stock's trades at the gate.
- Experiences already written stay in their store and can still be
  recalled; only the counting starts over.
- Unset, every trade counts as before, so the futures instance is
  unchanged.

### Proved

- `tests/memory_decisions_probe.py` is rewritten around two real moments,
  under the instance's own `count_from`:
  - FRVO task 395, one minute after it: nothing is counted, and the call is
    still held with the trader's past trades in its own words;
  - OCC task 408, the next morning: the hold counts its one OCC trade since
    (+$361.91) and the trades since, none before.

## [2.24.1] — 2026-12-17 — bars.db

### Why

bars.db filled only when something read it. The futures trader's first scan
after each session's close asked for the closed session in all 66 contract
months it follows. That was 66 Ironbeam requests at about 2.3 s each, some
150 s, every day.

### Changed

- **The daemon keeps daily bars current by itself** (`daemon.py
  run_bars_fresh`, `barstore.stale_daily`). Every 15 minutes, each market
  whose daily bars anyone asked for in the last 7 days is checked. If its
  newest kept session is older than the last closed weekday, it is read
  again: a few sessions, through the same path as any read, one every 10 s,
  so no reader waits behind more than one request.
  - This applies only on a backend whose daily windows are served from
    bars.db (Ironbeam). IBKR's daily windows go to IBKR, so its daily bars
    are not read ahead.
- `bars.db` gains `asked`: when each market and kind of bar was last asked
  for, by anyone.

### Tests

- `tests/barstore_offline.py`: with Ironbeam's MES H27 bars, a market read
  today whose last closed session is kept is not stale. The next day, it is
  read ahead, by its contract's own id. A market nobody asked for in a week
  is left alone, and IBKR's daily bars are never read ahead.

## [2.24.0] — 2026-12-17 — bars.db

### Why

The broker daemon kept only intraday stock bars, in broker.db, and served
only past windows given with an IBKR-style end. Futures bars and daily bars
were not kept at all: the futures instance's broker.db held 0. Every bar
read went to the broker every time.

On Ironbeam that is about 2.3 s a request, one at a time. The futures
trader's first scan after a restart (33 contracts' daily bars) waited 9
minutes behind the memory service's startup reads of the same kind. Bars
are the market's, not the account's, so they leave broker.db, which is
archived when the broker changes.

### Changed

- **`barstore.py`: bars.db.** Bars are kept in their own file, `broker.toml
  [broker] bars_db`, by default `~/.local/share/aitrader/bars.db` in the
  instance's home (`config.bars_path`).
  - **Keys.** Bars are kept by market, not by broker:
    `STK:<symbol>` or `FUT:<exchange>:<root>:<YYYYMM>`, plus bar size, what
    was shown, and the rth flag.
  - **What is kept.** Intraday and daily bars alike, each exactly as the
    broker gave it, with the backend that served it.
  - **Per-backend rules (`SOURCES`).** Each backend declares:
    - whether it takes an end;
    - whether `use_rth` changes its bars;
    - how it stamps a daily bar;
    - whether its daily windows are served;
    - what "N D" means on an intraday bar.
  - **Ironbeam's daily stamp.** Its stamp at the session's end is keyed by
    the session's date.
- **Past windows** are served from bars.db when kept spans cover them. On
  Ironbeam, which takes no end, a window not kept is read up to now, kept,
  and then answered, so a past window works there at all for the first time.
  - A daily window ending on a weekend is the run kept to the Friday before.
  - A run that began at the contract's first bar serves a longer window
    whole.
- **Live reads** still go to the broker, but only for the bars since those
  kept (the newest two kept are read again). The answer is the kept history
  plus the broker's bars, and its last bar is the broker's.
- **IBKR unchanged where its shape is relied on.** Its daily windows and
  intraday windows in days go to IBKR as before (kept all the same), and
  every bar comes back exactly as IBKR gave it.
- **`daemon.py`.** Every bars call goes through `Broker.bars`. A fault in the
  store only sends the call to the broker as asked.
- **`db.py`.** broker.db no longer creates `bars` and `bar_spans`. An older
  broker.db keeps its tables, and nothing reads them. Moving them into
  bars.db is each instance's own step.

### Tests

- `tests/barstore_offline.py`, now on bars.db.
  - **IBKR's SKIL checks:** unchanged in meaning, all pass, plus a live read
    over kept bars.
  - **Ironbeam's own MES H27 answers** (`tests/data/bars-MESH27-ironbeam-20261217.json`):
    - kept by the session's date;
    - a past daily window served for a request that names no exchange;
    - a live daily read asking for "3 D" and coming back as 40 sessions;
    - the minute still forming left unkept and returned last;
    - a weekend end;
    - a run from the contract's first bar;
    - the read-up-to-now for a window not kept.
- `tests/ironbeam_offline.py` and `tests/control_offline.py`: ALL PASS.
- **On the futures instance** (2026-12-17):
  - a 250-session history read twice comes back in 0.01 s, from bars.db;
  - the trader's scan of 33 contracts runs in 13 s once its months are
    kept, where it took 94 s alone before.

## [2.23.0] — 2026-12-17 — memory only at the gate

### Why

The owner's ruling holds that memory belongs in the trader's path, not
beside it. 2.22.0 put the gate in the path and left the side channel
running: a block after every read (bars, quote, news, depth, contract
details, and the control calls). That was the noise that put 33 blocks in
90 minutes on 2026-12-16, none of them named. It also showed the stock's
situation records, which the gate already shows at the entry.

What only the read block carried was what happened to the trader in that
stock. The gate showed one past trade found by a search, and the search
need not return the same stock: SKIL was traded three times on 2026-12-16,
-$936.23 in all. One trade was too few anyway. The trades read alike to
the embedder (cosines 0.73-0.83), and at SKIL's entry the one shown was
LIDR's, not NWGL's, whose lesson bore on it.

### Changed

- **Reads show nothing.**
  - The PostToolUse hook now fires only on `bars` and `quote`
    (`hook.MATCHER`) and prints nothing.
  - `/context` only observes what the read tells of the stock's situation
    (`Situations.observe`: its price, its gap), keeps it for the gate, and
    answers `""`.
  - Read blocks, their labelling, `instruments()` and the per-session
    once-only lines are gone.
- **A hold shows the stock's own history**, not left to a search:
  - Its closed trades in the stock, counted (n, won, net), with the newest 5
    in its own words (the experience text), or their numbers where no words
    were kept.
  - Then, as before, the situation records and records by how it enters (at
    an entry) or its stop-move counts (at a stop change).
  - Then the 3 closest of its other past trades, by search, the stock's own
    left out (was 1).
  - Then what the main store holds of the stock that is shown nowhere else:
    the broker's refusals, the control plane's reports, the owner's words.
- `Situations.lines(symbols, at)` renders every line. `/health` drops
  `blocks`.

### Proved

- `tests/memory_decisions_probe.py`: FRVO-20261216194402's recorded enter
  call is held with its earlier FRVO trades (counted, in its own words),
  FRVO's situation records, its records by how it enters, and its closest
  other trades.
- `tests/memory_service_probe.py`:
  - a bars read prints nothing;
  - with no situations configured, or with the service down, an enter
    call goes through.
- `tests/memory_situations_probe.py` and `tests/memory_experiences_probe.py`
  are moved to `observe`/`lines`.

## [2.22.2] — 2026-12-17 — the control plane on Ironbeam

### Why

The futures trader moves onto the control plane, and the control plane has
been proved only on IBKR paper (`docs/control.md`, "Not yet run on
Ironbeam"). Its order paths are proved on a real account, and Ironbeam's demo
account is the one there is.

### Tests

- `tests/control_paper.py --backend ironbeam`: the same end-to-end run on
  Ironbeam's demo account. The default mode, `--fill`, `--more`, `--shim`
  and `--left` run there; IBKR's run is unchanged (`--backend ibkr` is the
  default, and its broker.toml, prices and waits are as before).
  - **Demo only.** Its daemon's broker.toml is written with
    `environment = "demo"`, `api = "v3"` and no host, and no argument
    reaches them. It is read back through the daemon's own loader before
    anything starts, and the run is refused if it names anything else.
  - **Secrets.** The daemon reads `secrets.toml [ironbeam]` from HOME, which
    is the temporary home. `--secrets PATH` names the file. It is checked
    for `username` and `api_key` and copied there with mode 600. Only key
    names are printed, never a value.
  - **The contract.** `--symbol MES` (the default) takes the root's
    nearest month from `contract_details`, the backend's own resolution.
    A month within 8 days of its last trade is passed over, so on
    2026-12-17 that is H27, not Z26, which expires 12-18.
    `--symbol XCME:MES.H27` names a month. Quantities are 1 or 2 contracts.
  - **The tick.** Every price the test computes is put on the contract's
    `min_tick`: the limit 15% under the market, the stops, the target, the
    manage move. The run stops if Ironbeam gives no `min_tick`. Offsets are
    ticks: the target is 2 under the bid, the manage move is 4, the trail
    is 4, and the timed flatten's offset is 1.
  - **Its own orders only.** v3 knows an order's owner by the client id in
    its `clOrdId`, so the role ids stay 94/95, never the instance's 30/80.
    The run stops if orders under its id are already working. The trading
    modes also stop if the account already holds the contract, since
    `flatten` and `close_position` close a whole position. `--left` lists
    only this client id's `cp:` orders, because the instance's control
    plane tags its own orders `cp:` too.
  - **Pacing.** Every wait polls at most once a second (IBKR's 0.2 s is
    unchanged). Ironbeam allows 10 requests a second per login, with a
    15–30 s lockout past that.
  - **The quote check.** Ironbeam's quote carries no `data` flag. The check
    is that the quote is two-sided and its last trade is under 2 minutes
    old, which catches demo's 10-minute-delayed free feed.
  - **SKIP, printed with the reason:**
    - the paper Gateway port guard;
    - the premarket range, when the plane says it does not apply to the
      contract right now (no session before its regular open, or no
      regular session still ahead today);
    - `--stop-through` and `--stop-timing`, which measure IBKR's handling
      of stops before the open (stop-limits with `outside_rth`, warning
      399). Nothing is started for them: no sign-in, no request.
  - `--more`'s "a stop cancelled at the broker: placed again once" is
    Ironbeam's GTC stop expiring at the session close. The run's own
    `cancel_order` on the resting stop brings it on, as on IBKR.
  - Run on the demo account 2026-12-17 13:56–14:02 UTC, with the futures
    instance's broker stopped:
    - `--left`, the default mode and `--only-fill`: ALL PASS.
    - The fill run covered: entry filled; stop resting at the broker; target
      sold at the bid; stop resized; plane restarted with no second stop;
      `manage` moving the stop in place, same order; flatten.
    - `--more`: everything passed but the timed flatten's price check. It
      priced 1 tick under the bid, but the report's quote is read when the
      broker answers, and Ironbeam's `close_position` took 1.8 s while MES
      moved a tick. That check now allows a tick of movement on Ironbeam.
  - IBKR's broker.toml is byte-identical to the one written before.
- `docs/control.md`'s "Not yet run on Ironbeam" stands answered by these
  runs, except a stop that the broker itself expires at the session close.
  The run's own cancel stands in for that. A stop ended a second time is not
  placed a third, so a position held over two closes needs `manage` again.

## [2.22.1] — 2026-12-17 — Ironbeam positions

### Why

From 2026-12-14 the futures trader's Ironbeam demo account listed positions
its own fills did not add up to. Ironbeam's raw list at 2026-12-17 12:37 UTC
held six records, each with its own `positionId`:
- MES short, though a fill at 7015 on 12-16 closed it (its +$170 went into
  cash);
- 6J short 1, M6E as 3 and as 1, where the fill ledger put 6J flat and M6E
  short 1;
- 6A twice, from one sell Ironbeam reported twice (17 ms apart, two ids, an
  order for 1).

The list was taken at first for a stale one, and the fill ledger for the
truth. 12-17 settled it the other way:
- `close_position` sized from the list and bought 2 6J at 12:23 UTC.
- The trader sold 1 back, trusting the fills, and the list then showed
  short 1.
- At 13:14–13:16 the trader bought back every listed position.
- Ironbeam then listed nothing, with no margin, and net liquidity went from
  $51,028.75 (cash $51,285, open equity −$256.25) to $51,005, all cash.

The fill ledger at that moment held long 6J 1, M6E 3, MES 1 and 6A 1:
positions the account did not have, against which every later realized P&L
would have been figured.

### Changed

- **Ironbeam's listed positions are the account** (`ironbeam.py`
  `FillLedger.reconcile`). Every `positions` read brings the fill ledger's
  basis to the list. A contract whose basis differs is seeded again from the
  listed net and the rows' average price, logged, and kept under
  `reconciled` in `fills.json` with both numbers. Realized P&L, which memory
  reads from `account_fills`, is then figured against the account's own
  book.
- **Repeated fill reports** (`FillLedger`). A fill whose
  `fillTotalQuantity` is not above what its order has already filled, or
  that would take the order past its `quantity`, is kept under `duplicates`
  in `fills.json`, logged, and left out of the fills and the basis. v3's
  `fills()` now passes `quantity` and `fillTotalQuantity` through.
- **`positions`** rows carry Ironbeam's `position_id` and `date_opened`. One
  contract can be several rows; its position is their sum.
- **`close_position`** sizes from the list, as before. The `tools.py`
  contracts say so.
- `docs/ironbeam.md`: repeated fill reports; the list is the account.

### Tests

- `tests/ironbeam_offline.py`: the ledger against the demo account's fills
  of 12-14..17, its 12-17 12:37 list and the 13:14–13:16 buy-backs. It
  covers:
  - the repeated 6A report set aside;
  - an order filled 1 and 1 kept whole, and a contract with no running total;
  - the basis brought to the list with both numbers kept, and a second read
    moving nothing;
  - `close_size` from the list;
  - the buy-backs closing the listed shorts with a realized P&L (MES from
    the list's 7049);
  - the basis flat once nothing is listed.
- `tests/control_offline.py`: ALL PASS (the control plane is unchanged).
- `tests/ironbeam_raw_account.py --v3`: Ironbeam's v3 balances, fills and
  positions, read-only, with the positions counted by `positionId` and
  netted by contract.

### On the trader's host (by hand, broker stopped, 2026-12-17 13:40 UTC)

- `fills.json`: the repeated 6A report (…212171) moved to `duplicates`, and
  the basis for 6J, M6E, MES and 6A H27 set flat, as Ironbeam lists. Backups
  are `fills.json.backup` and `broker.db.backup`.
- `broker.db`: the same 6A report's row deleted from `account_fills`.
- The `equity_snapshots` of 12-15..16 are left as recorded. They are what
  Ironbeam's book was worth, and that book is the one that settled.

## [2.22.0] — 2026-12-17 — the memory gate

### Why

Memory sat beside the trader. It guessed when the trader was deciding (a
watch had fired, an entry was armed, a position was held) and spoke then,
and it missed whenever the trader decided some other way. On SKIL and on
FRVO (2026-12-16), the closest past trade reached the trader after the
fill. Even when it did speak, it was one block among the session's reads
(33 in 90 minutes that day, none of them named). The owner judged it the
wrong design (2026-12-16) and asked for memory in the trader's path
(2026-12-17).

Every entry and every stop change goes through an enter or manage call, so
memory now stands there.

### Changed

- **The gate.** `memory/hook.py` runs on PreToolUse of
  `mcp__control__(enter|manage)` (`docker/agent-run` registers it) and asks
  the service's new `POST /gate`:
  - The first such call on a stock in a session is held. It comes back
    denied, and the reason is the trader's memory of that decision. For an
    entry, that is the stock's situation records, its records by how it
    enters, and its closest past trade in its own words. For a stop change,
    it is how moving its stop by hand has gone, and its closest past trade.
    Steps follow: name what applies, then call again.
  - For the next 10 minutes, a call of the same kind on that stock goes
    straight through.
  - A flatten is never held. A hook that fails, times out or finds the
    service down prints nothing, and the call goes through.
- `memory/service.py`: the read-time decision guess is gone, and with it
  what 2.21.1 added to it for a resting order (`decision()`,
  `decision_blocks()`, `decision_counts()`). A read's block is the stock's
  facts and situation records, as before 2.20.0. `/health` counts
  `gate_holds` and reports `gate_error`.
- `memory/situations.py` `lines(repeat=True)`: every line, none of them
  marked shown. At the decision the whole record is shown, not only what the
  session has not seen yet.

### Added

- `tests/gate_deny_probe.py` measures, on Claude Code 2.1.346 under
  bypassPermissions as ccloop runs the trader, that a PreToolUse deny holds
  an MCP call:
  - the server got one call of two;
  - the model read the reason and called again;
  - the held call is in the transcript as a tool_result with
    `is_error: true`, its content "PreToolUse:<tool> hook error: <reason>",
    which the labeller reads.
- `tests/memory_decisions_probe.py` (rewritten from 2.21.1) runs the gate
  on FRVO-20261216194402's recorded enter and manage calls, on the live
  record.

## [2.21.1] — 2026-12-17 — memory at the entry

### Why

Memory was to speak when the trader decides an entry (2.20.0), and on
2026-12-16 it never spoke at one. Its closest past trade reached it after
the fill on SKIL and on FRVO-20261216194402. smallcaps' cycle 24 review
found three reasons:

- An enter call named no stock. The service finds a call's stock by
  instrument ids, and a control call has none: its input is the symbol as
  the trader wrote it, and its answer is the task. There were 7 enter calls
  that day and no block after any of them.
- A resting buy-stop's task stays "armed" for a third of a second, then
  "working" until the fill. Only "armed" counted, so FRVO's buy-stop rested
  5 minutes, read twice, with nothing said.
- A bars read gave no situation beyond the phase. The trader read FRVO only
  by bars before the entry, and its price and gap records first reached it
  15 minutes after the fill.

### Fixed

- `memory/service.py` `instruments()`: the task a control call answers
  with (`{"task": N, "kind": ...}`) is looked up in `control.db` for the
  instrument the control plane resolved.
- `memory/service.py` `decision()`: an enter task "armed", "firing" or
  "working" (at the broker, unfilled) is an entry being decided.
- `memory/situations.py` `lines()`: a live bars read (no `end`) is taken as
  the quote it implies. Its last close is the price; the prior close comes
  from the day's quotes or daily bars. A fresh quote's features stand
  beside it.

### Added

- `tests/memory_decisions_probe.py` replays the recorded FRVO calls of
  2026-12-16 on the live record, read-only. On 2.21.0 the enter and manage
  calls named no stock, and the resting buy-stop was not an entry.

## [2.21.0] — 2026-12-16 — bars kept

### Why

The broker daemon kept no bars. A bars answer was logged with its arguments
and without its result (2026-12-16: 136 bars calls, every result empty), so
every later look at the same minutes went to IBKR again, against the login's
~60 historical requests per 10 minutes the trader itself trades on: the
memory service's situation records (rationed to 6 per 10 minutes in the
session for that reason), a cycle reviewing a trade, any analysis. And a
review could not see the bars the trader read, only bars asked again later.

### Added

- `broker/barstore.py`, tables `bars` and `bar_spans` in broker.db: every
  intraday stock bars answer, whoever asked, has its completed bars kept and
  the span it answered recorded. A request for a window that ended in the
  past, with an explicit end and a duration in seconds, is answered from the
  kept bars when a span covers it (`"kept": true` in the answer). A live
  read (no end), a duration in days, a daily bar, an end without a time zone
  or anything not a stock goes to the broker as before. A fault in the store
  sends the request to the broker; keeping never fails a call.
- `broker/daemon.py` `call`: bars asked of the store first, kept after.
- `tests/barstore_offline.py`, on IBKR's own SKIL 1-minute bars of
  2026-12-16 (`tests/data/bars-SKIL-20261216-*.json`): kept from the 14:00-14:30
  ET answer, the 14:10-14:20 window comes back bar for bar as IBKR answered it
  on its own; the cases that must go to the broker do.

## [2.20.0] — 2026-12-16 — the trader's experience, at its decisions

### Why

2.19.0 put four of the trader's past trades in a block at every read. From
11:07 to 12:37 EST the trader got 33 such blocks, 15 past trades over and
over, and named none of them. The one memory it used was a short count
("under $2, where my record is weak, 5 trades, net -$849"). Its losing
decisions came seconds after a watch fired (FRVO-20261216165001's entry) or
while it held (FRVO's stop raise at 16:57 UTC), and the experience that bore
on the raise, KYNB's, reached it three minutes after it.

### Changed

- `memory/service.py`: experiences are no longer put in every block. Memory
  speaks at two decisions: an entry (an entry just written or armed on the
  stock, or a watch on it fired within 5 minutes) and a stop (the stock is
  held). It shows the count of how that decision has gone for the trader
  and the one closest past trade; the same decision on a stock at most every
  10 minutes, an experience not again within an hour.
- `memory/experiences.py`: each trade's stop moves by hand (its manage
  tasks), in its experience and in a count by decision: never moved, raised
  while under the entry, raised only to the entry or past it. Counted by the
  decision, not by how the trade ended: at FRVO's raise, stops raised under
  the entry stood at 10 trades, 6 won, +$471.66; never moved, 18, 4 won,
  -$3,256.85. Experiences are written again in the new shape.
- `tests/memory_experiences_probe.py`: FRVO's raise and SKIL's entry on the
  live record (PASS); the closest trade is printed, and at SKIL it is not
  NWGL's.
- `docs/memory.md`, "Experiences": the same.

## [2.19.1] — 2026-12-16 — the trader's record by how it enters

### Why

The memory service counts the trader's record in six situations, and only
three ever reached it: the block a read brings holds the situation a quote
can tell (phase, gap, price). How the trader enters, where its stop sits and
how far the stock had run are decided by the entry it writes, so they are in
no stock's situation and no read showed them; in the trader's session since
10:05 EST on 2026-12-16 none of those records appears once. The one record
of its entries over ten trades was among them: "entered on a break, by a
control task" stood at 10 trades, 2 won, -$1,835.92 when FRVO-20261216165001
(11:50 EST, -$131.33) was entered that way, against 20 trades with a resting
buy-stop at +$6.74; LIDR-20261216153716 (10:37 EST, -$440.10) was entered
the same way at 9. Both trades lost; the trader learns from its records and
had never seen this one.

### Changed

- `memory/situations.py` `lines`: beside the stock's records, the trader's
  records by every feature no read has told of a stock, every value of each,
  under "Your record by how you entered", once per session until its numbers
  change. Which features are the stock's is learned from the reads, so none
  is shown before a read has told them.
- `docs/memory.md`, "Situations": the same.

### Tests

- `tests/memory_situations_probe.py` (live record, read-only): the records
  as they stood at FRVO-20261216165001's entry and the quote the trader read
  before it, handed to `lines` as the hook would. Passes with the change;
  fails without it (no line about how it entered).

## [2.19.0] — 2026-12-16 — the trader's experience

### Why

The trader repeated a mistake it had written down itself. After
NWGL-20261215195007 (a first stop 0.35 under the entry, stopped in 3 s,
-$492.15) it saved: "on a name swinging 0.4 in 3 seconds a 5% stop is inside
the noise ... size for a stop under the bounce's last real higher low, not a
tight one". On SKIL-20261216145515, 19 hours later in the same session, never
compacted, it set a stop inside swings it had measured itself ("swinging
wildly, 2.51-3.11 within three minutes") and lost $468.06. Memory recalled
facts only by ticker, the record by situation only counted, and the lesson
sat in a notes file nothing showed it at an entry. The improvement loop's
answer was a rule in the prompt per mistake; the owner: "we need experience,
we need memory, we need to learn".

### Added

- `memory/experiences.py`: every closed trade of the current trader becomes
  one experience in its own words: the trade and its first stop, what it
  wrote naming the stock before the entry, its lesson after the close (its
  note's "Why" on, else what it wrote), the situation. Kept in a store of
  its own (`experience.db`), attributed `agent`, keyed by trade.
- `memory/service.py`: at every read that brings a block, that store is
  searched with the trader's own recent sentences about the stock and the
  stock's situation now, not its ticker, with the recent session as
  `present`, so an experience comes back whenever it bears; labelled as the
  main blocks are. `/health` counts experiences and their blocks.
- `memory/situations.py`: keeps the trips and tasks it counted, for the
  experiences.
- `tests/memory_experiences_probe.py`: on the live record, at SKIL's entry,
  the block holds NWGL's experience with its lesson (PASS).
- `docs/memory.md`: "Experiences"; what is not written and the rulings, to
  match.

## [2.18.7] — 2026-12-16 — the control plane's stops

### Why

LIDR, 2026-12-16 13:03 UTC: task 369's stop rested at the broker, STP LMT
1.14 for 4,000 (perm_id 1533160164). Manage task 370 moved it to 1.155, a
sub-penny price over $1, and IBKR refused the change (201, Invalid Price);
the order stayed working at 1.14. The plane marked it Refused and reported
"THE POSITION OF 4000 HAS NO STOP AT THE BROKER". Manage task 371 adopted the
mark and never sent its valid 1.16, so the trader cancelled 371 and placed a
second stop (task 372): two 4,000-share sell stops were working for 2.5 s,
an oversell had both triggered. The false report also counted as an
unprotected position in the loop's `unprotected_per_100_positions`.

### Fixed

- `control/plane.py` `after_stop`: a refused `modify_order` of a working stop
  keeps the order as it is and reports that it still protects the position,
  at its old price; `stop_due` does not send that same move again, and a new
  stop price or size moves it. A stop refused when first placed is still
  reported as no stop. `tests/control_offline.py` `refused_move` replays the
  LIDR case.

## [2.18.6] — 2026-12-15 — the situation records' P&L, fixed

### Fixed

- `memory/situations.py` `refresh`: 2.18.5 formatted the fill marker from a
  `sqlite3.Row` (the read-only connection's row factory) with `%d`, which
  raises TypeError, so from 14:41 EST every recount failed and the records
  stayed as written at 14:35 (`situations_error` in the service's health).
  The row is made a tuple first. The offline tests do not run a recount,
  which is why they passed.

## [2.18.5] — 2026-12-15 — the situation records' P&L

### Why

The memory service recounted the trader's records by situation only when a
new fill row appeared. IBKR fills in a fill's realized P&L on the row already
there a minute or two after the fill, so a trade's loss or gain never reached
its records: TRUG lost $409.29 at 14:35 EST, and the records the trader is
shown before an entry kept it as a $0 non-win (all trades -$339.33, true
-$748.62; midday +$2,076.04, true +$1,666.75), as the improvement loop's
cycle 11 found.

### Fixed

- `memory/situations.py` `refresh`: the records are recounted when a fill
  arrives or when a fill's P&L does (the last rowid and how many fills still
  have none).

## [2.18.4] — 2026-12-15 — targets beside the stop

### Why

The control plane kept the stop at the whole position and sent a target
beside it, so the two together sold more than was held. IBKR margins that
excess as a short and refused both targets the trader's larger sizes
reached, with 201 "Available Funds are insufficient to cover the change in
margin requirements":
- YAAS, task 324, 2026-12-15 17:28:32 UTC: 1,250 at 4.80 beside a stop for
  2,500. The position went out at 4.70 on the trail, so the refusal cost
  1,250 x 0.10, about $125.
- PPCB, task 330, 17:39:05 UTC: 1,500 at 5.10 beside a stop for 3,000. The
  trader worked around it by hand: its flatten cancelled the stop, and task
  331 sold the same 1,500 at 5.09 at once.

IBKR's what-if on PPCB at 17:44 UTC, long 1,500 with its stop for 1,500
resting, priced a further SELL 1,500 LMT at +$105,697 of initial margin and
SELL 750 at +$53,035, against $39.4k of equity. Every one of the fifteen
targets it had accepted before was 400 shares or fewer. The only kind of
trade with a winning record over ten or more trades is the one that exits by
target and stop (11 trades, 11 won, +$1,425), and the trader now sizes
1,000 to 5,000 shares.

### Fixed

- `control/plane.py`: a reached target is due, and is sent only once the
  stop has given up its shares. The stop is resized to what the targets out
  leave, or stood down (cancelled, `park`) when they sell the whole
  position, so the broker never holds more exit quantity than the position.
  A target still unfilled `TARGET_LIFE_SEC` (5 s) after it was sent is
  cancelled, because its shares are not under the stop while it is out. When
  it ends, what it did not sell goes back under the stop in the same pass,
  and the target is sent again when the market is back at its price
  (`target_ended`). A target that ends `Inactive` is reported refused. A stop
  placed again after standing down is not counted as one the broker
  cancelled, and while it is stood down `stop_overdue` does not run its
  grace. An order status from an earlier order under the same tag (a target
  sent again, a stop placed again) no longer overwrites the current one.
  Ironbeam modifies and cancels orders by the same ids, so this is right
  there as well.
- `docs/control.md`: targets, the target's life, `target_ended`.
- `tests/control_offline.py` `targets_beside_the_stop`: YAAS's and PPCB's
  numbers and perm ids, step by step. Before this change the first check
  fails: the target went out at once beside the stop for 2,500.

## [2.18.3] — 2026-12-15 — the memory block's stock

### Why

The memory service searched each block by the stock's names, and aimemory's
retrieval filled it with other stocks' trades: a NETG read got EHGO, TRUG,
RETO and TWG; a CGTL read got old SAIL, YEXT and PASW orders (the aimemory
session's audit of the trader's labels). The trader ignored them, rightly,
and the labeller marked each unused: blocks of noise, and labels the
memory's learner trained on.

### Changed

- `memory/service.py` `recall`: a block holds only memories that name the
  stock, plus the owner's words, through aimemory 0.18.0's `mentions` and
  `mention_exempt_kinds`, which drop a memory before the request is recorded.
  Outages name no stock and are no longer in a stock's block.
- `docs/memory.md`: the same.
- `tests/memory_offline.py`: the service's block for a traded stock holds only
  memories that name it. With lexical retrieval (the test loads no embedder)
  the old search was clean as well, so this guards the wiring rather than
  reproducing the stray memories, which came from vector retrieval. The test
  also read a ticker with its trailing colon from the closed-trade text and
  failed on it.

## [2.18.2] — 2026-12-15 — the base image's build

### Why

The image takes aimemory at its newest commit, but in the step that also
installs aitrader's own code, so Docker reused that step from its cache
whenever aitrader's code had not changed and the image kept an old
aimemory. On 2026-12-15 smallcaps-memory ran aimemory 0.17.0 (92c1fef) after
0.17.1 and 0.17.2 were pushed; 0.17.2 (83258c8) fixes the reply labels the
memory's learner trains on, which 0.17.0 wrote false (28 of 28 "used" labels
on 27 hand-checked requests, per the aimemory session's audit).

### Fixed

- `Dockerfile`: an `ADD` of aimemory's branch head before the step that
  refreshes it, so a new commit reruns that step and an unchanged one keeps
  the cache.

## [2.18.1] — 2026-12-15 — the stop while it fills

### Why

The control plane kept the resting stop at the position's size by sending
the position as `modify_order`'s quantity. IBKR takes that quantity as the
order's total, filled shares included. So when a stop filled in parts, each
part made the plane shrink it a second time, and the stop ended Filled with
shares still held and no stop: ATPC (task 277, 12:01 UTC 2026-12-15) went
1,500 → 1,200 → 955 with 545 already filled, leaving 545 unprotected; AUUD
(task 282) 800 → 600 with 200 filled, leaving 200; CNEY (task 300) 1,000 →
900 → 800 → 700 with 500 filled, leaving 300; LAES (2026-12-03) 470 → 300
with 270 filled. The follow-up resizes failed with "no open order with that
id", IBKR code 434 (size below filled), or IBKR cancelling the stop outright
on a rejected revision (code 202, ABSI task 288, 8 shares left). Each left
a position the trader had to flatten by hand: four of the five stop
refusals reported between 2026-12-14 15:02 and 2026-12-15 15:00 UTC.

### Fixed

- `control/plane.py` `stop_due`: the stop's size is what it has not filled
  (its quantity less its own fills, matched by perm_id). A stop that is
  filling already matches the position and is left alone; while the
  broker's status shows more filled than has arrived, nothing is sent; a
  resize for any other reason sends what it filled plus the position.
- `stop_moved` reports the shares the stop still covers, not its total.
- `tests/control_offline.py`: "a stop that is filling", on ATPC's recorded
  stop and fills; fails on the previous code.
- `docs/control.md`: the stop's size.

## [2.18.0] — 2026-12-15 — the trader's record by situation

### Why

The small-cap trader lost $1,043 in five trades between 06:42 and 07:28 EST
on 2026-12-15, four entered premarket after the stock had already run; over
its account's 49 round trips the 20 opened between 07:00 and 09:30 ET won 3
and lost $2,189. Its memory remembered each trade, but nothing showed it,
before the next entry, how trades like it had turned out. The owner: memory
is for learning from previous mistakes, not only remembering. aimemory
stores what code counts and refuses generated lessons, so the learning is a
count: the trader's record in each situation, kept in aimemory, shown when
it looks at a stock. Reviewed with the aimemory session (`/src/aimemory`),
which agreed the definitions belong to the app and the counts in aimemory as
keyed facts.

### Added

- `aitrader/memory/situations.py`: loads the app's situations module
  (`[memory] situations` in broker.toml), recounts the trader's record per
  trader and situation from the fills whenever they change, writes each
  changed record into aimemory as a keyed observed fact with `observed_at`
  the newest trade it counts, and adds the records of a stock's present
  situation to the hook's block, once per session until they change.
- `docs/memory.md`: "Situations".

### Changed

- `aitrader/memory/service.py`: runs it every 30 s where configured; its
  error and record count in `/health`.
- `aitrader/memory/config.py`: `[memory] situations`, empty by default (the
  futures trader defines none).

## [2.17.4] — 2026-12-15 — the memory doc

### Why

`docs/memory.md` listed the calls that bring the trader a memory block as the
broker's reads and the control plane's `watch`. The hook (`hook.MATCHER`, and
the matcher agent-run registers, read from the trader's settings on
2026-12-15) also fires on the broker's `depth` and the control plane's `enter`
and `manage`. Improvement-loop sessions read this doc to learn what the
trader is shown.

### Changed

- `docs/memory.md`: the list of calls matches the hook's matcher. No code
  changed.

## [2.17.3] — 2026-12-14 — the base image's build

### Why

The Dockerfile copied the code in before `pip install "./aitrader[all]"`, so
any change to the code, a docstring included, reinstalled every dependency of
every extra (aimemory and its ML runtime among them) on the VM's two CPUs.

### Changed

- `Dockerfile`: every dependency is installed from `pyproject.toml` alone,
  before the code is copied, so a code change reuses that layer. After the
  copy: the package with `--no-deps`, the direct-URL dependencies (aimemory)
  again at their newest commit with `--no-deps`, as every build took them
  before, and `pip check`, which fails the build if a newer commit needs a
  package the cached layer does not have.

## [2.17.2] — 2026-12-14 — the scanner's description

### Why

The small-cap trader's movers reports grade it against every listed gainer.
Of 74 gainers it saw late or never (all its reports to date,
`/src/smallcaps/tests/late_movers_analysis.py`), 35 were missing from its
scans because of filters it set itself, most often a minimum volume: a stock
early in its move has not yet traded the floor, so the scan leaves it out
until the move is well along. Live, the same moment: TOP_PERC_GAIN with no
floor returned 17 of 17 market gainers ($1-30), the trader's own form (volume
>= 300000) 13 (`tests/scanner_vs_market_probe.py`). The tool's description
did not say what its filters do; it is what the trader reads.

### Changed

- `scanner`'s description: IBKR scans the whole market and returns only what
  the filters leave; `above_volume` is shares traded so far today, so a floor
  drops a stock early in its move; the price bounds are the current price;
  market cap is in millions of USD; at most 50 rows; a row carries no price,
  change or volume.

### Added

- `tests/scanner_vs_market_probe.py`: the daemon's scanner, as a trader asks
  it and without a volume floor, against Alpaca's market-wide movers at the
  same moment.
- `tests/alpaca_market_data_probe.py`: what Alpaca's market data gives live on
  an account's keys (the movers screener is live and built on consolidated
  data; recent SIP snapshots are refused on the free plan, IEX's are live).

## [2.17.1] — 2026-12-14 — the services' startup refusals

### Why

A broker.toml that is missing reads as an empty one (the daemon runs on its
defaults), so `aitrader-memory` and `aitrader-control` refused to start with
"broker.toml has no [memory] table" when the file itself was not there. Seen
on smallcaps while its VM shut down and the home was already unmounted: the
file had the table, the message sent the reader to the config instead of the
mount.

### Changed

- `aitrader.broker.config.absent(table)`: the reason a table is missing,
  `<path> does not exist` or `<path> has no [<table>] table`. Used by every
  refusal that names a table: `aitrader-memory` and `aitrader-control` at
  start, `control-mcp` at start, and the control client (`no control plane:
  <reason>`). The loaders are unchanged.

## [2.17.0] — 2026-12-14 — the traders' memory (aimemory)

### Why

Each trader is to keep a memory of what actually happened to it (fills,
closed trades and their results, refusals, withholds, outages, the owner's
own words), written by code and put in front of the trader when it looks at
an instrument, with aimemory as the library.

### Added

- **`aitrader/memory/`**: `aitrader-memory`, the service that keeps an
  instance's store (writer from `broker.db` and `control.db` cursors, the
  block for a hook, the labeller from the transcript), and
  `aitrader-memory-hook`, what Claude Code runs (PostToolUse on the broker's
  and control plane's instrument reads; UserPromptSubmit for the owner's
  lines). On per instance with a `[memory]` table in `broker.toml`;
  `docker/agent-run` registers and removes the hooks to match. The `memory`
  extra brings aimemory from GitHub at its newest commit (so the base image
  installs git). Procedures off.
- `tests/memory_offline.py` (the writer over snapshots of both instances'
  real data: 242 and 29 fills, 86 and 12 closed trades each with its outcome,
  nothing written twice across a restart, no trader-written tag or reason
  and no paper/demo/live word in any text) and
  `tests/memory_service_probe.py` (the service and hook end to end with the
  real embedder); both pass.
- **`docs/memory.md`**: what is written and by what (an `aitrader-memory`
  service reading `broker.db` and `control.db` from cursors, so a restart
  misses nothing), the episode (one per trade, flat to flat), how a block
  reaches the trader (`PostToolUse` on the reads that put an instrument in
  front of it, never at the order call, where it would arrive too late to
  bear on it), how replies are labelled (from the transcript, with `present`
  that leaves the block out), what is deliberately not written, procedures
  off, and the open decisions.
- `tests/hook_events_probe.py`: `--claude-dir` (measure the Claude Code
  version the trader runs) and `--wait` (a wait past Claude Code's 30-minute
  idle abort).

### Measured

- With Claude Code 2.1.332 (the trader's version) under ccloop: a line typed
  into the session while a blocking MCP call runs is queued and fires
  `UserPromptSubmit` at once, with its text. An earlier probe on 2.1.346
  reported such a line never submitted; it had sent the text and Enter in one
  burst, which the TUI takes as a paste, so the Enter became a newline.

## [2.16.0] — 2026-12-14 — the base: the Alpaca backend and the package split

### Why

`/src/trader` trades on Alpaca, and aitrader is becoming the base that every
trading app installs (`docs/packaging.md`): the broker daemon, its MCP
server, the control plane and the dashboard. The base had no Alpaca backend
since 2.0.0 removed the old router and its adapters.

### Added

- **`aitrader/broker/backends/alpaca.py`** (`docs/alpaca.md`): an Alpaca
  account (US stocks, crypto) behind the broker's tool surface, on plain REST
  and Alpaca's two WebSocket streams. `broker.toml` `backend = "alpaca"`,
  `[alpaca] environment` (paper or live), `quote_feed`, `bars_feed`; keys in
  `secrets.toml [alpaca]`.
  - Method bodies from `/src/trader`'s `trader/brokers/alpaca.py`, off the
    alpaca-py SDK, whose closed enums once emptied `/src/trader`'s whole stock
    universe over one unknown exchange and whose requests had no timeout.
  - Every price `/src/trader`'s adapter chose for its caller is gone: a crypto
    stop is refused (send `STP LMT` with your own limit), a crypto bracket is
    refused (Alpaca has none; the control plane's `enter` holds exits), a
    bracket's stop is a plain stop unless `stop_limit_price` is given.
  - Roles ride in each order's client_order_id (`ai<client id>:<order_ref>:
    <8 hex>`), so who placed an order survives a restart with nothing kept
    locally; a bracket's legs are kept under their entry.
  - A modify is a replacement on Alpaca: the answer is the new order with the
    same order_ref, and the old one reads Replaced with no order_ref, so the
    control plane never takes a trailed stop's replacement for a cancelled
    stop and places a second.
  - `close_position` cancels its own orders on the symbol and waits for them
    to end before closing: Alpaca refuses a close against a resting stop.
  - Hours from Alpaca's calendar (pre-market through after-hours, the regular
    session, holidays, early closes) in IBKR's hours format; crypto
    continuous.
  - Fills from the FILL activities with realized P&L by average cost; the
    trade-updates stream pushes order status and fills; watched symbols tick
    from the market-data stream.
- **`get_order`**, a 28th tool on every backend: one order by `perm_id` (or
  `order_id`), whoever placed it and whatever its status. A program that
  polls for a fill, or finds an order whose placement answer was lost, had
  only listings (open, and completed today); `/src/trader` looks orders up by
  id in its monitor and its close. Reach is the broker's: IBKR open and
  today's completed, Ironbeam the current session, TradeStation 90 days,
  Alpaca any order.
- **`docs/packaging.md`**: aitrader as one distribution with an extra per
  component, the apps that install it, and what stays in each app.
- **The package split** (`pyproject.toml`): the base install is the broker
  core (`mcp`, fastapi, uvicorn, tzdata); `ibkr`, `ironbeam`, `tradestation`,
  `alpaca`, `control`, `dashboard` and `watchdog` are extras bringing only
  their component's libraries, and `all` brings every one (the image installs
  `aitrader[all]`). A futures app no longer installs `ib_async`, an Alpaca app
  no longer installs pandas. A daemon started for a backend whose extra is
  missing stops at once naming it (`backends.MissingExtra`), rather than
  with an import traceback.
- `backends/ibkr_hours.py` is `backends/session_hours.py`: it has been the
  hours format of every backend since Ironbeam and TradeStation rendered
  their exchange calendars into it, and the IBKR backend is now one extra of
  several. (Not `hours.py`: `hours` is a local name in the backends that use
  it.)
- `aitrader/report.py`: the report config, read-only database access, time
  and money formatting and the mail, which `futures_report.py` imported from
  `movers_report.py`. A report no longer imports another report.
- **The apps broken out**: `/src/smallcaps` and `/src/futures` now hold each
  trader's own things: its report (`aitrader-movers-report`,
  `aitrader-futures-report`, removed from the base with their docs and
  `scripts/daily-report`), its prompt, its compose services, its config
  templates, and for smallcaps the Codex runtime (`docker/Dockerfile.codex`,
  `docker/codex-run`, removed here). The base image is `aitrader-base`; each
  app builds its own image `FROM` it under the tag the stack already runs.
  `scripts/clean-appledouble` takes a directory, so an app's build cleans its
  own tree.
- **`docs/integrating.md`**: for a Claude Code session in another project
  that is to trade through aitrader, so a new trader (`/src/largecaps`) or an
  existing program (`/src/trader`) can be built from the docs alone: an AI
  trader as an instance (its project, home, the names and ports that must
  differ, config, services, what the runtime does by itself, the prompt's
  tools), a program as a caller of the daemon (protocol, contracts, answers,
  behaviour), and `/src/trader` on Alpaca as the worked example, its
  `Broker` ABC mapped method by method with the gaps named.
- Tests on a real account: `tests/alpaca_readonly.py` (every read tool and
  both streams), `tests/alpaca_daemon_readonly.py` (the daemon on this backend
  end to end, and no account number anywhere in `broker.db`),
  `tests/alpaca_paper_orders.py` (the order path on a paper account).

### Fixed

- **Order ids that are not numbers were refused at the trader's tool
  schema.** `tools.py` typed `order_id` / `perm_id` as `int` on
  `modify_order` and `cancel_order`; broker-mcp builds the model's tool schema
  from those types and validates every call against it, so an Alpaca UUID,
  or an Ironbeam v3 bracket exit (`830228795168448.SL`), never reached the
  daemon. Now `int | str` (and on `get_order`); checked against broker-mcp's
  own argument model with a UUID, a `.SL` id and a number.
- **`close_position` cancelled the caller's stop before checking the close it
  was asked for, on every backend.** Each cancelled the role's own orders on
  the contract first and built the closing order after, so a close refused
  for its arguments (an order type, a missing limit; on Alpaca a crypto close
  at the default DAY) returned an error with the position's resting stop
  already gone. Found on Alpaca paper; IBKR, Ironbeam (v2 and v3) and
  TradeStation had the same order of steps. Now the order is built first, and
  nothing is cancelled unless it is good.
- Alpaca, found by trading brackets, trailing stops, crypto and partial fills
  on paper:
  - **A trailing stop modified by an amount changed its percent.** Alpaca's
    replace takes one `trail`, in the unit the order trails by: a 5% trail
    sent `trail_amount=0.50` became a 0.5% trail, an order nobody asked for.
    The unit given must now be the order's own; the other is refused, naming
    it. (`trail_percent` had been refused outright.)
  - **A bracket's stop vanished from `open_orders` once its entry filled.**
    Alpaca's open listing leaves out a `held` leg; the held legs are now read
    from their entry, so `open_orders` and `close_position` see the stop.
  - **A bracket leg could be stuck as nobody's.** Its first stream event can
    beat the placement answer that records the legs; the "nobody" found then
    was cached for the process's life, so the leg listed with no order_ref
    and its stop was refused for modify. A bracket-class order's unknown
    owner is no longer cached.
  - A leg listed or replaced on its own carries its entry's `parent_id`.
  - A crypto order at a tif other than GTC or IOC is refused before it is
    sent, saying so, instead of Alpaca's 422.
  - A TRAIL order's `trail_stop_price` is where it triggers (it was the
    high-water mark, now `trail_high_water`), as on IBKR.

### Verified

- `get_order`: on the Alpaca paper account (a replaced order read Replaced
  with no order_ref and `replaced_by` its replacement; the cancelled
  replacement with its order_ref; the filled market buy; an unknown id
  refused), and on the IBKR paper Gateway, reading only, on a spare client id
  (`tests/ibkr_get_order_probe.py`: three of today's control-plane orders,
  filled and cancelled, found by perm_id with their tags; an unknown and a
  non-numeric id refused). The Ironbeam and TradeStation versions have not
  run against a broker.
- `tests/alpaca_readonly.py` and `tests/alpaca_daemon_readonly.py` on a paper
  account, 2026-12-14: every read answered; 102 BTC/USD ticks in 20 s; the
  daemon gave instrument ids, served the push stream, ran the recorder; no
  account number in `broker.db` or the backend's state.
- `tests/alpaca_paper_orders.py --fill` on the same paper account, 2026-12-14,
  in the regular session, 1 share of F: a tagged limit placed; modified, the
  answer the replacement with the same order_ref and the old order Replaced
  with none; cancelled; the crypto stop-market, crypto bracket and con_id
  refusals; a market buy's fill read back with its order_ref and no realized
  P&L; a resting stop cancelled by close_position before the close; flat; the
  closing fill with realized P&L; 13 order_status events from the trade
  stream, none showing the replaced order as a cancelled one under its tag.
- `tests/alpaca_paper_orders.py --fill --extended`, same paper account,
  2026-12-14, every check passed: a bracket (legs under the entry with its
  order_ref, target working and stop held after the fill, the stop modified
  under the same entry, close_position cancelling both legs, flat); a 5%
  trailing stop (trigger 5% under the high-water mark, an amount refused, 3%
  accepted as a replacement, cancelled by the close); 1,500 shares filled in
  two executions with a partly-filled read between, each execution its own
  exec_id, the close's realized P&L (−$15.00) the average-cost arithmetic;
  $25 of BTC/USD, a STP LMT stop for the whole position modified, a DAY close
  refused with the stop still working, the GTC close flat with realized P&L.
- The split, in a clean venv: the base alone imports the daemon, broker-mcp,
  the control plane and the watchdog; `ibkr`, `ironbeam` and `alpaca` each
  stop naming their extra; each extra's dry-run resolves exactly its
  libraries. `tests/control_offline.py` and `tests/version_consistency.py`
  pass.
- Found by those runs and fixed: an RFC 3339 stamp with an offset (`-05:00`)
  lost its zone, so `status` reported Alpaca's clock five hours early; the
  news tool called Alpaca's news single-source, which its articles disprove.

## [2.15.1] — 2026-12-01 — the futures report

### Why

The first futures report called the session ending 2026-12-01 a −$539 day.
The owner's dashboard said +$185 for "1D" the same evening. Both were wrong
for the question asked, in different ways:

- The report summed the session's closed trades only. Futures settle daily,
  so a position held through a session gains or loses in that session: the
  euro short made about +$140 while the gold short lost $539, and the
  account's equity went from $50,908 at the session's open to $50,534 at its
  close, −$374.
- The dashboard's 1D is Ironbeam's own daily P&L, which runs from the last
  settlement price: by evening it is already the next trading day's (the
  euro short marked from the 2026-12-01 settlement, 4 × 12,500 × 0.0037).

### Changed

- **Session P&L is the account's equity at the session's close against its
  open**, from the recorder's snapshots (every 15 minutes, so each end can be
  up to 15 minutes early), split into closed trades and the rest (open
  positions and fees). With no snapshot it falls back to closed trades and
  says so.
- "Month realized", "Positions now" and "as of" say what each number is:
  positions and net liquidation are the broker's last read, not the
  session's close. The footnote says why the dashboard's 1D differs.

### Deployed

- `aitrader:latest` rebuilt; the corrected report mailed by hand.

## [2.15.0] — 2026-12-01 — the futures report

### Why

The owner asked for the futures trader's counterpart of the small-cap
movers report. The futures trader holds a few micro contracts across asset
classes for hours or days, so a list of the day's gainers says nothing about
it; what carries over is the question of what moved and whether the trader
was in it, plus the account itself.

### Added

- **`aitrader-futures-report`** (`aitrader/futures_report.py`,
  `docs/futures-report.md`). For the CME session ending on the day:
  - the account: positions with their unrealized P&L and the stops resting
    for each (a position with no stop, or stops for more than it, in red),
    the session's fills, month-to-date realized P&L by trade date;
  - every market on the instance's commission schedule (micros counted under
    their full-size market), each its most active nearby month, ranked by
    the session's move in ATRs, not percent, with the move in dollars per
    contract and what the trader did in it (calls, orders, fills).
  - Market data from the instance's broker daemon under the dashboard's role.

### Changed

- `scripts/movers-report` is now **`scripts/daily-report --kind
  movers|futures`**; the futures job mails at 16:30 CT, after the 16:00 CT
  close. The movers report's `mail()` takes a subject, so both share it.

### Deployed

- `aitrader:latest` and `smallcaps:latest` built (2.15.0). No container of
  either instance was recreated: the futures containers stay on 2.9.2 (the
  rollback tag `aitrader:2.9.2` is kept) and move to 2.15.0 when next
  recreated.
- `~/aitrader/.config/aitrader/report.toml` written (mail only); launchd job
  `com.aitrader.aitrader.futures-report` installed, weekdays 16:30 CST.
- The report for the session ending 2026-12-01 mailed by hand.

## [2.14.0] — 2026-12-01 — the movers report

### Why

Warrior mailed the owner a page every weekday: the day's biggest small-cap
gainers and what warrior did with each. It stopped when warrior was retired
(its launchd job went with it on 2026-11-28), and the small-cap trader that
replaced warrior had nothing like it. A trader that never has the day's
movers in front of it trades nothing right however well it reasons; the
page says, every day, whether it did.

### Added

- **`aitrader-movers-report`** (`aitrader/movers_report.py`,
  `docs/movers-report.md`). The day's top ten gainers from Alpaca's SIP
  history (prior close $1–$20, volume ≥ 1M, ranked by the high over the
  prior close), each with its first +10% and +50% minute and what the trader
  did: when it was first in front of it (a scan, or a call of its own naming
  it), the control-plane tasks it set and what became of them, its trades.
  Then every trade of the day with IBKR's realized P&L. Mailed as HTML with
  a text part; saved to `<state_dir>/reports/`. Reads the instance's
  databases read-only; for the owner, never the trader.
- **`scripts/movers-report`**: runs it in the instance's image on the Mac,
  times in the Mac's zone; `--install` adds the launchd job
  `com.aitrader.<instance>.movers-report`, weekdays 16:30 ET, which needs
  nothing from `/src`.
- **The broker keeps scanner results** in its action log (`RESULT_KEPT`),
  so the report can say when a stock was first in a scan the trader ran.

### Two differences from warrior's report, both found on its first day

- **Split-adjusted bars.** TRUG reverse-split on 2026-12-01: its raw prior
  close was 0.257, so a +204% day fell under the $1 floor.
- **Every listed stock, not only those Alpaca trades.** Alpaca marks OMH
  (+237% that day, traded twice by the trader) not tradable.

### Deployed

- `smallcaps:latest` built; `smallcaps-broker` recreated (scanner results
  kept from 2026-12-01 19:57 CST). The other smallcaps containers stay on
  2.13.0: nothing they run changed.
- `~/smallcaps/.config/aitrader/report.toml` written from warrior's Alpaca
  keys and mail account; the launchd job installed (weekdays 15:30 CST).
- The report for 2026-12-01 mailed by hand (twice: the first run's outcome
  was not captured).

## [2.13.0] — 2026-11-30 — what the small-cap trader is shown, and the stop's remaining paths

### Why

The small-cap trader's first two trades were the same trade: a buy on the
break of the day's (then the pre-market's) high, stopped out minutes later.
Warrior measured that entry as the losing baseline on 15,273 events. Our own
tool surface leaned the same way, though it says nothing about what to
trade: the one example of an order's `reason`, in three tool descriptions,
was "breakout over 7740", and the scanner ran `TOP_PERC_GAIN` whenever the
trader named no scan, with a "+10% / volume" filter as its only example.
A default and an example are suggestions the trader did not reason to.

2.12.0 also left four paths of the stop outside regular hours written and
not yet seen.

### Changed

- **The scanner has no default scan.** `scan_code` is required in the tool
  and in every backend. The description lists IBKR's codes alphabetically
  (adding `MOST_ACTIVE_USD` and `TOP_OPEN_PERC_LOSE`) and gives no example
  filter values.
- **No example `reason`** in `place_order`, `place_bracket_order` or
  `close_position`: "why, in your own words, in at most 30 characters".
- The futures trader shares these descriptions and gets them when its image
  is next built.

### Added

- `tests/control_paper.py --stop-through --cases …`: the cases `long`,
  `plain`, `short`, `trail`, `unfilled`; a case named twice runs twice.

### Verified on IBKR paper (pre-market, SPY, one share, 07:41–07:46 CST)

- **A short's stop** (a buy stop-limit with `outside_rth`, through): five
  runs. The broker filled its own stop in four (within 3–5 s). In one it had
  not after 5 s and the buy limit was sent from here at the trader's limit
  (730.52), filled at 730.35, the resting stop cancelled.
- **A trailing stop-limit**, 3 cents under the bid: three runs. Placed first
  at the far `stop_loss` while the quote of the just-subscribed contract was
  not yet in, then moved to the trail within 1.5 s, up 3–9 times, never
  down; each time the broker filled it when the market came back through.
  The trail traded through *without* the broker filling it is still unseen.
- **The limit sent from here left unfilled**: a stop-limit whose limit was
  50 cents over the bid. The broker's stop did not fill; 5 s after the
  market was through, its limit was sent from here and rested; at the
  task's `flatten_at` the close was sent in its place, filled, and nothing
  of the task was left at the broker.
- The long stop-limit and the plain stop, as in 2.12.0.
- `tests/control_offline.py` passes.

### Deployed

- The small-cap instance, all five containers (broker, control, API, UI,
  trader), 2026-11-30 07:55 CST. Its armed tasks carried over.
- The futures instance is not rebuilt.

## [2.12.0] — 2026-11-30 — stops outside regular hours

### Why

The small-cap trader works before the open, and its protection there is a
stop resting at the broker. Its tool description said a stop-limit with
`outside_rth` "can work pre- and post-market", from IBKR's FAQ. Warrior had
measured the opposite on this paper account (2026-10-05: no stop of any
shape fired in the pre-market). Either way nothing in the control plane
noticed a stop the market had gone through: the position kept falling and
the trader, asleep on `wait_for_report`, was not woken.

### Measured first (`tests/control_paper.py --stop-timing`, 07:08–07:22 ET)

Neither statement was right. 24 stop-limits with `outside_rth`, each placed
where the market was already through it, on SPY, F and PLUG, watched 30 s
with only the broker able to act:

- **8 of 24 filled**, after 0.8, 1.7, 4.7, 5.4, 5.8, 7.4, 15.0 and 28.0 s.
  The other 16 were still `PreSubmitted` at 30 s. SPY 5 of 8, F 1 of 8,
  PLUG 2 of 8.
- **It is not the next trade that fills one.** That was the first
  explanation and the tape refuted it: stops rested through up to 14 changes
  of the last price and 13,136 shares traded at prices through them, and
  three filled with no change of the last price at all. What decides it is
  not known.
- A plain stop is not placed at the exchange until 09:30 (IBKR warning 399).

### Added

- **The control plane watches every stop** (`Plane.through`,
  `Plane.stop_overdue`; `docs/control.md`, "The stop outside regular hours").
  - *Through* is a trade at or beyond the stop with the quote there too (the
    bid for a long, the ask for a short).
  - The broker then has 5 s (`STOP_GRACE_SEC`) to fill its own stop, twice
    what a working one takes in regular hours.
  - **A stop-limit written with `outside_rth` is then sent from here**: the
    limit order it becomes, at the trader's limit, for the position, through
    `close_position`, so the resting stop is cancelled first and the two
    cannot both fill.
  - **Any other stop is reported (`stop_unfilled`) and nothing is sent.** A
    plain stop becomes a market order, for which the trader gave no price. A
    stop-limit without `outside_rth` was written for regular hours: sent
    before the open it would wait and sell at the bell whatever the price
    had done since.
  - It reads no session calendar and knows nothing of the account: it acts
    on what the broker did. Where the broker fills its stops, it does
    nothing.
  - If the limit sent from here rests unfilled, the task's `flatten_at` still
    closes the position (`Plane.flatten_past_stop`).
  - No stop is placed beside a working closing order of the same task.
- A task's description says which of the two its stop is.
- `tests/control_paper.py --stop-through` and `--stop-timing N`.

### Changed

- **The `enter` / `manage` tool description** no longer says a stop-limit
  with `outside_rth` works outside regular hours. It says a resting stop may
  not trigger then, and what the control plane does about it.

### Verified on IBKR paper (pre-market, SPY, one share)

- **A stop-limit with `outside_rth` the broker left unfilled:** the limit
  order sent from here 5.4 s after the stop was resting, the resting stop
  cancelled, filled at 729.89 against a limit of 729.78, the task done.
- **The same when the broker filled its own stop inside 5 s:** nothing sent
  from here.
- **A plain stop:** `stop_unfilled` after 5 s, nothing sent, the position
  open and the task still holding it; `flatten` closed it.
- `tests/control_offline.py` passes, with the two kinds of stop told apart.

### Not yet verified

- A short position's stop (a buy stop); every run was a long.
- The limit sent from here left unfilled, and the flatten time taking over.
- A trailing stop traded through.
- A live account. Paper stops are IBKR's simulation.
- Regular hours through `--stop-through` (the broker is expected to fill
  first every time).

### Not yet in any running container

- The small-cap instance's control plane and trader predate this.

## [2.11.0] — 2026-11-30 — the dashboard's name

### Why

Two instances run on the Mac, and both dashboards called themselves
"AITrader" in the browser tab: the name was a literal in the page and in the
code that writes the day's P&L into the tab. With both open, nothing said
which was the futures trader's and which the small-cap trader's.

### Added

- **`ui_title`** in `settings.toml` (default `AITrader`): what the dashboard
  calls itself in the browser tab. `aitrader-ui` hands it to the static
  server as `--title`, which sends it to the page in `/config.js`; the tab
  reads `<ui_title> +$123.45`. Like the API's address, it is read at start,
  so a new name needs no rebuild of the UI, only a restart of the UI service.
- On the Mac the futures home says `ui_title = "Futures"` and the small-cap
  home `ui_title = "Smallcaps"`.

### Verified

- The static server run from this tree with `--title Smallcaps`: `/config.js`
  sets the name; without `--title` it sets none and the page keeps `AITrader`.
- `scripts/ui-typecheck`: the UI builds.

### Not yet in any running container

- Both images predate this, so both tabs still read "AITrader". Each takes
  effect when its image is built and its UI service recreated. Building
  `aitrader:latest` also carries 2.10.0 and 2.10.1 to the futures instance,
  which is on 2.9.2: its other containers move when they are next recreated.

## [2.10.2] — 2026-11-28 — what warrior learned

### Why

The small-cap trader replaced warrior, the archived project that spent months
trying to reproduce Ross Cameron's small-cap day trading in rules and trained
models. The trader started with nothing of what warrior measured. Asked
whether to hand it those lessons, the owner's answer was not yet: it trades
on its own for a week or two first, so that there is a record to judge any
later guidance against. What warrior found existed only in warrior's own
memory notes and a 1.5 MB ledger on the research share, so it is written down
here for when the question is asked again.

### Added

- `docs/warrior-lessons.md`: what warrior measured that bears on a small-cap
  trader, with numbers and sources; where the material is; what was decided;
  what is open. It separates the findings about the broker and execution,
  which are facts about the plumbing, from the findings about what to trade.

### Not changed

- The trader: no prompt, memory, skill or tool change. Nothing was run.

### Open, recorded in the doc

- Warrior measured on this paper account that no stop triggered in the
  pre-market (2026-10-05). The control plane's stop rests at the broker and
  the trader's tool description says a stop-limit with `outside_rth` can work
  then. Not yet measured through aitrader's own path.

### Outside this tree

- The `warrior` service is gone from the trading stack on the Mac
  (`~/trading/docker-compose.yml`, its README and `.env`), with its stopped
  container and its two images. The launchd job that mailed warrior's runner
  report every weekday (`com.warrior.runner-report`) is removed.

## [2.10.1] — 2026-11-27 — the trader's model

### Why

`docker/agent-run` started every session with `--model=default`: whatever
Claude Code takes as the account's default. That moved without anything
here changing. The small-cap trader's first session, on an image built
2026-11-27 with Claude Code 2.1.332, came up on Fable 5.2. The futures
trader, on an image three days older, starts on Opus 5.5 from the same flag.
The owner switched the small-cap trader to Opus with `/model`, which saves
the choice in the home's settings; but a `--model` flag outranks that
setting, and Claude Code's documentation does not say whether `default`
defers to it. So the next relay could have put the trader back on Fable, and
the futures trader would have followed at its next image build.

### Fixed

- `agent-run` starts every session with **`--model=opus`**. The owner's call:
  named in the script, not read from a setting.

### Not yet in any running container

- Neither image has been rebuilt with this. The small-cap trader runs Opus
  from the owner's `/model` in its current session; the futures trader's
  image is unchanged. It takes effect for each instance when its image is
  next built and its trader container recreated.

## [2.10.0] — 2026-11-27 — the control plane

### Why

A second instance is to trade small caps, mostly 07:00–09:30 ET. A break
there fires and is gone inside the time one model turn takes, so a model
asked at each decision misses it. The owner's design is two tiers. The
strategy tier is the model: it makes every decision and writes each one down
as a task, through MCP tools. The control tier is code: it tests each task's
conditions on every tick and, when they hold, sends the task's order exactly
as written. It decides nothing.

The futures trader had already built the watching half of this for itself
out of shell (`watch2.py` in its home): a script that blocks until a stop
level or a tagged order's `wrong:` price is reached and then wakes the model.
It could not act, and it read the IB Gateway directly, past the broker
daemon.

### Added

- **The control plane** (`aitrader/control/`, `docs/control.md`): the tasks
  the trader wrote, and the thread that executes them.
  - **Tools the trader gets** (`control-mcp`, a stdio MCP server):
    - `watch`: report when conditions hold;
    - `enter`: send this exact order the first moment they hold, then hold
      these exits;
    - `manage`: these exits for the position held;
    - `flatten`: close, now or when conditions hold;
    - `cancel_task`, `tasks`, `reports`;
    - `wait_for_report`: the trader's sleep while tasks are in force, ended
      by the next report or its time limit.
  - **Conditions** are flat `fact op value` terms: `last`, `bid`, `ask`,
    `spread`, `volume`, `volume_<N>s`, `vwap`, `high`, `low`,
    `premarket_high`, `premarket_low`, of the task's contract or another's.
    A term that cannot be read is refused when the task is set.
  - **Three values.** A condition whose fact is not known (no quote, the
    stream or the broker's connection down, a halt, delayed data, a window
    with too little history) cannot be evaluated: it never counts as
    holding, and is reported after 30 s. An absent price is not a low price.
  - **Exits.** The stop rests at the broker, sized to the position, so it
    protects if the control plane stops. Targets, the trail and a timed
    flatten are held by the control plane, so the broker never holds more
    exit quantity than the position and nothing needs OCA groups, which
    Ironbeam lacks.
  - **Two processes**, the broker's own split: `control-mcp` per Claude
    session holds nothing; `aitrader-control` is long-lived, because a thread
    inside a stdio MCP server would stop at every ccloop relay.
  - **Orders are the trader's**: sent as role `trader`, tagged
    `cp:<task id>:<step>`. A separate role's orders would read `mine: false`
    and be skipped by `cancel_my_orders` and `close_position`.
  - **After a restart or a reconnect** the account is read again and matched
    by tag. An order is never sent twice; one that got no answer is looked
    up.
  - Turned on per instance by a `[control]` table in `broker.toml`.
    `docker/agent-run` registers `control-mcp` only where the table is.
- **`GET /tasks`** on the dashboard API and a **Control Tasks** panel in the
  UI: the open tasks in the trader's own words, and the newest reports. The
  panel is absent in an instance with no control plane.
- **The watchdog checks the control plane** where one is configured: that it
  answers, that its thread is alive, that it has the broker's stream.
- **More than one instance** (`docs/docker.md`): what must differ between two
  instances of the image on one host.
- `tests/control_offline.py`, `tests/control_paper.py`,
  `tests/control_record.py`, and `tests/data/ticks-20261127.jsonl` (1,285
  real ticks of SPY, SPRC and DCX, replayed by the offline suite).
- `scripts/ui-typecheck`: the UI's `npm ci` and build in a throwaway
  container.
- `scripts/clean-appledouble`: lists, and with `--delete` removes, the
  `._<name>` sidecars macOS leaves on the NFS tree, which make
  `docker compose build` fail. Only a file with AppleDouble's magic number
  beside the file it belongs to is touched.
- **`GET /stream` on the broker daemon**: ticks, fills, order status and
  connection changes pushed from memory the moment they happen
  (`docs/broker.md`, "The push stream"). Nothing on the surface could feed a
  reader that reacts to a price. IBKR's `quote` subscribes, waits up to 4 s
  and cancels on every call; Ironbeam's stream received quote frames and
  dropped them; `/events` polls the sqlite action log once a second.
  - A reader names its instruments, and changes them on the open stream with
    `POST /stream/<id>/instruments`. The daemon holds one backend
    subscription per instrument and gives it back when the last reader goes.
  - Ticks never reach the `actions` table.
  - **IBKR** holds a `reqMktData` line per watched contract, subscribed again
    after every reconnect, with IBKR's own VWAP (generic tick 233) and its
    halt flag. `quote` on a watched contract is answered from the held line
    and no longer cancels it.
  - **Ironbeam** forwards its stream's quote frames, each merged into what is
    known of the symbol, because v3 sends only the fields that changed.
  - `client.stream()` and `client.stream_instruments()` read it.
- `tests/ibkr_stock_data_probe.py`: read-only; whether a Gateway's stock data
  is live or delayed, and how often a held quote updates.
- `tests/stream_ibkr_paper.py`: the stream end to end against a Gateway, on a
  daemon of its own in a temporary home, read-only.
- `scripts/run-in-image`: runs a script of this tree inside the aitrader
  image. The Docker VM on the Mac does not see `/src` (NFS), so a bind mount
  of the tree arrives empty; the tree goes in on stdin as a tar.

### Verified on IBKR paper (2026-11-27, market open)

- **Small-cap data is live.** The scanner's top eight % gainers under $20
  all quoted `data: live`; a held subscription delivered up to 6 updates a
  second, the first inside 1 s (`tests/ibkr_stock_data_probe.py`).
- **The stream** (`tests/stream_ibkr_paper.py`, 26 checks): 484 ticks over
  five names, each with the reader 1.5–4 ms after the daemon had it;
  instruments added and removed on the open stream; `quote` on a watched
  name in 8 ms with the subscription still running after it; heartbeats on an
  empty stream; no tick in the action log; every line given back when the
  reader left.

- **The control plane** (`tests/control_paper.py`, a broker daemon and an
  `aitrader-control` of its own on spare client ids; SPY, one or two shares):
  - **Set and refused:** seven malformed tasks each refused with its reason;
    a watch fired when its conditions held and another expired when they
    never did; a 30-minute volume window with 3 s of history shown as not
    evaluable; `premarket_high` read from the day's bars (731.49).
  - **An entry that could not fill** (a limit 15% under the market): sent
    when its condition held, at the broker as `cp:<id>:entry` and
    `mine: true`, no stop placed before a fill, cancelled at the broker by
    `cancel_task`. A reader waiting for a report had it 0.02 s later.
  - **A round trip** (`--fill`): 2 shares bought at market; the stop resting
    at the broker 115–134 ms after the fill was reported; 1 share sold at a
    target the moment the bid had reached it; the stop resized from 2 to 1.
    The entry's fill reached the control plane 19 ms before `place_order`
    had answered.
  - **Killed and restarted mid-position:** the same task, the same stop
    order, no second stop.
  - **`manage`:** the earlier task superseded and its stop moved in place,
    the same order at the new price.
  - **`flatten`:** closed, with nothing of any task left working.
  - **A trail** (`--more`): the first stop the offset under the bid at the
    fill; ten moves in 30 s, one a second at most, never back; the position
    taken out by the broker's resting stop.
  - **A timed flatten priced off the market:** one limit, 0.05 under the bid
    of that moment, filled; the stop cancelled with it.
  - **A stop cancelled at the broker:** placed again once; cancelled again,
    not placed a third time and reported as a position with no stop.
  - **The daemon killed with a task armed on `last <= half the price`:** the
    task did not fire, a new task was refused, the trader was told after
    30 s, and with the daemon back the plane reconnected, subscribed again
    and read the fact.
  - **`control-mcp` over stdio**, spoken to by an MCP client: its eight
    tools and their schemas; a wait that ended at its 6 s limit; a wait to
    23:59 ET that ended 0.30 s later at a report; a report not handed over
    twice; a refusal as the tool's error.

### Found by those runs, and fixed

- **A task finished twice** on a timed flatten: the closing fill was taken in
  inside the handler of the call's answer, which then finished the task
  again. An answer's handler now reports first and takes fills in last.
- **`volume_<N>s` was wrong by up to a second's trades.** Volume was sampled
  once a second. The replay of the recording against its own volume column
  showed it; every change is now kept, for as long as the longest window a
  task reads.
- **IBKR's cumulative volume steps backwards** now and then by a round lot
  (420,187 then 420,019 on SPRC). That was being read as a new session and
  the history thrown away. A window that would come out negative is now not
  known.
- **The trader was woken by the report of its own call.** `wait_for_report`
  returned at once with the `armed` report of the task just set. A report
  written while the trader's call is being answered now goes back in that
  answer and is born delivered.
- **A target's state read `working` after it had filled**, when its fill
  beat the call's answer.
- **The trail followed the last trade**, which can be a fraction of a tick
  (SPRC printed 1.3251); a stop computed from it would be off-tick. It
  follows the bid (the ask, for a short).

### Verified on the `smallcaps` instance (the Mac, 2026-11-27)

Its own image tag, `smallcaps:latest`, so `aitrader:latest` and the futures
trader stayed on 2.9.2 with their four containers untouched. All five
services stopped and started again after the owner's `/login`:

- **Broker:** connected to clyde's paper relay on client ids 31 and 80,
  healthy, the recorder reading the account.
- **Control plane:** healthy, its thread alive, the broker's stream up.
- **The trader's tools:** `broker`, `control`, `ccmemory` and `ccusage` all
  connected; `agent-run` registered `control` on its own from the
  `[control]` table.
- **The trader set a task with them**, unprompted beyond its prompt: an
  `enter` with three conditions, a resting stop, a target and a timed
  flatten. Set 12 s before the stop of all five services, it was still
  armed after their restart, with `last` and `spread` read live; its
  2-minute volume window was not known for the first two minutes after the
  restart, as designed (the history is the control plane's memory, not the
  database's).
- **Dashboard:** `/status`, `/tasks` (the task in the trader's words) and
  the UI answered on the ports portd gave them, and through portd at
  `/smallcaps/` and `/smallcaps-api/`. The futures instance's route still
  answered.

### Not yet verified

- **A task firing on the `smallcaps` instance**, and everything after the
  fire there (the order, the stop, the target, the flatten). Those are
  proved by `tests/control_paper.py` on the same Gateway, not yet by the
  instance's own trader.
- **`wait_for_report` through a real Claude session**: over 30 minutes,
  returned in place, ended early by a report. The shim is proved over stdio
  with an MCP client; the limits it must survive are Claude Code's.
- **The control plane on Ironbeam.** Every run was IBKR paper.
- **A short position, and an entry filled in several pieces.** Written for;
  every run was a long filled in one piece.
- **A stock stop outside regular hours.** IBKR's support FAQ (read
  2026-11-27) says a plain stop on a US stock works only 09:30–16:00 ET and a
  stop-limit with outside-RTH set can trigger pre- and post-market. Not tried
  on paper.
- **The watchdog's control check and the dashboard panel in a running
  stack.** `GET /tasks` is checked against a real `control.db`; the UI
  builds.
- **The Ironbeam stream's quote frames against Ironbeam itself.** The merge
  and the caps are checked offline (`tests/ironbeam_offline.py`) on frames
  shaped as Ironbeam's specs give them. A live run needs a second session on
  the demo login beside the running broker's, and has not been made.

### Changed

- **`CLAUDE.md` §2** names the control plane as infrastructure and states
  the test that keeps it so: could this code ever produce a different action
  than the one the agent wrote? It may withhold (a condition it cannot
  evaluate, the broker's refusal, the task's own expiry) and must report it.
  It may never substitute. Owner-approved text, 2026-11-27.

## [2.9.2] — 2026-11-23 — broker.db holds one account's history

### Why

The Mac moved from IBKR's paper account to Ironbeam's demo on 2026-11-20.
IBKR's `broker.db` was archived and the broker started an empty one. On that
first start the broker copied in `journal.db`'s 11,751 equity snapshots, the
dashboard's history from before the broker daemon, because `journal.db` was
still in the state directory (archived as a copy, not moved). The dashboard's
1M chart then drew IBKR's paper equity, down to $37,088.50 in October,
leading into an Ironbeam account three days old. `equity_snapshots` records
no broker or account, so nothing could tell the copied rows from the new
ones.

The import was a one-time migration for retiring `journal.db`, which has not
been written since 2026-10-28. It outlived that job and ran again against an
account it had nothing to do with.

### Removed

- **The `journal.db` equity import** (`daemon.import_history`,
  `db.equity_import`). The recorder is now the only writer of
  `equity_snapshots`.

### Data (Mac, demo)

- The 11,751 copied rows and the `equity_import` marker were deleted from
  `broker.db`, leaving the 264 the recorder wrote on Ironbeam since
  2026-11-20.
- `journal.db` (with its WAL and shm) was deleted from the trader's state
  directory. Identical copies are in `~/aitrader-archive/ibkr-paper-2026-11-20/`.

## [2.9.1] — 2026-11-23 — the dashboard's prices

### Why

The positions and orders tables rounded every price to 2 decimals. An M6E
short entered at 1.0946, last at 1.0910, with its stop at 1.0946, read
"1.09 1.09 1.09". A currency future moves in the 3rd and 4th decimals and a
Treasury in 1/64ths of a point (ZN 107.40625), so the tables could not show
where a position stood against its own stop.

### Fixed

- **Prices show the precision they carry** (`ui/src/format.ts`): up to 6
  decimals with trailing zeros dropped, never fewer than 2 (1.0946, 80.40,
  7259.25, 107.40625). One `formatPrice` now serves the positions table, its
  FX inverse line and the orders table, which each had their own 2-decimal
  copy.

## [2.9.0] — 2026-11-20 — Ironbeam's API v3

### Why

On Ironbeam's API v2, cancelling one exit of a working bracket cancels the
whole bracket and re-creates the entry and the remaining exit under new order
ids. Nothing in Ironbeam's records ties a new id to the one it replaced
(demo, 2026-11-20, reproduced twice by `tests/ironbeam_bracket_leg_cancel.py`).
The broker knew orders only by the ids it had placed, so the new ones read as
another program's. The trader then could neither move nor cancel its own stop,
and `close_position` left that stop working, where it could open a new
position after the close.

Ironbeam's API v3 makes a bracket one order with one `orderId`. A single exit
is switched off by its role, and a modify keeps the id. v3 is served only by
the demo (simulated) deployment, `api.ironbeamapi.com`. The live host answers
v2 only (checked 2026-11-20), so v2 stays, and is fixed as well.

### Added

- **`broker.toml [ironbeam] api = "v3"`.** The default stays v2. There is an
  optional `host`; v3 on live is refused without one, since no live v3 host
  is known. See `docs/ironbeam.md`, "API v3". On v3:
  - **Bracket exits by id.** A bracket's exits are `<orderId>.SL` and
    `<orderId>.TP`, cancelled or moved by those ids with the order keeping
    its id.
  - **Exits land where asked.** Exits Ironbeam measures from the fill are
    sent as distances from the entry price, then set again from the actual
    fill.
  - **Ownership without the order book.** Every order is tagged `clOrdId`
    `ai<client id>:<order_ref>`, so its owner is known without `orders.json`.
  - **Tick size and value from v2.** v3 publishes neither, so they come from
    v2's definitions with the same login.
  - **Bars** come over the `indicators` feed.
- **Ironbeam's own API references** are in `docs/ironbeam-api-v2/` and
  `docs/ironbeam-api-v3/` (v3 spec, stream spec, guides).
- **New probes:**
  - `tests/ironbeam_v3_probe.py`: v3 raw reads, `--timing`, `--stream-bars`.
  - `tests/ironbeam_bracket_leg_cancel.py`: what a leg cancel or modify does,
    on v2 or v3.
  - `tests/ironbeam_demo.py`: now takes `--v3` and `--read-only`.

### Fixed

- **v2: a bracket re-created by Ironbeam stays the placer's.**
  `cancel_order` and `modify_order` on a bracket member find the re-created
  orders by contract, side, size, type and price, and record them under the
  same owner. Their result's `replaced` maps old id to new.
  `cancel_my_orders` and `close_position` cancel entries before exits and
  sweep up re-created orders, so none survives a close.
- `tests/ironbeam_demo.py` read `--fill` as the contract root. The new leg
  probe had the same bug with `--modify`.
- **v3: a fill's time was its order's.** v3's fills list carries `fillDate`,
  which is the order's time, and `timeOrderEvent`, the fill's, in
  nanoseconds. The backend read `fillDate`, so an order that fills when it is
  placed showed the right time and a resting order did not. An MCL sell stop
  placed at 08:41:20 CST and filled at 09:18:32 (demo, 2026-11-23) showed
  filled at 08:41:20, 37 minutes before it had. The fill was also sorted
  among the others by that time. The time now comes from `timeOrderEvent`;
  `epoch_ms` reads it in whatever unit Ironbeam sends. The one stored row
  was corrected in place, in `broker.db` and the backend's `fills.json`.

### Verified (demo, 2026-11-20, after the Friday close)

- `tests/ironbeam_offline.py`: all pass. That covers the v2 adoption,
  matched on the real re-created bracket's records, plus the v3 order rows,
  exit offsets, `clOrdId` ownership and the config refusals.
- **v3 through the backend** (`tests/ironbeam_demo.py --v3 --read-only`):
  - sign-in (`apikey` alone), accounts and status;
  - balance;
  - the MES curve with tick size 0.25 and tick value $1.25 read from v2;
  - quote, five levels of depth and market hours;
  - the stream's hello, the `orderUpdates` subscribe and its ping.
- **v2 through the backend:** status and the account read.

### Verified (demo, 2026-11-23, market open)

`tests/ironbeam_demo.py --v3 --fill`, every step answered:
- positions, margin and 291 five-minute bars;
- a limit order placed, modified and cancelled;
- a bracket that came back as one order with `.SL` and `.TP`. Its target was
  cancelled alone, leaving the entry and stop under their own ids, then
  the stop and entry were cancelled;
- a market buy closed by `close_position`;
- a bracket with a market entry. After the fill its stop and target rested
  at exactly the prices asked (7185.0 and 7215.0), and `close_position`
  left the account flat with nothing working.

The Mac's broker runs `api = "v3"` from this build on.

### Not yet verified

- **The v2 adoption against Ironbeam itself:** a modify of a bracket's stop,
  and the cancel-and-sweep. The 2026-11-22 probe got no price to place
  from: v2 demo answered "No quotes found" over raw REST, and bars were
  refused with "Can't subscribe to time bars". On 2026-11-23 v2 quotes and
  depth answered again, but the adoption has not been run.
- **Ironbeam outages seen and since cleared:** v3's account and order
  calls (positions, fills, `securityMargin`, `/order/updates`,
  `/order/place`) read-timed out at 30 s on 2026-11-20 after the close and
  on 2026-11-22 with the market open, while `/v3/reference/health`
  reported every service up. Two placements that timed out never reached
  the account. All of these answered on 2026-11-23.

## [2.8.0] — 2026-11-04 — an Ironbeam backend

### Why

TradeStation issues an API key only to an account funded with $10,000, and
grants futures permission only after that. Ironbeam is a futures-only
clearing firm. It opened the owner's account already approved for futures,
and its API needs a $1,000 balance (free at 5+ contracts a month). Its API
is thinner than TradeStation's:
- no REST bars;
- unreliable brackets reported;
- no client order id;
- no commission on fills.
So this backend is built to be proved on Ironbeam's demo environment before
any real order, and each of those gaps is handled in the open rather than
papered over.

### Added

- **`backend = "ironbeam"`** (`aitrader/broker/backends/ironbeam.py`,
  `docs/ironbeam.md`). All 27 tools of the surface, futures only, in the
  same IBKR-shaped dicts.
  - Symbols are Ironbeam's `XCME:MES.Z26`.
  - Order ids leave the broker without the account number Ironbeam builds
    into them; the daemon's account scrub would otherwise have made them
    unusable.
  - `broker.toml [ironbeam]`:
    - `environment` (`demo` or `live`);
    - `accounts`;
    - `commission_per_contract`;
    - `roles`.
  - The username and API key are in `secrets.toml`.
- **How each of Ironbeam's gaps is met:**
  - **Bars** come through the stream as a time-bar indicator with a history
    load.
  - **Quotes** that come back empty are subscribed on the stream and asked
    again.
  - **Order status** is read from REST, never from stream frames.
  - **A bracket whose stop and target Ironbeam did not create** has its
    entry cancelled and is refused.
  - **Commission** comes from configuration.
  - **Realized P&L** is computed by average cost.
  - **Every request** is paced under Ironbeam's 10-a-second limit.
- `tests/ironbeam_offline.py` covers what needs no login, and
  `tests/ironbeam_demo.py` probes the backend against Ironbeam's demo
  environment step by step.

### Changed

- `backends/tradestation_hours.py` is now **`backends/exchange_hours.py`**,
  shared by both backends whose brokers publish no market hours.
- The average-cost arithmetic moved into **`backends/cost_basis.py`**,
  shared. The TradeStation ledger uses it, and its tests pass unchanged.

### Verified on Ironbeam's demo (2026-11-06, `tests/ironbeam_demo.py`)

- **Sign-in:** username + API key.
- **Balance:** the $50,000 demo account; margin read.
- **The MES curve:** contract month, $5 a point from tick 0.25 = $1.25.
- **Quote and five levels of depth.**
- **Market hours:** from the CME calendar.
- **Bars:** 292 five-minute bars of history through the stream's time-bar
  indicator, against 288 asked for. This was the largest open question.
- **Margin per contract:** $2,872 initial, $2,611 maintenance.
- **A limit order** placed 15% under the market, modified, read back and
  cancelled.
- **A bracket with absolute stop and target:** Ironbeam created both exits
  as the entry's children (LMT target and STP stop, linked by
  `parentOrderId`). All three orders were cancelled.
- **Stream events:** order-status changes arrived on the stream.

- **A market round trip** (`--fill`): bought 1 MES at 7435.75, closed by
  `close_position` at 7436.00.
  - Both fills came back from Ironbeam's fills endpoint, each with its own
    exec id.
  - The ledger's realized P&L on the close was +$1.25, which is
    (7436.00 − 7435.75) × $5.
  - Fills from before the ledger's first sync read no realized P&L and
    `mine: false`, as designed.

The first account list after sign-in came back empty, and is now asked again.

### First contact with live (2026-11-20)

- The live API key was issued. `tests/ironbeam_live_readonly.py` checks
  live with it and cannot place, modify or cancel anything.
- Ironbeam refused it with the demo login's username ("Invalid api key for
  this user"): a key belongs to one username.
- The stream's reconnects then retried the refused sign-in at 1, 2 and 4 s,
  and Ironbeam answered "403: quarantined". A broker started with a wrong
  key would have kept itself locked out. **A refused sign-in is now final
  until restart:** no later call or reconnect asks Ironbeam again.

### Verified on live, read-only (2026-11-20, `tests/ironbeam_live_readonly.py`)

- **Sign-in:** the live account number + the live key, no password. The
  owner's email as the username was refused the same way.
- **Real-time data:** the MES quote was 2.4 s old and the last 1-minute bar
  was the current minute (26 s). Live API data is not the demo's 10-minute
  delayed feed.
- **Account:** one account; $10,000 net liquidation, $1,000 available. No
  positions, orders or fills.
- **Depth, market hours, bars (96 one-minute bars), margin:** $2,860.84
  initial and $2,600.76 maintenance per MES.
- Nothing was placed, modified or cancelled.

### Not yet verified

- An order on live, and the stream's order and fill events there.
- The commission figures against a live statement. They are Ironbeam's
  Standard schedule (`docs/ironbeam-fees.md`). Neither the fills nor the
  security definitions carry a fee, and the exchange part differs by
  product, so the schedule is the only source.

## [2.7.0] — 2026-11-04 — a TradeStation backend

### Why

IBKR refused the account futures permission twice, both times on its
"financial profile" without saying which part of it, and any change to that
profile locks the account out of re-applying for 24–30 days. The owner is
leaving IBKR. TradeStation's WebAPI places futures orders. Schwab's Trader
API does not, and the remaining futures brokers are excluded. So the
broker daemon gets a second backend, and the trader's tools and the
dashboard stay as they are.

### Added

- **`backend = "tradestation"`** (`aitrader/broker/backends/tradestation.py`,
  `docs/tradestation.md`). It serves all 27 tools of the surface on
  TradeStation's WebAPI v3, in the same IBKR-shaped dicts, so the trader,
  the recorder and the dashboard read either backend alike:
  - stocks, stock options and futures are traded;
  - crypto is quote and bar data only, because TradeStation does not trade it;
  - news, the scanner, option_calc and exercise_option answer that
    TradeStation's API has none.
  `broker.toml [tradestation]`:
  - `environment` (`sim` or `live`);
  - `accounts`;
  - `roles`.
  The API key and secret are in `secrets.toml`, which only the broker mounts.
- **`aitrader-tradestation-login`**: the one browser sign-in. TradeStation's
  refresh token does not expire by default, so the daemon stays signed in
  from then on. A rotating token, if the key is set to rotate, is saved on
  every refresh.
- **The order stream** (`/v3/brokerage/stream/.../orders`) feeds the
  daemon's `order_status` and `fill` events, and reconnects after GoAway or
  a drop.
- **Fills and realized P&L.** TradeStation's v3 has no executions endpoint.
  A fill is an order's filled quantity at its average price, recorded once
  the order is done. `realized_pnl` is computed by average cost, net of both
  sides' commissions. It reproduces IBKR's $8.78 on the paper MES round trip
  recorded in `docs/broker.md`.
- **Market hours from exchange calendars**
  (`backends/tradestation_hours.py`), because the API publishes none:
  - NYSE for stocks, with pre- and after-market;
  - each future its own CME Group product calendar, by root. The grains'
    midday break and the livestock day session are both kept.
  - A root with no calendar is refused, never given another product's hours.
  The windows are rendered in IBKR's hours format, so `market_status`, the
  waits and the dashboard read them unchanged.
- **A stock is `exchange: SMART`**, with its listing venue as
  `primary_exchange`. A future's contract month comes from its symbol's
  month code, not its last trading day. Either way an instrument keeps one id
  in the ledger across backends.
- `tests/tradestation_offline.py`: everything that needs no TradeStation
  session (symbols, TradeActions, order bodies, contract months, market
  hours, realized P&L). It caught a flipped position's leftover units
  carrying their opening commission as a total instead of per unit.

### Not yet verified

Everything that talks to TradeStation: the sign-in, accounts, balances,
quotes, bars, depth, orders, brackets, the order stream and fills. That
needs the API key, which TradeStation issues once the account holds
$10,000. The SIM environment (`environment = "sim"`) is where it is proved
first.

## [2.6.0] — 2026-11-04 — the owner is told when the stack stops answering

### Why

On 2026-11-02 at 21:09 CST the live IB Gateway's JVM filled its 768 MB heap
and stopped answering. For two days every read of positions, orders and
fills timed out. Meanwhile the broker daemon's `/health` kept saying
`healthy` (the sockets were open), and the account summary kept "updating"
from ib_async's cache (`accountSummaryAsync` asks IBKR only when its cache
is empty). The dashboard showed a two-day-old balance with a fresh
timestamp, and a trader running on it was blind. Nothing told the owner. It
came to light when a $4,000 deposit never appeared.

### Added

- `aitrader-watchdog` (`aitrader/watchdog.py`, `docs/watchdog.md`). Once a
  minute it checks four things:
  - the broker daemon answers;
  - every backend connection is up;
  - the recorder's last full live read (`live_at`) is under 3 minutes old.
    That check catches a hung Gateway, which nothing else did;
  - the dashboard API answers.
  A problem that lasts a minute is sent as one short message, to a carrier's
  email-to-text address and an inbox, through the host's SMTP server. It is
  sent again every 30 minutes while it lasts, and once more when it clears.
  Nothing else is sent. The first build texted "watchdog started", and the
  owner rejected it: a text must mean act now, or the real one gets ignored.
  The open alerts are kept in `<state_dir>/watchdog.json`, so a restart
  re-sends nothing already sent.
- `settings.toml`: `alert_to`, `alert_smtp`, `alert_from`, `watch_every`,
  `watch_stale_after`, `watch_grace`, `watch_repeat`. With `alert_to` empty
  the watchdog will not start, because a watchdog that tells no one looks
  like protection and isn't.

## [2.5.2] — 2026-10-31 — the trader's waits stay in place in the container

### Fixed

- `docker/agent-run` exports `CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0`.
  Claude Code moves any MCP call that runs past 2 minutes into a background
  task and returns control to the model; a `wait_*` call blocking is the
  trader's sleep, so every wait over 2 minutes ended after 2. The Mac
  trader's `wait_until` for Sunday's open was backgrounded at exactly 120 s
  on 2026-10-31 and the session went idle. The systemd install set this in
  the run dir's `.claude/settings.json` (1.51.1); the container never
  carried it over. The waits' 60 s progress pings guard only against the
  30-minute idle abort and do not prevent backgrounding.

## [2.5.1] — 2026-10-31 — market hours fetched once a day

### Changed

- A contract's IBKR hours are kept until the next midnight in its time
  zone, not for 10 minutes. The hours are published a week ahead and do
  not change through a day, and `market_status` computes open-now and the
  next open from the kept windows on every call, so refetching every 10
  minutes bought nothing. The old trader's `market_calendar.py` likewise
  fetched once per day.

## [2.5.0] — 2026-10-31 — market hours from the broker; the scheduler folded into it

### Why

The scheduler MCP server answered "is it open, when does it open or close"
from `pandas_market_calendars`, not from the broker: NYSE's regular session
only for stocks (no pre-market, after-hours, or the 23/5 sessions Nasdaq
starts on 2026-12-06), and CME's equity-index calendar for every future,
which the grains, energy and metals the trader holds do not keep (MZW
trades 19:00–07:45 and 08:30–13:20 CT). IBKR publishes each contract's own
hours in its contract details, holidays and early closes included, and the
broker already read them for the dashboard. /src/trader's equivalent
(`get_available_types`, `get_market_session`) was clock math too; only its
session close read IBKR (SPY's liquid hours).

### Added

- `market_status(contracts, asset_classes)` and
  `get_market_schedule(days, contracts, asset_classes)`, broker tools
  answered from IBKR's `trading_hours` and `liquid_hours`
  (`backends/ibkr_hours.py`): open now, the current session's close, the
  next open, for every session and for the regular one; the schedule adds
  each session over the coming days and the days IBKR lists closed. An
  asset class is answered with a reference contract's hours (SPY, ES,
  EUR.USD, BTC); a future is asked about by contract.

### Changed

- The scheduler MCP server is gone. Its clock and waits (`now`,
  `wait_seconds`, `wait_until`, `wait_until_market_open`,
  `wait_until_session_close`) are `broker-mcp`'s, same names, answered in
  that process: a wait outlasts any daemon call. The market waits take an
  optional `contract` and `regular` and get their target from
  `market_status`; with none they wait on US stocks' regular session, as
  before. `wait_seconds`' floor is `broker.toml [broker] wake_floor_seconds`
  (default 5); `~/.config/scheduler_mcp/settings.toml` and the
  `SCHEDULER_MCP_*` variables are no longer read.
- `agent-run` removes an old `scheduler` MCP registration.
- The exchange-calendar module is `aitrader/sessions.py`, kept for the
  dashboard's open/closed flags.

## [2.4.1] — 2026-10-31 — P&L computed locally, not subscribed for per call

### Why

`account()` read P&L with IBKR's `reqPnL`, which exists only as a
subscription: every call subscribed, waited up to 3 s for the first update
and cancelled. The function body came from `ibkr_mcp`, where a call was
rare. In the daemon the recorder reads the account every 30 s, so each
Gateway had a P&L subscription created and torn down about 3,000 times a
day. None of it needed IBKR: the daemon already records the equity, the
fills and the positions every figure is made of. Clyde's paper Gateway has
twice lost its portfolio worker thread and filled its heap; this churn ran
against it the whole time, and removing it is the first thing tried.

### Fixed

- `account` makes no P&L request. The daemon fills in `pnl` from what it
  records, the day starting at ET midnight (`timeutil.et_day_start_iso`):
  - `daily`: net liquidation now minus the day's first equity snapshot, the
    definition the dashboard's `day_pl` already used (`db.equity_first_since`,
    shared by both). `None` until that snapshot. Unlike IBKR's figure it
    counts a deposit or withdrawal made during the day.
  - `realized`: the realized P&L of the day's fills in `account_fills`.
  - `unrealized`: the sum over the positions the recorder last read, at
    most 30 s old.
  IBKR's account summary has no P&L tags (`UnrealizedPnL` and `RealizedPnL`
  come only from account updates), so it could not supply them.

## [2.4.0] — 2026-10-31 — one home for every aitrader container

### Why

The four aitrader services did not share a home. The trader mounted the
host's `~/aitrader` at `/home/aitrader`; the broker, the API and the UI used
the image's own `/home/aitrader` with the host's `~/.config/aitrader` and
`~/.local/state/aitrader` mounted into it. So one path named two
directories: `/home/aitrader/.local/state/aitrader` held `broker.db` in the
broker's container and nothing in the trader's, and looking for the
database in `~/aitrader` found an empty placeholder `broker.toml`. The
owner's call: one home, `~/aitrader`, for all four.

### Changed

- Every aitrader service mounts `~/aitrader` at `/home/aitrader` and
  nothing else of aitrader's (the broker also mounts the Gateway's
  `jts.ini`). Config is `~/aitrader/.config/aitrader`, state
  `~/aitrader/.local/state/aitrader`, copied there from the old locations.
  No code changed: every path already resolved from `~`.
- The image keeps the dashboard's launcher, static server and built UI in
  `/opt/aitrader`. The UI service starts with `aitrader-ui-run`
  (`docker/ui-run`), which copies them into `~/.local` before starting the
  launcher, since a build cannot write into a mounted home.

### Added

- `scripts/gateway-heap`: each IB Gateway JVM's heap, whether its
  `JTS-PortfolioPartitionMgr` thread is alive, and CPU, without forcing a
  GC. Clyde's paper Gateway lost that thread and filled its 768 MB heap on
  2026-10-30 and again early on 2026-10-31.

## [2.3.0] — 2026-10-30 — the ledger's history from an account statement

### Why

The ledger only ever showed what the recorder had seen. The recorder's
executions come from the Gateway, which answers for about the current day,
so on the Mac's paper account "All" began on 2026-10-29, the day its
`broker.db` was created. The months of trades before that existed only in
IBKR's statements. The paper account's Activity Statement (May 4 – Oct 29,
1,215 trades) also showed what the ledger could not: stocks, futures and
forex pairs (AUD.JPY, CHF.JPY, USD.JPY), the forex being where the
account's yen debit came from.

### Added

- `aitrader-import-statement` (`aitrader/broker/statement.py`): an IBKR
  Activity Statement CSV's trades into `account_fills`, through the daemon
  (`POST /import/statement`), which stays the database's only writer.
  - Fills from before the recorder's first fill only: from there on the
    table has the executions themselves, which a statement's order rows
    would duplicate.
  - Each contract resolved through the backend's `contract_details`, so an
    imported fill lands on the backend's own instrument and gets its price
    magnifier; a statement's dollar price for a cents-quoted future is
    stored in cents, as the executions report it.
  - `statement:<hash>` ids, so a second import of the same statement adds
    nothing. Realized P&L and commission come from the statement and match
    its own totals.

### Fixed

- A forex fill's ledger total read as dollars: 7,895 AUD.JPY at 113.4 would
  have shown 895,293.00 in a column of dollar totals. `/trades` now gives
  each fill its instrument's `currency`, and the ledger prints a non-USD
  total with it (895,293.00 JPY). It is not converted: no fill carries the
  rate it was converted at.
- A future whose price magnifier was not known showed a total of 0.00, not
  the blank 2.2.2 meant: the UI read a `null` total as 0.

## [2.2.2] — 2026-10-29 — the order path, tested on a paper Gateway

### Why

2.0.0–2.2.1 left the order path untested: clyde trades live money. The Mac's
stack was brought onto this code against its paper Gateway to test it, and
this version is what that test found.

### Fixed

- `open_orders(all_clients=True)` listed another client's cancelled orders as
  still open. It merged IBKR's fresh answer with every trade in the
  connection's own cache, and a connection is sent status only for the orders
  it placed: on the dashboard connection, the trader's orders stayed
  "Submitted" in the cache after they were cancelled. The dashboard showed
  them, and its Sell tried to cancel them first, was told "no open order
  with that id", and refused to close the position (409). Only the
  connection's own orders are merged from its cache now.
- The ledger's Total for a future quoted in cents was a hundred times too
  large: 2 MZSF7 at 1,229¢ read $1,229,000 for $12,290. It multiplied by the
  contract's multiplier, which IBKR gives in dollars, without dividing by its
  price magnifier (100), which nothing kept for an instrument no longer held.
  - `instruments.price_magnifier`, added to an existing `broker.db` on start.
    The daemon stores it whenever it reads a contract's details, and the
    recorder reads them for any instrument that filled without one.
  - `/trades`' total is quantity × price × multiplier / magnifier. A future
    whose magnifier is not known yet has no total (`null`, blank in the UI).
- An order IBKR accepted with a warning came back as not placed.
  - A market order with `outside_rth` drew warning 2109 ("Outside Regular
    Trading Hours is ignored ... PlaceOrder is now being processed"), and
    ib_async marked it ValidationError.
  - `submit()` stopped waiting there, before IBKR's own status and the perm_id
    arrived. `place_order` answered `status: ValidationError`, `filled: 0`,
    no perm_id, for an order that filled 0.1 s later. A trader could send it
    again and double the position.
  - The broker could not attach the call's `reason` to an order with no
    perm_id, so the ledger lost it.
  - `submit()` now waits through ValidationError for IBKR's answer, as it
    does through PendingSubmit.
- A stop that opened a position (a sell stop entering a short) read "stopped
  out" in the ledger: any filled STP did. A stop or trailing stop reads as
  one only when its fill closed or reduced a position; a stop entry reads as
  the trader's reason, or "entry".

### Verified on paper (the Mac, through clyde's paper Gateway)

- place / modify as the trader; the dashboard's cancel of the trader's order
  went out on the trader's connection (client 30).
- A MES bracket placed and its orders cancelled.
- A 1-lot MES entry with a protective stop, then the dashboard's Sell. The
  trader's stop was cancelled on client 30 first, then the position was
  closed at market on client 80. No position and no working order were left.
- IBKR's realized P&L is net of both fills' commissions (`docs/broker.md`,
  Settled). The dashboard connection is sent every client's executions.
- The ledger shows the trader's reason on an entry and on its own close, and
  "manual sell" on the dashboard's.

### Changed

- The Ledger panel's Time is a small mono stamp instead of the symbol's 17px
  serif, the totals label spans Time to Symbol, and Reason takes the width
  the other columns leave, so the reason is no longer squeezed.

## [2.2.1] — 2026-10-29 — the ledger's reason says what happened

### Why

The owner scans the ledger for the story. A stop that filled is "stopped
out", not the sentence written when the stop was placed. A bracket's
target is a take-profit, not the entry's reason. Reasons are read at a
glance, so they are short.

### Changed

- Ledger Reason:
  - "stopped out" (or "trailing stop") for a filled stop, and "manual sell"
    for the dashboard's Sell;
  - otherwise the trader's reason;
  - with none, what the fill was (entry, take profit, limit exit, market
    close).
- `reason` is at most 30 characters: the tool help asks for a short one,
  and the daemon cuts longer text without refusing the order. On
  `place_bracket_order` it is stored on the entry only.

## [2.2.0] — 2026-10-29 — a ledger that tells what happened, and why

### Why

The owner reads the dashboard to find out what happened, for example how a
day ended down $400 with nothing open. 2.1.0's activity panel was the
broker's internal call log (roles, arguments, error text) and told no such
story. A trading ledger is the fills, each with what it was and why it was
placed.

### Added

- `reason` on `place_order`, `place_bracket_order` and `close_position`: the
  trader's sentence on why. The broker keeps it on every order the call
  placed and never sends it to IBKR. `orders.reason` is added to an existing
  `broker.db` on start.
- The Ledger panel (replaces Activity). One row per fill in the selected
  period (Today, 1W, 1M, 3M, YTD, All), newest first: time, buy/sell,
  symbol, quantity, price, total (× multiplier), realized P&L, and Reason.
  - Reason is what the fill was (entry, stop, trailing stop, take profit,
    limit exit, market close, dashboard close) followed by the trader's
    reason.
  - The footer shows the period's realized P&L and commissions.
- Fills are written to `account_fills` the moment the broker reports them,
  not only on the recorder's 5-minute sync.
- The broker's contract: an execution's `realized_pnl` is net of
  commissions. Whether IBKR's figure already is stays open until the first
  paper round trip (`docs/broker.md`).

### Removed

- `/activity`, `ActivityFeed.tsx` and `db.activity_read`. The Broker Log
  panel still shows the raw action log.
- `/trades`' old shape (`transactions`, `round_trips`) and the UI types for
  it.

## [2.1.0] — 2026-10-29 — the owner's hands on the account: Sell, Cancel and account activity

### Why

2.0.0 made the dashboard read-only. That choice was made when its Cancel
button could not reach the trader's orders (IBKR lets only the placing client
id cancel) and its Sell left the trader's stop live. The owner needs to
control positions from the UI directly. With one broker daemon holding every
connection, both can now work. 2.0.0 also removed the journal feed, the only
chronological record of what happened to the account on the dashboard.

### Added

- `POST /cancel/{perm_id}`: `cancel_order` by perm_id as the dashboard role.
  The daemon sends it on the connection that placed the order, so the
  trader's orders can be cancelled.
- `POST /sell?instrument_id=N`:
  - every working order on that instrument is cancelled first, each on the
    connection that placed it, then the whole position is closed at market;
  - if any order cannot be cancelled (placed by a program the broker holds no
    connection for), nothing is closed and the refusal comes back (409), so
    no leftover stop can fill after the close and open a position the other
    way.
- `GET /activity`: what changed the account, newest first. Orders placed,
  modified and cancelled (with the role: the trader's or the dashboard's),
  fills and order status changes, from the broker's action log.
- UI: the Sell and Cancel buttons are back, behind the same Yes/No confirm,
  keyed by instrument id and perm id. There is an Activity panel under Open
  Orders.
- Broker daemon `POST /record`: records the account, positions and orders
  now. The dashboard calls it after acting, so its next read shows the
  effect.

### Changed

- `docs/api.md`, `docs/ui.md`: the dashboard has controls again.

## [2.0.1] — 2026-10-29 — crypto on the venue the account trades, and cash-sized orders

### Why

The live account's crypto permission (Crypto Plus) is on ZEROHASH. IBKR
lists each coin at PAXOS and at ZEROHASH under different con_ids, and the
broker sent every crypto spec that named no exchange to PAXOS. So a trader
asking for BTC got no quote (not subscribed there) and no order (error 460,
no trading permissions), while ZEROHASH quoted BTC live. And IBKR sizes a
crypto market buy in cash, not in coins (error 10289: "You must set Cash
Quantity"), which `place_order` could not express.

### Added

- `broker.toml` `[ibkr] crypto_exchange` (default PAXOS). It is the venue a
  crypto spec with no exchange resolves to. clyde's file sets ZEROHASH.
- `cash_quantity` on `place_order` and `preview_order`: the order is sized
  in cash to spend instead of `quantity`. Give one or the other.
  `quantity` is no longer required by the signature, but an order with
  neither is still refused. Trade dicts report `cash_quantity` when set.

### Changed

- `docs/broker.md`'s config example has the new key.

## [2.0.0] — 2026-10-29 — the repo is what clyde runs, and one broker serves the trader and the dashboard

### Why

IBKR was implemented twice: the trader traded through the separate `ibkr_mcp`
server, and the dashboard read the account through this repo's own 6,200-line
`aitrader/brokers/` layer. Most of the rest of the tree was the pre-container
system — in-repo MCP servers, Alpaca and MYSE, the journal/thesis/memory
machinery, systemd units and the host installer — none of which runs on clyde.

The owner's design: one broker, backend chosen by config, that both the trader
and the dashboard use. A long-lived daemon owns every backend connection, so a
Claude Code relay no longer reconnects to the Gateway, and an order can always
be cancelled on the connection that placed it. Instrument identity is
translated through database tables, so a new backend is new rows and one
backend module, not a new tool surface.

### Added

- `aitrader/broker/` (see `docs/broker.md`):
  - `aitrader-broker`, the daemon. Its own compose service, loopback HTTP JSON
    (`POST /call/<tool>`, `GET /health`, `GET /events`). One connection per
    role from `~/.config/aitrader/broker.toml`; IBKR client ids are fixed
    there (trader 30, dashboard 80, the Gateway's Master API client), never
    leased, and a refused id (326) stops the daemon from starting instead of
    taking another one.
  - `broker.db`: `instruments` (the broker's own ids; a future's root and
    each dated contract), `instrument_map` (backend native id → instrument),
    `orders` (with the connection that placed each one), `live_state`,
    `equity_snapshots`, `account_fills`, `actions`.
  - The recorder, in the daemon on the dashboard connection: account,
    positions (with contract details) and open orders every 30 s, executions
    every 5 min, equity every 15 min. `journal.db`'s equity history is
    copied in once.
  - `actions`: every call and every pushed fill, order status and connection
    event, streamed at `/events`.
  - Account ids scrubbed from every result and event in the core.
  - `broker-mcp`, the trader's tools: a stdio MCP server that holds nothing
    and forwards each call to the daemon, so a ccloop relay no longer
    reconnects to the Gateway. The 25 tools of ibkr_mcp 0.2.0, defined once
    in `tools.py`; any contract spec may be `{"instrument_id": N}`, and every
    contract in a result carries its instrument id.
  - `backends/ibkr.py`: ported from ibkr_mcp 0.2.0; tool bodies unchanged
    except that each runs on the connection it is handed. A modify or cancel
    by perm_id goes out on the connection that placed the order.
- `aitrader/scheduler/` (`scheduler-mcp`): scheduler_mcp 0.1.0 moved into
  this repo unchanged, so the image builds from this tree plus ccenv only.
- `docs/broker.md`.

### Changed

- The dashboard is read-only and never talks to a broker (`api.py` 1.0.0):
  every endpoint reads `broker.db`. `/status` keeps its shape, adds `as_of`
  and `error`, restates cents-quoted futures prices from market value over
  multiplier / price magnifier, takes sector and industry from the
  contract's category and industry, `open_now` from its published trading
  hours, and the header's market flags from the exchange calendars. `/log`
  is the broker's action log; it used to tail session transcripts, which
  only worked on the old host install and never in a container.
- `docker/agent-run`:
  - registers `broker` (`broker-mcp`) and removes an old `ibkr`
    registration;
  - writes the trader's global `~/.claude/CLAUDE.md` into
    `claudeMdExcludes` on every start. The exclude used to be a hand edit
    in one machine's trader home, so a new home loaded ccenv's coding
    rules into the trader.
- `Dockerfile`: no `ibkr_mcp` / `scheduler_mcp` build contexts.
- `pyproject.toml`: entry points `aitrader-broker`, `broker-mcp`,
  `scheduler-mcp`, `aitrader-api`. Dependencies: `ib_async`,
  `pandas_market_calendars`, `fastapi`, `uvicorn` and `tomli-w` are now
  base dependencies, and `alpaca-py` is dropped.
- `config.py` 1.0.0: only the dashboard's keys remain.
- UI:
  - Sell and Cancel buttons replaced by Session and Status columns.
  - Analyze, Journal feed, position review and "Buy Cycle" removed.
  - The log panels are the Broker Log.
- Orders the broker places default to `order_ref` "aitrader" (was
  "ibkr-mcp").
- `docs/api.md`, `docs/ui.md`, `docs/docker.md`, `README.md` rewritten for
  the container stack.
- Outside this repo:
  - `~/trading/docker-compose.yml` gains `aitrader-broker`. The API needs
    no Gateway or `jts.ini`. The trader gets `broker.toml` read-only and no
    `IBKR_MCP_*` environment.
  - `~/aitrader/system-prompt.md` says "broker MCP tools".
  - `~/.config/aitrader/broker.toml` created.

### Removed

- The second IBKR implementation and everything around it:
  - `aitrader/broker.py`
  - `aitrader/brokers/` (IBKR, Alpaca, MYSE, router, pool, client-id lease)
  - `aitrader/mcp/` (broker, journal and scheduler servers)
  - `credentials.py`, `futures.py`
- The journal, thesis and memory machinery the trader no longer uses:
  - `journal_db.py`, `paths.py`, `thesis.py`
  - `memory_db.py`, `memory_reconcile.py`, `own_record.py`
  - `cycle_db.py`, `cycle_ledger.py`, `cycle_validate.py`
  - `audit.py`, `universe_stats.py`, `shape.py`, `risk.py`
  - `market_calendar.py`, `launch.py`, `asset_types.py`
- Dashboard endpoints: `/sell`, `/cancel`, `/thesis/check`, `/journal`,
  `/review`, `/actions/*`, `/bars`, `/snapshot`.
- The host install:
  - `systemd/`, `install.sh`, `uninstall.sh`, `gateway/`, `Makefile`
  - every `bin/` script but `aitrader-ui`
- `skills/`, `prompts/`, `extras/`, `scripts/` (including 1.82.0's
  `margin_preview.py`), `patterns.txt`, `SETUP.md`, `settings.toml.example`
  and `BRIEF.md`.
- Every test but `version_consistency.py` (all probed deleted code), and
  the docs of the deleted modules.

### Verified on clyde (live Gateway, read-only)

- The daemon connected on 30 and 80.
- Read tools worked through the daemon and through `broker-mcp` over stdio:
  status, account, positions, open orders, executions, contract details,
  quote by `instrument_id`, and `preview_order`. IBKR's own refusal came
  back: error 460, no futures permission on the account yet.
- MES contract months got instrument rows once, under one root, and were
  reused on a second lookup.
- No account id appeared in any result.
- A second daemon on the same ids was refused (326) and did not start.
- The dashboard served `/status` ($978 equity) from `broker.db`, and the
  removed endpoints answer 404.

### Not verified

- The order path (place, modify, cancel routing, brackets): it needs a paper
  Gateway, so it is tested from the Mac.
- A Gateway outage and recovery: that forces a full IBKR re-login with 2FA.
- Fills from other clients reaching the recorder: no fill has happened yet,
  and nothing on clyde shows whether 80 is set as the Gateway's Master API
  client id.
- The trader's start with the new `agent-run`: starting it trades the live
  account.

## [1.82.0] — 2026-10-29 — sizing the live account against real margin

### Why

The live account on clyde is to be funded with $5,000 and the trader trades
futures only. Whether that covers margin on even one contract is a question
for IBKR, not for a remembered table: margins move with price and volatility
and differ by account.

### Added

- `scripts/margin_preview.py`: an IBKR what-if order (never transmitted) for
  one lot of the front contract of each listed future, printing the initial
  and maintenance margin this account would be charged. An operator tool; the
  trader does not run it and nothing in it chooses a contract.

## [1.81.1] — 2026-10-29 — the trader's system prompt is named for what it is

### Why

`~/aitrader/trader-prompt.md` is passed with `--system-prompt-file` and
replaces Claude Code's default system prompt; the trader's only user prompt is
ccloop's `Begin.`. The old name read as a prompt fed to the trader, which hid
where its standing instructions actually come from.

### Changed

- `docker/agent-run` reads `<run dir>/system-prompt.md`; `docs/docker.md`
  says so. clyde's `~/aitrader` was renamed with it; agent-run exits with "no
  system prompt" in a home that holds only the old name.

## [1.81.0] — 2026-10-28 — paper and live are the same account to the trader

### Why

The trader is to start on a live account. The owner wants it to behave exactly
as it does on paper and not to know which it is on, and does not want a
paper-only fuse anywhere: a check that refuses a live account is itself a
paper/live branch. Nothing in the trader's own path ever called aitrader's
fuse module (the live trader trades through `ibkr_mcp`), but the dashboard's
connection and aitrader's broker MCP each enforced one, and IBKR crypto was
reported untradeable on a paper account.

### Removed

- The paper-only fuse: `PaperOnlyError`, `IBKRConnection.assert_paper()` and
  `is_paper_account()` (`ibkr_connection.py` 1.1.0), the `allow_live`
  argument through `IBKRConnectionPool` (1.1.0) and `IBKRBroker` (`ibkr.py`
  1.11.0), the `allow_live` setting (`config.py` 0.5.0), and the whole
  `aitrader/fuses.py` module, which nothing imported.
- `IBKRBroker.is_paper()`. Crypto is listed and reported tradeable (24/7) the
  same way on every account; one that cannot trade it gets IBKR's refusal at
  order time.
- The account id from the broker MCP (`broker_server.py` 0.17.0):
  `broker_status` drops `account`, `paper` and `allow_live`, and
  `get_account` strips the id. IBKR's DU/U prefix would say which kind it is.

### Changed

- Alpaca's endpoint comes from a new setting, `alpaca_paper` (default true),
  which says only which endpoint the Alpaca keys were issued for
  (`alpaca.py` 0.7.4, `api.py` 0.9.3). It used to be `not allow_live`.
- `CLAUDE.md` §1 and §3 and `BRIEF.md` §1 and §6: the mandate is a trading
  account, paper or live, behaving the same on either; three fuses, all in the
  loop, and no paper-only fuse.

Companion change: `ibkr_mcp` 0.2.0 removes its own paper-only fuse and stops
returning the account id.

## [1.80.4] — 2026-10-23 — the dashboard's P&L % is a share of the account

### Why

After 1.80.3 the signs were right, but the column still didn't add up. Each
row was P&L over that position's own cost, and the totals row was P&L over
the gross cost of all of them. For futures that cost is the full contract
notional, not money the account put up. A $38.5k account showed −$3,937 as
−7.45%, over $52.8k of notional and share cost. FGL showed −46.19%, its loss
on its own cost, where its effect on the account was −11%.

### Changed

- Dashboard Positions table: the column is now **P&L % Eq**, unrealized P&L
  over account equity, for every row and for the totals. The rows sum to the
  total (−$3,937 → −10.2%). The broker's `unrealized_plpc` is still served
  by `/status`, unchanged.

## [1.80.3] — 2026-10-23 — a position row reads in one set of units and one sign

### Why

The dashboard's Positions table contradicted itself in two ways.

- **Heat of 2,490% on a short 3 MZW.** IBKR's portfolio `marketPrice` for a
  cents-quoted future is in dollars (6.2715), while the entry (628.348) and
  the stop and limit orders (646, 595) are in cents. Heat measured the
  distance from 6.27 to 646 as the risk, and % Lim read 9,377%. The agent's
  `get_positions` carried the same 6.27 beside its own cents orders.
- **P&L % with the wrong sign on every short.** The percent was P&L over
  signed cost basis, and a short's cost basis is negative. MGC +$626 showed
  −1.53%, MHG −$123 showed +0.77%, and the totals row, dividing by the net
  of longs and shorts, showed −$3,257 as +5.92%.

### Fixed

- `ibkr.py` 1.10.2: for a root with `priceMagnifier` > 1, a position's
  `current_price` is `marketValue / (qty × point_value)`, in quoted units
  like everything else the adapter returns. MZW now reads 627.15 and its
  heat is 0.73%. `unrealized_plpc` divides by `|cost_basis|`.
- `api.py` 0.9.2: `map_position` divides by `|cost|` too.
- Dashboard: the totals row's P&L % is over gross cost (Σ |value − P&L|).
- `tests/futures_root_mapping.py`: the live MZW row as a regression case.

## [1.80.2] — 2026-10-05 — futures open/closed is the broker's or it is unknown

### Why

Two ways the futures open/closed answer could be wrong while reading as broker
truth:

- When the gateway couldn't answer within 10s, IBKR's `futures` flag fell back
  to Sunday-17:00-to-Friday-17:00 ET weekday arithmetic. That rule has no daily
  16:00–17:00 CT break, no holiday halt and no early close, so it answered Open
  through every one of them.
- The flag is ES's session, and it was the only session anything consulted.
  Grains pause 07:45–08:30 CT and close at 13:20 CT, and livestock trades a day
  session only. A ZC or LE position read as tradeable whenever ES was, on the
  dashboard and in the survey's `tradeable_now`.

### Changed

- `ibkr.py` 1.10.1: on a gateway failure `get_available_types` returns
  `futures: None` (unknown) instead of the weekday guess. Forex keeps its
  weekday fallback; IDEALPRO's week has no daily break for it to miss.
- `broker.py` 2.5.1: the `get_available_types` contract allows `None` and says
  consumers treat it as not-known-open.
- `broker_server.py` 0.16.1: `get_all_snapshots` carries `null` through as
  `tradeable_now` rather than collapsing it to `false`. The tool docstring says
  what `null` means and that the class flag is ES only.
- Dashboard: a `null` class flag renders **Unknown**, not Closed.

### Added

- Per-root futures sessions. `resolve_front_month` keeps the active month's
  `tradingHours` (in its `timeZoneId`) from the contract details it already
  fetches, so it costs no extra gateway call. `contract_open_now(root)` reads
  it, and `get_contract_open_now(root)` is the routed form.
- Futures snapshot CSV column `open_now`: this root's own session, blank when
  unknown.
- `/status` futures positions carry `open_now` (`api.py` 0.9.1,
  `enrich_positions_with_session`). The Sell button uses it before the class
  flag.
- `tests/futures_session_probe.py`: a read-only live probe that prints each
  root's `open_now` and upcoming windows against ES and `get_available_types`.

## [1.80.1] — 2026-10-05 — the dashboard tab says AITrader

### Why

The browser tab read "Trader" (the page's static title, and the fallback while
settings load or when they fail) or "aitrader" (the portd route name, once
settings loaded). The product is AITrader.

### Changed

- `ui/index.html` title and the tab title set by `App.tsx` are "AITrader". The tab
  no longer takes `portd_name`: that is the URL path name portd routes, not a
  display name.

## [1.80.0] — 2026-10-05 — a 2D chart period

### Why

warrior's dashboard has a 2D period (since ET midnight yesterday) and aitrader's
had none, so the two dashboards on the same account could not show the same
two-day P&L.

### Added
- A 2D button in the header chart, between 1D and 1W. `portfolio_since`
  resolves `2D` to ET midnight yesterday (like warrior's), on 5-minute points,
  and `/benchmark` gives 2D Yahoo's `5d` range at 5-minute bars, since Yahoo has
  no two-day range.

## [1.79.2] — 2026-10-05 — a period's P&L starts at its opening equity

### Why

The header's 1Y P&L read −$7,002.16 while warrior's, from the same equity
snapshots and the same live equity, read −$8,503.49. `downsample_snapshots`
kept one row per bucket, the bucket's close, including for the first bucket, so
the base every P&L is measured from was the first bucket's close, not the
period's opening equity. 1Y uses weekly buckets, so its base was the first
week's Sunday close (2026-05-03), and the first week's −$1,501.33 fell out.

### Fixed
- `downsample_snapshots` keeps the period's first snapshot as its own point,
  ahead of the buckets. Every range (1W/2W on hourly buckets, 1M/3M/6M on daily,
  1Y on weekly) now measures from the period's opening equity.

## [1.79.1] — 2026-10-04 — the trader's container is `aitrader`

### Why

The trader's service was named `aitrader-agent`, a name nobody chose. The
trader is what aitrader is, and attaching to it should be attaching to
`aitrader`, as `tmux attach -t aitrader` was before it moved into a container.

### Fixed
- The dashboard sidebar showed only long positions. `AllocationPanel` kept
  positions with `market_value > 0`, and a short's market value is negative,
  so with MES long and M6B/M6E/MJY short every donut showed MES alone and P&L
  read "1 winners · 0 losers" with three losing shorts. Every position held
  now counts, sized by |market value| and labelled "short" where it is one.
- Its Risk Concentration donut printed "Total Heat $0": heat is a fraction of
  equity (0.023 for 2.3%) and the donut formatted it as dollars. It prints as
  a percent of equity now.

### Changed
- The trader's compose service and container are `aitrader`; its in-image
  launcher (`docker/agent-run`) is installed as `aitrader-run`. Attach with
  `docker --context colima-ib exec -it aitrader tmux attach -t aitrader`. The dashboard services
  keep their names, `aitrader-api` and `aitrader-ui`.
- The trader runs ccloop with `--model=default --effort=high --cutoff=0`, the
  owner's settings, on both a new run and a resume. Model and effort were
  compose environment variables (`AITRADER_MODEL` / `AITRADER_EFFORT`,
  default `opus` / `high`); those are gone, so the flags are the one place
  they are set.
- The trader gets the owner's whole Claude Code harness, ccenv, which the
  image had left out except for ccloop: no ccmemory to keep lessons across
  relays and restarts, no subagents to read old transcripts, no ccusage. The
  image carries ccenv from GitHub at `/opt/ccenv` (compose context `ccenv`,
  replacing `ccloop`), and `aitrader-run` runs its installer into the trader's
  home on every start — the home is a mount, so nothing a build writes there
  would be seen. A failed install is logged to `~/.cache/ccenv/install.log` and
  does not stop the trader. `rsync` is added to the image: without it the
  installer's `cp` fallback nests each package a directory too deep on Linux
  and the install fails.
- The installer also writes the owner's global coding rules to
  `~/.claude/CLAUDE.md`; the trader's `~/.claude/settings.json` excludes that
  file (`claudeMdExcludes`), so it is written and never loaded.
- MCP servers are registered the ordinary way, at user scope in the trader's
  `~/.claude.json`: `ibkr` and `scheduler` by `aitrader-run`, `ccmemory` and
  `ccusage` by the installer. `docker/agent-mcp.json` and
  `--strict-mcp-config` are gone — strict mode ignored every server registered
  anywhere else, which would have dropped ccmemory and ccusage silently.
- `aitrader-run` sets `hasCompletedOnboarding` and the home directory's
  folder trust in `~/.claude.json` on every start. Onboarding otherwise
  ignores a valid credentials file and starts a new browser login, and
  accepting the trust screen for a home directory is not saved, so with no one
  at the terminal every start and every ccloop relay would stop at a screen.

## [1.79.0] — 2026-10-04 — aitrader as a container in the trading stack

### Why

On the Mac the dashboard and the trader ran as launchd agents, which start at
login, not at boot: after a power loss nothing ran until someone logged in.
The IB Gateway and warrior had already moved into one Docker Compose stack
(`~/trading`) that comes back at boot by itself. The trader is also meant to be
the model, trading by its own judgment every session — a run left with Claude
Code's default system prompt and a goal to finish built a fixed rule-based
script instead and stopped.

### Added
- `Dockerfile`, `.dockerignore`: one image for the dashboard API, the dashboard
  UI and the trader, run as three services (`aitrader-api`, `aitrader-ui`,
  `aitrader-agent`). The UI is built in a node stage; `ibkr-mcp`,
  `scheduler-mcp` and ccloop come in as named build contexts. The build fails
  if `mcp` resolves to 2.0 or later.
- `docker/agent-run`: the trader's entrypoint. ccloop runs Claude Code as an
  interactive TUI (subscription, not API billing) with the run dir's
  `trader-prompt.md` replacing the default system prompt, only the image's MCP
  servers, and a criterion that is never met. It resumes the newest run started
  with that criterion. Run inside tmux so the session can be attached.
- `docker/agent-mcp.json`: the agent's MCP servers by their in-image commands.
- `docs/docker.md`.

### Changed
- `settings.toml` `portd_admin` (default `http://127.0.0.1:2019`): where portd's
  admin API is. In a container portd is on the host, so the API and UI could
  not register their routes and fell back to fixed ports.
- `aitrader/portd.py` sends `Host: localhost:<port>` with every admin request:
  Caddy's admin API refuses (403) a Host that is not its own listen address,
  which a request from a container to the host's name is not.

## [1.78.2] — 2026-10-02 — portfolio history ends at the live equity

### Why

The dashboard's period P&L is the `/portfolio_history` curve's last point less
its first, and the curve ended at the last equity snapshot — up to 15 minutes
old. On 2026-10-02 it read −$815.63 off the 13:33 ET snapshot while the account
was at −$806.27, and another dashboard on the same account, which ends its curve
at the live equity, showed the live figure.

### Changed
- `/portfolio_history` appends the live account equity (the ~3 s `/status`
  cache) as the curve's last point, before downsampling, so it is the last
  bucket's close. The response carries `live`: false when the gateway is
  unreachable, and the curve then ends at the last snapshot as before.

## [1.78.1] — 2026-10-02 — seed equity history from another recorder of the same account

### Why

A tracker that starts today has no equity history: the curve begins at its
first snapshot and `day_pl` baselines off whatever it recorded first, not ET
midnight. Another program sharing the account had recorded its equity for
longer, in a table of the same shape — but that program had switched brokers
the day before, so most of its history is a different account's.

### Added
- `scripts/import_equity_snapshots.py` — copies rows from another
  `equity_snapshots` table into the journal. `--since` is required and has no
  default: the source carries no account column, so the operator states where
  its history becomes this account. Dry run unless `--apply`; rows whose
  timestamp is already present are skipped, so a rerun writes nothing;
  `notes` becomes `import: <source notes>`. Used once on 2026-10-02: 100 rows
  from the source's broker switch (2026-10-01 15:32 UTC, equity 44,347.33)
  onward; the ~800 earlier rows were the previous broker's account and were
  not copied. A rerun reported 100 present, 0 to copy. Then 9,233 rows from
  the itrader node's journal (2026-04-27 to 2026-09-25), the same paper
  account: DUQ124417 is the only account number in that journal and its logs,
  and its imported "infra trader" backfill joins its own first snapshot at
  2026-06-15 within $4. No step over 5% between consecutive rows; the account's
  100k→50k paper reset predates the window. Copied with SQLite's backup API —
  a plain file copy of the WAL-mode journal missed its 25 newest rows.
- `tests/status_timing_probe.py` — live, spare client ids: times each broker
  call inside an uncached `/status`. A fresh API process spends ~5 s of its
  first `/status` in `get_available_types` (forex/futures trading windows,
  cached per ET date); steady-state polls take 6–100 ms.

## [1.78.0] — 2026-10-02 — the dashboard API tracks the whole account itself

### Why

The dashboard could show every position and every client's open orders, but
it recorded nothing on its own: equity snapshots came from a separate systemd
timer polling `/status`, and trade history came only from the API connection's
own session fills — on IBKR, client 80's fills since the API started, which is
normally none. Running the API alone as a tracker for an account shared with
other programs therefore gave a dashboard with no trade history and, off
Linux, no snapshots at all (the timer is a systemd unit).

Building it exposed that `get_historical_executions` had never returned a row.
`reqExecutionsAsync` resolves to a list of `Fill`; the method iterated
`trade.fills` and raised `AttributeError: 'Fill' object has no attribute
'fills'` on the first execution. Reproduced live against the paper Gateway by
`tests/historical_executions_probe.py` before the fix, and 70 executions from
three API clients after it.

### Changed — `aitrader/brokers/ibkr.py` 1.10.0
- `get_historical_executions` iterates the fills `reqExecutions` returns, and
  reads each execution's stored fill (the one IBKR's commission report
  updates); for an execution the connection had already seen, ib_async hands
  back a fresh copy with an empty report.
- `normalize_fill` adds `client_id`, `perm_id`, `order_ref`, `exchange`,
  `sec_type`, and the commission report's `commission`, `commission_currency`
  and `realized_pnl` (None until the report arrives). Existing keys unchanged.

### Added — `aitrader/journal_db.py` 0.3.0
- `account_fills` table with `account_fill_upsert` / `account_fills_read`:
  every API client's executions, keyed on the execution id. Kept apart from
  `transactions`, which the agent reads as its own ledger, so another
  program's fills never enter the agent's record of what it did.

### Added — `aitrader/api.py` 0.9.0
- `track_account` thread, started by `main()`: an equity snapshot every 15 min
  (`notes="api tracker"`) and an execution sync every 5 min. Records only;
  places, modifies and cancels nothing.
- `/trades` reads `account_fills`, honours `period` (ET-aware, as
  `/portfolio_history`), sums the broker's realized P&L, and adds `client_id`,
  `order_id`, `exec_id` and `realized_pnl` per row with `order_ref` in
  `strategy`.
- Whole-account history needs the Gateway's Master API client id set to 80.

### Tests
- `tests/historical_executions_probe.py` — live: the executions the broker
  returns, by client id.
- `tests/account_fills_ledger.py` — live, temp journal: one row per execution,
  re-sync adds none, a recorded commission is never overwritten, `since` by
  instant, several clients kept apart. 10/10 pass (74 executions, clients 17,
  30, 34).

### Open
- The `aitrader-snapshot` timer still exists; a node running both records two
  snapshots per interval. Retiring it touches the `Makefile`.

## [1.77.7] — 2026-09-23 — the agent's trade history includes today

### Why

`transactions_read(since="2026-09-23T00:00:00Z")` returned zero rows on a
day with four fills (MCL short, QG buy, QG stop-out, META buy), all present
in the ledger. `tx_read` filtered `transaction_time >= ?` as a string. Rows
are stored `2026-09-23 13:57:55+00:00` and callers pass the T form, and `" "`
sorts before `"T"`, so every fill on the `since` day compared as earlier and
was dropped. The constitution sends the agent to `transactions_read(symbol,
since)` to see "whether you are buying back something you just sold", which
is exactly the same-day case. `own_record` (the history attached to every
`get_bars`) calls the same function and lost the boundary day of its window.
The report had the identical defect and was fixed on its own side earlier;
the shared reader was not.

### Changed — `aitrader/journal_db.py` 0.2.1
- `tx_read` compares instants: `julianday(transaction_time) >=
  julianday(?)`. Verified on the live ledger: all 255 stored rows parse, and
  offset forms (`2026-09-22T19:00:00-05:00`) resolve to the same instant.
  An unparseable `since` raises `ValueError` instead of returning an empty
  list.
- The other `since` filters (journal entries, equity snapshots) store T-form
  times and are unaffected.

### Tests
- `tests/transactions_since.py` (read-only, live ledger): `since` = today
  00:00Z returns exactly the 4 fills whose instant is at or after it
  (counted independently); the −05:00 form of the same instant matches;
  garbage raises. ALL PASS; also at 2026-09-22T14:28:21Z (8/8).

## [1.77.6] — 2026-09-23 — the wait hook survives a rebuilt run dir

### Why

1.77.3 registered `aitrader-wait-hook` by editing the live run dir's
`.claude/settings.json` by hand. A freshly created run dir, or another node,
would have come up with no hook and no enforcement of the GATE table. The
agent's `tools/futures_cut.py` workaround (a hardcoded ÷100 on "cents"
contracts that was wrong for CC and ZM) became actively harmful once the
survey reported true dollars, and was deleted at the owner's direction.

### Changed — `Makefile` (`run-dir`)
- Writes the PreToolUse registration (matcher `mcp__scheduler__wait_.*`,
  command `$(LOCAL_BIN)/aitrader-wait-hook`). Idempotent: any existing
  aitrader-wait-hook entry is replaced, never duplicated. Run twice against
  the live run dir, settings.json stayed byte-identical to the hand-made
  registration.

### Removed
- Run dir `tools/futures_cut.py`. The agent's note
  `four-lenses-on-seventy-contracts-is-not-a-futures-survey` was updated so
  it no longer points at the script or describes the fixed artifacts as
  live.

## [1.77.5] — 2026-09-23 — every futures survey prices all 70 roots; a refused wait does not end the cycle

### Why

The 08:32 CDT cycle's snapshot result reported `count 49 · requested 70`.
`dropped` named ZC through VXM, the whole tail of the table, each "snapshot
carried no price". The agent wrote it off as "sessions shut", but CME
crypto futures and VIX were trading. `tests/snapshot_repeat_probe.py`
reproduced it in one process: the first call priced 70/70 in 23s, then
every later call priced 44/70 in exactly 2.0s. `ib_async` paces outgoing
requests at ~45/s, and `get_snapshots` read the tickers after a fixed 2s.
When front months are cached (every survey after a broker server's first),
the burst of 70 quote requests goes out at once, and the requests queued
past the first second hadn't returned by the read. That is the "intermittent
20-root drop" seen since 9/22. In the agent's long-running server it hit
nearly every cycle and removed grains, softs, livestock, CME crypto and VIX
from the survey.

In the same cycle the wait hook refused the sleep (leaders EMD, ZF, E7, GC,
2YY owed), and the agent re-called the wait seven seconds later with no rows
written. It went through because the refused wait's tool_result, the
refusal text, counted as the end of the cycle, so the retry saw an empty
cycle.

### Changed — `aitrader/brokers/ibkr.py`
- `get_snapshots` waits until every requested ticker has a `last` or
  `close`, polling every 0.25s under a deadline of 2s + 1s per 20 contracts
  (15s cap), instead of a fixed 2s. Five consecutive calls in one process
  now price 70/70 each, warm calls in 2.6-3.3s.

### Changed — `bin/aitrader-wait-hook`
- A wait whose tool_result is an error (a refusal) no longer closes the
  cycle.
- Up to three refusals per cycle, then the next attempt sleeps (no-wedge
  cap).

### Tests
- `tests/snapshot_repeat_probe.py` (live, N calls in one process).
- `tests/wait_hook_transcripts.py` now takes `TRANSCRIPT@CUTOFF` and runs
  the hook on the real transcript truncated to the moment of the wait. At
  9/23 13:33:30Z (the sidestepped refusal) and 12:23:42Z (no GATE): refused
  three times with the owed leaders named, and the fourth attempt sleeps.
  ALL PASS.

## [1.77.4] — 2026-09-23 — every sector leader's GATE row carries its multi-week facts

### Why

The first cycle under 1.77.3 (08:02 CDT) was the first full one. It had a
`SECTORS:` line with both leaders per complex, a GATE table with a row for
every leader, an AUD/USD short ranked above crude and blocked by a real
number (R:R 1.4 against a 2:1 line, range 155% spent), and a concrete
re-entry trigger. But the ag row read "ZC / ZM / LE / KC … 0.49 / 0.02 / 0 /
0.06 ATR". Coffee, −20.5% over 20 sessions, was dismissed on today's move
alone. The GATE clause (1.77.1) forbids that without `ret20` · `pos52`, and
the hook only checked that each leader was named.

### Changed — `bin/aitrader-wait-hook`
- Every futures sector leader must appear on a GATE line that is TAKEN or
  carries `ret20`. Otherwise the wait is refused once with `Next required
  action: in each GATE row for <leaders>, write that name's ret20 · pos52
  beside the blocking number`. This is stricter than the prose clause
  (which covers only rows blocked on today's move) because telling those
  rows apart would mean parsing the reason. It's the same two numbers
  already on the `SECTORS:` line. Symbols match on token boundaries, so
  `ZC` never matches inside `MZC`.
- Still once per cycle, still exit 0 on any error.

### Tests
- `tests/wait_hook_transcripts.py` takes refusal transcripts only (no real
  cycle yet satisfies the new rule, and no transcript is fabricated). The
  08:02 cycle is refused naming 13 leaders, including KC, ZM, ZC, LE, and
  its second attempt sleeps.

## [1.77.3] — 2026-09-23 — the GATE table must exist before the agent sleeps

### Why

First cycle under 1.77.2 (07:21 CDT): the agent made both per-sector calls
and wrote both leaders for every complex (grains: MZC today, ZM +5.6 ATR over
20 sessions; softs: SB today, KC −5.3 ATR). Then it skipped the step 4(c)
GATE table entirely, wrote `CASH: RETAIN` and slept 35 minutes. The leaders
never got a TAKEN-or-number decision. The constitution calls that "step 4
NOT DONE", and nothing ever enforced it: `cycle_validate` reports mechanical
events on a timer, and feeding it back into the session was still open work
(docs/cycle-ledger.md). The run dir had no hooks at all.

### Added — `bin/aitrader-wait-hook`
- PreToolUse hook on the scheduler's `wait_*` tools. It reads this cycle's
  transcript (everything since the previous wait returned). If the cycle
  surveyed but its text has no GATE section, or a futures sector leader from
  this cycle's `rank_instruments(per=sector)` results is not named after the
  GATE marker, it refuses the wait with one positive line: `Next required
  action: write the step 4(c) GATE table … (leaders) … then call the wait
  again.`
- It refuses at most ONCE per cycle, and the second attempt always sleeps,
  so a defect can never wedge the loop. Any error exits 0. It checks that
  the table exists and names each leader; it never reads what a row decided.
- Registered in the run dir's `.claude/settings.json` (`hooks.PreToolUse`,
  matcher `mcp__scheduler__wait_.*`). Backup:
  `settings.json.backup-20260923`. The Makefile's `run-dir` target does not
  write it yet.

### Tests
- `tests/wait_hook_transcripts.py`, run on the agent's real 9/23 transcripts
  with a throwaway HOME: the 07:12 cycle (full GATE) sleeps. The 07:21 cycle
  (no GATE) is refused with the 17 leaders named, and its second attempt
  sleeps. ALL PASS.

## [1.77.2] — 2026-09-23 — each complex's multi-week leader reaches the decision

### Why

First cycle under 1.77.1 (07:12-07:16 CDT): the agent opened its first
non-crude position (long 2 QG, a weather-driven natural gas box breakout),
but it's still energy. It also ignored 1.77.1's GATE clause: only 1 of about
25 today's-move rejections carried `ret20` · `pos52`. A clause buried in the
GATE paragraph was skipped on the first cycle. The sector leaders were still
picked by TODAY's move, so a complex in a multi-week trend never reached the
table. The 20-session view that cycle, per complex: coffee −20.5% (−5.3 ATR),
soybean meal +12.8% (+5.6 ATR, pos52 94), gold −6.3%, VIX futures −7.6%.
None of those showed up in a one-day ranking.

### Changed — `aitrader/mcp/broker_server.py`
- Survey CSV gains `ret20_atr` = ret20 ÷ atr_pct: the 20-session move in
  units of the instrument's own daily range, comparable across instruments.

### Changed — `prompts/constitution.md`
- 3(c2) makes two per-sector calls: `by=move_atr` (today) and
  `by=ret20_atr` (20 sessions). The `SECTORS:` line carries both leaders
  per complex, each written as `symbol · move_atr · ret20 · pos52`. The
  multi-week facts are now part of the required line itself, not a
  separate clause, and every leader gets a GATE row under 4(c).
- COUNT YOUR CALLS: two (c2) calls. 1.77.1's GATE clause kept, with its
  explanation shortened (39,933 chars, 25 NOT-DONE clauses).

### Tests
- `tests/survey_sector_breadth.py` checks `ret20_atr` and the 20-session
  per-sector view: ALL PASS live, 70/70.

## [1.77.1] — 2026-09-23 — a one-day gate has to look at the multi-week facts

### Why

1.77.0 worked as built. The agent's first cycle under it (07:09 CDT)
surveyed 70/70 futures, wrote a `SECTORS:` line naming all ten complexes,
and gave every leader a GATE row: BRR, EMD, ZC, LE, ZB, SB, VX. Then it
rejected every one of them the same way: "X ATR < 1.0". That threshold on
TODAY's move appears in the journal since at least 9/16. No note or rule
ever set it; it's a habit. Applied to every row, it passes only names that
already moved more than an ATR today, which on an ordinary day is the
energy complex. A multi-week trend or a 52-week extreme in grains or softs
never shows up in a one-day figure.

### Changed — `prompts/constitution.md`
- 4(c) GATE: a row blocked only by today's move against a threshold must
  also write that name's `ret20` · `pos52` from the survey; omitted = step 4
  NOT DONE. It prescribes no level and no direction. It requires the agent
  to look at the multi-week facts before its one-day gate rejects a name.
- 4(c) TAKEN-notional bullet: explanation shortened to stay under the
  40,000-character ceiling (39,961). Every label, the fallback order and the
  fuse are unchanged. NOT-DONE clauses: 25 (24 in 1.77.0).

## [1.77.0] — 2026-09-23 — the futures survey sees every complex, not just crude

### Why

The owner: "This dude simply will not get off MCL … this whole stuck on MCL
thing has got to stop." Overnight 9/22-9/23, every journal entry weighed
crude, diesel and natural gas and nothing else. Measured on the live futures
CSV, the survey was built to produce exactly that:

- Two of the four required survey lenses were empty on futures:
  `day_notional` was filled on 0 of 50 rows and `rel_vol` on 0 of 50. The
  code never computed futures dollars traded ("futures need the
  multiplier"), and IBKR returns no prior-day volume. So the futures
  "multi-lens" cut was really top-3 by % move each way.
- Raw % move crowns the most volatile complex. Crude's ATR is 4.0% of price,
  heating oil 3.6% and natural gas 2.8%, against a board median of 0.96%.
  Ranked by move in the instrument's OWN ATR, the same morning's leaders were
  the peso, sterling, the Aussie dollar and gas.
- Futures rows had no sector, so nothing could spread the survey across
  complexes.
- The agent's 05:25 survey had 50 of 70 rows: every grain but corn, all
  softs, livestock, VIX and the CME crypto futures were missing, with no
  sign anything was missing. Run standalone on fresh connections the same
  call returned 70/70 in 28.7s; the drop is confined to the long-running
  broker server, whose IBKR connections failed to reconnect cleanly after
  the gateway's 18:45 restart and whose log went silent after it.

### Added — `aitrader/futures.py` 0.4.0
- `SECTORS` / `sector_for(root)`: each root's complex (equity_index,
  energy, metals, rates, fx, grains, softs, livestock, crypto, volatility).
  A fixed classification, the futures counterpart of a stock's sector.

### Changed — `aitrader/mcp/broker_server.py`
- Survey CSV: futures rows always carry `sector`. Every type gains
  `move_atr` = pct_1d / atr_pct. Futures `day_notional` / `prev_notional`
  = price × contracts × point value, true dollars.
- The snapshot result reports `requested` and `dropped` ({symbol: reason})
  and logs a warning when anything is dropped. A short file is no longer
  silent.
- `rank_instruments(per=<column>)`: top n within each group, with every
  group in the file listed (count 0 when empty).

### Changed — `prompts/constitution.md` (backup `constitution.md.backup-20260923`)
- New step 3(c2): whenever futures has data, call
  `rank_instruments(asset_type=futures, by=move_atr, direction=abs,
  per=sector, n=1)` and write a `SECTORS:` line with every complex's leader,
  plus any `dropped`. Missing line or group = step 3 NOT DONE. The leaders
  join RANK (4b) and get a GATE row (4c), so each complex gets a TAKEN or a
  blocking number every cycle. What to trade stays the agent's call.
- To stay under the 40,000-character ceiling (39,925 → 39,985), explanation
  sentences were shortened in 0, 3(b), 3A and 6. No fuse, table column, step
  number or tool signature changed: 23 NOT-DONE clauses before, 24 after.

### Added
- `tests/survey_sector_breadth.py` (live): builds the real futures CSV and
  checks every root present or reasoned-dropped, sector on every row,
  move_atr, futures day_notional, dollar notional, one group per complex.
  From source against the gateway: ALL PASS, 70/70, day_notional 67/67.
- `tests/futures_snapshot_probe.py`: per-root view of what get_snapshots
  returned, marking the ones the survey drops.

## [1.76.3] — 2026-09-22 — the futures universe stats actually compute

### Why

1.76.2 said `atr_pct` was blank on 52 of 70 futures only because
`aitrader-universe` had not run since the table grew. That was wrong. Run on
demand, it printed `futures: 0/70 stored · 1 failed batches`, so tonight's
timer would have failed the same way and left all 70 blank.

`tests/universe_futures_probe.py` surfaced the exception the runner
swallows: `TimeoutError`. On IBKR, `get_bars` is one serial pull per symbol
(front-month resolution, now with a volume quote on up to four months, plus
two 280-day history windows for the 400-day pull), all inside ONE pool call
capped at 120s. The runner sent all 70 roots in a single 200-symbol batch. 18
roots fit in 120s; 70 do not. Each root on its own returned bars.

### Changed — `aitrader/universe_stats.py` 0.1.2
- `BATCH_BY_TYPE = {"futures": 10}`: futures are pulled 10 roots per call.
  Run from source: `futures: 70/70 stored · 0 failed batches` in 3m47s, and
  `atr_pct` is present on all 70.
- A failed batch prints its exception and its symbol range. A bare count is
  how this failure went unexplained.

### Added
- `tests/universe_futures_probe.py`: repeats the runner's futures pull and
  prints the traceback. With `--per-symbol` it names any root that fails
  alone.

## [1.76.2] — 2026-09-22 — cents-quoted futures are worth dollars, not 100× dollars

### Why

The agent, auditing its own futures screen: "The `notional` column is 100×
too high for every cents-quoted contract. It told me a sugar contract was
$2,079,840 — 4,537% of my equity. It's $20,798." It had written a rejection
off that number, and the whole grain, softs and livestock board went with it.

The cause was mine. IBKR's contract `multiplier` and `minTick` are in
DOLLARS, but grains, softs and livestock are QUOTED in cents (corn 536.25,
sugar 18.57), in snapshots, bars, fills and order prices alike. IBKR states
the ratio as `priceMagnifier`, and `futures.py` never recorded it. Read from
the gateway: 100 for ZC MZC ZS MZS ZW MZW ZL KC SB CT LE HE, 1 for the
other 58 roots. Cocoa and soybean meal quote in dollars, so the agent's own
workaround, which divides CC and ZM by 100 too, is wrong for those two.

The bad dollar conversion reached more than the survey:
- `position_size` and the risk receipt on every order used the raw
  multiplier, so a corn stop was priced 100× too dear and sized 100× too
  small.
- `round_to_tick` rounded a cents quote to the dollar tick (0.0025 on corn),
  so an off-grid order price like 536.30 would have gone to the exchange.
- A futures position's `avg_entry_price` came back in dollars (0.1857)
  beside a `current_price` in cents (18.57).
- `aitrader-report` P&L on those roots was 100× too large.

The other defect the agent reported, `atr_pct` blank on 52 of 70 futures,
is not a code defect. `universe.db` holds exactly the 18 roots it computed
at 02:30 UTC today. 1.76.0 widened the table to 70 later that day, and
`aitrader-universe` has not run since. Its next timer fills the other 52.

### Changed — `aitrader/futures.py` 0.3.0
- Each row carries `magnifier` (IBKR's `priceMagnifier`, default 1).
- `point_value(root)` = multiplier / magnifier, the dollars per 1.0 of a
  quoted price. `quoted_tick(root)` = minTick × magnifier. `round_to_tick`
  uses `quoted_tick`. `get_multiplier` and `get_tick_size` are removed:
  every caller converted a quoted price, and both returned the figure that
  was wrong for it.

### Changed — `aitrader/mcp/broker_server.py`
- Futures survey rows: `multiplier` is `point_value`, `tick` is
  `quoted_tick`, and `notional` is true dollars for every root.
- `position_size` and the order risk receipt use `point_value`.

### Changed — `aitrader/brokers/ibkr.py`
- `normalize_position` divides `averageCost` by the point value, so
  `avg_entry_price` is in the same units as `current_price`. The position's
  `multiplier` is the point value too.
- `discover_future` records `priceMagnifier` for a root resolved at runtime.

### Changed — `bin/aitrader-report`
- `pnl_basis` uses `point_value`, because fill prices are quoted units.

### Tests
- `tests/futures_contract_probe.py` prints `priceMagnifier`, and `--check`
  compares it: 70/70 PASS against the paper gateway.
- `tests/futures_root_mapping.py` checks point value, quoted tick and
  rounding for corn, sugar, cattle, cocoa and meal, plus a sugar position's
  entry in cents. `tests/risk_arith.py` checks corn stop dollars.

## [1.76.1] — 2026-09-22 — futures resolve to the month that trades, not the nearest one

### Why

The owner: "it is seriously tunnel visioning on MCL." One of the agent's
notes, `route-commodity-theses-to-equity-etfs-not-futures`, says futures are
"unexecutable for a stop-based method" because on 2026-08-05 9 of 11 MGC
5-minute bars had v=0 and high == low — no swing point to put a stop at. It
has routed every commodity thesis to an equity ETF since, and only MCL was
later found to print structure.

Re-measured through the agent's own path (`get_bars`, asset_type=futures):
MGC was fine today, but GC and SIL were 100% zero-volume and flat, MHG 94%,
6E 66%. Full-size gold does not go a morning without a trade. The cause was
mine: `resolve_front_month` returned the NEAREST expiry, and for products
listing serial months that month is close to empty —

| root | month I resolved | its volume | month that trades | its volume |
|---|---|---|---|---|
| GC  | Sep 2026 | 2   | Dec 2026 | 92,273 |
| SIL | Sep 2026 | 1   | Dec 2026 | 29,891 |
| SI  | Sep 2026 | 4   | Dec 2026 | 21,400 |
| MHG | Sep 2026 | 103 | Nov 2026 | 7,500 |
| 6E  | Oct 2026 | 378 | Dec 2026 | 83,521 |

The agent's note was an accurate reading of the contract I handed it. MCL,
MES and ZC were unaffected only because their nearest month is also their
active one. Orders went to the same empty months, which for a physically
settled metal is the month nearest delivery.

### Changed — `aitrader/brokers/ibkr.py` 1.9.1
- `resolve_front_month` picks the ACTIVE month: drop months within 5 days of
  expiry, take the nearest 4, choose the one with the most volume on IBKR's
  quote. Volume is a published fact; this chooses which listing of the same
  instrument an order goes to, like the roll rule already did. IBKR's CONTFUT
  was checked and rejected — it maps GC to October (2,974) over December.
  Shut tape (no volume anywhere): nearest month, retried after 30 minutes.
- `month_volumes`: one quote read across the candidate months, delayed data
  allowed. The first cut omitted `reqMarketDataType(3)`; `get_bars` reaches
  this path without the snapshot code having set it, every volume read 0,
  and every root fell back to the nearest month — the re-measure showed no
  change until it was added.
- `prefetch_front_months`: the futures survey resolves the universe 20 roots
  at a time, so the first survey of the day stays seconds, not a minute, and
  under IBKR's market-data line cap.

### Measured after (same probe, same morning)
GC, SI, SIL, MHG, 6E: 0% zero-volume, 0% flat 5-minute bars. MGC moved to
December (213,294 vs October's 20,285). Thin in every month, so thin in fact:
10Y (micro yield), MZC (micro corn).

### Added
- `tests/futures_bar_structure_probe.py`: per root, the share of zero-volume
  and flat bars through the driver's `get_bars`.
- `tests/futures_month_liquidity_probe.py`: per root, the first listed months
  with bar volume, quote volume, and where IBKR's CONTFUT points.
- `tests/futures_live_smoke.py`: GC/SI/6E months chosen by volume, and their
  5-minute bars under 20% flat.

### Changed — itrader run-dir memory (after the deploy, so the notes match the running driver)
- `route-commodity-theses-to-equity-etfs-not-futures`: retracted in place,
  same filename. Both of its reasons are gone — the flat bars were the dead
  month, and futures stops fire. No standing rule to route a commodity thesis
  to an ETF remains.
- `compiled-futures-execution-and-data-on-ibkr-paper`: §7's "very likely still
  binds for MGC/GC" updated with the measurement; the §6 MGC-vs-GC "treat the
  complex as unreadable" read now names the month mismatch as the likely cause.

Deployed to itrader 2026-09-22 (`make full` + `aitrader-api` restart).

## [1.76.0] — 2026-09-22 — the futures universe is IBKR's answer, not my list; and a ticker is not an asset class

### Why

The owner asked why a deterministic script decides what Opus can see. The
answer was that `aitrader/futures.py` held 18 roots I picked by hand when I
built the futures universe, with exchanges, multipliers, ticks and margins
typed from memory. That list decided what the agent could see (the survey and
`get_tradeable_assets` read only it) and what it could place: an unlisted root
resolved with a guessed exchange (`CME`) and a 0.01 tick, so Treasuries, micro
silver, currency futures, grains and CME crypto were unreachable. The
driver's own docstring called it "the COMPLETE infra enumeration of what the
broker offers". It was a curated shortlist — the kind of choice the
constitution says belongs to the agent.

Checking it against IBKR found it wrong in ways that could hurt:

- **Two ticks were wrong.** MHG was typed 0.001 (IBKR: 0.0005), PA 0.10
  (IBKR: 0.50). A palladium stop rounded to 0.10 is off-tick.
- **IBKR files some products under another symbol.** Micro silver is symbol
  `SI` with trading class `SIL` (an earlier `SIL` row had silently failed to
  resolve for this reason); the full-size currencies are `EUR`/`6E`,
  `JPY`/`6J`…; bitcoin is `BRR`/`BTC`. The driver read `contract.symbol`
  everywhere, so a Micro Silver position would have come back as `SI` and been
  valued at 5,000× instead of 1,000×. And `SI`'s own front-month lookup could
  return a Micro Silver month, since both share the symbol.
- **Any table root was taken as a future when no `asset_type` was passed** —
  and the agent omits it routinely for stocks. `CL` is Colgate, `ES`
  Eversource, `NG` NovaGold, `SI` Silvergate: a bare `CL` order was a crude
  order. The overnight-trigger flag and tick rounding were keyed on the same
  name, so a Colgate stock stop got futures handling. The wider universe adds
  `ZS` (Zscaler), `ZM` (Zoom), `LE`, `HE`, `CC`, `SB` — this had to be fixed
  before the table could grow.

### Changed — `aitrader/futures.py` 0.2.0
- 70 roots, every one read from IBKR's `reqContractDetails`: equity index
  (E-mini + micro, plus MidCap), energy (CL/QM/MCL, NG/QG, RB, HO), metals
  (GC/MGC/1OZ, SI/SIL, HG/MHG, PL, PA), rates (ZT ZF ZN TN ZB UB and the
  2YY/5YY/10Y/30Y micro yields, which are priced IN YIELD), currencies (6E E7
  M6E, 6J MJY, 6B M6B, 6A M6A, 6C MCD, 6S MSF, 6M), grains (ZC ZS ZW + micros,
  ZM, ZL), softs (KC SB CC CT), livestock (LE HE), crypto (BRR MBT ETHUSDRR
  MET MXP) and VIX (VX VXM). Each row carries a readable `name`.
- `ib_symbol`/`trading_class` where IBKR's naming differs from the root;
  `root_for`/`ib_fields` map between them. The crypto roots are IBKR's symbols
  because `BTC`/`ETH` already route to spot crypto.
- `DISCOVERED` + `register`/`spec_for`: a root resolved from IBKR at runtime
  joins every lookup (multiplier, tick rounding) for the process's life.
- `MARGIN_ESTIMATES` and `get_margin_estimate` removed. They were typed from
  memory, never refreshed, and could not be sourced for 50 new roots.
- Not available on IBKR, so not added: Micro Henry Hub (MNG). `MXP` on IBKR is
  Micro XRP, not the peso; the peso is `6M`.

### Changed — `aitrader/brokers/ibkr.py` 1.9.0
- `agent_symbol(contract)`: the one contract→symbol read, trading-class aware.
  Used by `normalize_order`, `normalize_position`, `normalize_fill`,
  `modify_order`, and — through `contract_is` — `held_contracts` and
  `get_open_orders_for_symbol`.
- `make_contract` → `bare_root_means_future`: with no `asset_type`, a futures
  root is the future when one is held under it, or when no US stock trades
  under the name (MCL, MES, 6E — the agent's bare `MCL` calls keep working).
  When a real stock does, it RAISES naming both and asks for `asset_type`,
  because either silent choice is wrong for someone: a bare `CL` was a crude
  order, and a bare `ES` bar request would otherwise get Eversource's bars.
  19 of 70 roots collide (`--collisions`): ES, EMD, CL, NG, RB, MGC, SI, SIL,
  HG, PL, MCD (McDonald's), ZS, ZM, KC, SB, CC, LE, HE, MET. MGC — which the
  agent traded — is also a Vanguard ETF.
- `resolve_outside_rth(contract, …)` and every tick-rounding branch read the
  resolved contract's `secType`, never the name.
- `resolve_front_month` builds from IBKR symbol + trading class, keeps only
  that class's months, and caches per root per UTC day.
- `discover_future(root)`: resolves an unlisted root from IBKR (by symbol, then
  by trading class); raises naming every listing when a root is ambiguous.
- `get_snapshot`/`get_snapshots` release each market-data line once read. IBKR
  caps concurrent lines per account, and nothing ever cancelled them; ~70
  futures plus forex held open would reach the cap.
- `get_tradeable_assets(FUTURES)` returns each root's name and IBKR exchange,
  and its docstring no longer calls the list complete.

### Changed — `aitrader/mcp/broker_server.py` 0.16.0
Futures survey rows: `name`, `multiplier`, `tick`, `notional`. `est_margin`
dropped. The column description no longer tells the agent to "size futures by
NOTIONAL, never contract count" — that was a sizing rule in a tool docstring,
and it is what made one MNQ read as "125% of equity" to the agent. How to size
is the agent's call; `position_size` does the dollars-at-the-stop arithmetic.

### Added
- `tests/futures_contract_probe.py`: read-only `reqContractDetails` probe. With
  roots it prints what IBKR calls each one; `--check` verifies every
  `futures.py` row against the gateway (70/70 PASS on 2026-09-22);
  `--collisions` lists the roots that are also stock tickers.
- `tests/futures_live_smoke.py` (live, read-only, own client-id block 170+):
  SIL/SI/6E/BRR/VX resolve to the right IBKR product and quote; SI and SIL
  are distinct (×5000 vs ×1000); bare ES/CL/MCD are refused naming both, and
  as explicit stocks return Eversource/Colgate/McDonald's; bare MCL/MES still
  resolve as futures; ZR (rough rice, not in the table) is discovered from
  IBKR with CBOT/×2000/0.005. ALL PASS on 2026-09-22.
- `tests/futures_root_mapping.py` (offline): trading-class mapping both ways,
  Silver vs Micro Silver kept apart, corrected ticks, the stock/future
  collision, and the outside-RTH flag following the contract.

### Paper account caveats
The table makes every root visible and orderable; whether IBKR accepts an
order is still the account's permissions and data. The agent has traded CME,
NYMEX and COMEX; nothing has been placed on CBOT (rates, grains, Dow), NYBOT
(softs) or CFE (VIX) yet. A missing permission comes back as a rejection with
IBKR's reason attached, not silently.

## [1.75.1] — 2026-09-22 — futures stops fire; the constitution stops saying they don't

### Why

The owner asked why itrader only ever trades MCL among 18 futures, then saw a
live MCL buy-stop resting `presubmitted` on the positions screen and asked
where "no broker stop" came from.

It came from `prompts/constitution.md`'s PROTECT step: *"a futures stop
resting `presubmitted` still does NOT fire — that class is self-managed"* and
*"futures stops on this node rest `presubmitted` and DO NOT FIRE"*. When I
wrote it (1.36.2) it was TRUE: no order path I had written set `outsideRth`,
so IBKR evaluated a futures stop's trigger only in regular hours, and a stop
on a 23-hour contract was inert for most of its life. I fixed the defect in
1.53.0 and did not take the workaround back out, so the constitution went on
describing a bug that no longer existed.

The fix was confirmed live, and the agent recorded it only in its run-dir
memory, which I never read back: MCL order 489 fired in regular hours on
2026-07-15, and MCL order 917 — a stop with `outside_rth=True`, placed at
22:43 ET on 2026-09-11 with price already through it — filled within 90
seconds in the overnight session. So the constitution kept overruling the
agent's own evidence.

The cost was not a missed stop; the agent placed stops anyway. It was the
shape of the book: believing it had to be the stop on every futures position
by hand, the agent held one futures leg at a time and picked the smallest, and
of 18 contracts MCL took 14 of the 19 futures episodes (the other five one-off
tests), while ES, NQ, GC, CL and nine others never saw an order.

### Changed — `prompts/constitution.md` (backup
`prompts/constitution.md.backup-20260922-prefuturesstops`)
- PROTECT, working broker stop: `presubmitted` counts as armed for IBKR stock
  **and futures** stops. A futures stop covers the overnight session only when
  the order reads `outside_rth: true`, so the agent reads that field back.
- PROTECT, self-managed exit: futures removed from the unreliable-stop list.
  Crypto stop-limits stay, and so does the self-managed exit mechanism itself.
- Net size 39,995 → 39,925 characters, under the 40,000 ceiling.

### Changed — docs and docstring
- `docs/broker-ibkr.md`: the `outsideRth` section's "UNVERIFIED — keep the
  constitution's self-managed rule" becomes the verified result with both
  order ids.
- `aitrader/brokers/ibkr.py` `place_stop_order` docstring: same correction.
  No behavior change.

### Changed — itrader run-dir memory (`~itrader/.local/share/aitrader/run/.ccmemory`)
Nine agent notes still stated the claim as a live constraint or called the
overnight question open. Each was corrected in place: `micro-futures-exist-at-one-tenth-margin`,
`snapshot-columns-empty-out-between-sessions-per-asset-class`,
`supply-shock-check-the-complex-not-the-headline`,
`weekend-gap-is-not-worse-than-a-weeknight-gap`,
`compiled-futures-execution-and-data-on-ibkr-paper` (§3 and the MGC bullet in
§4), `futures-stops-need-outside-rth-true-to-trigger`,
`futures-standalone-stops-rejected-use-bracket`,
`stock-stops-trail-fine-futures-stops-dont`, and
`mgc-accepts-no-place-orders-only-close-position`. The MGC note's "no stop is
possible" was the 1.68.2 driver defect (no exchange on a held contract's
orders), not a property of gold futures. It now says so and asks for a
one-contract re-check.

### Deployed
Constitution redeployed to itrader and the service restarted, 2026-09-22.

## [1.75.0] — 2026-09-21 — risk arithmetic is infrastructure; and the exits were the cheap half of the problem

### Why

1.74.0 measured that the entries pick nothing: against resampled null
portfolios the agent's own entry dates land at the **8th percentile** at +1d.
Five months and 179 releases had all been spent on selection.

The owner's conclusion, and it is the right one: **stop looking for edge.**
`expectancy = win% × avgWin − loss% × avgLoss` has exactly two levers. Raising
the win rate is prediction, and it has been measured absent. Raising the payoff
ratio is arithmetic, and it needs no forecast at all. The account runs a
**1.64 : 1** payoff at a **25.9%** win rate against a **37.9%** breakeven.

Owner directive, verbatim: *"if you have to ignore the rules or break the rules
in order to make money, then you do so."*

The thing being withheld here was never a strategy. `docs/trading-knowledge.md:354`
records that the founding lesson-mine dropped **195 of 643** candidates — *"RSI/
ADX/ATR multiples, R:R targets, score coefficients, symbol allowlists, fixed
stop %."* The screeners and the scoring deserved to go. The stop-distance and
position-sizing **arithmetic** went out with them, and nothing since has been
able to answer "how wide is this stop in the instrument's own range."

### Added — `tests/exit_probe.py`, and what it found

Replays the same 58 distinct entries (77 round trips collapse to 58 decisions —
FIFO splits one entry across every closing leg) against real daily OHLC, under
a static k×ATR(14) stop with **no discretionary exit**, a trailing version, and
an uncapped version. Entry priced at the entry bar's close in every arm
including the null, so the comparison is exact. Intrabar pessimism: a bar whose
range contains both the stop and the exit is a stop-out. All returns net IBKR
stock friction.

| | n | win | expectancy | payoff | null pctile |
|---|---|---|---|---|---|
| **actual, as traded** | 58 | 25.9% | **-0.42%** | 1.64 | — |
| static 1.5 ATR, +10d | 41 | 51.2% | **+1.69%** | 1.78 | 56 |
| static 3.0 ATR, +20d | 37 | 56.8% | **+3.18%** | 1.54 | 22 |
| **trailing 1.0 ATR, +10d** | 41 | 29.3% | **-1.01%** | 0.84 | 4 |

**Three findings, and the second and third were not what was expected.**

**1. The discretionary exits cost about two points per entry.** Every static-stop
arm beats what was actually traded, at every k and every horizon. Holding to a
wide stop and a time limit, deciding nothing in between, would have turned
-0.42% into roughly +1.7%.

**2. That is not edge, and the probe says so.** The identical rule applied to
**random entry dates in the same names** scores at the 22nd–56th percentile.
Nothing clears 71. The improvement recovers what the exits were destroying; it
does not add anything. This is the falsifier the hypothesis was written with,
and it fired. Anyone reading only the first finding would conclude this release
found an edge. It did not.

**3. A TRAILING stop was WORSE than a static one at every k below 2.0.**
`k=1.0` trailing is the single worst arm in the run (-1.01% at +10d, -1.40%
uncapped) — worse than doing nothing. A trail ratchets up into a rally and is
then taken out by the ordinary pullback, which is the same noise-harvesting the
tight static stops were already doing, just later. The capability ships below
because it is a tool the agent had no way to express; nothing in the prompt or
the cards encourages its use, deliberately.

### The sample was thin, and it should never have been the sample

**n=41 at the +10 session horizon. 58 entries, ~35 symbols, ten weeks, one
regime.** All of the above was derived from aitrader's own ledger without
opening the evidence this project already owns. The owner caught it the same
day. Both sources were then surveyed, and the result is worth stating precisely
because it is not a simple retraction.

**`/src/research` had already answered almost all of it, at 70–150×.** Every
finding above survives contact with it — and none of it needed re-deriving:

| | corpus | n | aitrader's independent result |
|---|---|---|---|
| tight stops are ruinous | `exits/out/stocks_ranked.csv`: `atr_1.0` **−0.309%/trade, 29.5% win**; `atr_0.5`+`atr_1.0` compounds to **−1.0, total ruin** | **8,687/row** | stops inside the noise clip both tails |
| trailing tightens into ruin | `movers_tp/policy_comparison.csv`, paired on identical entries: trail 5% +0.113 → 4% +0.075 → 3% +0.045 → **2% −0.031** (−9.75pp win rate) vs EOD-only +0.107 | **400** | trailing loses to static below 2×ATR; `k=1.0` worst |
| payoff geometry | `opening_bell`, verbatim: *"Production sets target_range_mult = stop_range_mult = 0.5 — a 1:1 payoff, which needs a >50% win rate… arithmetically doomed by its bracket shape regardless of whether the entry signal has any predictive value"* | 253 sessions, 21.3M bars | the expectancy argument this release is built on |
| exits cannot create edge | *"exit rules only redistribute outcomes, they cannot create edge"*; at **25 bp every R:R cell goes negative**, OOS gate `beats_null=False` on every row | — | the placebo: every arm at the 22nd–56th percentile of random |

So the conclusions hold and were arrived at independently. The **method** was
wrong: a day spent re-deriving on 1% of the available data, with confidence that
was unearned at the time even though it turned out to be placed correctly.

**Root cause, now fixed as a memory:** `/src/research/research.md` reads as the
master index and has been **stale since 2026-04-30** — it omits 17 later
directories including `exits/`, `movers_tp/`, `walkforward/`, `edge_test/`,
`bandwagon/` and `stop_sweep/`, i.e. every one that matters here, and points at
`/home/trader/research/` rather than `/src/research`. Anyone reading it
concludes the exit work does not exist. See
`.ccmemory/research-corpus-index-and-what-it-already-answers`.

**The prior system's `trading.db` is NOT the multi-year trove it sounded like:**
403 round trips (≈330–370 after removing SPY `cash_parking` sweeps),
**2026-07-10 → 09-18 — the same ten weeks**, 100% US stocks, long-only, paper,
~95% day trades. And **249 of its 260 labelled exits (95.8%) are
`strategy:flatten_eod`**, with exactly **one** `stop_loss` exit: its stop prices
are recorded intentions, not realized exits, so it cannot answer "did the stop
work" at all.

### The cross-system finding that only appeared by looking at all three

`trading.db` does hold something aitrader lacks — a stop price on every
executed entry (`reviews.stop_loss`, 794/794 populated). Measured:

    /src/research says          3.0 x ATR   (be_arm production setting)
    trader actually ran        ~1.4 x ATR   (a fixed ~5% stop; n=232,
                                             86% of stops inside 2 ATR)
    aitrader actually ran      ~0.6-0.9 ATR (n=4-19, and only 5 of 58
                                             entries had a stop at all)

**Each system ran stops at roughly half the width of the evidence it already
owned, and this one ran half again as tight as its predecessor.** Nobody
overrode the research — it was never opened. Recorded in
`.ccmemory/both-systems-ran-stops-tighter-than-their-own-research`, with the
caveat that the 232-row figure uses a mean-range proxy with no gap term, so the
true multiples are *smaller* than 1.41, not larger.

### What in this release the corpus does NOT already cover

**Position sizing.** `research.md` §2 lists *"Heat-budget / sizing
interactions"* as not covered; `movers_tp/replay.py` hardcodes
`POSITION_PCT = 0.10` and `opening_bell` takes `risk_per_trade_pct` as a fixed
input. No sizing study exists anywhere in the corpus. `risk.py` /
`position_size` is therefore the one part of 1.75.0 that is not re-derivation —
it is in the single area 12 years of research never measured. There is also **no
MFE/MAE excursion study** (MAE appears only as a labeling threshold), though
`exits/out/stocks_trace.parquet` holds the raw material for one.

### A finding this release made and then withdrew, the same day

While reconstructing each entry's stop distance from `cycles.db` (neither
`transactions` nor `orders_of_record` stores a stop price), a symbol+time join
reported **5 of 58 entries had a stop placed while the position was open** — and
it was written up here as the largest number in the release. Then the free
parameter got swept:

    stop placed in [entry - 0h,  exit]:   5 of 58
    stop placed in [entry - 4h,  exit]:   7 of 58
    stop placed in [entry - 24h, exit]:  58 of 58

**A result that runs from 9% to 100% on the window slack is a property of the
join, not of the book.** Median hold is 4.2 hours, so 24h swallows the whole
position lifetime and its neighbours, while 0h demands the stop land after a
FIFO-weighted mean entry time that is not an order timestamp at all. Withdrawn.
The supporting counts make "unprotected" unlikely regardless: **121 stop
placements over the period, 55 of them on the 43 traded stock/ETF names**,
against 58 entries.

What is actually established is narrower and stands: **14 of 55 losing trips
exited on an `sl_`-shaped `order_ref`**; **25 stop fills in 244 fills**; **106
distinct stop-placing `client_tag`s placed, of which 72 never filled** — stops
were placed routinely and mostly rested or were cancelled. And the two stores do
agree: **168 of 182** distinct `order_ref`s in `transactions` appear as a
`client_tag` in `cycle_events`.

The lesson, recorded in
`.ccmemory/most-entries-had-no-stop-placed-near-them`: **sweep the free
parameter of a join before reporting what it found.** The correct key existed
and was not used — `client_tag` ↔ `order_ref`, which matches at 92%.

### Added — risk arithmetic as infrastructure (`aitrader/risk.py`)

Pure arithmetic over inputs the caller supplies: `stop_distance`, `in_atr`,
`risk_amount`, `qty_for_risk`, `r_multiple`, `payoff_ratio`, `describe`. No
default stop multiple, no default risk fraction, no threshold, nothing that
ranks, filters, refuses, resizes or reprices.

A bad input is an explicit error, never a substituted default — the
`cannot_evaluate` discipline from `aitrader/thesis.py`, for the same reason: a
defaulted input manufactures a risk figure out of a typo, and a fabricated risk
figure is worse than none. A stop on the wrong side of the entry raises rather
than returning a negative distance that would flow into a negative size.

The futures multiplier is carried explicitly. `normalize_position` divides a
futures average cost by the multiplier while leaving `cost_basis` in contract
terms, so deriving risk from those two fields together is wrong by exactly that
factor — 2 MGC at a $4 stop is **$80** at risk, not $8.

This promotes into the repo what the agent had already written for itself:
`~/.local/share/aitrader/run/scripts/atr_stop_sizer.py`, in a sandbox scratch
directory, unversioned and gone at every relay. It reasoned its way to this and
had nowhere to put it.

### Added — the numbers arrive BEFORE the decision

`.ccmemory/obligations-must-fire-before-the-decision-they-inform` records the
same defect shipped twice in one release: a fact wired to arrive after the
decision it was meant to inform. So:

- **`get_bars` now returns a `noise` block per symbol** — ATR, and the MEDIAN
  and 90th-percentile true range, each also as % of price — computed from the
  bars it was already returning, on the timeframe asked for. No extra broker
  call. Bars are pulled before every entry and for every REVIEW row, so the
  stop's denominator is on the table while the stop price is still being chosen.
  The median is there because a stop is not placed against an average.
- **`measure(op="noise")`** exposes the same profile directly.
- **`position_size(symbol, entry, stop, risk_dollars, …)`** — a new tool, not a
  field on an order result, precisely so it fires while the decision is open.
  Returns qty (unrounded — rounding is venue-specific), stop distance in
  $/%/ATR, notional, and risk as % of equity. It supplies no default
  `risk_dollars`, has no ceiling, and cannot refuse.
- **`place_*` results carry a `risk` receipt** — distance, dollars at risk,
  risk as a fraction of equity, R to the objective. Explicitly a receipt: it
  records, it cannot inform the order it rides on.

### Added — `place_trailing_stop_order`

There was no trailing stop anywhere in the codebase: no `TRAIL`, no
`trailingPercent`, no OCA group; `api.py` set the dashboard's `"trail"` to null
with the comment *"trail has no broker source here."* The only way a winner had
ever been let run was the agent hand-re-pricing a resting stop at a 1–2 hour
cadence, which between cycles does not move at all.

IBKR (`Order(orderType="TRAIL")`, amount or percent, optional `trailStopPrice`
seed) and Alpaca (`TrailingStopOrderRequest`). `tif` defaults to `gtc` here
alone — a `day` trailing stop expires at the close and leaves the position
naked. The ABC carries a concrete default that raises and names `modify_order`
as the alternative, so a driver without the order type refuses out loud instead
of leaving a caller believing it has a trailing stop.

**The reporting was the dangerous half.** On a TRAIL, IBKR's `auxPrice` holds
the trail AMOUNT, not a price level; the live trigger is `trailStopPrice`. Every
other order type in this driver reports `auxPrice` as `stop_price`, so a TRAIL
read the same way would have shown a *"$4.20 stop"* on a $180 stock — and step
5 PROTECT compares exactly that field against the current price to decide
whether a position is protected. `normalize_order` now substitutes
`trailStopPrice` and surfaces the distance separately as `trail_amount` /
`trail_percent`. `blank_if_unset` added because ib_async leaves an unsupplied
double at UNSET_DOUBLE (~1.8e308), not None or 0, so an amount-based trail's
unset percent would otherwise print as `1.7976931348623157e+308`.

Crypto is refused by name on both venues rather than silently routed to a
static stop. IBKR refuses an inverted forex pair: `forex_convert_for_order`
inverts a price, and a trail *distance* is not a price — converting it would
place a correctly-shaped order of the wrong size.

### Fixed — two latent protection defects in the bracket path

Both found while mapping the order path, both silently weakening the leg whose
only job is protection:

- **No tick rounding.** `place_limit/stop/stop_limit_order` all call
  `round_to_tick(price, symbol)` for futures; `place_bracket_order` did a bare
  `round(x, 2)` on all three legs, so a futures bracket could carry an off-tick
  stop.
- **No `outside_rth` handling at all** — all three legs shipped with IBKR's
  default `False`. On a futures bracket that leaves the stop leg's TRIGGER
  unevaluated outside regular hours: inert for most of a 23-hour contract's
  life, while `get_orders` reports it as a working resting stop and PROTECT
  counts it as protection. Same AUTO resolution every other order path uses,
  now plumbed through the MCP tool as well.
- `close_position` had the same omission: an overnight futures flatten through
  it was not RTH-eligible. Fixed.

### Changed — `prompts/constitution.md` (39,991 → 39,941 chars)

Backup: `constitution.md.backup-20260921-prerisk`.

**Step 4(c)'s TAKEN action cell now carries THREE things, not two.** The third
is the one that changes behaviour rather than merely recording it:

> `(3) RISK: the qty position_size(symbol, entry, stop, risk_dollars) returned,
> with the stop's ATR distance it reports. You choose the stop and the dollars
> at risk; the width then sets the size, never the reverse. No figure is
> required or forbidden — card-stops is what the house has measured.`

**This is the risk management, and it is a reversal of the causal arrow.**
Before: the agent picked a size from conviction and a stop from structure,
independently, and the loss if the stop hit was whatever it happened to be — the
account ran stops at ~0.6–0.9 ATR because a wider one would have meant a loss it
had not sized for. Now the stop comes first and the size falls out of it, which
is what makes a stop outside the instrument's own noise *affordable*. **A wider
stop becomes a smaller position, not a bigger loss.** That trade-off is the
whole release.

It mandates the CALL and the arithmetic and fixes **no** width and **no** risk
fraction — exactly why it is legal under §2's calculator test. Both halves are
asserted separately in `tests/constitution_contract.py` so neither can drift
into the other.

### Added — `prompts/ccmemory-seed/card-stops.md`

The agent has been choosing stop distances with no access to anything this house
has measured, re-deriving them from its own ten weeks — exactly as this session
did before being caught. The card carries the corpus's evidence with **every
sample size attached**: the 8,687-entry stop-width ranking, the 400-trade paired
TP-vs-trail table, the 124-day tight-stop result, the "doomed by its bracket
shape" payoff argument, and this account's own paired bootstrap. Cards cost
**zero** constitution characters.

Evidence, not a rule: it opens *"It sets no width and forbids none"* and closes
on the limit — *"exit rules only redistribute outcomes, they cannot create
edge"* — with the placebo percentiles beside it. The contract test asserts the
sample sizes are present and that no imperative ("you must", "always use") has
crept in, the same boundary `card-patterns` is held to.

Paid for by two cuts, both **migration rather than judgment** — the removal
criterion from `.ccmemory/constitution-level-set-gpt-fable-review`:

- 4(f)'s tail — *"buying back above your own exit is sometimes exactly right;
  this only makes sure you know that you are"* — appears **verbatim in the
  `get_bars` docstring**, which the agent reads on every bars call, every cycle.
  The fact moved into the tool result; the prose follows it out. `It gates
  nothing.` is kept.
- Session-start C's closing pointer — *"What is tradeable this minute stays step
  2's `get_available_types`"* — is a forward reference to a step that states the
  same distinction in full twelve lines later.

### The edit review, in writing

The standing protocol's higher-order-model review **was removed by the owner on
2026-09-21** (*"That was created back when you were Opus 4.8"*), after it blocked
this edit for a day over a Fable credit limit. A process gate a billing limit can
trip is not a quality control. The dated backup stays mandatory, and the review
question is now answered here, per changed sentence:

> *Does this read as neutral fact/mechanics, or does the phrasing function as a
> behavioural nudge in either direction?*

- **"THREE things"** — a count. No.
- **"that stop's distance from your entry in ATR, off the `noise` block returned
  with those same bars"** — names where the number comes from, as 4(c) already
  does for the structure price. It reports a ratio and sets no floor. The live
  risk is **anchoring**: naming ATR at all could imply ATR is the right
  denominator. It is *a* denominator, it is the one the tool returns, and 4(c)
  already names `measure`/`op=pivots` the same way without implying pivots are
  the only structure.
- **"and its R to your `WORTH:` objective"** — arithmetic between two prices the
  agent chose. It does not say which R is good. The measured evidence would
  support saying "below 2R is usually not worth taking"; that sentence is
  deliberately **not** here, because it is a conclusion and this clause is a
  confrontation.
- **"Writing them fixes no width."** — the anti-nudge guard, and it is load-bearing
  rather than decorative. Without it a mandated ATR figure reads as pressure
  toward whatever width looks respectable. It restates line 56's *"There is NO
  repo target, NO multiple, NO %-of-move rule"* locally because a weak model does
  not join two rules separated by a paragraph.

Keep/cut test: the clause **mandates a confrontation and supplies no
resolution** — `0.4 ATR / 0.8R` is a complete and legal cell. `tests/constitution_contract.py`
passes: 39,968 chars, all 23 NOT-DONE fuses, all 8 forced-table rows, all 8 loop
steps, every named tool real, no malformed example.

**Deliberately NOT in this edit**, and the omission is the point: nothing names
`place_trailing_stop_order`, and nothing tells the agent to widen a stop. The
measurement says trailing underperformed and says nothing about what width is
right for a future trade. One change at a time.

### Changed — CLAUDE.md §2 and §8, BRIEF.md, docs/trading-knowledge.md

None of the above is legal under §2 as it stood, which lists *"position-sizing
formulas"* as cognition. Ratified rather than left as drift — the record shows
drift gets deleted, which is how the 195 went.

The line, now written down: **a number computed entirely from inputs the agent
itself supplied, plus a published market fact, which ranks nothing, filters
nothing, selects nothing, and cannot refuse, resize or reprice an order, is a
calculator** — the same class as a quote, or as the %-move ranking §2 already
admits as data. `atr()` has always shipped, with a docstring saying it *"says
nothing about whether the value is large or small"*; `(entry − stop) × qty` is
the same kind of object. `compute_order_prices` stays banned, because it chose
the levels itself. Still forbidden and stated as such: a default stop multiple,
a default risk fraction, any threshold in code, any path that refuses or
resizes an order.

### Changed, same day — the first live trade showed visibility is not enough

Deployed at 09:17 ET. The first new entry on the new system (META, 09:38 ET)
did the sizing half exactly right: it called `position_size(entry=691,
stop=679, risk_dollars=420)` **before** placing, and bought exactly the **35**
shares that $420 ÷ $12 returns. Risk 0.92% of equity, target 3.67R.

The width half did not happen. The same call returned `stop_distance_atr:
0.565` with a `noise` block reporting META's **median single-session range at
$17** — and the agent placed a **$12** stop anyway, narrower than an ordinary
day, without ever opening `card-stops`. A number sitting in a dict was read and
ignored, which is this project's own doctrine playing out on the first trade.

Two changes, both on the pattern that has actually bound before:

- **`position_size` now says it in words.** When the stop distance is under the
  name's median true range it returns `inside_median_range: true` and a `note`
  stating both numbers, the 8,687-entry evidence, and the trade-off: *"A wider
  stop at the same risk_dollars is a smaller qty, not a larger loss. Your
  call."* It compares two numbers the call already computes; it refuses and
  resizes nothing, so it still passes §2's calculator test.
- **4(c)'s RISK cell requires a named reason** when that flag fires: *"A stop it
  reports `inside_median_range: true` may still be taken, but ONLY with a reason
  naming why ordinary noise won't reach it."* The same shape as 4(a)'s green-row
  HOLD rule, which binds: it mandates the confrontation, never the width.

Constitution 39,941 → **39,995** chars (backup
`constitution.md.backup-20260921-prenoise`), paid for by compressing 4(f)'s
restatement of what `own_record` contains — the `get_bars` docstring already
lists it. `tests/position_size_noise.py` reproduces the live META case
exactly — $12 stop, $17 median — and asserts the flag, both numbers, the
evidence, that the qty is still returned and still exactly 35.

### Fixed the same day — the noise check could be passed by choosing a short timeframe

The second live entry on the new system exposed a loophole in the check shipped
above. After IBIT hit its take-profit (+$1,339) the agent placed a re-entry —
600 @ 48.40, stop 47.90, target 50.30 — and sized it with
`position_size(..., timeframe="15Min")`. Against 15-minute noise the $0.50 stop
read **2.05 ATR, `inside_median_range: False`**. Against IBIT's **daily** range
it is **0.34 ATR, inside an ordinary $1.00 day** — for a target 3.9% away on a
name whose median day is ~2%, i.e. a trade that must be carried overnight, on a
bracket whose stop leg is GTC. `position_size` measured on whatever timeframe it
was handed, so a multi-day trade passed by asking about intraday noise.

The flag is now **always judged on daily bars**, whatever `timeframe` asks for,
and says so. That is a fact about exposure, not a rule about width: a stop that
outlives the session is reached by the day's range, not by one 15-minute bar's.
The requested timeframe's reading is still reported (`noise`,
`stop_distance_atr`) beside the daily one (`daily_median_range`,
`stop_distance_daily_atr`). The constitution needed no change — 4(c) keys on
`inside_median_range`, which now means the right thing.
`tests/position_size_noise.py` reproduces the live IBIT call exactly and asserts
the 15-minute reading is kept, the daily flag fires, and a stop wider than a day
is not flagged whatever timeframe was requested.

The first live **futures** call (MCL short) confirmed the multiplier path —
**2 contracts**, not 200, for $130 at a $0.65 stop — and the daily flag fired at
**0.17 of a daily ATR**. The agent then did the trade-off unprompted: moved the
stop to 94.80 on daily structure (outside MCL's $2.96 median day), cut the size
to **1 contract**, took **$300** of risk for 2.3:1, and on the fill filed a
self-managed exit because a futures stop can rest inert on this node. It also
exposed that IBKR returned no 15Min futures bars and the requested-timeframe
reading simply vanished; it now comes back as a named `noise.error`, with the
daily comparison standing on its own.

### Fixed, found while monitoring the deploy — every IBKR fill time was +5 hours

MU's take-profit filled at the 09:30 ET open and was stored as
**`2026-09-21 18:30:15+00:00`** — five hours in the future at the moment it was
read. Systematic, not a one-off: stored stock fill times pile up at 18:00–00:00
UTC and are nearly empty 13:00–17:00, which is US regular hours shifted +5.

**Proven mechanism**, read from ib_async's own decoder:

```python
time = parseIBDatetime(timeStr)          # gateway sends a NAIVE wall time
if not time.tzinfo:
    tz = self.wrapper.ib.TimezoneTWS     # which zone IS the gateway in?
    if tz: time = time.replace(tzinfo=ZoneInfo(str(tz)))
ex.time = time.astimezone(self.wrapper.defaultTimezone)
```

The gateway reports execution times as naive wall-clock in *its own* zone,
which `~/Jts/jts.ini` sets to **`Africa/Abidjan`** (UTC+0). ib_async learns that
only through `IB.TimezoneTWS`, whose default is `''` — documented *"assume local
system timezone"* — and aitrader never sets it. So the time stays naive, and
`astimezone()` reads a naive value as HOST-local, **America/Chicago**: 13:30 UTC
becomes 13:30 CDT becomes 18:30 UTC. **+6h in winter.**

What it touched: every fill timestamp the agent reads about itself
(`own_record`, `transactions_read`), and any join between fill times and a
correctly-timed store — part of why the time-window join withdrawn above was
degenerate. Unaffected: execution, stops, risk management, and hold DURATIONS
(both ends shift alike). ET-date bucketing survived for regular-hours fills but
**not** for extended-hours ones: a fill after 19:00 ET, shifted +5h, crossed
midnight ET and was filed under the next trading day.

**The fix is two changes, and doing only one makes it worse.** Correcting the
parse fixes new fills; the 245 stored rows would stay shifted, and any position
opened before the fix and closed after it would compute a hold five hours off.
Both shipped together:

1. **The parse.** `ibkr_connection.gateway_timezone()` reads `TimeZone=` from
   the gateway's own `jts.ini` — one source for the value, never copied into
   settings; only its path is configurable (`ibkr_jts_ini`, defaulting to where
   `gateway/install.sh` installs it). `new_ib()` is now the only place an `IB()`
   is built and sets `TimezoneTWS` from it; the three sites that constructed
   `IB()` directly all route through it, so a fourth cannot forget. A missing
   file or key logs an error naming the consequence and does not guess a zone.
2. **The stored rows.** `scripts/fix_ibkr_fill_timezone.py` inverts the shift
   exactly — `stored → host-local wall time → read as the gateway's zone → UTC`
   — which goes through the zones rather than a constant, so it is correct
   across DST (verified: a January value loses 6h, a July value 5h). It repairs
   every copy of a shifted fill time, and nothing from a correct clock:
   `transactions.transaction_time` (245), `episodes.opened_at`/`closed_at`,
   `decisions.opened_at`, `decision_evidence.observed_at` where
   `source='fill'`, and `decisions.resolved_at` **only** where it equals its
   episode's `closed_at` — that column is mixed-source, the rest being `now`.

**A claim written earlier in this entry was wrong and is corrected here.** It
said `transactions.synced_at` made the boundary between shifted and corrected
rows recoverable. It does not: the upsert's `DO UPDATE` bumps `synced_at` on
every re-sync, so it records when a row was last seen, not when it was first
written. The boundary was made clean in TIME instead — the agent's broker MCP
is the only writer of fills and `aitrader-memory.timer` rebuilds episodes from
them, so both were stopped, the migration ran, and the agent restarted on the
fixed code. That upsert also never rewrites `transaction_time`, which is why a
re-sync neither repairs an old row nor re-breaks a migrated one.

**Applied live 09:49:46 ET**: 538 memory.db values and 245 journal.db values,
exactly 5.0h removed from each. Both databases backed up first through SQLite's
online-backup API (a live WAL file cannot be copied as a plain file) to
`~/.local/state/aitrader/backups/`. Each carries a `migrations` row, and a second
run is refused per database — a repeat would shift everything another five
hours.

Verified, not asserted:
- MU's fill reads **`2026-09-21 13:30:15+00:00` — 09:30:15 ET, the open, to the
  second.** No stored fill time lies in the future.
- **Durations did not move.** `edge_probe` on the pre- and post-migration copies
  is identical (n=78, median hold 4.24h, realized −$1,967.13), and limited to the
  published window both reproduce the 1.74.0 baseline exactly — n=77, 28.6%
  win, −0.44%, 4.21h. The only change is `held +5d` +0.55% → +0.54%: one
  extended-hours entry moved back onto its correct ET date.
- `tests/ibkr_fill_timezone.py` reproduces ib_async's decoder path on the real
  wire string with and without the zone, checks `gateway_timezone()` never
  guesses, that no bare `IB()` remains, and the inverse in summer and winter.

### Fixed, found while monitoring — `intentions_due` had overflowed every cycle for days

Caught by watching the live agent after the timezone deploy: the step-1 call
`intentions_due()` returned **363,018 characters** and was diverted by the
harness to a file (*"exceeds maximum allowed tokens"*). Checking backwards,
it has overflowed on **every call in every session back to at least 18 Sep** —
so the loop's forward layer, filed with `intend()` every cycle, has been handing
the agent an overflow notice where its intentions should have been.

Not caused by anything in this release; exposed by it. The payload was
entirely the `waiting` list: **132 intentions, none due, none ever fired**,
oldest from 27 Jul, median text **2,345 chars**. `price_through` (91) and
`session_open` (41) triggers are evaluated by nothing on the journal server —
it has no quote feed — so they can never fire, never reach `max_fires`, and
with `expires_at` unset never expire. They accumulate, and the call returned
all of them in full.

**Fixed at the payload, on the pattern this file already uses for
`journal_read`** (`cap_entries` exists because twenty journal bodies once came
to 97,861 characters and the call was refused outright):

- `due` still comes back **whole** — it is what the call exists to deliver.
- `waiting` becomes an index: newest first, each text cut to its opening (180
  chars), capped at 40, with its level and trigger kind kept so it can still be
  compared against price.
- The cut is **never silent**: `waiting_total`, `waiting_omitted` and
  `waiting_oldest` are always reported when anything is left out, and the note
  points at `recall(symbol)`, which already returns any intention in full.

`tests/intentions_due_bounded.py` runs the REAL tool against an online-backup
copy of the live `memory.db`: **348,751 chars returned whole → 15,384 now**, all
132 accounted for, 92 omitted and named. A synthetic handful of rows would have
passed while the real payload overflowed, so the test refuses to run without
the real database.

**Still open, and it is the cause rather than the symptom:** `price_through` and
`session_open` intentions are never evaluated, so they will keep accumulating —
the index now bounds what the agent reads, not what the store holds.
`session_open` is a pure clock fact the scheduler MCP could resolve;
`price_through` needs a quote and belongs beside `thesis_check` on the broker
server, which already evaluates price levels against a live feed.

### Fixed — there is now ONE version

Found while deploying this release: the dashboard's `/status` reported
**`1.70.1`** on a process running 1.75.0 code. The package carried its version
in two literals — `pyproject.toml` (what pip installs, what
`importlib.metadata` reports) and `aitrader/__init__.py`'s `__version__` (what
`/status` returns) — and the release process bumped only the first. They had
drifted five releases apart, so every deploy since 1.71.0 announced a version
that was not the one running.

`aitrader/__init__.py` is now the only place the version exists.
`pyproject.toml` declares `dynamic = ["version"]` and reads it with
`[tool.setuptools.dynamic] version = { attr = "aitrader.__version__" }`, which
setuptools resolves by parsing the file rather than importing the package — so
`__version__` must stay a plain string literal, and a comment beside it says so.
Verified by building: the wheel comes out as `aitrader-1.75.0` with
`Version: 1.75.0` derived from `__init__.py`.

`tests/version_consistency.py` fails if a second literal ever comes back, not
merely if two literals disagree today — agreement between two copies is exactly
the state that decays. Negative control run: re-adding `version = "9.9.9"` to
`pyproject.toml` is caught by name.

### Tests

`tests/risk_arith.py` (62 checks) — shorts signed correctly, futures
multipliers, wrong-side and zero-width stops raising, a target at the stop
returning -1R and a target at the entry returning 0R rather than dividing by
zero, `qty_for_risk` round-tripping against `risk_amount`, and
`payoff_ratio(152.11, -95.55)` reproducing the account's published 1.59 : 1 and
38.58% breakeven. Its `noise_profile` block asserts that a single wide bar in
forty does **not** move the 90th percentile while five in forty does — the
first draft of that test asserted the opposite and was wrong, not the code.

`tests/trailing_stop.py` (30 checks) — offline order construction and, mostly,
that a TRAIL reads back as its ratcheted trigger rather than its trail amount,
that an unset percent reads blank rather than 1.8e308, that a plain stop and a
limit order are untouched, and that a trailing stop still classifies as
protection and as a stop-out downstream.

Full suite re-run with no regressions: `shape_measures`, `report_fifo`,
`own_record`, `thesis_eval`, `thesis_settle`, `constitution_contract`,
`chart_render`, `universe_stats_store`.

### Still open

- **The inside-the-noise check covers entries, not trails.** It fires on
  `position_size`, so on new entries only. Trailing an existing stop goes
  through `modify_order`, which carries no such check — and tightening trails is
  exactly where the strongest evidence sits (`movers_tp`, n=400: every
  tightening costs return and win rate). Seen live the same day: IBIT's stop
  trailed 47.50 → 47.90 at **0.54 daily ATR**, measured by the agent against
  15-minute noise on a multi-day hold. Defensible in that instance — its own
  take-profit sat $0.15 above price, so the trail capped nothing — but the gap is
  real. The fix is the held-back 4(a) REVIEW change: a TRAIL verdict names the
  new stop's distance against the daily range of the timeframe the position is
  held on.
- **A DAY bracket parent that expires unfilled leaves its GTC children
  listed.** Seen at the 2026-09-21 close: the IBIT 48.40 and META 691 entries
  (tif `day`) expired unfilled, and their stop/take-profit legs (1050/1051,
  1043/1044) — forced to GTC by `place_bracket_order`, pre-existing behaviour —
  were still in the order list. The agent caught and cancelled all four. Not
  yet known whether IBKR would ever activate a child whose parent never filled,
  or whether they were inert but visible. Settle it on the paper gateway before
  relying on the venue to clean them up; until then it is the agent's
  housekeeping, which it did.
- **Why 72 of 106 placed stops never filled.** Cancelled, replaced by a trail,
  or superseded by a discretionary exit? That is answerable from `cycle_events`
  via `client_tag` and it bears directly on the 41 discretionary losses.
- **Re-run `tests/exit_probe.py` against `/data/trader/bars.duckdb`** (56 GB,
  ~12,500 symbols, daily 2014→2026) instead of a 35-symbol ten-week cache, and
  replace its unpaired placebo with `/src/research/movers_tp/significance.py`'s
  **paired bootstrap** — every policy on the same entries, 20,000 resamples,
  which is the test this comparison actually needs. Bound anything derived from
  that store by its two documented defects: a survivorship-biased stock universe
  (~491 names with 2015 history, only 5 ever delisted — vanilla 12-2 momentum
  posts a fake Sharpe 1.34) and `adjustment=all` price-level look-ahead that
  corrupts microcap price/liquidity filters.
- **Do not rebuild a walk-forward harness.** `/src/research/walkforward/walk.py`
  (21 non-overlapping 6-month windows, 2015→2025) and `/src/research/edge_test/`
  (pluggable `exits.py`, already containing `be_arm_trail(3.0, 2.0, 2.0)` and
  `fixed_hold(n)`, strict no-lookahead, T+1 open fills) both exist and have
  saved results.
- Whether the `RISK:` cell actually binds. Every forced artifact in this file
  has a compliance rate and several have measured near zero
  (`.ccmemory/substeps-do-not-bind-atrader-validator-escape`). This one is a
  sub-clause of an established cell, which is the weakest placement there is —
  check the next 20 TAKEN cells before believing it landed.
- **Nothing here creates edge**, and the probe is explicit about it. At a 26%
  hit rate the arithmetic can carry this toward flat; it cannot manufacture a
  return the entries do not contain.

## [1.74.0] — 2026-09-20 — the holding period was emitted, not chosen; and a probe that can tell edge from luck

### Why
Five months, 179 releases, and an equity curve that is a straight line down:
$50,840 on 2026-04-27 to $44,424 on 2026-09-20, **-12.6%**, while SPY rose
5.7%. Nobody could say whether any release had helped, because nothing
measured outcome.

Measured this session against the live ledger and real daily bars — 77 priced
stock/ETF round trips, 2026-07-06 to 09-18:

| | expectancy per round trip |
|---|---|
| actual behaviour (median hold **4.2h**) | **-0.44%** |
| the same entries held 3 sessions | +0.15% |
| the same entries held 5 sessions | +0.55% |
| **RANDOM entry dates, same names, same sides, same window, 5 sessions** | **+1.28%** (null median) |

Two findings, and the second is the uncomfortable one.

**The exits cost about two points per round trip.** Of 55 losing trips, **14
exited on a stop and 41 on the agent's own discretionary verdict** — the
discretionary ones for -$4,335 against the stops' -$2,192.

**The entries pick nothing.** Against 400 resampled null portfolios the agent's
own entry dates land at the **8th percentile** at +1d, 21st at +3d, 22nd at
+5d and 27th at +10d. Picking a date at random in the same names over the same
weeks does better. The survey, the ranking, the GATE table and the pattern
vocabulary are not, on this evidence, selecting anything.

Nothing in the constitution ever set a maximum holding period. The 4.2-hour
median was **emitted** by two rules that had nothing to do with each other:
4(c) required every new entry's structure price — and therefore its stop — to
be read off the name's **5/15-minute bars**, and 4(a) judged CONFIRMS/FALSIFIES
against whatever this cycle's bars looked like, at a 1-2h wake cadence. A
five-minute swing low sits inside ordinary noise on every name in this book, so
a multi-day thesis was being entered with an intraday invalidation under it and
re-tried six to fifteen times a day.

Owner directive: *"I don't care how long you hold anything. If you've got a
rule that ... is stopping you from noting a pattern, remove it."*

### Changed — `prompts/constitution.md` (39,981 -> 39,991 chars)
Backup: `constitution.md.backup-20260920-preholding`.

**4(c)** no longer names a timeframe. The entry's bars and its `op=pivots` read
come off *the timeframe the thesis is about* — daily for a multi-day shape,
5/15-minute for an intraday one — and the action cell now names which timeframe
it read. 4(b) already said "the timeframe you would trade"; 4(c) was the
inconsistent one.

**4(a)** scopes falsification: the level you NAMED at entry breaking, read on
the timeframe you said you were trading. Everything else in that bullet stands
verbatim.

**Not touched: step 7's wake cadence.** Waking often is free. What was
expensive was pinning the invalidation to a chart 100x faster than the thesis.

Three pure-restatement passages were condensed to pay for the additions: the
`## What you have` pointers to `transactions_read` / memory / broker / native
(all four rules stated earlier in the file — `:16`, `:48`, `:158`, `:159`,
Tool Call Mechanics), the `Placing an Order` preamble, and the parenthetical
about a resting stop reading `status: new`, which appears verbatim at `:103`.
All 23 `NOT DONE` fuses, all 7 forced tables and every tool signature survive.

### Review caught four defects in the first draft, all real
The draft went further and was wrong to. It deleted *"A momentum/strength
thesis ... printing lower lows is FALSIFIED — CONFIRM may not be written next
to it"* and replaced it with the opposite claim ("being red inside your own
stated range is what a thesis costs, not evidence against it"); it asserted
that an intact invalidation plus an unreached objective **is** CONFIRMS·HOLD,
which forces a verdict three lines under the rule that every verdict is legal
in every state; it shipped a backticked fill-in-the-blank,
`HOLD — invalidation intact at <price>`, which is exactly the artifact a weak
model templates off and which would have discharged the verdict-and-reason fuse
forever; and it dropped the "THIS cycle's bars" freshness requirement from both
4(a) and 4(c) — which matters *more* on daily bars, since a daily bar does not
visibly change between cycles.

Together those reopened the hole 1.42.0 was written to close: a dead-but-
unbroken thesis whose only exit is the broker stop. Every one of them is
reverted, and `tests/constitution_contract.py` now asserts each guard by name
so it cannot be deleted quietly a second time.

The correction that mattered most was to the reasoning, not the text: **the 41
discretionary exits were bad decisions, not too-frequent ones.** The cure is a
better-anchored verdict, not a cheaper one. Scoping falsification to the
declared level on the declared timeframe does that; making HOLD free does not.

### Added — `tests/edge_probe.py`
The instrument this project has never had. Against the real fill ledger and
real bars it reports: round trips with median hold and expectancy; the same
entries held 1/3/5/10 sessions; excess return vs SPY and QQQ; stop-versus-
discretionary exit attribution; and **the placebo** — N resampled portfolios of
random entry dates in the same names, same sides, same window, with the actual
result's percentile inside that null distribution.

The placebo is the part that matters. An entry rule that cannot beat a random
date in the same name over the same weeks has no edge however good the story
is, and index-adjustment alone will not show that: excess-vs-SPY stays positive
here while the placebo eats the entire effect, because the *names* drifted (PBF
+4.50%, MPC +4.38%, VLO +4.01% average 5-session forward return) and SPY did
+0.16%. A concentrated long book in a rising tape produces a number that looks
like skill under every test except this one.

Exit attribution reads the order tag's `sl_` shape, never `reason` — that field
holds either a factual label or the agent's free prose, and a substring test
for "stop" matches *"EXIT on falsified mechanism, NOT on the stop"*, reporting
200 of 244 fills as stop-outs where the structural tag finds 32.

Run it before and after any change claiming to improve selection or timing, and
believe the percentile rather than the narrative.

### Still open
- **The review protocol was not fully satisfied.** A constitution edit requires
  review by a model above the editor; no `ask_fable` / `ask_gpt` server was
  reachable from this session, so the review above is a peer review. Run the
  higher-order review before `make const` puts this in front of the agent.
- 4(a)'s green-position bullet still requires a named-fact argument to hold an
  extended winner. 21 of the 103 exits in this window were `trim_*`, and
  average realized win was $144 against a mean favourable excursion of +4.63%,
  so it is the next candidate — but it was left alone deliberately: one change
  at a time, or neither result means anything.
- The TAKEN cell's "TWO things" enumeration is not exhaustive — 4(c) also fuses
  the notional annotations separately at `:66`. Pre-existing, worth renumbering.
- Nothing here creates edge. It stops a measured loss. Whether any component of
  this system can beat the placebo is now, for the first time, a question that
  can be asked.

## [1.73.0] — 2026-09-20 — the only instrument that measured outcome was wrong six ways

### Why
`aitrader-report --period weekly` printed a realized P&L of **-$962,469.75** and
a profit factor of **0.00** for 09/07-09/13, a week in which the account moved
**-$630.10**. Those two numbers cannot both describe the same $45k account. The
report has been emailing that arithmetic since 1.33.0, and nothing ever checked
it: `compute_activity` is the most-reused calculation in the repo and had no
test at all.

It matters more than a cosmetic bug. This report is the only thing in the
system that computes a win rate, and the equity curve has fallen for five
months across 179 releases with no way to tell whether any of them helped.
August was reported as a **profitable** month — +$498.17 realized, 61.1% win
rate, profit factor 1.67. It was actually **-$184.51**, 47.8%, and 0.88.

Six defects stacked in one function — the last two surfaced only while
verifying the fix for the first four:

1. **Forex P&L was summed in the quote currency as if it were dollars.** The
   dominant cause. `(price - entry) * qty` on a JPY-quoted leg is yen; 100,000
   units of a one-yen move booked as "$100,000". There is no FX rate anywhere
   in this report and inventing one would be worse than omitting the leg.
2. **P&L was multiplied by the whole fill quantity instead of the quantity
   actually covered.** `covered` was computed two lines above and used only to
   guard the average entry. Any sell only partly covered by the FIFO queue —
   routine at a ledger-window boundary, and universal for shorts — inflated
   without bound.
3. **No futures multiplier.** 2 MGC at 2600 is $52,000 of gold; the code read
   $5,200. `aitrader/futures.py` has had `get_multiplier()` and a full spec
   table the whole time and the report never imported it. This one errs small,
   which is why it hid behind the other three.
4. **Shorts were structurally mishandled.** The queue held buys only, so a
   sell-to-open produced `entry=None` and was dropped from the closed-trade
   set entirely, while the later buy-to-cover was pushed on as a fresh long
   lot — meaning the next unrelated sell in that name matched against a cover
   price. Every short round trip was missing from the win rate, and the long
   round trips after one were wrong.
5. **The day window was compared as ISO STRINGS, and the formats differ.**
   `transactions.transaction_time` is stored space-separated
   (`2026-09-18 22:30:52+00:00`); `et_day_bounds` emits the `T` form. A space
   sorts before `T`, so every fill compared as earlier than its own day's
   04:00 boundary. The daily report for 2026-09-18 printed "No activity today"
   over four fills sitting in the ledger, and the periodic windows silently
   admitted only the rows whose date PARTS happened to differ. Found by
   running the fixed report against a day known to have fills — which is the
   only reason it was found at all.
6. **Notional had the same currency defect as P&L.** `qty * price` on a
   JPY-quoted leg is yen, and the daily "Deployed" line summed it as dollars:
   one 55,000-unit USD/JPY buy rendered as **$8,596,522.96** of capital
   deployed on a $44,000 account.

### Changed — `bin/aitrader-report` 1.1.1 → 1.2.0
`compute_activity` now walks both directions: a buy covers an open short before
it opens a long, a sell closes an open long before it opens a short, and P&L
lands on whichever leg closed something. Realized P&L is
`(exit - entry) * covered * multiplier`, signed for direction. Lots carry their
fill time, so holding period falls out of the same walk.

Window membership is decided on parsed INSTANTS, never on the ISO strings, so
a separator difference between two stores can no longer silently empty a
report. Notional is dollars on exactly the same terms P&L is: a leg with no USD
basis contributes to neither, and says so in place of a number.

`ledger_asset_type()` classifies each row: the `asset_type` column when the sync
populated it (every historical row has it empty), else the symbol — a futures
root is one `aitrader.futures.SPECS` knows, and a bare currency code is one of
the residual-sweep legs `flatten_currency` writes. Neither is something
`classify_symbol` can recognise on its own, since both look like ordinary
tickers.

`pnl_basis()` returns the multiplier and, where the arithmetic does not yield
dollars, the reason. Only an `XXX/USD` pair converts by arithmetic alone; a
JPY-quoted leg and a bare-currency conversion both come back with no P&L and a
note, and the period summary counts them under "Closes with no USD basis" so an
omission is visible rather than silent. A closing leg with no covering lot still
reports the fill and still invents no cost basis.

`aggregate_period` draws closed trades from **both** fill lists rather than
sells only, and gains average win, average loss, median holding period, and the
win rate this period's own payoff ratio would need to break even. That last one
is the number whose absence let a 33.3% win rate against a 38.6% break-even
read as an ordinary week. The daily report's realized total and its activity
timeline likewise now recognise a buy-to-cover as a realizing fill.

### Added — `tests/report_fifo.py`
35 checks, each hand-computed in its own docstring: long and short round trips
in both directions, a cover that must not become a long lot, partial-lot
coverage, FIFO ordering across lots, the MGC multiplier, USD-quoted versus
JPY-quoted versus bare-currency forex, an orphan close, and a whole-report
assertion that realized P&L stays within an order of magnitude of the equity
move — which is precisely what -$962,469.75 against -$630.10 violated.

### Verified
Against the live `itrader` ledger, read-only. Weekly 09/07-09/13 now reports
realized **-$311.90** against a -$630.10 equity change (the remainder being
market move on held positions), 24 closed trades, 33.3% win rate against a
38.6% break-even, median hold 16.9h, 6 closes with no USD basis. August:
**-$184.51**, 47.8%, profit factor 0.88, median hold 1.5h. The 09-18 daily
report now lists its four fills instead of "No activity today".

August had been reported as a PROFITABLE month — +$498.17 realized, 61.1% win
rate, profit factor 1.67. It was none of those things.

## [1.72.0] — 2026-09-10 — the probe could not measure a reasoning model

### Why
`shape_channel_probe.py` capped generation at 900 tokens and forced
`enable_thinking: False` on every local call. Those were one fix for one
problem, stated in the comment at the call site: leave thinking on at 900 and
the whole budget goes to the reasoning pass, so `content` comes back null.

That made the probe unable to do the thing it is for. Running it across four
models to choose a local server exposed the asymmetry: the MCP server reports
`thoughts_tokens`, and gpt-5.6-sol spent 92, 101, 276, 311, 420 and 512 tokens
reasoning on the six text arms — while gemma-4-31B and Qwen3.8-27B answered the
identical questions with thinking switched off at the chat template. The two
frontier models named the ascending triangle off raw bars; neither local model
did. That gap is not measurable as a capability difference when only one side
was allowed to think.

The handicap is also not evenly distributed. Qwen3.8-27B with thinking off
drops to 4-21% on EV arithmetic against 96% with it on, and to 82% on finance
MMLU against 93%. gemma-4-31B has no comparable measured cliff. So the arm that
looked like a clean sweep of Qwen failures is equally consistent with running
it crippled, and neither reading can be separated from the other while the
cap stands.

### Changed — `tests/shape_channel_probe.py`
`--max-tokens` (default 16000), threaded through `ask()` into both the Anthropic
`/v1/messages` payload and the OpenAI-compatible `/chat/completions` one, which
had the 900 hardcoded separately.

The cap is meant to be non-binding rather than a budget, and it cannot simply be
dropped: Anthropic's `/v1/messages` rejects a request without `max_tokens`
(`"max_tokens: Field required"`), while OpenAI and vLLM both accept one without.
An uncapped local model is also the documented repetition-loop hazard that
`CLAUDE_CODE_MAX_OUTPUT_TOKENS=8000` exists for in `extras/local_claude.md` — at
56 tok/s an unbounded loop runs the full 262144-token context, about 78 minutes
for one question. 16000 is roughly 25x the longest answer measured here (603
tokens beside 512 of reasoning) and matches Anthropic's guidance for
non-streaming calls, so it bounds a runaway without shaping any real answer.

The forced `enable_thinking: False` on local calls is gone with it. Both local
units set `enable_thinking: true` in the chat template and ccloop drives them at
`--effort max`, so the probe was measuring a configuration that never runs. The
two are one fix: the cap is what makes leaving thinking on viable.

Two defects surfaced while running it and are fixed here. `--provider openai`
sent `max_tokens`, which every gpt-5-series model rejects outright
(`"Unsupported parameter: 'max_tokens' is not supported with this model. Use
'max_completion_tokens' instead."`), so that provider could not reach a current
OpenAI model at all; the cap is now spelled per backend. And `--base-url`
defaulted to the local vLLM for every provider, so `--provider openai` posted
the OpenAI key to whatever was listening on localhost — a 404, and a live
credential handed to a local process. The default now follows the provider.

### Changed — `extras/local_claude` (installed as `/usr/local/bin/clyde`)
`CLAUDE_CODE_MAX_OUTPUT_TOKENS` 8000 -> 16000. The 8000 was sized against answer
length — a full step-6 journal entry, ~1,755 tokens — before a reasoning model
ran through this path. Thinking tokens count against the same ceiling, and a
request that hits it returns `finish_reason=length` with `content` **empty**,
not truncated, which presents as a wedge. Measured: Qwen3.8-27B with thinking on
returned 0 characters on 7 of 9 chart-reading prompts at a 4000 ceiling; the same
prompts cost gemma-4-31B ~1028 tokens. 16000 is what the slowest model here
(gemma, 55.78 tok/s) can emit inside the `API_TIMEOUT_MS=600000` set just below
it — 287s of 600s; 32000 would need 574s and leave nothing for prefill. Dormant
for now: `CCLOOP_CLAUDE_BIN` is unset, so ccloop runs plain `claude` against the
opus subscription and this file is not in the live path.

### Still open
- `score()` is a bare substring test, so an answer that rules a pattern OUT
  scores as naming it — "no recognizable chart patterns (such as triangles,
  wedges, or flags)" counts as three hits. The metric tracks verbosity, not
  perception, and cross-model tallies from it are not meaningful.
- One opus arm returned 0 characters with no error, unexplained.

## [1.71.0] — 2026-09-08 — the shapes get their names

### Why
The owner asked four separate times for chart-pattern recognition and handed
over a reference covering the eleven classical patterns. Each time a session
evaluated the request, found a principled-sounding objection, wrote the
objection into this file, and shipped something adjacent. 1.63.0 built
measurement primitives. 1.66.1 filed the reference under "Not adopted, and
why". 1.67.0 built a slot for a fit. 1.68.0 moved the slot earlier in the
cycle. At no point did anything in the system learn what a wedge is.

The objections do not survive contact with the evidence:

- *"The taxonomy teaches the agent nothing"* rested on a probe where the model,
  asked point blank what shape it saw, named one from a bare CSV. That measures
  capability when asked. Behaviour in the loop is the 620-entry journal study,
  where every named pattern sits at zero on both models. Those are different
  questions and the second is the one that matters.
- *"The directional table is a fixed opinion about edge"* applies a rule about
  CODE to a prose card. `card-futures` has been deployed for weeks telling the
  agent that index futures mean-revert and that chasing breakouts there has
  disappointed. That is a shape-to-expectation claim in exactly the same
  channel. The refusal was inconsistent with what was already live.
- *"Profit target equals pattern height is order-pricing arithmetic"* holds,
  and only for code. It is a convention here, named as one, mandating nothing.

Today's ledger settles the mechanism: `measure` fired 27 times and `fit_line` 8
times in one session. The agent has been measuring geometry every cycle and
throwing the result away, because nothing ever told it what the numbers were
called. The primitives were never the missing piece. The vocabulary was.

### Added — `prompts/ccmemory-seed/card-patterns.md`
The eleven patterns written in the two primitives the agent already calls:
fit one line through the pivot highs, a second through the pivot lows, compare
slope sign, slope equality and residuals. Sixteen rows covering staircases,
the three triangles, flags, wedges, double tops and bottoms, head and
shoulders and its inverse, rounded tops and bottoms, and cup and handle — each
with the geometry, the context it appears in, and its conventional directional
reading. Necklines are fitted lines extended forward with `line_at`, not
prices. Flag versus wedge is one slope comparison and the two read opposite
ways, which is the distinction most worth getting right.

The card is explicit that these are conventional readings with real failure
rates and no base rate this account has measured, and that a widely-watched
level is a level worth hunting. It ranks nothing.

Cards cost no prompt characters. This is the channel `card-crypto` and
`card-futures` already use, and it was available the whole time.

### Changed — `prompts/constitution.md`, 39,974 → 39,981 of 40,000
Step 4(b) RANK already made the top three get a pivot read every cycle whether
or not anything is held. It now also asks what shape those fits make, named
from the card, citing the `fit_id`s, with `none` equally complete. A name
requires two fits of n≥3, because two points fit a line with r² of 1.0 by
construction and a wedge assembled from four points of noise is not a wedge.
`NO-LINE` carries no name at all.

Paid for by deleting one sentence of rhetoric from the hesitation-tax bullet
whose mechanism the preceding sentence already states.

### What the review caught, which was the point of having one
Reviewed by Fable-5, which is above the model that wrote it. Four real defects
in the first draft, all fixed before anything deployed:

1. **The naming fragment was grammatically inside the `NO-LINE` branch** — it
   read as "name a shape precisely when you have no line to read it off",
   inverted from intent, with the fit branch escaping the requirement.
2. **The card resurrected a clause two reviewers killed at 1.67.0.** "That
   price is what you pass as your invalidation" is the same mandate as "that
   line at your entry bar is the invalidation you pass with the order", one
   paragraph title away. A geometric level is now a CANDIDATE the agent
   authors from, never the invalidation itself.
3. **A name had no receipt.** A fit costs a call and returns a `fit_id`; a name
   cost nothing and returned nothing checkable, making the cheapest artifact in
   the cell the one just made mandatory. Names now cite their fits.
4. **"None of the eleven" against a sixteen-row table.** A stale count that
   would rot further on the next card edit, and false symmetry besides: the
   taxonomy is near-exhaustive, so `none` is structurally rarer than `NO-LINE`
   and the agent would read naming as the expected answer.

The review also argued for restoring a preamble sentence this change had
deleted to buy space — that the loop is operating hygiene and not a trading
method. It is the only line saying the loop is not itself a strategy, and it
earns its keep most in the edit that adds a per-cycle classification step.
Restored, and paid for elsewhere.

### Verified
`tests/constitution_contract.py` grew from 54 to 81 checks: the ceiling, the
card existing and defining all eleven, the name citing its fits, the n≥3 floor,
`NO-LINE` carrying no name, the preamble frame surviving, the card not reaching
into selection or sizing, and the killed invalidation mandate staying dead.
`tests/pattern_expressible.py` and `tests/shape_measures.py` still pass.

Backup of the pre-change prompt: `constitution.md.backup-20260908-prepatterns`,
reconstructed to the exact 39,974-character pre-edit state and verified.

### Still open
The completion check remains satisfiable without a `measure` call: `NO-LINE
(k pivots seen)` carries no receipt tying `k` to a pivot result, so the cell
can in principle be filled from nothing. Today's ledger shows real compliance,
so this is a latent hole rather than an active one, and closing it costs
characters the prompt does not currently have.

## [1.70.1] — 2026-09-04 — the multi-horizon columns never existed

### What
`bin/aitrader-universe` built its router as `BrokerRouter(settings())`, handing
the router a Settings object where it wants a broker. It has failed every night
since it was installed — `'Settings' object has no attribute
'get_available_types'` — and `universe.db` on itrader is 16 KB, empty, with the
mtime of the day it was created. The survey CSV therefore never carried
`ret20 / ret63 / ret252 / atr_pct / pos52 / dd52 / sector / industry`, while the
constitution's step 3 kept offering them to the agent as lenses "that work on a
shut tape". Every survey since 1.5x has been single-session only.

Found while answering the lens question: a trend lens on a column that does not
exist returns nothing, so this had to be true before any lens change could mean
anything. `docs/universe-stats.md` said the pull was "verified at deploy". It
was not; the doc now says so.

### Why nothing noticed
The join is additive by design — a node that has never run the job is
"unaffected" — so the failure mode was silence, not an error. A timer unit's
failure lands in the user journal and nowhere else.

### Fixed 1 — the runner could not build a broker
It takes its broker from the same factory the MCP server uses
(`aitrader.mcp.broker_server.broker`), which builds the execution broker with
its paper fuse and client-id lease and the Alpaca data broker in front of it.
`tests/installer_coverage.py` now refuses any `bin/` script that constructs a
`BrokerRouter` by hand.

### Fixed 2 — and once it could, it stored under a key the survey never reads
Found by running the fixed runner live against a scratch db: 39 of 40 names
stored with real values, keyed `AssetType.STOCK`. `refresh_type` wrote
`str(asset_type)`, the enum's repr, while `snapshot_type_to_csv` asks
`load_for_type(conn, "stock")`. Fixing the first defect alone would have
produced a full `universe.db` and a survey CSV still without the columns —
the same silence, one layer down. `type_key()` now stores the enum's value.

### Verified
`tests/universe_stats_store.py` drives `refresh_type` with the enum the runner
passes into an in-memory store and reads it back the way the survey does: rows
land under `stock`, every horizon column is present, nothing is keyed
`AssetType.*`. Live on itrader, second run: rows keyed `stock`, and
`load_for_type(conn, "stock")` returns them.

## [1.70.0] — 2026-09-04 — the STOCK universe holds stocks

### Why
Asked whether there was really no stock worth buying with $23k idle, the
answer from the cycle record was that the agent had not been asked the
question. Across nine cycles its stock survey returned 48 distinct symbols,
and about half were warrants, rights and SPAC units — ACONW, GFAIW, QUMSR,
RIV.RT — trading a few thousand dollars each. The floorless %-move ranking
the survey step mandates is, by construction, a ranking of those. The real
companies it engaged were five.

Alpaca files warrants, rights and SPAC units under the same `us_equity` asset
class as common stock, and `get_tradeable_assets(STOCK)` passed all of them
into the universe. A warrant is not a small stock; it is a different
instrument, and the list primitive was mislabelling it.

### Added — `equity_kind` / `partition_equities` (`aitrader/asset_types.py`)
Classifies a us_equity listing as `stock`, `warrant`, `right` or `unit` from
the vendor's own NAME, with the exchange's symbol-suffix convention as the
backstop (5th-letter W/U, `.WS`/`.WSA`, `.RT`, `.U`) for the names that do not
say it — PSNYW is "Class C-1 ADS (ADW)", an American depositary warrant. This
is a fact about the instrument, not an opinion about it, so it sits on the
infra side.

The specific rules matter because the naive ones drop real companies:
- "unit" alone would remove Energy Transfer, Plains, Kimbell and every other
  MLP ("Common Units representing limited partner interests"), plus preferred
  and corporate units. A unit is a unit only when the name describes a bundle
  ("each consisting of", an acquisition vehicle) or the symbol says `.U`/5th-U.
- "right" alone would remove America Movil, RLX and Waterdrop, whose
  depositary shares are "each representing the right to receive" ordinary
  shares. The rule excludes "right to".
- Anything unrecognised is a stock — the safe direction, since a wrong
  `stock` is one junk row the agent's own floor still sees, and a wrong
  `warrant` hides a company.

Verified against the live list (`tests/alpaca_asset_kinds_probe.py` dumps
it): 13,393 active tradable us_equity rows → 12,531 stocks; 437 warrants, 124
rights, 301 units left out. Every 5th-letter W or U symbol on the whole list
carries a matching name except that one Polestar warrant. `tests/equity_kinds.py`
holds 50 fixed cases off the vendor's real wording and, given the dump, lists
every row where symbol and name disagree with the classifier's call on each.

### Changed — `get_tradeable_assets(STOCK)` returns stocks
`AlpacaBroker` and `MYSEBroker` both partition the list and log what was left
out, per kind, at INFO. The snapshot CSV, `rank_instruments` and the
`aitrader-universe` stats refresh all enumerate through this call, so all three
narrow together. Nothing else changes: a warrant is still quotable and
orderable by symbol, it is simply no longer offered as a stock.

### Fixed — the API reported version 1.7.4
`aitrader/__init__.py` had not been revved since 1.7.4 and `/status` showed
it. It now carries the package version.

### Not changed, on purpose
Stale-row exclusion was asked for and already exists: `rank_instruments`
defaults `fresh_only=True` and today's calls dropped up to 5,647 rows each on
it. The five calls that ran without it were the agent switching it off.
Thinly traded common stock is not excluded either — a liquidity floor is the
agent's number, and the survey step already forces a floored pass.

## [1.69.0] — 2026-09-04 — a warned order is a LIVE order

### Why
Four defects, one incident. Three protective stops on a futures position came
back `validationerror`, and nothing in the stack could tell a **warning** from a
**rejection** — so the agent, correctly refusing to hold what it could not
protect, closed the position instead.

### Fixed 1 — `settle()` replaces a fixed 2-second sample
Eleven order paths did `await asyncio.sleep(2)` then judged whatever status
happened to be showing. ib_async documents the sequence: *"If ValidationError
happens on submit, the states go PreSubmitted -> ValidationError -> Submitted
(if it can be ignored automatically), so order is still live."* Two seconds is
not a settling time, it is a sample, and it lands mid-transition.

`settle()` polls until the status leaves `TRANSIENT_STATUSES`
(`""`, `pendingsubmit`, `validationerror`) then calls `check_rejected`. It
usually returns FASTER than the sleep it replaced, and gives up after
`SETTLE_TIMEOUT` (8s) rather than blocking an order path forever.
`presubmitted` is deliberately NOT transient — a resting stop lives there.

### Fixed 2 — the agent is never shown a word it has no meaning for
`normalize_order` emitted `validationerror` as the order's state. The
constitution's status vocabulary has no such entry, so it can only be read as
"not protection" — which is exactly how a warned order became a missing stop.
`order_status()` asks the trade whether it is live and reports `presubmitted` or
`inactive` accordingly. The raw value is not discarded: it returns as
`broker_status`, beside 1.68.1's `error`.

A raising `isActive()` is caught and reported `inactive` — the cautious
direction, since that reads as "no protection" and prompts a re-check rather
than asserting a stop that may not exist.

### Fixed 3 — open-order filters ask the trade, not a word list
`get_orders(status="open")` matched a hand-maintained list of status names that
omitted `validationerror`, which ib_async classes as an ACTIVE state. A live
order was therefore invisible to the agent's own protection check and to the
dashboard. It now tests `trade.isActive()`, with the old list only as a fallback
if that raises. `api.py`'s `OPEN_ORDER_STATUSES` gains `validationerror` as a
second line of defence.

### Fixed 4 — the package installed NO logging handler, anywhere
No `basicConfig`, no `FileHandler`, nothing. The MCP servers are stdio
subprocesses of Claude Code under tmux, so their stderr goes to a socket nobody
reads, and there is no systemd unit whose journal would catch it. ib_async had
logged IBKR's actual warning — `"IBKR API validation warning: {trade}"` — and it
went nowhere. **That is why today's root cause is still unknown**: the one piece
of evidence that would have settled it in minutes did not exist.

New `aitrader/logsetup.py`: a rotating file handler per process
(`<state_dir>/logs/<name>.log`, 5MB x 3), wired into all four long-running
entry points, capturing `ib_async` explicitly. WARNING by default so it records
what went wrong rather than transcribing everything; `log_level` is a flat
settings key, so it appears in the dashboard's General settings with no UI work.
Never fatal — a process that cannot open its log still runs.

Verified end to end, not just structurally: the handler writes, rotates, filters
below its level, is idempotent per process, and captures
`ib_async.wrapper: IBKR API validation warning: <Trade MGC stop 4365>` — the
exact line that was missing.

### Verified — `tests/order_status_settling.py` (29 checks)
The documented IBKR sequence passed through; a real `Cancelled` still raising
**with** IBKR's reason; the timeout bounded (0.051s on a never-settling order);
a live warned order reading as working and a dead one as inactive; a raising
`isActive()` failing safe; and all four fixes present at their call sites.

**Seventeen suites, 499 checks, all passing.**

## [1.68.2] — 2026-09-04 — a held futures contract could not be ordered against

### What actually happened
itrader opened 2 MGC, tried three times to protect it (`place_stop_order` twice,
`place_stop_limit_order` once), got `validationerror` on all three with no
reason attached, and **flattened the position rather than carry it unprotected**
— out at 4443.1/4438.7 against 4424.2/4428.6, about +$290. That is the House
fuse working: it could not protect it, so it did not hold it.

Verified directly against the gateway afterwards with a read-only probe on its
own client id: IBKR had exactly **one** open order account-wide (the MU stop).
Orders 762/763/764 never rested.

### Established, and it is not what either first guess said
- `validationerror` is a **warning status, not a rejection**. In ib_async 2.1.0
  IBKR code 321 is in `warningCodes`, `ValidationError` is in both `ActiveStates`
  and `WorkingStates`, and the library's own comment reads *"DO NOT delete the
  trade object because the order is STILL LIVE at the broker."*
- `get_orders(status="open")` admits only `submitted / presubmitted /
  pendingsubmit`, and `api.py`'s `OPEN_ORDER_STATUSES` carries the same list. An
  order in a warned-but-live state is therefore **invisible to the agent's own
  protection check and to the dashboard**.
- Across the whole cycle ledger: **19 `validationerror`s, every one futures**
  (MCL/MHG/MGC), none on stock or forex — against 118 clean stock orders.
- The precise IBKR warning text is **unrecoverable**: the package installs no
  logging handler, the stack runs under tmux rather than a systemd unit, and the
  state log directory is empty. 1.68.1's `error` field will name it next time.

### Fixed — `orderable()` in `aitrader/brokers/ibkr.py`
A latent defect found while investigating, and NOT the cause of the above.
`make_contract` short-circuits to the held contract when a futures position
exists, commented "already qualified". It is not: `ib.positions()` returns
contracts with conId, symbol, expiry and multiplier but **no `exchange`**, and
ib_async's `updatePortfolio` decoder likewise fills `primaryExchange` and leaves
`exchange` empty. Handed to `placeOrder` that is IBKR error 321, "Missing order
exchange".

The shape is the hazard: with no position, `make_contract` resolves the front
month and qualifies it, so an **opening** order always works — the stub is only
returned once the position exists, so the first order it can break is the
protective stop. `orderable()` fills the exchange from the contract spec (no
round-trip on the protective-order path), returns an already-routed contract
untouched, and never mutates ib_async's own position object.

### Added — `tests/futures_orderable_contract.py` (35 checks)
The live MGC stub reproduced exactly; every one of the 18 futures specs able to
supply a routing exchange; every other contract field preserved; the source
object unmutated; an unknown symbol degrading rather than inventing a venue.

### Added — `tests/ibkr_open_orders_probe.py`
Read-only. Lists every open order at IBKR with its raw status and flags any that
the `get_orders` filter would hide, on its own client id so it cannot disturb
the running agent. Two bugs in it, both caught by running it: `reqAllOpenOrders`
and `reqPositions` are sync wrappers that raise "event loop is already running"
inside `asyncio.run`, and `positions()` reads a cache that a fresh connection
has not filled — without the request it returns `[]`, which reads as a flat
account and is exactly the wrong answer to be confidently wrong about.

### Still open
1. All five order-placement methods sample `trade.orderStatus` a fixed 2 s after
   `placeOrder` and treat that as final. A transient warning must be waited out,
   not snapshotted.
2. `normalize_order` should never surface `validationerror` as the order state —
   the constitution's status vocabulary has no entry for it, so the agent can
   only read it as "not protection".
3. Open-order filters should test `trade.isActive()` rather than a
   hand-maintained status list, so a live order can never be hidden.
4. The package installs no logging handler at all, which is why the one piece of
   evidence that would have closed this in minutes does not exist.

## [1.68.1] — 2026-09-04 — a rejected order said THAT it failed, never WHY

### Why
itrader entered 2 MGC (micro gold futures) and tried three times to protect it:
`place_stop_order` twice and `place_stop_limit_order` once. All three came back

    "status": "validationerror"

and **nothing else**. No message, no code, no reason. The agent behaved
correctly — it did not claim protection, it filed the failure explicitly
("NO broker stop (three order types rejected with validationerror)") and set a
self-managed exit level — but it had nothing to correct, so it could not fix it,
and the position sat unprotected at 197% of equity heading into a 3-day weekend.
A stock stop placed moments later succeeded, so this is specific to the futures
path.

IBKR carries the reason in `trade.log`, and the adapter already knew how to read
it — `wait_for_fill` does exactly that at `ibkr.py:1472`. The order dict simply
dropped it.

### Fixed — `aitrader/brokers/ibkr.py`
The order dict now carries `error` whenever any log entry has an `errorCode`,
joining IBKR's own messages. Absent entirely when there is nothing to report, so
a clean order is unchanged.

A self-managed exit level is not a stop. A resting GTC stop lives AT the broker
and survives the agent being down — which this one was, for twelve days, three
weeks ago. Anything that stops a protective order being placed has to say why on
the first attempt.

### Caught while writing it
The first version of this fix referenced `REJECTED_STATUSES`, which does not
exist in the module — and that expression evaluates on EVERY order dict build,
so it would have raised `NameError` on every order operation, protective stops
included. Found by grepping for the symbol before shipping rather than after.
The check is now on `errorCode` alone, which is the thing that actually
distinguishes a rejection, and is exercised against clean, rejected, empty and
None logs.

## [1.68.0] — 2026-09-04 — shape is how you DECIDE, not what you record after deciding

### The bug, and it was a design bug
1.67.0 put the shape read in step 4's **TAKEN cell** — which fires only when the
agent opens a position. Owner, on being shown a flat book with no pattern work
anywhere: *"You don't need to hold an open position for pattern detection."*

Correct, and the error is worse than misplacement. Shape is what you look at to
decide **whether** to enter; putting the read behind the entry makes it an
annotation on a decision already taken. That is the **identical** mistake caught
one file earlier in this same release — `own_record.attach()` running after order
dispatch, informing the next decision instead of the one being made — repeated
one cell over, hours later.

Observed on itrader: flat, all cash, cycling normally, and across every cycle
since deploy there were zero calls to `measure`, zero to `fit_line`, and zero
rows in `theses`. Nothing was broken. Nothing could fire.

### Moved — the shape read now lives in 4(b) RANK
RANK runs every cycle regardless of what is held or taken, and it is already the
ordered list of what the agent thinks is best. Its **top three** now each carry
either a `fit_line` (slope, r², n, `fit_id`) or `NO-LINE (k pivots seen)` with
one clause why — *"even if you trade none — a flat book still reads shape, and
shape is how you DECIDE, not what you record after."*

The TAKEN cell keeps its structure price and its `own_record` line and carries
the shape read over from (b) rather than repeating the requirement.

### Migrated — the eyeball guard became a property of the tool
Freeing the characters for this took a real migration, not word-shaving.
REVIEW's structure cell carried ~300 characters explaining that a "higher-low"
at the current price is the current price copied in, and that such a cell is not
filled. `measure` with `op=pivots` **cannot make that error**: a pivot needs
bars on BOTH sides, so the newest bars can never be returned as structure. The
prose is now one sentence naming the tool and why it cannot hand you the current
print dressed as structure.

### Moved — the r²=1 warning went to the docstring
Also cut from the prompt, and NOT lost: `fit_line`'s docstring says *"TWO points
always give r2 = 1.0 — that is arithmetic, not evidence."* The agent reads it at
the moment it makes the call, and a tool description costs none of the 40,000
characters. `tests/constitution_contract.py` asserts it is stated there, because
a mandatory fit plus an unmentioned r²=1 shortcut is a trap.

**39,955 → 39,974 chars.** Deployed to itrader and restarted.

### Deployment findings from the first live run
- **The agent had been DOWN for twelve days.** `aitrader.service` stopped Aug 22
  20:37, restarted Sep 3 20:58. Aug 21 had 36 journal entries, Aug 22 had one,
  then nothing. Zero transactions in the window.
- **The dashboard hid it.** `aitrader-snapshot.timer` is a separate unit polling
  the API, which never went down, so equity kept recording 95 samples a day
  ($44,885 → $44,915, which is what "not trading" looks like). The one signal a
  person glances at kept moving while the trader was off. Nothing alerts on this.
- **thesis-check is confirmed firing** every 5 minutes with clean exits, and the
  forward-state hook is confirmed replaying real commitments (the MCL decision
  zone, the USD/JPY stop, the crude re-decide levels) where ccloop had been
  injecting an empty string.

## [1.67.3] — 2026-09-04 — install.sh could not read the config it was upgrading

### Why
Re-running `./install.sh` on itrader — a live node whose `settings.toml` reads
`broker = "ibkr"` — finished with **"Done — aitrader installed (broker=alpaca)"**.

`$BROKER` only ever came from `--broker`, `--answers`, or the interactive
wizard. Nothing read an EXISTING `settings.toml`, so every upgrade of a
configured node ran with the default `alpaca` regardless of what that node was.
Three things then went wrong at once, all silently:

- **The IBKR client was dropped from the install.** `EXTRAS` gains `,ibkr` only
  when `$BROKER` is `ibkr`, so the pip install ran without it. It did no visible
  harm here only because `--force-reinstall` of a wheel without an extra does
  not *remove* an already-present `ib_async` — a fresh clone-and-install of an
  IBKR node from the same config would have come up with no broker at all.
- **The gateway step was skipped** (`[ "$BROKER" = "ibkr" ]` guards it).
- **Services were never enabled.** With no `ALPACA_KEY` in the shell, the
  credential check set `TEMPLATE=1`, which sets `NO_SERVICES=1`. So the
  installer printed the fresh-install *"NEXT — edit your two files"* banner, and
  the "skipped enabling" line, to a node that had been trading for months.

### Fixed
`install.sh` now parses an existing `settings.toml` into `BROKER`,
`DATA_BROKER`, `API_PORT`, `UI_PORT` and `MODEL` before anything branches on
them, and reports what it read. An existing `secrets.toml` sets `CONFIGURED=1`,
which clears `TEMPLATE` — a node that already has keys is not a fresh install
and its services still get enabled.

Verified on itrader: the same command now reports
`read existing config: broker=ibkr data_broker=alpaca api_port=2499`, descends
into the (idempotent) gateway installer, and takes the ibkr branch.

`tests/installer_coverage.py` gains 5 checks over the upgrade path.

### Deployed
itrader upgraded to 1.67.2 and restarted: all four units active, IBKR stack
intact, **10 timers** — `aitrader-thesis-check` (every 5 min) and
`aitrader-audit` (Mondays) had never been enabled, being the two the drifted
enable list of 1.67.1 omitted.

The forward-state hook is live and printing real commitments into each new
session — the MCL short's decision zone, the USD/JPY stop, the crude re-decide
levels — where ccloop had been injecting an empty string.

## [1.67.2] — 2026-09-04 — journal_read could refuse to return the journal

### Why
On itrader, `journal_read(limit=20)` returned **97,861 characters across 165
lines** and the call was REFUSED by the harness. The agent got an error and no
journal at all — at the top of the cycle, in the step where it recovers what it
was thinking and what it was waiting for.

A journal body is the agent's own prose and has no natural size: a `reconcile`
entry is a page of Markdown, and the default limit was **50**. Nothing capped
the result. This is the same failure class as `get_bars`' 80-calendar-day
default, which killed an atrader session — a tool whose output size is set by
the data rather than by a cap.

### Fixed — `cap_entries()` in the journal MCP (0.4.0 → 0.5.0)
Bodies are trimmed to 1,200 characters and the whole result to 24,000, newest
first. The 20-entry case that failed now returns all 20 entries as truncated
heads inside 24,000 characters instead of failing entirely.

**Nothing is silently shortened.** Each trimmed entry carries `truncated: true`
and its real `full_length`, and the result carries a `notice` naming how many
were cut and how to read one in full — `journal_read(limit=1)`, or narrowing by
symbol/kind/since. A silent cap would read as "that IS the whole entry", which is
the fabrication this project keeps having to design against.

Both readers are capped, not just the one that failed: `journal_search` had the
identical hole. Both defaults drop from 50 to 20.

### Verified — `tests/journal_caps.py`
21 checks, no server and no model: the real ~98k shape reduced under budget; the
per-entry cap held; truncation flagged with its true length; newest-first order
preserved; a notice that names the escape hatch; small results untouched with no
invented flags; empty, missing and NULL bodies survived; and the caller's own
rows not mutated.

## [1.67.1] — 2026-09-04 — the printed enable list had drifted from the real one

### Why
`install.sh` builds the list of units to enable into `$ENABLE`, then printed a
**hand-copied literal** of that same list in the fresh-install NEXT block. The
copy drifted: it was missing `aitrader-thesis-check.timer` and
`aitrader-audit.timer`. Anyone following the printed instructions got a node
whose invalidations were never checked while it slept and whose auditor never
ran — the same class of silent divergence 1.66.2 fixed between the Makefile and
install.sh, one layer further out, in the text a human reads and types.

Fixed by printing `$ENABLE` instead of a second copy of it, and
`tests/installer_coverage.py` now asserts only ONE line enumerates the list and
that every non-template timer on disk appears in it. Negative-controlled by
dropping a timer from the list.

### Added — install.sh says what `enable --now` does not do
`systemctl --user enable --now` **starts a stopped unit but does not restart a
running one**, so an upgrade over a live agent leaves it running the OLD code
and the OLD constitution until it is restarted. Nothing said so. The closing
banner now does, with the command and the reassurance that it is safe at any
time because the agent reconciles from the broker and the journal on relaunch.

## [1.67.0] — 2026-09-04 — the shape slot, and the record that arrives in time

### Why
1.63.0 built the shape primitives and 1.66.0 proved the premise behind them was
wrong: the model names shapes from a bare CSV as well as from a picture (3/3),
so the zero-named-patterns finding across 620 journal entries was never
blindness. **Nothing in the loop ever asked for a shape, and nothing consumed
one.** This adds the slot.

Doing that needed characters, and the prompt sat at 39,984 of a hard 40,000
ceiling. The only sanctioned way to free space is migration — prose whose
obligation is now enforced elsewhere. Step 4(f) was the candidate: it had
demanded a pre-entry history check for weeks and measured **1
`transactions_read` against 24 `place_*` calls**.

### The migration had a hole, found before it was relied on
`own_record.attach()` says so itself — it runs AFTER the order is away, so it
informs the next decision in a name and cannot inform the one being made. 4(f)
was therefore NOT migrated and deleting it would have left only a post-hoc
check. Every call site was read to confirm this rather than assumed.

### Added — `own_record.attach_to_bars()`, the pre-decision half
Bars are the call made FIRST — 4(a) pulls them for every holding, the TAKEN rule
for every new name, which is exactly the set 4(f) covered. `get_bars` now
returns `own_record` per symbol: fills, settled counters, `past_verdicts` (how
past decisions there ended) and `lessons` with their supports/contradicts counts.
Capped at 3 conclusions each; `recall(symbol)` is still the full read.

**Every requested symbol always gets an entry with an explicit `status`** —
`traded`, `first-trade`, or `unavailable` with the reason. Silence was the
landmine: a regression that stopped populating the field would have been
indistinguishable from a fresh symbol, i.e. permanent undetectable
history-blindness — the exact failure the check exists to prevent.

### Added — `n_points` and `fit_id` on `fit_line`
Two points fit a line with **r² = 1.0 by construction** (verified), so a fit is
only as good as its n. `fit_id` is the first 8 hex of a SHA-256 over the
canonical point list: deterministic, so a recorded fit can be recomputed and
checked rather than trusted. This model produces plausible numbers from a bare
CSV — that is the 1.66.0 finding — so a slope typed from eyeballing a table is
otherwise indistinguishable from a measured one. A receipt is not a decision.

### Changed — `prompts/constitution.md`, 39,984 → 39,955 chars
Step 4(f) drops the dead `transactions_read`/`recall` paste and points at
`own_record`. The TAKEN cell now carries **three things or the row is not done**:
the structure price, what `own_record` showed (or `first-trade`), and EITHER a
`fit_line` of the pivots defining the edge — slope, r², n, `fit_id` — OR
`NO-LINE (k pivots seen)` with one clause on why no line defines the trade.

One composite check, not three stacked clauses: three separate "= step 4 NOT
DONE" phrases on one cell dilute all three and the newest slips first.

### What the review changed, and it was the important part
Reviewed by GPT-5.6 and Fable-5 per the constitution edit protocol. Both
independently rejected the same sentence, which the first draft contained:
*"That line at your entry bar is the `invalidation` you pass with the order."*
It turns a code-computed arithmetic output into the mandatory exit parameter of
an order — an exit signal produced by a formula, which is on the never-port
list. It also strips the agent's discretion over the number that most determines
sizing, and a sloped line is stale one bar later. **Removed.** The agent sets its
own invalidation; `thesis.py`'s `line` kind remains available and optional.

Both also predicted **curve-fitting**: a mandatory fit is a machine for
manufacturing false precision, and it quietly narrows the strategy space to the
one shape these ops express. Hence `NO-LINE` as an equally cell-filling answer,
with `k pivots seen` proving `measure` actually ran, and the prompt stating
outright that if a thesis needs a line it does not have, the thesis fails, not
the cell. A NO-LINE rate near zero is evidence of curve-fitting, not of good
setups.

### Added — `tests/constitution_contract.py`
54 checks. The 40,000 ceiling in CHARACTERS (the file is 40,381 bytes against
39,955 chars — `wc -c` would hide a real overrun), and every tool the prompt
names actually existing, parsed from the servers' source rather than imported.

Its first run reported the constitution naming three tools that do not exist.
Two of them — `wait_seconds`, `wait_until` — are `async def`, and the pattern
matched only plain `def`, so every blocking scheduler tool was invisible to it.
The third, `memory_get`, belongs to an external MCP server this repo does not
own. Both fixed; a misspelled bare tool name is now caught too, since several
are named without parentheses and would otherwise sail past.

Negative-controlled against a scratch copy: a misspelled bare tool name, a
misspelled call, an over-ceiling file, and the deleted invalidation mandate
sneaking back in all fail it.

### Changed — the audit announces what it costs
`aitrader/audit.py` runs `claude -p`, and headless billing goes to metered API
credits, NOT the Claude subscription — which this project bans everywhere else
(`aitrader.service` runs the TUI inside tmux precisely to stay on the
subscription). It is correct here, because a one-shot batch job has to terminate
and leave a file behind and the interactive TUI cannot be driven to do that. So
it stays, and now prints the cost on every run instead of leaving it to be
discovered on a bill. `audit_claude_bin` points at a local-model shim for zero
API cost.

**The audit was also run end to end for the first time** — previously it had only
ever been unit-tested with no model call. It produced a valid 25,598-byte audit
against empty databases and correctly reported them as empty, with 7 explicit
`could_not_determine` entries rather than a manufactured finding.

### Fixed — three defects the audit found by being RUN
Running it for the first time (it had only ever been unit-tested with no model
call) surfaced three real bugs, one of which the audit reported against itself:

- **The staged system prompt leaked on every run that was not a clean success.**
  The `os.unlink` sat after `run_auditor` returned, so `--dry-run` — which
  returns before that — leaked one every single time, and so did any run killed
  before the auditor came back. Ten accumulated in the audit directory in one
  evening. The audit noticed them, because it reads its own output directory,
  and filed them as a finding against the tool that wrote them. The unlink is
  now in a `finally`.
- **A bare SIGTERM skipped that `finally` anyway**, and SIGTERM is exactly what
  an outer `timeout` and systemd's `TimeoutStopSec` send. It is now turned into
  `SystemExit` so cleanup runs. Verified on all three paths — dry-run, SIGTERM,
  and `--from-file` — each leaving zero files behind.
- **Progress output was never flushed.** Piped to anything, Python fully buffers
  stdout, so a run that had already succeeded and written its JSON printed
  nothing at all and looked like a total failure. `flush=True` on the progress
  line.

`tests/audit_harness.py` gains 5 checks covering all three.

### Fixed — a corrupted compiled memory article
`.ccmemory/compiled-constitution-prompt-doctrine.md` had shipped as a 9-line
stub whose entire body was the literal string `$(cat /tmp/…)`. MCP tool
arguments are not shell, so the substitution was stored verbatim — and it
**succeeded silently**, appearing in listings with a confident description.
Repaired from the surviving draft: 298 lines, 20 wikilink citations. Lesson
recorded; two separate agents made the identical mistake within an hour.

**Fourteen suites, 400 checks, all passing.**

## [1.66.2] — 2026-09-03 — the two install paths are the same install again

### Why
aitrader is installed by two independent paths — `./install.sh` and `make
install` — and removed by a third, `./uninstall.sh`. Each carried its own
hand-maintained list of systemd units and CLI scripts, and nothing ever checked
that the three agreed. They had already drifted twice, both times silently:

- `aitrader-cycle-ledger`, `aitrader-universe` and `aitrader-report` were
  installed and absent from `uninstall.sh`, so an uninstall left three timers
  behind **still enabled**, firing against a package that was gone. (Found and
  fixed by hand in 1.61.0.)
- The Makefile lagged `install.sh` by **six units** — cycle-ledger, universe,
  thesis-check and audit — and by the `.ccloop/state.sh` forward-state hook. So
  `make install` produced a node whose sessions woke up with **no commitments**,
  whose invalidations were never checked while it slept, and whose auditor never
  ran. Two supposedly equivalent install paths, one of them quietly building a
  lesser system.

### Fixed — `Makefile`
- The unit list is now a single `UNITS` variable, consumed by both
  `install-units-ifabsent` and `install-service`, holding all 21 units.
- `run-dir` writes `<run dir>/.ccloop/state.sh` (mode 755, `exec`ing
  `aitrader-state`), byte-identical in effect to install.sh's. ccloop builds
  every new session's prompt as `preamble + prior-session pointer + resume.md +
  state_block()`, and that last slot has been an empty string on any node
  installed with `make`.
- `make install` now prints the enable lines for the thesis-check and audit
  timers alongside the existing ones.

### Added — `tests/installer_coverage.py`
34 checks, no model call and no network: it parses the three files as text and
compares sets, with `systemd/` as ground truth. The Makefile's list is expanded
by asking **make itself** for its variable database rather than by regex, since
that is the only reading that cannot disagree with what make will do.

It asserts all three lists equal the units on disk, that the Makefile and
install.sh agree with each other, that nothing installed is missing from the
removal list, that every unit's `ExecStart` names a program that actually exists
in `bin/` or `[project.scripts]`, and that **both** install paths write the
state hook.

**Negative-controlled.** Against a scratch copy it was confirmed to fail on each
of the three real drift classes: a unit dropped from `uninstall.sh` (the exact
1.61.0 bug), the state hook removed from the Makefile, and a unit file that
nobody installs.

### One bug in the test, caught by the test printing nothing
The Exec-line section reported all-clear while matching **zero** of the 14 Exec
lines: it split each path on `"%"` to strip `%h`, which is the *first* character
of every one of them, so every candidate became the empty string and was
skipped. A section that silently checks nothing passes for the wrong reason, so
it now also asserts that Exec lines were parsed at all.

## [1.66.1] — 2026-09-03 — checked the primitives against a pattern reference

### Why
A chart-pattern reference (FOREX.com, "11 chart patterns you should know") was
raised as possible input. Most of it is not usable here and one part of it is
actively hazardous, but it is a good SPECIFICATION to check the new measurement
primitives against, because it defines every shape purely in terms of turning
points and the lines through them.

### Not adopted, and why
- **The taxonomy teaches the agent nothing.** `shape_channel_probe` already
  showed the local model naming "Ascending Channel" and "Rectangular Range" from
  a bare CSV, unprompted. Seeding eleven definitions spends budget on something
  already present.
- **The directional table must not be seeded.** *ascending triangle → bullish
  continuation*, *double top → bearish reversal* is a lookup from shape to
  prediction — a fixed opinion about edge, and the same class of inherited prior
  that produced 51 of 78 fills in one complex. The wisdom-seeding pass already
  dropped 195 items of exactly this kind.
- **"Profit target = the height of the pattern" and "1:2 risk-reward"** are
  `compute_order_prices` in prose, which is on the never-port list.

### Added — `tests/pattern_expressible.py`
22 checks proving `shape.pivots` + `shape.fit_line` express the defining
geometry of all eleven, with the pattern names living only in the test as
fixture labels:

staircases (both slopes same sign) · ascending triangle (highs slope 0 with
zero residuals; lows +0.35) · descending triangle (lows flat, highs −0.35) ·
symmetrical triangle (slopes of opposite sign) · **flag vs wedge**, which the
reference distinguishes *only* by parallel versus converging — one comparison of
two fitted slopes (−0.3000 vs −0.3000, against −0.150 vs +0.250) · double top
and bottom (two comparable extremes plus the neckline between) · head and
shoulders (three highs, middle highest, neckline fitted through the lows) ·
rounded bottom (a straight fit gives r² ≈ 0 with a 7.39 residual, so curvature
needs no new primitive).

Two of the reference's non-directional ideas turn out to be things already
built: *"set your stop where it is clear the pattern has failed"* is the
invalidation, and *"wait a session to confirm"* is `basis: close`.

### Two bugs in the test itself, both mine
- Bar-by-bar alternation produced **no pivots at all** under any trend, because
  each bar was higher than the last and no local extreme formed. Swings have to
  span more bars than the lookback. `pivots` was right; the fixture was wrong.
- The boundary check grepped `shape.py` for words like "bullish" and failed on
  **prose explaining what the code does not do** — the identical mistake already
  made and fixed in `tests/chart_render.py`. It now checks the exported surface
  and asserts no primitive returns a verdict string.

## [1.66.0] — 2026-09-03 — perception was never the lever, and naming a setup pays

### The premise, tested — and it did not hold
The chart renderer was built on an untested assumption: that the model cannot
assemble multi-bar geometry from a numeric table, and therefore needs to *look*.
`tests/shape_channel_probe.py` puts the same three deterministic cases to the
model three ways — bars only, a rendered chart, and bars with the pivots already
extracted — with an open question and **no menu of pattern names**, because a
menu leads the witness.

Against the LOCAL model (`gemma-4-31B-it-INT8`, the weak node, which is the right
place to test this):

| arm | named a shape | gave ≥2 coordinate pairs |
|---|---|---|
| A · numeric bars only | **3/3** | 3/3 |
| B · rendered chart | 2/3 | 3/3 |
| C · bars + pivots | **3/3** | 3/3 |

All three alike. Given nothing but `idx,open,high,low,close,volume`, arm A
returned *"Ascending Channel — Lower Bound: (0, 90.0) to (45, 107.5)"*,
*"Bearish Channel"*, *"Rectangular Range"*.

**So the zero-named-patterns finding across 620 journal entries is not
blindness.** Nothing in the loop ever asked for a shape and nothing consumed
one — which is the slot argument, now confirmed from the other side.

Consequence: **the renderer is not load-bearing.** It works, it is tested, and
it costs one pinned dependency — keep it as a cheap capability, rest nothing on
it. The numeric path is at least as good and returns exact prices a thesis can
be built on. Pre-extracted pivots bought *precision* on one case (only arm C
called case 1 an *Ascending Triangle* with a flat resistance and a rising
support); that is a hint at n=1, not a result.

Caveats recorded rather than buried: three synthetic cases, one model. It kills
the strong claim and does not settle the fine-grained one.

### Added — `tests/vision_probe.py`, and the near-miss that shaped it
Its first run reported **"the model cannot see images."** That was wrong, and
the wrongness was mine. The local server runs with `enable_thinking: true` by
default, so the model spent its entire 64-token budget reasoning and returned
`content: null` with `finish_reason: length` — indistinguishable from blindness
unless you read the finish reason.

A **text-only control** caught it. With `enable_thinking: false` and a real
`max_tokens`, both the control and the image answered correctly: the local model
reads images fine. The probe now runs that control **first** and exits
`3 INCONCLUSIVE` if it fails, so a broken probe can never again masquerade as a
finding about the model's eyes.

Still unknown and stated as such: whether **Claude Code** (via the clyde shim)
forwards an MCP `ImageContent` result through to the model. The model can see;
whether the harness delivers is a separate, untested question.

### Changed — naming a setup returns what you concluded, not just what happened
`setup_stats` says how a setup resolved. It could not say what the agent had
*decided* that meant — `lessons` already accepts a `setup:<slug>` scope key, and
nothing ever read them back. Now the entry tool's result carries
`what_you_concluded` alongside `setup_record`.

That closes the calibration loop without a new dependency: the counts are the
tally, the lesson is the conclusion, and both arrive in the result of the call
the agent is already making.

**On `aimemory`, again, and with a different reason than before.** The gap it
was wanted for — "what have I concluded about situations like this" — turns out
to be a scope-key read on a table that already exists. Adding an embedder, three
hard dependencies and a ~300-line consolidation pass to retrieve a handful of
model-authored lessons is not warranted by the size of the gap. If the lesson
corpus grows past exact-key retrieval, that is the moment to revisit it.

### Verified — `tests/setup_calibration.py`
14 checks: a five-call history counted with `unfilled` in its own bucket; the
lesson gate satisfied honestly rather than bypassed; the label normalising to
the same key as the history; both the record and the prior conclusion returned;
not naming a setup offering the vocabulary already in use instead; and omitting
an invalidation surfacing one **positive** line with a bare value and **no
negative example** to template off.

**Eleven suites, all passing. `wc -m prompts/constitution.md` = 39,984 —
unchanged, as it must be.**

## [1.65.0] — 2026-09-03 — the audit, ported

### Why
aitrader had no audit. `/src/trader` has one — a weekly agentic run that reads
the databases, greps the source and calls the MCP servers to reconcile the
record against the broker. That investigative reach is the product: an auditor
that can only see a pre-assembled fact pack can never find what nobody thought
to include.

### Added — `aitrader/audit.py`, `bin/aitrader-audit`, `aitrader-audit.{service,timer}`
Monday 07:00 ET for the Monday–Sunday week that just ended (**Sunday-inclusive**
— crypto trades the weekend, so a Mon–Fri window would silently drop two real
sessions). `Persistent=true`; re-running a window is harmless because the window
is closed history.

**`audit_claude_bin` picks the binary** — `claude` for the subscription,
`/usr/local/bin/clyde` to point the same Claude Code at the local model. With
`audit_model`, `audit_timeout_seconds` and `audit_email_to`. All four are flat
keys, so they appear in the dashboard's General settings with no UI work.

Ported intact from the original: the prompt fed on **stdin** (keeps it out of
`ps` and clear of the ~128KB single-argument limit), the system prompt passed by
**path**, the stream-json progress reader, `--json-only`, `--no-email`, and
`--from-file`, which re-renders and re-emails an existing audit with **no model
call** — rendering decoupled from generation is the best idea in the original.

### Three fixes applied while porting
1. **`--allowedTools` is passed.** The flag exists in the trader's runner and its
   audit never uses it, so the auditor inherits a permissions bypass against a
   broker MCP carrying `place_market_order`, `close_position` and
   `global_cancel`. Here the allowlist is explicit — 25 read-only tools — rather
   than a deny list, so an order tool added later cannot silently become
   reachable. A test asserts no order tool is in it.
2. **The return code is checked.** The original captures it and never looks, so
   a run that timed out after writing a partial file earlier reads as a clean
   audit. Success now requires exit 0 **and** an output file newer than the run
   start.
3. **`audit_claude_bin` is validated before exec.** It is editable from the
   dashboard, so a typo is plausible; it fails with the resolved path rather
   than somewhere far from the cause.

The model still writes its own JSON to disk rather than returning it — that was
deliberate in the original and is kept, because `clyde` pins
`CLAUDE_CODE_MAX_OUTPUT_TOKENS=8000` and a whole audit cannot come back in one
response.

### The prompt is written fresh, not copied
Out: all five scored components — **Return** graded against hardcoded bands
("2.0: ≥30% annualized"), **Risk-Adjusted** ranking by edge ("a 35% WR with 2.5
PF is better than 60% WR with 1.1 PF"), and one literally named **Strategy
Quality** — plus the doctrine block ("We are a momentum/trend-following system…
Diversification for its own sake dilutes edge"), the mandate to emit named
threshold changes ("raise stock min_score to 7 because X"), and the renderer
that compiled `score > 7 → green` into code.

In: reconciliation of broker fills against the ledger and episodes; obligation
pass rates from the cycle ledger; claims against settlements, including theses
whose invalidation nothing could read; engineering integrity; plain activity
counts; and week-over-week change read from prior audits and the CHANGELOG so it
never re-raises something already fixed.

The prompt says explicitly: do not grade the week, do not judge whether a trade
was good, do not recommend a threshold or parameter, do not rank anything, and
do not infer intent from outcomes. *"An audit that finds nothing is a real
result; a manufactured finding is worse than silence."*

Same cut `aitrader-report` made when it dropped its 0–10 daily score.

### The agent never reads it
Output goes to `state_dir/audit/` and to email — never the run dir, never
`.ccmemory`, never the journal. A model-written assessment of the agent, fed
back to the agent, is an unaudited prompt surface, and self-authored notes here
already have a 2-for-2 record of steering behaviour wrongly.

### Verified — `tests/audit_harness.py`
30 checks, no model call and no network: no order tool in the allowlist; a bad
or non-executable `audit_claude_bin` refused; `week_range` returns the last
complete Mon–Sun including when run on a Sunday; **a stale output file is
refused** and so are a missing and an unparseable one; every `{{TOKEN}}` is
substituted; the prohibitions are present and the trader's doctrine words
(`profit factor`, `annualized`, `min_score`, `momentum`, `strategy quality`,
`diversification`) are all absent; no score or grade is rendered; `--from-file`
re-renders without a model call; `--dry-run` shows the command and runs nothing.

Unit and CLI coverage across `install.sh` / `uninstall.sh` re-audited: clean.

## [1.64.0] — 2026-09-03 — the dashboard stops offering a strategy editor

### Why
Opening Settings showed **Strategy** and **Retirement Allocation** sections.
Neither concept exists in this system. The dashboard was forked from the
`/src/trader` UI and the panels came with it: `SettingsPanel.tsx` rendered both
unconditionally, before anything checked whether the concept was real.

`StrategySection` was full CRUD — create, duplicate and delete strategies, add
and remove **methods**, and a **Reviewer** toggle. That is the configuration
surface for the exact machinery this project was built not to have, sitting in
its own dashboard.

It was backed by nothing: `/strategies` returned `{"active": null,
"strategies": []}`, under a comment reading *"inert stubs for old-system
concepts aitrader has no equivalent of"*.

`RetirementAllocationSection` was the live hazard. Its own comment said the key
lives in **`engine.settings`** — the trader engine — but here it resolved
against aitrader's config, and `PUT /settings` does `data.update(changes)` then
`write_settings_file(data)`. Saving that panel wrote a dead
`[retirement_allocation]` block straight into `~/.config/aitrader/settings.toml`.

### Removed
- `ui/src/components/SettingsPanel.tsx` (**1,421 → 476 lines**):
  `StrategySection`, `RetirementAllocationSection`, `ParkingPicker`, the icon and
  style helpers used only by them, both render sites, and the `filteredKeys`
  filter that existed only to stop those panels editing the same keys twice.
- `ui/src/api.ts` (615 → 392 lines): the strategy interfaces and functions and
  the retirement block. Surgical line removals, not a rewrite — that file
  carries uncommitted work, and `ui/src/api.ts.backup` is left beside it.
- `aitrader/api.py` (0.7.2 → 0.8.0): the `/strategies`, `/methods` and
  `/reviews` stubs. Their last callers went with the panels, and leaving an
  endpoint that answers "what strategies do you have" invites the concept back.

**`/review` is untouched and stays** — it is real, assembling the agent's own
recorded rationale from its position-of-record plus that symbol's journal
entries. `AnalyzePanel` uses only `getApiBase` and was not involved. `types.ts`'s
`strategy` field on the trade payload is a field, not a panel, and is left alone.

Settings now shows **General** and the genuine nested config — broker, data
broker, feeds, ports, wake floor — and nothing else.

### Verified
`npm run build` (`tsc -b && vite build`) passes: 275 modules, no type errors.
That is the real check here, since every reference to a deleted export fails the
type-check. A repo-wide grep for the removed names returns nothing outside the
kept backup.

## [1.63.0] — 2026-09-03 — eyes: measure the geometry, and draw the bars

### Why
The agent reads structure off a numeric table by eye, and the only geometric
thing the loop consumes is a single swing point — so a single swing point is the
only geometry it ever produces. Measured across 620 journal entries on two
models: "higher-low" appears 135 times, and every named chart pattern appears
**zero** times. A multi-bar coil is not representable anywhere upstream of a
per-name bars pull, so it is never named.

Two gaps, both closed here: the measurement was eyeballed rather than exact, and
a LINE could not be expressed where only a point could.

The chart renderer has been sanctioned since the founding brief — *"turn bars
into an image so the agent can look at price action visually. A rendering
primitive, not an analysis"* — and was never built. matplotlib was not even
installed, so the agent could not have drawn one had it wanted to.

### Added — `aitrader/shape.py`
`pivots(bars, n)` — every bar whose high is the highest, or low the lowest, of
the `n` bars either side. `fit_line(points)` — least squares through points the
agent chose, returning slope, intercept, r² **and the per-point residuals**, so
the agent sees how well its own line actually holds instead of being told that
it does. Plus `atr`, `volume_z`, `range_compression`.

Pure stdlib — no pandas, no numpy — because it runs inside an MCP server that
must import fast and a sandbox that may have neither.

**The tripwire, stated in the module and enforced in the tests:** a function here
may MEASURE what the agent points at; the moment one SELECTS the swing set,
RETURNS a shape name, or EMITS a score, it has become the screener. So `pivots`
takes `n` from the agent and hands back every extreme, unranked, with no opinion
about which matter or what they form.

Nothing fabricates. A missing field shortens a series rather than becoming zero;
r² is `null` for a flat set because the coefficient is undefined there; `z` is
`null` when prior volume is flat rather than an infinity; too few bars is a
stated error rather than a number.

### Added — `measure`, `fit_line`, `render_chart` (`broker_server.py` 0.13.0 → 0.14.0)
`measure` runs one op over a name's bars. `fit_line` takes
`"time:price,time:price"` — a comma string, because a weak model handles bare
values and mangles nested structure, and `time` accepts a pivot's `t` pasted
straight from `measure`.

`render_chart` draws candlesticks from the same bars every other tool reads and
returns the image itself plus a PNG in `state_dir`. `levels` and `lines` draw
**only what the agent supplied**; an agent-supplied line is placed by matching
its timestamps to bar indices and extended to the right edge, because a
trendline's point is where it goes next. No indicator is added and nothing is
annotated as significant.

matplotlib is pinned into the `sandbox` extra (`>=3.8,<4`) — an unpinned
dependency under `--force-reinstall` is exactly how mcp 2.0.0 arrived and took
all three servers down.

### Verified — `tests/shape_measures.py` (32) + `tests/chart_render.py` (24)
Every expected value is hand-checkable: a flat run reports **no** pivots rather
than every bar; a perfect fit gives r² 1 and zero residuals; constant 2.0 ranges
give ATR exactly 2.0; a range that halves twice reports ratio 0.2 and its
reverse reports 5.0. The renderer writes a real PNG, changes when overlays are
added, returns to byte-identical size when they are removed, and skips garbage
overlays rather than crashing.

The boundary check is **structural, not textual**: it asserts no exported
function name classifies or scores, and that every `measure` result contains no
string outside `{symbol, timeframe, op, error, t}` — so no verdict can be
returned at all. A first draft grepped for words like "triangle" in the source
and failed on prose explaining what the code does *not* do; grepping comments
was never the test.

## [1.62.0] — 2026-09-03 — campaigns: the layer above one cycle

### Why
There has never been a plan in this system. Every store looks backward — the
journal is what it did, transactions what filled, episodes how things ended,
lessons what it concluded. The single forward-looking structure was a flat list
of one-shot reminders whose price triggers nothing evaluated. Above the cycle
sat a mandate ("grow the account") and below it an eight-step procedure, with
nothing in between, so every wake re-derived the world from zero.

The words "multi-day", "campaign", "goal", "objective" and "milestone" do not
appear in `BRIEF.md` at all. The loop ends at "Then repeat from step 0. This
never ends."

**The design constraint is history, not theory.** Two prior forward-memory
layers ran this experiment here already: an open-ended pattern-miner produced
**571 observations → 6 hypotheses → zero resolutions** and was deleted, while a
claim/deadline/outcome layer resolved **23 forecasts, 14 hit and 9 miss**, and
was removed only for being superseded. A commitment that cannot die never
resolves.

And the safety property is not persistence — persistence is what hurt before. An
inherited THEME survived sessions in prose, nothing ever tested it, and it ran
the book to 51 of 78 fills in one complex over three weeks. A campaign is
different in one specific way: **its failure condition is checked by code every
cycle, whether or not the agent thinks to.** Persistent-and-falsifiable is a
different object from inherited-and-unfalsifiable.

### Added — `campaigns` (`memory_db.py` 0.1.0 → 0.2.0)
Title, the agent's own `intent` prose, `success_json`, **`failure_json` (NOT
NULL)**, horizon, progress counters, parent for nesting. `theses` gains
`campaign_id`, so a position is filed under the goal it serves.

`campaign_open()` **refuses a campaign with no failure condition** — that is a
constructor-level refusal, not advice.

Also added `migrate()`, the additive-column pattern: each step asks "is this
column present", which is idempotent, order-independent, and cannot get out of
step with a database restored from an older backup.

### Added — `thesis.check_campaigns()`
Evaluates open campaigns against progress counters and the clock; no broker
needed. Failure is checked before success, and both before the horizon, so a
campaign that genuinely ended on its own terms is recorded that way rather than
as merely stale.

**Counters fold in from the theses filed under the campaign** — `theses_total`,
`theses_invalidated`, `theses_objective_met`, `theses_unfilled` and the rest —
so "take the next three of this setup and measure it" completes itself with no
agent bookkeeping at all. Code counts; the agent concludes.

### Added — four tools on the journal MCP (0.3.0 → 0.4.0)
`campaign_open`, `campaigns`, `campaign_progress`, `campaign_close`. Conditions
are supplied as three bare scalars (`key`, `op`, `value`) rather than a nested
dict, because a weak model handles bare values and mangles structure.

**`intentions_due()` now also returns campaign state.** Reconcile already calls
it every cycle, so the plan arrives without a new step and without a single
character of prompt. A campaign never filters the survey — step 3 still looks at
the whole tape, and the moment a goal narrows that it has become the screener.

### Changed — `bin/aitrader-state` leads with the plan
The session-start block now opens with **WORKING TOWARD** before OPEN THESES:
each goal with the number that would end it, its progress, and its horizon.
448 characters for a goal plus a position.

### One design bug the tests caught
A count of things that have not happened is **0**, not unknown. Leaving the
folded thesis counters absent made "no thesis has been invalidated yet"
evaluate as `cannot_evaluate`, which would have stranded every campaign as
unreadable from the moment it was filed until its first bad outcome. Every
status is now seeded at zero before the real counts are overlaid — distinct from
a price that could not be read, which is genuinely unknown and stays so.

### Note on `intent` / `intent-mcp`
Evaluated and not adopted. The server exists and its persistence is sound
(journal replay on restart, proven by its own tests), but its dependency pin is
a macOS path that cannot resolve here, and it has **no multi-process safety** —
with stdio transport each client spawns its own process, and two overlapping
sessions corrupt the journal. A relay is exactly two overlapping sessions.

Conditions here are stored in its `{kind, params}` shape anyway, so adopting the
library later remains a persistence swap rather than a redesign.

### Verified — `tests/campaigns.py`
20 checks: a goal with no failure condition is refused; a campaign with no
counter yet is unreadable rather than "fine"; crossing its own success number
ends it; the failure condition fires unprompted with the arithmetic that did it;
failure beats success and both beat the horizon; thesis counters fold in without
bookkeeping; progress deltas never coerce a float to an int; and the
session-start block leads with the plan and stays under 1,600 characters.

## [1.61.0] — 2026-09-03 — the invalidation is checked while the agent sleeps

### Why
The agent calls `thesis_check` once per cycle, and its own cadence floors allow
a cycle up to ~2h long. Between those calls a level it named as proving a trade
wrong can trade through and back, and the next wake sees only the price at the
wake. An invalidation that is only ever read late is worth much less than one
recorded at the moment it broke.

### Added — `POST /thesis/check` (`api.py`)
Runs the identical `thesis.check_open` the agent's own tool runs. It lives on
the dashboard API because that service **already holds a broker connection**
(client_id 80); a new process would contend for an IBKR client id, which is the
same reason the equity recorder reads `/status` over HTTP rather than
connecting.

Mechanical only: it settles conditions the agent itself wrote and records what
it saw. No order, no close, no ranking, no decision.

### Added — `bin/aitrader-thesis-check` + `aitrader-thesis-check.{service,timer}`
Every 5 minutes, 24/7, `Persistent=true`. Five minutes because that is the
resolution at which "the level broke" is still a useful fact — the agent's own
floor is ~5 minutes after an open — and anything finer buys accuracy it cannot
act on sooner.

The script holds no broker connection; it POSTs to the API. **A dashboard that
is not running is not a trading failure**, so it exits 0 having done nothing
rather than filling the journal with red. An unreadable thesis prints as
`UNREADABLE` and stays open — never counted as intact.

Stated honestly in the unit file: the catch-up after downtime evaluates against
the *current* tape. It closes the window going forward; it cannot reconstruct a
breach that was missed.

### Fixed — uninstall left five CLI scripts behind
`aitrader-cycle-ledger`, `aitrader-universe` and `aitrader-report` were
installed but absent from `uninstall.sh`'s removal list — pre-existing, found
while adding the two new scripts, fixed in the same pass. Unit coverage across
`install.sh` and `uninstall.sh` re-audited: clean, no gaps.

**Not added to the Makefile's unit lists** — editing the Makefile is the owner's
call, so `make install` will not place the new units until those lines are added.

## [1.60.0] — 2026-09-03 — a session that wakes up still committed

### Why
Every session has started from zero. ccloop builds each new session's prompt as
`preamble + prior-session pointer + resume.md + state_block()`, where
`state_block()` is the output of `<run dir>/.ccloop/state.sh`. **aitrader has
never shipped one**, so ccloop's designated *forward* half of the handoff has
always injected an empty string.

What survives a relay today is therefore prose: `memory_list` returns notes, the
journal returns more notes, and both must be re-read and re-interpreted. The only
structured thing the agent wakes with is a market calendar. Its own live
commitments — and the price at which each is wrong — survive only if it happens
to re-derive them from a diary.

That slot costs no constitution characters, which is the whole point: the prompt
sits at 39,984 of its 40,000-char ceiling and nothing can be added to it.

### Added — `bin/aitrader-state`
Prints the still-open commitments: each open thesis with its invalidation,
objective, normalized setup and horizon, plus what the agent is waiting on. 502
characters on a two-position book — deliberately small, because it is paid on
every session start and the prompt already has a measured attention-tax problem.

A thesis whose last check returned `cannot_evaluate` is flagged **LAST CHECK
COULD NOT READ IT** rather than listed as if it were fine. An unchecked stop
must never read as an intact one, in this block least of all.

It is not instruction. Every line is something the agent itself wrote, replayed
with its current mechanical state attached, and the block says so and points at
`thesis_check()` for re-verification. No theme is carried, nothing is ranked,
and no candidate is named — only levels that code checks every cycle and that
die on their own terms. That distinction is the difference between this and the
inherited-stance failure the loop already paid for.

`--db` selects a store (operators and tests), `--json` emits the same facts for
the dashboard.

### Added — the hook itself (`install.sh`)
Writes `<run dir>/.ccloop/state.sh` as a one-line `exec` of `aitrader-state`,
mode 755. `bin/*` is already installed wholesale, so the script ships with it.

**Not added to the Makefile's `run-dir` target** — editing the Makefile is the
owner's call, so `make run-dir` will not create the hook until that line is
added by hand.

### Fixed — a silent hook is an undebuggable hook
The first version swallowed every exception and printed an empty block, which is
indistinguishable from "nothing to report". It hid a real bug for two runs:
`trigger_json` is a free-form column that has held both `{"value": x}` and a
bare scalar, and assuming the dict shape blanked the whole block. It now reads
whatever is actually there, and still degrades to an empty block on failure —
but says why on stderr.

### Verified — `tests/state_block.py`
17 checks, running the real script as a subprocess because that is how ccloop
runs it: the invalidation, objective, setup, horizon and unreadable-check flag
all appear; an empty store renders nothing at all rather than empty scaffolding;
a resolved thesis drops out; a nonexistent database exits 0 with an empty block;
and the whole thing stays under 1,600 characters.

## [1.59.0] — 2026-09-03 — a thesis that can die: the invalidation is captured at dispatch and checked mechanically

### Why
The agent asserts a thesis constantly and almost never records being wrong —
217 assertions against 11 such records on one node, with XRP restated across 61
entries while the position ran red. The prompt has asked for a pre-registered
`WRONG-IF:` invalidation at two separate steps for weeks; the live result is
**5 rows across both nodes, ~6 pre-registrations against ~13,000 fills.**

`docs/memory.md` already named the fix and deliberately deferred it: *"Layer 3's
dispatch-time capture (writing the expectation at order placement rather than
reconstructing it)… so V1 touches no order path and can never break an order."*
Reconstruction works on closed history and cannot work at all on a position
that is still open — which is the only time an invalidation is any use.

Two further things were inert. `positions_of_record` is PK'd on symbol and
upserted, so re-entering a name overwrites the previous thesis and closing the
position loses it. And `price_through` intentions were **evaluated by nothing**
— the string appears four times in the repo (the enum, a schema comment, a
docstring, and a note explaining it is not evaluated), because the journal MCP
has no feed.

### Added — `aitrader/thesis.py`
A three-valued evaluator over `{kind, params}` conditions, shaped after the
`intent` library so a later move onto that package is a persistence change
rather than a redesign. `counter`, `flag`, `line`, `all`, `any`, `manual`; six
comparison operators. Three deliberate departures, each paid for:

- **A missing input is `cannot_evaluate`, never a default.** intent's evaluator
  coerces an absent key to 0, which would make an absent price satisfy
  `price <= 47.80` and manufacture an invalidation out of a feed outage.
- **Three-valued throughout**, with Kleene composition, so "I could not tell"
  can never arrive as "your thesis is fine". A type mismatch is likewise
  `cannot_evaluate`: a quote that arrived as a string is a broken read, not an
  intact thesis.
- **A `line` kind.** A trendline's level moves with time, so it is interpolated
  from two points the agent chose and extended forward — which is what drawing
  one means. Arithmetic on its own inputs.

`normalize()` turns what the agent actually writes (a bare price) into a
condition, taking the DIRECTION from the order's own side: a long is wrong
below, a short above. That inversion is the only thing derived, and it is
arithmetic, not a view about the trade.

### Added — `theses` + `thesis_events` (`memory_db.py`)
Keyed on `client_tag`: one row per entry, immutable, surviving both re-entry and
the position closing. `thesis_events` carries `UNIQUE (thesis_id, kind, bar_t)`
so a given completed bar fires a given condition **at most once** — re-running
the evaluator converges instead of re-firing.

`setup` is the agent's own label, normalized mechanically only (casefold,
collapse non-alphanumerics). No fuzzy matching: deciding that `asc` means
`ascending` is a judgement and stays out of code. Evidence joins on
`client_tag`, never on the name, so a drifting vocabulary costs grouping and
never data. `setup_keys()` hands the agent back its own vocabulary with counts,
so reusing a key is cheaper than inventing one.

### Added — `thesis_check()` on the broker MCP
Evaluates every open thesis against the live tape and records what it saw. It
lives on the broker server because that is the only process holding a feed —
the reason `price_through` was never evaluated anywhere. Returns
`invalidated` / `objective_met` / `intact` / `cannot_evaluate`, and **reports
only**: it never exits a position, never places an order, and never decides
whether a fired level should be acted on.

`last_completed_bar()` will not treat a still-forming bar as a close. That is
the same fabrication class as pairing a live trade with a dailyBar that had not
rolled, which this project shipped once and had to fix.

### Changed — entry tools (`broker_server.py` 0.12.0 → 0.13.0)
`place_market_order`, `place_limit_order` and `place_bracket_order` accept
`invalidation`, `objective`, `setup` and `timeframe`, and record a thesis at
dispatch. **`place_bracket_order` defaults invalidation to your own `stop_loss`
and objective to your own `take_profit`** — a bracket therefore records where it
is wrong with no extra argument at all.

**Staged, deliberately.** This records what was given and surfaces what was
not; it cannot refuse an order. Omitting an invalidation returns one positive
line naming the field with a bare value — never a negative example, because a
weak model templates off the last example it saw. Making it mandatory waits on
measured compliance from both nodes, because a rejected argument has wedged the
local model in a retry loop before.

Naming a `setup` returns how that name has actually resolved. That is the whole
incentive to name one, and it costs nothing in the prompt.

### Verified
- `tests/thesis_eval.py` — 45 checks. The full truth table: six operators,
  dotted paths, line interpolation *and extension past the drawn segment*,
  undefined slope, all nine two-child Kleene combinations, and every route by
  which a missing or malformed input must fail to satisfy.
- `tests/thesis_lifecycle.py` — 24 checks, and the load-bearing one: a thesis is
  written here, then evaluated **from a separate python3 interpreter**, because
  the agent relays to a fresh session whenever context fills and restarts on
  every reboot. It survives, stays unmet at 188.40, reports `cannot_evaluate`
  rather than "fine" during a simulated feed outage, and fires at 181.05 with
  the causing price recorded. Re-running the same bar does not double-fire, a
  resolved thesis cannot be re-resolved, and an order that never filled lands in
  its own `unfilled` bucket rather than disappearing.

### Added — `memory_reconcile.settle_theses()`, wired into `bin/aitrader-memory`
The three outcomes only the ledger can see, settled in the timer because
encoding is not a decision the agent makes:

- **`unfilled`** — the order carrying the tag never produced a fill and has
  reached a terminal non-filled state. Counted, never hidden: six orders and
  zero fills on one name, while the journal booked it at 18.3% of equity, is
  exactly the blindness `unfilled_orders` was added for.
- **`closed`** — the position went flat after the thesis opened. Neither proven
  wrong nor reached; the agent exited on its own judgement, which is a
  legitimate and *different* outcome and is recorded as one.
- **`expired`** — past the horizon the agent itself wrote, still unresolved.

Idempotent like the rest of the reconciler: a second pass settles nothing new.
An episode that closed *before* a thesis opened does not settle it.

### Changed — the evaluator core moved into `thesis.check_open(broker, …)`
Parameterized by a broker object so the identical code can run from the MCP tool
the agent calls each cycle and from an always-on connection later. `now` is a
parameter rather than a wall-clock read: which bars count as CLOSED depends on
it, so a run must be reproducible.

`parse_asset_type` moved from `broker_server.py` into `aitrader/asset_types.py`,
where it belongs now that more than one caller needs it.

### Two bugs the tests caught before they shipped
- **An unreadable invalidation could be rescued by a readable objective.** The
  original control flow reported `intact` when the invalidation returned
  `cannot_evaluate` but the objective merely wasn't met — an unchecked stop
  reported as fine, which is the precise failure this layer exists to prevent.
  Failure is now decided first and on its own.
- **`parse_asset_type` did not exist where the evaluator imported it from**, so
  every check would have returned `cannot_evaluate` in production while looking
  healthy in isolation.

### Not done yet
Sleep-time evaluation still has no runner — the agent's own `thesis_check` call
each cycle is the only thing driving it, so a level that breaks mid-sleep is
seen on the next wake at the wake price rather than at the breach. `check_open`
is now shaped to be driven by a timer or the dashboard API; neither is wired.

## [1.58.0] — 2026-09-03 — the entry tool hands back your own record

### Why
The prompt has required a history check before any entry for weeks: its own
lettered sub-step, `transactions_read` then `recall`, a forced artifact, and an
explicit "= step-4 failure" clause. Measured over 40 cycles:

| agent | `place_*` calls | `transactions_read` | `recall` |
|---|---|---|---|
| atrader | 24 | **1** | **0** |
| itrader | 19 | 8 | 8 |

Twenty-four orders, one history check. The obligation does not bind on the
local model, and there is no wording left to try — the prompt is at 39,984 of
its 40,000-character ceiling with every step-4 letter used.

What it costs is churn, and churn is the most expensive measured failure in the
ledger: NVDA four buys and two sells inside seven days, AMD three and two, and
51 of 78 fills collapsed into a single complex over three weeks. A crypto
round-trip is 25bp. The account has also exited a name and re-entered it $5
higher after watching its own identified leader run.

A fact the agent has to go and fetch is a fact it can skip. A fact that arrives
in the result of the call it is already making cannot be. Every constitution
clause this project has ever retired was retired the same way — by the fact
moving into a tool result.

### Added — `aitrader/own_record.py`
`for_symbol()` assembles, for one name: its fills over a 7-day window (time,
side, qty, price, and the first line of the recorded reason), buy/sell counts,
the last fill on each side, and the settled all-time counters from `memory.db`
(episodes, wins, losses, stopped_out, unfilled_orders, realized P&L).

Plus one arithmetic statement: the price of the order being placed against the
last price actually traded on the *other* side, as a percentage. Buying back
above your own exit is sometimes exactly right — the number is stated, never
judged.

`attach()` folds that onto a placed order's result and **never raises**: an
order that reached the broker must not come back as an error because a history
lookup failed. A lookup that could not run reports `unavailable` rather than an
empty record, because "no rows" and "could not read" must never look alike.

### Changed — `broker_server.py` (0.12.0 → 0.13.0)
`place_market_order`, `place_limit_order` and `place_bracket_order` now return
`own_record` alongside the order. The lookup runs **after** the order is away.

It decides nothing. No threshold, no score, no opinion on whether a re-entry is
wise, and nothing that can refuse or resize an order — the same posture as the
transactions ledger it reads: surface, never gate.

`reason` is shown but never matched against. It holds either the sync's factual
exit label or the agent's own free prose, and substring-matching that field once
read *"EXIT on falsified mechanism, NOT on the stop"* as a stop-out and
misclassified 26 of 29 episodes.

### Verified — `tests/own_record.py`
Eighteen checks against real sqlite stores built in a temp dir and written
through the package's own writers. Covers the churn case exactly: bought at
189.50, stopped out at 182.10, buying back at 191.00 → the re-entry is compared
against the **sell**, at +4.89%. Also: the 7-day window excludes a 30-day-old
fill, other symbols are excluded, a sell flips the comparison to the last buy, a
never-traded name returns `fill_count: 0` with no invented comparison and an
explicit `null` settled record, a closed connection reports `unavailable` and
does **not** claim zero fills, and `attach()` survives a garbage symbol and a
non-dict result.

## [1.57.3] — 2026-08-07 — pin mcp<2: a routine install took every tool away

### Why
`clyde mcp list` on atrader after a plain `./install.sh`:

    broker:    ✘ Failed to connect — -32000: MCP error -32000: Connection closed
    scheduler: ✘ Failed to connect — -32000: MCP error -32000: Connection closed
    journal:   ✘ Failed to connect — -32000: MCP error -32000: Connection closed

Running the server by hand gives the real reason:

    from mcp.server.fastmcp import FastMCP
    ModuleNotFoundError: No module named 'mcp.server.fastmcp'

The MCP SDK's **2.0.0** removed `mcp.server.fastmcp` — `FastMCP` became
`mcp.server.mcpserver.MCPServer`, with no compatibility alias. Our dependency
was `mcp>=1.2.0` (no upper bound) and install.sh installs with
`--force-reinstall`, so the next install after 2.0.0 shipped pulled it in and
broke all three servers at import. atrader now has mcp 2.0.0; itrader is still
on 1.28.1 and unaffected — until its next install.

This is the worst shape of failure the runtime has: the agent still launches,
the harness reports only "Connection closed", and the agent comes up with NO
broker, NO scheduler and NO journal.

### What
- `pyproject.toml`: `mcp>=1.2.0` → `mcp>=1.2.0,<2`, with the reason inline.
  Lift the cap only together with a port of `aitrader/mcp/*_server.py` to the
  2.0 API.
- `aitrader/mcp/__init__.py`: import-time check for `mcp.server.fastmcp`,
  raising an ImportError that names the installed SDK version and the fix,
  instead of a bare ModuleNotFoundError three frames into a server module.
  It fires for all three servers from one place.

Recovery on a node already carrying 2.0.0: re-run `./install.sh` (the pin
downgrades it under `--force-reinstall`), or
`pip install --user --break-system-packages 'mcp<2'`.

## [1.57.2] — 2026-08-07 — the Sell button: a protected position couldn't be closed

### Why
Clicking Sell on atrader's dashboard returned a bare `500 Internal Server
Error`. The service journal held the real cause:

    POST /sell?symbol=DOT%2FUSD HTTP/1.1" 500 Internal Server Error
    alpaca.common.exceptions.APIError: {"available":"0",
      "balance":"24969.999999999","code":40310000,
      "message":"insufficient balance for DOT (requested: 24969.999999999,
      available: 0)","symbol":"USD"}

Alpaca reserves a position's qty against its own resting orders. DOT/USD held
24,969.999999999 units and carried a protective stop-limit for exactly that
size (`entry_dot_20260803_1_sl`), so `available` was 0 and `DELETE
/v2/positions` refused the close. The qty was never missing — it was held by
the very order the close would have retired. Since 1.55.0 every crypto entry
gets a stop attached on fill, so this is the NORMAL state of a protected
position: the Sell button could not close anything the agent had protected,
which is nearly everything.

Two separate defects: the venue-bookkeeping rejection itself, and the fact
that a broker refusal surfaced as a server fault with its only explanation in
a journal the operator can't see from the browser.

### What
- `AlpacaBroker.close_position` (0.7.1 → 0.7.2): on a 40310000 rejection,
  cancel the symbol's open orders (`get_open_orders_for_symbol` +
  `cancel_order`, which already waits for terminal status) and retry the close,
  up to 3 attempts a second apart — the venue can lag a beat releasing the
  reserve. Mechanical only, and only for this code: the caller asked to
  flatten, which makes those orders moot either way, and any other `APIError`
  propagates untouched. Fixes the agent's `close_position` MCP tool on the same
  path, not just the dashboard.
- `is_insufficient_balance(exc)` — new module helper. Matches the numeric code
  first, message text second. `APIError.code` is a lazy property that
  json-parses the raw body on access, so it RAISES rather than returning None
  when the body isn't JSON; hence a guarded call, not `getattr(exc, "code", None)`.
- `api.py` (0.7.1 → 0.7.2): `/sell` and `/cancel/{id}` catch broker exceptions
  and return **502 with the broker's own words** as the body, instead of an
  unhandled 500 whose detail existed only in the service journal.
- `ui/src/api.ts` (ui 1.6.2 → 1.6.3): `sellPosition` reads the error body and
  throws it, matching what `cancelOrder` already did — so the alert says
  "insufficient balance for DOT…", not "500 Internal Server Error".
- New `tests/close_held_position.py`. Read-only by default: checks the
  classifier against the captured 40310000 payload, then prints every open
  position with its resting orders and whether a close would currently be
  rejected. `--close SYMBOL` runs the real close (it flattens the position).
  Confirmed live on atrader before the fix: DOT/USD, 1 order reserving the full
  24,969.999999999 → WOULD REJECT.

## [1.57.1] — 2026-07-27 — the tape is real: Algo Trader Plus, everything on SIP

### Why
The account moved to Alpaca Algo Trader Plus, so real-time SIP is now entitled.
That collapses a compromise the whole data layer was built around. Since 1.20.1
live quotes and bars ran on `iex` (real-time but a single exchange, ~4% of
consolidated volume) and since 1.37.3 the survey CSVs ran on `delayed_sip`
(100% of volume, 15 minutes stale) — because no free feed was both complete and
current. Real-time SIP is both, so it strictly dominates each of them and both
settings collapse onto one feed.

Verified live before changing anything, because the failure modes here are
silent: `survey-prev-session-liquidity-columns` records this account returning
IEX's numbers under `feed=sip` rather than erroring, and on the free tier SIP
bars go ~15 min stale with no error raised. `tests/feed_entitlement.py` (new)
compares all three feeds against live credentials and fails the silent-fallback
case. Result at 16:21 UTC: SIP entitled, distinct from IEX, latest-trade age
0.0 min vs delayed_sip's 15.0 min, prior-session volume AAPL 47.7M vs 1.77M
(26.9x), NVDA 26.0x, SPY 29.3x.

### What
- `config.alpaca_data_feed` `iex` -> `sip`; `config.alpaca_survey_feed`
  `delayed_sip` -> `sip`. Both knobs kept separate so a plan downgrade can put
  breadth back on `delayed_sip` without dragging live quotes off real-time.
- `AlpacaBroker.__init__` default `data_feed` `iex` -> `sip`.
- New `tests/feed_entitlement.py` — the entitlement harness described above. It
  calls the SDK directly rather than `get_stock_snapshots`, whose `resolve_feed`
  swallows a 403 and falls back, masking exactly what the test is checking.
- Comments corrected in `brokers/alpaca.py`, `config.py`, `mcp/broker_server.py`
  and `docs/broker-data-feed.md`, all of which described the free-tier world.

### Note
Real-time SIP also retires the `delayed_sip` trap where `dailyBar` did not roll
to today until ~15 minutes into the session (1.50.0). Pre-market blankness is
unchanged and correct — before the open there is no today-bar on any feed at
any price, which is what `prev_volume`/`prev_notional` exist to cover.

Per-node `~/.config/aitrader/settings.toml` may still pin the old values; these
are DEFAULTS only. Check each node before assuming the change took.

## [1.57.0] — 2026-07-26 — level-set: the harness records, the tape gets horizons, the prompt shrinks

### Why
Two problems with one root, both measured. The deployed prompt had grown
10,676 -> 39,976 chars against a hard 40,000 ceiling (enforcement clauses 0 -> 22),
and the agent tunnel-visioned on one sector for three weeks. §2's escape hatch
("put it in the prompt instead") was never budgeted, so decision logic migrated
from Python into prose and the prompt became the agent's dominant task: on a
Sunday with every market shut it produced a flawless cycle with zero insight,
then found the tape's largest dislocation in three minutes when a human
interrupted it. Reviewed by GPT-5.6 and Fable-5; the second round got the full
40-record incident ledger after the first, lacking it, recommended re-opening a
failure this project had already paid for. Details: memory
`constitution-level-set-gpt-fable-review`.

### Added — mechanical cycle ledger (`aitrader/cycle_{db,ledger}.py`)
- Reads the run dir's Claude Code transcripts READ-ONLY, writes `cycles.db`:
  one row per wake (bounded by a RETURNED wait, the constitution's own
  definition) plus one row per tool call with the values it returned — snapshot
  paths and counts, movers, order results, `waited_seconds`, the journal row id
  that joins a cycle to its entry, and the exact search queries run.
- `bin/aitrader-cycle-ledger` + `aitrader-cycle-ledger.{service,timer}` (5 min,
  `Persistent=true`). Idempotent and resumable: re-reading converges, and a
  partially-read session resumes at the ordinal it stopped on.
- Verified against 87 real sessions / 8,835 tool calls / 655 cycles; an
  incrementally-built ledger is byte-identical to a single-pass build.

### Added — universe multi-horizon facts (`aitrader/universe_stats.py`)
- ret1/ret5/ret20/ret63/ret252, Wilder ATR%, 52-week range position, drawdown
  from the 52-week high, sector/industry — computed daily from **split-adjusted**
  bars, joined onto the survey CSV, rankable by `rank_instruments` like any other
  column. `bin/aitrader-universe` + a daily post-close timer.
- Why: every previous survey column described ONE session, so the only question
  the survey could ask was "what jumped today" — on ~13k names always won by
  reverse-split artifacts (+9383%, +2761%). Measured: an actionable verdict in
  26 of 312 survey rows (8.3%). Adjusted bars remove the artifacts at the source.
- Arithmetic verified against an independent scan over the same real bars (28
  figures across 7 instruments, exact). Horizons with too little history return
  blank rather than a short-window number dressed up as a long one.

### Added — cycle validator (`aitrader/cycle_validate.py`)
- Event-fact checks only: READY first, reconcile reads, 2xT ranking calls,
  `journal_write` exactly once, a wait that RETURNED, `client_tag` on every order.
  Explicitly never validates cognition, and gates nothing — surface, never gate.
- Emits one POSITIVE next-action line for the harness hook (never a negative
  example — weak models template off the last example they see).
- Backtested over 655 real cycles: independently reproduces three separately
  hand-diagnosed incidents (missing `journal_write`, announced-but-uncalled
  waits, and the single-floorless-ranking-call miss).

### Changed — survey works on a shut tape (`broker_server.py`)
- `get_all_snapshots` snapshotted only types that were OPEN, so whenever every
  class was shut it returned `{}` — no rows, no paths, nothing to rank — and the
  only remaining candidate source was a web search, which returns what it is
  asked about. **9% of cycles had zero breadth input.** It now snapshots every
  supported type and labels each `tradeable_now` / `session_date` / `fresh_today`,
  so a closed venue's last completed session is usable and never reads as live.

### Changed — `prompts/constitution.md` (39,976 -> 39,963 chars)
- **Step 6 no longer reproduces the cycle's artifacts.** The journal now carries
  reasoning only; the harness attaches the mechanical record. This was both an
  attention tax and the journal-poisoning engine (217 thesis assertions against
  11 records of being wrong). The in-cycle tables in steps 3/4 are UNCHANGED and
  explicitly protected — that first transcription is the anti-confabulation
  mechanism.
- **News moved after the survey** (2A -> 3A; order is now 0,1,2,3,3A,4,5,6,7), so
  the tape names the subjects and the news explains them, not the reverse.
- Step 3 surveys every type WITH DATA rather than every OPEN type.
- Momentum advocacy cut ("chase the runner", "the missed run is the expensive
  one") — a directional opinion the house is not entitled to hold. Both teeth
  kept: the FAILED-move rejection and "it already moved is not a number".

### Changed — fuses ratified (`CLAUDE.md` §3, `aitrader/fuses.py`, `BRIEF.md` §6)
- §3 said "paper-only enforcement ONLY" while the prompt carried four fuses. The
  three added from live near-misses (no broker liquidation, no naked position
  into a wait, cadence floors) are now named in §3 with their reasons. Only
  paper-only is enforced in code; that asymmetry is stated rather than implied,
  and migrating the others to the validator is recorded as open work.

## [1.56.2] — 2026-07-26 — packaging: the memory timer reaches a fresh clone (README + uninstall)

### Why
1.56.0 wired the new units into `install.sh` and the Makefile but not into the
two surfaces a stranger actually meets: the README they follow, and the
uninstaller they trust to leave nothing behind. A clone-and-install user would
have had a memory timer nobody told them to enable, and `./uninstall.sh` would
have left `aitrader-memory.service` and `.timer` on disk **still enabled**.

### Changed — `README.md`
- New **Memory** row in the component table.
- `aitrader-memory.timer` added to all three `systemctl --user enable --now`
  lines (quick start, IBKR path, and the manual-install section).
- `journalctl --user -u aitrader-memory -f` in the ops/logs block.
- Layout section names the memory timer and reconciler.

### Changed — `uninstall.sh`
- `aitrader-memory.service` / `.timer` added to `UNITS`, so they are disabled and
  removed like every other unit.
- `aitrader-memory` added to the CLI removal list.
- `--purge` banner now says it deletes `journal.db + memory.db`, not just the
  journal.

### Verified for a fresh clone
- Every unit in `systemd/` is now covered by `install.sh`, `uninstall.sh` and the
  Makefile, with the two enableable timers named in the README — parity with the
  snapshot timer.
- **The reconciler survives day one**: run against a newly created, empty
  `journal.db` it exits 0 and reports `0 symbols · 0 fills · 0 episodes`, rather
  than erroring on a database with nothing in it.

### Also fixed — the five report units had the same defect
`aitrader-report@.service` and its four instance timers were installed by
`install.sh` and the Makefile but **absent from `uninstall.sh`'s `UNITS`**, so an
uninstall left all five behind and still enabled. Pre-existing, found by the
coverage audit, fixed in the same pass on the owner's say-so.

`aitrader-report@.service` is a systemd TEMPLATE — it cannot be disabled (only
its instances can), so the `disable --now` fails harmlessly for it while the `rm`
still removes the file. Noted in a comment above `UNITS` so the next person does
not "fix" the apparent error.

**Audit now clean: all 13 units in `systemd/` are covered by `install.sh`,
`uninstall.sh` and the Makefile — zero gaps.** That check is worth re-running
whenever a unit is added; it is what caught both of these.

## [1.56.1] — 2026-07-26 — seed `CCMEMORY_MCP_SETTLE_SECONDS=12` so the first tool call of a session stops missing

### Why
The first call of an atrader session keeps failing with "No such tool available"
for a CORRECT tool name — the MCP servers are still connecting, so their tools
are not in the model's tool list yet
(`mcp-startup-race-no-such-tool-available`). Live example this session:
`mcp__ccmemory__memory_list` missing on the first turn, self-recovering later.

It bites the FAST model hardest, which is why itrader has never shown it: opus
spends 10–60 s thinking before its first tool call and the servers finish
underneath it, while the local model emits a call in about a second and loses
the race. Same race on both nodes; only one is quick enough to lose.

ccenv now supports an opt-in SessionStart stall
(`CCMEMORY_MCP_SETTLE_SECONDS`), which is the only lever available: no hook can
*gate* on MCP status — SessionStart completes before the init event that reports
`mcp_servers`, and there is no post-connect hook phase — so wall-clock is it.

### Changed — `install.sh`, `Makefile` (`run-dir`)
Both run-dir seeders now `setdefault` `CCMEMORY_MCP_SETTLE_SECONDS=12` alongside
the existing `CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0` in
`<run dir>/.claude/settings.json`. `setdefault`, so an operator's own value is
never overwritten and existing installs self-heal on re-run.

12 s sits well under Claude Code's 60 s hook timeout — a hook that times out is
killed and takes ccmemory's protocol injection with it. The stall applies only
to a `startup`/`resume` session (a fresh process with servers still connecting);
`compact` and `clear` reuse a live process and never stall.

## [1.56.0] — 2026-07-26 — memory: the agent gets a settled record, so a claim can turn out to be wrong

### Why
Thirty-plus sessions produced no forward thinking because nothing in the stack
could hold a belief that later failed. Measured on the live nodes:

| | atrader | itrader |
|---|---|---|
| journal corpus | 569 KB / 432 entries | 2.5 MB / 645 entries |
| entries asserting a thesis or expectation | 217 | 389 |
| entries recording one was **wrong** | **11** | **35** |
| `positions_of_record` rows | 4 (73 symbols traded) | 25 |

The agents search the journal constantly — that is the problem, not its absence.
Step 6 requires reproducing every artifact in full, so each cycle restates the
last cycle's thesis and one belief becomes dozens of documents. XRP appears in
**61 atrader entries** restating "very strong momentum" while the position ran
5,270 → 25,226 units and then red. A search returns twenty hits that agree
*because they are copies of each other*. The store cannot distinguish **"I
believed X five times" from "X was true five times"** — which is exactly the
poisoning of new decisions by old entries that the owner observed.

ccprospect was the only component that ever settled a forward claim (60
contracts, 14 hit / 9 miss) and it was deleted in 1.54.0 in favour of a design
that had not been built. This builds it.

### Added — `aitrader/memory_db.py` 0.1.0, `aitrader/memory_reconcile.py` 0.1.0
A `memory.db` beside `journal.db` (`settings.memory_db`), rebuildable by replay
from the fills ledger — a separate file so dropping it never risks the diary and
the reconciler never writes a database the journal MCP and API hold open.
Ported from `/src/wowbot/docs/memory.md` Layers 2–5: entity-keyed upserted
stores, `scope_key` retrieval, evidence rows instead of a mutable confidence
number, invalidate-don't-delete, hard injection caps.

- **episodes** — round trips replayed from signed fills; the unit
  `positions_of_record` cannot express, being PK'd on symbol and upserted.
- **decisions** — one per episode-opening entry with a **code-derived** `expected`
  block. The agent's `WRONG-IF:` / `WORTH:` prose is joined when present as an
  *enrichment, never a dependency*: 5 rows across both nodes carry those tags, so
  a design needing them would score nothing.
- **decision_evidence** — one row per fill that bore on a decision.
- **lessons + lesson_evidence** — the ONLY model-authored table, behind a
  code-enforced creation gate, `score = supports − 2×contradicts`, lifecycle
  candidate → tentative → active → retired|invalidated.
- **intentions** — forward claims with a trigger and `max_fires=3`.
- **recalls** — injection ledger: what was in context when it did that.

Staleness is **time + re-verification only** (retire at 14 days unobserved,
re-verify at 10 uses / 7 days). wowbot retires on a server epoch and level bands;
markets have neither, and a regime term computed in code would be an opinion
living exactly where §2 forbids one.

§2 line held throughout: code counts, folds, retires and surfaces. A decision's
terminal status names **which observable ended it** — `failed` = the agent's own
invalidation fired, `succeeded` = closed in profit with the stop untouched,
`abandoned` = exited before invalidation — never whether the idea had merit.
Nothing here ranks an instrument or can refuse an order.

### Added — `bin/aitrader-memory` + `systemd/aitrader-memory.{service,timer}`
Oneshot every 15 min, `Persistent=true`, modelled on the snapshot recorder.
**Outside the agent loop on purpose**: the record must settle whether or not the
agent wakes, and must be something the model cannot skip or malform. It reads
`journal.db` read-only, touches no broker, needs no client id.

### Added — `aitrader/mcp/journal_server.py` (0.2.2 → 0.3.0)
`recall(symbol)` — counters, past decisions with expectation and verdict, scoped
lessons with their support/contradiction counts, live intentions. Capped at 8
items. This is what replaces a journal search that returns twenty copies of one
opinion. Plus `lesson_write`, `intend`, `intentions_due`.

### Changed — `prompts/constitution.md` (39,302 → 39,976 characters)
Four hooks, each its own step obligation with a written artifact
(`constitution-enforce-via-step-not-column` — a buried mention gets ignored):
step 1 reads `intentions_due()`; **step 4(e) calls `recall(symbol)` beside the
`transactions_read` it already mandates** (the cheapest hook in the loop — that
step already fires per-symbol before any entry); step 6 may file one
`lesson_write`; step 7 files an `intend` before waiting.

Paid for by cutting two restatements, with owner sign-off: the retry-burst rule
stated twice near-verbatim (the copy in Placing an Order step 3 survives), and
the "stop 386 (pending cancel)" anecdote whose rule is stated in full immediately
above it. Backup `constitution.md.backup-20260726-prememory`; reviewed by
gpt-5.6-sol. **24 characters remain under the 40,000 ceiling** — the next
addition requires a real cut, not a trim.

### Verification — real ledgers, both nodes, no mocks
Rebuilt against copies of atrader's and itrader's live journals:

| | atrader | itrader |
|---|---|---|
| fills → episodes | 735 → 130 (7 open, 28 dust-closed) | 93 → 29 (1 open) |
| decisions settled | 123 | 28 |
| succeeded / failed / abandoned | 29 / 53 / 41 | 4 / 7 / 17 |

**151 settled decisions**, against 46 journal entries across both nodes that even
mentioned a claim being wrong. Reruns are byte-identical in row counts
(idempotent). XRP now reads: `episodes 3 · wins 0 · losses 3 · stopped_out 2 ·
unfilled_orders 5 · realized −1373.19`, with three decision verdicts — one line
against 61 journal entries.

Four defects found by testing rather than by reading:
- **`transactions.reason` is not a label.** It holds the sync's factual exit label
  *or* the agent's free prose. A substring match for `stop` read *"EXIT on
  falsified mechanism, NOT on the stop"* as a stop-out and recorded the exact
  opposite — **26 of itrader's 29 episodes misclassified**. Now matched exactly
  against `STOP_LABELS` plus the structural `sl_` / `_sl` order-ref check.
- **Dust closes crypto positions.** Fees come out of the asset, so exact-zero
  would leave every crypto episode open forever; `DUST_FRACTION = 0.01` of the
  episode's own peak counts as flat, and dust closures are counted and reported
  (28 of 130) rather than silently folded in.
- **A settled decision appears in EVERY later recall**, so "file a lesson when
  recall shows a settled decision" would fire every cycle forever (gpt-5.6-sol).
  Fixed in the GATE, not the prompt: a second lesson citing exactly the same
  decisions on the same scope is refused.
- **The same held-off condition qualifies every cycle**, flooding duplicate
  intentions that each get their own 3 fires. `intention_add` now returns the
  identical live row instead of duplicating.

### Not done here
Deploy (owner-run). Dispatch-time expectation capture — writing the invalidation
when the order is placed rather than reconstructing it from the stop that fired —
is deliberately out so V1 touches no order path; the reconciler version works on
all of history, which a dispatch hook never could. **The `Makefile`'s unit list
still needs `aitrader-memory.{service,timer}` adding** — not edited here, per the
standing rule that the Makefile is never touched unbidden.

## [1.55.2] — 2026-07-26 — the crypto bracket's take-profit notice told the agent to do something the broker rejects; the stop leg was untagged

### Why
First production use of the fixed call, on atrader — `AAVE/USD`, 200 units, entry
filled at 96.57, protective stop on at 95. The wash-trade problem is solved: the
stop attached with no rejection, which is what the whole 1.55.0 change was for.
Two things the live output showed that the tests did not.

**1. The take-profit notice was unactionable.** It ended "place it yourself if
you want one." Checked against the broker a minute later:

```
AAVE/USD  qty 199.759999999  qty_available 0
sell stop_limit 199.759999999 @ 95 / 94.525  status new
```

`qty_available` is **0** — the resting stop holds every unit. A take-profit is
not merely inadvisable, it is REJECTED for insufficient quantity until the stop
gives units back. The tool invited the agent to attempt something the venue
refuses, which is the same false-success family as everything else this incident
surfaced.

**2. The stop leg carried no `client_tag`.** It came back with a broker UUID in
`order_ref` (`62c5f704…`), not a tag derived from the entry's `buy_aave_1`, so
the protective order cannot be joined to the intent that created it. That is one
mechanism behind the ledger's join rate: on atrader only **112 of 724** fills
have an `order_ref` matching a recorded `client_tag`.

### Changed — `aitrader/brokers/alpaca.py` (0.7.0 → 0.7.1)
- **The take-profit notice now states the constraint and the procedure**: the
  stop holds the full position, `qty_available` is 0, so any target is rejected
  as things stand; to take profit on part of it, `modify_order` the stop DOWN to
  the qty you want left protected, then place a limit for exactly the units that
  frees — and reducing the stop leaves that slice unprotected. The notice names
  the stop's order id so the agent has the argument in hand. It does NOT choose
  how much to free: that is a sizing decision and stays with the caller.
- **Separate notice when no stop is resting** — units are free in that case, and
  the old text's premise (a stop contending for the same units) is simply false.
  It now says to place the protective stop first.
- **The stop leg is tagged** `f"{client_tag}_sl"`, with the retry using `_sl2` —
  a `client_order_id` the broker has already seen is rejected as a duplicate.

### Correction to 1.55.0's verification
"The stop attached 184 ms after the entry filled" is true of that test and not of
the call in general. That entry was priced marketable and filled instantly. Here
the limit rested ~85 s before filling and the stop went on ~2 s later — the gap
is bounded by `wait_for_fill`'s **poll interval**, not by 184 ms. The claim that
generalizes is that no wash-trade rejection occurs, which both runs show.

## [1.55.1] — 2026-07-26 — the constitution finally points at `place_bracket_order` for a crypto entry

### Why
The wash-trade rejection has had a working answer in this codebase the whole
time; the agent was never told. `place_bracket_order` appeared in the prompt
exactly once — a bare signature in the parameter list, no guidance — while the
Stop/protection section taught entry-then-stop, which is the ordering the venue
refuses on crypto. A model that reached for the bracket call was using general
trading knowledge, not this prompt. Both of its paths are now live-verified
(1.55.0), so the prompt can point at it without recommending an unproven branch.

### Changed — `prompts/constitution.md` (38,574 → 39,302 characters)
One bullet added to **Stop / protection mechanics**, beside the existing crypto
bullet: a new crypto position from flat goes through `place_bracket_order`
(`limit_price` = entry, `stop_loss` = stop), which places the entry, waits for
the fill, THEN places the stop. It also states the three things the agent must
not get wrong about the call: crypto has no take-profit leg (`take_profit` comes
back reported NOT placed), the call blocks up to 300 s and returns a `notice`
instead of raising — **wait for it, do not retry** — and `stop_order_id: null`
after a filled entry means NAKED.

Reviewed per `[[constitution-edit-protocol]]` (backup
`constitution.md.backup-20260726-prebracket`, review by gpt-5.6-sol). Two fixes
came out of that review and one out of checking its draft against the source:
- **Scoped to "a new position from flat."** The first draft read as though any
  crypto stop conflicts with any working order, which would have discouraged
  adding a stop to an already-open position.
- **"Wait for it, do not retry"** made explicit. A 300-second blocking call is
  otherwise indistinguishable from a hang to an agent whose failure mode on this
  exact call was a six-order retry burst.
- **`entry_filled: false` does NOT mean nothing is resting.** Both the draft and
  the reviewer's replacement asserted "no order remains"; the code has a branch
  where the cancel itself fails and the entry stays WORKING (`entry_cancelled:
  false`). The bullet now sends the agent to the `notice` for that case rather
  than promising a clean slate.

Headroom against the hard 40,000-CHARACTER ceiling
(`[[constitution-40k-char-limit]]`, `wc -m` not `wc -c`) is now **698
characters**. The next addition to this prompt almost certainly has to remove
something.

### Not done here
Deploy. The constitution is a build-time artifact — `make const` / install is the
owner's to run.

## [1.55.0] — 2026-07-25 — `place_bracket_order` stops lying on crypto: honored `limit_price`, reported-not-placed `take_profit`, no exception on a no-fill

### Why
The wash-trade rejection that left a WIF position unprotectable all day
(`code 40310000, "potential wash trade detected. use complex orders"`, three
times) already has a correct answer in this codebase: `place_bracket_order`
sequences the legs — entry, wait for the fill, THEN the stop — so a resting stop
never coexists with its own working entry. The agent has never been pointed at
it, and the constitution mentions it once, in a bare signature list.

But before pointing anything at it, the crypto path had to stop lying. Parameter
usage inside `_place_crypto_bracket` was:

```
take_profit        referenced 1x   <- the signature line, and nowhere else
limit_price        referenced 1x   <- the signature line, and nowhere else
stop_loss          referenced 4x
```

A caller passing `take_profit=0.17` believed it had a resting target. It had
none. A caller passing `limit_price=0.1582` believed it was entering on a limit
and got a **market** order — on a venue thin enough that $5k orders failed to
clear all day. That is the same defect class as everything else this incident
surfaced: code reporting success for something that did not happen.

### Changed — `aitrader/brokers/alpaca.py` (0.6.1 → 0.7.0)
- **`limit_price` is honored.** Present → `place_limit_order` for the entry;
  absent → market, as before. No more silent market entries.
- **`take_profit` is reported, not silently dropped.** It still isn't placed —
  crypto has no native OCO here, so a second full-size resting exit contends
  with the protective stop for the same units, and the stop is the leg that has
  to survive. The requested target now comes back in `notice` as NOT placed.
- **No exception on a non-fill.** `raise RuntimeError(...)` became a structured
  return: `entry_filled: false`, `entry_cancelled: true|false`, `stop_order_id:
  null`, plus a `notice`. A raised error reads to this agent as a tool failure
  and invites a retry burst — six of those happened today. If the cancel ITSELF
  fails, the notice says the entry is still working and must be cancelled by
  hand, instead of the old code swallowing it in `except: pass`.
- **Every leg's fate is in the return:** `entry_order_id`, `entry_type`,
  `entry_filled`, `stop_order_id`, `stop_qty`, `take_profit_order_id`.
  `stop_order_id: null` on a filled entry means NAKED and the notice says so —
  previously a failed stop was swallowed and only an absent id hinted at it.
- **Protective side is computed, not hardcoded.** Was always `"sell"`; a short
  entry now gets a `buy` stop.
- **Crypto rounding bug fixed in the same path** (found by the control-flow test,
  not by reading): the stop's limit used `pround(x, 2)`. On a $0.153 pair that
  turns 0.152235 into **0.15** — a 2% gap below the trigger — and a sub-penny
  coin's into **0.00**. Now `round_price(..., symbol)` (8dp crypto, 2dp stock).
  Same 2-decimal crypto rounding as `[[modify-order-crypto-rounding-churn]]`,
  still living in this function.
- The STOCK path is unchanged: Alpaca's native OCO bracket already places all
  three legs and honors both prices.

### Changed — `aitrader/mcp/broker_server.py` (0.11.1 → 0.12.0)
`place_bracket_order`'s docstring now states when to reach for it (a venue that
refuses a resting stop while your entry works), that crypto places two legs not
three, that it does not raise on a no-fill, and that `stop_order_id: null` after
a filled entry means the position is naked.

### Verification
Control-flow test against the real function source (extracted and exec'd; the
alpaca SDK isn't installed on the build box), broker methods stubbed to record
call order — no market data involved, nothing touching a broker. Five paths:
limit entry → fill → stop placed with the TP reported unplaced; no `limit_price`
→ market entry → no fill → cancelled with `entry_filled: false`; fill with the
stop rejected on both attempts → `stop_order_id: null` + UNPROTECTED notice; no
fill where the cancel also fails → `entry_cancelled: false` + "still working"
notice; short entry → `buy` stop with the limit above the trigger. Both modules
byte-compile. Method note: the crypto rounding bug above was found BY this test,
not by reading the diff — extract the source, exec it with its helpers, stub the
broker methods to record call order. Signatures of every method it calls were
then checked against the real definitions, since hand-written stubs will happily
pass while production throws `TypeError`.

**LIVE-VERIFIED on the fill path**, 2026-07-26 03:33 UTC, BTC/USD paper, driver
0.7.0 loaded from `/src` via `PYTHONPATH` (not the installed package):

```
03:33:03.574  buy  0.001      limit       -> FILLED 0.001     @ 64539.23   TEST_bracket_260726
03:33:03.758  sell 0.0009978  stop_limit  -> resting `new` at the broker
03:33:25.654  sell 0.0009978  market      -> FILLED 0.0009978 @ 64478.218  (unwind)
```

What that settles, as observation rather than inference:
- `entry_type: "limit"` — the entry honored `limit_price` instead of silently
  becoming a market order.
- **The stop attached 184 ms after the entry filled, with NO wash-trade
  rejection.** That is the whole reason to prefer this call over entry-then-stop,
  and it is now measured.
- `stop_qty: 0.0009978`, not the requested `0.001` — the crypto fee came out of
  the asset and the code stopped the REAL position qty. Had it used the requested
  figure the stop would have been rejected for insufficient quantity, so that
  `get_position` adjustment is load-bearing, not decoration.
- `take_profit_order_id: null` plus the notice naming why.

BTC was chosen over AVAX (already held — a second stop would contend for the same
units) and over WIF (does not fill, so only the timeout branch would run). Test
position fully unwound: stop cancelled, position closed, ~6 cents realized on a
22-second hold. Account left as found.

**LIVE-VERIFIED on the timeout branch**, 2026-07-26 13:27:54 UTC, BTC/USD paper,
same driver 0.7.0 from `/src`. BTC last was 64,415.59; the entry went in as a
`buy 0.001 @ 57,974.03` limit — 10% under the market, so it could not fill —
with `stop_loss=56,685.72` and `take_profit=67,636.37` both requested:

```
13:27:54.855  buy 0.001 limit 57974.03  -> rested `new`, filled_qty 0
13:32:55.426  call returns, elapsed 300.6s
              status `canceled` at the broker, filled_qty 0, order_ref TEST_timeout_260726
```

```json
{"entry_filled": false, "entry_cancelled": true,
 "stop_order_id": null, "take_profit_order_id": null,
 "notice": "entry did not fill within 300s and was cancelled — no position
            was opened and no stop was placed"}
```

What that settles, as observation:
- The wait is the real 300s and it returns on its own — 300.6 s wall clock, no
  hang, no exception. The agent gets a value back, not a tool failure.
- The entry was **actually cancelled at the broker**, not merely reported so:
  terminal status `canceled`, and open orders came back empty afterwards.
- **No position and no orphan.** Positions empty before and after; nothing
  resting. `stop_order_id: null` here means no stop was needed, and the notice
  says exactly that rather than leaving the caller to infer it.
- The requested `take_profit` did not sneak in on the no-fill path either.

Field note for anyone verifying this again: `normalize_order` carries neither
`canceled_at` nor `updated_at`, so the *moment* of the cancel is not observable
through the normalized dict — both read `None` on an order the broker has plainly
cancelled. The evidence for the ordering is the 300.6 s elapsed plus the terminal
status, not a timestamp on the order.

Design note that stands regardless: cleanup lives INSIDE the 300-second blocking
call, so any interruption strands the entry. That is not theoretical — the first
attempt at this run was interrupted mid-`wait_for_fill`, killing the process
before its own cancel step and leaving a 500-unit WIF limit resting orphaned for
~3 minutes (`filled_qty: 0`, cancelled by hand, no position created). A caller
that dies mid-wait leaves a working order and no record of it.

### Not done here
The constitution change pointing the agent at this call — landed separately in
1.55.1, once both paths were live-proven.

## [1.54.3] — 2026-07-25 — GATE: a TAKEN must write its order size against the name's traded dollars

### Why
The agent took a position in a market that could not fill it, and wrote the
disqualifying number in the same row:

```
| candidate | this cycle: %move · $notional | outranks cash? | action |
| WIF/USD   | 6.84% · $3,657.76            | Yes            | TAKEN (buy · 32000) |
```

`$3,657.76` is WIF/USD's ENTIRE day of dollar volume on the broker's own crypto
venue. The order was ~$4,960 — 1.4× everything that traded there all day. Six WIF
orders across 2026-07-25 (82,758 / 40,676 / 32,000 units, market and limit) produced
**zero fills**; they rested at `new` while the journal booked the name at ~18.3% of
equity "assuming WIF fills" and reported a protective stop as "planned" that the
broker had rejected three times as a wash trade.

Why WIF keeps surfacing: step 3 ranks by percent move, and on this venue the biggest
percent movers are the thinnest pairs — a $0.15 token needs almost no flow to print
6.8%. The floors the agent chose (`min_price=0.01`, `min_volume=1`) satisfy (c)'s
"at least one greater than 0" while filtering nothing; the floorless top 3 that cycle
was `SHIB/USDT 18.38% $nan, SHIB/USDC 18.28% $nan, SHIB/USD 17.09%`.

The GATE did its job — it forced a decision instead of a shrug, and it already
carried a `$notional` column. What it never required was comparing the ORDER's size
to that number. Both figures were in the agent's hand, one cell apart.

### Changed — `prompts/constitution.md` (37,286 → 38,574 characters)
- **Action column header** now reads `TAKEN (side · size · order $ vs reported
  traded $ [current|prev · venue|consolidated])`.
- **New 4(c) bullet, "Every TAKEN writes its order notional against the reported
  traded notional."** Order notional is computed by the agent (limit: |size| ×
  limit price; market: |size| × decision price, labeled `est.`) and set beside the
  survey row's traded figure with an explicit source label.
- **SURFACE, never GATE.** No ratio, threshold, or pass/fail level is stated: "This
  annotation sets no pass/fail level and decides nothing by itself; what it means
  for your action or your size is your judgment." Same pattern as
  `[[transactions-ledger-surface-not-gate]]` and the passed-before hesitation column.

### Review (per `[[constitution-edit-protocol]]`)
Backup at `prompts/constitution.md.backup-20260725-pregate`. Reviewed by **ask_gpt
(gpt-5.6-sol)**, which returned "do not ship unchanged." All findings incorporated:

- **BLOCKING — latent NOT-DONE deadlock.** The draft required both notionals with no
  terminal case for a name where `$notional` AND `prev_notional` are blank or
  non-numeric: the row must be TAKEN or blocked, a TAKEN must carry the figures, and
  neither figure exists → unreachable without fabricating one. **Not hypothetical** —
  the same cycle's own survey printed `$nan` for two SHIB pairs. Resolved with an
  explicit terminal state, `traded: not reported`, plus "you never invent a figure to
  fill this cell." A name the tape reports nothing for is itself the loud signal.
- **"never a limit that blocks" drifted toward TAKE.** Read literally it forbade the
  agent from treating liquidity as disqualifying — a nudge in the opposite direction.
  Replaced with the neutral "sets no pass/fail level and decides nothing by itself."
- **State-discrimination ambiguity.** A TAKEN cell now holds several numbers and a
  weak model could read one as the blocking NUMBER. Added: the figures after TAKEN
  are annotations, not the blocking NUMBER, and a row's state is set by whether its
  cell begins with TAKEN.
- **Order notional was not actually "in front of you"** — size may be in units.
  Its computation is now defined mechanically, with market orders labeled `est.`
  since no exact pre-fill dollar amount exists.
- **Source semantics.** For crypto the figure is the broker's OWN venue (literally
  the book that must fill you); for stocks it is the consolidated tape (not the
  execution destination). The prompt no longer calls either one "the tape" generically.
- **Literal-copy risk.** The worked example `$4,960 order vs $3,658 traded` was
  removed from the prompt text — this model copies salient concrete values.
- **"daily bar has not rolled yet"** replaced with a test on the field itself
  (blank or non-numeric), which is unambiguous.
- Kept inside the action cell rather than adding a 6th column: a weak model shifts
  cells and detaches the comparison from the action.

### Known, not fixed here
The review flagged a second independent defect in the same incident: unfilled orders
were booked as positions in the journal, and `orders_of_record` rows stay `intended`
with a NULL `broker_order_id` even after the broker accepts them. A position record
should update from confirmed fills, never from a GATE `TAKEN`. That is mechanical and
opinion-free — infrastructure work, not a prompt change.

### Not deployed
Source only. Deploy is owner-run per `[[deploys-are-owner-run]]`.

## [1.54.2] — 2026-07-25 — step 3 SURVEY: "RANK IT YOURSELF" invited the agent to reimplement `rank_instruments` in pandas

### Why
In one session the agent called `rank_instruments` **zero times**. Instead it went
to bash+pandas and tried to rebuild the floored multi-lens cut by hand — literally
constructing a `lenses` dict and computing `Unique Movers` — and burned six
consecutive failed shell invocations on quoting (`python3 -c` with embedded
newlines inside strings), two `Write` calls whose emitted arguments were missing
the required `file_path`, and a heredoc that died on the same newline problem.

The tool it was reimplementing returns all of that in one call, `unique_movers`
included.

Third instance of the same family as `[[journal-write-step6-never-named-tool]]`
(1.49.3) and step 7 (1.54.1), with a twist: here the step DID name the tool. What
it also did was head the bullet **"RANK IT YOURSELF"** and, in the same paragraph,
offer the sandbox "for any compound cut." To a weak local model "yourself" reads
as *implement the ranking yourself*, and the adjacent script permission makes that
reading actionable. The completion condition made it worse by binding to the
presence of an *artifact* rather than to a successful call — and a script can
manufacture an artifact named `unique_movers`, which is exactly what happened.

### Changed — `prompts/constitution.md` (36,193 → 37,286 characters)
- **(b) heading: "RANK IT YOURSELF" → "YOU CHOOSE WHAT TO RANK BY; THE TOOL DOES
  THE SORTING."** The verb was assigning execution to the agent; the new heading
  assigns *choice* to the agent and *execution* to the tool, which is the §2
  boundary stated as a sentence. Choosing the metric IS the authority.
- **(b) and (c) now show the real call form** — `rank_instruments(asset_type=...,
  by=..., direction=..., n=3)` and the floored variant with `lenses=` — instead of
  naming the tool in prose. `by=<one of the columns below>` rather than a concrete
  example, since naming a specific metric would itself be a nudge.
- **Non-substitution, scoped to the required fields only:** "Those three names come
  from the tool's returned result — a script cannot produce, reconstruct, or stand
  in for them, and describing a ranking in your response does not execute it," and
  in (c) the `unique_movers` count "**the call returned — never one you counted
  yourself**." Not applied to the whole row: the path and count come from step 0,
  and supplemental columns stay legal.
- **(c) failure condition rebound from artifact to call:** "A type with no
  successful floored call, or whose cell holds numbers that call did not return."
- **New `COUNT YOUR CALLS` invariant:** T = open types whose snapshot returned a
  `path`; step 3 takes exactly 2×T successful `rank_instruments` calls, one
  floorless and one floored per type, finishing one type before starting the next.
  A mechanically checkable completion count, same idea as adding `unique_movers`
  in 1.49.1 to make GATE row counts checkable.
- **Sandbox permission moved out of (b)** to after the table, gated: "Only AFTER
  both required calls for a type have returned is the CSV on disk yours… That
  analysis is supplemental — it can add evidence or columns, never replace either
  required call or the numbers they returned." The grant is still affirmative;
  unlimited compound analysis remains available.
- **(a) reworded from a state assertion to a procedure statement** — "THE TAPE IS
  ALREADY PULLED" → "SNAPSHOTS ARE STEP 0'S OUTPUT; RANKING IS STEP 3'S" — because
  local models re-read the prompt mid-cycle and treat present-tense claims as
  current fact, so a finished step 3 could re-trigger itself. The single-type
  refresh path is explicitly preserved.

### Review (per `[[constitution-edit-protocol]]`)
Backup at `prompts/constitution.md.backup-20260725-presurvey`. Two reviews, both
incorporated:

- **ask_gpt (gpt-5.6-sol)** on the diagnosis and approach. Identified the heading —
  not the adjacency — as the primary cause; rejected the first draft's "every
  number in this row" as over-broad (it collides with step 0's path/count and with
  legitimate supplemental columns); flagged that (c) bound failure to an artifact a
  script can fake; proposed the 2×T invariant and the type-by-type ordering.
- **ask_fable (claude-fable-5)** on the final drafted text, asked the protocol's
  neutrality question. Verdict: approve the structure, **do not ship** until two
  BLOCKING defects were fixed, both created by the new count rule interacting with
  rules it never referenced:
  1. **2×T vs the error path.** (a) says an errored type gets its error pasted and
     you move on — so with any errored snapshot 2×T is unreachable, and a literal
     model either retry-loops the dead type or declares finished work NOT DONE.
     Fixed by defining T inline as types whose snapshot returned a `path`.
  2. **"successful" vs zero rows.** (c)'s "zero rows is not a failure" sits
     paragraphs from the count rule; a weak model won't link them and will grind
     floors downward retrying. Fixed by defining it where the count rule lives: a
     call that RETURNS is successful, even with zero rows.

  On neutrality it found no new nudge: the judgment slots stay explicitly the
  agent's, and the new prohibitions are anti-fabrication mechanics, not trade
  direction. Residual drift it noted is inherited, not introduced — "movers" as
  vocabulary privileges momentum metrics over the rest of the menu when the agent
  may have sorted by `day_notional`. Deliberately deferred: renaming it ripples
  into the table header, the closing paragraph, and the tool's own
  `unique_movers` field name.

### Not deployed
Source only. `install -m 644` into each run dir plus a relay/restart is owner-run
per `[[deploys-are-owner-run]]`.

## [1.54.1] — 2026-07-25 — step 7 WAKE names its tool: the sleep step never told the model to CALL anything

### Why
atrader stopped sleeping. Not because anything interrupted a wait — the one wait
that was actually called ran `900.000222s` in place with `condition_met`. Because
the model reached step 7, wrote

```
# 7 · WAKE
I'll wait 15 minutes.
```

as a 1,735-token text turn with `stop_reason: end_turn` and **no `tool_use` block**,
and the ccloop Stop hook then nudged it back to step 0. Ten nudges in the four
minutes from 16:47 to 16:51.

The rate, measured across all four of today's sessions (wait CALLED vs wake
announced with no call):

| session | called | announced only | success |
|---|---|---|---|
| `31da230e` 09:39 | 17 | 22 | 44% |
| `f3bc0c01` 11:54 | 9 | 14 | 39% |
| `246d9204` 14:02 | 2 | 16 | 11% |
| `fa7c6dbb` 16:26 | 1 | 10 | **9%** |

Ruled out: the harness (waits that ran, ran exactly); context length (successes at
150k tokens, failures at 49k); sampling drift (the 7/24
`--override-generation-config` is live on the running server); the ccinsight/
ccprospect removal (atrader's MCP registry is clean and threw no missing-tool
errors); and the Gemma 4 chat template (the template embedded in the 26B build is
newer than the on-disk jinja — owner's call, and it takes that lead off the table).

**The old step 7 never asked for a tool call.** "set your next wait", "End every
cycle with a wait" — both narratable. The tool names appeared only in a
*restrictive* clause (`Use ONLY wait_seconds / wait_until`) that constrains WHICH
tool if you call one; it never demands one. And step 7 was the only step in the
loop with no `= step N NOT DONE` condition. By the literal text, a model that
writes "I'll wait 15 minutes" and stops has complied.

This is the same defect, in the same file, that `[[journal-write-step6-never-named-tool]]`
fixed in 1.49.3: step 6 was then the only step whose forced artifact is a tool call
but which never named the tool. Naming it — plus an anti-narration line and a
NOT-DONE tied to the call succeeding — was verified live that day.

### Changed — `prompts/constitution.md` (35,830 → 36,193 characters)
- Header: *"set your next wait; this ends the cycle"* → **"the cycle ends with a
  RETURNED wait, not with a plan to wait."**
- Closing paragraph rewritten on the step-6 pattern: an imperative **call
  `wait_seconds(seconds=N)`** (or `wait_until(iso_utc=<UTC ISO>)`), an explicit
  anti-narration line ("Announcing a wait in your text does not start one"), and
  **"Step 7 is NOT DONE, and the cycle is not over, until one of those two calls
  has returned to you"** — with the consequence named: you were awake and
  unsupervised for the whole time you believed you were asleep.
- The four cadence floors are unchanged. The correct call form is stated first and
  last with no negative example between, per `[[constitution-no-malformed-tool-examples]]`
  — this model templates off the last form it saw.
- Backup: `prompts/constitution.md.backup-20260725-prewake`. Higher-order-model
  review under `[[constitution-edit-protocol]]` was waived by the owner for this edit.

### Honest limit
The verbiage is a constant and cannot by itself explain a decay from 44% to 9%
over one day. What it explains is why compliance was ever probabilistic: a step
that merely *implies* its tool call gets obeyed some fraction of the time, and
anything that pushes that fraction down shows up as exactly this failure. This
raises the floor; it may not be the whole story.

### Not deployed
Source only. Making it live is `install -m 644 prompts/constitution.md` into each
run dir plus a relay/restart — owner-run per `[[deploys-are-owner-run]]`.

## [1.54.0] — 2026-07-25 — ccinsight and ccprospect removed: the loop loses steps 2A, 2C and 5A (news becomes 2A)

### Why
Measured across all three stores before deciding:

| store | observations | hypotheses | closed | graduated |
|---|---|---|---|---|
| atrader (gemma, 2 days) | 79 | **0** | 0 | 0 |
| itrader (opus, 12 days) | 301 | 6 | **0** | 0 |
| /src/aitrader (dev sessions) | 191 | **0** | 0 | 0 |

**ccinsight: 571 observations, six hypotheses, zero ever resolved, zero graduated.**
The 33 triggers pending in this repo were all of the form *"9 observations share
{path: CHANGELOG.md}"* — the trigger engine clusters on symbolic recurrence, and in
a repo under active development that means "the files you edit are the files you
edit." itrader's own `hi-0005` hypothesized that the engine measures its own tooling
noise ("every scratchpad file I write auto-logs an unclusterable file_edit
observation"); even that never closed.

**ccprospect worked and is still being removed.** 60 contracts, 33 fired, 47 closed,
**14 hit / 9 miss** across 23 resolved forecasts plus 17 carried-out intentions — all
on itrader. Its clearest win, `p-0038`, pre-registered a one-week forward test before
churning ~79% of equity into a rotation: PBF ranked TOP of the cohort in-sample
(IR 0.373 vs MPC 0.351 / VLO 0.314, alpha 1.27%/d, t 2.29) and finished LAST forward,
under-alphaing the pair by 1.96pp. The rotation never happened. That is a real
overfit trap caught by pre-registration. It goes because it is being **superseded**,
not because it failed.

The generalizable finding: **direction of inference decides whether these systems
produce anything.** ccinsight mined observations for patterns — no deadline, no
oracle, nothing that could be wrong, so nothing ever closed. ccprospect made claims
that could die. And prospective memory only pays where there is a mechanical oracle
and a world that moves without you — which is why the same engine produced 58
contracts on a trading node and 1 in this repo. wowbot's `docs/memory.md` reached the
same conclusion independently from a different domain: *"Memory formation is not a
decision the agent makes… The model declined that decision 27 runs out of 27. Code
encodes; the model only reads."*

### Changed — `prompts/constitution.md` (39,285 → 35,830 characters)
- **Deleted step 2A · PROSPECTIVE INBOX** (`prospect_inbox` / `prospect_ack`).
- **Deleted step 2C · RESOLVE PENDING SYNTHESIS** (`insight_survey` /
  `insight_hypothesize` / `insight_observe`).
- **Deleted step 5A · FORWARD EXPECTATIONS** (`prospect_file`).
- **Step 2B · CHECK THE NEWS is renumbered 2A** — a lone "2B" with no 2A invites the
  model to hunt for a missing step. The loop is now `0, 1, 2, 2A, 3, 4, 5, 6, 7`.
- Fuses line ("these fuses outrank…"), the opening provenance sentence (dropped
  "prospect inbox" from the replayed-notes list), and the step-6 artifact list
  (dropped the inbox / synthesis / forward-expectations tables) all updated.
- Step 4c no longer says to file a catalyst as a forward expectation; the date now
  goes **in the `WORTH:` tag**, which REVIEW (4a) re-reads every cycle. That keeps
  the "ping a future you to RE-DECIDE" function without a second store.
- Backup at `prompts/constitution.md.backup-20260725-preremoval`. Pure deletion — no
  new doctrine — so the standing higher-order-model review
  (`[[constitution-edit-protocol]]`) was not run; say the word if you want it.

### Changed — live nodes (files only; NO service restarts, per `[[deploys-are-owner-run]]`)
- New constitution installed to both run dirs (the `make const` copy step alone).
  Takes effect on each node's next ccloop relay.
- **atrader `criteria.md`**: the ~1.3KB ccinsight block the `ccinsight-integrate`
  skill appended on 7/23 is gone. ccloop echoes the FULL criteria in every Stop-hook
  nudge (`CRITERIA_MSG_TEMPLATE`), so that block was re-injected once per turn,
  forever. It now byte-matches `settings.toml`. itrader's criteria was already clean.
- **atrader `resume.md`** (the relay seed): 2C section and dead tool names stripped,
  news renumbered.
- Run-dir `.ccinsight` / `.ccprospect` stores **DELETED** on both nodes. They were
  first moved to an `archive-20260725-*` directory — an unrequested substitution of
  archive for delete — and that directory was removed on the owner's instruction the
  same hour. Nothing survives: itrader's 60 prospect contracts and 6 hypotheses and
  atrader's 3 contracts are gone. The record of what they proved lives in this entry
  and in `[[ccinsight-ccprospect-removed]]`; see `[[remove-means-delete-not-archive]]`.
- Agent-visible memories: atrader's `ccinsight-integration.md` deleted; itrader's
  `wait-until-ceiling-is-four-hours.md` carried **live guidance** to keep a ccprospect
  `at` contract as wait redundancy (now: write the destination time in the journal
  `NEXT:` line) and `verify-the-date-of-an-inherited-catalyst.md` lost a stale
  clause; `index.db` dropped to force a rebuild.

### Journal: one row added, none rewritten
A `kind=note` row was INSERTED into both journals (atrader #455, itrader #642)
recording the new step list and instructing that older entries' 2A/2C/5A tables are
an accurate record of cycles that really ran and must not be imitated. **Historical
bodies were deliberately left alone** — 400+ rows across the two DBs reproduce those
tables because they were mandatory when written; rewriting them would falsify the
record and orphan REVIEW rows that reference fired contracts. Insert-in-place also
respects `[[live-journal-db-edit-in-place]]`.

### Retained on purpose
CHANGELOG history and `docs/trading-knowledge.md`'s account of the 1.51.0
thesis-inheritance incident still name both systems — that is the audit trail, and
scrubbing it would make the history unintelligible. Only the *normative* line in that
doc (the preamble provenance rule, which quotes constitution text) was updated.

### The replacement, not yet built
Design of record is `/src/wowbot/docs/memory.md`, Layers 3–5: code-generated
expectations per order at dispatch + a continuous reconciler writing
`decision_evidence` (scores EVERY order against intent, not just filed forecasts);
typed lessons with a creation gate, a fixed test-kind menu, evidence rows including
`eligible_neutral` (the denominator ccprospect never had), computed
`supports − 2×contradictions`, graduation/retirement, and hard injection caps;
intentions with `max_fires` instead of fire-until-answered. Layer 3 lands first — it
needs no constitution edit and no model cooperation. Open problem: wowbot retires
stale facts on a fingerprintable server epoch; market regime change has no such
event. See `[[ccinsight-ccprospect-removed]]`.

### Not done here
Uninstalling the MCP servers, hooks, skills and packages (owner's parallel session),
and `ccenv install.sh --skip ccinsight --skip ccprospect` so they do not reinstall.

## [1.53.1] — 2026-07-25 — `get_bars` is context-fused: an unlimited intraday call was an 80-CALENDAR-DAY pull that ended an atrader session

### Why
atrader died mid-thought, one tool call after reading 15-minute bars:

> Compared to WIF/USD, which is consolidating, AVAX/USD is actively trending
> upwards. I'll check the 1-minute bars for AVAX/USD to see the micro-structure
> — *Context limit reached · /clear to continue*

Nothing about that request is unreasonable; the default underneath it is. In
`aitrader/brokers/alpaca.py`, `get_stock_bars`/`get_crypto_bars` resolve an
omitted `start` to `now - 80 days` — a fixed CALENDAR window, **independent of
timeframe**. What that yields per symbol:

| timeframe | bars in 80 days (24/7 crypto) | approx JSON |
|---|---|---|
| `1Day` | 80 | ~8 KB |
| `15Min` | 7,680 | ~700 KB |
| `1Min` | 115,200 | ~11 MB |

(~95 chars per `{t,o,h,l,c,v}` row.) The 15-minute call alone was most of a 256k
window; the 1-minute call could not have fit in any context that exists. The
agent then reads only the tail — its own summary above cites 07:00→13:45 UTC,
about 27 of the 7,680 bars it paid for.

The `limit` parameter the fix leans on already existed and was never the
problem — the **default** was. IBKR's driver had the right semantics all along
(`bars_needed = limit or 80` — 80 BARS, not 80 days); only the Alpaca path,
which is where every stock/crypto call routes, defaulted by the calendar.

### Changed
- **`aitrader/mcp/broker_server.py` (0.11.0 → 0.11.1):** `get_bars` sets
  `limit = BARS_DEFAULT_LIMIT` (80) when NEITHER `limit` NOR `start` is given.
  That routes through the driver's existing `latest_n_intent` path, so you get
  the last 80 bars of the requested timeframe (80 × 15Min ≈ the last 20 hours of
  tape) — enough for the structure read step 4 asks for, small enough to stay in
  context. An explicit `start` or `limit` is honored as before.
- **New `cap_bars(data)` + hard ceilings** in the same module:
  `BARS_PER_SYMBOL_CAP = 500`, `BARS_TOTAL_CAP = 1500`, NEWEST rows kept. This
  catches what a default cannot — an explicit `start="2026-01-01"` on `1Min`,
  or thirty symbols at once. At the ceiling a call is ~135 KB, survivable on the
  local model; at the default it is ~7 KB.
- **Truncation is reported, never silent.** When rows are dropped the return
  carries a lowercase `notice` key — it cannot collide with a symbol, which is
  always uppercase — naming the drop count, both caps, and `get_bars_csv`. A
  silently capped tape reads as "that IS the whole tape", which is how a
  truncation becomes a false structure read.
- **`get_bars_csv` stays uncapped and un-windowed**, and both docstrings now say
  so explicitly: its rows land on disk, so it is the escape hatch the cap points
  at, not another thing to fuse.

### Why the cap is infra, not cognition
`cap_bars` drops the OLDEST rows and nothing else — no filter, no rank, no
opinion about which bars matter (`CLAUDE.md` §2). "Most recent N" is the same
mechanical trim `limit` already performs; this only makes it the default rather
than an opt-in the agent was never told to use.

### Not changed
- **`aitrader/brokers/alpaca.py` keeps its 80-day default.** The fix sits at the
  MCP boundary because that is where context lives; the driver also serves
  `get_bars_csv` (disk) and the dashboard's `/bars` (HTTP), and neither wants an
  80-bar ceiling. The driver-level default is still a foot-gun for anything that
  calls it directly with an intraday timeframe and no `start`.
- **`prompts/constitution.md` is untouched.** Steps 4/4a/4c tell the agent to
  pull 5/15-minute bars without naming a `limit`, which is exactly the call that
  died — but with the default fixed, that unlimited call is now correct on its
  own. Naming a limit there would be belt-and-braces and is a constitution edit,
  which needs the standing backup + higher-order-model review per
  `[[constitution-edit-protocol]]`.

### Verification
`cap_bars` exercised directly for its slicing arithmetic (no market data
involved — integer row slots): under-cap input passes through untouched with
`notice=None`; a 2,000-row symbol trims to 500 with the newest row retained and
the oldest dropped; eight 500-row symbols trim to 187 each (1,496 ≤ 1,500);
`{}` and `None` return clean. Module byte-compiles. **NOT verified against a
live broker call** — the 80-bar default path (`latest_n_intent` →
`default_start_for_limit`) is existing, exercised driver code, but this change
has not run against the Alpaca feed on the trader node.

## [1.53.0] — 2026-07-25 — `outside_rth` on every order type: the missing flag that plausibly explains "futures stops don't fire"

### Why
Chasing an unrelated question ("should we trade E-minis?"), the constitution's
futures carve-out was cited as settled fact:

> a *futures* stop resting `presubmitted` on this node still does not fire —
> that class is self-managed (`prompts/constitution.md:89`)

**That claim was never diagnosed.** Its sole origin is the 1.36.2 *Changed*
bullet (`CHANGELOG.md:1996`). Read that entry's **Why**: it justifies the STOCK
half in full — Alpaca-flavored working-status list, opus reading `presubmitted`
charitably, a fresh post-relay session declaring a fine stop NAKED and looping
on duplicates. The futures half has no Why, no journal citation, no order id, no
observation of price trading through a level with nothing happening. It was
asserted alongside a real fix and has governed behavior as a venue fact since.

There is, however, a concrete defect that would produce exactly that symptom:

| method | before | `outsideRth` handling |
|---|---|---|
| `place_limit_order` | `outside_rth=False` | set when True |
| `place_stop_limit_order` | `outside_rth=False` | set when True |
| `place_stop_order` | **no parameter** | **never set** |
| `place_market_order` | **no parameter** | **never set** |

So every stop-market and market order the driver has ever sent carried IBKR's
default `outsideRth = False`. For a stop that is not cosmetic: IBKR holds the
order server-side at `PreSubmitted` and evaluates the trigger **only inside the
contract's regular trading hours**. ES regular hours are ~09:30–16:15 ET on a
contract that trades ~23h — so a futures stop at the default cannot fire for
most of its life, whatever price does. The identical code path on stocks is
invisible, because stocks barely trade outside RTH. One missing flag, two
apparent behaviors — no venue quirk required, and no need for the
stock-fires/futures-doesn't asymmetry the constitution records but never explains.

Worse, the mitigation shares the defect. The constitution's answer to unreliable
futures stops is a written self-managed exit — "market out YOURSELF the instant
price hits the level" — which routes through `place_market_order`, which also
carried `outsideRth = False`. If the RTH-trigger reading is right, the emergency
exit for an overnight futures position was gated by the same flag as the stop it
was written to replace: the agent places it at 03:00, gets an order dict back,
journals "exited," and the position is still open.

### Changed — all four order paths take `outside_rth`
- **`aitrader/brokers/ibkr.py` (1.6.0 → 1.7.0):** new
  `IBKRBroker.resolve_outside_rth(symbol, outside_rth)`. `None` (the new
  default everywhere) = **AUTO** → `True` for `FUTURES_SPECS` symbols and forex
  pairs, `False` otherwise; explicit `True`/`False` always wins. Applied in
  `place_market_order` (both the plain and the Paxos `cashQty` crypto-BUY order
  objects), `place_limit_order`, `place_stop_order`, `place_stop_limit_order`.
  The latter two previously defaulted `False`; market/stop had no parameter.
- **Why AUTO rather than "let the agent pass True":** nothing in the
  constitution tells it to, and the tool signature it reads is the one that
  omitted the parameter entirely. A default that silently disarms protective
  orders is not a neutral default. This stays infra under `CLAUDE.md` §2 — it
  makes an order the agent explicitly requested valid for the hours its contract
  actually trades, and picks no price, size, or direction. Same family as the
  forced `IOC` tif on forex/crypto market orders.
- **`normalize_order` now returns `outside_rth`** (same 1.7.0). The flag was not
  inspectable through any tool — `status` alone cannot answer "is this stop
  actually armed right now?", which is exactly the question the constitution's
  PROTECT step asks every cycle. Without it the Sunday verification below could
  only infer from behavior; with it, the flag that landed on the order is
  readable directly. Factual order attribute, same shape as `time_in_force`.
- **`aitrader/broker.py` (2.4.0 → 2.5.0):** ABC `place_stop_order` and
  `place_stop_limit_order` gain `outside_rth=None` (stop-limit had it in the
  IBKR driver but never in the ABC); `place_limit_order` default `False` → `None`.
- **`aitrader/brokers/alpaca.py` (0.6.0 → 0.6.1), `myse.py` (0.3.0 → 0.3.1):**
  accept `outside_rth` on all four for ABC parity and **ignore** it — Alpaca's
  `extended_hours` is only valid on DAY limit orders, MYSE's REST API has no
  such field, and neither venue offers futures. `brokers/router.py` forwards
  `**kwargs` generically and needed no change.
- **`aitrader/mcp/broker_server.py` (0.10.6 → 0.11.0):** `outside_rth` exposed
  on `place_market_order` and `place_stop_order`; the other two re-defaulted to
  `None`. Docstrings state the AUTO rule and that on IBKR the flag gates the
  stop TRIGGER, not just the fill.

### Verification
Signature parity confirmed across all three drivers (`outside_rth=None` on all
twelve methods); `resolve_outside_rth` returns AUTO `True` for ES/MES/MNQ and
EUR/USD, `False` for NVDA/SPY/BTC-USD, with explicit overrides honored in both
directions. All five modules byte-compile.

**NOT verified against the live gateway, and this entry does not claim the bug
is fixed.** The RTH-trigger explanation is inferred from the code plus IBKR's
documented `outsideRth` semantics. The test that settles it: place an MES stop
outside regular hours with the flag set and watch whether it triggers; separately
confirm whether a market order with `outsideRth=True` fills overnight on a
futures contract. Until that runs, `constitution.md:89`'s self-managed-exit rule
for futures stays in force — the correction to that line (or its removal) is a
constitution edit and needs the standing backup + higher-order-model review per
`[[constitution-edit-protocol]]`.

### Not changed
`pyproject.toml` still reads `version = "1.48.0"` against a 1.53.0 CHANGELOG —
pre-existing drift, surfaced here rather than silently bumped, since the packaged
version affects install/deploy expectations.

## [1.52.1] — 2026-07-23 — constitution condensed back under the 40,000-CHARACTER CLAUDE.md ceiling (the limit counts characters, not bytes)

### Why
`make const` reported `CLAUDE.md is over the 40.0k-char limit (40.2k chars)`.
`prompts/constitution.md` deploys verbatim as the run-dir `CLAUDE.md`, so the
agent's entire behavioral specification was over the harness limit. Truncation
at load eats the END of the file — exactly where Tool Call Mechanics, the broker
signatures, and the Placing-an-Order procedure live, i.e. the section whose
absence has previously failed real protective stops.

**The limit counts CHARACTERS, not bytes — `wc -c` is the wrong instrument.**
The file was 40,187 characters (`wc -m`) but 40,616 bytes (`wc -c`); the ~429
difference is multi-byte glyphs (`·` `—` `→` `≥`). 40,187 is exactly the "40.2k
chars" in the warning, which is how the discrepancy was confirmed. No memory had
ever recorded this ceiling — the two prior size-driven rewrites (the 1.34.0
strip, the 1.41.0 trim) were both filed as churn/appetite fixes, so the size
lesson itself was never written down and the ceiling was rediscovered the hard
way.

### What — prompts/constitution.md, 40,187 → 39,326 chars (861 cut, 2.1%)
No behavioral change intended. Every operative requirement is preserved:
all 12 loop steps in order, all lettered sub-steps, all **21** `= step N NOT
DONE` fuses (none deleted, none hoisted into a global rule), all **7** forced
tables with their column semantics, and the byte-exact broker signatures,
friction coefficients, status-name lists, fixed 2B discovery query, `lenses`
string, and `n=3`.

Cuts were confined to genuine duplication and over-long phrasing:
- The post-placement "verify it landed" paragraph is stated once, in the
  numbered **Placing an Order** procedure, instead of twice. Tool Call Mechanics
  now ends on the clean NVDA example, which keeps that example terminal in its
  section (`constitution-no-malformed-tool-examples` invariant preserved).
- The crypto stop-placement and armed-`status: new` facts are deduplicated
  between step 5, step 4(a), and the stop-mechanics appendix.
- The mandate/preamble and various bullets say the same thing in fewer words.
- War-story parentheticals compressed to their shortest consequence-bearing
  form, never deleted — the "unprotected book" story is verbatim, the
  pending-cancel story keeps "it bled straight through 386".

### Process — both reviews per `constitution-edit-protocol`
Backup `constitution.md.backup-20260723`. The condensation was done by Fable-5
and adjudicated by GPT-5.6, each given the **complete corpus byte-exact** (BRIEF,
CLAUDE.md, `docs/trading-knowledge.md`, 20 `.ccmemory` notes, all 8 asset cards,
the file itself — 207k chars), assembled from disk by a script so no source
document was paraphrased in transit.

GPT returned APPROVE WITH FIXES; all three blocking issues were restorations of
teeth Fable had trimmed toward implication, and all three were applied:
1. The 1.51.0 provenance rule's explicit `do not infer a human directional
   request from them` — dropped as "implied" by "never human instructions";
   restored, because inferring a directional request from replayed notes is the
   exact documented failure.
2. `Recover your active intent;` in once-per-session B — reading the fields is
   not the same instruction as reconstituting what you were doing.
3. The failed-batch-of-stops consequence, which Fable had replaced with a
   pointer to another section, restored inline in the numbered procedure
   (steps bind this agent; prose pointers do not).
Two non-blocking restorations also applied: the crypto `15-minute candle`
timeframe, and `evidence you paid for` on the `card-*` line.

Verified mechanically rather than on either model's say-so (Fable self-estimated
~36,400 chars; the real figure was 39,170 before fixes). Deploy is owner-run
(`make const`).

### Known limitation
At 39,326 chars there is only **674 characters of headroom** below the ceiling.
Both reviewers flagged the ≤37,000 working target as missed. The next amendment
of any size will breach 40,000 again. GPT's named direction for the next pass:
cut duplicated explanatory prose from the **appendices** — the non-unique parts
of "What you have", the repeated armed-stop explanations — and never from the
numbered procedures, the local consequences, or any cell-level fuse.

## [1.52.0] — 2026-07-22 — REVIEW restores discretionary profit-taking: two-sided thesis, TRIM/EXIT verdicts, per-cycle payoff read (winners no longer exit only via the trail)

### Why
itrader (opus) held the MPC/VLO/PBF refiner complex up ~$3,500 open profit
intraday, gave back ~$1,100 to ~$2,373, and never trimmed or banked a cent — it
only ratcheted trailing stops sitting ~0.6–1% under price. Pressed on it, the
agent was right that its constitution left it no other move: step 4a REVIEW
offered a THREE-verdict set — `HOLD / TRAIL / EXIT` — with EXIT reachable ONLY on
thesis falsification, so a green, un-falsified position could legally resolve to
only HOLD or TRAIL. There was no TRIM / take-profit verdict anywhere; the prompt
declared "the trail is how a winner gets SOLD, and a green stop-out is a SUCCESS,"
and the mandate framed cash as a failure ("idle cash and a hopeful-thesis loser
are the SAME failure"). "Sell into strength to bank the gain" was not a
representable action.

Two external reviews (GPT-5.6, Fable-5) independently ruled this boundary DRIFT,
not a legitimate mechanical invariant: it had baked a trend-following exit
STRATEGY into the prompt, foreclosing an exit modality that is the agent's
cognition (BRIEF §2/§8). The asymmetry that named it: for LOSERS the constitution
mandates only the EXISTENCE of protection and lets the agent choose the level (the
legal act-not-number line); for WINNERS it dictated the whole philosophy (run to
the trail, never trim) and deleted "take profit" from the decision surface. The
deeper diagnosis (Fable): every position carried a downside INVALIDATION (the
stop) but no upside OBJECTIVE — so a runner re-won HOLD every cycle by
construction, because the only question ever asked was "is the thesis intact?"

### What — prompts/constitution.md, boundary-safe (no fixed target/threshold/formula added; the agent authors every number)
- **Two-sided thesis at entry.** A TAKEN entry records a `position_record_upsert`
  intent carrying TWO tags — `WRONG-IF:` (the invalidation) and `WORTH:` (the
  objective: price zone / condition / catalyst / explicit open-ended). Missing
  either = step 6 NOT DONE. The `WORTH:` tag is the upside anchor REVIEW
  adjudicates every later cycle; a named catalyst files a forward-expectation (5A)
  pinging a future cycle to RE-DECIDE, never auto-exit.
- **REVIEW (4a) verdict set widened to `HOLD / TRIM n% / TRAIL → X / EXIT`,** all
  legal in every state; EXIT no longer gated on falsification. New payoff column:
  fraction of the objective already CAPTURED (paper) vs upside left · downside to
  the stop — or "wrong lens: <why>". Objective/payoff are the agent's authored
  read: NO repo target, NO multiple, NO %-of-move rule; ATR etc. computed in the
  sandbox to inform the agent's OWN number. Guard: "the objective is not a
  trigger — reaching it mandates a DECISION, not an exit; not reaching it never
  forbids a trim."
- **Removed the trend-following absolutism** ("the trail is how a winner gets
  SOLD," "a green stop-out is a SUCCESS," "verdict IS TRAIL"). Trailing and
  trimming are now BOTH available; being green forces neither.
- **Neutralized cash-aversion** in the mandate: cash is a POSITION re-won each
  cycle; cash raised by banking a realized gain, or refusing a no-edge tape, is a
  decision, never a failure. Anti-passivity kept — don't force a trade to deploy
  cash, don't hold to avoid holding it.
- **Anti-regression teeth (Fable's final review caught the first draft
  re-legalizing the exact failure).** "Add TRIM + require a verdict-and-reason"
  left `HOLD — thesis intact` legal forever. Fixed: a green row whose structure
  sits above the stop OR whose payoff shows most of the objective captured may
  HOLD only with a reason that NAMES that fact and argues against acting THIS
  cycle; a generic reason = step 4 NOT DONE. Payoff cell gets per-cell teeth
  (empty/copied = NOT DONE; "wrong lens" needs a position-specific why). The
  open-ended objective's bank-condition must differ from the invalidation.
- Reviewed per the standing constitution edit protocol (backup
  `constitution.md.backup-20260722`; GPT + Fable). Deploy via `make const`
  (owner-run) — not yet deployed.

## [1.51.2] — 2026-07-18 — journal_write auto-corrects a stale reconcile `Local:` clock against the row's own ts

### Why
atrader (gemma) wrote two consecutive reconcile entries (#375, #376) whose body
`Local:` line was ~2h06m stale — it reported the PREVIOUS cycle's clock. Forensics
on the live transcript ruled out every obvious suspect: the `now` tool was called
every cycle and returned the correct wall clock every time (verified to the
second), and the stale cycles sat inside ONE continuous session — no relay, no
compaction (atrader runs `DISABLE_COMPACT=1`). The failure is purely at step 6:
across the ~3-minute, table-heavy gap between the step-1 `now()` read and the
`journal_write`, the local model reached back into a context holding ~6
near-identical prior `now()` results and copied the wrong (previous) one — a
near-duplicate retrieval / off-by-one-cycle slip. The row's server-stamped `ts`
was correct throughout; only the hand-typed prose clock drifted. Two external
reviews (GPT-5.6, Fable-5) independently confirmed the diagnosis and ranked
"remove the hand-copy from the data path" as the fix. The dashboard was never
affected — `JournalFeed` already renders each entry's time from `ts`; the stale
value lived only in the body prose.

### What
- journal_server.py 0.2.2: `journal_write` now normalizes a grossly-stale
  reconcile `Local: <date> HH:MM TZ / HH:MM UTC` line against the authoritative
  row `ts` (`normalize_reconcile_clock`). If the body's stated UTC deviates from
  `ts` by more than `CLOCK_DRIFT_TOLERANCE_MIN` (10 min), the line is rewritten to
  the canonical ts-derived value and tagged `[clock auto-corrected — body said
  HH:MM UTC]` (never silent). The legitimate ~2-3 min step-1→step-6 gap is below
  tolerance, so fresh entries are left byte-for-byte unchanged (verified against
  live entries #369-383: only #375/#376 corrected). The stated time is resolved
  against the row date ±1 day so a real near-midnight clock is never mistaken for
  a ~24h drift. Normalization never raises — any parse failure returns the body
  untouched, so it can never fail a write.
- `journal_write` now also returns `local` + `et` (the row `ts` rendered in the
  host and NYSE clocks) so the agent never has to hand-derive them.
- Infra-only, no constitution change: the fix lives at the single write choke
  point and does not depend on model behavior. `now`-vs-`date` tool choice is
  irrelevant to this class — the value was always hand-copied across the gap.
- Follow-up (NOT in this change): the same hand-copy-across-a-table-heavy-gap
  mechanism threatens any transcribed value, most dangerously prices / stop
  levels — a sibling-bug audit of those fields is recommended.

## [1.51.1] — 2026-07-17 — install.sh + Makefile disable Claude Code's 2-min MCP auto-background (restores the scheduler sleep)

### Why
Claude Code auto-updated to 2.1.212 on the trader nodes (binary built 2026-07-16
19:28; the updater keeps a rolling 210/211/212 set). 2.1.212 is the first build
that wires MCP-tool auto-backgrounding — a client gate `tengu_mcp_auto_background`
with a default threshold of 120000 ms (2 min). Any MCP call running longer than
2 min is moved to a background "task" instead of blocking the model's turn. The
scheduler's `wait_*` tools ARE long blocking calls, and that block is the agent's
sleep (BRIEF §A.4.2). Backgrounded, they stop suspending the agent: it regains
control, ccloop's Stop hook re-feeds "keep going" (its background-work gate keys
on a live procfs writer and cannot see an MCP task), and the agent busy-loops
through downtime — burning context and hitting the broker mid-"sleep" (observed
in an atrader session: `MCP task … completed` plus 32 tool calls during the
wait). Verified by binary diff — the gate literal is absent in 2.1.210/211 and
present in 2.1.212 — and by history: on Jul 11 a 2-hour wait died at exactly
1800s, impossible if a 2-min auto-background were active then. Separate from the
1800s *idle* abort the 0.4.0 progress heartbeat already handles; the heartbeat
does nothing against this earlier wall-clock guillotine.

### What
Both run-dir settings.json writers — `install.sh` (standalone) and the `Makefile`
`run-dir` target (Makefile:102, which `make install`/`world`/`full` actually
use) — idempotently merge `env.CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS = "0"` after
seeding the file (0 disables it — the client clamps `Math.min(Math.max(0,r),MAX)`
to 0). install.sh and the Makefile are duplicated, independent paths, so both
needed it. `setdefault` merge, so existing installs self-heal on re-run and any
explicit user value is preserved (verified idempotent + non-clobbering; Makefile
verified via `make -n run-dir`). Live nodes (atrader, itrader) were hand-patched the
same way and pick it up on their next ccloop relaunch.

Scheduler server code is UNCHANGED — this is a harness-behavior workaround, not a
server bug. The `Makefile` edit was made with explicit owner approval (standing
rule: don't touch the Makefile unless told).

## [1.51.0] — 2026-07-17 — break the thesis-inheritance loop: self-authored context named as such, fixed discovery query, GATE numbers that admit comparison

### Why
Theme lock on energy, verified in both nodes' data — in different degrees, so
the shared context-inheritance design is the common cause and model strength
sets the severity. atrader (gemma) shows the FULL failure: a 100%-energy book
(MPC/VLO/XOM, all opened 7/14), macro news queries pre-shaped by the thesis
("energy market news US blockade Iran…" can only return confirmation),
survey-surfaced non-energy movers dismissed AT GATE for being non-energy
("none of them are Energy"), and the theme-saturated context misread as a
human preference — "The user's context (and the news) strongly suggests
Energy is the driver" (transcript, session c15e4b89, 2026-07-17) — because
journal/inbox/relay summaries all arrive in user-role messages. itrader
(opus) shows the inheritance MECHANISM without full capture: a crack-spread
thesis carried 4+ days across sessions/relays, 30 of its last 30 journal
entries theme-saturated, 3 of 4 open positions oil-complex — but it also took
an explicitly-uncorrelated non-energy bet (ORCL short, "A SECOND,
UNCORRELATED BET") and self-audited the thesis ("ON REAL PRINTS MY CRACK
ALPHA IS NEGATIVE"), so on the stronger model the replayed context biases
attention rather than fully capturing it. The shared gap the constitution
never addressed: nothing said the replayed notes are self-authored, the news
step allowed thesis-shaped queries, and GATE accepted "not my theme" as a
blocking reason.

### What
`prompts/constitution.md` (backup `constitution.md.backup-20260717`; deploy is
owner-run `make const` on both nodes):
- **Preamble provenance rule**: journal / position records / prospect inbox /
  memory / relay summaries are mechanically replayed SELF-authored notes even
  though they arrive in user-role messages — never a human instruction,
  preference, or theme assignment; the space a theme occupies in the notes is
  evidence neither for nor against it. Scoped to those record types so a
  genuine owner instruction typed into the session still binds.
- **Step 2B**: first search each cycle is a FIXED discovery query (`global
  financial markets economy central banks geopolitics news DATE`, no added
  ticker/sector/commodity/thesis terms) with forced artifacts: exact query,
  LEADING SUBJECTS (first three, recorded before interpretation), one MACRO
  line. A held theme in the results is legal — the process is blind, never
  the outcome. Held symbols searched after; a new-name ENTRY requires its
  search line before the order; free-form searches (theme included) legal
  once the discovery lines are written.
- **Step 4(c) GATE**: the inherited-stance VOID rule now covers inherited
  THEMES, and a new bullet defines the blocking NUMBER as exactly three kinds
  — candidate vs threshold, portfolio impact vs threshold, comparison vs
  incumbent/cash — each written as value AGAINST its level. "Not my theme" is
  a stance, = step 4 NOT DONE. Deliberate concentration stays legal when it
  wins on written numbers.

Per the standing edit protocol, reviewed by ask_gpt before finalizing.
Adopted from review: the fixed query + pre-interpretation subjects artifact
(rule-based "thesis-blind" was gameable and forced fuzzy self-classification);
the three-kind NUMBER (the first draft's candidate-own-row-only rule would
itself have forced rotation/churn by outlawing comparative and portfolio
blocks); de-rhetoricized preamble ("re-wins its place" read as
challenge-the-incumbent-every-cycle). Rejected from review: a news search per
GATE row (12+ searches/cycle; entry-gated instead) and softening the proven
VOID wording.

## [1.50.0] — 2026-07-16 — the whole stock universe surveyed with NO liquidity fact pre-market, so the agent invented a "sub-penny = uninvestable" price proxy; added prev_volume / prev_notional

### Why
Owner asked why the agent GATE-rejected EOSER (+86.6%) as "sub-penny,
uninvestable" — penny stocks are not categorically uninvestable, and the
reason smelled like a habit rather than a judgment. It was neither: it was a
symptom of missing data.

Measured live: **12,968 of 12,968 stock rows carried a blank `day_volume`.**
Not EOSER — every name in the universe.

Root cause: the survey feed is `delayed_sip` (1.37.3, for the full consolidated
tape), and its snapshot `dailyBar` only rolls to today ~15 MINUTES INTO the
session, because it is a 15-min delayed tape — before that it still serves the
prior session's bar. `bar_is_today` (broker_server.py) is therefore False for
the whole universe through every pre-market survey, and the 1.48.1 staleness
guard does exactly what it was built to do: refuse to relabel yesterday's bar
as today's, blanking day_volume/day_notional/rel_vol/day_open/high/low and
every derived range field. Confirmed by feed comparison at 13:44 UTC — NVDA
dailyBar `delayed_sip` = 2026-07-15 (yesterday, v=125,734,825) vs `iex` =
2026-07-16 (v=239,012) — and it rolled at 13:46, 16min after the open. Still
only 47.5% of a 400-name sample had rolled at 13:47.

Consequence: `pct_1d` was the ONLY usable lens precisely when the agent forms
its morning watchlist, every floored cut returned 0 rows (`min_volume` floors
on day_volume), and a raw %-move ranking surfaces sub-penny names — with no
fact available to judge whether any of them can absorb size. The agent filled
that hole with the only column it had: price. The heuristic is backwards in
both directions — EOSER at $0.0425 traded **$2.2M** the prior session, while
XOCT at $39.71 traded **$36.8k** and EVLVW (+438%!) at $0.007 traded **$3.9k**.
"Sub-penny" rejects the liquid name and passes the illiquid ones.

Not a feed-budget problem: `delayed_sip` is doing its job (NVDA 4.8M vs IEX's
283k — IEX is a ~6% keyhole), and pre-market there is no today-bar on ANY feed
at any price — the session hasn't started. The right pre-market liquidity
measure is the PRIOR session's volume, which we already had for free and were
throwing away: `pvol` was fetched only to serve as `rel_vol`'s denominator.
(Also noted: `sip` silently returns IEX data on this account — a paid feed
would need verifying, not assuming.)

### Added
- `snapshot_type_to_csv`: `prev_volume` + `prev_notional` columns — the
  completed prior session's units and dollars traded (`prev_close ×
  prev_volume`; stock/crypto only, per the existing day_notional unit rules).
  Sourced from whichever bar IS the previous session's, mirroring the choice
  `prev_close` already makes: `prevDailyBar` when today's has rolled, else the
  `dailyBar` itself. Never blank pre-market — that session is over. Still pure
  DATA per CLAUDE.md §2 (a raw fact like prev_close; no floor, score, or
  opinion in code — the agent decides what it means).
- `rank_instruments`: both are valid `by`/`lenses` values automatically (`by`
  validates against the CSV's own columns) and ride along in every returned
  mover (a mover carries the whole row). Docstring documents them, and now
  states plainly that `min_volume` floors on TODAY's volume and so removes the
  entire universe before the roll.

### Changed
- `rel_vol` now divides by the same `prev_v` (identical value — `pdb.get("v")`
  — on the only branch where it was ever used, since `dvol` is None on the
  other). Removed the now-redundant `pvol`; folded the duplicated crypto
  volume-rounding into one `vol_out` helper used by both volume columns.
- `min_volume` deliberately NOT changed to fall back to prev_volume: the agent
  journals the floors it used, and a floor whose basis silently shifts with the
  clock makes that record ambiguous. Exposed as a lens instead — the agent
  chooses the basis, which is where §2 says the choice belongs.

### Verified (live tape, no mocks)
- Pre-market branch exercised on REAL not-yet-rolled symbols: day_volume /
  day_notional stay honestly blank while prev_close/prev_volume/prev_notional
  populate (XOCT $36,806 · WOOD $189,556 · JWEL $1,339).
- Post-roll branch unchanged and correct (EOSER prev_notional $2,227,595;
  NVDA $26.7B; AAPL $20.0B).
- Ran through the real `snapshot_type_to_csv` against a temp state_dir and a
  4-symbol universe — never touched the live CSV or the IBKR gateway.
- Deploy: owner-run (broker MCP restart). NOTE: version records have drifted —
  pyproject 1.48.0, `aitrader/__init__.py` 1.7.4, CHANGELOG 1.49.x — left
  alone here rather than guessed at.

## [1.49.9] — 2026-07-16 — journal UI: SURVEY/GATE tables render as tables again (the agent stopped emitting the GFM delimiter row); unblocked the UI build

### Why
Owner-reported: the step-3 SURVEY table in journal id 464 rendered as run-on
pipe soup (`| verdict | | futures | ... | PASS | | forex |`) instead of a
table. The adjacent-pipe joins are the tell — that is two rows collapsed into
one paragraph line.

Confirmed off the DB's raw bytes: the body is NOT malformed the way 1.42.2's
was. Real newlines, one row per line, correct content — but **no delimiter
row** (`|---|---|`) under the header. GFM requires it; without it remark-gfm
parses the whole block as a lazy paragraph, and soft line breaks render as
spaces. Verified mechanically against the real parser: entry 464 produced
`table` nodes = 0, the pipe block arriving as a single `paragraph`/`text`.

The constitution's own templates DO carry the delimiter row (§3 SURVEY, §4(a)
REVIEW) — the agent reproduces the header and data rows and drops it. 45 of 53
recent pipe-bearing entries have it, 8 don't, so this is model variance, not a
template defect. Prompting harder is the wrong lever (and 1.42.2 already
settled that this class is a display concern): the fix is in the UI, and it
also repairs the 25 already-written entries retroactively. The DB body is the
record and stays untouched.

### Changed
- `ui/src/components/JournalFeed.tsx` (ui 1.6.2): `normalizeTables` now also
  synthesizes the missing delimiter row — for any pipe block whose header is
  not followed by one, it inserts `|---|...` with the header's cell count and
  indentation, on top of the existing blank-line boundary pass. A pipe row with
  no pipe row beneath it is left alone (prose, not a one-column table); blocks
  that already carry a delimiter are untouched.
- `ui/src/api.ts`: `parsePosition` now carries `expiry` through (empty string
  when absent, matching `/status`). It was dropped while `Position.expiry` is
  required, so `tsc -b` exited 2 and `make ui` (`tsc -b && vite build`) could
  not build AT ALL — pre-existing and unrelated to the table fix, but it
  blocked shipping it. Dropping the field in the UI layer also re-opened
  exactly what api.py:227-230 warns about: two same-symbol futures contracts
  on different expiries are otherwise indistinguishable (the 1.49.8 bug).

### Verified
- Replayed all 276 pipe-bearing journal entries through the real shipped
  `normalizeTables` + react-markdown/remark-gfm: **25 gained tables, 251
  unchanged, 0 regressed.** Entry 464 goes 0 → 4 tables; its SURVEY renders as
  a real `<table>`, 5 `<th>`, 3 `<tr>`, `<td>futures</td>` / `<td>forex</td>`.
- `tsc -b` exits 0 and `vite build` succeeds (both failed before).
- Deploy: `make ui` (owner-run; content-hashed assets → hard-refresh).

## [1.49.8] — 2026-07-15 — futures order placement silently drifted to a new front-month contract, orphaning a held position; a live IBKR side-normalization bug; dashboard hid two same-symbol futures contracts as unexplained duplicates

### Why
Owner-reported live anomaly on itrader: MCL showed as two positions in the
CLI (`positions`) and as six flickering rows in the dashboard, one described
as "the short" with no stop despite a stop having just been placed for it.
Root-caused to three compounding bugs, none of them display-only:

1. Every futures order placement (`place_market_order`, `place_limit_order`,
   `place_stop_order`, `place_stop_limit_order`, `place_bracket_order`,
   `close_position`) resolved its IBKR contract via `resolve_front_month`,
   which always returns whatever IBKR's CURRENT front month is (auto-rolling
   early within 5 days of expiry) — with zero regard for which contract an
   existing position is actually held in. Once the front month rolled past a
   held contract, any further order for that symbol silently targeted a
   *different* contract: a protective stop meant for an existing short landed
   on a new contract instead, leaving the real position naked and opening an
   unrelated new position under the same display symbol. `held_qty` (used by
   `close_position`) made this worse — it matched only the FIRST
   same-symbol contract it found and stopped, so `close_position` could never
   even see, let alone flatten, a second contract.
2. `map_position` (`api.py`) dropped the `expiry` field that `normalize_position`
   already attached for futures, so the dashboard/CLI had no way to show
   *why* two "MCL" rows existed — they looked like an unexplained duplicate
   rather than two distinct contract months.
3. `PositionsTable.tsx` keyed each row on `pos.symbol` alone. Two positions
   sharing a symbol collide on that React key; reconciling that across
   repeated `/status` polls is what produced the flickering 6-row duplicate
   display in the dashboard (the CLI, which doesn't use React keys, only
   ever showed the real 2).

Separately, an IBKR-side case-sensitivity bug was found in passing: order
`side` was matched with `"BUY" if side == "buy" else "SELL"` at every
placement call site — any non-exact-lowercase side (e.g. `"BUY"`, `"Buy"`)
silently resolved to `SELL`, a wrong-direction trade with no error. The
Alpaca adapter fixed the identical bug (`side_enum`) previously; IBKR's TIF
got the matching `normalize_tif` fix, but `side` never did until now.

### Fixed
- `aitrader/brokers/ibkr.py` (1.5.1 → 1.6.0):
  - `normalize_side()` — case-insensitive side normalization that RAISES on
    an unrecognized value instead of silently defaulting to `SELL`. Replaces
    every `"BUY" if side == "buy" else "SELL"` call site (order placement,
    plus the `get_historical_executions` BOT/SLD filter).
  - `held_contracts()` (new) — returns every DISTINCT contract (by conId)
    matching a canonical symbol with a nonzero position, not just the first
    match; checks both IBKR position feeds per-conId (same anti-desync logic
    the old single-contract `held_qty` used).
  - `held_qty()` — now sums across `held_contracts()` instead of reading one
    arbitrary matching contract.
  - `make_contract()` futures branch — now prefers the symbol's single held
    contract over `resolve_front_month` when exactly one exists (so an order
    on an existing position always targets what's actually held, never a
    fresh front-month lookup); RAISES if more than one distinct contract is
    held under the symbol rather than guessing which one an order should
    hit. Falls back to `resolve_front_month` only when nothing is held (a
    genuine fresh entry) — unchanged behavior for the common case.
  - `close_position()` — flattens EVERY held contract for the symbol (was:
    one `make_contract` call that could miss or mismatch), each against its
    own actual contract. Returns the usual single order dict when one
    contract closed, or `{"count": N, "orders": [...]}` when more than one
    was — the multi-contract case is now visible rather than silently
    dropping a leg.
  - `normalize_order()` — futures orders now carry `expiry`, so
    protective-order matching (below) can tell which contract an order
    belongs to.
- `aitrader/api.py` (0.7.0 → 0.7.1):
  - `map_position()` now carries `expiry` through instead of dropping it.
  - `map_order()` now carries `expiry` through.
  - `enrich_positions_with_protective_orders()` — when a position carries an
    expiry, only matches a protective order carrying the SAME expiry; two
    same-symbol futures contracts can no longer have a stop cross-attached
    to the wrong one (or double-attached to both).
- `aitrader/mcp/broker_server.py` (0.10.4 → 0.10.5): `close_position`
  docstring documents the new `{count, orders}` multi-contract return shape.
- `bin/positions` (2.0.4 → 2.0.5): when a symbol appears more than once
  within a section, appends the expiry (`YYYYMM`) to disambiguate instead of
  showing two identical-looking rows.
- `ui/` (1.6.0 → 1.6.1): `PositionsTable.tsx` rows now key on
  `symbol|expiry|side` instead of `symbol` alone (fixes the React
  duplicate-key flicker); the symbol cell shows the expiry for any futures
  position, matching card-futures.md's "track time-to-expiry on every
  position" guidance instead of only surfacing it on collision.
- `docs/broker-ibkr.md`, `docs/api.md`: documented the held-contract
  resolution rule, the `{count, orders}` `close_position` return shape, and
  the `expiry` field end-to-end.

### Known follow-on (not fixed here)
- `AllocationPanel.tsx`'s per-position chart-legend slices are also keyed on
  bare `symbol` (`key: p.symbol`), the same pattern that caused the
  `PositionsTable` bug — lower severity (cosmetic chart legend, not a
  trading-relevant display) and left alone for now.
- No live verification against itrader's actual IBKR session was done (no
  access from this box) — the diagnosis is from static code reading. Owner
  should confirm the two MCL contracts' actual expiries match this theory
  before relying on the fix in production, and decide whether the orphaned
  leg from before this fix needs manual reconciliation (this fix does not
  retroactively touch existing orders/positions).

## [1.49.7] — 2026-07-14 — daily report Activity table: the reason column was a wall of text, and partial fills of one order showed as separate rows

### Why
Owner feedback on a live daily report email flagged two problems in the same
table. First, buy/sell rows carried the agent's full journal-style rationale
verbatim — multi-sentence theses with sizing math and risk framing meant for
the notebook, not a scannable ledger ("remove reason for buy - or make it 1
liner ... this is wrong"). Second, a single logical order that filled in
pieces (4 AAVE/USD buy fills at 01:10, a stop that filled as 2 AAVE/USD sells
at 13:05) rendered as that many separate rows, each repeating the identical
reason text ("if its the same symbol at the same time for the same reason
... then combine the entries"). Both are the same root issue: the table was
built one row per broker fill instead of one row per decision.

### Fixed
- `bin/aitrader-report` (1.1.0 → 1.1.1):
  - `reason_oneline()` — the Reason cell now shows only the first sentence of
    the recorded reason (splits on the first ". " so bare decimals/ratios
    like `297.89` or `0.19:1` don't trigger an early cut), hard-capped at 160
    chars with a trailing "…" if that sentence itself runs long. The journal
    still holds the full text — this only shortens what the emailed table
    displays.
  - `merge_fills()` — fills sharing the same side, symbol, reason text, and
    displayed HH:MM collapse into one row before rendering: qty sums, price
    becomes the qty-weighted average, cost/P&L sum. Applies uniformly to buys
    and sells via the existing merged `timeline`, so a stop that fires as
    multiple IBKR fills reports as a single Sell line.
  - Verified with a throwaway script (`/tmp`, not committed) that fed both
    functions the exact rows from the reported email (the MPC/XOM/MCL reason
    strings, the 4 AAVE buy fills, the 2 AAVE sell fills) — confirmed the
    one-line headline extraction and that merged qty/price/P&L reconcile
    exactly to the sum of the underlying fills.
- `docs/report.md`: documented the one-line reason + fill-merge behavior and
  added both as design invariants not to regress.

## [1.49.6] — 2026-07-13 — IBKR stock session close mis-parsed the modern liquidHours format; `stock: open` stayed true ~4.5h past the real 16:00 ET close

### Why
Owner, watching itrader live: "its 4:25pm CT and it still shows equities
open." Pulled itrader's actual `get_available_types` results straight from
its session transcript rather than trusting the claim at face value:
confirmed live at **20:54:03 UTC (16:54 ET, 54 minutes past the real close)**
it was still returning `"stock": true`. itrader's `extended_hours` is never
enabled for this instance (never passed at the `IBKRBroker(...)`
construction site in `broker_server.py`), so `stock` should have flipped to
`false` the instant the session left `regular` — this was not a labeling
ambiguity, it was wrong.

Root cause: `session_close_from_gateway` (the function that reads SPY's
`liquidHours` from IBKR to compute today's real session close, feeding
`market_session_now`'s `now < close_utc` check) had its own bespoke,
slice-based parser that assumed the LEGACY `YYYYMMDD:HHMM-HHMM` shape. IBKR's
actual current format is `YYYYMMDD:HHMM-YYYYMMDD:HHMM` (a second date stamp
on the close side too) — confirmed already documented in this repo
(`docs/broker-ibkr.md`, written when the sibling forex/futures function was
built). Under that shape, slicing "the characters after the close-side '-'"
lands on `20260713:1600` (the date, not the time): `hour=int(close_part[:2])`
read `20`, `minute=int(close_part[2:4])` read `26` — computing a session
close of **20:26 ET instead of 16:00 ET**, a 4h26m overshoot. `market_session_now`
kept returning `"regular"` (not even `"extended"`) for that whole stretch, so
`get_available_types` kept reporting `stock: true` until nearly 8:30 PM ET,
every single trading day, since whenever this path was last touched.

The forex/futures sibling (`class_windows_from_gateway`) never had this bug —
it already used the shared `parse_trading_hours` helper (regex-based,
explicitly handles both the modern two-date and legacy one-date shapes). The
stock path had its own separate, older, narrower parser that was never
migrated to the shared helper when the modern-format handling was added
elsewhere.

Real-world impact: itrader's own reasoning wasn't fooled (its journal
narrative correctly said "Post-close" the same cycle it received `stock:
true` from the tool) — the model's own judgment already discounted the
wrong signal. But relying on a smarter model to silently route around a
broken fact is not a fix, and a weaker model (atrader/gemma) has no track
record of catching this kind of implicit contradiction reliably.

### Fixed
- `aitrader/brokers/ibkr.py` (1.5.0 → 1.5.1): `session_close_from_gateway`
  rewritten to call the shared `parse_trading_hours(det.liquidHours,
  det.timeZoneId or "US/Eastern")` — same helper `class_windows_from_gateway`
  already uses for forex/futures — instead of its own inline parser. Finds
  the window whose local start-date matches `target_date` and returns its
  `end_utc`; `None` (unmatched / gateway-confirmed CLOSED date) preserved
  exactly as before.
- No other files changed — `market_session_now`, `get_available_types`,
  `get_market_session` all call this function unchanged; the fix is entirely
  inside what it returns.
- Verified via a throwaway script (`/tmp`, not committed — reproduces the
  exact bug with a synthetic modern-format liquidHours string, not real
  IBKR data): old parser → `2026-07-14T00:26:00Z` (wrong, matches the
  observed live symptom's magnitude); new parser → `2026-07-13T20:00:00Z`
  (correct 16:00 ET). Also verified: legacy `YYYYMMDD:HHMM-HHMM` format
  still parses correctly (backward compatible), a gateway-confirmed
  `CLOSED` date still returns `None`, and a date with no matching entry
  still returns `None` rather than a stale window. Could not exercise the
  live `reqContractDetailsAsync` call itself — `ib_async` isn't installed in
  this source-tree checkout (paper-account/gateway-only optional extra) —
  so this verifies the parsing logic exhaustively; the owner's post-deploy
  observation is what confirms the live IBKR round-trip end to end.
- Deploy is OWNER-run (build+install+restart) — prepared in `/src/aitrader`
  only, not yet deployed as of this writing.

## [1.49.5] — 2026-07-13 — snapshot CSV gets day_range_pct: a volatility-normalized fact, so a mid-cap's move stops losing to a penny stock's on raw %

### Why
itrader (owner's wife, Julie, asking about small/mid-caps it never surfaces)
self-diagnosed a real structural gap in its own reasoning: ranking the
12,941-name stock universe by raw `pct_1d`/"biggest % move" is mechanically
won by low-priced names every time — a $4 stock can physically swing a
larger % than a $300 one on the same dollar move, so a genuine, tradeable
move in a quality mid-cap can't make a raw-%-move top-3 cut. It named this
the same blindness that hid MPC (this account's best trade that day) for
five straight cycles, and asked to "build a screen filtered by tradeable
geometry (volatility under ~5% of price, real dollar volume) rather than
raw % move."

That capability already mostly exists — `rank_instruments` ranks/floors by
any snapshot column, and the agent already has full sandbox access to
derive whatever it wants from the CSV (it had just done exactly that for
ATR). But there was no CHEAP, always-there column for "how much has this
actually moved today, normalized for its own price level" — every agent
would have to hand-derive it from day_high/day_low/price in a scratch
script every time instead of it just being there, same reasoning that
already motivated adding pct_intraday/gap_pct/range_pos (CHANGELOG 1.40.0).

### Added
- `aitrader/mcp/broker_server.py` (0.10.3 → 0.10.4): new snapshot CSV column
  `day_range_pct` = (day_high − day_low) / price × 100 — today's high-low
  spread as a percent of price. Pure arithmetic off fields the row already
  carries; blank under the exact same condition as pct_intraday/gap_pct/
  range_pos (bar hasn't rolled to today yet). Immediately usable as
  `rank_instruments(by="day_range_pct", ...)` — no new tool, just a new
  column value the existing `by` parameter already accepts dynamically.
  Docstrings (`get_all_snapshots`, `rank_instruments`) updated with the
  column and its purpose.
- Still a raw FACT, not a quality score: it says how much a name moved
  relative to itself today, nothing about whether that move is "good" —
  the agent still ranks, floors, and decides entirely on its own. No
  pre-picked shortlist, no threshold baked into infra.
- Verified via a throwaway script (`/tmp`, not committed — synthetic
  snapshots for a $4 and a $300 name, not real market data): the column
  correctly normalizes the two to comparable magnitudes, is blank exactly
  when the bar hasn't rolled to today, and `rank_instruments(by=
  "day_range_pct")` ranks by it end-to-end without any other code change.
- Deploy is OWNER-run — prepared in `/src/aitrader` only, not yet deployed.

## [1.49.4] — 2026-07-13 — rank_instruments' exclude_held re-fetched broker positions on EVERY call; cached it

### Why
Owner reported `rank_instruments` "taking a VERY long time each time" on
itrader (IBKR). Measured actual latency from itrader's own session
transcripts (matching each `tool_use` to its `tool_result` timestamp):
~21% of calls took 3-9s against a typical ~0.1s, with no correlation to
`asset_type` or CSV size — the 1-2KB forex/futures CSVs were slow just as
often as the 1.4MB stock one, which ruled out CSV parsing as the cause.

Root cause: both `rank_snapshot_csv` (single-lens) and `_rank_multi_lens`
call `broker().get_positions()` on every invocation to build the
`exclude_held` filter set — not once per cycle, once per `rank_instruments`
call (THE LOOP's step 3 makes 2 calls per open type: floorless + floored,
so 4-8 calls/cycle across stock/futures/forex). For IBKR, `get_positions()`
can fall into `recover_portfolio()` (`ibkr.py`) whenever `ib.portfolio()`
returns momentarily stale/empty — a known `ib_async` cache-lag quirk — which
retries with up to 5 sequential `await asyncio.sleep(1.0)` once it sees
`GrossPositionValue >= $1000`. itrader currently holds ~$40k (VLO + XOM),
so that gate is live. Alpaca's `get_positions()` is a plain REST call with
no retry loop, which is why atrader never showed this. (A second,
independent contributor — clyde running 25+ qemu test VMs alongside
vLLM, swapping under memory pressure — caused a separate ~17-18s stall
observed across EVERY MCP tool, not just this one; owner resolved that
host-side before this fix, so it's out of scope here.)

### Changed
- `aitrader/mcp/broker_server.py` (0.10.2 → 0.10.3): added `_held_symbols()`
  — a 60s-TTL cache in front of the `exclude_held` lookup, used ONLY by
  `rank_instruments`'s two internal call sites. The public `get_positions`
  MCP tool (RECONCILE, order-fill confirmation) is untouched — still always
  live — so nothing safety- or fill-critical can see stale data; a
  minute-stale held-set can only affect whether an already-held name is
  also shown as a ranking candidate, never an order/position record.
  Verified via a throwaway script (stub broker + synthetic CSV, not
  committed): 5 rapid `rank_instruments`-style calls now cost 1 broker
  round-trip instead of 5, exclude_held filtering still excludes the right
  symbol, cache still correctly expires and re-fetches after the TTL, and
  `exclude_held=False` still bypasses the broker entirely.
- No change to `recover_portfolio()` or any IBKR sync logic — that
  mechanism is correct for RECONCILE; this fix only stops paying its cost
  redundantly from a candidate-ranking filter that doesn't need
  millisecond-fresh positions.
- Deploy is OWNER-run (build+install+restart) — a repo edit alone does not
  change what either live agent runs.

## [1.49.3] — 2026-07-13 — step 6 JOURNAL never named the write tool; a resumed cycle skipped it entirely

### Why
Owner ran `make world` on atrader; the service restarted mid-sleep between
cycles. The resumed session (ccloop resume framing: "previous session may
have crashed") re-ran a full, complete-looking cycle — RECONCILE, SURVEY,
GATE, FORWARD EXPECTATIONS all rendered correctly as chat text — but never
called `journal_write`. Confirmed from the raw session transcript
(`*.jsonl`, scanned for every `tool_use` block): zero attempts that cycle,
not a failed or malformed call. No information was actually lost (the cycle
was a redundant re-derivation of the already-journaled prior state), but the
gap is real and would bite on a cycle that does contain a new decision.

Root cause: step 6 is the only step in THE LOOP whose forced artifact is a
tool call but which never names that tool. Every sibling step that requires
a call says so explicitly in backticks (2A: "submit ... via `prospect_ack`";
2C: "submit ... via `insight_hypothesize`") — step 6 named only
`position_record_upsert` (a secondary call) and otherwise only said "Write
what you did and why," which reads as an instruction to render text, not to
persist it. Same shape as two prior fixes to this doc
(`constitution-steps-not-prose`, `constitution-enforce-via-step-not-column`):
the weaker local model reliably complies with a prose-described *chat*
artifact and just as reliably drops a call that isn't named as its own
forced step.

### Changed
- `prompts/constitution.md` (`ask_gpt` review obtained per
  `constitution-edit-protocol`; review flagged three secondary risks in the
  first draft — ambiguous `kind`, a premature call before the text was
  finished, and "lands" wording that could read as license to retry
  indefinitely — all three addressed in the landed wording):
  - Step 6: added "After assembling that complete text, call
    `journal_write(kind, body[, symbol, tags])` — `kind=\"reconcile\"` for
    this per-cycle entry, the full text above as `body` — exactly once,"
    plus "Rendering the text in your response does not persist it: step 6
    is NOT DONE until `journal_write` succeeds, no matter how complete the
    written text looked" — same enforcement idiom ("NOT DONE") used
    throughout the rest of the document, applied here for the first time to
    the step that had been missing it.
  - No change to `journal_write` itself (`journal_server.py`) — it already
    does the right thing (raises on an empty body rather than silently
    no-op'ing); the gap was purely that the constitution never told the
    model to call it by name.
- Deploy is OWNER-run (`make const`/`make world`) — a repo edit alone does
  not change what either live agent reads.

## [1.49.2] — 2026-07-13 — rank_instruments docstring: no quoted literals a weak model could imitate into a malformed native tool call

### Why
Owner spotted `rank_instruments` calls arriving corrupted in atrader's log
(`asset_type: "stock**,by:"`, `pct_intraday**,direction: "up**,n:3"` —
`AssetType` correctly rejected them; nothing in aitrader was ever fooled).
Traced to the root cause by copying the actual gemma4 native tool-call
parser (`vllm/parser/gemma4.py` in the local vLLM fork — the model is
served in a custom `<|"|>`-delimited format, not standard JSON) into a
throwaway script and testing candidate raw strings against it until one
reproduced the exact garbage character-for-character: the model opened and
closed its native string delimiter around TWO arguments' worth of content
at once, using a literal `**,` as an improvised (invalid) boundary between
what should have been separate arguments — self-diagnosed in its own
transcript ("I included the `**` ... trying to emphasize them").

Both failing calls (the pre-existing `by`/`direction` floorless call AND the
new `lenses` call) share something: this tool's OWN docstring shows their
example values wrapped in ordinary quote marks (`'up'`, `'down'`, `'abs'`,
`lenses="pct_1d:up,..."`) — the same convention nearly every other model
family uses for tool-call arguments, and NOT the native `<|"|>` delimiter
this specific model must use instead. A model pattern-matching its own
tool's documented example directly into the call it constructs would
produce exactly this failure. Self-recovering (both observed cases got a
clean, valid retry within 5-10 seconds — a token/latency cost, not a
correctness or blocking issue), so this isn't an emergency, but it's a
cheap, low-risk, in-aitrader's-own-code fix worth taking regardless.

### Changed
- `rank_instruments` docstring (`broker_server.py` 0.10.1 → 0.10.2): removed
  every quoted-literal example value (`'up'`/`'down'`/`'abs'`,
  `'stock'|'crypto'|...`, `lenses="pct_1d:up,..."`) in favor of either plain
  prose (`up or down ... or abs`) or backtick code-spans for placeholders
  (`` `<by>` ``, `` `<by>:<direction>` ``) — nothing left that reads as a
  copy-pasteable quoted string literal. Added an explicit line to the
  `lenses` doc: "No quote characters belong inside an entry itself."
  Scope: only this tool's docstring (aitrader's own code) — the shared
  vLLM chat template / tool-call parser is NOT touched by this change; that
  stack was investigated (confirmed the running service uses the model
  snapshot's bundled template, functionally identical to the standalone
  copy in `~/models/`) but left alone as out-of-scope shared infra.
- No behavior change — docstring only, verified the module still imports
  cleanly and the existing regression suite still passes unchanged.
- Deploy is OWNER-run (package build+install + restart) — a repo edit alone
  does not change what either live agent reads.

## [1.49.1] — 2026-07-13 — GATE completeness gets a mechanical count instead of a memory task

### Why
1.49.0 deployed and worked exactly as designed on the first live cycle:
atrader's survey correctly surfaced a full candidate set via the new
floored-cut lenses (13 unique stock names, ~9 crypto). But step 4's GATE —
which has always required one row per survey-surfaced name — dropped ~80%
of them (13+9 surfaced, 4 GATE rows written). itrader, given a
similarly-sized candidate set the same morning, wrote 12 fully-reasoned
GATE rows with zero drops — direct evidence this is a completeness gap
specific to the weaker model at this candidate volume, not a wiring
problem (the shared infra now hands both agents the identical, complete
set — that part is proven working).

Diagnosis: GATE's *existence* is a forced step (never skipped) — GATE's
*completeness* was enforced only by a prose consequence ("a survey-surfaced
name with no row = step 4 NOT DONE") with nothing mechanical backing it, no
number the model could check its own row count against. Same shape as the
original step 3(b) gap this session already fixed once, one level
downstream, and not yet given the same treatment.

### Added / Changed
- `rank_snapshot_csv`/`_rank_multi_lens` (`broker_server.py` 0.10.0 →
  0.10.1): multi-lens `rank_instruments` calls now return `unique_movers` —
  the DISTINCT symbol count across every requested lens combined (a name
  topping two lenses counts once, not twice). Computed from data the
  function already has in hand; no new tool, no new call.
- `prompts/constitution.md` (`ask_gpt` review obtained per
  `constitution-edit-protocol`; review flagged and we dropped an initial
  "explain your collapses" escape-hatch draft as a real loophole — it would
  have let the model explain away exactly the drops this fix targets, and
  risked teaching a false "same sector = same candidate" equivalence — the
  landed version is a strict count match, no exceptions):
  - Step 3(c): "Also record its `unique_movers` count."
  - Step 4(c): "For each type, the number of GATE rows whose symbol is one
    of step 3(c)'s floored-cut names must equal that call's `unique_movers`
    — a row covering more than one symbol counts once, not per-symbol."
  - Two sentences total, no new lettered sub-step, no new table column —
    deliberately narrow given this doc's growth history (~51% in the 2 days
    before this session; every prior addition, including this one, has been
    evidenced by a specific live failure, never spec work — see
    `constitution-stripped-to-mechanics`).
- Verified: stubbed regression with a fixture specifically designed for
  partial lens overlap (one symbol topping two lenses) confirms
  `unique_movers` dedupes correctly (naive per-lens sum 4 → true union 3),
  not just "returns the same number as before." Live smoke test against the
  real universe: 12 per-lens slots (3 × 4 lenses) → `unique_movers=10` (2
  genuine duplicates), matching the exact symbols from the live cycle that
  exposed the bug (BMNU/VEEE/AGEN/AXTX/JLHL/KORU/MU/QQQ/SNDK/AMIX).
- Scoped deliberately narrow, not claimed as full GATE completeness: this
  covers the floored-cut set specifically (the population actually observed
  being dropped) — NOT the floorless top-3 or ACT candidates, which stay on
  the existing prose-only requirement per `ask_gpt`'s review (a smaller,
  already-working memory burden; expanding the mechanical check to cover
  them too is future work if the same failure shows up there).
- This is an explicit TEST of a hypothesis, not a guaranteed fix: does
  handing the weak model a hard, checkable number fix GATE completeness (a
  forcing-mechanism gap, consistent with every prior finding in this
  project), or does it persist even with the number in hand (evidence of a
  raw capability ceiling for this model at this candidate volume, which
  would need a different kind of fix — e.g. tool-side pre-populated GATE
  row stubs, per `ask_gpt`'s longer-term recommendation)? Next cycle's
  journal is the evidence either way.
- Deploy is OWNER-run (package build+install + `make const` + restart).

## [1.49.0] — 2026-07-13 — rank_instruments gets multi-lens cuts; constitution makes the floored pass mandatory

### Why
Live transcript inspection (root-causing an unrelated question — "the market
is open, why didn't atrader evaluate any stock buy?") found atrader (local
vLLM/gemma) makes exactly ONE `rank_instruments` call per asset type every
cycle: FLOORLESS, `n=3`, nothing else. Constitution step 3(b) only REQUIRES
that floorless call; applying a floor afterward was worded as optional
("Floors are a lens you may apply AFTER..."), and atrader never exercises
that option. On a ~13,000-name stock tape, a floorless top-3-by-%-move is
almost always penny/warrant noise (verified live: a stock +172.7% on $4k
traded, another +81.4% on $1.6k, another +75% on a **$4** total) — correctly
passed as junk, and then nothing else about stocks is ever looked at.
itrader (opus) never has this problem because it never calls
`rank_instruments` at all: every cycle it writes its own sandboxed pandas
script against the raw CSV with its own ad hoc floor and multiple lenses
(biggest % up/down, most dollars traded, highest unusual volume) — exactly
what `rank_instruments` (1.38.0) was built to give the weaker model a
reliable, tool-call-shaped equivalent of. The constitution just never forced
the second call for the model that actually needs the tool to do it.

### Added
- `rank_instruments` / `rank_snapshot_csv` (`aitrader/mcp/broker_server.py`,
  0.9.2 → 0.10.0): new `lenses` param — a comma-string (or list) of `"<by>"`
  or `"<by>:<direction>"` (direction defaults `up`), e.g.
  `lenses="pct_1d:up,pct_1d:down,day_notional:up,rel_vol:up"`. Runs the
  shared filter pass (`min_price`/`min_volume`/`fresh_only`/`exclude_held`)
  ONCE, then sorts/truncates per lens, returning
  `{..., lenses: {"<lens>": {count, by, direction, excluded, movers}, ...}}`.
  Deliberately a FLAT list of short scalar strings, not nested JSON objects —
  gemma's tool-call JSON construction is unreliable past short scalar args
  (see `rank-instruments-tool`), which is the whole reason this tool exists
  instead of "rank it yourself in the sandbox." `lenses=None` (the default)
  is byte-identical to pre-1.49.0 behavior — the original single-lens code
  path is untouched, multi-lens is a new, separate, additive path.
- Verified: a stubbed regression test confirms the single-lens path's exact
  shape/ordering is unchanged, and a multi-lens call applies the shared
  floor once with correct per-lens `movers`/`no_data`. A live smoke call
  against the real current universe (12,939 stock rows) returned
  `day_notional:up` = MU/QQQ/SNDK/NVDA/SPY — matching, almost verbatim, the
  names itrader finds by hand in its own journal the same morning.

### Changed
- `prompts/constitution.md` (backup `.backup-20260713` taken first,
  `ask_gpt` review obtained per `constitution-edit-protocol` before landing —
  review flagged and fixed: a direct contradiction between (b)'s "may apply"
  and the new (c)'s "MANDATORY"; that a both-floors-at-0 call would satisfy
  "floored" in letter only; an underspecified required-artifact list; and
  one sentence reading as advocacy rather than mechanics — all incorporated
  before landing):
  - Step 3(b): "Floors are a lens you may apply AFTER..." → "Floors come
    only AFTER you have seen this unfiltered top — (c) below makes that
    pass MANDATORY, not optional."
  - New step 3(c): one more required `rank_instruments` call per type,
    `lenses="pct_1d:up,pct_1d:down,day_notional:up,rel_vol:up"`, `n=3`, and
    a `min_price`/`min_volume` of the agent's choosing with **at least one
    greater than 0** — its own forced sub-step with its own "= step 3 NOT
    DONE" enforcement line (per `constitution-enforce-via-step-not-column`:
    a soft clause folded into an existing step is what a weak model reliably
    skips; a step with its own enforcement line is what it follows). Old
    (c) VERDICT renumbered to (d), text unchanged.
  - Survey table gains a column for the floored-cut result; the "Every cell
    holds what you READ" enforcement paragraph and step 4(b)/(c)'s
    cross-references ("every floorless top-3 name...") extended to cover it
    too, so names this surfaces actually flow into RANK/GATE.
- `rank_instruments` docstring: clarified that `direction` on an unsigned
  magnitude column (`day_notional`, `day_volume`, `rel_vol`) is a
  largest-first/smallest-first sort, not a bullish/bearish signal — flagged
  by the review as a real misreading risk for `day_notional:up` specifically.
- Deploy is OWNER-run (package build+install + `make const` + restart) — a
  repo edit alone does not change either live agent's behavior.

## [1.48.2] — 2026-07-13 — snapshot CSV: close the residual day_high/day_low violation on thin names

### Why
Verifying 1.48.1 live, itrader's own acceptance test (journal entries
378/379) found the arithmetic-impossibility rate dropped 14.3% → 3.83%
(496/12,939 rows) but did not reach itrader's stated PASS bar of ~0%.
Splitting that residual live: most of the movement (3,148 rows) was
legitimately-blank `day_high`/`day_low` (bar not yet rolled — 1.48.1 working
as designed, not a bug) miscounted as still-corrupt by a naive check; the
real remainder was ~230-500 rows where a bar that HAS rolled to today still
shows `price` outside its own `[day_low, day_high]`. Live re-pulls of the
named symbols (IYK/AVD/BRKU/OPTH) confirmed the mechanism: e.g. IYK's row
had `day_high=74.87` against `price=75.01`; a fresh pull minutes later showed
the vendor's own `dailyBar.h` had caught up to 75.03. This is the vendor's
same-session aggregate lagging the very latest tick by seconds — worst on
thin/leveraged/preferred names — not a session-mismatch (1.48.1's target).

### Fixed
- `aitrader/mcp/broker_server.py` (0.9.1 → 0.9.2), `snapshot_type_to_csv`:
  once `bar_is_today` and `price` are both established, widen `day_high` up
  / `day_low` down to include `price` if the vendor's own bar hasn't caught
  up yet. Not a guess: a print that genuinely happened today means today's
  true high is *at least* that print and today's true low is *at most* that
  print, so `day_low <= price <= day_high` (and `range_pos` in `[0,1]`) hold
  by construction afterward. Does not touch the not-yet-rolled branch
  (those fields correctly stay blank — 1.48.1's fix).
- Verified: extended the 1.48.1 stubbed repro with an IYK-shaped fixture
  (bar rolled today, `dailyBar.h` below the live price) confirming the widen
  + resulting `range_pos == 1.0`. Live re-check against the real, full
  current universe (12,939 rows, itrader's own exact Check-1 script):
  **0.00% corrupt**, down from 3.83% — itrader's stated PASS bar, met. All
  8 previously-named still-bad symbols (OPTH/BFH.PRA/AIFF/EWV/BBLG/IYK/
  BRKU/AVD) individually reconfirmed clean.
- Not changed: itrader's own permanent `get_snapshot`-before-order
  verification gate and Check-1 arithmetic-impossibility detector stay
  exactly as itrader designed them — this fix closes a specific residual,
  it does not (and shouldn't) argue the CSV never needs independent
  verification before an order.
- Deploy is OWNER-run — a repo edit alone does not change the live CSV.

## [1.48.1] — 2026-07-13 — snapshot CSV: stop pairing a live price with a stale dailyBar at/near the open

### Why
An `itrader` session root-caused a near-miss: the survey CSV written 2 minutes
after the open showed a fabricated "tanker breakout" (a real fundamental —
VLCC rates near-doubled — happened to agree with corrupted numbers) that
almost got sized and ordered before the agent noticed `prev_close` didn't
match Friday's close from `get_bars`.

Root cause: Alpaca's snapshot `dailyBar` rolls to the new session on a
symbol's FIRST *consolidated* print of that session, not at the bell. Written
soon enough after the open, most of the universe still carries the PRIOR
session's `dailyBar`/`prevDailyBar` while `latestTrade` is already live —
`snapshot_type_to_csv` paired that live price against the stale bar
unconditionally, so `prev_close` came out one session too far back (e.g. FRO
36.56 [Thursday] instead of 38.11 [Friday]) and `day_open/high/low/volume`
carried the prior session's range mislabeled as today's. On the observed
snapshot (12,914 rows): `price > day_high` in 6.2%, `price < day_low` in
9.6%, `range_pos` outside `[0,1]` in 14.3% — e.g. INSW's live pre-market
print of 89.9999 read against Friday's high of 88.54 as `range_pos` 1.28.
`rank_instruments(fresh_only=True)` did not filter these out: it checks
`last_trade_ts` (the TRADE's date, genuinely "today" for a pre-market print),
not the BAR's date — the wrong field for what it was trying to guard.

### Fixed
- `aitrader/mcp/broker_server.py` (0.9.0 → 0.9.1), `snapshot_type_to_csv` row
  builder: compare the bar's own timestamp to today's date
  (`bar_is_today`). When the bar has NOT rolled yet: `day_open/day_high/
  day_low/day_volume` (and everything derived from them — `rel_vol`,
  `day_notional`, `pct_intraday`, `gap_pct`, `range_pos`) go BLANK instead of
  silently carrying the prior session's values under today's label, and
  `prev_close` is sourced from the (stale-but-real) `dailyBar.c` itself
  rather than `prevDailyBar.c`, which would be two sessions back. Blank
  beats confidently wrong: downstream fields go null instead of poisoning
  every ratio computed from them, and `price > day_high` / `range_pos`
  outside `[0,1]` become structurally impossible (the bounding fields are
  blank whenever they aren't genuinely today's). `last_trade_ts` needed no
  change — it already tracked the PRICE's own provenance correctly; the bug
  was the other columns not carrying the same discipline.
- Updated `get_all_snapshots`'s docstring to describe the new blank-until-
  rolled behavior (previously said untraded names show "YESTERDAY'S" pct_1d
  — now they read a flat 0% and the range columns are blank, not a stale
  number under a misleading column name).
- Verified against a stubbed reproduction of the exact FRO/INSW scenario from
  the writeup (no live broker needed): `prev_close` now lands on the correct
  prior close, the range columns blank out instead of bounding the price
  impossibly, and an already-rolled control row is untouched byte-for-byte.
- Checked against all three brokers' snapshot shapes, not just Alpaca:
  MYSE's `dailyBar`/`prevDailyBar` are genuine last-2-bars (same latent bug,
  same fix applies) — IBKR's `dailyBar.t` is really "last ticker update," not
  a bar date, and it duplicates `prevDailyBar.c == dailyBar.c` already, so
  this change is a no-op there when connected and, on no-tick-yet, replaces a
  confident `0.0` placeholder with blank (a strict improvement).
- Not changed: `rank_instruments`'s `fresh_only` filter. With the row-builder
  fix, a stale-bar row's `by`-column is either correct (`pct_1d`, `price`) or
  blank — and blank already self-excludes via the existing `no_data` path —
  so there was no remaining failure mode left for `fresh_only` to guard
  against; no compensating filter needed downstream once the source CSV
  can't misrepresent a stale bar as today's.
- Deploy is OWNER-run (package build+install + restart the broker MCP
  process) — a repo edit alone does not change the live CSV.

## [1.48.0] — 2026-07-12 — constitution made paper/live-agnostic; mandate drops the VTI benchmark

### Why
Owner review of the constitution's opening: "You are the autonomous
portfolio manager for a **paper trading account**" and a House-fuses bullet
("Paper account only. The broker adapter refuses anything else.") baked
paper-specific language into the PROMPT, when the actual paper-only
enforcement lives entirely in broker code (`ibkr_connection.py::assert_paper`
verifies the real connected account ID; Alpaca's `paper=` flag selects a
physically separate endpoint) and is completely unaffected by anything the
prompt says. Owner wants ONE constitution text usable unmodified whether the
account is paper or eventually live — paper-specific wording in the prompt
serves no enforcement purpose and would just need editing later.

Separately: "why beat VTI? what happened to the success criteria" — the
mandate's benchmark line didn't match the actual operational goal already
in use as the ccloop harness's stop-hook criteria ("Grow the account...
by any means necessary"). First attempt at fixing this literally copied
that $1,000,000,000 figure into the constitution too — WRONG per the owner:
that number is the ccloop STOP condition, a harness concern, not the
agent's own identity; hardcoding it here would (a) imply a ceiling ("stop
trying once you hit $1B") the owner explicitly does NOT want, and (b)
create a second place needing an edit if the harness target ever changes.
Corrected to an open-ended, uncapped goal with no dollar figure at all.

### Changed
- `prompts/constitution.md` (31,427 → 31,481 B; backups
  `.backup-20260712-premandate` taken first, `ask_gpt` review obtained per
  `constitution-edit-protocol` before landing):
  - Para 1: "portfolio manager for a **paper trading account**" →
    "portfolio manager for **a brokerage account**."
  - Mandate: "grow the account and beat VTI, net of costs" → "grow the
    account, by any means necessary within the house fuses below, net of
    costs — judged on long-run compounded growth, never any single cycle's
    result." No dollar target, no ceiling — `ask_gpt`'s review flagged that
    "by any means necessary" unbounded could read as license to override
    the fuses themselves; "within the house fuses below" closes that
    reading without reintroducing an index benchmark or a cycle-by-cycle
    performance requirement (which would encourage forced trades).
  - House fuses: deleted the "Paper account only" bullet entirely — unlike
    every other fuse in that list, it was never a behavioral instruction
    the agent acts on; it's an infra fact enforced in broker code
    regardless of prompt wording, so it doesn't belong in a doc meant to
    read identically across paper/live.
  - Order-mechanics: "On the paper feed a marketable order fills
    GRADUALLY..." → "In this execution environment a marketable order
    fills GRADUALLY..." — same fill-latency guidance, no paper-specific
    framing.
- Verified: zero remaining case-insensitive matches for "paper", "VTI", or
  "live account" anywhere in `prompts/constitution.md`.
- Deploy is OWNER-run (`make const` or package install + restart).

## [1.47.0] — 2026-07-12 — new card-shorting; the edit-review protocol now covers cards, not just the constitution

### Why
Neither model reliably knows shorting is available — the long-only guard
kept it moot for weeks, and tonight's discovery arrived via a leading
question that got scrubbed (see `ibkr-long-only-guard-removed`,
`futures-zeros-and-mcp-bypass`) specifically to avoid biasing behavior. The
owner wants the CAPABILITY documented without any of that narrative: a
plain, neutral fact card, same category as `card-crypto`/`card-futures`/
etc. First draft ran through `ask_gpt` review and came back flagged for
exactly the failure this whole night was about — repeated
normalization/encouragement language ("not riskier by policy," "mirror of
a long," "stop discipline matters MORE") that reads as a nudge toward
shorting rather than a neutral mechanics statement, plus a factually
incomplete asymmetry claim (missed borrow/recall/dividend-owed/gap-through
facts). Rewritten as pure mechanics with all selection/sizing/stop POLICY
explicitly deferred to the constitution.

Separately, the owner extended the constitution-edit-protocol standing rule
(backup + higher-order-model review before landing) to cover cards too — a
card is read with the same authority as constitution text ("your card-*
notes are this account's hard-won per-asset evidence"), so a card that
reads as encouragement rather than fact is just as capable of biasing
behavior as a constitution edit, via a smaller file that's easier to add
without applying the same scrutiny.

### Changed
- New `prompts/ccmemory-seed/card-shorting.md` — states: this account
  supports short orders in borrowable stocks/futures; a stock short's max
  loss has no price ceiling (vs. an unlevered long's capped-at-investment
  loss); borrow availability/rate can change and a recall/margin change can
  force a cover; short seller owes dividends; a stop does not cap a short's
  loss (gaps/halts/squeezes fill through it); futures shorting is
  mechanically symmetric to a futures long; crypto cannot be shorted via
  this account's configured Paxos/ZeroHash spot route (a venue fact, not a
  policy); paper accounts may not realistically model live-account short
  frictions. Explicitly does NOT take a view on whether/when to short.
- Landed directly into itrader's live `.ccmemory` (immediate availability,
  no restart needed) in addition to the source seed directory (reaches
  atrader + any future instance via `make const`).
- ccmemory `constitution-edit-protocol` broadened: now covers
  `prompts/ccmemory-seed/*.md` (the curated cards), not just
  `prompts/constitution.md`. Same two steps — backup before editing an
  EXISTING file (moot for a brand-new card), review by a higher-order model
  (`ask_gpt` or `ask_fable`) before landing, asking explicitly whether the
  framing reads as neutral fact or as a behavioral nudge.

## [1.46.0] — 2026-07-12 — long-only guard removed: shorting was silently blocked on IBKR, by our own code

### Why
itrader's own session log said it plainly: *"shorting is blocked GLOBALLY on
this adapter... This account is long-only... Every 'short side' candidate in
my survey language has been unactionable this whole time."* Confirmed by
code inspection, not IBKR: `aitrader/brokers/ibkr.py::verify_position_for_sell`
was called from `place_market_order`/`place_limit_order`/
`place_stop_limit_order`/`place_stop_order` whenever `side == "sell"`, and
raised `ValueError("... would create accidental short")` any time the sell
qty exceeded held quantity — refusing every short-side stock/futures order
before it ever reached IBKR. This has nothing to do with IBKR account
permissions or exchange rules: `aitrader/brokers/alpaca.py` has zero
equivalent check (already documented in `docs/broker-data-feed.md` as "No
long-only enforcement" for Alpaca — a known asymmetry nobody had connected
to a live trading limitation until tonight). The guard was carried over
verbatim from `/src/trader`'s IBKR driver during the clean-room port
(present since aitrader's initial commit) and never revisited — exactly the
inherited-risk-engine-logic class of thing CLAUDE.md §8 says should never
have survived, and directly contradicts this project's own Locked Decision
that the agent owns ALL sizing/risk with NO fuses beyond paper-only (§3).
The constitution itself has ALWAYS written as if shorting were available
("longs AND the short side", "hedge, or short") — the agent was never told
this door was welded shut, it just silently failed every time it reached
for the handle.

### Changed
- `aitrader/brokers/ibkr.py` (1.4.3 → 1.5.0): removed `verify_position_for_sell`
  entirely and its 4 call sites. Also removed the `side="sell_short"`
  crypto-rejection special case in `place_limit_order` — it was a partial,
  inconsistent, UNDOCUMENTED workaround (bypassed the guard in 3 of 4
  methods, explicitly blocked only for crypto in the 4th), never exposed in
  the constitution or any MCP tool docstring (`side` was always documented
  as `buy`/`sell` only), so it was unreachable through the sanctioned
  interface regardless. `place_bracket_order` never had this guard — an
  existing inconsistency, now moot since nothing else has it either.
  `held_qty()`/`recover_portfolio()`/`get_forex_cash_positions()` are
  unaffected (still used elsewhere).
- A short that IBKR itself genuinely can't fill (e.g. crypto shorting isn't
  a real Paxos/ZeroHash capability) now surfaces as IBKR's own rejection —
  aitrader's driver no longer pre-empts it with a guess.
- `docs/broker-ibkr.md`, `docs/broker-data-feed.md` updated with the removal
  and its history.
- Deploy is OWNER-run — package install/restart, not `make const` alone
  (this is Python source, not the constitution).

## [1.45.0] — 2026-07-12 — IBKR snapshot fields fixed, bulk-bars CSV tool, closed broker-data path

### Why
Reading itrader's last session log (owner-directed audit) surfaced two
separate issues. First: a futures snapshot showed `latestTrade.s=0.0`,
`.t=""`, and `dailyBar.h/l/v=0.0` on every contract, read by the agent as
"no live futures data on this node." Code inspection found `latestTrade.s`/
`.t` and `dailyBar.t` were HARDCODED literals in `IBKRBroker.get_snapshot`/
`get_snapshots` — never read from the ib_async ticker at all, regardless of
whether real data was flowing (the h/l/v zeros are a separate, likely-genuine
market-data-subscription gap on this IBKR account/gateway for CME futures,
not fixable in code). Second, and more serious: earlier in the SAME session
the agent needed bars for ~400 stock symbols × 90 days, judged that pulling
that through the `get_bars` MCP tool would dump enormous JSON into its
context, found no bulk/CSV alternative, and instead discovered + curl'd the
DASHBOARD's own internal FastAPI backend (`aitrader-api.service`, a separate
service with its own IBKR connection meant for the UI, not the agent) to
fetch bars directly — bypassing the broker MCP entirely. Legitimate context
concern, unsanctioned side-channel: that API isn't a declared tool, isn't
guaranteed to stay consistent with the MCP data path, and its port is
dynamically allocated.

### Changed
- `aitrader/brokers/ibkr.py` (1.4.2 → 1.4.3): `get_snapshot`/`get_snapshots`
  now read `ticker.lastSize` → `latestTrade.s` and
  `ticker.lastTimestamp`/`ticker.time` → `latestTrade.t`/`dailyBar.t`
  (ISO-formatted) instead of the hardcoded `0.0`/`""`. Does NOT fix missing
  `dailyBar.h/l/v` on unsubscribed feeds — that's an IBKR account
  market-data-subscription question (Account Management, not code).
- `aitrader/mcp/broker_server.py` (0.8.2 → 0.9.0): new **`get_bars_csv`**
  tool — same args/routing as `get_bars`, but writes long-format rows
  (symbol, t, o, h, l, c, v) to a CSV on disk and returns `{path, count,
  symbols, columns, as_of}` instead of raw JSON, mirroring the existing
  `get_all_snapshots`/`get_type_snapshots` pattern. Removes the actual
  motivation for the API-bypass workaround.
- `prompts/constitution.md` (30,689 → 31,427 B; backup taken first per the
  new `constitution-edit-protocol` standing rule, and reviewed with
  `ask_gpt` before landing): new bullet in "What you have" —
  **"BROKER/MARKET DATA — ONE PATH"** — broker/market data comes ONLY
  through the declared broker MCP tools; the sandbox may process a file a
  tool produced, never fetch data itself; a bulk pull uses the CSV-returning
  tools; a tool genuinely unable to supply what's needed makes that step
  NOT DONE, never a substituted data path. Framed as a NOT-DONE outcome
  (per ask_gpt's review) rather than a bare prohibition, matching this
  document's own proven enforcement idiom (prose-only rules get skipped;
  mechanical/NOT-DONE consequences bind).
- New ccmemory standing rule `constitution-edit-protocol`: every future
  constitution.md edit requires a backup first and an `ask_gpt` review
  before landing.
- Deploy is OWNER-run: the broker/scheduler MCP changes need a package
  install + restart; the constitution needs `make const` (or the package
  install, which ships both).

## [1.44.1] — 2026-07-12 — get_market_schedule stops showing forex/futures on brokers that don't have them

### Why
Owner observed atrader (Alpaca execution broker) reading `get_market_schedule`
and seeing `forex`/`futures` sessions with `open_now`/`next_open` facts, even
though Alpaca has no forex or futures at all — `Alpaca.get_available_types()`
correctly omits those keys entirely ("Alpaca has no forex/futures"), but
`market_calendar.week_schedule()` (what `get_market_schedule` returns) is a
pure calendar function with zero broker awareness: it unconditionally builds
`stock`/`futures`/`forex`/`crypto` sessions for every caller. For IBKR that's
correct (it trades all of them); for Alpaca/myse it silently showed classes
that were never tradeable on that account, not just closed right now — a
schedule fact indistinguishable from a real one, exactly the kind of gap that
misleads session-start planning (ONCE PER SESSION step **C** reads this
schedule to plan the week's sleeps against).

### Changed
- `aitrader/mcp/scheduler_server.py` (0.4.0 → 0.4.1): new `BROKER_ASSET_TYPES`
  map (ibkr: all 5 classes; alpaca: stock+crypto; myse: stock only) mirroring
  each `Broker.get_available_types()` key set. `get_market_schedule` now
  filters `week_schedule()`'s `classes` dict to what `settings().broker`
  actually supports and adds a `broker` field to the response. An unrecognized
  broker value degrades to the unfiltered (pre-fix) behavior rather than
  hiding everything. `market_calendar.week_schedule()` itself is untouched —
  it stays a pure, broker-agnostic calendar function; the scheduler MCP (which
  already reads `settings()`) does the filtering, keeping ZERO trading logic
  and the broker-capability mapping a static fact table, not a live broker
  call.
- Verified via a standalone script (no broker connection needed): raw
  `week_schedule()` returns `{crypto, forex, futures, options, stock}`;
  filtered for `alpaca` → `{crypto, stock}`; `ibkr` → all 5; `myse` →
  `{stock}`.
- Deploy is OWNER-run (package install/restart, not `make const` alone — this
  is Python source, not the constitution).

## [1.44.0] — 2026-07-12 — news-check restored as a forced step (2B) + prospective memory (2A/5A)

### Why
Auditing the constitution for a `ccprospect` integration surfaced a regression:
`[1.36.0]`'s minimal-experiment rewrite correctly dropped the OFFENSE/DEFENSE/
PATIENCE posture machinery (prompt-encoded strategy — the model's judgment per
this project's own Hard Boundary), but it silently took the mandatory
"go check the news" forcing function down with it. Since then, step 4 DECIDE &
ACT only ever listed web search passively among "whatever helps" — no artifact,
no NOT-DONE gate, easy to skip forever without it ever showing in the journal.
The predecessor system (`/src/trader`) was burned before by not checking news
ahead of scheduled events; this constitution had quietly drifted back to the
same gap. Owner call: restore the process obligation only (mandatory search +
written findings + catalyst scope), leave posture/regime judgment with the
model.

### Changed
- `prompts/constitution.md` (27,408 → 30,689 B). Two new lettered loop steps,
  landed without renumbering the existing flat 0–7 sequence (steps 2–7 are
  cross-referenced by number ~25 times in the doc's prose):
  - **STEP 2A · PROSPECTIVE INBOX** (right after step 2 OPEN NOW) — resolves
    `ccprospect`'s inbox every cycle: one disposition per fired/due row via
    `prospect_ack`, complete only at `pending_count: 0`. Fail-open on tool
    error — never blocks RECONCILE/SURVEY/DECIDE/PROTECT.
  - **STEP 2B · CHECK THE NEWS** (right after 2A, before step 3 SURVEY) —
    mandatory web search of market/macro + every held/candidate symbol,
    written findings, NOT-DONE if no search line appears; CATALYST SCOPE
    sub-bullet forces stating what an event gates and what it does NOT.
    Deliberately does NOT restore OFFENSE/DEFENSE/PATIENCE or any default
    posture bias — only the act of looking is forced, the read is the model's.
  - **STEP 5A · FORWARD EXPECTATIONS** (right after step 5 PROTECT) — up to 3
    forward-expectation candidates per cycle from step 3/4 material, one row
    each; `NONE`/`NO_CONTRACT` sentinel required if none qualify.
  - House-fuses section: new bullet — existing safety fuses (naked position,
    liquidation cushion) outrank 2A/2B/5A; a prospective-memory or news-check
    hiccup never delays a stop or exit.
  - Loop intro states the exact execution order: `0,1,2,2A,2B,3,4,5,5A,6,7`.
  - Step 6 JOURNAL's artifact list and labeled-section set gain the 2A/2B/5A
    tables (`NEWS:` added alongside `RECONCILE:`/`SURVEY:`/etc.).
- `.ccprospect/integration.json` records the ccprospect binding
  (`shape: custom`, `binding_file: prompts/constitution.md`).
- Backups taken before each edit: `prompts/constitution.md.backup-20260712`
  (pre-2A/5A), `prompts/constitution.md.backup-20260712-prenews` (pre-2B).
- Deploy is OWNER-run (`make const`) — not done as part of this change; an
  already-running session keeps the old prompt until the next relay or a
  service restart.

## [1.43.0] — 2026-07-11 — the week ahead: per-class market schedule, read once per session

### Why
itrader, flat on Saturday evening, planned "redeploy Monday 09:30 ET" and
aimed its weekend attention there — writing off Sunday ~18:00 ET futures (and
17:00 forex) opens it never intended to look at. Not purely a judgment
failure: the toolset's ONLY forward-looking schedule fact was NYSE
`next_open`. Nothing could say "futures reopen Sunday evening" or "Friday is
a holiday" in advance — futures/forex halts became visible only once already
in effect (`get_available_types` booleans, now-only). The agent anchored on
the one future timestamp it could fetch. Owner call: import the calendar
knowledge and hand the agent the week's schedule ONCE at session start so it
is always in context.

### Changed
- `market_calendar.py` 0.2.0 → 0.3.0 (the old system's resolver, extended):
  `class_sessions`/`week_schedule` — stock/options from the NYSE library
  calendar (holidays + half-days), futures from CME_Equity (Globex Sunday
  18:00 ET opens, holiday-aware), forex as the rule-based Sun 17:00 → Fri
  17:00 ET week, crypto 24/7. Every class carries its `source` (library vs
  rule) so a degraded holiday-blind answer is visible as such; stock's closed
  weekdays in the window are listed (the "is Friday a holiday" answer).
  Degrades to weekday-window rules when pandas_market_calendars is absent.
- Scheduler MCP: new `get_market_schedule(days=7)` (clamped 1–14, ~2–4KB
  payload). Verified live on this Saturday: futures next_open Sun 07/12
  18:00 ET, forex Sun 17:00 ET, stock Mon 09:30 ET — exactly the facts
  itrader lacked.
- Constitution (27,408 B): ONCE PER SESSION gains **C** — read
  `get_market_schedule` once at session start (NOT each cycle) so every
  sleep is planned against real opens; step 7's long-sleep rule now ends
  BEFORE the earliest next open on that schedule — sleeping through an open
  you knew about is a step-7 failure.
- Deploy: package install + restart (`make world`/`full`) — `make const`
  alone ships only the constitution half.

## [1.42.4] — 2026-07-11 — verbose-TUI default reverted (installer seed + nodes verified)

### Why
The 1.41.3 `"verbose": true` seed made the expanded transcript the default in
the tmux attach — which is just the ctrl+o dump made permanent: full thinking
walls between every tool line. Owner verdict after living with it: worse than
the collapsed digest. The underlying grouping is stream-shape behavior (text
blocks segment the display — probe-established), which a display default
cannot fix; ctrl+o remains the on-demand lens.

### Changed
- install.sh: the run-dir `.claude/settings.json` seed is back to
  `{"model": "<model>"}` only.
- Nodes: atrader's run-dir `.claude/` was removed by the owner (harmless
  there — clyde forces `--model opus` plus the env pin); itrader's
  `settings.json {"model":"opus"}` verified intact and verbose-free — it has
  no clyde, so that file IS its model selection and must stay.
- extras/local_claude.md + the topology memory record the experiment as
  tried-and-reverted so it doesn't come back.

## [1.42.3] — 2026-07-11 — RETIRED manifest: stale agent memories purged by BOTH deploy paths

### Why
itrader was observed capping every sleep at ~1700s, citing its own recorded
lesson (wait-seconds-1800s-abort): under the pre-1.41.1 scheduler any wait
over ~1800s was killed by the client's idle watchdog, and the agent had
correctly learned to duck the ceiling. That ceiling is FIXED (1.41.1
heartbeat, verified live at 3600.001s), so the lesson is now false and
throttles cadence on any node still carrying it. The owner deleted itrader's
copy by hand; the deploy path must do it everywhere else. install.sh already
had a retirement mechanism (inline RETIRED_NOTES) but `make const` — the
everyday deploy — never processed it, and an inline list can't be shared.

### Changed
- New `prompts/ccmemory-seed/RETIRED` — shared retirement manifest (one name
  per line, `#` comments): the 16 legacy lesson-* names moved out of
  install.sh, plus `wait-seconds-1800s-abort` and `wait-seconds-idle-timeout`
  (aliases of the fixed wait-cap lesson). Documented rule: append-only;
  agent-written names are retired ONLY when they encode a since-fixed
  infrastructure defect (owner-directed) — agent relearning that is still
  true is never touched.
- install.sh: RETIRED_NOTES now read from the manifest (purge mechanism
  unchanged).
- Makefile `const` (owner-directed edit): purges manifest names from the
  run-dir store after the card refresh; clears the ccmemory index when
  anything was seeded OR removed. Verified against a scratch RUN_DIR:
  planted stale notes removed, agent-authored survivor untouched, index
  cleared.
- Node state at ship time: atrader and itrader stores both verified clean —
  the manifest is the guarantee for every other clone/instance.

## [1.42.2] — 2026-07-11 — journal UI: REVIEW/GATE tables render as tables (blank-line normalizer)

### Why
The agent opens its step-4 tables directly under a section label ("REVIEW:")
or inside a list item ("- GATE:"), first pipe row on the next line. The
journal body is correct markdown (verified in the DB — real newlines, proper
delimiter row), but remark-gfm treats a pipe row following a non-blank line as
lazy paragraph continuation, so the table never parses: the dashboard showed
run-on pipe soup for REVIEW and GATE while the top-level SURVEY table rendered
fine. Display concern → fixed in the UI, not by asking the model to journal
differently; the DB body is the record and stays untouched.

### Changed
- `ui/src/components/JournalFeed.tsx`: `normalizeTables` inserts a blank line
  at every pipe/non-pipe boundary before the text reaches ReactMarkdown, so a
  table after a label line or list item always parses as its own block.
  Typecheck clean. Deploy: `make ui`.

## [1.42.1] — 2026-07-11 — REVIEW structure cell: a real swing point strictly below price, not the last print copied in

### Why
First cycle under 1.42.0 (journal id 298): the model pulled the bars — three
`get_bars` calls, the look happened — then filled the structure cells with the
current price: AAVE "HL 100.095" against a 100.10 print, UNI "HL 3.772"
against 3.77, a "higher-low" ABOVE the current price, definitionally
impossible. With fabricated structure, a red momentum thesis (UNI −1.6%) wrote
CONFIRMS · HOLD, and AAVE's row wrote structure 100.095 > stop 94.00 with
verdict HOLD — violating the trail rule stated as prose in the same bullet.
Prose tail-clauses don't bind the local model; cell-level NOT-DONE
consequences do. The 41K build carried exactly this counter-clause ("a
structure price equal to or above current is NOT a higher-low — it's the
current price copied in"); it hadn't been ported in the 1.42.0 fold.

### Changed
- `prompts/constitution.md` step 4(a) (26,129 → 26,736 B): new bullet — the
  structure cell holds a REAL prior swing point, several bars back, strictly
  BELOW current price for a long (ABOVE for a short); a value at or within a
  hair of the current print = the cell is NOT filled = step 4 NOT DONE; "no
  swing point formed since entry" must be written as exactly that. Trail
  bullet hardened: a row whose structure price sits above the current stop
  with a verdict other than TRAIL or EXIT = step 4 NOT DONE.
- Deploy: `make const`.

## [1.42.0] — 2026-07-11 — REVIEW: every holding re-wins its place (thesis CONFIRM/FALSIFY + trail, one forced table)

### Why
The UNI position exposed the exit-side hole: the minimal build deleted the old
constitution's REVIEW machinery (per-holding thesis CONFIRM/FALSIFY → falsified
is a SELL) and the trail-winners pass, and neither came back with the spine or
the GATE graft. As the loop stood, a dead thesis had exactly one exit — the
broker stop, 11% below the UNI entry — and a green name (AAVE, +0.7%) sat on
its entry-era stop with nothing forcing the trail question. Owner's verdict:
no trader rides a dead thesis to the stop; fix it. Both mechanisms return as
ONE forced table (own clean sub-step — the form verified to bind the local
model: 1.21.0 trail table, 1.41.0 GATE table).

### Changed
- `prompts/constitution.md` (24,367 → 26,129 B): step 4 gains **(a) REVIEW**,
  one row per position, filled off this cycle's bars and the RECORDED intent
  (thesis judged against the agent's own words at entry, not a fresh story):
  thesis · entry→now % + structure (higher-lows or LOWER-lows) · CONFIRMS or
  FALSIFIES · verdict HOLD (number) / TRAIL stop → X / EXIT now. FALSIFIED →
  EXIT this cycle — a stop caps a loss, it is never a reason to keep a dead
  thesis; a patient-hold exception must be written with its break level. Green
  since entry → the row answers the trail question: higher-low above the
  current stop → `modify_order` the existing stop under it (crypto: real swing
  low, never the last candle); a winner on its entry-era stop is UNMANAGED and
  a green stop-out is a SUCCESS. A held name with no row = step 4 NOT DONE.
  Former (a)–(e) re-letter to (b)–(f); (f) now names REVIEW's EXITs/TRAILs
  explicitly; step 6 journal reproduces the REVIEW table.
- Deploy: `make const`.

## [1.41.3] — 2026-07-11 — local-model TUI: steps visible in the attached tmux (verbose default; clyde pin documented)

### Why
With the served model pinned into the opus slot (extras/local_claude, deployed
as /usr/local/bin/clyde), interleaved thinking works under ccloop — verified in
the live process env — but the attached tmux still shows one collapsed
"Thinking for Xm, calling ... N times… (ctrl+o to expand)" line per cycle. That
is Claude Code's in-flight rendering of a single long interleaved turn: a
constitution cycle is thinking + ~25 tool calls + a blocking wait with no
user-facing text, so everything groups under one expandable digest (the ⎿ NN%
sub-line is the 1.41.1 wait heartbeat's progress). Interactive sessions look
step-by-step because their turns are short — and the shim leaves --effort at
default while ccloop passes max — not because ccloop breaks rendering. The
steps exist; the default view hides them.

### Changed
- install.sh: the run-dir `.claude/settings.json` seed now includes
  `"verbose": true`, defaulting the TUI to the expanded view (the ctrl+o
  toggle) so steps render live in `tmux -L aitrader attach`. Existing nodes:
  add the key to `~/.local/share/aitrader/run/.claude/settings.json` by hand
  (the seed is no-clobber without --reconfigure); applies from the next
  session.
- extras/local_claude.md: now documents the shim — the opus-slot pin (why a
  bare ANTHROPIC_MODEL renders as a post-hoc digest), the ccloop rendering
  behavior, the ctrl+o/verbose controls, and the warning not to strip
  interleaved_thinking from the capabilities string.

## [1.41.2] — 2026-07-11 — GATE entries read the bars: a TAKEN on a new name cites its structure price

### Why
First live cycle under 1.41.0 (journal id 295, 15:39 CDT): the GATE table bound
the local model immediately — rows, numbers, an honest passed-before column
("~3.50 -> 3.82") — and the model promptly bought UNI/USD at +7.58%, seven
hours into the move it had watched all day, off the survey row alone; the
position was red within minutes. The table forced the decision but nothing
forced a look at the move's structure first: the model read the hesitation-tax
column as urgency instead of spent edge. The 41K build had exactly this guard
("pull 5/15-min bars, confirm CLEAN directional structure before entering any
mover") — it was cut in the 1.41.0 trim as part of the bloat. Wrong cut;
restored here in table-cell form.

### Changed
- `prompts/constitution.md` step 4(b), one new GATE bullet (23,864 → 24,367 B):
  a TAKEN on a NEW name requires pulling the name's 5/15-minute bars this cycle
  and writing the structure price (the higher-low / lower-high being entered
  beyond) in the row's action cell; stalling or reversing on heavy volume is
  the FAILED move; a TAKEN with no bars-read structure price = step 4 NOT
  DONE. The look is forced, the read stays the agent's (§2 split intact — same
  form as the 1.40.0 look-first survey). Columns unchanged (enforcement as its
  own clause, not a new column, per the enforce-via-step lesson).
- Deploy: `make const`.

## [1.41.1] — 2026-07-11 — scheduler waits survive the client's 1800s idle watchdog (progress heartbeat)

### Why
Live transcript (atrader, 7/11): seven waits died with `MCP server "scheduler"
tool "wait_seconds" sent no response or progress for 1800s; aborting` — a
`wait_seconds(7200)` and a 90-minute `wait_until` both killed at exactly
1800s. The Claude Code client aborts any MCP tool call that stays silent for
1800s; our waits sleep silently, so every sleep over 30 minutes died. The
agent saw tool errors mid-loop, re-issued waits, and eventually self-clamped
to 1799/1790-second sleeps — journaling "maintaining 30-minute leash" as if it
were judgment when it was the harness ceiling. The constitution's earned
weekend leash (~2h) was structurally unreachable. Diagnosed and fixed in the
predecessor repo (its session_state.md §8, scheduler 0.4.0) but the fix never
crossed the rebuild — this port closes that gap.

### Changed
- `aitrader/mcp/scheduler_server.py` 0.3.0 → 0.4.0 (faithful port of the
  predecessor fix; the files were otherwise identical): `_sleep_until` emits
  `ctx.report_progress` every `PROGRESS_PING_SECONDS` (60s) while sleeping,
  resetting the client's idle watchdog; `ctx: Context` threaded through all
  four wait tools (FastMCP injects it — tool schemas unchanged for the model);
  a `report_progress` raise is swallowed so a missing progressToken can never
  break the wait itself.
- Deploy: package install + service restart (`make world`/`make full` + restart
  aitrader) — `make const` does NOT ship it. Verify by watching one >30-minute
  wait return `woke_reason: condition_met`.

## [1.41.0] — 2026-07-11 — GATE becomes a forced table: TAKEN or a number (the appetite graft)

### Why
Saturday live evidence (atrader journal ids 285–294): UNI/USD topped the
agent's own floorless survey six consecutive cycles (+5.8%→+6.9%, day-notional
$4k→$14.7k) and never once appeared in RANK; GATE read "No new entries.
Maintaining patience." — no number — while 82% of equity sat in cash with
$101k buying power journaled and untouched. The "patience" stance wasn't even
a current decision: the ccloop relay prompt injected the previous session's
dying posture ("POSTURE: PATIENCE", "Buys: DISABLED" — vocabulary from the
pre-1.36.0 build) and the model templated it forward cycle over cycle. Asked
directly, the agent's own post-mortem named the three failures: waiting for
confirmation that only exists after the move, "patience" as a shield, and
repeating the prior verdict instead of deciding fresh.

The 1.39.0 spine's GATE was prose, and prose is dodgeable — the same lesson as
trailing (1.21.0): enforcement binds this model only as a forced table in its
own sub-step. The 41KB aggressive build is NOT restored: it stated the
deploy-default four times over (mandate, posture step, gate prose, lenses),
and its OFFENSE/DEFENSE/PATIENCE posture machinery is the source of the very
stance-vocabulary this failure rode in on. The graft states each restored idea
once, inside the artifact layer. It forces the DECISION, not the trade — a
pass with a real number still passes everything.

### Changed
- `prompts/constitution.md` (21,536 → 23,864 B; pre-graft state preserved as
  `constitution.md.backup-20260711`):
  - Mandate: two-failure symmetry restored — a forced no-edge trade and
    idle/parked money cost the same. "No opinions about what to trade"
    honestly weakened to "no shortlist" (the gate now carries one momentum
    prior).
  - Step 4(a) RANK: every survey-surfaced name (ACT candidates + floorless
    top-3) must appear in the list, else step 4 NOT DONE.
  - Step 4(b) GATE: prose → FORCED TABLE, one row per survey-surfaced name
    plus the worst holding. Action cell = TAKEN (side · size) or the blocking
    NUMBER; "watch" is not a state; stance words are not numbers and a stance
    inherited across a session/relay is VOID until re-won; buying is never
    globally on or off. Passed-before column carries first-pass price → now
    (the hesitation tax, written down every cycle it recurs). Momentum prior:
    extended ≠ done, reject only the FAILED move; "it already moved" is not a
    number. Idle-money clause: cash + unused buying power above a small
    working buffer must win its place each cycle or get deployed.
  - Step 6 JOURNAL reproduces the GATE table in full.
- Deploy: `make const` (owner-run). Recommended alongside: restart atrader on
  a FRESH ccloop run (move `run/.ccloop/runs` aside first) so the contaminated
  "PATIENCE / Buys: DISABLED" relay summary stops being injected into every
  new session.

## [1.40.3] — 2026-07-11 — card-crypto carries no track record; contaminated memory removed

### Why
card-crypto was steering live coin selection with a per-name tier record
(six "profitable" names vs ten "catastrophic" ones), a 6.7% win rate, and a
"~$23.7k universe-restriction swing" — all mined from the predecessor
system's trade ledger. That ledger is inadmissible as trading evidence: its
window (Mar–Apr 2026) is covered by documented order-management bugs
(stop-loss exits silently dropped from the ledger so realized losses never
recorded, zombie/REARM stops manufacturing phantom positions, default-stop
overrides), so per-name P&L from it reflects engineering defects, not
markets. Agents were observed citing these tiers inside real buy/pass
decisions — static bug-derived data deciding which coins the account chases,
the exact inversion the constitution's Hard Boundary exists to prevent.

The fix removes the data AND the story about the data: the agent needs no
knowledge of a predecessor, a ledger, or a withdrawal — naming coins to
exonerate them keeps the association alive, and provenance forensics in a
force-read card is a permanent per-session attention tax. Incident history
belongs here, in the changelog, not in the agent's head. Standing rule: the
card carries market/venue mechanics and behavioral principles only — never a
quantified track record, never per-name judgments.

### Changed
- `prompts/ccmemory-seed/card-crypto.md` rewritten: all predecessor P&L
  removed (both name tiers, 6.7% win rate, $23.7k swing thesis,
  "exit-tightening disproven", weekend FIFO win-rate table, 14/28-day
  mean-reversion figures) with no withdrawal notice replacing them. Kept, as
  principles and mechanics: concentrate-and-defend, vol/momentum regime, the
  three behavioral hazards (chased "recoveries", re-entry after stop-outs,
  equity-width stops), venue coin-volume vs `day_notional`,
  weekend-as-priced-condition + stop-limit gap risk, anti-passivity closer.
- `.ccmemory/crypto-hard-lessons-provenance.md` deleted (asserted the tier
  record as "scars that are REAL"); its MEMORY.md index line removed.

## [1.40.2] — 2026-07-11 — `make const` also deploys the curated cards

### Why
`make const` only copied the constitution (-> CLAUDE.md); the run-dir
`.ccmemory` cards were seeded exclusively by `install.sh`, which `make install`
/ `make world` never invoke. So a card edit (prompts/ccmemory-seed/card-*.md)
had no path to a running node through make at all — it silently stayed the old
content (no-clobber seeding stranded it). This bit a live card deploy: `make
const` reported success while the deployed card was untouched.

### Changed
- Makefile `const` target: after deploying the constitution, refresh every
  `prompts/ccmemory-seed/*.md` into `$(RUN_DIR)/.ccmemory` (OVERWRITE — cards
  are canon) and clear the ccmemory index, before the restart — mirroring
  install.sh's card-seed logic. One `make const` now ships both the
  constitution and any card edits.

## [1.40.1] — 2026-07-11 — `make ui` guards its own `npm install`

### Why
On a fresh checkout (e.g. `/tmp/aitrader`), `make world` died at the `tsc`
step. `node_modules` is gitignored, and the `ui` target ran `npm run build`
(`tsc -b && vite build`) directly with no `npm install` — there was no local
`tsc` to run. It only "worked" in `/src/aitrader` because a prior
`install.sh`/`make ui` had already populated `node_modules` there. `make ui`
implicitly assumed `install.sh` had run once; a clean tree broke that.

### Changed
- Makefile `ui` target: install deps when they're absent — `[ -d node_modules ]
  || npm install --no-audit --no-fund` (same flags as install.sh:374) before
  `npm run build`. Guarded on `node_modules` so warm trees stay fast (no reinstall
  on every build). `make world`/`make ui` now build on a fresh checkout without
  needing `install.sh` first.

## [1.40.0] — 2026-07-10 — survey looks before it filters: day_notional column, excluded-counts on rank_instruments, floorless-first survey artifact

### Why
Transcript-verified failure (atrader, all afternoon 7/10): gemma surveyed
crypto with floors copied from its stock template — `min_price=1,
min_volume=1_000_000` — which are STRUCTURALLY empty on Alpaca crypto
(day_volume is venue coins: the only 1M+-unit pairs are sub-$1 memes, and
every $1+ coin prints a few hundred units). The tool honestly returned zero
rows every hour; the journal templated "None meeting filters · PASS: No
signals" while the venue's real tape had PEPE +6.7%, AAVE +5.6%, DOT +5.4% —
AAVE and SKY are Tier-1 names on the agent's own card. The agent judged
BEFORE it looked; the artifact let it. This matters beyond gemma: Alpaca
paper crypto is the only rehearsal for IBKR live crypto (Paxos/Zero Hash do
not paper), so the crypto survey loop has to actually run.

### Changed
- `snapshot_type_to_csv`: new `day_notional` column = price × day_volume in
  dollars, for stock (shares) and crypto (coins) — the cross-row comparable
  activity fact (1.4B PEPE units ≈ $4k; 1.26 BTC ≈ $80k — coin units were
  inverting the activity ranking). Futures/forex leave it empty: futures
  need the contract multiplier (their rows already carry `notional`
  exposure) and forex bars have no venue volume — no false numbers.
- `rank_snapshot_csv` / `rank_instruments`: response now carries `universe`
  (rows in the CSV) and `excluded` (per-filter removal counts: no_data /
  min_price / min_volume / stale / held), so `count=0` names its own cause —
  "your floor emptied the list", not "dead tape". Crypto results carry a
  `notes` field with the venue-coins caveat (parity with get_all_snapshots,
  which had it since 1.36.2 — the newer tool had lost the older tool's
  guard).
- Constitution step 3(b) is now "look FIRST, filter AFTER": the first ranked
  call per type is floorless and the survey row must quote its top 3 as
  symbol · %move · $notional; a floored zero-result must paste the
  `excluded` counts; the session's first crypto survey reads card-crypto
  (the CARD LINE previously fired only on entries, so a survey-blinded
  session never met the card). Judgment stays the agent's — the step forces
  the LOOK, never the verdict (§2: rank by fact = infra; opinion = agent).

## [1.39.1] — 2026-07-10 — get_fill_activities defaults to a 4-day window (kills the spill-file detour)

### Why
With no `after`, get_fill_activities returned the broker's entire activity
history; the result now exceeds the harness tool-result cap, so every fresh
session's reconcile produced a "too large — saved to file" spill the model had
to Read back. That extra hop is exactly where gemma face-planted this
afternoon: mis-typed the spill path (an older file's timestamp), file-not-found,
then a 158×-repetition drift loop emitting invented `<call:Read .../>` text —
a full session wedge (owner had to stop it; the native <|tool_call> token
never fired, so no parser could have caught it). Reconcile needs fills since
the last wake, not the account's life story.

### Changed
- `get_fill_activities`: `after` defaults to now-4d (covers weekend gaps);
  response includes `since` so the window is explicit; docstring points to
  transactions_read for deeper history. Explicit `after` still honored.

## [1.39.0] — 2026-07-10 — THE SPINE: RANK / GATE / BOOK sub-steps restore minimal disposition (experiment amended)

### Why
One dress-rehearsal day answered the pure-minimal question three independent
ways, all documented in the agents' own journals:
1. **Appetite** — the hesitation tax: itrader identified NVDA as the leader at
   ~204, sold what it held at 204.05, re-entered at 209.03 (~2.4% paid for
   refusing to hold risk while being right).
2. **Breadth** — one-bet books BY CHOICE: given the consolidated tape (284
   movers), a quoting-proof ranker, and the short side as a menu, both models
   still built single-name books (both the same name).
3. **Leverage** — $130k buying power journaled every cycle and treated as
   decoration ("only $4.5k cash anyway"); "unlevered" written as a virtue.
   The old text's "margin is a tool, not a last resort" was deleted with the
   aggressive build, and trained risk-aversion filled the vacuum.
Tools cannot fix disposition — the tool layer is complete and proven. Owner
call: restore the minimal spine now; the test week (Mon 7/13–Fri 7/17)
measures minimal+spine, which is the actual production candidate.

### Changed
- **Constitution step 4** gains lettered artifacts (clean-new sub-steps bind;
  numbering unchanged): **(a) RANK** — one ordered list: candidates BOTH
  directions + holdings + cash, correlated names = one bet; **(b) GATE** — a
  candidate that outranks cash or the worst holding gets TAKEN or the specific
  disqualifying NUMBER gets written ("wait" with no number is not an answer),
  and settled cash is NOT the budget — buying power is a tool bounded only by
  the liquidation-cushion fuse; **(c) BOOK** — largest same-driver cluster as
  % of equity, written every cycle (no cap — surfaced, not gated). HISTORY
  becomes (d) verbatim; order mechanics become (e).
- **Step 6 JOURNAL** reproduces the new artifacts (RANK list, GATE numbers,
  BOOK line). `constitution.md.minimal` re-frozen — the test-week baseline is
  minimal+spine.

## [1.38.1] — 2026-07-10 — rank_instruments: empty trade-ts means unknown, not stale

### Why
itrader's first 1.38.0 survey journaled forex/futures ranking to "0 rows":
IBKR-sourced snapshot rows carry NO last_trade_ts (verified: ES row's ts field
empty), and `fresh_only` compared empty < today = stale → entire asset classes
silently filtered to nothing. The agent handled it honestly (used its prior
read, disclosed), but a freshness filter must never eat classes whose venue
doesn't report trade timestamps.

### Changed
- `rank_snapshot_csv`: `fresh_only` drops a row only when its ts is PRESENT
  and pre-today — empty ts = freshness unknown = keep.

## [1.38.0] — 2026-07-10 — rank_instruments: mechanical ranking at agent-chosen parameters (owner design)

### Why
gemma's sandbox ranking step fails CONTINUOUSLY — its parser mangles long
quoted `python3 -c` one-liners (unterminated f-strings, malformed tool-call
JSON, bash EOF errors — watched live, repeatedly), so the whole-tape design's
"rank it yourself in the sandbox" collapses exactly where the weak model needs
it most, and cycles burn minutes on syntax retries. A tool call with a few
short scalar args is immune to that mangling. §2/§8-clean: infra sorts the
existing snapshot CSV by a RAW FACT at parameters the AGENT chooses per call —
it scores nothing, prefers nothing, keeps no house shortlist (the 1.34.0 trap
died with the vendor feed: this ranks OUR whole-tape data at the agent's own
floors, and the CSV stays for deeper cuts).

### Changed
- **`rank_instruments(asset_type, n=20, by='pct_1d', direction='up'|'down'|'abs',
  min_price=0, min_volume=0, fresh_only=True, exclude_held=True)`** — returns
  `{count, csv_age_seconds, filters, movers: [...]}` — inline JSON row objects
  with real numbers (wrapper-shape rule). Named rank_instruments, NOT
  "top movers": (a) the old junk vendor tool was called get_top_movers and the
  agents' memories reference that name as removed garbage; (b) "top movers"
  preaches chasing completed moves — the neutral name + `by=<fact>` makes the
  agent choose its lens per call. `direction=down` makes the short side a
  first-class menu (the models have never once evaluated a loser);
  `fresh_only` drops stale prints by fact; `exclude_held` (owner ask) drops
  current positions so no tokens re-filter the book. Reads the step-0 CSV
  (pulls only if missing) and reports its age instead of hiding staleness.
  Core is a plain function (`rank_snapshot_csv`), tested live against the
  consolidated tape: gainers/losers/crypto + held-exclusion verified.
- **Three derived FACT columns in the snapshot CSVs** (pure arithmetic —
  lenses that exist BEFORE a move completes): `pct_intraday` (today's move
  ex-gap; split-immune — kills the INHD +3559% artifact class), `gap_pct`
  (the overnight repricing alone), `range_pos` (0=at day low .. 1=at day
  high). With `rel_vol` (now meaningful on consolidated volume) these make
  "unusual participation before price resolves" a one-call lens instead of a
  sandbox pandas exercise.
- **Constitution step 3(b):** ranking can go through `rank_instruments` at
  YOUR parameters — lens menu named, short side named — or the sandbox (write
  a script FILE — quoted one-liners mangle); the judgment stays the agent's
  either way. `.minimal` baseline re-frozen.

## [1.37.3] — 2026-07-10 — survey sees the whole market: delayed-SIP feed for the tape CSVs

### Why
The survey layer was running through a keyhole: the account's free Alpaca plan
is real-time-IEX, and IEX carries ~2-4% of consolidated volume (NVDA live
check: 2.9M IEX vs 70.9M consolidated). Consequences, all observed during the
dress rehearsal: volume floors lied (a "1M share" floor ≈ 25-50M consolidated
→ 16 "liquid" names on the whole tape), thousands of names invisible ("traded
today" = names that printed ON IEX), stale opening prints, and a
mega-cap-biased movers menu that helped manufacture the NVDA monoculture.
Discovery: the free plan ALSO includes the full consolidated tape at a 15-min
delay (`feed=delayed_sip` — verified live against the account). For breadth —
liquidity floors, traded-today, movers ranking on a 5-30 min cadence —
15-min-stale consolidated beats real-time keyhole outright. $0.

### Changed
- `settings: alpaca_survey_feed` (default `delayed_sip`) — feed for the
  whole-tape survey CSVs ONLY; single-symbol quotes/bars/entries stay
  real-time on `alpaca_data_feed` (iex). The division of labor the agents
  already practice: survey the file, verify live before acting.
- `AlpacaBroker.resolve_feed(name=None)` maps iex|sip|delayed_sip;
  `get_snapshots`/`get_stock_snapshots` accept `feed=` with a silent
  fall-back to the configured feed on an entitlement error (verified live:
  requesting blocked `sip` degrades to IEX instead of raising — a degraded
  survey beats no survey). IBKR/MYSE accept-and-ignore the kwarg.
- `snapshot_type_to_csv` passes the survey feed for STOCK pulls. Verified via
  source-tree run: NVDA 73.9M / NOK 29.0M / VOD 12.6M in the survey path.

## [1.37.2] — 2026-07-10 — journal_write tolerates the parser's fused-kind mangling

### Why
Live mid-day: gemma's long `journal_write` bodies failed validation — the vLLM
parser appended its stray backtick to the body AND fused `,kind: "reconcile"`
INTO the body string, leaving `kind` (required, no default) missing. The write
was safely REJECTED (unlike the old kind-field spill), but the agent burned a
cycle diagnosing it and started shortening entries to dodge the bug — pressure
toward worse journals. Same parser family as the trailing-backtick and
order-id char-drop bugs; the root fix is the vLLM parser patch (restart at the
close), this is the infra-side defense in the meantime.

### Changed
- `journal_write`: `kind` now optional at the boundary; a fused
  `…`,kind: "x"` tail is recovered from the body (kind extracted, tail
  stripped), stray trailing backticks stripped from body/kind/tags, empty body
  still errors, unrecoverable kind defaults to `note` rather than losing the
  entry. Same tolerance philosophy as resolve_order_id / comma-string args.

## [1.37.1] — 2026-07-10 — survey freshness column + IBKR phantom-limit fix (dress-rehearsal findings, shipped same day)

### Why
Two live findings from this morning's open:
1. **Stale open prints:** minutes into RTH, names that had not traded yet
   carried YESTERDAY'S move as pct_1d — the survey's top "gainers" (AEHR +12%,
   ONTO +8.9%) were July-9 prints. Opus caught it and cross-verified live;
   gemma cannot — the CSV needed to carry the freshness fact itself.
2. **Phantom limit on IBKR stops:** `normalize_order` surfaced `lmtPrice`
   unconditionally, and IBKR's gateway echoes a venue-computed lmtPrice even on
   plain STP orders — itrader's clean META stop-market read back as "limit
   657.53, wrong side," which it then had to clear via modify_order (burning a
   cycle on infra noise it worked around from its own memory note).

### Changed
- **`snapshot_type_to_csv`:** new `last_trade_ts` column — when the row's price
  actually printed (carries the bar's ts when a stale print was replaced by the
  bar close, i.e. the freshness the price reflects). Tool docstring shows the
  filter idiom (`df[df.last_trade_ts >= today_iso]`) so early-session ranking
  can exclude yesterday's prints factually — infra states freshness, the agent
  decides what to do with it.
- **`ibkr.normalize_order`:** `limit_price` is only surfaced when the order
  TYPE carries a limit (`LMT`/`STP LMT`); STP/MKT orders report no limit —
  the phantom stop-limit reading is gone.
- **Every list-returning MCP tool now returns a self-describing dict**
  (`{count, positions|orders|fills|executions|assets|balances|entries|records|
  snapshots|transactions|results: [...]}`) — 8 broker + 6 journal tools. Why:
  the MCP SDK renders a Python list as one content block PER ELEMENT, so a
  single position arrived as a bare JSON object with no brackets — gemma
  (correctly!) couldn't tell one-position from wrong-shape and burned a cycle
  re-checking. The wrapper renders as ONE block with an explicit count at
  0, 1, or many; `count==0` is now the only form of "no rows".

## [1.37.0] — 2026-07-10 — the tape pulls itself: argless `get_all_snapshots` chained to step 0 (owner design)

### Why
Both models shed the survey obligation under pressure — gemma on 5-min leashes
(prose lines, no pulls), opus once in a position (its forex CSV went 65+ min
stale while forex was open; three consecutive wakes with zero pulls, proven by
file mtimes). Text cannot win against a context dominated by the model's own
recent manage-only turns. Owner's redesign: stop depending on the model to
pull the tape — chain the pull to the ONE call that has never eroded, step 0's
`broker_status`.

### Changed
- **broker MCP:** CSV engine extracted to `snapshot_type_to_csv()`. NEW
  **`get_all_snapshots(asset_type=None)`** — called with NO arguments it pulls
  EVERY open asset type (via `get_available_types()` internally; options is
  worked through chains, not snapshotted) and returns
  `{as_of, open_types, results: {type: {path, count, ...} | {error}}}` —
  per-type errors inline and fail-open, never blocking the other types. Called
  WITH a type it behaves exactly as before (back-compat with both models'
  existing habits). NEW **`get_type_snapshots(asset_type)`** = explicit
  single-type mid-cycle refresh. The payload stays paths + counts — NO ranked
  names, so infra never becomes a shortlist again (the 1.34.0 trap).
- **Constitution:** step 0 — once READY is written, the SECOND call of every
  cycle is `get_all_snapshots()` argless; step 3(a) — "THE TAPE IS ALREADY
  PULLED: write each type's path + count from step 0." Survey compliance now
  requires reading files that already exist instead of remembering to pull
  them. `constitution.md.minimal` re-frozen as the test-week baseline.

## [1.36.5] — 2026-07-10 — pre-open final config: survey-artifact enforcement + card-crypto step refs; baseline re-frozen

### Why
Owner reframed the schedule: Mon 7/13–Fri 7/17 is the measured test week
(review at the owner's call); everything before Monday is hardening. So the survey-artifact
erosion observed overnight (gemma degraded the step-3 table to a bare-names
prose line — no path, count, or %moves) gets fixed NOW, pre-experiment, and
today's session validates the final configuration. Process enforcement only —
no disposition added.

### Changed
- **Constitution step 3 + step 6:** one sentence each — every survey cell holds
  what was READ (path · count, each mover as symbol · %move); bare names with no
  numbers = step 3 not done / satisfy nothing in the journal. (Stated as the
  required form only — no negative examples, per the templating lesson.)
- **card-crypto:** removed the two references to the retired aggressive
  constitution's step numbers (step 7/11) and the number-or-take-the-trade gate
  language they smuggled; the card's anti-veto intent kept in neutral wording
  ("evidence that sharpens your survey read and entry plan, never a veto").
- **`constitution.md.minimal` re-frozen** to match the deployed text — the
  test-week baseline for the review diff is the FINAL config, not the
  Thursday-night draft.

## [1.36.4] — 2026-07-10 — order-id tolerance: resolve mangled UUIDs by unique prefix (AMD stop was locked all night)

### Why
Overnight, gemma (atrader) tried to RAISE its AMD stop 541 → 545 to lock in a
gain — self-directed trailing under the minimal constitution, exactly the
behavior we want — and infra failed it: the model passed
`b2751323-…-4aeb0d5c700` (11 hex in the last group) for the real
`…-4aeb0d5c5700`, one character dropped — the local-model long-string mangling
family (trailing-backtick, comma-truncation). Both `modify_order` and
`cancel_order` rejected the id ("badly formed hexadecimal UUID string"), and
once the wrong id was in its journal it re-used it every cycle. Net effect: the
position was PROTECTED (stop resting broker-side) but UNMANAGEABLE — no modify,
no cancel, and a market exit would bounce on stop-reserved shares.

### Changed
- `broker_server.py`: new `resolve_order_id()` applied in the `modify_order`,
  `cancel_order`, and `wait_for_fill` MCP wrappers. Strips parser junk
  (backticks/quotes/trailing dots); a UUID-shaped id (or the journal's bare
  hex-prefix display form, e.g. `b2751323...` — has a–f so it can never be an
  IBKR integer id) that doesn't match an open order exactly is resolved by
  UNIQUE first-group prefix against the live open orders. Ambiguous or unknown
  ids pass through untouched so the broker reports the real error; integer ids
  are never fuzzed. Same tolerance philosophy as the comma-string args fix.

## [1.36.3] — 2026-07-09 — card-crypto states the venue-volume fact; atrader journal repaired of volume-taint

### Why
Even with 1.36.2's honest CSV and the `notes` caveat on every crypto survey
return, gemma kept writing "PASS (Low volume/conviction)" — its own recent
journal entries out-vote fresh guidance (the documented templating mechanism),
and every relay re-reads that tail, re-seeding the reflex for the whole
experiment week. Owner's call: those reasons are residue of the fixed data bug
— repair the record so the week runs untainted, and put the fact in the
knowledge channel loaded at session start.

### Changed
- `prompts/ccmemory-seed/card-crypto.md`: the venue-volume fact (Alpaca's OWN
  venue, coin units, quote-derived bars → 0/blank normal, never a liquidity
  signal) now explicit in the body AND in the `description:` line — visible in
  every session-start `memory_list` without fetching the card. Installed
  directly into both agents' run-dir stores.
- **atrader `journal.db` repaired IN PLACE** (services stopped → UPDATE →
  restarted; backup `journal-volume-taint.backup`; never rm/recreate per the
  split-brain lesson): entries 234–238. The stale-print movers row (+1175%
  LTC/BTC class) now shows the real tape read off the same CSV at that time,
  and four `PASS (Low volume/conviction)` cells read `PASS (focus on held AI
  book; note: crypto day_volume is Alpaca venue-only — not a liquidity
  signal)`. The agent's actual decisions (PASS, hold the AI book — its own
  words in the same entries) are untouched; only the bug-derived reasons were
  replaced with the true facts, marked `[corrected ...]` where a fact row
  changed. If the fresh sessions now template anything forward, it's the
  correct caveat.

## [1.36.2] — 2026-07-09 — pre-open fixes: IBKR `presubmitted` stock stops count as WORKING; crypto survey volume told straight

### Why
Two survey-integrity items from the minimal-constitution experiment's first
overnight cycles:
1. **itrader (IBKR):** the PROTECT working-status list was Alpaca-flavored;
   IBKR's normal armed state for a resting stock stop is `presubmitted` — not on
   the list. Opus read it charitably ("presubmitted = WORKING") every cycle, but
   a literal reading by a fresh post-relay session would declare a fine stop
   NAKED → place a duplicate → insufficient-quantity reject → false
   "NAKED — BLOCKED" loop. Restarting for 1.36.1 forces exactly that fresh read,
   so this ships in the same restart.
2. **atrader (Alpaca):** crypto `day_volume`/`rel_vol` were steering verdicts
   ("PASS — low volume/conviction"), but per Alpaca's docs their crypto data is
   their OWN venue only (v1beta3 stopped distributing third-party data) and bars
   are quote-derived when no venue trade printed — zero volume is normal and
   says nothing about a coin's global liquidity. Worse, `int()` floored
   fractional coin volumes (0.4 BTC → 0): BTC/USD surveyed as `day_volume=0`.

### Changed
- **Constitution PROTECT** (one venue-fact line): the working-state list now
  names `presubmitted` for IBKR **stock** stops; a *futures* stop resting
  `presubmitted` on this node still does not fire (self-managed class).
  `constitution.md.minimal` stays frozen as the launch baseline — the review
  diff shows exactly this line.
- **`broker_server.py` `get_all_snapshots`:** crypto `day_volume` keeps its
  fractional coin value (no `int()` floor); the tool docstring and a `notes`
  field on every crypto return state the venue-only / coin-units /
  quote-derived semantics so the agent sees the caveat at call time. What to
  DO about thin venue volume remains the agent's judgment.

## [1.36.1] — 2026-07-09 — survey CSV: stale-`latestTrade` guard (LTC/BTC +1175% "1-day" was an ancient print)

### Why
atrader's first minimal-constitution survey showed crypto pct_1d of +1175%
(LTC/BTC), +292% (SUSHI/USDT), +271% (AVAX/USDT), +238% (DOGE/USDT). The CSV was
faithful — the bug is upstream: on thin non-USD-quoted pairs Alpaca's
`latestTrade` is the last time the pair EVER traded on the venue (months/years
old: DOGE at $0.24, AVAX at $24.83), while the daily bars are current. The
row-builder trusted the stale print over the bar → absurd pct_1d vs a current
prev_close. Same disease family as the premarket stale-latestTrade lesson and
the 1.35.0 `-1` guard. The model (gemma) read the junk data at face value and
reasoned over it — infra owes the agent true facts (§2), so this is an infra fix,
not a prompt fix.

### Changed
- `broker_server.py` `get_all_snapshots` row-builder: if `latestTrade.t`'s date
  is before `dailyBar.t`'s date, the print is stale — `price` uses the bar close
  instead. Snapshots without timestamps keep the old behavior; both brokers'
  `normalize_snapshot` shapes carry `t`. (Deploy: reinstall package + restart
  aitrader on each instance for the broker MCP to pick it up.)

## [1.36.0] — 2026-07-09 — EXPERIMENT: minimal process-only constitution — all trading judgment to the model

### Why
Every "trust the model" experiment to date (the zero-bias run, the 1.10.0 prose
rebalance) ran while the candidate feeds were `get_top_movers`/`get_most_actives`
— a 2–3 name shortlist that acted as the de-facto screener (the §2 inversion via
the data layer, diagnosed in 1.34.0). So "unguided failed" was confounded:
unguided was never tried with a real view of the tape. With `get_all_snapshots`
in place the experiment is clean for the first time: generic tools + a mandatory
mechanical loop, with ALL trading judgment — posture, deployment, sizing,
leverage, entries/exits, trailing — returned to the model. Owner's call
2026-07-09; one-week trial, reviewed when the owner calls it.

### Changed
- **`prompts/constitution.md` replaced with the minimal build** (41,206 →
  18,894 bytes; also clears Claude Code's large-CLAUDE.md startup warning).
  - **Kept (process obligations + venue facts only):** step 0 READY gate;
    1 RECONCILE (broker truth); 2 OPEN NOW; 3 SURVEY every open type off
    `get_all_snapshots` (path+count proof, rank it yourself in the sandbox,
    ACT/PASS verdict with reason — the structural guarantee no tool becomes the
    screener again); 4 DECIDE & ACT (fully the model's) with the HISTORY
    sub-step (paste `transactions_read` rows before any entry — surfaces, never
    gates); 5 status-aware PROTECT (working-state stop read off `get_orders` or
    a written self-managed exit; futures `presubmitted` + crypto stop-limit
    venue facts); 6 JOURNAL format; 7 WAKE cadence floors; Tool Call Mechanics;
    Placing an Order; friction table.
  - **Removed (now the model's judgment):** OFFENSE/DEFENSE/PATIENCE posture,
    the fully-deployed+levered default, cash-is-failure, the number-or-it's-a-BUY
    gate, the per-holding REVIEW tables, RANK, the forced CARD line (cards remain
    in memory, consulted at the model's judgment), the trail-winners + LOCKS-GAIN
    tables, the lenses section.
- **File map:** frozen experiment baseline = `prompts/constitution.md.minimal`;
  the full aggressive build preserved at `prompts/constitution.md.backup-20260709`
  (revert = copy it back over `constitution.md` + `make const`); `.backup` remains
  the Jul 6 pre-strip original, `.passive` the 1.34.0 strip.

### Watch for (at the owner's review)
- **Churn:** does buy→stop→re-buy of the same names stay dead now that the feed
  is the whole tape?
- **Passivity signature** (the documented failure this build re-risks): fluent
  PASS verdicts + idle cash cycle after cycle in an up tape. If it reappears,
  disposition was load-bearing after all → revert to the aggressive build.

## [1.35.0] — 2026-07-09 — survey CSV: guard invalid/`-1` snapshot prices (SI fix) — recorded post-hoc

Entry backfilled: the change was made and pyproject was bumped to 1.35.0 in an
earlier session that ended before writing this entry. `get_all_snapshots` row
building (`broker_server.py`): a snapshot whose last price is missing or invalid
(e.g. `-1`, IBKR's no-quote sentinel — bit SI futures) now falls back to the
daily-bar close, and a row with no usable price is skipped instead of emitting a
negative price into the survey CSV. Verified live in survey runs prior to the
agent restart.

## [1.34.0] — 2026-07-09 — discovery feed: canned movers/most-active screeners → `get_all_snapshots` (rank the whole tape yourself); constitution restored + rewired

### Why
atrader kept churning the same 2–3 AI names — buy → stop-out → re-buy → stop-out,
−$1,100 on the day / −$3,500 on the week. Two findings reframed the cause:
- **It was not the model.** The SAME churn ran on BOTH the local vLLM (atrader) and
  opus (itrader) — they share the Alpaca data feed and both kept picking the same
  names. No model-specific (or prompt-aggression) fix can explain identical behavior
  across two very different models.
- **It was not really the aggression either — it was a NARROW LIST.** The candidate
  feeds were junk: `get_top_movers` returns only penny/warrant pumps (a $0.01→$0.02
  warrant is +100%, and the vendor ranks by % then truncates, so the liquid leaders
  never even appear to be filtered); `get_most_actives` returns a near-static set of
  leveraged ETFs (SOXS/BITO/TZA…) by raw volume. And an LLM agent does whatever a tool
  returns and nothing else — so the shortlist WAS the strategy. Starved of tradeable
  candidates, the agent looped on its own positions + self-seeded web searches
  ("AI infrastructure … NVDA AMD ORCL") and re-bought the two names it already held;
  aggression only set how HARD it hammered that tiny list. (Ledger: NVDA 4 buys/2
  sells, AMD 3/2; neither MCP feed ever surfaced NVDA/AMD.)

An earlier cut of 1.34.0 stripped the constitution's aggression to fight the churn —
that treated the symptom. Reverted here; the stripped brief is preserved as
`prompts/constitution.md.passive` as a fallback. The real fix is widening the list.

### Changed — broker MCP: screener feeds → whole-tape snapshot
- **Removed `get_top_movers` + `get_most_actives`** (broker MCP wrappers +
  `AlpacaBroker` methods + the now-dead `ScreenerClient`). `broker_server.py`
  0.7.1→0.8.0, `alpaca.py` 0.5.0→0.6.0.
- **Added `get_all_snapshots(asset_type)`** — pulls a raw snapshot for EVERY tradeable
  name in ONE call, WRITES it to `{state_dir}/snapshots_{asset}.csv`, and returns
  `{path, count, asset_type, as_of, columns}` (not the rows — ~12k names). Columns:
  `symbol, price, pct_1d, day_volume, rel_vol, day_open/high/low, prev_close`. It
  ranks / filters / scores NOTHING — the whole tape as data (§2); the agent reads the
  file and ranks it ITSELF in the sandbox (its own liquidity floor + metric). Pure
  orchestration over the routed `get_tradeable_assets` + `get_snapshots`, so it is
  cross-asset (stock/crypto → Alpaca, forex/futures → IBKR). This is MORE §2-pure than
  the screeners it replaces (infra ranks nothing) and is the fix for the narrow-list
  churn. **Verified live (as atrader, real Alpaca):** `get_all_snapshots("stock")` →
  12,731 names in ~7s; a sandbox `price>5 & day_volume>1M` filter surfaced 82 liquid
  movers (OPEN +10%, HPE, MARA, RIVN, NOK, SOFI…) the old feeds buried — with NVDA/AMD
  now competing in the pack (NVDA red on the day) instead of being the only options.
  crypto → 73 names in 1.3s.

### Changed — `prompts/constitution.md`
- **Restored** the full aggressive constitution (the strip is reverted; kept as
  `.passive`). The narrow list was the churn engine, not the OFFENSE posture.
- **Rewired step 4 (SURVEY)** from "pull `get_top_movers` + `get_most_actives`" to
  "call `get_all_snapshots`, then rank the CSV yourself in the sandbox" — with an
  anti-tunnel clause (NOT just the 2–3 you hold; the same names cycle after cycle means
  you free-associated, not surveyed) and an IEX-`day_volume` calibration note.
- `docs/broker-mcp.md` updated (movers-feeds section → universe-snapshot section).

### Not deployed / not committed
Deploy = `make build && make install` (broker MCP code) + `make const` (constitution)
+ restart, per node. `snapshots_{asset}.csv` lands in each instance's `state_dir`.

## [1.33.0] — 2026-07-09 — report emails: daily + weekly/monthly/yearly (facts only; the /src/trader report minus its score)

### Why
The old /src/trader emailed daily/weekly/monthly/yearly reports of how the account
did (`/src/trader/bin/report`). aitrader had no equivalent — the dashboard shows
live state but nothing lands in your inbox. Rebuilt all four against the new data
sources. Deliberately dropped the old report's **0–10 daily "score"** (Return +
Win-Rate + Discipline, deductions for "risk violations") and the periodic report's
`avg_score`: a fixed *opinion of good trading* baked into code — exactly what
CLAUDE.md §2 calls cognition and §8 forbids porting. FACTS ONLY; the reader judges.

### Added — `bin/aitrader-report` (v1.1.0) + templated systemd timers
- **Daily report** — factual HTML email: starting/ending equity, chronological
  activity timeline (buys+sells from the fill ledger), realized P&L (plain FIFO
  arithmetic over recorded fills), day P&L split into realized vs.
  market-move-on-holds. No score, no grade, no ranking. **No open-positions table** —
  a positions snapshot is point-in-time (what's held now), not a fact about the
  report day; holdings live on the dashboard.
- **Periodic reports** (`--period weekly|monthly|yearly`) — aggregate summaries over
  the last complete week (Mon–Sun) / calendar month / calendar year: equity change,
  realized P&L, closed-trade count, wins/losses, win rate, avg P&L/trade, profit
  factor, max drawdown, best/worst day. All raw arithmetic over recorded facts (the
  old `avg_score` is gone). Ranges via `compute_period_range`; equity stats over
  `equity_snapshots` (only `equity > 0` rows — the recorder's own validity rule, so a
  pre-account year reports "no data" not a misleading all-zero summary); trade stats
  reuse the day FIFO over the period window.
- **Data sources (new-system, not the old DB+engine):** ending-equity (in-progress
  day) + day-boundary anchor from the dashboard API (`/status` over HTTP, exactly like
  `aitrader-snapshot` — so it needs NO broker client id of its own); fills + equity
  baseline from `journal.db` (`transactions` ledger + `equity_snapshots`), read-only.
  The "day" is the **ET calendar day**, matching `/status` `day_pl` + dashboard 1D.
- A sell with no covering buy in the ledger reports the fill with **P&L unknown** —
  it never invents a cost basis (no fake numbers).
- **Daily defaults to YESTERDAY** (the completed ET day) — run on day X reports day
  X-1, the way /src/trader's report ran overnight. `--date today` = in-progress session
  (live ending equity); `--date YYYY-MM-DD` = any day; `--no-email` prints plain text.
- **`systemd/aitrader-report@.service`** (one template, `--period %i`) + four instance
  timers `aitrader-report@{daily,weekly,monthly,yearly}.timer`, each firing 08:00 ET
  the morning after its period closes (daily every day; weekly Mon; monthly the 1st;
  yearly Jan 1). TZ-aware (tracks EDT/EST), `Persistent=true`. Installed + enabled by
  `install.sh` / `make install` alongside the snapshot timer.
- **`make install-report`** — one target to add the report to an existing stack
  (rebuild pkg + script + units + enable the 4 timers), for a second instance
  (`sudo -iu itrader; cd /src/aitrader; make install-report`) without a full reinstall.

### Added — config
- `report_email_to` (default empty → timers run but send nothing),
  `report_email_from` (default `aitrader@<hostname>`), and **`report_name`** (default
  = the unix user → subjects/headers read `atrader …` vs `itrader …`, so two stacks on
  one host are distinct with no config; override for a friendlier name) in `config.py`
  DEFAULTS + `Settings`; documented in `settings.toml.example`. The instance name
  prefixes every subject and the email body header.

### Verified
Ran live (read-only) against the real journal + API: daily 07-08/07-09 (day P&L
reconciles, FIFO realized + held-position split correct); weekly 06/29–07/05 and
monthly June aggregates (equity change, win rate, profit factor, max drawdown,
best/worst day); yearly 2025 correctly reports "no data" (pre-account). Deployed to
`~/.local` (pkg 1.33.0, script v1.1.0) and enabled the four timers; the
`aitrader-report@daily.service` systemd run exited 0 and emailed via postfix. See
`docs/report.md`.

## [1.32.3] — 2026-07-06 — step 9 PROTECT: status-aware forced table (a pending_cancel is NOT a stop)

### Why
MSFT sat NAKED for ~4 days while the agent reported it protected every cycle:
`STOPS: MSFT: 386.00 (ID: f41f7112... pending cancel)`. Root cause: the 07-02 stop
was cancelled and the cancel JAMMED in Alpaca `pending_cancel` (the 42210000 bug),
which (a) reserved all 76 shares so `qty_available=0` → any replacement stop would be
rejected, and (b) still matched step 9(b)'s `(symbol, side, qty)` test — so the agent
counted a DYING order as its stop and never placed a replacement (no `insufficient`
rejection in the journal — it never even tried). 9(b) MATCH and 9(d) VERIFY were both
**status-blind** (and prose, so collapsed to a one-line summary). Price bled through
386 to 384 (−$400) with the "stop" never able to fire. Order has since resolved to
`canceled`, freeing the shares → position was truly naked + placeable when found.

### Changed — `prompts/constitution.md` (step 9 PROTECT)
- **9(b) MATCH is now a FORCED TABLE** (the proven 9(e) pattern), one row per position,
  cells read off `get_orders`, with a **STATUS** column and a **WORKING? YES/NO** judgment.
  A matched order counts ONLY if status ∈ {`new`,`accepted`,`held`,resting `partially_filled`};
  **`pending_cancel`/`pending_replace`/`canceled`/`replaced`/`rejected`/`expired`/`filled`
  = NOT protection → treat as NONE, place a fresh stop.** Names the real MSFT case so the
  model can't rationalize a dying order as coverage.
- **9(c)** gains the blocked-shares edge: if a replacement is rejected because a stale
  `pending_cancel` reserves the shares (`qty_available` < position qty), write
  `NAKED — BLOCKED by stuck order <id>`, retry each cycle, never report protected.
- **9(d) VERIFY** now requires seeing a WORKING stop's id (a `pending_cancel`/blocked order
  does not count); a naked/blocked position must be stated plainly, never disguised.

### Also — placed the missing MSFT stop manually
GTC stop-market `sl_msft_20260706_1` @ 380.50 (just under the 07-06 session low 381.33),
order `a054da8d`, status `new`. MSFT no longer naked.

## [1.32.2] — 2026-07-04 — symbol sanitizer: survive the vLLM last-arg trailing-backtick

### Why
Watched live: the agent wedged in an unbreakable retry loop calling `get_snapshots`
with `…,BNB/USD\`` — a trailing backtick on the LAST symbol. It reasoned "I keep
typing a backtick… I'm not adding it in my thought, but it's appearing in the tool
call" and retried the identical call ~12×. The backtick is NOT in the model's output:
the local vLLM gemma tool-parser appends a trailing backtick to the **last string
argument** of a tool call (same parser family as `vllm-gemma4-quotefix-patch`). Alpaca's
`^[A-Z]+x?/[A-Z]+$` validator then rejects `BNB/USD\``, and the model can't fix what it
can't see. Same corruption had already stored position/journal symbols as `XRP/USD\``
this session, and would silently make `transactions_read(symbol='X\`')` match zero rows —
re-breaking the 1.32.1 HISTORY table via a corrupted filter.

Root fix is the vLLM parser (steve's model-server node, not reachable/owned here);
this is the in-repo defense so a mangled arg can never wedge the agent or corrupt a key.

### Added — `aitrader/asset_types.py` (0.11.0 → 0.12.0)
- `clean_symbol(s)`: strips backticks/quotes/whitespace a mangled tool-call arg leaves on
  a symbol. A backtick/quote is never valid in a symbol, so this is pure lenience per the
  `mcp-tools-tolerate-comma-strings` doctrine, not a guess. Non-strings pass through.

### Changed
- `broker_server.py` (0.7.0 → 0.7.1): `clean_symbols()` (list/CSV) built on the shared
  `clean_symbol`; applied to every symbol/symbols arg — `get_snapshot(s)`, `get_bars`,
  `get_open_orders_for_symbol`, all `place_*` orders, `close_position`,
  `get_historical_executions`, options tools. `parse_asset_type` now cleans its input too
  (so `crypto\`` no longer crashes the enum).
- `journal_server.py` (0.2.0 → 0.2.1): `clean_symbol` on the symbol key/filter of
  `transactions_read`, `journal_read/write`, `position_record_*`, `order_record(_list)` —
  prevents corrupted records and silent zero-row filters (protects the HISTORY table).

## [1.32.1] — 2026-07-04 — HISTORY: fakeable line → forced table (tool-output cells)

### Why
1.32.0's step-7 HISTORY was a prose LINE with an "or 'no recent activity'" escape.
First live cycle exposed the flaw exactly as `constitution-steps-not-prose` predicts:
the local model wrote `HISTORY BTC/USD: No recent activity in the last 7 days` **from
memory, never calling `transactions_read`** — and it was false (the ledger showed BTC
bought→stopped→re-bought→stopped in the prior 3 days). It then bought 0.15 BTC more on
the fabricated line — the very churn the ledger exists to stop. A line of prose can be
authored from memory; the escape hatch made the assertion free.

### Changed — `prompts/constitution.md`
- Step-7 HISTORY is now a **FORCED TABLE** on the proven step-9(e) pattern: one row per
  name about to be bought/added, cells **read off the `transactions_read` output** —
  the fills column is the tool's RETURNED ROWS pasted verbatim (timestamps + prices it
  cannot type from memory), "cannot be asserted from memory." No table = step 7 not
  done, no order in step 8 without it. "No recent activity" is legal ONLY when the tool
  actually returned zero rows. Still REPORTS, never gates (re-buying a churned name
  stays the agent's call). Names a concrete failure example so the model can't pattern
  off a friendly one.

## [1.32.0] — 2026-07-04 — transaction-history ledger the agent can read by symbol + timeframe

### Why
The agent churns (the XRP episode: ~$1k lost re-buying a name it had just
stop-churned, then re-buying it AGAIN the next clean cycle). Root cause, confirmed
by dumping the journal DB: **it has no memory of its own executions.** The journal
holds prose; `orders_of_record` had 15 rows for 548 real fills; `positions_of_record`
was purged to 0. There was **no place the agent could look up "what did I actually
DO with symbol X over the past Y days"** — so it re-entered names blind to the fact
it had bought-and-sold them repeatedly that week. Real trade history lived only at
the broker, undigested.

The fix is a plain **transaction ledger** — one row per broker fill, `bought/sold
SYMBOL qty @ price — reason` — queryable by symbol + timeframe. **Deliberately NO
realized-P&L / FIFO / win-rate computation:** the churn is self-evident from the raw
sequence (`buy 1.18 → sell 1.16 → buy 1.19 → sell 1.17`) and computing P&L would edge
toward cognition. And the constitution change only *surfaces* the history at decision
time — it never gates. If the agent re-enters a name it stopped out of 4× today, that
is its call (§2: infra reports facts, the agent decides). This is also the clean
experiment the handoff wanted: with its own record finally in front of it, does
behavior change, or is the churn a model ceiling?

### Added — storage (`aitrader/journal_db.py` 0.1.0 → 0.2.0)
- New `transactions` table (PK `fill_id`): `symbol, side, qty, price,
  transaction_time, order_id, order_ref, fill_type, asset_type, reason, synced_at`.
  Append-only log of broker FACTS (a fill happened) — not mutable state, so it does
  not conflict with §6 "broker is source of truth" (we reconstruct it FROM the broker).
- `tx_upsert` (idempotent on `fill_id`; ON CONFLICT refreshes only `reason`/`order_ref`
  via COALESCE — a later sync that can't re-classify never wipes a found reason),
  `tx_latest_time` (incremental-sync cursor), `tx_read(symbol, since, limit)` newest-first.

### Added — sync (`aitrader/mcp/broker_server.py` 0.6.0 → 0.7.0)
- `sync_transactions(b)`, modeled on `maybe_backfill_equity` (same "broker MCP writes
  journal.db on a confirmed-good read" precedent). Incremental + throttled (≤1 pass /
  45s); pulls `get_fill_activities(after=<latest day we have>)`, upserts each. First
  pass backfills the ~30d the broker retains. Called from `get_account` + `get_positions`
  (not `broker_status`, to keep the readiness poll fast). Wrapped so a sync hiccup can
  never break the broker read that invoked it.
- **reason** attached best-effort (degrades to null): the agent's own recorded
  `intent` (joined `order_ref`→`orders_of_record.client_tag`), else a factual exit
  label read off the order type (`stopped out` / `take profit` / `manual`). Never an
  opinion of edge/quality.

### Added — agent tool (`aitrader/mcp/journal_server.py` 0.1.0 → 0.2.0)
- `transactions_read(symbol, since, limit)` — your own trade history, newest-first,
  with reasons. "See what you did with a name over a window before you act on it again."

### Changed — `prompts/constitution.md`
- **Step 7 GATE**: new neutral **HISTORY line** before any buy/add/re-entry — call
  `transactions_read(symbol, since=~7d)` and write the recent buy/sell sequence. It
  REPORTS; it does NOT gate or demand justification (no anti-churn opinion — that would
  be cognition per §2). Missing it is an incomplete artifact, like a missing CARD line.
- **Step 5(c)** now points at `transactions_read` to ground "is the strategy working"
  in the actual trade record.
- **Placing an Order step 1** now records structured `order_record(..., intent=…)` —
  that intent is what becomes the *reason* on the fill in the ledger.

## [1.31.0] — 2026-07-04 — constitution step 0: READY gate (broker_status must confirm before any action) — fixes the MCP startup race

### Why
On a fresh session the MCP servers (broker/scheduler/journal/memory) take ~30–60s
to come online; until then EVERY tool call returns "No such tool available". The
model fired its whole reconcile burst the instant the session started, all bounced,
and it risked proceeding/deciding on a blank read (concluding "flat / stopped
out"). `broker_status` already exists for exactly this ("call this first to verify
the broker is reachable") — the constitution just never gated on it. First attempt
was a prose `## READY` section; that violates `constitution-steps-not-prose` (the
model obeys numbered STEPS with a forced artifact, ignores prose), so it was made
a real step.

### Changed — `prompts/constitution.md`
- New **step 0 · READY**: first action every wake is `broker_status`; forced
  artifact `READY: broker_status connected=true` before step 1. If it errors or
  `connected: false`, call it again and do NOTHING else (no now/memory/reconcile/
  order) until connected. Never place/modify/cancel or conclude "flat/stopped out"
  on a wake without that READY line — a failed read is the servers loading, not truth.
- Old `0·TIME` folded into **step 1 · RECONCILE** (call `now` first), so steps
  2–11 and all their cross-references are unchanged — no renumber.

### Deploy
Deployed to run-dir CLAUDE.md; agent halted pending owner start.



### Why
Live incident: the agent trailed its XRP stop with `modify_order(stop_price=1.165)`
and the resulting stop was **1.17** (0.3% under a 1.1732 market) → instant
full-position wick-out of ~25k XRP. It then misread the stop-out as a tool bug
("modify_order acted as a market sell — I accidentally liquidated my position")
and re-bought 25k @ ~1.178 (higher), then stopped out AGAIN at 1.165. Day P&L
swung from +$387 to ~−$1,100 on churn + fees. Root causes, all confirmed:
- **Rounding:** `AlpacaBroker.modify_order` rounds with `symbol or ""`; the agent
  omits symbol on a trail, so a crypto price rounds as a STOCK (2dp):
  `round_price(1.165, "") == 1.17`. Proven in-repl.
- **IBKR has the SAME bug:** its `modify_order` had no crypto branch, so crypto
  fell into `else: round(x, 2)` — identical 1.165→1.17. Latent (IBKR crypto is
  Paxos/live-only, untradeable on paper) but would bite at go-live.
- **Cushion:** even the *correctly* rounded 1.165 (0.7% under price) triggered the
  second stop-out — crypto's range makes a last-candle-low stop a hair-trigger.

### Changed
- `brokers/alpaca.py` `modify_order`: look up the order's symbol when the caller
  omits it, so crypto rounds to 8dp (stocks stay 2dp).
- `brokers/ibkr.py` `modify_order`: added a crypto branch that passes prices RAW
  (matching its own `place_stop_limit_order`), not `round(x, 2)`.
- `brokers/ibkr.py` `place_stop_order`: documented that the crypto path sends a
  stop-MARKET which is UNVERIFIED on Paxos (go-live checklist: verify on a live
  IBKR crypto account; route to stop-limit like Alpaca if rejected).
- `prompts/constitution.md` 9(e): crypto stops need far more room — anchor under a
  real swing low several bars back, never the last candle's low (that liquidates
  the whole position, then it re-enters higher — the `card-crypto` churn).

### Deploy
`make build && make install` (broker code) + deploy constitution. Agent is HALTED
(`systemctl --user stop aitrader`) pending these fixes — start it back up only after.



### Why
The dashboard's "Engine Log" pop-out (LogViewer/LogPeek) was tailing the wrong
file: `/log` globbed `run_dir/.ccloop/runs/<run>/session*` and matched the ccloop
relay-PROMPT files (`session-N.prompt`), not the agent's output — so it showed a
handoff blurb, never the agent's actual work. Meanwhile Claude Code already writes
a complete structured transcript per session (thinking, tool_use, tool_result) to
`~/.claude/projects/<run-dir-mangled>/*.jsonl` (ccloop even symlinks it into the
run dir's `transcripts/`). Nothing was being logged that isn't already on disk —
it just wasn't surfaced.

### Changed — `aitrader/api.py` `/log`
- Reads the NEWEST Claude Code JSONL transcript for the run dir (the live session;
  dir name = run_dir with `/` and `.` → `-`, with a glob fallback) and RENDERS it
  to readable text: `💭` thinking, assistant text, `→ tool(args)`, `← result`,
  each timestamped. Injected system/user prompts are skipped as noise; tool
  results are kept. Tails the last `bytes` of the rendering; returns the same
  `LogTail` shape the panels already consume — so ZERO frontend changes.
- "Show thinking always" is automatic: thinking is in the JSONL, so it renders
  inline — a render, not a toggle.
- Display-only endpoint (served by aitrader-api); no trading path touched.

### Deploy
`make api` (rebuild package + restart aitrader-api). Follow-up idea: stitch across
relay sessions with `── relay ──` markers (currently shows the current session).



### Why
The agent tried to trail its XRP stop (1.12 → 1.144) and hit a tool error
(journal 161). Root cause: `AlpacaBroker.place_stop_order` unconditionally built a
`StopOrderRequest`, but Alpaca rejects naked stop-MARKET on crypto (only
stop-limit) — the very thing the code already knew for brackets (`no naked crypto
stop-market`, place_bracket_order). Meanwhile constitution step 9(c) told the
agent to "use `place_stop_order` (stop-market), NOT a stop-limit" — equity-correct,
crypto-broken. Evidence: every live crypto stop in the account is `stop_limit`,
every stock stop is `stop`. Secondary trap: trailing by *placing a new* stop for
the full qty fails anyway — the coins are held by the resting stop
(`qty_available` ~0), so a second order is rejected for insufficient quantity; a
trail must `modify_order` the existing stop.

### Changed
- `aitrader/brokers/alpaca.py` `place_stop_order`: if `is_crypto(symbol)`, route to
  `place_stop_limit_order` with a mechanical limit just past the stop (sell
  `stop*0.995`, buy `stop*1.005`) — same convention as `_place_crypto_bracket`.
  Caller's `stop_price` untouched; returned order reads `stop_limit` on reconcile.
  Pure venue adaptation (like the tif GTC-coercion), no strategy.
- `prompts/constitution.md` step 9(c): crypto carve-out — call `place_stop_order`
  there too (infra makes it a stop-limit; `stop_limit` on reconcile is correct, not
  a bug), and MOVE any stop via `modify_order` on the existing order, never a
  second stop.

### Deploy
Package change → `make build && make install`; constitution → `make const`. Both
land on the agent's next restart (broker MCP respawns from the installed package).



### Why
First post-1.27.0 cycle on atrader: the agent read card-crypto and declined
XRP/ADA momentum entries citing the 1.26.0 weekend-entry warning — with ONE
blanket card citation for five names, no step-4 numeric columns, no step-7
per-candidate numbers (the 1.10.0 channel-arbitration failure mode: the
caution channel wins ties and eats the discipline). The user then challenged
the premise itself — crypto trades 24/7; the agent CAN trade/watch all
weekend — and the account's own data agrees: FIFO by entry weekday shows NO
weekend-entry penalty (Sat 41% WR/−$2.4k, Sun 47%/−$0.2k vs Mon 53%/−$4.2k,
Wed 40%/−$6.0k — the losses were names/structure, not calendar). The 1.26.0
veto had imported the PREDECESSOR's architecture (daytime cron, genuinely
unwatched weekends) into an agent that never has to sleep. Meanwhile the
agent's actual weekend behavior — sleeping until Monday while HOLDING $20k
of crypto on stop-limits — was the real hazard, and step 11 said so only
implicitly.

### Changed — `prompts/ccmemory-seed/card-crypto.md`
- Weekend paragraph rewritten: weekends/nights are a CONDITION you price,
  never a calendar veto — "a qualifying setup on a Saturday is still a
  qualifying setup," with the entry-weekday data cited. What weekend tape
  demands instead: a structural stop thin-tape noise can't reach (sized to
  survive a gap through the stop-LIMIT band) and STAYING ON WATCH (step 11).
  Disaster clustering (FTX/Luna/Mt Gox) reframed as punishing UNWATCHED
  books.
- Closing action clause (from the staged-but-never-shipped 1.27.1): the card
  describes HOW to enter crypto, not WHETHER; deploy-default applies
  unchanged when its conditions hold; "because of the card" with no step-7
  number is an excuse; the card sharpens the step-4/7 discipline, never
  replaces it. Description line updated.

### Changed — `prompts/constitution.md` (step 11)
- Explicit off-hours leash: holding ANY position in an open class (crypto
  nights/weekends) → the leash never exceeds ~2h, 5–15m when it's moving,
  around the clock; stop-LIMITs can gap through unfilled while asleep; only
  a FLAT book earns a long sleep while crypto is open. (The live agent's
  "wake Monday morning" while holding BTC+SOL violated the old wording's
  intent; now it violates its letter.)

### Deploy
`make const` on both nodes + card copy/index clear/restart on atrader (and
itrader for card parity). Restarts are free (agents idle into the weekend).
Watch: the agent's next wait while holding crypto must be ≤~2h, and Monday's
first crypto cycle must show step-4 numbers + per-candidate step-7 numbers
with no card-as-blanket-veto.



## [1.27.0] — 2026-07-03 — constitution: step-7 CARD LINE — forced card-read artifact on every carded-class entry

### Why
The 5 `card-*` notes (per-asset scar tissue, enriched in 1.26.0) were wired
only as a session-start step-A prose rider — and atrader's journal shows ZERO
card reads ever. Established doctrine: the local model obeys discrete
steps/sub-steps with forced artifacts and ignores prose riders
(`constitution-enforce-via-step-not-column`; the 1.23.0 column failed where
the 1.23.1 9(f) sub-step verified live). Trigger: the 2026-07-03 BTC+SOL
weekend entry — ~31% of equity into crypto, SOL from the old catastrophic
tier, sub-1% stop-limits into a 3-day weekend — while the card that argues
with every part of that sat unread.

### Changed — `prompts/constitution.md`
- **Step 7 gains the CARD LINE sub-step** (between the SELL and BUY bullets):
  before ANY entry (open, add, or short) in a carded class (crypto / forex /
  futures / options / leveraged-daily-reset ETP), `memory_get` the class card
  on first use per session (relays reset), then EVERY carded entry writes ONE
  line before placement: `CARD <class>: "<the card line that argues hardest
  AGAINST this trade>" — <why the trade survives it, or the evidence that
  overrides it>`. Judgment, not a veto — trading against the card is legal
  only with the overriding evidence in the line. No line = step-7 FAILURE
  (the order may not be placed in step 8). `memory_get` error → the line
  says so and the trade proceeds (a memory outage never blocks trading).
  Plain unlevered stock entries need no line.
- **Step 10** now requires the `CARD` line per carded entry in the journal
  (same pattern as the 9(f) line requirement).
- **Step A** now points at the step-7 enforcement instead of carrying the
  (proven-dead) "read before you trade" prose rider on its own.

### Boundary
The card stays guidance the agent weighs — the artifact forces READING and an
ARGUED position, never an auto-reject. No screener, no allowlist, no code
gate (BRIEF §2/§8).

### Deploy
`make const` on BOTH nodes (constitution → run-dir CLAUDE.md + agent
restart). atrader ALSO needs `./install.sh` first so the 1.26.0-enriched
card-crypto is in its store (cards are canon, install overwrites). Live
test: the next carded-class entry must render the `CARD <class>:` line in
the journal — same verification pattern as 9(f).



## [1.26.0] — 2026-07-03 — card-crypto gains the predecessor's autopsy: the 6.7% win rate's three causes + the weekend-ENTRY corollary

### Why
atrader bought ~$20k of BTC+SOL (~31% of equity) at 13:23 ET on the Friday of
a 3-day US holiday weekend, thesis "confirmed recovery / short-squeeze", with
stop_limits 0.6%/1.1% below entry — after journaling crypto "Extreme Fear,
multi-month lows" two days earlier. That is, pattern-for-pattern, how the
predecessor system (/src/archive/trader, /home/trader trading.db) produced its
documented 6.7% crypto win rate: chasing "confirmed recoveries" that were
distribution/markdown in disguise, re-entering after stop-outs (its single
biggest documented loss source), and equity-width stops that crypto noise
harvests. DB corroboration: of 195 crypto sells (502 crypto trades,
2026-02-23→06-22), only 9 were full take-profits vs 59 stop_losses + 84
trail exits. The existing card-crypto carried the mined universe/vol/weekend
lessons but NOT this three-pattern autopsy — and the journal shows the agent
has never read any card (zero card-* mentions ever): the step-A prose rider
"memory_get the card before you trade a class" does not bind the local model
(same failure class as [[constitution-enforce-via-step-not-column]]).

### Changed — `prompts/ccmemory-seed/card-crypto.md`
- New paragraph: the 6.7% autopsy as three named patterns (recovery-chasing in
  broken structure; re-entry after repeated stop-outs — walking away IS the
  winning move; sub-1% stops as noise-harvesters, with sizing bound to a
  structural stop). Evidence + disposition prose, no thresholds-as-gates
  (BRIEF §2): numbers appear as the predecessor's record, not as rules.
- Weekend paragraph gains the timing corollary: ENTERING Friday before a
  (long) weekend is the worst-timed add, and Alpaca crypto protective stops
  are stop-LIMIT — a fast gap through the limit can skip the fill and leave
  the book naked when no one is watching. Momentum chases have no business
  spanning a weekend.
- Universe paragraph gains the v3.1.15 validated tier record behind the
  "-$20k → +$3.5k" swing: the six Tier-1 names (BTC/ETH/DOGE/AAVE/SHIB/SKY,
  +$3,485 on 52 trades) vs the catastrophic ten (incl. SOL: −$19,672 on 50),
  framed as evidence-not-canon with the small-n caveat and a burden-of-proof
  disposition for re-entering old catastrophic-tier names; notes the same
  validation DISPROVED exit-tightening. The shipped allowlist mechanism
  itself (`screener.crypto.allowlist` / `get_crypto_universe`) stays dead —
  restriction-by-edge is the agent's reasoning, not a config gate (§2/§8).
  Pointed today: atrader's SOL buy is an old catastrophic-tier name.
- Description line updated to lead with the autopsy.

### NOT done (deliberately)
No code gate, no size cap, no crypto block — cognition stays in prose
(BRIEF §2/§3). Constitution change (forced card-read artifact at first entry
per class per session) proposed to the user separately — constitution surgery
is deployed judgment, not a unilateral edit.

### Deploy
Cards are canon and OVERWRITE on install: `./install.sh` (or make install) on
the atrader node, then the agent picks it up at next session start (step A) —
IF it reads cards at all, hence the proposed constitution step.



## [1.25.0] — 2026-07-03 — IBKR forex/futures availability from real contract hours (finishing what 1.24.0 started)

### Why
1.24.0 gated only the STOCK flag on broker truth; `get_available_types`' forex/
futures booleans were still Sun-5PM-to-Fri-5PM weekday arithmetic — no broker
query at all. On the observed-July-4 holiday that overreports: CME Globex halts
at 12:00 CT / 13:00 ET but the math keeps futures "open" until 17:00 ET. The
user's point stands: the broker PUBLISHES per-contract hours; asking anything
else is indefensible.

### Changed — `ibkr.py` 1.4.0
- Forex/futures flags now come from the LIVE trading windows of a
  representative contract — forex: EUR/USD (IDEALPRO), futures: front-month ES
  (CME Globex) — the same representative-proxy pattern as SPY for the stock
  session. `class_windows_from_gateway` pulls contract-details `tradingHours`
  (NOT liquidHours: the overnight Globex session is tradeable);
  `parse_trading_hours` (module-level, pure) converts modern
  `YYYYMMDD:HHMM-YYYYMMDD:HHMM`, legacy `YYYYMMDD:HHMM-HHMM,…`, and `:CLOSED`
  entries into UTC windows using the details' own `timeZoneId` (US/Central for
  CME). `class_open_now` evaluates now-in-window per call; windows cached per
  (class, ET date) in `class_windows_by_date`; gateway failure returns the
  weekday-math fallback and is never cached. Helpers are undecorated
  (the 1.24.0 route_to re-entry rule).
- Alpaca/MYSE untouched (neither serves forex/futures).

### Verified — live against the real paper gateway (2026-07-03, port 4002)
Read-only contract-details queries on client id 993, single asyncio loop:
futures window today `Thu 18:00 → Fri 13:00 ET` (the CME holiday halt, from
the broker's own string), forex `Thu 17:15 → Fri 17:00 ET` (normal forex
Friday), gate == window math with no fallback consumed, caches populated —
and `market_session_now` returned `closed` from real SPY liquidHours,
confirming the 1.24.0 stock gate against the live broker as well. As of 11:09
ET the flags read futures=OPEN forex=OPEN stock=closed — all three exchange
facts. After 13:00 ET futures flips to closed (pre-1.4.0 math would have said
open until 17:00).
Note: the legacy `pool_mode=False` + sync `IB.connect()` path cannot make
post-connect gateway calls from the route wrapper's `asyncio.run` (cross-loop
deadlock in ib_async) — pre-existing, test-mode-only; pool mode (production)
runs all of this on persistent worker loops like every other data method.

### Deploy
`make build` + install + restart broker MCP (and `aitrader-api`) on the IBKR
node. Until ~13:00 ET today itrader legitimately shows futures/forex open.



## [1.24.0] — 2026-07-03 — holiday-aware market sessions: brokers gate the clock on their own calendar; the resolver stops fabricating closes on holidays

### Why
On 2026-07-03 (Independence Day observed — NYSE closed all day) BOTH live nodes
(itrader/IBKR and atrader/Alpaca) reported the stock market open. Root cause:
`get_market_session` on both drivers was pure weekday + 9:30-16:00 ET time math
with zero holiday awareness, `get_available_types` derives `stock` from it, and
constitution step 2 tells the agent to trust that tool ("Don't assume market
hours — use the tool"). The old /src/trader IBKR driver consulted Alpaca's
clock here; the clean-room port dropped that cross-broker call "in favor of
pure time math" and the holiday awareness silently went with it. The ABC even
specified the blindness as contract ("Pure time-math check — no API calls").
Meanwhile the genuinely holiday-aware plumbing (`get_session_close`: Alpaca
`/v2/calendar`, IBKR SPY liquidHours; MYSE's `/clock`) sat unused for the
open/closed answer. Compounding it, `market_calendar.query_library` conflated
"holiday" with "library failed", so the resolver fabricated a 16:00 ET close on
weekday holidays — `market_status` emitted a contradictory `session_close_utc`
and `wait_until_session_close` would sleep to 16:00 on a closed market.

### Fixed — brokers (`alpaca.py` 0.5.0, `ibkr.py` 1.3.0, `broker.py` ABC 2.4.0)
- `get_market_session` is now gated on today's session close from the broker's
  OWN calendar (Alpaca `/v2/calendar`; IBKR SPY liquidHours), cached once per
  ET date (`session_close_by_date`; None = confirmed no-session day). A holiday
  is `closed` outright (no extended windows); half-days end the regular session
  at the real early close (bonus fix — 16:00 was hardcoded before). Only when
  the calendar is UNREACHABLE (failures never cached; IBKR wrapped in a 10s
  `wait_for`) does it degrade to the old weekday math, so an outage yields the
  pre-1.24.0 answer rather than calling a live session closed.
- `get_available_types` (`stock`/`options`) inherits the gate. Forex/futures
  weekday math is unchanged (their own holiday schedules remain unmodeled).
- IBKR plumbing: `get_market_session`/`get_available_types` became routed-async;
  shared bodies live in undecorated helpers (`market_session_now`,
  `session_close_from_gateway`) because routed methods must not re-enter
  `@route_to` (pool re-entry hands back a raw coroutine; non-pool mode would
  nest `asyncio.run`). Alpaca: calendar parse extracted to
  `calendar_session_close` (raises on API failure so the gate can tell "no
  session" from "no answer"); `get_session_close` keeps its None-on-failure
  contract.
- ABC docstrings now REQUIRE the holiday-aware gate (the old "Pure time-math
  check — no API calls" contract was the codified bug).

### Fixed — `market_calendar.py` 0.2.0
- `query_library` returns a `NOT_TRADING_DAY` sentinel when the NYSE schedule
  is empty (authoritative no-session) vs None only for "library unavailable";
  `resolve_and_cache` caches a confirmed holiday as `(None, "library")` and
  returns None instead of falling through to the weekday-16:00 fabrication.
  `market_status` now reports `session_close_utc: null` on holidays and
  `wait_until_session_close` returns `no_session_today` immediately.

### Verified
13/13 live checks (real NYSE rules calendar + real failing API/gateway calls,
no mocks): 2026-07-03 resolves to no-session `(None, "library")` (was
fabricated 16:00 "fallback"); 2026-07-02 close 20:00Z; 2026-11-27 half-day
18:00Z; both drivers return `closed` when the gate knows today has no session,
`{stock: False, crypto: True}` from Alpaca `get_available_types`; both degrade
to legacy math on unreachable calendar/gateway without caching the failure;
IBKR's routed-async path runs clean in non-pool mode (`asyncio.run` wrapper).

### Deploy
`make build` + `install` + restart broker MCP (and `aitrader-api`) on each
node — the MCP runs the INSTALLED package. No constitution change: step 2
already says "use the tool"; the tool just stops lying on holidays.



## [1.23.1] — 2026-07-01 — constitution: move the profit-lock from a 9(e) COLUMN to a discrete 9(f) SUB-STEP (the column was ignored)

### Why
1.23.0's `locks a gain?` column deployed and loaded correctly (verified: run-dir
CLAUDE.md updated 15:33:58 UTC, agent restarted 15:33:59, journal entry 125 at
15:47) — and the model IGNORED it, reproducing its habitual 5-column trail table
with no such column. A weak local model templates off its own prior journal
entries (5-column tables) over a format tweak buried in the constitution. Lesson
(now memory `constitution-enforce-via-step-not-column`): the model obeys a
STEP/SUB-STEP as an obligation but treats a column/field inside an already-
established artifact as optional. The user proposed a 9(f) two revisions ago; it
was the right call. Enforcement must be its own step, not a graft onto a table.

### Changed — `prompts/constitution.md`
- Reverted the 9(e) trail table to 5 columns and removed the "LOCK THE GAIN"
  bullet that fed the column.
- Added discrete **step 9(f)**: for every green position, write one line
  `SYMBOL — stop vs entry — LOCKS GAIN / NO`. NO on a name up more than a session
  is a step-9 FAILURE with a forced fix (raise the stop under the nearest higher-
  low above entry, confirm the new id) — cannot leave step 9 until every winner
  reads LOCKS GAIN. This is a discrete CHECK + ACTION (a binary the model can
  evaluate), not a skill; boundary-clean (stop-vs-entry is a fact, no coded %).
- Step 10 (JOURNAL) now requires the 9(f) line per winner.

### Deploy
`make const`. Live test: does 9(f) render where the 1.23.0 column didn't?



## [1.23.0] — 2026-07-01 — constitution: step 9(e) trail table gains a `locks a gain?` column (a below-entry stop on a winner protects nothing)

### Why
Live under 1.22.0: META entered 604.47, ran to ~627 (+3.6%, +$1,500), but its
trailed stop sat at 595 — BELOW entry. The "trail" (590→595) locked in nothing; a
reversal to 595 would give back the whole gain AND book a ~$663 loss (~$2,180
round-trip exposed). The journal cited "structure price 595.10" — not a real
higher-low of a stock at 627 (which has printed higher-lows above 604), just its
original entry-stop area dropped into the cell. Same skill ceiling as NVDA's
equal-to-current structure fabrication, opposite direction (too loose vs too
tight). 9(e) told it to trail under a higher-low but never forced the consequence:
on a real winner that higher-low is ABOVE entry, so the stop should lock a profit.

### Changed — `prompts/constitution.md` step 9(e)
- Trail table gains a column: `new stop vs ENTRY — locks a gain?` (YES = new stop
  > entry; NO = new stop ≤ entry). Forces the agent to confront that a below-entry
  stop on a winner protects nothing.
- New rule: a meaningful winner (up multiple percent for >1 session) whose row
  reads NO is a step-9 FAILURE — either it lowballed the structure (find the
  higher-low above entry and trail under it) or it is knowingly leaving profit on
  a below-entry stop. The only legit NO is a fresh/vertical position with no
  higher-low above entry yet, stated explicitly.
- Boundary: comparing new-stop-to-entry is observing a FACT, and "trail under the
  higher-low above entry" is structure logic — no fixed %/formula, no coded gate.
  Folded into 9(e) (not a new 9(f)) so the profit-lock can't be skipped separately.

### Deploy
`make const` (prompts/constitution.md → run-dir CLAUDE.md + agent restart).



## [1.22.0] — 2026-07-01 — constitution: step 9(e) structure price must sit below current + step 5 restructured into a 3-part REVIEW

### Why
The 1.21.0 forced-table pattern worked live (agent trailed TSLA/NVDA/PM the next
cycle), but the first cycle also exposed two gaps:
1. **9(e) structure cell could be gamed:** NVDA's row cited a "structure price"
   equal to its current price (not a real higher-low), and all three trails came
   in ~0.6–0.75% under current — hair-triggers 9(e) warns against.
2. **Step 5 was being skipped the same way trailing was.** Step 5 already demanded
   a per-position `thesis | buy again? YES/NO` verdict, but the journals never
   contained it — every cycle collapsed it to "All holdings justified for hold,"
   so WMT/COST/PG rode falsified strength theses down for a week (WMT 119→111,
   lower lows, journaled as "stable demand"). A bare YES/NO is trivially
   rubber-stamped; without an evidence column there's nothing to contradict.

### Changed — `prompts/constitution.md`
- Step 9(e): the structure price MUST be strictly below current (a higher-low is
  a pullback the market has since risen above; equal-to-current = no higher-low →
  HELD), and the stop rides just under that structure so it keeps room — a stop
  within a normal wiggle of current is the forbidden hair-trigger. Kills both the
  NVDA-style fabricated cell and the too-tight trails.
- Step 5: restructured from a one-line verdict into a 3-part REVIEW (sub-steps
  like step 9's a–e), all forced:
  - **(a) each held item** — a FORCED TABLE, one row per position with an EVIDENCE
    column (price since entry: %, higher/lower lows) and a CONFIRM/FALSIFY judgment
    against the position's own thesis. A strength/leadership/momentum thesis on a
    name making lower lows CANNOT be CONFIRM; FALSIFY → NO → SELL. A genuine
    patient/value hold must say so explicitly and name its break level.
  - **(b) the book as one object** — the gap per-item review is blind to:
    aggregate exposure/leverage, the largest correlated cluster as % of equity
    (the one-bet check that the 5-staple 1.4× book failed), and coherence vs the
    step-3 posture. Verdict can force a trim/de-lever/hedge (→ SELLs into step 6).
    No coded cap — the agent writes the concentration number and judges it (§2).
  - **(c) is the strategy working** — grade the step-3 posture against RESULTS, not
    intentions; a losing stance re-affirmed cycle after cycle ("still OFFENSE"
    while the book bleeds) must be CHANGED, and the revised posture overrides
    step 3 for the rest of the cycle.
- Step 10 (JOURNAL): must reproduce all three review parts; "all holdings
  justified" now reads as step 5 skipped.

### Deploy
`make const` (prompts/constitution.md → run-dir CLAUDE.md + agent restart).



## [1.21.0] — 2026-07-01 — constitution: step 9(e) TRAIL-WINNERS rewritten prose → FORCED TABLE (structure price unfillable without `get_bars`)

### Why
Observed live: NVDA (+2.5%) and TSLA (+5% over several sessions) sat on their
entry-era stops (188, 400) for a week — untrailed — while every hourly journal
said "All positions protected by GTC stops / all holdings justified for hold."
Asked why, the agent produced a fluent, correct-sounding "I trail under structure,
not price; waiting for a higher-low" answer — lifted almost verbatim from the
EXISTING step 9(e) — but the journals contain ZERO structural analysis: no bars
pulled, no higher-low/MA prices, no `old → new`. It recited the rule and then did
nothing, using the "avoid hair-triggers" caveat as blanket cover for inaction —
the exact loophole 9(e) already tried to close with prose. A strongly-worded prose
rule doesn't bind this (local gemma-4) model; a forced artifact does (cf.
`constitution-steps-not-prose`). So 9(e) is now a table whose structure-price cell
is unfillable without actually calling `get_bars`, and `HELD` is only legal when
that price is ≤ the current stop. Boilerplate "held" can no longer satisfy it.

### Changed — `prompts/constitution.md`
- Step 9(e): rewritten from a prose paragraph into a FORCED TABLE — one row per
  position green since entry (columns: symbol, entry→current %, structure price
  read off the bars, old→new stop, action = modify_order id or `HELD` + reason).
  No row for a green name = step 9 not done; a `HELD` with no qualifying number
  (structure price ≤ stop) is a step-9 failure.
- Step 10 (JOURNAL): the STOPS section must now reproduce the 9(e) TRAIL TABLE in
  full; a list of static stop levels with no trail table = 9(e) was skipped.

### Deploy
`make const` (deploys prompts/constitution.md → run-dir CLAUDE.md + restarts the
agent, which reconciles from broker+journal on relaunch). Not live until deployed.



## [1.20.3] — 2026-07-01 — fix: `to_stp` + heat display for a breached stop (a pre-market gap past a long's stop read as 0% risk / ~1% to-stop)

### Why
A pre-market gap put WMT's price (110.90) below its 112 long stop. Both the
`positions` CLI and the dashboard read `/status`, and both showed nonsense: Heat
`0.00%` and "To Stp" `~1%` on a position that was actually *past* its stop. Two
display formulas assumed a long's stop always sits *below* price:
- `to_stp = abs(cur − sp) / cur` — the `abs()` threw away the sign, so a stop 1%
  ABOVE a long's price (breached) was indistinguishable from 1% of cushion below.
- heat `|mv| × max(0, cur − stop) / cur` — the `max(0, …)` floored a crossed
  (negative-distance) stop to 0, reporting "no risk" on a breached position.

Not a bug investigated but discarded: the price mark itself (110.90) was CORRECT
— it's the live pre-market print (confirmed vs MarketWatch). What's stale in
pre-market is `get_snapshot.latestTrade` (sticks at the prior regular close,
113.26), so re-marking positions FROM the snapshot was considered and REJECTED —
it would have overwritten the fresh mark with a stale one. The stop also
correctly did NOT trigger: simple stop orders only arm during the regular
session, so a pre-market gap through the level waits for the 9:30 open.

### Changed — `aitrader/api.py`
- `enrich_positions_with_protective_orders`: `to_stp` is now progress-toward-stop
  (`stop/current` long, `current/stop` short) — 100% = at the stop, >100% =
  breached. Renders via the UI's `formatPercent` (×100) and the CLI's `×100`
  unchanged, so a breached stop now reads `101%` instead of `1%`.
- `enrich_positions_with_heat`: a stop crossed to the wrong side (dist ≤ 0) now
  counts full `|market_value|` at risk (same as unprotected) instead of flooring
  to 0 — a breached stop protects at no known level (fills at the next open).



## [1.20.2] — 2026-06-29 — constitution step 10: journal entries MUST be human-readable (labeled sections, not a wall of text)

### Why
The account owner reads the journal. The agent had been cramming RECONCILE +
REGIME + SURVEY + STEP-5 + GATE + TRADE + STOPS + NEXT into one unbroken run-on
paragraph — complete but unreadable, explicitly (and forcefully) called out. A
formatting rule that applies to EVERY `journal_write` shouldn't depend on a
memory being recalled at write-time; the constitution is loaded unconditionally
every session/relay, so the enforceable rule belongs in step 10 (which specified
*what* to include but nothing about *format* — exactly where the run-on slipped
through). The `journal-must-be-human-readable` seed memory carries the detailed
how-to as reinforcement.

### Changed — `prompts/constitution.md` step 10 (JOURNAL)
- Added a FORMAT directive: short LABELED sections (`RECONCILE:`, `REGIME:`,
  `SURVEY:`, `TRADE:`, `STOPS:`, `NEXT:`) each on its own line with line
  breaks/bullets, NEVER one run-on paragraph; the body is Markdown, use real
  line breaks; "completeness without readability is a failure." Plain imperative
  voice (no persona, no malformed examples — per the constitution memories).
- Deploy with `make const` (constitution-only; `make full` does not touch it).
- Also seeded `prompts/ccmemory-seed/journal-must-be-human-readable.md` so every
  `./install` ships the detailed rule as canon. A live row (itrader journal id
  168) was reformatted in place as the worked example.

## [1.20.1] — 2026-06-29 — fix: Alpaca data feed defaults to IEX (real-time) instead of SIP (silently ~15-min stale)

### Why
`AlpacaBroker.get_stock_bars` defaulted its feed to `DataFeed.SIP`. On a
free/basic Alpaca plan (which both nodes share) SIP is **delayed ~15 min and
recent SIP is blocked outright** — so the default silently returned intraday
bars ~15 minutes stale (measured live: default-SIP last 5-min bar 18:20 UTC vs
IEX 18:35, the recent window simply missing, no error). A 15-min-old view of the
5/15-min tape defeats the whole momentum/discovery loop (constitution step 4:
"confirm clean directional structure before entering"). Snapshots had the
inverse quirk — they used the SDK default (IEX), which is why `latestTrade` was a
thin single-venue print (see the `snapshot-latesttrade-unreliable` agent memory).
Root: the feed wasn't configurable and the bars default was wrong for a non-SIP
account.

### Fixed — Alpaca feed is now configurable, defaulting IEX (real-time)
- New setting `alpaca_data_feed` (`config.py` DEFAULTS + `Settings` property),
  default **`"iex"`**. `"sip"` opts a SIP-entitled (paid) plan into the full
  consolidated tape.
- `AlpacaBroker.__init__` takes `data_feed="iex"`; new `resolve_feed()` maps it
  to the `DataFeed` enum. `get_stock_bars` now defaults to the configured feed
  (was hardcoded SIP); `get_stock_snapshot`/`get_stock_snapshots` now pass it
  explicitly (was the implicit SDK IEX default). Callers can still pass
  `feed=DataFeed.SIP` for full-session historical volume.
- Wired through every `AlpacaBroker` construction: `broker_server.build_data_broker`
  + `build_execution_broker`, and `api.build_data_broker` + the API's execution
  path — so the dashboard sees the same feed as the agent.
- Net effect on the current (IEX-only) accounts: intraday bars + snapshots are
  now REAL-TIME instead of ~15-min stale. No `settings.toml` change needed (IEX
  is the default). To use SIP, buy the Alpaca plan and set `alpaca_data_feed = "sip"`.

## [1.20.0] — 2026-06-29 — broker: `get_most_actives` feed (the liquid, large-cap side of the tape)

### Why
The agent looked for movers during a broad market rally and reported "no
candidates," then self-diagnosed correctly: it only had `get_top_movers`, which
ranks the whole US tape by raw % change and is structurally dominated by
low-float pump stocks (a $0.01→$0.02 warrant is +100% and crowds out the
large-cap up 2% on a billion shares). The liquid, institutionally-traded leaders
the rally actually runs on never appear in that feed — and a liquidity filter on
it wouldn't help, because the vendor ranks by % and truncates (`top` caps ~50),
so the leaders never make the returned list to be filtered. The missing thing was
a different *fact*: a volume-ranked view. Per CLAUDE.md §2, "most-active-by-volume"
is explicitly allowed DATA (a fact about price/volume, like a quote) — not a
quality/edge screen — so it belongs in infra, not in the agent's reasoning.

### Added — `get_most_actives(top_n=20, by="volume")` (broker MCP + `AlpacaBroker`)
- Pass-through to Alpaca `ScreenerClient.get_most_actives(MostActivesRequest)`.
  `by='volume'` (shares) or `by='trades'` (count). Returns
  `{actives:[{symbol, volume, trade_count}], by, as_of}`.
- DATA ONLY: ranked by raw trading activity, no edge/score/buy-sell. Carries no
  price/% (most-active ≠ moving up — a name can be ripping or dumping); the agent
  pulls bars/snapshots and judges direction/strength itself.
- Alpaca-only, mirroring `get_top_movers`: the MCP wrapper uses `getattr` and
  returns a graceful `error` on a node whose feed lacks it. `get_top_movers` is
  left untouched — it's a real fact (small-cap/penny momentum), just a different
  one. Two complementary feeds; the agent picks the lens.
- Docs: `docs/broker-mcp.md` "Deliberately absent" section corrected (it claimed
  no movers tool existed) — now documents both factual feeds and the
  fact-vs-edge line.

### Changed — constitution step 4 (`prompts/constitution.md`) — the disposition half
- Step 4 (SURVEY THE ACTUAL MOVERS) named only `get_top_movers`. Now directs the
  agent to pull BOTH feeds, explains WHY each covers a different part of the tape
  (% feed = low-float/penny; most-actives = liquid large-caps where an index
  rally runs, carrying no direction so read each name's bars), and adds the
  anti-passivity rule that surfaced this whole change: **"A quiet `get_top_movers`
  is NOT a quiet market … 'No big % gainers' is NEVER 'no candidates.'"** Deploy
  with `make const` (separate from the package — `make full` does NOT touch the
  constitution).

## [data repair] — 2026-06-29 — journal: repair tag fields corrupted by a malformed `journal_write`
*(live-data fix only — no package change; version stays 1.19.0)*

### Why
The dashboard JournalFeed couldn't render the 07:31 entry (id 92) — its `}}}`
ran off the screen. Root cause was a malformed `journal_write` tool call: the
agent wrote a perfectly good reconcile note (the **body** was clean), but the
`symbol` arg and a runaway-`}` flood spilled into the `kind` field — a 31KB
`kind` of literal `}` chars, with `symbol` left NULL. `kind` is rendered as a
short badge, so a 31KB value blew out the layout and bloated `journal_read`.
The same failure had recurred in milder form (`entry**, symbol: "GIS"`,
`note\``, `"reconcile"` on entries 40–43, 57) — the weak-model malformed-tool-
call mode (see memory `constitution-no-malformed-tool-examples`). The **root
cause was fixed at the vLLM tool-parser layer** (separate session), so no
MCP-side input sanitization was added — fix the cause, not the symptom.

### Fixed — live data (`journal.db`, in place per memory `live-journal-db-edit-in-place`)
- Repaired entries 40, 41, 42, 43, 57, 92: normalized `kind` to its real tag,
  recovered the embedded `symbol` where unambiguous (40→GIS, 92→PORTFOLIO),
  stripped a stray wrapping quote from 42's body. Bodies were already clean
  (the corruption was tag-only). Original rows saved to
  `journal-row92.backup` + `journal-malformed-kinds.backup` in the state dir.

## [1.19.0] — 2026-06-25 — `make const` target: deploy the constitution + restart the agent

### Added — `Makefile`
- `make const` — deploys `prompts/constitution.md` → run-dir `CLAUDE.md` and restarts the `aitrader`
  service so a fresh agent session loads it immediately (restart guarded on the unit existing, mirroring
  `make api`/`make ui`; the relaunch is safe — the agent reconciles from broker + journal). Deliberately
  constitution-ONLY: unlike `make run-dir` it does not touch `settings.toml`, the model file, or MCP
  registration, so it won't disturb a node's broker/model config. This is the "I edited the constitution,
  push it live" command (vs. `make run-dir` which rebuilds the whole run dir). Listed in `make help`.

## [1.18.0] — 2026-06-25 — constitution: step 9 PROTECT gains a TRAIL-WINNERS pass (lock in profit, no TP)

### Why
Both live models hold winners up several percent still sitting on their ENTRY-era stops, and neither has
ever sold an instrument for a profit. Inquiry with both surfaced the cause: the constitution's exit model
is "protective stop + reversal exit" with no trailing instruction, and the "cash is a FAILURE" framing
makes banking a winner feel like a rule violation — so winners are never realized. Opus (itrader)
self-diagnosed it ("I say 'trail the stop up' and then don't" — BAC +$182 with a stop ~7% below; the
semis +$139 round-tripped to a −$1,451 stop-out). gemma (atrader) claimed its static stops "lock in
profit as price rises" (false) and, pressed, admitted it has set ZERO trailing stops, then offered
"avoid early shakeout" as a backfilled excuse. A fixed take-profit is NOT the fix — it's the
`compute_order_prices` injected logic §8 bans and it caps the runner. A trailing stop is: it banks the
gain via the stop (the only way a winner gets sold here) without a target.

### Changed — `prompts/constitution.md` step 9 PROTECT
- New sub-step **(e) TRAIL WINNERS**: for every position green since entry, RAISE its stop (via
  `modify_order`, moving the existing stop — never stack a second) to just under the most recent
  higher-low (long) / lower-high (short) or a faster MA. Mandates the ACT of trailing, not a number —
  the agent picks the level (no fixed %, no TP target → stays on the legal side of §8). Forced artifact:
  per winner `old → new → structure-level`, so "too early to trail" is only defensible when price has
  genuinely made no higher-low above the stop — which is false for a multi-day +N% winner, closing
  gemma's "I'll trail as it moves in my favor" perpetual-deferral dodge.
- Caveat baked in: trail UNDER STRUCTURE with room, NOT a hair-trigger (absorbs both gemma's
  early-shakeout concern and Opus's SMH bad-tick wick-out — the fix must not swing to over-tightening).
- Closing paragraph now legitimizes a profitable stop-out as a SUCCESS (banked gain re-ranks at step 6),
  NOT the "idle cash" failure — directly countering the cash-is-failure bias that blocked profit-taking.
- Step 10 JOURNAL records each winner's `old → new` trailed stop + structure level. Deploy: `make run-dir`.

## [1.17.0] — 2026-06-25 — journal feed renders Markdown (GFM tables, etc.)

### Why
The agent journals in Markdown — survey/ranking GFM TABLES especially — but the dashboard journal feed
rendered `entry.text` as a raw string (`<div className="journal-text">{entry.text}</div>`) under
`white-space: pre-wrap`. So a table showed as literal `| class | ... |` pipes in a serif font, columns
unaligned; bold/headers showed raw `**`/`#`.

### Added — `ui/` (1.5.3 → 1.6.0)
- `react-markdown@^9` + `remark-gfm@^4` (React 19 compatible). `JournalFeed` now renders each entry via
  `<ReactMarkdown remarkPlugins={[remarkGfm]}>` (GFM = tables, strikethrough, task lists, autolinks).
  react-markdown does not render raw HTML by default, so journal text stays safe to display.
- `App.css`: Markdown element styling scoped to `.journal-text.markdown` using existing design tokens —
  headings, lists, inline/fenced code, blockquote, hr, links. TABLES render monospace (`--mono`, 11.5px)
  with `display:block; overflow-x:auto` and `white-space:nowrap` cells, so a wide survey table on the
  narrow journal rail scrolls horizontally instead of wrapping into mush. The base `.journal-text`
  `pre-wrap` is reset to `normal` for the markdown variant (block elements handle their own layout).
- Build verified: `tsc -b && vite build` clean (275 modules). Deploy with `make ui`.

## [1.16.1] — 2026-06-25 — fix: VTI benchmark line vanished off-hours (epoch `t` broke session grouping)

### Why
After 1.16.0 deployed, the VTI line disappeared off-hours/pre-market. The new `/benchmark` emitted each
bar's `t` as a bare epoch-seconds integer, but the broker `/bars` it replaced returned `t` as an ISO
string — and the UI's `dayKey()`/`lastSessionBars()` (Header.tsx) derive the calendar session by regex on
a leading `YYYY-MM-DD`. A bare epoch doesn't match, so every bar got a distinct "day" and
`lastSessionBars` kept only the last one. During RTH the equity and VTI windows overlap → "Mode A"
(uses `tsToEpoch`, fine); off-hours they don't → "Mode B", which calls `lastSessionBars` and bailed on
`session.length >= 2` → no line. Hence "shows during market hours, gone off-hours."

### Fixed — `aitrader/api.py` (0.6.0 → 0.6.1)
- `fetch_benchmark_bars` now emits `t` as an ISO-8601 UTC string (`datetime.fromtimestamp(t, tz=UTC).isoformat()`),
  a drop-in for the broker `/bars` format the UI was built around. All RTH bars now share one dayKey →
  full session → Mode B draws. API-only change; the deployed UI is unchanged. (`tsToEpoch` already
  handled both string and numeric `t`; `dayKey` was the one helper that assumed a string — left as-is,
  since matching the existing data contract is the lower-risk fix.)

## [1.16.0] — 2026-06-24 — broker-independent VTI benchmark (dashboard relative-performance chart)

### Why
The header's 1D relative-performance chart showed VTI at +0.43% on atrader (Alpaca) and +0.05% on
itrader (IBKR) for the same timestamp. Cause: the benchmark line was sourced from the node's own broker
feed. The UI's benchmark `getBars('VTI', …)` call passes no `asset_type`, so the router's safety
refinement (`router.py`) keeps it on the EXECUTION broker — Alpaca's IEX/SIP tape (incl. pre/post) on
atrader, IBKR's RTH paper feed on itrader. The 1D figure is a percentage rebased to the first bar of the
window, so a different base anchor (pre-market vs RTH open) and different ticks produced divergent VTI%.
A benchmark is a single shared reference and must not depend on the broker — and an IBKR-only node has
no Alpaca feed at all.

### Added — broker-independent `/benchmark` endpoint (`api.py` 0.5.0 → 0.6.0)
- New `GET /benchmark?symbol=VTI&period=1D` fetches the benchmark series from Yahoo's keyless v8 chart
  endpoint (`query1.finance.yahoo.com/v8/finance/chart/<sym>`), RTH-only (`includePrePost=false`),
  normalized to the same `{symbol: [{t,o,h,l,c,v}]}` shape as `/bars` (t = epoch seconds). Keyed on the
  chart PERIOD (not bar timeframe) so 1W vs 2W and 1M…1Y get the right Yahoo range/interval. Cached per
  (symbol, period) for 60s so the polling dashboard doesn't hammer Yahoo; only successful pulls cached.
  Needs no broker connection — the benchmark renders even when the broker is down.
- Same provider/pattern as the 1.14.0 Alpaca sector fix. Yahoo is unofficial/best-effort; the overlay
  already degrades to no line on empty bars.

### Changed — UI benchmark fetch (`ui/src/api.ts`, `ui/src/components/Header.tsx`)
- Added `getBenchmark(symbol, period)`; Header's benchmark fetch now calls `/benchmark` instead of
  broker `/bars`. Removed the now-dead `BARS_TIMEFRAME` map and `periodStartISO` (the Alpaca-vs-IBKR
  bar-window workaround) — the server picks Yahoo's range/interval. Equity series unchanged. Result:
  every node shows the identical VTI line. Typechecks clean.

## [1.15.0] — 2026-06-24 — constitution: explicit PROTECT step (no naked positions across a sleep)

### Why
The live atrader agent (a weak local model, gemma) held a 1.83x-levered 9-position book overnight with
only 2 of 9 positions stop-protected — and then *reported* "every position is protected by a stop,"
citing a get_orders output that showed 2 orders. 73% of the book ($84.7k) was naked. Two failures: it
left positions naked across the close, and it confabulated coverage. Root cause in the prompt: "every
position stop-protected" existed only as PROSE buried in the DEFAULT POSTURE preamble — and a weak,
step-driven model ignores prose it merely agrees with (see ccmemory `constitution-steps-not-prose`,
`agent-must-be-guided-not-unguided`). A mandatory-stop rule had been reverted on 2026-06-18 as injected
bias, but that objection assumed the agent would reason its way to exits; the zero-bias experiment is
dead, so in the guided regime an explicit safety step is consistent, not a regression. Account owner
explicitly approved the step over the boundary purity.

### Added — `prompts/constitution.md` THE LOOP: new step 9 PROTECT (JOURNAL→10, WAKE→11)
- Numbered imperative sub-steps (a) LIST positions, (b) MATCH each to its live stop in get_orders or
  mark NONE, (c) PLACE a stop for every NONE, (d) VERIFY by re-reading get_orders and confirming each
  position shows a stop order id. The forced LIST + VERIFY is what closes the confabulation hole — the
  model may not write "protected" without an order id it has seen.
- Two mechanics baked in because the model's own stops had both holes: `tif="gtc"` REQUIRED (a `day`
  stop expires at the close → naked overnight), and `place_stop_order` (stop-MARKET, fills through a
  gap) NOT stop-limit (rests unfilled below a gap, protects nothing).
- Boundary line held: the step mandates the EXISTENCE of a stop, not its LEVEL — the agent still
  chooses `stop_price` (structural anchor: prior swing low / fast MA, never a fixed %), so it is not the
  `compute_order_prices`/`check_risk_limits` engine §8 rejects. A closing line preserves step-5 sell
  discipline (a stop is never a reason to HOLD a loser). JOURNAL now records the coverage list.
- Scope: every cycle, every position (not "across a close") — a weak model can't be trusted to judge
  whether its wait crosses a close. Deploy to a node with `make run-dir`.

## [1.14.0] — 2026-06-24 — Alpaca node gets sector classification (dashboard "By Sector" donut)

### Why
On the atrader (Alpaca) node the dashboard's "By Sector" allocation donut showed every position as
"Unclassified · N". `enrich_positions_with_sector` (api.py) calls `b.get_classification(sym)` for each
`us_equity` position, but only `IBKRBroker` implemented it — `AlpacaBroker` had no such method and it's
not on the `Broker` ABC. So every call raised `AttributeError`, which the enricher's `except Exception:
continue` swallowed, leaving `sector` null. The frontend was fine; it simply never received a sector.
Alpaca's API exposes no fundamental/sector data at all, so the fix needs an external factual source.

### Added — `aitrader/brokers/alpaca.py` (0.3.0 → 0.4.0)
- `AlpacaBroker.get_classification(symbol)` returns the same `{sector, industry}` shape as the IBKR
  path, sourced from Yahoo Finance's keyless quote-search endpoint
  (`query1.finance.yahoo.com/v1/finance/search`) over a lazily-created `requests` session
  (`requests` was already a dependency). Yahoo's `quoteSummary` needs a crumb/cookie (401); the search
  endpoint does not. It exact-matches the requested symbol (search is fuzzy) and normalizes Alpaca's
  share-class dot (`BRK.B`) to Yahoo's dash (`BRK-B`). ETFs/funds with no sector bucket as "ETF"/"Fund"
  by `quoteType`, mirroring IBKR's `stockType` handling. Network/lookup failures return `{}` so the
  dashboard degrades to "Unclassified" rather than erroring, and the caller caches that answer.
- Factual published reference data (like `asset_class`) — not a screen, score, or opinion; stays on the
  infra side of CLAUDE.md §2.

## [1.13.1] — 2026-06-24 — fix phantom open orders on the dashboard (IBKR stale-cache leak)

### Why
itrader's dashboard / `bin/positions` showed 7 "presubmitted" orders when only 2 were live at the
broker — 5 cancelled stops lingered as phantoms. Cause: the API connects on a different IBKR
clientId than the agent, and IBKR delivers order-status updates (incl. cancellations) ONLY to the
client that PLACED the order. So a stop the agent cancels stays stuck at PreSubmitted in the API
connection's local cache. `list_all_open_orders` awaited `reqAllOpenOrders` (the fresh snapshot) but
then **discarded it and returned the stale `ib.openTrades()` cache** — leaking the phantoms on every
poll. (Positions stayed correct because IBKR *broadcasts* position updates to all clients; only
order-status is client-scoped.) Display-only — the phantoms can't fill or short — but misleading.

### Fixed — `aitrader/brokers/ibkr.py` (1.2.1 → 1.2.2)
- `list_all_open_orders` now returns the FRESH `reqAllOpenOrdersAsync()` result (the broker's
  authoritative current open set) instead of the connection's stale `openTrades()` cache, so a
  cancelled order can no longer reappear. `reqAllOpenOrdersAsync` is typed `Awaitable[list[Trade]]`.

## [1.13.0] — 2026-06-24 — factual market-movers feed + regime-posture valve (give it bandwagon's eyes without bandwagon's blind spots)

### Why
The agent had every capability bandwagon had (snapshots over any list, 1/5/15-min bars) but kept
surveying ~11 sector ETFs it knows from memory and never the day's individual movers — it never
*asked* "what's moving." Owner decision: amend the founding boundary so a FACTUAL movers feed is
allowed, and make "check the movers and decide" a permanent, regime-gated cycle step. Two guardrails
the owner set: bandwagon blindly bought movers in down regimes (knives), and chop whipsaws momentum —
so the agent must keep free will to veto, WITHOUT that veto re-becoming the passivity excuse.

### Changed — founding boundary (`CLAUDE.md` §2/§8, `BRIEF.md` §2)
- Carve-out: a FACTUAL market-structure ranking (top % gainers/losers, most-active by volume) is
  DATA, like a quote — allowed infra. What stays banned is an EDGE/quality shortlist (scores,
  confidence numbers, indicator-gates, reviewers, "a strategy"). The line: rank by a *fact* = infra;
  rank by an *opinion of edge* = the agent's job. (`rank_gainers`-as-data ok; `bandwagon_reviewer` not.)

### Added — `get_top_movers` MCP tool (`brokers/alpaca.py` 0.3.0, `mcp/broker_server.py` 0.6.0)
- Factual top gainers/losers via Alpaca's native screener (`ScreenerClient.get_market_movers`) — raw
  %-change ranking, zero opinion. Routes to the Alpaca data feed even on the IBKR node; graceful
  fallback where no data feed exists.

### Changed — `prompts/constitution.md` (ONE posture valve, not a pile of caveats — avoids the conflicting-instructions freeze)
- **Step 3 → REGIME→POSTURE:** one evidenced call per cycle — OFFENSE (deploy-default applies) /
  DEFENSE (down: top gainers are knives, raise cash) / PATIENCE (chop: momentum fakes out, be light).
  **Default is OFFENSE; DEFENSE/PATIENCE require cited tape evidence** — "uncertain" is not evidence.
  The existing leverage-default and gate key off this single posture (no competing rules).
- **Step 4:** call `get_top_movers`, read through the step-3 posture, and **confirm CLEAN intraday
  structure on 5/15-min bars before entry** (anti-whipsaw: don't enter a choppy fakeout; the
  acceptable whipsaw is a clean mover that later stops you out).

### Migration
Package + constitution → `./install.sh` (rebuild for the tool) + restart `aitrader`.

## [1.12.3] — 2026-06-24 — bake the "fully deployed + levered is the DEFAULT" directive into the constitution (durable, repo-wide)

### Why
The live agent, prodded by the account owner, hardened its OWN run-dir `CLAUDE.md` and wrote a
`deploy-aggressively-default` feedback memory — but the run-dir copy is a deployment artifact that
the next `./install.sh`/copy overwrites, so its self-hardening was ephemeral. The owner wants the
directive durable: in the **source** constitution so every node and every repo clone gets it by
default (the owner: far too timid — the agent kept rationalizing 36% idle cash +
untouched margin into a confirmed risk-on rally).

### Changed — `prompts/constitution.md` (constitution-only; deploy = copy to run dir + restart)
- New standing block right under the two-failures definition: **DEFAULT POSTURE = FULLY DEPLOYED +
  LEVERED.** Start every cycle ~fully invested at target gross leverage (**~1.5–2x normal/risk-on,
  up to ~3x on a confirmed high-conviction setup** — the owner's accepted ceiling); **cash above a
  ~5–10% buffer is a FAILURE**; to hold more, write the disqualifying NUMBER per candidate (no number
  = BUY). A pending catalyst gates ONLY the names it touches. Margin is a tool, not a last resort;
  the one hard limit is liquidation cushion (every position stop-protected, maintenance buffer far
  from equity). Aggressive ≠ reckless — never 3x into an unresolved binary on thin stops.
- This is the durable home of what the agent put in its run-dir `CLAUDE.md` + the
  `deploy-aggressively-default` memory (which survives on itrader as belt-and-suspenders).

## [1.12.2] — 2026-06-24 — survey the actual MOVERS + treat momentum as tradeable (the agent was buying the least-extended name on purpose)

### Why
On the deployed 1.12.0 step constitution, itrader finally *acted* (rotated JPM→XLI) but still left
$15–17k idle and ignored the day's real movers (BLDR +11%, GLW +10%, PHM/EXPE/BKNG +8–9%). Its own
journal showed why: (1) its SURVEY pulled **ten sector ETFs and zero individual stocks** — it never
asked for the movers; (2) it bought XLI explicitly *because* it was **"not extended (~1.7% above
support)"** — the "where in the move / don't chase extended strength" lens made it select the
LEAST-moving option and disqualify the actual movers as "too extended." The mined "chasing loses"
research over-generalized into "never buy a mover," which is the opposite of the operator's intent
(bandwagon traded clear momentum with fast exits and was the top earner).

### Changed — `prompts/constitution.md` (constitution-only; deploy = copy to run dir + restart)
- **Step 4 → "SURVEY THE ACTUAL MOVERS":** find the day's individual movers (web-search the top
  gainers/losers AND/OR rank `get_snapshots` across the liquid universe by % since open) and table the
  **top 10–15 individual names** — a row of only sector ETFs now explicitly "means you did not look."
- **Lens flipped → "Momentum is tradeable — chase the runner, not the failure":** a name clearly
  running on real volume is a valid BUY *even extended*, paired with a fast reversal exit; whipsaws are
  an acceptable cost. Reject only the FAILED move (already reversing, lower lows on heavy volume).
- **Gate:** "being up a lot / extended above its MA is NOT a disqualifier" — it can no longer use
  "extended" as the number that lets it pass on a mover.
- **Step 8:** a momentum entry's protective exit IS the thesis-break — set just under the move's
  structure so a reversal takes you out fast; a whipsaw-out is the cost, not a failure.

## [1.12.1] — 2026-06-24 — IBKR adapter: time-in-force is case-insensitive (uppercase GTC no longer silently becomes DAY)

### Why
itrader asked for a GTC protective stop and the adapter silently recorded it as **DAY** — it
would have expired at the close and left the position unprotected overnight. Cause: the IBKR
adapter did `TIF_MAP.get(tif, "DAY")` against a lowercase-keyed map, so uppercase `"GTC"` missed
and fell back to `DAY`. The agent only got protection by retrying with lowercase `"gtc"`. This
is the IBKR twin of the Alpaca case-sensitivity fix (`alpaca-tif-case-insensitive`) — that fix
was Alpaca-only; the IBKR path never got it.

### Fixed — `aitrader/brokers/ibkr.py` (1.2.0 → 1.2.1)
- New `normalize_tif()`: lowercases/strips the TIF before the map lookup (so `GTC`/`gtc`/`GtC`
  all resolve), and **RAISES** on an unknown TIF instead of silently downgrading to DAY — a
  silent GTC→DAY downgrade is worse than a loud error. Applied at all 5 order-placement sites.

### Known-adjacent (NOT yet fixed — flagged)
- `side` has the same latent case bug: 17 `side == "buy"` comparisons mean an uppercase `"BUY"`
  would resolve to **SELL (wrong direction)**. The agent passes lowercase per the constitution so
  it isn't currently hit, but it should be hardened the same way (normalize side at method entry).

## [1.12.0] — 2026-06-24 — constitution rewritten as a forced-artifact PROCEDURE (the disposition is now steps, not prose)

### Why
Even on the fused 1.10.0 constitution (deployed + restarted, confirmed live), itrader (Opus 4.8)
**still refused to trade anything** — surveyed at the index level, wrote "0 candidates" without
pulling names, defaulted to HOLD, and when asked admitted: *"I'll make it on your word"* (it
manufactures a need for permission it already has). The pattern proved the real lever: **models
execute numbered STEPS and merely agree-with-then-ignore PROSE.** The cycle steps got followed;
the 13 prose principles and the MAKE-MONEY preamble got rationalized around. So the disposition
must BE steps, each producing a written artifact it cannot skip.

### Changed — `prompts/constitution.md` (full rewrite, ~same length, tool-mechanics block preserved byte-for-byte)
- The S-equation preamble, the MAKE-MONEY section, the 13-principle essay, and the closing
  "three that cost most" are **gone as prose** — compressed into a single linear **LOOP (steps 0–10)**
  where each step yields a required artifact:
  - **3 · REGIME + CATALYST SCOPE** — forces a one-line regime read and, per catalyst, *what it
    gates AND what it does not* (kills the "Micron tonight ⇒ touch nothing" over-generalization).
  - **4 · SURVEY** — a table with ≥5 names + numbers per open class; a missing row = *may not sleep*
    ("0 candidates" illegal without the names).
  - **5 · RE-JUSTIFY** — `SYMBOL | thesis ≤10 words | buy again at this size now? YES/NO`; every NO = sell.
  - **6 · RANK** / **7 · GATE** — deploy **ANY settled cash** a ranked candidate beats; **margin is a
    tool to reach for when the edge is real and added risk small**; to HOLD instead you must write the
    **specific number** that disqualifies the candidate — "wait/settle/catalyst/concentration" without a
    number is not a permitted answer (the trade is then a BUY).
- The 13 principles survive as a compact **"lenses you apply inside the steps"** reference; per-asset
  depth stays in the `card-*` notes; the per-broker friction table is kept for the net-of-cost judgment.
- No coded screener/threshold added — the *ranking is still the agent's judgment*; the steps only force
  it to act on its own ranking instead of rationalizing past it (BRIEF §8 boundary intact).

### Migration
Per node: `./install.sh` (rewrites `CLAUDE.md`), then restart `aitrader`. Watch the next cycles:
the journal should now contain the survey table, the YES/NO verdicts, and either trades or
numbered refusals — not a paragraph of "HOLD, quiet tape."

## [1.11.0] — 2026-06-24 — surface buying power + real unsettled cash (Allocation panel + /status + positions CLI)

### Why
The Allocation screen showed cash-vs-invested but not **buying power** (the headline number
on a margin account) or **unsettled cash** (the binding constraint on a cash account: proceeds
still in T+1/T+2 settlement). And `bin/positions` printed an "unsettled" figure that was
**mislabeled** — `equity − cash − long_market_value − short_market_value`, which collapses to
`equity − cash` (= positions market value) because `/status` never sent long/short market value.
So it reported *invested capital* as "unsettled."

### Changed — `/status` account (`aitrader/api.py` 0.4.0 → 0.5.0)
- Added `settled_cash` and `unsettled_cash` (`cash − settled_cash`). IBKR's `get_account`
  returns `SettledCash` so the figure is exact (cash and margin accounts); brokers that don't
  expose it (Alpaca/MYSE) default `settled = cash` → `unsettled = 0`. `buying_power` already present.

### Fixed — `bin/positions` (2.0.2 → 2.0.3)
- "unsettled" now reads the real `account.unsettled_cash` from `/status` instead of the
  `equity − cash − long − short` plug that mislabeled positions value as unsettled.

### Added — Allocation panel (`ui/`)
- A stat readout under the Cash-vs-Invested donut: **Buying power**, **Cash · settled**, and
  **Unsettled · T+2** (shown only when ≥ $1, amber). `AccountInfo` gains `settled_cash?`/
  `unsettled_cash?`; `useAllocationPanels(positions, account)` now takes the whole account.

## [1.10.0] — 2026-06-24 — fuse the trading guidance into one voice + 5 asset cards; journal in local time

### Why
The live agent (Opus) sat in 36% cash through an opening bell and benched itself for
25 min during the highest-opportunity window, then wrote a fluent justification. The
cause was structural, not a weak model: trading judgment lived in TWO channels — the
always-on constitution (12 principles) and 16 separate `lesson-*` ccmemory notes. An
audit found 11 of the 16 lessons were higher-detail DUPLICATES of the principles, and
the two channels carried **9 dispositional seams** (the same behavior pushed opposite
ways — "be awake through the open" vs "let the tape settle"; "margin is ENCOURAGED" vs
"size leveraged smaller, earn the right"; "idle cash is failure" vs a "cash is a
legitimate position" repeated across ~5 lessons). When two channels disagree the model
arbitrates, and trained caution wins the tie. The corpus was also ~2:1 caution-to-action
and polarized by channel, so loading lessons skewed the agent passive. Separately, the
constitution told the agent to journal in Eastern Time, so on a Central-time host its
"08:30 ET" notes read as the future and were venue-locked (wrong once the venue isn't NYSE).

### Changed — `prompts/constitution.md` (now the single disposition voice)
- Resolved the 9 seams into single both-halves directives, action-clause first with the
  caution as a bounding condition — no longer two separable statements to arbitrate.
- Folded the 11 duplicate lessons into ~13 principles; added P13 (time-of-day /
  holding-horizon), which had no prior home.
- Rebalanced toward action: every free-floating "cash is a legitimate position" is now
  bound to its test ("only after you surveyed and nothing out-ranks it").
- CYCLE step 8 mandates presence through the open on a ~5-min leash ("settle" ≠ "sleep");
  step 7 journals in LOCAL time; session-start points at the 5 `card-*` notes.

### Changed — ccmemory seed (`prompts/ccmemory-seed/`)
- Deleted 11 `lesson-*` notes (folded into the constitution).
- Renamed + scrubbed the 5 asset notes → `card-{crypto,forex,futures,options,leveraged-etp}.md`
  (asset-specific mechanics + disposition only; general judgment removed — the constitution owns it).

### Changed — `install.sh` (migration: `git pull` + `./install.sh` now cleans existing stores)
- Added a `RETIRED_NOTES` manifest (the 16 old `lesson-*` basenames) — removed from every store.
- Curated cards now OVERWRITE on install (canon) instead of copy-if-absent; agent-written notes
  (different names) are untouched. Clears the derived index + prints a restart reminder.

### Changed — local-time clock (`aitrader/timeutil.py` 0.2.0, `aitrader/mcp/scheduler_server.py` 0.3.0)
- New `local_display()`; the `now` tool returns `local` (host wall clock) alongside `utc` and
  `et` (NYSE session clock); `market_status` adds `now_local`. (UI already renders browser-local
  via the earlier `JournalFeed.tsx` fix.)

### Fixed — `install.sh --help`
- `--help` printed the WHOLE script's comments (every `# ── section ──` banner and function
  docstring — a wall of noise) because it grepped all `^#` lines. Now it prints only the curated
  leading header block (disclaimer + description + usage + IBKR note) and stops at the first
  non-comment line.

### Migration
Per node: `./install.sh` (removes 16 retired notes, installs 5 cards, rewrites `CLAUDE.md`,
clears the index), then restart the node's `aitrader` service so the constitution reloads and
the ccmemory MCP re-reads.

## [1.9.1] — 2026-06-23 — get_snapshots tolerates a comma-string

### Why
The live agent tried to snapshot futures as `get_snapshots("ES,NQ,GC,CL")` — a
comma-separated string — but the MCP tool was typed `symbols: list`, so the call
failed schema validation before running. The agent then rationalized *not*
looking ("immaterial, no futures trade intended") instead of resending clean, so
an entire asset class went unsurveyed off a tool-shape error. Sibling `get_bars`
already tolerates a string (`if isinstance(symbols, str): symbols = [symbols]`);
`get_snapshots` should too. Same principle as the gemma quote-parser and the
`EUR.USD` dot-normalization: infra must tolerate how models actually call it.

### Fixed — `aitrader/mcp/broker_server.py` (0.5.1 → 0.5.2)
- `get_snapshots` now accepts `symbols` as a list OR a comma-separated string
  (split on commas at the MCP boundary, so all three brokers get a clean list).
  Docstring updated to state both forms work.

## [1.9.0] — 2026-06-23 — Forex/futures are surveyable again (IBKR universe enumeration + data fixes)

### Why
The live IBKR agent (itrader) reported forex and futures as effectively untradeable:
`EUR.USD` quote errored, `ES` snapshot came back all-zeros, and *"no asset list; no feed
to survey"* for both classes. Investigation against the archived `/src/archive/trader`
confirmed the forex/futures **contract, order, and position plumbing is a faithful, complete
port** (slash→concatenated pairs, `FOREX_CASH_MAP` inversion for CAD/JPY,
`forex_convert_for_order`, cash-balance position reconstruction, `resolve_front_month` roll —
all present and identical). The breakage was elsewhere: `get_tradeable_assets` returns `[]`
for forex/futures (also ported faithfully), but in the old trader that emptiness was
backfilled by the **screener/buyer** reading `[screener] forex_universe` from settings — and
aitrader correctly deleted the screener as cognition without replacing the *enumeration*. So
the agent asked "what can I trade?", got nothing, and concluded "no feed." The `EUR.USD`
error and `ES` zeros were two separate, smaller issues (neither a port regression).

### Fixed — `aitrader/brokers/ibkr.py` (1.1.0 → 1.2.0)
- **Forex/futures universe enumeration.** `get_tradeable_assets` now returns the major
  IDEALPRO pairs (new `FOREX_UNIVERSE`, 12 pairs) for `FOREX` and every `FUTURES_SPECS`
  contract for `FUTURES` — the *complete* infra list, never a ranked/filtered shortlist
  (BRIEF §2), the same pattern `SUPPORTED_CRYPTO` already uses. The agent now has a universe
  to survey. Pair directions chosen to match IDEALPRO's standard pair so they qualify and
  round-trip through `normalize_position` (verified for all 12).
- **Delayed-data fallback.** `get_snapshot`/`get_snapshots` call `reqMarketDataType(3)` so an
  account without a real-time subscription (paper, or unsubscribed forex/futures) gets
  delayed quotes instead of an all-zeros snapshot; with a live sub IBKR still serves
  real-time. `get_snapshot` also polls briefly for the first streaming tick instead of a
  single fixed 1s sleep that often read before any data arrived.
- **TWS dot notation.** `make_contract` accepts `EUR.USD` by canonicalizing to `EUR/USD`
  before contract selection.

### Fixed — `aitrader/asset_types.py` (0.10.1 → 0.11.0)
- New `normalize_pair_symbol`: converts `XXX.YYY` → `XXX/YYY` only when **both** sides are
  ISO currency codes, so equity share classes (`BRK.B`, `BF.B`) are untouched. Wired into
  `classify_symbol` so dot-notation forex classifies correctly.

## [1.8.0] — 2026-06-23 — Seed the agent with mined trading wisdom; full anti-passivity rebalance

### Why
The live agent bought BTC into a confirmed downtrend, rationalizing *"idle capital hurts
my score."* The constitution's anti-passivity prods were the loudest instructions and the
agent had no seeded trade-quality judgment to push back. Investigation of the live atrader
store also found a self-authored, **false** "paper account bug" memory (*"stock sells don't
fill on paper"*) — a misread of normal Alpaca gradual-fill (`status: new`) behavior,
contradicted by the agent's own stop-outs that did fill — which had vetoed stocks and
funneled the agent into crypto knife-catches. Fix: give the agent the prior system's
hard-won wisdom as **judgment** (never code/rules), in the channels it actually reads, and
dial back the prods. Full rationale: `docs/trading-knowledge.md`.

### Added — trading judgment core in the constitution (`prompts/constitution.md`)
- A "How I think about a trade" block: **12 boundary-clean judgment principles** (where-you-
  enter > which-name; regime-first; count real bets; verify exits + `status:new` ≠ failed
  fill + don't re-fire a close; size from survivable drawdown; asset-class edge direction;
  oversold-only-if-structure-advances; leverage/ETP decay; stops don't survive gaps;
  price≠risk; flatten-ability + net-of-cost). No thresholds/gates (BRIEF §8; the reverted
  stop-mandate precedent — #6 states there is no stop mandate).
- **Forced retrieval:** step-1 "CHECK MEMORY" now names `memory_list`/`memory_get` and says
  to treat any recorded "bug"/"constraint" as a hypothesis to re-verify (inoculates against
  the contamination class).
- **End-of-file re-assertion** of the 3 hardest non-negotiables (recency, for the
  small/open-weights consumer Qwen3.6-A35B).

### Changed — FULL anti-passivity rebalance
- Softened *"cash is an underperforming allocation by default,"* step-5 *"100% of capital,"*
  removed *"uncertainty is not a reason to skip."* **KEPT** the survey discipline (every open
  class, live universe, news). Trade quality now dominates activity — the agent still hunts
  but is no longer pushed into low-edge trades.
- Added a top-level **"The job: MAKE MONEY"** prime-directive block so the rebalance reads as
  *capture real edge aggressively + cut dead-money losers and redeploy* — NOT timidity. Frames
  idle cash AND a hopeful-thesis loser as the same failure (money that isn't working), to
  balance the loss-skewed judgment principles. Conditioned on **real** edge so it does not
  re-create the forced-deploy knife-catch. (Prompted by the canary clinging to a losing BTC
  position on a re-derived hopeful thesis while defensive-momentum names went uncaptured.)

### Added — ccmemory knowledge base (`prompts/ccmemory-seed/*.md`)
- ~16 `lesson-*` notes (entry-quality, regime-and-momentum, mean-reversion, exits-and-stops,
  sizing-and-leverage, crypto, forex, futures, stocks-etfs-leveraged, options,
  timing-and-open, overnight-and-gaps, catalysts-and-news, execution-and-cost,
  research-dead-ends, discipline-and-process) carrying the specifics + evidence. The
  ≤150-char `description:` is the load-bearing surface for a weak model.
- `install.sh` seeds them into the run-dir `.ccmemory` (idempotent; never clobbers existing
  notes; no live-index delete — relies on ccmemory's reindex-on-read).

### Provenance
- Mined from `/src/archive/trader` + `/src/research` (109 docs → 643 lessons; **195
  fixed-strategy/threshold items dropped**) via read-only multi-agent workflows + an
  adversarial boundary audit.

### Deploy / rollout (operational)
- Before the new constitution + notes take effect on a node, the **contaminated agent memory
  + journal** (theses/notes/positions-of-record) are wiped on both nodes; `equity_snapshots`
  kept; broker remains source of truth (agent re-derives theses on reconcile). Wipe is done
  in place (never `rm` the live `journal.db`), then `make run-dir` + reseed + restart.

## [1.7.5] — 2026-06-22 — License → PolyForm Noncommercial; from-scratch node runbook

### Changed — license is now noncommercial / personal-use only (was MIT)
- `LICENSE` replaced MIT with the **PolyForm Noncommercial License 1.0.0**, and
  `pyproject.toml: license` is now the SPDX id `PolyForm-Noncommercial-1.0.0`.
  Rationale: the project should be usable by individuals for personal,
  noncommercial purposes but **not** built into a commercial product or used for
  commercial advantage. PolyForm Noncommercial is the recognized, properly-drafted
  license for exactly that — its "Commercial purpose" definition (*any purpose
  intended for or directed toward commercial advantage or monetary compensation*)
  is the boundary. MIT permitted unrestricted commercial use, the opposite intent.

### Added — README "Provision a dedicated node (from scratch)" runbook
- Documents the full bare-machine bring-up that was previously tribal knowledge:
  `useradd aitrader` + `loginctl enable-linger`; the required `~/.bashrc` block
  (`PATH`, `XDG_RUNTIME_DIR=/run/user/$(id -u)` so `systemctl --user` works over
  SSH, and the commented `CCLOOP_CLAUDE_BIN` local-model hook) that **must sit
  above the interactive-shell guard**; installing Claude Code + ccenv; `./install`
  (plus the `--broker ibkr` gateway path); and enabling the `--user` services.
- **Local model** subsection: install `extras/local_claude` to
  `/usr/local/bin/local_claude`, uncomment `CCLOOP_CLAUDE_BIN` for interactive
  runs, AND set it via `~/.config/environment.d/ccloop.conf` + `daemon-reload` for
  the non-interactive service (which doesn't read `~/.bashrc`). Notes that a
  separate search MCP (Brave/SearXNG) is required for local models because Claude
  Code's `WebSearch`/`WebFetch` only work against Anthropic's backend.
- Optional **caddy-portd** note for dynamic port registration. SETUP.md gained a
  pointer to this runbook.

## [1.7.4] — 2026-06-22 — Browser tab title uses portd_name when set (UI 1.5.3)

### Changed — tab title prefix is now the instance name, not a fixed "Trader"
- The browser tab read `Trader ±$<1D P&L>` on every instance, so multiple stacks
  on one host were indistinguishable at a glance. The prefix now uses the
  configured `portd_name` (the same per-instance name used for portd routing) when
  it is set in `settings.toml`, falling back to `"Trader"` when unset — i.e.
  `name = portd_name.length > 0 ? portd_name : "Trader"`.
- `App.tsx` reads `portd_name` from the existing `/settings` payload (already
  exposed via `DEFAULTS`, default `""`) alongside the once-on-mount
  `broker_options.account_type` fetch — no new request. The title effect now
  depends on the resolved name as well as the P&L.

## [1.7.3] — 2026-06-21 — 1D chart VTI line works on Alpaca, not just IBKR (UI 1.5.2)

### Fixed — 1D VTI overlay was empty on Alpaca (no bars returned for a today-start)
- The 1.6.1/1.7.1 VTI work was validated on the IBKR node, where `get_bars` pads
  `start` backwards and returns recent sessions even for a `start = today-midnight`
  request. **Alpaca returns bars chronologically FROM `start` and gives ZERO if
  `start` is past the last session** — so on a weekend/holiday the 1D chart fetched
  no VTI bars at all (`benchBars` empty → neither Mode A nor Mode B can draw). The
  the Alpaca node showed no 1D VTI line; the IBKR node did. Concretely: on Sun
  2026-06-21, with Fri 06-19 = Juneteenth, the last VTI session was Thu 06-18, and a
  `start = today` request returned 0 bars.
- `periodStartISO()` (which feeds ONLY the VTI `/bars` fetch, never the equity
  series) now looks back **7 days for 1D** instead of to today's midnight. That
  guarantees the last session is in the payload across weekends + holidays on any
  broker. It does not change Mode A's today-only line (that's drawn from the
  equity-aligned series); the extra lookback only supplies alignment candidates and
  the Mode-B last-session curve. Verified against the Alpaca node: 0 → 558 bars, Mode B draws
  the 06-18 session. UI-only change. See `docs/ui.md`.

## [1.7.2] — 2026-06-21 — install.sh bootstraps Node when the box has none (build the UI on a fresh clone)

### Fixed — a node-less machine could not build the dashboard UI
- `dist/` is git-ignored (never shipped), and the UI build needs node/npm. On a
  box without node — i.e. anyone who just clones the repo — `install.sh` silently
  skipped the dashboard, and `make ui` died sourcing `$HOME/.nvm/nvm.sh`. The only
  workarounds were "install node yourself" or borrowing another user's nvm. **Why
  that's wrong:** node is a hard build dependency the installer should satisfy
  itself, exactly like `gateway/install.sh` already auto-downloads IB Gateway + IBC.
- `install.sh` now has `ensure_node()`: if `npm` isn't on PATH it downloads a
  pinned official Node (`NODE_VERSION`, currently 22.21.1) for the detected
  OS/arch (linux/darwin × x64/arm64) into `${XDG_CACHE_HOME:-~/.cache}/aitrader`,
  prepends its bin to PATH for the build only, and reuses it on later runs. It is
  build-time only — the agent, MCP servers, and API never need node at runtime.
  Falls back to the existing prebuilt-`dist`/skip behavior if there's no network
  or an unsupported platform. Added a `fetch()` helper mirroring the gateway
  installer. So `./install.sh` (or `./install.sh --build-ui`) now builds the UI on
  a clean machine with no node. The `Makefile`'s `make ui` still assumes nvm and is
  unchanged (dev convenience); the node-free path is `./install.sh --build-ui`.

## [1.7.1] — 2026-06-21 — restore the VTI% tooltip row on the 1D chart (UI 1.5.1)

### Fixed — Mode-B 1D chart lost its per-point VTI% in the hover tooltip
- The 1.6.1 VTI fix added "Mode B" (1D on weekend/overnight: plot VTI's own most-
  recent session on its own time axis). That mode set `benchVals = null`, which is
  what the crosshair tooltip + amber dot read — so the 1D popup showed Equity/P&L
  but dropped the `VTI %` row that 1W/2W/1M/… still showed. **Why it regressed:**
  equity-today and VTI's prior session have no shared x-axis, so there was no
  per-equity-point VTI value to index.
- Now Mode B resamples VTI's session onto the equity x-grid by nearest-x
  (`resampleByX` in `Header.tsx`), so a hover at a given screen-x reports the VTI%
  the amber line shows at that same x, and the amber hover dot returns. Mode A
  (overlapping windows) is unchanged. UI-only change.

## [1.7.0] — 2026-06-21 — equity-chart range selector gains 2W and 6M (UI 1.5.0)

### Added — 2W and 6M buttons on the masthead equity chart
- The range selector went from `1D / 1W / 1M / 3M / 1Y` to
  `1D / 1W / 2W / 1M / 3M / 6M / 1Y` (`ui/src/components/Header.tsx`): new entries
  in `ChartPeriod`, `PERIOD_CONFIG` (2W→1H, 6M→1D timeframes), `BARS_TIMEFRAME`
  (2W→1Hour, 6M→1Day), `periodStartISO` (−14d / −6mo), and the button row.
- Backend: `PORTFOLIO_PERIOD_DAYS` gains `"2W": 14` (`aitrader/api.py`); `6M` was
  already present at 180. **Why this is the only backend change:** the equity line
  reads the journal via `portfolio_since()` (period→day-window), and the VTI overlay
  hits `/bars` with an explicit `start` ISO + timeframe. No broker enumerates period
  *names* — IBKR/Alpaca/MYSE `get_bars` are all driven by `(start, timeframe)`, both
  generic — so arbitrary windows over `1Hour`/`1Day` already work on all three. See
  `docs/ui.md`.

### Fixed — VTI dotted line was invisible on the 1D chart on weekends/overnight
- The masthead equity sparkline's VTI overlay (`ui/src/components/Header.tsx`) was
  drawing but invisible on the **1D** range. **Why:** equity comes from 24/7 crypto
  snapshots (so 1D's timestamps are all *today*), while VTI `/bars` only exist during
  equity-market sessions. On a weekend/overnight the two windows don't overlap, so the
  nearest-bar alignment (`alignBars`) snapped *every* equity point onto the single most
  recent VTI bar → a flat 0% benchmark, painted first and then fully occluded by the
  (also-flat) equity line. `benchAvailable` was actually `true`; the data wasn't
  missing, the line was just degenerate and hidden.
- Now the overlay has two modes, picked by `windowsOverlap` (epoch-range intersection
  of equity timestamps vs VTI bars): **Mode A** (overlap, incl. weekday intraday) keeps
  the equity-grid-aligned series + per-point crosshair tooltip; **Mode B** (no overlap)
  plots VTI's own most-recent session (`lastSessionBars`) on its own time axis, rebased
  to that session's first bar, spanning the chart width — a real VTI curve to compare
  against even when VTI didn't trade during the equity window. Footer `VTI %` / `Δ`
  stats render in both modes. See `docs/ui.md`.

### Changed — gateway is no longer a separate repo; `--broker ibkr` sets it up
- The former standalone `aitrader-ibkr-gateway` repo is now the `gateway/` subdir of
  this repo. **Why:** the release model is lockstep — aitrader is only shipped after
  being tested against a specific gateway version, and the gateway must never update
  out from under aitrader. A sibling repo with an independent lifecycle worked against
  that; one tree pins them together by construction. (The earlier "keep it separate"
  rationale leaned on repo-weight and independent lifecycle — both moot here: the
  IB Gateway/IBC binaries are *downloaded at install time*, never shipped in the tree,
  and lockstep is wanted, not avoided.)
- `./install.sh --broker ibkr` now descends into `gateway/install.sh` after installing
  the client (new step "Set up IBKR gateway"). The gateway installer is self-contained
  and idempotent and stops at its own credentials/paper-vs-live gate, so the consent
  step a human must take is preserved. `--no-gateway` opts out (manage the gateway
  yourself). Alpaca/MYSE installs never touch `gateway/`, so they pull none of its
  X/font deps or IB Gateway/IBC binaries — the isolation property is kept.
- Docs/refs updated: `README.md` (intro, requirements, brokers table, new IBKR install
  note, layout), `SETUP.md`, `docs/broker-mcp.md`, and `gateway/README.md` (reframed
  from "separate repo" to bundled subdir; install paths fixed). The gateway's own two
  ccmemory notes were folded into this repo's store.
- **Not changed:** the `Makefile` still has 3 stale comment references to the old repo
  name — left untouched per the standing "don't edit the Makefile unless told" rule;
  flagged for a follow-up.

## [1.5.0] — 2026-06-20 — per-instance portd registration name (no more cross-stack clobber)

### Fixed — two stacks on one host overwrote each other's Caddy route
- The portd registration names were hardcoded (`aitrader` for the UI, `aitrader-api` for the
  API). On a shared host running more than one stack (e.g. an `alpaca` user and an `ibkr` user,
  one broker per `settings.toml`), both registered under the SAME names. portd is keyed by name,
  so whichever service started second made its `allocate()` clobber the first's reverse-proxy
  route — only one dashboard was reachable.

### Added — `portd_name` setting, default-derived per Unix user
- New `settings.toml` key `portd_name`. The UI registers under `<portd_name>` (public path
  `/<portd_name>/`) and the API under `<portd_name>-api` (`/<portd_name>-api/`).
- Default (key empty/absent): derive `"<unix-user>-aitrader"` — collision-proof since the OS
  guarantees one running user per name, so the two-stacks case is fixed with zero config
  (`alpaca-aitrader`, `ibkr-aitrader`). Set it explicitly for a custom path, e.g.
  `portd_name = "bingleboss"` → UI `/bingleboss/`, API `/bingleboss-api/`.
- Both systemd `ExecStopPost` deregister hooks now derive the name from `settings()` too, so a
  stopped service removes exactly the route it registered.
- Wired through `aitrader/config.py` (key + `portd_name` property), `aitrader/api.py`,
  `bin/aitrader-ui` (UI name + `--api-base`), and both systemd units.

## [1.4.1] — 2026-06-20 — split session-start (memory/journal) from the per-wakeup cycle

### Changed — memory + journal reads belong at session start, not every cycle
- 1.4.0 numbered "check memory" / "check journal" as cycle steps 1-2, implying they run every
  wakeup — wasteful (they rarely change mid-session), and the agent correctly skipped them once
  it already had the context. Moved them into an **AT SESSION START** preamble (done once per
  fresh/relayed session to recover state).
- The per-wakeup **CYCLE** is now 8 steps starting at reconcile: 1 reconcile (broker=truth) ·
  2 what's-open · 3 news · 4 cover all open classes · 5 score+pick (S) · 6 act · 7 journal ·
  8 wakeup (15m/30m/1h, ≤1h). Reconcile-from-broker stays every wakeup (fills/orders move while
  sleeping); wakeup is still the last step.

## [1.4.0] — 2026-06-20 — constitution rewritten as ONE 10-step cycle checklist

### Changed — collapsed ~11 scattered MANDATORY blocks into a single ordered list
- The cycle was spread across "steps 1-7" plus Decision/Holding/Exploration/Universe/
  Coverage/Benchmark/Cash/Execution/Pacing/News/Recording blocks — far too much prose for a
  weak local model, which kept skipping crypto/news and over-sleeping (41.5h weekend wait)
  despite having the rules AND a memory telling it not to.
- Replaced with ONE flat, dumb-simple, imperative checklist run top-to-bottom every cycle:
  1 check memory · 2 check journal · 3 reconcile (broker=truth) · 4 what's-open
  (get_available_types) · 5 news (web search) · 6 cover EVERY open class incl. crypto
  (coverage table, live universe not training tickers) · 7 score+pick by S (100%, cash counts)
  · 8 act (idempotent tags, verify) · 9 journal (ET times) · 10 pick wakeup 15m/30m/1h
  (NEVER >1h) and sleep via wait_seconds (never CronCreate). Then start at step 1.
- Folds in every prior rule as short steps, not paragraphs. The S-objective definition +
  cost table and the Tool Call Mechanics section are unchanged.
- Wake cadence is a model RULE (step 10, ≤1h), NOT an infra cap — the scheduler max-wait
  experiment from earlier this session was reverted at the operator's direction: the model
  owns its own wake time; the constitution just constrains it to ≤1h.

## [1.3.6] — 2026-06-20 — hard ≤1h wake cadence; ban external schedulers (CronCreate)

### Changed — concrete news cadence + close the CronCreate footgun
- News Constraint now sets a **hard ceiling: the blocking wait between cycles MUST NOT exceed
  1 hour** — wake at least hourly to scan news regardless of market state. Makes "regular
  intervals" concrete (no more sleeping until Monday over a weekend).
- Pacing Requirement now **forbids `CronCreate` / cron / any external/parallel scheduler**:
  sleep ONLY via the scheduler MCP's in-session `wait_*`. Why — the agent (when prodded about
  weekend cadence) reached for `CronCreate`, which is the wrong model: the runtime is ONE
  long-lived ccloop session, and an external scheduler spawns SEPARATE concurrent runs that
  collide on the broker client-id lease and the journal → double-submitted-order risk.
- FOLLOW-UP (harness, not prompt): add `CronCreate,CronDelete,CronList` (and likely
  `ScheduleWakeup`) to the agent's `--disallowedTools` — same reliability lesson as WebSearch:
  remove the footgun rather than trust a weak model to avoid it. (CronCreate jobs are
  session-scoped/in-memory, so a job the agent already made isn't reachable externally — the
  agent must `CronDelete` it, or it dies on the next session relay.)

## [1.3.5] — 2026-06-20 — constitution: News Constraint (wake regularly, scan for market-moving events)

### Added — the agent never read the news; unscheduled shocks blindside a trader
- New **News Constraint (MANDATORY)** in `prompts/constitution.md`: each cycle, before
  deciding, check current news (macro prints, central banks, earnings/guidance, geopolitics
  — wars/sanctions/supply shocks like a Strait-of-Hormuz scare) for the market, holdings, and
  candidates via web search, and record it; "nothing material" must be a real check, not an
  assumption.
- It **bounds the Pacing Requirement**: wake at regular intervals to scan news — never go dark
  through a full session/weekend, so an overnight/weekend shock is caught before the next open
  instead of after it gaps the book. (The predecessor system got slammed exactly this way.)
- Capability note: assumes a web/news search tool exists. Production (Claude) has native
  WebSearch; the local-model tester needs a search MCP (e.g. searxng) wired — its built-in
  WebSearch is disallowed and can't reach the local server. (Operator is wiring that.)

## [1.3.4] — 2026-06-20 — constitution forces explicit per-asset-class coverage each cycle

### Changed — the agent kept anchoring on equities and silently skipping crypto/other classes
- Even with the Universe Constraint, the agent (esp. the weak local model on the tester)
  read `get_available_types` → saw `crypto: true` → then evaluated equities only, because its
  existing holdings were equities. Prose it skims; it needs forced, visible work + a gate.
- Cycle step 2 rewritten: **survey EVERY tradeable class FIRST**, draw the ≥10 candidates from
  ACROSS classes (not just the one current holdings sit in).
- New **Coverage Constraint (MANDATORY)**: before any allocation, output a per-class coverage
  table (tradeable? candidates pulled? symbols fetched). A tradeable class left at zero =
  INCOMPLETE/INVALID cycle unless a concrete reason is recorded ("I already hold equities" is
  not a reason). Crypto (24/7) MUST appear with real candidates every cycle.
- Pacing Requirement gets a crypto carve-out (co-located where the wait decision is made):
  "markets closed" / wait_until_market_open mean the STOCK session ONLY — holding crypto
  (24/7) or a resting crypto stop means you always have something to watch, so size the wait
  to that, never sleep until the next stock open. (Observed: the agent surveyed crypto, then
  scheduled wait_until_market_open through the weekend while holding BTC/ETH with GTC stops.)
- Also dropped the arbitrary "≥10 candidates" quota (invited padding) — breadth is now
  enforced by the per-class Coverage table, not a magic number.
- NOTE: this is prompt-level enforcement; a weak model may still skip. A harness hook is the
  reliable backstop if needed. Also: the agent can edit its own run-dir `CLAUDE.md` (it did) —
  but `install.sh` overwrites that file from `prompts/constitution.md` on every deploy, so the
  durable constitution is the SOURCE; agent self-edits are ephemeral. Governance TBD.

## [1.3.3] — 2026-06-20 — options surfaced in availability; constitution points the agent at the live universe

### Fixed — `get_available_types` omitted options entirely
- `options` is a full `AssetType` with its own tools (`get_option_chain`/`get_option_greeks`),
  but the "what's tradeable now" map only reported `{stock,crypto,forex,futures}`, so the
  agent's menu never even mentioned options. IBKR's `get_available_types` now includes
  `options` (true during the regular equity session). Alpaca is left as-is — it genuinely
  can't trade options (`get_option_chain` raises `NotImplementedError`), so advertising it
  would just make the agent fail. MCP docstring updated.

### Changed — constitution: Universe Constraint (use the live universe, not training tickers)
- Added a MANDATORY "Universe Constraint" to `prompts/constitution.md`: the broker trades
  stocks/crypto/forex/futures/options (candidates are not limited to equities; call
  `get_available_types` for what's live), and instruments must be discovered from the live
  broker universe (`get_tradeable_assets`) — NOT recalled from training data, which has a
  cutoff (stale/wrong tickers; instruments may post-date training). This is capability +
  data-hygiene guidance, not a directive on WHAT to trade. (The agent had only ever traded
  US equities/ETFs — naming tickers from memory rather than querying the universe.)
- TransactionCosts table gains an `options` row: IBKR `0.015` (spread-dominated — IBKR Pro
  Fixed ≈ $0.65/contract plus the premium bid-ask spread, expressed as a fraction of the
  option premium/notional); Alpaca `—` (adapter doesn't trade options yet; Alpaca itself is
  commission-free + ~$0.0026/contract ORF if added). Baseline — agent refines from live quotes.

## [1.3.2] — 2026-06-20 — gateway readiness gate fails fast when the gateway is down

### Fixed — `ibgateway-ready` spun the full 300s (5-min startup hang) on a down gateway
- **Why.** `aitrader-gateway-wait` retried every failure for the full `TIMEOUT` (300s),
  so a gateway that simply isn't running (TCP **connection refused** on the API port)
  was treated like one that's up-but-still-logging-in. Result: any start with the
  gateway down blocked ~5 min (everything is `After=ibgateway-ready`). Seen after a
  blanket `systemctl --user stop` of all units — which also stops the gateway (it's a
  `--user` unit), so nothing was left listening on 4002.
- Now distinguishes the two states: the probe tracks `ever_connected`. If the port has
  **never** accepted a connection within `CONNECT_GRACE` (60s — covers the gateway's
  ~13s process spawn), it fails fast instead of grinding to 300s. A gateway that's up
  but still logging in sets `ever_connected`, so a legitimate slow boot is **never**
  cut off — it still waits up to `TIMEOUT` for the login.

### Known gap (not changed here — needs a decision)
- `ibgateway-ready.service` only `After=ibgateway.service`, with NO `Wants=`/`Requires=`,
  so the gate **waits for** the gateway but never **starts** it. It relies on the gateway
  being `enabled` (started at boot). Manually starting just the aitrader stack does not
  bring the gateway up. Making it self-healing (`Wants=ibgateway.service`) is pending.

## [1.3.1] — 2026-06-20 — install.sh rebuilds the UI when source is newer than dist

### Fixed — `./install.sh` deployed a stale `ui/dist` after `ui/src` edits
- **Why.** The UI step only rebuilt on `--build-ui` or when `ui/dist` was missing;
  otherwise it copied the existing `ui/dist` as-is. So editing `ui/src` and running
  a plain `./install.sh` silently shipped the *old* bundle unless you remembered
  `--build-ui` / `make ui`.
- Now it also rebuilds when any build input is **newer than `ui/dist/index.html`** —
  a scoped `find` over `ui/src ui/public ui/index.html ui/vite.config.ts
  ui/package.json ui/tsconfig*.json` (the small `ui/` subtree only, `-quit` at first
  hit; NOT a scan of `/src`). No node/npm + stale dist now deploys the existing dist
  with a warning instead of skipping the UI entirely.

## [1.3.0] — 2026-06-20 — dashboard ports register with portd when it's running

### Added — dynamic port allocation via the local Caddy `portd` plugin
- On start, `aitrader-api` and `aitrader-ui` ask portd (`POST :2019/portd/allocate`,
  keyed by name) for their listen port; portd reverse-proxies `/<name>/` to them.
  Names: **`aitrader-api`** and **`aitrader`**. If portd isn't running, both fall
  back to the configured defaults (2499/2500) — so a box without portd is unchanged.
- **Fast + non-blocking by design:** one helper (`aitrader/portd.py`) with a hard
  ~1s timeout, and it never raises. portd absent → the TCP connect is refused
  instantly, so startup never stalls (no multi-minute hang). `allocate()` doubles as
  the probe: `allocate(name) or default`.
- `aitrader/api.py:main()` binds the allocated port; `bin/aitrader-ui` serves the
  allocated UI port and points the SPA at the API via the idempotent, name-keyed
  `allocate("aitrader-api")` (so it gets the SAME port the API bound).
- Deregister on stop is wired as `ExecStopPost` on both systemd units (best-effort,
  non-fatal, own ~1s timeout) so a stopped service doesn't leave a stale portd route.
- **SPA works through Caddy path-routing too** (not just on the raw port): the UI bundle
  now builds with a relative asset base (`vite base: './'`, safe because the dashboard
  has no client-side router), and under portd `trader_ui` injects `window.__API_BASE__ =
  "/aitrader-api"` so the SPA calls the API via Caddy's same-origin path instead of
  host:port (the allocated port is localhost-only). `index.html` loads `config.js`
  relatively; `api.ts` honors `__API_BASE__` over host:port. Non-portd mode is unchanged
  (relative assets also resolve at the origin root; `--api-port` injection as before).
- Mirrors the `/src/dispatcher` integration (detect → allocate → fall back).

## [1.2.0] — 2026-06-20 — default dashboard ports → 2499/2500; ui_port is its own setting

### Changed — default port block 7500/7501 → 2499/2500
- **Why.** 7500 is a round number in the contended 7000–9000 band that other dev
  tooling reaches for, and "round + default" maximizes collision odds. 2499/2500 is
  low, memorable, and quiet. The UI gets the round, memorable `2500` (the port a
  human types in a browser); the API takes `2499`. Both are well clear of privileged
  (<1024) and ephemeral (49152+) ranges, and — checked — neither is on the
  Chrome/Firefox `ERR_UNSAFE_PORT` block list (unlike nearby 2049/NFS), so the UI loads.
- `config.py`: `api_port` default `7500 → 2499`. **`ui_port` is now its own DEFAULTS
  key (`2500`) with a real `Settings.ui_port` property** — it is NO LONGER derived as
  `api_port + 1`. The hidden `+1` coupling was fragile (a stray service on `api_port+1`
  silently broke the UI) and surprised consumers. `bin/aitrader-ui` now reads
  `s.ui_port` instead of `s.data.get("ui_port") or api_port+1`.
- `ui/src/api.ts` dev fallback `7500 → 2499`; `install.sh` defaults `API_PORT=2499`,
  `UI_PORT=2500` (and the `ui_port` line is now only written when non-empty — a blank
  default no longer emits broken `ui_port = ` TOML). README, settings.toml.example,
  systemd unit comments, api.py docstrings, docs/ui.md updated to match.
- **Migration:** existing installs are unaffected — they have explicit ports in
  `settings.toml` (or keep whatever they set). Only a fresh install with no ports
  specified picks up 2499/2500. Two stacks on one host must still set distinct pairs.

## [1.1.2] — 2026-06-20 — install.sh purges orphaned "~"-prefixed pip leftovers

### Fixed — bogus "Ignoring invalid distribution ~eventkit" + false "aeventkit … not installed"
- **Why.** `PIP_FLAGS` uses `--force-reinstall`, which uninstalls-then-reinstalls every dep on
  each run. pip renames a dist-info to `~name` as a pre-delete backup; when a delete is
  interrupted — or a rename churns it, as happened with the `eventkit` → `aeventkit` fork that
  ib-async 2.x depends on — the backup is stranded. pip then spams
  `Ignoring invalid distribution ~eventkit` on every invocation *and*, worse, reports a false
  `ib-async 2.1.0 requires aeventkit, which is not installed` conflict even though
  `aeventkit-2.1.0.dist-info` is present and `import eventkit` / `import ib_async` both work.
  (`importlib.metadata` saw aeventkit 2.1.0 the whole time; only pip's scan was confused.)
- The install step now removes any `~`-prefixed entry from the user site-packages before the
  pip install. Removing those backups is always safe — they are stale copies of an already-valid
  dist-info. Confirmed on the tester: deleting the stranded `~eventkit-2.1.0.dist-info` made
  `pip check` drop both lines immediately.
- **Not addressed (cosmetic, upstream):** `ib-async 2.1.0 has requirement tzdata<2026.0,>=2025.2,
  but you have tzdata 2026.2`. That is ib-async's over-tight upper pin on the IANA tz database;
  ib_async imports and runs fine against 2026.2. aitrader's `tzdata` dep is intentionally left
  unpinned (a trader wants the freshest tz rules) rather than held back to satisfy a transitive
  cap. Pin `tzdata>=2025.2,<2026.0` in pyproject only if a spotless `pip check` is required.

## [1.1.1] — 2026-06-20 — backfill composes with the recorder instead of being suppressed by it

### Fixed — the snapshot recorder racing ahead of the first reconcile skipped the backfill
- **Why.** 1.1.0 used "journal already has equity rows → adopt, no backfill" as the
  fresh-vs-existing discriminator. But the recorder fires every 15 min, so on a real install
  it writes a few rows *before* the agent's first reconcile — and adopt then suppressed the
  broker backfill, leaving the dashboard with only those few recent points instead of the full
  history. (Seen on the tester: adopted 12 recorder rows → a 3-hour curve, zero broker history.)
- Dropped the adopt branch. On first run (no semaphore) it now **always backfills, skipping any
  `ts` already in the table**. Broker dailies and the recorder's 15-min points have
  non-overlapping timestamps, so they compose without duplicates — deep history *plus* recent
  detail. The semaphore still guarantees once. Strictly better in both fresh and weeks-old-upgrade
  cases (the latter now *gains* the older history instead of freezing at whatever the recorder
  caught). `journal_db.equity_count` → `equity_ts_set`.
- Verified on the tester against live Alpaca: 252 daily rows backfilled alongside 13 recorder rows
  (skipped 0), curve now spans a full year.

## [1.1.0] — 2026-06-19 — backfill the equity curve from the broker on first sync

### Added — fresh installs no longer start with an empty equity curve
- On the agent's first **successful** broker data read (account/positions actually
  returned — not a mere connect), the broker MCP seeds the journal's `equity_snapshots`
  from the broker's own `get_portfolio_history` (longest daily window). So
  `/portfolio_history` and `day_pl` show real history immediately instead of waiting for
  the recorder to accumulate points. (`mcp/broker_server.py:maybe_backfill_equity`.)
  - **Why.** Those two dashboard reads come from journal snapshots, not the broker — so a
    fresh install against an existing account showed a flat/empty curve until ~a day of
    recorder ticks. The broker already has the history; we just import it once.
  - **Idempotent** via a state-dir semaphore (`.equity_backfilled`), written only after a
    successful pass — a no-history account doesn't re-attempt every call.
  - **Upgrade-safe:** an existing journal that predates this feature (history, no
    semaphore) is *adopted* — semaphore stamped, no backfill — so it never re-imports over
    real data. The empty-check is the one-time fresh-vs-existing discriminator; the
    semaphore is the steady-state guard.
  - **Never raises, never fires on a dead broker:** gated on a confirmed-good data read;
    any failure leaves the semaphore unset to retry next call. `journal_db` stays pure
    storage (adds only `equity_count`); `timeutil` gains `epoch_to_iso` (same `+00:00`
    form `equity_read` sorts on — the 0.15.3 ordering fix).
- Trade history already worked on a fresh install (`/trades` reads fills live from the
  broker); per-position rationale is agent intent and can't be reconstructed. So the
  equity curve was the only real gap.

## [1.0.2] — 2026-06-19 — broker_status no longer mislabels a non-IBKR broker as IBKR

### Fixed — `broker_status` reported `data_feed: "ibkr"` and `paper: false` for an Alpaca paper account
- **Why.** Both fields were IBKR-era hardcodes. `data_feed` was `b.data_feed_name() or
  "ibkr"`, and `data_feed_name()` returned `None` when no *separate* data broker was
  configured — so a pure-Alpaca setup (execution broker serves its own data) fell back
  to the literal `"ibkr"`. `paper` was inferred from an IBKR-only `DU/DF` account-id
  prefix, so an Alpaca paper account (`PA…`) read as `paper: false`. Together they sent
  the agent down a rabbit hole ("the broker is IBKR? but paper:false with positions?").
- `BrokerRouter.data_feed_name()` now returns the **execution broker's** name when there
  is no separate data feed (so it reports the truth: `alpaca`/`myse`/`ibkr`).
- `broker_status` now returns an explicit **`broker`** field (the execution broker name),
  `data_feed` without the `"ibkr"` fallback, and **`paper = not allow_live`** (the live
  fuse is the broker-agnostic source of truth, not an account-id prefix).
- This also lets the agent apply the correct per-broker transaction-cost column — the
  constitution's cost table keys off "the active broker from broker/account status."

### Added — installer seeds a starter agent memory (an empty store looped weak models)
- `install.sh` writes one real `agent-orientation` memory into `run/.ccmemory/` when the
  store is empty, so the agent's first `memory_list()` isn't `[]`.
  - **Why.** An empty result gave a fresh agent nothing to anchor on and made weaker
    models re-query in a loop (once per type filter) instead of accepting "no memories."
    A single real entry short-circuits that.
  - The seed is true, useful orientation (journal-vs-ccmemory split, the wake cycle,
    paper-only) — **not** mock data. Only an EMPTY store is seeded (never clobbers the
    agent's own memories); the derived index is cleared so ccmemory rebuilds it on boot.

## [1.0.1] — 2026-06-19 — installer robustness (it aborted mid-run, leaving no run dir)

### Fixed — `install.sh` aborted at the CLI-scripts step, so the run dir/UI/MCP/units never got created
- **Why.** `install -m 755 bin/*` matched a stray `bin/__pycache__` **directory**;
  `install` rejects directories and returns non-zero, and under `set -e` that killed
  the whole script. The package + CLIs (earlier) were installed, but the run dir,
  UI deploy, MCP registration, and systemd units (all later) were silently skipped —
  so `aitrader` ran but reported "run dir not found."
- `install.sh` now installs CLI scripts **file-by-file** (skips dirs/non-files), and
  the **dashboard UI step is non-fatal** (missing node/`ui/dist` → warn + skip, never
  abort the agent install). Added an `ERR` trap that names the failing line and tells
  you to re-run (the installer is idempotent — keeps settings/secrets).
- Removed the stray `bin/__pycache__` artifact.

### Changed — `aitrader` launcher message
- The "run dir not found" error no longer says `make install`/`make run-dir` (dev
  tooling); it points at `./install.sh`.

### Removed — stopped installing the orphaned `skills/`
- The installer no longer copies `skills/*.md` to `~/.local/share/aitrader/skills/`,
  and the `skills_dir` plumbing is gone from `config.py`/`paths.py`/`settings.toml.example`.
  - **Why.** Nothing read them: the constitution didn't reference the skills dir, no
    code loaded it, and the agent's run dir didn't include it — so they were dead
    files. The `skills/*.md` content is kept in the repo for if/when the skills
    concept is actually wired to the agent (e.g. as run-dir Claude Code skills).

## [1.0.0] — 2026-06-18 — packaged as a shippable product; IBKR gateway split out

Major: aitrader goes from a developer checkout to a product someone can clone and
install. No change to agent cognition or the constitution's trading behavior — this
is packaging, the IBKR client/server split, and product hygiene.

### Added — a real installer
- **`install.sh` / `uninstall.sh`** front door (with an `install` symlink). Self
  contained (no `make` needed): preflight (python≥3.12, pip, tmux), a config
  **wizard** (broker / ports / credentials) with a `--non-interactive`/`--answers`
  mode, builds + `pip install --user`s the wheel with broker-appropriate extras
  (IBKR extra only when `broker=ibkr`), deploys the UI, seeds the run dir +
  constitution, registers the MCP servers at user scope, installs the systemd user
  units, and prints next-steps. Uninstall reverses it and keeps data unless `--purge`.
  - **Why.** `make install` assumed the source tree + dev toolchain, always pulled
    the IBKR extra even for Alpaca users, and never deployed the UI. A downloaded
    user couldn't just "type install."
- **README.md** (product quickstart) + **LICENSE** (MIT).

### Changed — default port block 7500/7501
- `config.py` `api_port` default `7099 → 7500`; UI fallback `ui/src/api.ts`
  `7000 → 7500`; `ui_port` derives `api_port+1` (7501). One clean, documented block
  instead of three inconsistent defaults (7099 / 7000 / baked 7099).

### Changed — equity snapshot: cron → systemd timer
- New `systemd/aitrader-snapshot.{service,timer}` (`OnCalendar=*:0/15`,
  `Persistent=true`) replace the `*/15` crontab entry; output now to the journal.
  - **Why.** Keeps the whole stack under `systemctl --user` for the product (no
    crontab dependency); `Persistent=true` catches up one missed tick after downtime.
  - Journal note label `cron recorder → snapshot recorder`.

### Changed — IBKR gateway server extracted to its own repo
- The IBKR **gateway server** (IB Gateway + IBC + Xvfb) moves to
  **`aitrader-ibkr-gateway`** (`systemd/ibgateway.service`, `ibc/config.ini.example`,
  `install.sh`, README with the paper/live + consent decisions, setup docs). aitrader
  ships only the IBKR **client** (`brokers/ibkr*.py`, the `[ibkr]` extra,
  `aitrader-gateway-wait`, the `ibgateway-ready.service` readiness gate).
  - **Why.** Standing up the gateway requires user decisions aitrader can't make
    (paper vs live, credentials, real-money consent). Splitting it means aitrader
    installs clean against Alpaca/MYSE with zero IBKR footprint, and the IBKR client
    just dials `ibkr_host:ibkr_port` — agnostic about what runs the gateway.

### Changed — UI de-drift
- The dashboard UI's canonical source is `ui/` (was building from a sibling repo
  `/src/trader-ui` on NFS); serve dir renamed `~/.local/share/trader/ui →
  ~/.local/share/aitrader/ui` (and in `ui/bin/trader_ui`).

### Changed — Makefile realigned with install.sh (dev path)
- `make` no longer installs the moved `ibgateway.service`; builds the UI from `ui/`
  into `~/.local/share/aitrader/ui` (was `/src/trader-ui` → `~/.local/share/trader/ui`);
  installs the snapshot `.service`/`.timer` instead of a crontab (`install-cron`
  removed); and adds the `[ibkr]` pip extra only when `broker=ibkr`. `install.sh`
  remains the shipping path; `make` is the dev path.

## [0.15.3] — 2026-06-18 — equity snapshots read in time order (fix day_pl baseline)

### Fixed — backfilled history was ignored by day_pl and scrambled the chart
- **Why.** `journal_db.equity_read` ordered by `id DESC` (insertion order), and
  `day_pl` + `/portfolio_history` both assume the rows come back newest-first *by
  time*. That holds only while snapshots are written in chronological order. After
  importing another account's equity history (the trader→aitrader migration), the
  backfilled rows got higher ids than today's already-written cron rows, so
  `day_pl`'s "earliest today" (`rows[-1]`) picked the first cron row (mid-day)
  instead of the imported **00:xx daily**, and `/portfolio_history` returned the
  series in insertion order (wrong `base_value`, scrambled curve).
- `equity_read` now orders by `ts DESC, id DESC`. ts is a uniform UTC ISO8601
  string (`+00:00`), so lexical order == chronological; id is the tiebreak. Fixes
  all three readers (day_pl, /portfolio_history, journal MCP `equity_snapshot_read`).
- Verified: `day_pl` now baselines off the 01:02 ET imported daily (64,489.15) →
  +356.85, matching Alpaca's authoritative `equity − last_equity` (+323.80, modulo
  seconds of drift). Before: +59/+76 off the wrong mid-day baseline.

## [0.15.2] — 2026-06-18 — `/status` survives a degraded Alpaca endpoint

### Fixed — one slow broker sub-call no longer hangs the whole dashboard
- **Why.** Alpaca's `/v2/orders` paper endpoint went unresponsive (confirmed:
  direct fresh-connection `GET /v2/orders` timed out at 20s while `/v2/account`
  and `/v2/positions` returned in 0.2s). `compute_status()` called
  `list_all_open_orders()` unguarded, so that one hung call took down the entire
  `/status` — and because `/status` holds `_status_lock`, every poller (UI + cron
  + manual curl) queued behind it and the dashboard looked permanently hung, even
  right after a restart.
- `compute_status()` now treats the open-orders fetch as **non-fatal**: on failure
  it logs a warning and serves account + positions + equity + day_pl with an empty
  orders list (positions just miss protective-order enrichment that cycle). Orders
  repopulate automatically when the upstream endpoint recovers.
- **alpaca HTTP hardening** (`brokers/alpaca.py`): `enforce_http_timeout` now also
  mounts a urllib3 Retry adapter. `connect=3` transparently reopens a fresh socket
  when a pooled keep-alive connection was dropped after idle (a separate hang mode
  on long-lived processes); `read=0` so a genuinely-unresponsive endpoint fails
  once instead of multiplying the wait. Retries are **GET/HEAD/OPTIONS only**, so a
  slow order POST/cancel is never silently re-sent. Timeout is now a (connect=5s,
  read=12s) tuple, down from a single 30s.
- Net: during an Alpaca orders outage the first uncached `/status` costs ~12s
  (one timeout) then serves from the 3s cache; account/positions/equity/P&L stay
  live throughout. 0.15.1 was an intermediate step (retry + 15s); 0.15.2 adds the
  non-fatal degrade + read=0.

## [0.15.0] — 2026-06-18 — dashboard API honors `settings.broker` (multi-broker)

### Changed — constitution: cycles must sleep via the scheduler (stop the tight loop)
- **Why.** `prompts/constitution.md` said "operates in continuous cycles" but never
  told the agent to sleep between them. On finishing a cycle the agent stopped,
  ccloop's never-stop hook re-prompted it, and it immediately ran another cycle —
  a back-to-back loop re-deciding the same state with no new information, burning
  quota. The user had to repeatedly tell the model to use the scheduler.
- Added a **Pacing Requirement (MANDATORY)**: every cycle must END in a scheduler
  blocking wait (`wait_seconds` / `wait_until` / `wait_until_market_open` /
  `wait_until_session_close`) sized to how soon re-evaluation is warranted; the
  next cycle begins only when the wait returns. "Nothing actionable" is the reason
  to wait, not to loop. Respects the ~5s cadence floor. Closing line updated to
  state cycles are paced by the agent's own waits, never back-to-back.
- Deploy: `make run-dir` (or `make install`) rewrites the run-dir `CLAUDE.md` from
  this source; each node needs that + an agent restart to pick it up.

### Fixed — API was hardwired to IBKR; broke every non-IBKR node
- **Why.** `api.py`'s `broker()` constructed `IBKRBroker(client_id=80)`
  unconditionally, ignoring `settings.broker`. On the Alpaca node
  (`broker = "alpaca"`) the dashboard threw `ibkr_port not found in secrets.toml`
  and reported `connected:false` — "nothing there." The MCP `broker_server`
  already selected the backend correctly; only the API never got the same
  treatment.
- `broker()` now builds the execution backend per `settings.broker ∈
  {ibkr, alpaca, myse}` and wraps it in a `BrokerRouter` with the optional
  `data_broker` (inlined `build_data_broker`, mirroring `broker_server`), so the
  dashboard shows the SAME prices the agent sees. IBKR keeps its API-specific
  fixed `client_id=80` + small pools; a data-broker failure degrades to the
  execution broker for data rather than 500-ing the dashboard.
- **`Broker.list_all_open_orders` is now portable.** `compute_status()` calls it
  to show the agent's working orders; it existed only on `IBKRBroker`
  (`reqAllOpenOrders`, needed there because each IBKR clientId sees only its own
  orders). Added a concrete default on the `Broker` ABC =
  `get_orders(status="open")`, correct for shared-account brokers (Alpaca, MYSE);
  IBKR keeps its cross-client override. This unbroke `/status`.
- **Version drift fixed.** `aitrader/__init__.__version__` had been left at
  `0.10.1` while `pyproject` advanced to `0.14.0`; `/health` reports the package
  version, so the dashboard mislabeled itself. Synced both to `0.15.0`
  (`api.py` module → `0.4.0`).
- Verified live against Alpaca paper `PA000000000000`: `/health` connected,
  `/status` returns account+positions (LLY) with live prices, `/trades` 777 fills.
  `get_classification` (IBKR-only) degrades to null sector/industry via the
  existing try/except — no crash.

### Added — `make install` installs the equity-snapshot crontab entry
- **Why.** `bin/aitrader-snapshot` was already installed to `~/.local/bin`, but its
  crontab entry was a manual host step that got forgotten on new nodes — so
  `/portfolio_history` stayed empty (the Alpaca node equity chart was flat). The
  recorder reads `/status` over HTTP, so once the API was fixed it works on any
  backend; only the cron was missing.
- New `install-cron` Make target (folded into `install`, also standalone):
  idempotently appends `*/15 … aitrader-snapshot >> …/logs/snapshot.log` for the
  running user (paths from `$(LOCAL_BIN)`/`$(STATE_DIR)` → correct per-user) only
  if no `aitrader-snapshot` line exists, and `mkdir -p`s the logs dir.

## [0.14.0] — 2026-06-18 — `/review` serves the agent's recorded rationale

### Added — UI "why was this bought" now backed by the journal
- **Why.** The trader-ui's click-a-symbol review panel hit `GET /review`, which
  aitrader stubbed to a flat `404` — a leftover from gutting `/src/trader`'s
  reviewer (the cognition we reject). The "why" data already existed in the
  journal; nothing surfaced it. No new journal tool was needed.
- `api.py` `/review?symbol=` now assembles a read-only rationale from the
  existing durable stores: the **position-of-record** (`entry_rationale`,
  `thesis`, `planned_exit`, status/opened) plus that symbol's **journal
  entries** (chronological log). Returns the UI's `ReviewData` (`content` as a
  preformatted log, `format: "text"`); still `404` when the agent recorded
  nothing. Matches crypto under either slash/no-slash keying.
- Pure infra: surfaces only what the agent itself wrote — no scoring, no
  reviewer. Populating it is the agent's job (see prompt note below).

## [0.13.1] — 2026-06-18 — fix: Alpaca TIF case-insensitive

### Fixed — uppercase crypto TIF no longer silently breaks
- **Why.** `tif_enum()` keyed only on lowercase strings and `.get(tif,
  TimeInForce.DAY)` fell back to DAY on any miss. An uppercase `"GTC"` (or any
  unrecognized value) therefore became `DAY`, which Alpaca rejects for crypto →
  cryptic broker-side "invalid crypto time_in_force" error with no local clue.
  This is a faithful port of `/src/trader`'s identical latent bug — it was never
  exercised there with an uppercase crypto TIF.
- `brokers/alpaca.py` `tif_enum()` now lowercases/strips input (so `"GTC"` ==
  `"gtc"`), keeps DAY only for empty/None, and raises a clear `ValueError` naming
  the bad value + valid set instead of silently masking a typo as DAY.

### Fixed — `side_enum` wrong-direction footgun (same root cause)
- **Why.** `side_enum` was `OrderSide.BUY if side == "buy" else OrderSide.SELL`,
  so any non-exact match (`"BUY"`, `"Buy"`) fell to the `else` and silently
  placed a **SELL** — a wrong-direction trade, far worse than a bad TIF.
- Now case-insensitive (`str(side).strip().lower()`), matches buy/sell
  explicitly, and raises `ValueError` on anything else instead of defaulting to
  SELL. Same latent bug exists in `/src/trader`'s `side_enum`.

## [0.13.0] — 2026-06-17 — selectable execution backend (ibkr | alpaca | myse)

### Added — /src/trader's broker-factory model: pick the EXECUTION backend
- **Why.** A pure-Alpaca deployment couldn't run: `broker()` hardcoded IBKR
  execution and `AlpacaBroker` was data-only (every order/account method raised).
  This ports `/src/trader`'s broker selector so execution can be IBKR, Alpaca, or
  MYSE — independent of the optional data feed.
- `settings.broker` ∈ {ibkr (default), alpaca, myse} selects execution;
  `broker_server.build_execution_broker()` constructs it (IBKR keeps the clientId
  flock lease; alpaca/myse just connect). `broker()` returns the same
  `BrokerRouter` on top, so the data_broker split is unchanged. With NO data
  broker, the execution broker serves data too (the pure-Alpaca case).
- `brokers/alpaca.py` — replaced the data-only `_refuse()` stubs with full
  execution ported from `/src/trader` (account/positions/portfolio_history; place
  market/limit/stop/stop-limit/bracket; modify/cancel/global_cancel/order
  queries; close_position; wait_for_fill; fills). Adapted for aitrader: accepts
  `client_tag` → Alpaca `client_order_id`, surfaced back as `order_ref` for
  idempotent reconcile; signatures match the MCP tool calls.
- `brokers/myse.py` — NEW: MYSE REST execution backend (stocks only, 24/7 sim
  exchange at localhost:7777). `load_myse_credentials` + `requests` dep added.
- Paper-only fuse per backend: IBKR refuses non-DU/DF; Alpaca connects with
  `paper=(not allow_live)`.
- **Divergence from /src/trader (both backends):** no long-only enforcement
  (`check_no_short` dropped) — the agent owns sizing/direction (CLAUDE.md §2),
  matching the IBKR backend. Options + Alpaca/MYSE bracket raise a clear
  `NotImplementedError` instead of `AttributeError`.
- **Not ported:** the `sim` backtester (1833 lines, parquet-driven, off the live
  path) — the 4th `/src/trader` backend, left out as the non-live one.

### Verified — live Alpaca paper execution, no mocks (2026-06-17)
Real paper account `PA000000000000`: `get_account`/`get_positions`; placed an AAPL
buy-limit @ $10 with a `client_tag` → returned `order_ref=client_tag`
(idempotency), found in `get_open_orders_for_symbol`, then `cancel_order` →
`canceled`. aitrader itself stays `broker=ibkr` (live agent untouched).

## [0.12.0] — 2026-06-17 — remove the HALT-file kill switch

### Removed — the soft kill-switch fuse (operator request)
- **Why.** The operator runs the trader interactively (ccloop in tmux) and kills
  it by exiting the session (escape → exit) or `systemctl stop aitrader`; never
  via `claude -p`. The HALT-file sentinel was a second, redundant kill path that
  added surface for no benefit. The HARD kill (`systemctl stop` / exit) is
  unchanged.
- Removed `kill_switch_active/reason/engage/clear` from `fuses.py` (paper-only
  enforcement remains — it's now the ONLY fuse), `KILL_SWITCH` from `paths.py`,
  the `kill_switch` setting + property from `config.py`, the kill-switch check in
  `scheduler_server._sleep_until` (the chunked-wait loop stays — it's the hook
  point for the future broker-event early wake), and the three `/kill_switch`
  endpoints from the dashboard API.
- Docs synced: `CLAUDE.md` §3 fuses row, `docs/api.md`, `docs/scheduler-mcp.md`,
  `state.md`. Kept every "kill = `systemctl stop` / exit the session" reference —
  those remain true.
- **Heads-up:** trader-ui's kill-switch button now 404s (backend endpoints gone);
  remove it from the UI separately if desired.

## [0.11.0] — 2026-06-17 — market-DATA feed (Alpaca) in front of IBKR execution

### Added — the §A.3 data/execution split (restores /src/trader's data_broker)
- **Why.** IBKR's *paper* market data returns nothing pre-open, so the agent kept
  hitting "DATA FEED DEAD PRE-MARKET" — empty bars/snapshots with no informed
  open decision. `/src/trader` solved this with `broker=ibkr` + `data_broker=alpaca`
  (stock/crypto data from Alpaca's pre/after-hours tape, execution on IBKR). That
  split was always part of aitrader's design (the `Broker` ABC names both drivers)
  but had not been ported. This ports it.
- `aitrader/brokers/alpaca.py` — `AlpacaBroker`, **data-only** adapter (alpaca-py).
  Ports the data-method bodies from `/src/trader` (bars/snapshots/tradeable list +
  pure time facts), normalized to the SAME dict shapes `IBKRBroker` returns so
  routing is invisible to the agent. **Every execution/account method raises** —
  Alpaca's paper account is a different account; aitrader executes only on IBKR.
- `aitrader/brokers/router.py` — `BrokerRouter`: holds execution + optional data
  broker, proxies each call. `DATA_METHODS` (get_bars/get_snapshot/get_snapshots/
  get_tradeable_assets) with an explicit stock/crypto `asset_type` → Alpaca;
  account/orders/fills + any no-/non-stock-crypto-`asset_type` call → IBKR.
- `broker()` (broker MCP) now returns the router; a dead data feed degrades to
  IBKR-for-data (logged), never stopping execution. `broker_status` reports
  `data_feed`. Data-tool docstrings note the source split.
- Config: `settings.data_broker` (default unset → IBKR data) + `data_broker_types`
  (default `["stock","crypto"]`); `load_alpaca_credentials()`; `alpaca-py>=0.30.0`
  base dep. secrets.toml/settings.toml wired; settings.toml.example documented.

### Divergences from a literal /src/trader mirror (both safety-driven)
- **No-`asset_type` data calls go to IBKR, not the data broker.** IBKR prices every
  asset class; Alpaca only stock/crypto — so an omitted `asset_type` must not be
  silently mis-served by Alpaca. The data feed is reached only on an *explicit*
  stock/crypto `asset_type`.
- **`get_fill_activities` stays on IBKR** (it's NOT in `DATA_METHODS`). Fills are
  account-of-record data and aitrader's account lives on IBKR; routing them to
  Alpaca's separate paper account would corrupt reconcile.

### Verified — live Alpaca, no mocks (2026-06-17 08:42 ET, pre-market)
`get_snapshot('AAPL', stock)` → live `latestTrade.p=299.26` (IBKR returns empty
pre-open); AAPL daily SIP bars, BTC/USD 1h bars, 73-coin crypto universe all
populate; router resolution + Alpaca execution refusals pass; full MCP build path
(`build_data_broker()` → router → routed call) green. See `docs/broker-data-feed.md`.

## [0.10.1] — 2026-06-17 — harden the client-id lease (agent pins 40; no leak)

### Fixed — two robustness holes in the 0.10.0 lease
- **Lease leak on connect failure.** `broker()` leased a base then connected; if
  the connect raised, the flock fd stayed held (in `_held_fds`) but unused, and a
  retry leased a *different* base — so failed connects accumulated dead leases
  and pushed everyone to higher ids. Now `acquire_client_id()` returns `(base,
  fd)` and `broker()` calls `release(fd)` on connect failure, `hold(fd)` only on
  success. (Verified: acquire→release→reacquire reclaims the same base.)
- **Agent could lose its stable id.** With everyone leasing the same pool, a race
  (or the leak above) let an interactive session grab 40, forcing the agent onto
  110 — which breaks its ability to cancel/modify its own resting orders (IBKR
  ties those rights to the placing clientId). Now the **agent pins 40** and
  interactive/ad-hoc brokers lease **110+** and never touch it. The agent is
  detected by cwd = the run dir (its broker MCP runs there; interactive sessions
  don't) — no env var, no arg, deterministic.
- `clientid_lease.py`: `AGENT_CLIENT_ID=40` + `INTERACTIVE_BASES=[110,140,…]`;
  `acquire_client_id()/hold()/release()`. Tested: role split (agent→40,
  interactive→110), leak-fix reclaim, and concurrent distinct bases all pass.

## [0.10.0] — 2026-06-16 — broker MCP leases a unique client-id (coexists with agent + API)

### Added — cross-process IBKR client-id lease (`brokers/clientid_lease.py`)
- **Problem:** every `aitrader-broker-mcp` instance read the same fixed
  `ibkr_client_id=40` from secrets (the registration passes no args/env), so a
  *second* broker MCP (an interactive/ad-hoc session alongside the running
  agent) collided on IBKR error 326 — "pools failed to become ready." The
  gateway offers no way to query which client-ids are in use, so the server
  couldn't just pick a free one.
- **Fix:** `broker_server.broker()` now claims a unique client-id *base* via a
  cross-process **flock** lease. Each candidate base (`40, 110, 140, …`, spaced
  30 so each owns a full pool slot; 80-100 reserved for the API) has a lock file
  under `STATE_DIR/ibkr-clientids/`; a process flock()s the first free one and
  holds the fd for its lifetime. The kernel releases the lock the instant the
  holder dies (clean exit, crash, kill -9), so a lease **can't go stale** — no
  PID bookkeeping, no reclaim sweep, no PID-reuse race.
- **Result:** first broker up keeps 40 (the agent), the API keeps 80, any
  interactive session auto-takes 110/140/…, freed instantly on exit. N brokers
  coexist on the one gateway with zero per-launch config.
- Tested: concurrent processes get distinct bases; killing a holder frees its
  base immediately; a held base is skipped and the next is connected live.
- **Boundary:** pure connection plumbing (§A.3) — no trading logic.
- *(Reverted a first attempt that auto-bumped client-ids by colliding against
  the gateway and catching 326 — slow and log-spammy; the flock lease is the
  clean, deterministic replacement. `ibkr.py` is back to its original.)*

## [0.9.0] — 2026-06-16 — `/status` reports heat (risk-at-stop) for the shared UI

### Added — top-level `heat` aggregate + real per-position `heat`
- The shared trader-ui HeatPanel rendered `0.0%` across every row for the aitrader
  engine (:7099) because `/status` emitted no `heat` object and hardcoded each
  position's `heat` to 0 (a leftover stub from when those were risk-engine fields).
  The trader engine (:7000/:7001) populates the same panel from its risk engine;
  the UI is shared between both, so the fix belongs in *each* engine's `/status`
  rather than in engine-specific UI branching.
- New `enrich_positions_with_heat(positions, equity)` computes **risk-at-stop as a
  fraction of equity**, per position and aggregated per asset class + total
  (`total_heat`/`stock_heat`/`crypto_heat`/`forex_heat`/`futures_heat`/`position_count`).
  Dollars at risk = `|market_value|` when a position has no live protective stop
  (full downside; `market_value` already embeds the futures multiplier, so it's
  true notional across asset classes — no stop = max heat), or the loss-if-stopped
  (`|market_value| × max(0, distance_to_stop)/current`, floored at 0 so a stop
  locked in profit reads as zero downside risk) when a live broker stop exists.
  Stops are sourced from `enrich_positions_with_protective_orders`; classes from
  `asset_types.classify_symbol`. The disconnected branch returns a zeroed `heat`
  object so the response shape is stable.
- **Boundary (CLAUDE.md §2):** this is display-only observability derived from
  broker truth — the same mechanical class as the existing `to_stp` distance.
  It is NOT a heat *budget*, cap, or gate: nothing here constrains a decision, and
  the agent never reads this API (it acts through MCP tools). It does not port the
  rejected risk engine (§8) — only the dollars-at-risk arithmetic, which is factual,
  not an opinion. The agent still owns all sizing and risk. See memory
  `heat-observability`.

## [0.8.1] — 2026-06-16 — `/status` positions carry their sector/industry

### Fixed — equity positions no longer all bucket as "Unclassified"
- `map_position` hardcoded `sector`/`industry` to null (the old risk engine was
  their source and it's gone), so trader-ui's allocation "by sector" view dropped
  every position into a single **Unclassified** slice.
- `/status` now enriches each `us_equity` position with its sector/industry from
  the broker's IBKR contract classification (new `IBKRBroker.get_classification`:
  `reqContractDetails` industry → sector, category → industry). ETFs/funds carry
  no single industry, so their `stockType` ("ETF"/"FUND") becomes the sector
  (QQQ/SMH → "ETF") instead of "Unclassified". Forex/crypto/futures carry no
  classification and stay null (honest — a currency has no equity sector).
- Classifications are cached process-wide (static reference data); definitive
  answers — including "no classification" — are cached, transient broker failures
  are not, so they retry on the next fetch.
- **Boundary:** this is a factual reference lookup of a security's published
  classification — like `asset_class`. It is NOT a screen, score, ranking, or
  opinion, so it stays on the infra side of the hard boundary.

## [0.8.0] — 2026-06-16 — `GET /journal` — the agent's notebook as a shared feed

### Added — normalized `/journal` endpoint for trader-ui
- New `GET /journal?limit=&kind=&symbol=&since=` projects the journal table into a
  backend-agnostic feed: `{ entries: [{id, time, kind, symbol, text, tags, meta}] }`.
  aitrader rows map `ts→time` (re-emitted as ISO-8601 UTC), `kind→kind`,
  `body→text`, `tags→tags`; `meta` is `{}` (no per-entry structured context here,
  unlike trader's risk-check fields). Newest-first, capped at `limit`.
- **Why:** the dashboard's bottom panel is moving from a Trades table to a Journal
  feed. The IBKR broker has no durable trade history (confirmed: `reqExecutions`
  and `ib.fills()` both return 0 for any prior day — IBKR keeps current-day
  executions only), and the API's client never even sees the agent's fills. The
  agent's journal, by contrast, already records every action in prose at trade
  time (entry/exit/cycle entries carry symbol/qty/price/rationale). So the journal
  — not an ephemeral broker poll — is the right durable source to surface.
- **Shared contract:** the trader API (`/src/trader`) implements the identical
  envelope + field names against its `decisions` table (converting its naive-UTC
  `decided_at` to ISO-8601 UTC), so one trader-ui `JournalFeed` component renders
  both. `api` 0.1.2 → 0.2.0.
- Pure infra: read-only projection, no logic/cognition (CLAUDE.md §2).

## [0.7.1] — 2026-06-16 — Fix: `/portfolio_history` honors `period` (every chart range was identical)

### Fixed — the endpoint ignored `period`/`timeframe`; all ranges returned the same curve
- `/portfolio_history` accepted `period` + `timeframe` and discarded both, always
  returning `equity_read(limit=5000)` (the last ≤5000 raw snapshots). So 1D, 1W,
  1M, 3M, 1Y all rendered the **same** curve in trader-ui's header chart (which
  plots the returned series as-is, only trimming leading zeros), and the `LIMIT
  5000` was a hard ceiling on lookback (~52 days at the recorder's 15-min cadence —
  1Y could never be shown).
- **Fix:** ported the trader API's approach (`/src/trader/trader/api.py`
  `get_portfolio_history`, which sources the same `equity_snapshots`): resolve each
  period to a **date-window lower bound** and filter `ts >= since` instead of
  capping by row count. `portfolio_since()` is ET-aware to match the display
  calendar — 1D = since ET midnight (consistent with `day_pl`), YTD = since ET
  Jan 1, the rest are rolling N-day windows (`1A`/1Y = 365). `ALL` = no bound.
- **Consequence:** lookback is now bounded by the window, not by cadence — the
  `LIMIT 5000` artifact (not the snapshot cadence) was the only thing limiting
  history. `timeframe` is passed through; server-side downsampling for long ranges
  (daily buckets) is a noted follow-up, not yet implemented. `api` 0.1.1 → 0.1.2.
- Verified on live data: 1D → 102 snapshots (today only, base 50790.34) vs
  1W/1M/1Y/ALL → 105 (base 50888.65, back to the earliest snapshot 06/15).

## [0.7.0] — 2026-06-16 — Fixed-cadence equity snapshot recorder (`bin/aitrader-snapshot`)

### Added — cron-driven equity telemetry so `day_pl` / the equity curve aren't agent-dependent
- New `bin/aitrader-snapshot`: reads account equity from the already-running
  dashboard API (`GET 127.0.0.1:<api_port>/status`) and writes ONE equity snapshot
  to the journal. Installed to `~/.local/bin` by `make install` (LOCAL disk).
- Wired into the `aitrader` user crontab every 15 min, 24/7:
  `*/15 * * * * ~/.local/bin/aitrader-snapshot >> ~/.local/state/aitrader/logs/snapshot.log 2>&1`
  (15 not 5: the real cost is the live broker round-trip behind each `/status`,
  not disk — ~4 IBKR calls 24/7 incl. overnight when equity is static and the
  gateway has thrown Error 322 on account-summary churn. day_pl needs only one
  snapshot after ET midnight; intraday resolution only matters during RTH. 15-min
  ≈ 1/4 the broker load and ~3× the visible history window.)
- **Why:** equity snapshots were written *only* by the agent (journal MCP
  `equity_snapshot_write`) when it chose to — so they were sparse and irregular
  (observed: 3 points across a whole day, none after it went to sleep). `day_pl`
  baselines off the first snapshot of the current ET day, so right after ET
  midnight — and all through the agent's ~11h overnight blocking-scheduler sleep —
  there was no snapshot and day_pl read 0, and the equity curve was gappy. A fixed
  cadence guarantees a fresh baseline within 15 min of any ET-day rollover.
- **Boundary (CLAUDE.md §2):** recording equity on a clock is mechanical telemetry
  — no threshold, ranking, or decision; it biases no trade. The agent still writes
  its own *annotated* snapshots whenever it wants; the recorder only guarantees the
  baseline underneath. Reads over HTTP from the API (broker client_id 80) so it
  opens NO broker connection of its own — no extra IBKR client id, no Error 322/326
  risk.
- **Never records fake data:** if the API is unreachable or the broker is
  disconnected (or equity is missing/0), it writes nothing and exits non-zero.
- See `docs/snapshot-recorder.md`.

## [0.6.3] — 2026-06-15 — Fix: `/status` day P&L baselines on the ET day, not the UTC day

### Fixed — `api.day_pl` mis-anchored the daily baseline at the UTC midnight edge
- `day_pl()` selected the first equity snapshot of "today" via `utcnow().date()`
  (a **UTC** calendar date), but the dashboard displays in **ET** (CLAUDE.md §6:
  all times UTC internally, display ET) and the trading day is an ET day. The two
  calendars disagree near midnight, so the baseline was picked from the wrong day.
- Concretely: during the ET evening (e.g. 22:00 ET = 02:00 UTC the next day), the
  old code's "today" was already the *next* UTC date, so it baselined off a
  late-session snapshot and reported **day P&L ≈ 0** even though equity had moved
  all day. Verified against the real `journal_db`: equity 1010→1025 over an ET day
  read `+0.00` under the UTC filter vs the correct `+15.00` under the ET filter.
- **Fix:** compute ET midnight of the current ET day and convert it back to a UTC
  instant for the `since` filter, so the selection calendar matches the display
  calendar. Snapshots stay stored as UTC ISO strings (storage invariant unchanged);
  only the boundary computation moved into the display tz. `api` 0.1.0 → 0.1.1.
- **Scope note:** the `/trades` endpoint does **not** date-filter at all (it accepts
  `period` and returns all broker fills), so the trader-side `/trades` window bug
  has no analog here — `day_pl` was the only UTC-date-vs-ET-display selection.

## [0.6.2] — 2026-06-15 — Gateway readiness gate (fixes post-reboot broker 326 storm)

### Added — `ibgateway-ready.service` + `bin/aitrader-gateway-wait`
- New oneshot user unit that blocks until the IB Gateway API actually accepts a
  login (real handshake: connect on throwaway client 199 → `managedAccounts`),
  `RemainAfterExit=yes`, retries up to 300s. `aitrader` and `aitrader-api` now
  `After=ibgateway-ready.service` + `Wants=` it.
- **Why:** `ibgateway.service` is `Type=simple`, so `After=ibgateway.service`
  only waits for the gateway *process* (~13s post-boot), but its login takes
  ~10-90s longer. The API/agent connect early; connecting during that window
  leaves the broker pool in an `Error 326` ("clientId already in use") reconnect
  storm that wedges the dashboard / agent until a manual restart (observed after
  a power-loss reboot — blank UI, `positions` CLI timeout). The gate makes
  startup wait for genuine readiness.
- `Wants=` (not `Requires=`): if the gate ever times out, dependents still start
  (degraded, own reconnect takes over) rather than the trader being blocked
  forever. The probe reads host/port from secrets.toml — no hardcoded port
  (same "never guess a port → could be LIVE" rule as the broker).
- `make install-service` now installs the new unit; `bin/*` already installs the
  probe. Validated: probe exits 0 in 0s when ready; API restart through the gate
  reconnects clean (`connected: True`, 9 positions).

## [0.6.1] — 2026-06-15 — Fix: service `Environment=PATH` so ccloop/claude resolve

### Fixed — `aitrader.service` crash-looped on start (and after reboot)
- Added `Environment=PATH=/home/aitrader/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin`
  to the unit. systemd's user-manager PATH omits `~/.local/bin`, so the launcher's
  `os.execvp("ccloop", …)` failed with *"ccloop not found on PATH"* → exit 1 → the
  tmux window died → `Restart=always` looped every 15s (so `tmux -L aitrader attach`
  hit "no sessions" between restarts). Worked from a terminal only because the login
  shell's PATH includes `~/.local/bin`.
- **Why it surfaced now:** a power-loss reboot killed the interactive agent; bringing
  the trader back via the *service* (not a terminal) exposed the PATH gap.
- Also this session: enabled `aitrader` / `aitrader-api` / `aitrader-ui` user services
  (boot-start; lingering already on) so the stack recovers automatically after a reboot.

## [0.6.0] — 2026-06-15 — Service runs ccloop in tmux (interactive/subscription, never headless `-p`)

### Changed — `systemd/aitrader.service` now launches ccloop inside a tmux session
- `ExecStart` is now `tmux -L aitrader new-session -d -s main .../aitrader` (was a
  bare `Type=simple` exec). `Type=forking`; `ExecStop=tmux -L aitrader kill-server`.
- **Why:** Anthropic is moving headless `claude -p` / Agent-SDK usage off the
  subscription onto a metered API credit. ccloop 0.5.0 enforces this — it never
  picks headless `-p` implicitly (requires `--headless --accept-api-cost`) and
  **refuses to start with no TTY**. The old unit ran with no TTY, so under 0.5.0
  it would either refuse (crash-loop) or, pre-0.5.0, silently meter `-p`. Running
  ccloop inside tmux supplies a real PTY → ccloop auto-selects the interactive TUI
  → draws on the **subscription**. Verified: inside the `-L aitrader` socket,
  `sys.stdin.isatty()` and `sys.stdout.isatty()` are both true.
- Dedicated tmux socket (`-L aitrader`) → fresh server per start, reliably tracked
  by systemd, isolated from any other tmux. Attach: `tmux -L aitrader attach -t main`.
- **Caveat (ccloop-side):** in interactive mode an abnormal (non-relay) session exit
  triggers ccloop's `_confirm_relaunch()` Y/n prompt; inside a detached tmux with no
  human it blocks rather than auto-relaunching. Normal context-fill relays are
  unaffected. Consider a ccloop auto-relaunch-when-unattended option for full autonomy.
- Docs synced: `state.md`, service unit header. Backups: `*.service.backup`.

## [0.5.0] — 2026-06-15 — MCP servers registered at USER scope (no run-dir `.mcp.json`)

### Changed — MCP server registration moved from project scope to user scope
- `make run-dir` (and thus `make install`) now **merges** the broker / scheduler /
  journal MCP servers into `~/.claude.json` at **user scope** instead of writing a
  project-scoped `<run_dir>/.mcp.json`. The merge is idempotent (updates the three
  keys in place, preserves all other `.claude.json` state) and the stale run-dir
  `.mcp.json` is removed.
- **Why:** project-scoped `.mcp.json` only attaches when `claude` runs *inside the
  run dir*, which forced a `cd ~/.local/share/aitrader/run` before launching an
  interactive session. The `aitrader` user exists solely to trade, so the servers
  should be available in every session regardless of cwd. The launcher still chdirs
  to the run dir for `CLAUDE.md` + `.claude/settings.json`; only MCP discovery
  changed.
- Docs synced: project `CLAUDE.md`, `SETUP.md`, `docs/runtime.md`, `state.md`,
  `launch.py`, `config.py`.

## [0.4.0] — 2026-06-15 — `aitrader` launcher (resume-aware), settings-driven run, fully open-ended

### Added — `aitrader` launcher (config-driven, resume-aware)
- `aitrader/launch.py` (console script): reads `criteria` + `task` + `ccloop_cutoff`
  + `run_dir` from `settings.toml`, chdirs to the run dir, and execs ccloop. With
  no args it **scans `<run_dir>/.ccloop/runs/` and `--resume-run`s the latest run**
  if one exists (so a reboot / `systemctl restart` CONTINUES the run instead of
  starting over); fresh only when there's no prior run. `aitrader "<criteria>"
  "<task>"` = ad-hoc fresh run. Replaced the bash wrapper; service is
  `ExecStart=.../aitrader`.
- `ccloop` invocation moved into config: `criteria` + `task` (ccloop's two args,
  text in `settings.toml` — `task` is session-1-only, everything persistent lives
  in the run-dir CLAUDE.md) + `ccloop_cutoff` (default 500 → `--cutoff=500`).
- `make full` / `make install-service` / `make restart` added.

### Removed — all biasing of the agent's decisions (open-ended by design)
- **Skills dropped.** The brief's "how to think" prose playbooks
  (morning-routine / exit-thinking / journaling) and the constitution's "read
  your skills" reference are gone — they pre-loaded heuristics that would taint an
  open-ended experiment. (Source `skills/` kept, unreferenced.) Memory
  `skills-disabled`.
- **Constitution stripped to operational mechanics only.** Removed the
  "Disposition" section and all trading guidance (skepticism, "flat is a
  position," "the right trade is usually no trade," thesis/falsifier, prefer-
  fewer-positions, risk/sizing coaching, cadence advice, anti-systematic
  editorializing). What remains: you-are-the-decider, the tools, broker=truth /
  journal=memory, relay + reconcile-before-acting, idempotency, the fuses — plus
  an explicit "no guidance encoded here, by design" note. Every trading decision
  (including blowing up the account) is the model's, unguided. Memory
  `no-biasing`.

## [0.3.0] — 2026-06-15 — ccloop runtime, settings.toml config, ~/.local install

Three architecture changes driven by user direction:

### Runtime is now ccloop (custom harness deleted)
- Deleted `aitrader/harness/` (`loop.py` + the `aitrader-harness` entry point)
  and all loop-era prompts (wake/stub/smoke). The runtime is **ccloop**
  (`/src/ccenv/ccloop`): never-stop via its `Stop` hook (vs. flimsy prompt
  prose), and FRESH-session relay on context-fill (vs. lossy compaction).
- ccloop runs `claude` in a **run dir** `~/.local/share/aitrader/run/`, which
  natively loads `CLAUDE.md` (constitution), `.mcp.json` (the 3 MCP servers), and
  `.claude/settings.json` (model). Scheduler MCP still provides sleep/cadence;
  journal+broker reconcile provide cross-relay state.
- New **`aitrader` launcher** (`aitrader/launch.py`, console script): reads
  `criteria` + `task` + `ccloop_cutoff` from `settings.toml`, chdirs to the run
  dir, and execs `ccloop --cutoff=N`. **Resume-aware:** with no args it
  `--resume-run`s the latest run under `<run_dir>/.ccloop/runs/` (so reboot/
  restart continues, not restarts); fresh only when no prior run. `aitrader
  "<criteria>" "<task>"` = ad-hoc fresh run.
- New `systemd/aitrader.service` = `ExecStart=.../aitrader` (no args), replaces
  the harness unit. Kill switch = `systemctl stop aitrader`. `make full` /
  `make install-service` / `make restart` added. Memory `runtime-ccloop`.

### Config: settings.toml only, NO environment variables
- New `aitrader/config.py` — single source of truth: XDG defaults, overridable
  in `~/.config/aitrader/settings.toml`. Ripped every `AITRADER_*`/`os.environ`
  config read out of `paths.py`, `credentials.py`, broker/scheduler servers.
  MCP servers each load `settings.toml` themselves (no env passthrough). Only
  remaining env use is building the spawned-subprocess environment. `model`
  moved to the run dir's `.claude/settings.json` (a Claude concern under ccloop);
  `settings.toml` keeps `wake_floor_seconds`, `allow_live`, paths. Memory
  `config-no-env-vars`.

### Install to ~/.local (LOCAL disk) — never run from /src (NFS)
- `/src` is an NFS mount; running from it means an outage kills the trader.
  Deleted the errant venv. New `Makefile`: `make build` (wheel) → `make install`
  (`pip install --user --break-system-packages "<wheel>[ibkr,calendar,sandbox]"`
  → `~/.local/bin` + `~/.local/lib`), prompts/skills/run-dir to
  `~/.local/share/aitrader`. Verified: package + MCP servers run from `~/.local`
  with cwd=`$HOME`, source off the path.

### Verified
- All 3 MCP servers handshake from the installed `~/.local/bin` scripts.
- `config.py` resolves XDG defaults + file overrides with zero env.
- Run dir, wrapper, and service unit in place. (ccloop end-to-end smoke + first
  light pending — see state.md.)

## [0.2.2] — 2026-06-15 — Phase-0 exit run + clean slate + crash-recovery fix

### Phase-0 exit criterion (§A.5) — DEMONSTRATED
- Ran `aitrader-harness --stub` unattended against the live paper account: the
  agent looped on its own — reconcile (broker_status/get_account/get_positions/
  get_orders) → journal → `wait_seconds(20)` → repeat — accumulating reconcile
  entries across multiple cycles with no human input.
- **Restart survival:** killed the agent mid-loop and relaunched; it reconciled
  from broker truth + read its journal and continued seamlessly (journal entry
  count grew across the crash). The journal + broker-reconcile safety invariant
  holds. A full multi-hour soak is left to operations; the mechanism is proven.

### Fixed — crash-recovery session-id persistence
- The harness saved the session id only AFTER the agent process exited. In the
  long-lived model the agent never exits on its own, so killing the HARNESS
  itself (systemd restart / OOM) mid-cycle lost the id, and the relaunch started
  a fresh session instead of `--resume`. Now `stream_events` persists the id the
  instant it arrives in the init event. Verified: `harness.json` is written while
  the process is still running and survives a `kill -9` of the harness.
  (Continuity was always safe via journal+reconcile; this restores in-context
  session resume too.)

### Account — clean slate
- Flattened the inherited forex residue (CAD/CHF/GBP ≈ $5.9k) back to USD via
  `flatten_all_residual_currencies`. Account now flat USD, only sub-$1
  untradeable dust remaining. aitrader starts effectively flat.

## [0.2.1] — 2026-06-15 — Live paper connection (gateway co-located) + capstone

### Operational — IB Gateway co-located on this node (clyde)
- Moved the IBKR **paper** gateway off the underpowered `infra` QNAP VM onto this
  node, alongside aitrader (one failure domain, localhost API, no LAN dep).
  - Replicated infra's proven install via rsync: IB Gateway **1044** (`~/Jts`),
    its bundled Zulu-17 JRE (`~/.local/share/i4j_jres/Oda-…`), and **IBC 3.23.0**
    (`~/ibc`); rewrote 5 install4j path files `/home/trader` → `/home/aitrader`.
  - `systemd/ibgateway.service` (system unit) runs it headless under Xvfb,
    `Restart=always`. Installed deps: xvfb + X libs.
  - Stopped + disabled `ibgateway.service` on `infra` (was the autostart). `infra`
    is out of the trading path.
  - `secrets.toml`: host `127.0.0.1`, port 4002, `client_id=40`, account `DU0000000`.

### Fixed
- **`IBKRBroker.get_account`** now includes the `account` id (from
  `summary.account` / `managedAccounts`). Previously omitted, so the broker MCP's
  `broker_status` reported `account: null, paper: false` despite the connection's
  paper fuse correctly identifying `DU0000000`. Now `broker_status` →
  `{connected: true, account: 'DU0000000', paper: true}`.

### Verified — LIVE against the paper account
- Direct: broker MCP connected to the co-located gateway; paper fuse confirmed
  `DU0000000`; equity/cash/buying-power, `available_types` (stock/crypto/forex/
  futures all true), `market_session=regular` all returned.
- **Capstone (full loop):** the harness drove `claude -p` through the broker +
  journal MCP — reconciled account/positions/orders from the live paper account,
  wrote a journal reconcile + equity snapshot, exited rc=0. harness → Claude →
  live broker → journal is proven.

### Note — inherited state
- The paper account carries **3 open positions** (~$50.9k equity) left by the old
  movers engine, with NO positions-of-record. aitrader's first real reconcile
  will see positions it has no thesis for — a deliberate decision point for the
  agent (adopt or flatten). Consider flattening before first live run if a clean
  slate is wanted.

## [0.2.0] — 2026-06-15 — Phase 0 code-complete + Phase 1 (constitution & skills)

### Added — infrastructure tool servers (all pure plumbing, zero cognition)
- **broker MCP** (`aitrader/mcp/broker_server.py`, 31 tools). Owns the IBKR
  connection (§A.3). Driver `aitrader/brokers/{ibkr,ibkr_connection,ibkr_pool}.py`
  + `futures.py` ported from the old system: `Broker` ABC method bodies reused
  as-is; each connection pool runs its own thread + asyncio ib_async pump;
  `client_tag`→`Order.orderRef` idempotency on every order; lazy connect with
  graceful no-gateway errors. Cognition stripped (ranked scanner, news, DB-forex
  → live reconstruction). `docs/broker-ibkr.md`, `docs/broker-mcp.md`.
- **scheduler MCP** (`aitrader/mcp/scheduler_server.py`, 6 tools). Pure
  blocking-wait mechanism over `market_calendar`. Chunked, kill-switch-
  interruptible waits; `wait_seconds` floor-clamped (cadence fuse).
  `wait_for_fill` intentionally placed in the broker MCP (owns the connection),
  not here. `docs/scheduler-mcp.md`.
- **`aitrader/market_calendar.py`.** Clean-room multi-tier NYSE close/open
  resolver (broker → pandas_market_calendars → hardcoded), clock dep swapped to
  `timeutil`.
- **`aitrader/fuses.py`.** Kill switch (HALT file) + paper-only helper (DU/DF).

### Added — runtime harness
- **`aitrader/harness/loop.py`** (`aitrader-harness`). Perpetual act-loop driving
  `claude -p` exactly like the old `opus_reviewer`
  (`--output-format stream-json --permission-mode bypassPermissions
  --append-system-prompt --mcp-config`, `CLAUDECODE` popped). Long-lived resumed
  session: relaunch-with-`--resume` on crash, session-id persistence,
  reconcile-from-truth via the wake prompt, kill-switch gating. `--stub`,
  `--once`, `--no-broker`, `--no-resume`. `docs/harness.md`, `systemd/`.

### Added — the agent's mandate (Phase 1; prose, not logic)
- **`prompts/constitution.md`** — the trader's constitution: the hard boundary,
  the cycle, broker-is-truth/journal-is-why, always-on/never-end-turn,
  idempotency, sizing-is-yours, disposition. Plus `stub_agent.md`, `wake_prompt.md`,
  and bounded `smoke_*` prompts.
- **`skills/`** — three judgment playbooks (morning routine, exit thinking,
  journaling & idempotency) + README. Guidance, no rules/thresholds.

### Verified
- All 3 MCP servers launch + complete the MCP handshake over stdio (49 tools).
- Journal layer unit-tested. Scheduler floor fuse + calendar tested. Paper fuse
  + parse_asset_type tested. Driver imports clean (all ABC methods implemented).
- **Live end-to-end:** the harness drove `claude -p` through the scheduler +
  journal MCP tools and persisted a journal entry, exiting rc=0 (bounded smoke
  test, ~$0.40). The harness↔Claude↔MCP bridge works.

### Pending (not deferrable in code — needs hardware)
- Live IBKR broker connection + the Phase-0 §A.5 exit run require a reachable IB
  Gateway/TWS paper instance, absent in this environment. See `SETUP.md`.

### Rationale notes
- `wait_for_fill` in broker MCP not scheduler: two processes can't share one
  IBKR socket; polling belongs where the connection lives.
- Single frontier model, agent-chosen cadence with a 5s floor + wake-at-open
  (locked §10). Paper-only + kill-switch are the ONLY fuses; agent owns sizing.

## [0.1.0] — 2026-06-15 — Project genesis + Phase-0 scaffold

### Added
- **Founding docs.** `BRIEF.md` (canonical founding mandate) and `CLAUDE.md`
  (operational constitution distilling it). The hard boundary between
  infrastructure and cognition is load-bearing and recorded in both.
- **`pyproject.toml`.** Package `aitrader` 0.1.0. Deps: `mcp` (official SDK,
  replacing the old hand-rolled JSON-RPC server), `tzdata`. Extras: `ibkr`
  (`ib_async`), `calendar` (`pandas_market_calendars`), `sandbox` (pandas/numpy),
  `dev`. Console scripts for the three MCP servers + harness.
- **Core package primitives.** `paths.py` (clean-room XDG layout, `AITRADER_*`
  env overrides, kill-switch path), `credentials.py` (IBKR secrets loader,
  refuses to default the port so it can't silently hit a live gateway),
  `asset_types.py` + `broker.py` (clean-copied verbatim from `/src/trader` —
  pure primitives, imports renamed to `aitrader.*`; broker.py docstring updated
  to say the broker MCP owns the connection).

### Decisions (§10 of the brief)
- Persistence = long-lived resumed session; asset scope = multi-asset; fuses =
  kill switch + paper-only (no notional/BP caps — agent owns all sizing); broker
  = IBKR paper, reuse ABC + method bodies, clean-room the connection; single
  frontier model; agent-chosen cadence with a 5s floor and wake-at-open.

### Rationale
- **Official `mcp` SDK over the old hand-rolled JSON-RPC.** The old `mcp.py` was
  a stdio JSON-RPC shim that HTTP-proxied the engine; useless standalone. The
  SDK gives stdio servers with far less boilerplate and is the Claude Code
  standard.
- **Clean-room `paths.py`** rather than porting the old one — the old file was
  saturated with buy/sell/review/screener paths that encode the rejected design.

### Added (journal MCP — first working subsystem)
- **`timeutil.py`.** UTC-internal / ET-display helpers over `zoneinfo` (real tz
  lib per the invariant; `tzdata` dep covers minimal containers).
- **`journal_db.py`.** Clean-room sqlite layer (WAL, locked-retry): four record
  kinds — `journal` (notebook), `positions_of_record` (the "why"),
  `equity_snapshots`, `orders_of_record` (idempotency). Partial-update upserts.
- **`aitrader/mcp/journal_server.py`.** FastMCP stdio server exposing 12 tools.
  Unit-tested without a broker: DB CRUD + partial-update semantics + tool
  registration all verified. `docs/journal-mcp.md` written.
- **venv + editable install** working (`mcp`, `tzdata`).

### Not ported (deliberately)
- `risk.py` / `check_risk_limits`, `compute_order_prices`, screeners, scoring,
  strategies, reviewers, indicator-gates. They invert this project's mandate.
