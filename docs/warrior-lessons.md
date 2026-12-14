# What warrior learned, and whether the small-cap trader should be told

## What this is

warrior (`~/src/warrior`, archived) tried from September to November 2026 to
reproduce Ross Cameron's small-cap momentum day trading: first as coded rules,
then as trained models, then as an open-ended search for any small-cap method.
None of it produced a tradeable edge. The small-cap instance of aitrader
(`~/smallcaps`) replaced it and started with nothing of what warrior measured.

This page holds what warrior found that bears on a small-cap trader, where the
material is, what the owner decided about handing it to the trader, and what is
still open.

Sources are abbreviated: `W/` is `~/src/warrior`, `MEM/` is `W/.ccmemory`,
`STORE/` is `/data/warrior/store` (warrior's research directory, NFS), `OT/` is
`STORE/own_trader`.

## Decided (owner, 2026-11-28)

- **The trader is not primed.** No memory entries, no prompt text, no skill. It
  trades on its own for a week or two first, so there is a record to judge any
  later guidance against.
- **Float, borrow availability and short-sale restriction are tool facts, not
  memory entries.** They differ by stock and by day; a note could only say they
  matter. Whether the trader needs them is asked again after it has traded.
  Today its stock quotes request no extra IBKR fields (`generic_ticks`,
  `aitrader/broker/backends/ibkr.py`), so it sees none of the three.
- Nothing restricts the trader to long positions. The prompt, the broker tools
  and the control plane all accept a short entry.

### Why not prime

1. **It was done before and ruled a failure.** The April–September 2026 trader
   had a 40,000-character constitution and seeded `lesson-*` notes mined from
   earlier research, and lost 14.5%. The owner's diagnosis was that the
   constitution, the journal "and all the rest of it" made the model attend to
   the wrong things. The trader has run since on a short role prompt with no
   method in it.
2. **This material is nearly all "that does not work".** Seeded notes that ran
   two-to-one caution against action made the earlier model sit in cash, because
   when two channels disagree the model sides with caution. Warrior's findings
   are far more lopsided than that.
3. **Warrior measured rules; the trader is discretionary.** Warrior's own
   conclusion is that Ross's edge is in his discretion (which stock, which trade
   to add to, when to sell) and in no rule. That is the one thing a reasoning
   trader might have that a rule engine could not. The failure of the rules says
   nothing about it.
4. **Memory cannot carry the caveats** (see the next section).

## How guidance would reach the trader

- **What reaches it today:** `system-prompt.md` in its home, ccloop's relay
  prompt, the tool descriptions, and ccmemory's hooks. The repo installs no
  prompt, skill or seeded memory.
- **Memory is read, but only its index.** A SessionStart hook has the trader
  call `memory_list` once a session. That returns names and one-line
  descriptions. The futures trader never fetched a note body in 20 working
  sessions. A seeded note is, in practice, its description line, and most of
  warrior's findings are dangerous without their caveats.
- **Where a note would go:** `~/smallcaps/.ccmemory/` (it takes precedence once
  it exists; until then memory resolves to
  `~/smallcaps/.claude/projects/-home-aitrader/memory/`). Files placed in the
  home survive restarts and image rebuilds: the home is a bind mount, and
  `docker/agent-run` only reads `system-prompt.md`.
- **Twenty or more uncompiled notes** make the hook tell the trader to dispatch
  compaction agents. Seeding many notes costs the trader attention.
- **The futures trader's notes were its own.** Its 11 memory notes and its
  `CLAUDE.md` were written by the trader, mostly after the owner typed a
  question into its session. Nothing was seeded.
- **The trader's containers mount only its home.** It cannot see `/data` or
  `/src`. Anything it should be able to read has to be copied into `~/smallcaps`.

If priming is wanted later, two forms fit these mechanics: a handful of notes
whose description line is the whole fact with its number, or the two own-trader
documents (`OT/ledger.md`, `OT/published_evidence.md`) copied into the home as a
library the trader may choose to read.

## Open

1. **Whether to prime at all, and in what form**, once the trader has a record.
2. **What to ask of that record:**
   - Does it buy the first minute a stock appears on a gainers scan, or
     opening-range breaks? (Both measured negative, below.)
   - Where are its stops against the spread?
   - Does it pick the early, high-dollar names, and when does it trade?
   - Has it tried a short, and what did IBKR answer?
   - Has it written memory notes of its own?
3. **Its paper P&L is unreliable in both directions** (unfilled marketable
   limits, take-profit limits not filled though traded through). Read it with
   that in mind.
4. **The microcap sell restriction** and "no opening trades" names (below) are
   visible through `preview_order` before a setup forms. Whether the trader
   should be told is part of question 1.

Settled since: the pre-market stop. Warrior's finding was measured again in
aitrader and turned out to be partly wrong (see "Broker and execution"); the
control plane now sends an unfilled stop-limit itself (`docs/control.md`, "The
stop outside regular hours").

## Where the material is

| Place | What |
|---|---|
| `W/` | Source, `docs/` (`ross-rules.md`, `strategy.md`, `tiers.md`, `learned-desk.md`, `data.md`), 65 compiled memory notes in `.ccmemory` |
| `STORE/own_trader/ledger.md` | The open-ended search after Ross's method was dropped: every hypothesis, its preset pass line, its result. 2,400 logged tries |
| `STORE/own_trader/published_evidence.md` | Digest of published research on gainers, news, overnight returns, opening-range breakouts, costs and short-sale rules |
| `STORE/ledger.md` | The main ledger, 10,732 lines. Late verdicts at lines 8533, 8601, 8865, 5741 and from 10627 |
| `STORE/` otherwise | About 420 GB: tick tapes 2017–2026, whole-market recordings, Ross's order log, 2,796 recap captions, 2018 depth-of-book, simulator runs |
| `/src/research/warrior` | 8 GB, an older copy. `backtest/report.txt`: 3,713 trades of Ross-style rules, 2023-08 to 2025-10, 31.6% won, −104R |
| `/src/research/opening_bell` | A large-cap, daily-bar gap study that said "ship"; its own 1-minute replay (`replay/*.log`, 2026-08) found no configuration that survives |
| `/data/trader/sources.md` | Inventory of every trading data store on the share |

`/data/trading/warrior` does not exist; the data is at `/data/warrior`. There is
no written post-mortem of warrior.

## The findings

Each is marked **measured** (on recorded market data or a real account),
**simulated** (depends on warrior's fill model), or **stated** (Ross's words, or
a paper's abstract).

### Broker and execution: IBKR, small caps

These are facts about the plumbing, not about what to trade. Measured on the
IBKR paper account, September–November 2026, unless noted.

- **No stop shape triggered in the pre-market.** 2026-10-05, 08:24–08:32 ET, on
  F and PLUG, each a sell stop 3–5c above the bid: a plain stop with outside-RTH
  (IBKR warning 2109, then held), a stop-limit with outside-RTH, the same on the
  last price, and a limit with a price condition all stayed
  `PreSubmitted, whyHeld=trigger` for 30–60 s. GTC changed nothing. In regular
  hours the same order fires in about 2.4 s. Probably paper-only; never measured
  on a live account. (`MEM/compiled-broker-held-stops-and-user-pushback.md`)
  **Measured again in aitrader on 2026-11-30 and found too strong:** of 24
  pre-market stop-limits with outside-RTH on SPY, F and PLUG, 8 filled within
  30 s (0.8 to 28 s) and 16 did not. The stops are unreliable, not dead, and
  warrior's handful of trials missed the ones that fire.
- **On a hard-to-borrow stock a bracket's child stop never triggers** when the
  account's working sells exceed its long position. aitrader's
  `place_bracket_order` already works around this.
- **IBKR does not reserve shares against resting sells.** A stop plus a second
  sell can take the account short. A cancel took 11–16 s to confirm.
- **Resizing exits on every partial fill** sent and cancelled 52 orders in 9 s
  on one 4,700-share buy and drew trade-violation notices.
- **Marketable limits are left unfilled or filled in pieces.** A limit 9c over
  the ask got nothing in 14 s; 1,500 shares took 17 s. **5 of 15 take-profit
  limits that traded through were not filled.**
- **Microcap restriction.** Warrior bought about 4% of one company's shares
  outstanding (FGL) and every sell was refused, at the desk, in the portal and
  by phone: about $7.3k lost. On paper the limit acts per order. Some names
  answer "No Opening Trades" or "closing only"; a one-share what-if order finds
  these. (`MEM/compiled-warrior-live-desk-and-ross-matching-traps.md`)
- **A login on the live username elsewhere cuts the paper login's data** with
  no alert. The scanner returned no rows for about 27 minutes.
- **Stops gap.** 10c stops filled near −24c on the 2025–26 recordings; 71 real
  stop exits were about 2.5c a share worse than the print. Stops often sit
  inside the spread on thin names.
- **Small caps print mostly odd lots**, which must not set the high, the low or
  the last price. One-share prints once set off a stop that sold 4,700 shares.
- **IBKR has no full-market list.** Its scanner is a ranking of the moment; its
  free news carries almost no small-cap catalysts.

### Market facts

- **Spread follows dollars traded, not price** (measured, 2025):

  | Dollars traded so far | Spread |
  |---|---|
  | under $0.5M | 2.72% |
  | $0.5–2M | 1.63% |
  | $2–5M | 1.05% |
  | $5–20M | 0.70% |
  | $20–100M | 0.50% |
  | over $100M | 0.44% |

  A round trip on a $1–20 scan name cost about 1.5% with fees.
- **The first minute a stock meets a +10%/volume scan is followed, on average,
  by a fall, before costs.** 15,273 events, 2025; all 30 exits negative gross.
- **The median gapper fades from the open** (+2.7% to +2.9% for a short, 58%),
  **but the mean is about zero.** The day's high is a median 8.8% over the open,
  +39% at the 90th percentile, +156% at the 99th. 3,661 gappers, 169 days.
  45% trade 10% above the open later that day.
- **Opening-range breakouts on gappers** made +0.33% and +0.02% gross on the two
  halves of 2025 against a 0.92% cost.
- **Gainers on at least twice their volume fall over the following days**
  (measured, 66,439 events, 2016–2025, delisted names included, both halves).
  50%+ gainers: +4–5% for a short after one session, +9–10% after five. 2% of
  them more than double against the short in five sessions; one went 17x.
- **Reverse splits** drift down over 20 sessions (+6% to +10% for a short).
- **Ross's stocks against the day's other movers** (326 days, 2025–26): first
  alert at a median 07:26 against 09:31; float 3.6M against 13.9M; the same
  price; day's high +108% over the prior close against +16%. The stock with the
  most dollars traded by 09:30 is his on 40% of days (a random mover: 1.5%).
  News does not separate his picks from the rest. A former runner does, weakly.
- **He trades before the bell now:** 85% of his 2025–26 entries, 61% between
  07:00 and 08:29 ET. In 2017–19 it was 09:30–11:00.
- **Around his buys:** the price is +9.9c at 60 s and back to +2.4c at 300 s.
  Buying 2 s before his print made +11c; 0.25 s after it, +0.4c.
- **The count of small-cap runners in a day is unrelated to the indexes**
  (correlation 0.07 with SPY).

### Ross's method as tested

His rules, sourced in `W/docs/ross-rules.md`: $1–20, up 10%, relative volume 5,
a catalyst, float under 20M; pullback, flag and round-number breaks; 10c stops,
+10–15c first target, sell most, trail the rest; scale in; stop after three
losers.

- **Entries.** On a fixed +10c/−10c bracket his entries won 65% and the desk's
  own 64%. His entries are not better.
- **Selection.** His own 2017 picks fail his stated pillars. The same plan won
  65–71% of trades on his stocks and 41–49% on the scanner's others: "his stock
  choice is the edge", and it is not recoverable from tape, news or filings.
- **Exits.** His: 84% won, +14.8c a share, out in a median 62 s, sold in pieces.
  With every later print known, the best price-path rule made +7.3c; trailing
  stops −0.3c to +2.0c; a model trained on the tape −0.5c on held-out trades.
  The depth book added nothing.
- **Adds.** Trades he added to made $341; trades he did not, −$145. No tape
  condition marks which he adds to; an add rule lost $16–34 a trade.
- **10c stops.** On his own entries a 10c stop took out 65% of them, 179 of
  which he won.
- **The rules as a system.** Run cold on his 2017 challenge days: 3 of 24 at
  80% of his result, −$29,117 overall. On 2023–2025 gappers: −104R over 3,713
  trades.

### Dead ends

Each was tried at size and failed; none needs rediscovering as a rule.

- Long at the first scan minute (1,350 tries).
- Opening-range breakout in every form: on gappers, held to the close, held to
  the closing auction, the published Zarattini version (which charges no
  spread), in the 2026 desk (−1.59R).
- Fading the gap at the open, with no stop or with a 10%, 20% or 30% stop.
- Buying gainers in the closing auction for the next open: passed one half of
  the year and failed the other.
- Every mechanical version of his entries, exits, adds, size caps, trade-count
  caps and "fewer, better trades" filters. Each filter cut winners with losers.
- Run-up and "no chase" gates: the winners ran further than the losers.
- Training models on labels a replay cannot reproduce.

### What survived, and why none of it is a method

- **Shorting big gainers for days** holds before borrow costs, on both halves.
  As an account it nearly emptied a $30,000 book in drawdown ($27,904) and lost
  $26,000 on one $1,500 position. Whether the shares could be borrowed was never
  measured.
- **Shorting reverse splits for 20 sessions** passed; never costed.
- **Moves with no filing reverse; moves with one do not continue.** A partial
  read of 2016–18 only. The full run never finished.
- **The stock with the most dollars** was the one consistent selection signal.

### Process lessons

These apply to anyone, model or person, testing an idea in a sandbox.

- **A day you fitted is in-sample.** Twenty-two settings made twelve days pass;
  the thirteenth, never fitted, failed cold.
- **Count the tries.** 2,380 tries at this pass line yield one or two passes by
  chance. Set the pass line before the run.
- **The test universe is a hindsight trap.** A scanner list replayed from the
  bell turned −55% into +70%.
- **Simulated fills flatter.** One balance fell from $49,817 to $21,699 as the
  fill rule was made honest. A replay made +$5,834 where the real desk, on the
  same days, lost $981.
- **Price at the bid and ask you would trade**, not the last print.
- **Report the distribution.** One total hid that the best five trades made
  +611c and the other 78 made −220c.
- **Check the instrument before the idea.** On the first four challenge days
  every large step was the replay being wrong, while fifteen rule hypotheses
  did nothing.

## What misleads out of context

- Anything from the 2017 simulator: a different market, kinder fills, mostly his
  own stocks.
- The short-side survivors: borrow unmeasured, and a tail that ends accounts.
- "Gappers fade": a median. Shorting the open has no edge.
- Ross's rules presented as a proven method: measured as rules, they failed.
- Paper-account behaviour presented as how IBKR behaves live: the pre-market
  stop, the unfilled limits and the per-order microcap limit were never
  measured on a live account.
- Figures from published abstracts: before costs, mostly large caps.
