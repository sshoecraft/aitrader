# Universe stats — the horizons the survey never had

`aitrader/universe_stats.py` · `bin/aitrader-universe` ·
`systemd/aitrader-universe.{service,timer}`

## Why it exists

Every column in the survey CSV described **one session**: today's move, today's
volume, today's range, the gap. Nothing reached further back. So the only question
the survey could ever ask was *"what jumped today"* — and on ~13,000 names that
answer is always won by arithmetic, not by anything tradeable:

```
FFAI +9383%   TRIB +2761%   DBGI +2738%      (reverse-split reprices)
```

Measured across itrader's journal: the survey produced an actionable verdict in
**26 of 312 rows — 8.3%**. The agent noticed on day 23 of its life, wrote in its
own notes that the survey is *"not a search for the trade… noise-detection, not
idea-generation"*, and routed idea generation to news instead. News returns what
you ask it about. Three weeks in one sector followed.

This module supplies the missing horizons so the universe survey can surface a
real name again.

## What it computes

| column | fact |
|---|---|
| `ret1 ret5 ret20 ret63 ret252` | % return over that many **completed sessions** |
| `atr_pct` | Wilder ATR(14) as % of price — realized volatility |
| `pos52` | position in the 52-week range (0 = low, 100 = high) |
| `dd52` | % below the 52-week high |
| `sector` `industry` | the vendor's factual classification |

## The boundary (CLAUDE.md §2)

A 20-day return is **no more an opinion than a 1-day return**, and a realized
volatility is a statistical description, not a recommendation. These are the same
class of raw market fact already in the CSV, over longer windows.

What would cross the line, and is deliberately absent: combining them into a
score, a rank, an "opportunity", a quality grade or a confidence number; or
filtering the universe by any of them. The module **emits columns**.
`rank_instruments` sorts by them exactly as it already sorts by `pct_1d`. Which
column matters, which direction, what floor, and what to do about the answer stay
the agent's alone. *The moment code decides which of these facts is the good one,
it has rebuilt the screener this project exists to not have.*

## Corporate actions

Returns come from **split-adjusted** bars (`adjustment="split"`). An unadjusted
series turns a 1-for-20 reverse split into a +1900% "return" — precisely the
garbage that wins the single-session ranking every day. This is a correctness
requirement, not a preference. Drivers without an `adjustment` parameter (IBKR)
already return adjusted bars; the argument is passed only where it is accepted.

## Honesty rules

- A horizon with insufficient history returns **blank, not a number**. A 20-day
  return computed from 6 bars is not a 20-day return.
- `pos52`/`dd52` require a full 252-session window. A newly listed name has no
  annual range; reporting one off four months would be the same error.
- `bars_used` and `last_bar_date` are stored so an empty cell is explicable.

## Operational notes

- **Separate DB** (`universe.db`) — a derived cache, droppable and fully
  rebuildable from the broker, so it never belongs in `journal.db`.
- **Daily timer, post-close** (02:30 UTC), `Persistent=true`. These values change
  only when a session completes, and the pull is far too heavy for a wake.
  Weekends included so horizons are present for the Sunday-evening reopen.
- **Batched** (200 symbols/request): peak memory is bounded by the batch, not the
  universe. A batch that raises is counted and skipped — partial breadth beats
  none.
- `TimeoutStartSec=7200`: a whole-universe pull is long and rate-limited, and a
  half-finished pass leaves half the tape without horizons.

## Join

`snapshot_type_to_csv` left-joins the stats onto each row and appends the columns
only when the store is populated, so a node that has never run the job is
unaffected. A symbol with no row carries blanks — exactly like an untraded name
today. A failure to load is swallowed: breadth is additive, never fatal to the
survey.

## Verification

The arithmetic was checked against an independent scan over the same real daily
bars (56 cross-asset ETFs, 7,840 rows): **28 figures across 7 instruments matched
exactly** (ret5, ret20, atr_pct, pos52).

The pull itself was NOT verified at deploy, whatever the earlier text here said.
The runner built its router as `BrokerRouter(settings())` — a Settings object
where the router wants a broker — and failed every night from its first run with
`'Settings' object has no attribute 'get_available_types'`. Because the join is
additive, nothing downstream noticed: the survey CSV simply never carried the
columns, while the constitution kept offering `ret20 / pos52 / atr_pct / sector`
to the agent as lenses. Six weeks. The tell was a `universe.db` of 16 KB with an
mtime of its creation day. Fixed in 1.70.1: the runner now takes its broker from
the same factory the MCP server uses (`aitrader.mcp.broker_server.broker`), and
`tests/installer_coverage.py` refuses a `bin/` script that constructs a
`BrokerRouter` by hand.

Behind it sat a second defect that the first had hidden: `refresh_type` keyed
rows by `str(asset_type)` — `"AssetType.STOCK"` for the enum the runner passes —
while the join asks for `"stock"`. A populated store would still have joined
nothing. `type_key()` stores the enum's value; `tests/universe_stats_store.py`
drives the refresh into an in-memory store and reads it back the survey's way.
Verify a node with:

    ls -la ~/.local/state/aitrader/universe.db          # mtime = last night
    head -1 ~/.local/state/aitrader/snapshots_stock.csv  # carries ret20 ... industry

## Open work

- Once the columns are live and verified, relax step 3(c)'s **fixed lens string**
  to "a floored multi-lens call with lenses of your choosing". That mandate is a
  prosthetic for a thin column set; it should retire when the set is no longer
  thin — but **not before**, or it re-opens `rank-instruments-lenses-and-forced-floor`.
- Sector aggregates (a whole complex's return) would let the tape name the group
  the agent currently gets only from news.
