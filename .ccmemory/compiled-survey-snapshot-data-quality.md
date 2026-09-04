---
name: compiled-survey-snapshot-data-quality
description: History of the get_all_snapshots/survey CSV pipeline: screener removal, delayed_sip feed choice, and the recurring live-price-vs-stale-bar bug family.
metadata:
  type: project
tags: [compiled, snapshots, survey, get_all_snapshots, data-quality, alpaca, delayed_sip, rel_vol]
---

# Survey/snapshot CSV pipeline: from canned screeners to self-ranked whole-tape data, and its recurring staleness bugs

Central artifact: `get_all_snapshots`/`snapshot_type_to_csv` in `aitrader/mcp/broker_server.py`, which
dumps the whole tradeable universe to `snapshots_{asset}.csv` for the agent to rank itself
(`rank_instruments`). Every bug below is a variant of one failure mode: a "live" field (price/trade
timestamp) gets paired with a "bar" field (day_open/high/low/volume/prev_close) from the wrong session,
producing arithmetically-impossible or misleading rows that the agent (correctly) trusts at face value.

## Origin: screeners were the strategy in disguise (1.34.0, 2026-07-09)

atrader churned NVDA/AMD (buy→stop→rebuy→stop) on both the local vLLM model and opus — never a model
problem. Root cause: `get_top_movers` surfaced only penny/warrant pumps (vendor ranks by raw % without a
liquidity floor) and `get_most_actives` was near-static leveraged ETFs. Key fact: an LLM agent treats
whatever a list tool returns as the candidate universe and nothing else — a list tool's shape IS the
strategy, which violates the Hard Boundary (ranking by *quality* is forbidden as infra). Starved of real
candidates, the agent fell back to its own positions + web search and re-bought what it held.

Fix: removed `get_top_movers`/`get_most_actives` entirely, added `get_all_snapshots(asset_type)` — pulls
a raw snapshot for every tradeable name, writes it to CSV, returns only path/count/columns (not ~12k
rows). Ranks/filters nothing; the agent ranks the CSV itself in the sandbox. This is the ancestor of
every bug that follows, because a whole-universe CSV pull now has to get every row's session-provenance
right, at every wake, not just for a hand-picked list. See [[discovery-feed-get-all-snapshots]].

## Feed choice: real-time IEX (keyhole) vs delayed_sip (consolidated, free) (1.37.3)

Free Alpaca = real-time IEX only (~2-4% of consolidated volume; NVDA 2.9M IEX vs 70.9M consolidated).
This alone caused false "liquid" floors, false "already traded today," stale opening prints, and
mega-cap bias feeding the NVDA monoculture in [[discovery-feed-get-all-snapshots]]. Same free plan
includes full consolidated tape 15-min delayed (`feed=delayed_sip`). Split adopted: whole-tape SURVEY
CSVs use `delayed_sip` (breadth, can be stale by design); single-symbol live actions (`get_snapshot`,
entries, stops) stay on real-time `iex` (freshness before acting) — matches agent practice of "survey the
file, verify live before acting." `resolve_feed` silently falls back to the configured feed on
403/subscription errors. Crypto is unaffected (Alpaca is the only venue for it). See
[[survey-feed-delayed-sip]]. A related pre-existing quirk, predating the delayed_sip switch: in
pre-market, a position's own `current_price` (from the broker) is FRESHER than `get_snapshot.latestTrade`
(which sticks at the prior regular close, since IEX has thin/no extended-hours prints) — never re-mark a
position from the snapshot in pre/post-market. Also: simple stop orders only arm during the regular
session; a pre-market gap through a stop is not a bug, it's arming semantics. See
[[premarket-mark-vs-snapshot-and-stop-arming]].

## Failure family: live price paired with the wrong session's bar

Four independent instances of the same defect shape, found and fixed in sequence:

1. **Stale `latestTrade` on thin pairs (1.36.1).** Alpaca crypto pairs that rarely trade carry a
   `latestTrade` that's months old while `dailyBar`/`prevDailyBar` are current — inverted from every case
   below (trade OLDER than bar, not newer). Produced LTC/BTC "+1175% pct_1d" that atrader's gemma model
   read at face value without questioning plausibility (opus likely would have flagged it — infra owes
   the agent true facts). Fix: if `latestTrade.t` date-prefix < `dailyBar.t` date-prefix, price falls
   back to `dailyBar.c`. See [[snapshots-stale-latesttrade-guard]].

2. **`dailyBar` not yet rolled to today (1.48.1).** Alpaca's `dailyBar` rolls on a symbol's first
   *consolidated* print of the new session, not at the bell — so a CSV written ~2 min post-open pairs a
   live `latestTrade` against the PRIOR session's `dailyBar`/`prevDailyBar`. Near-missed a fabricated
   "tanker breakout" order (a real fundamental made the fabrication read as confirmation). Measured on
   12,914 rows: `price > day_high` 6.2%, `range_pos` outside [0,1] 14.3%. `rank_instruments(fresh_only=True)`
   did not catch it because `last_trade_ts` tracks the trade's own date correctly — it's the OTHER
   columns (day_open/high/low/volume, prev_close) that lacked that discipline. Fix: compare the bar's own
   timestamp to today's date once per row; if not rolled, blank `day_o/h/l/dvol` and use `dailyBar.c` (not
   `prevDailyBar.c`) as `prev_close`. Every derived column (`day_notional`, `rel_vol`, `pct_intraday`,
   `gap_pct`, `range_pos`) already blanks itself once the inputs are `None`. Confirmed same latent bug
   applies to MYSE (same row-builder); IBKR unaffected differently (its `dailyBar.t` isn't a bar date and
   already reuses the same `close` for both bar fields). See [[snapshot-csv-stale-dailybar-rollover-fix]].

3. **Vendor same-session aggregation lag (1.48.2).** After (2)'s fix, residual `day_high`/`day_low`
   violations dropped 14.3%→3.83% but didn't reach zero. Not a session mismatch — `bar_is_today` was
   already correctly True; the vendor's own `dailyBar` aggregate lags the very latest tick by seconds,
   worst on thin/leveraged/preferred names. Fix: once `bar_is_today`, widen `day_high`/`day_low` to
   include the current `price` if the print is outside the bar's stated range (a print that happened
   today IS proof of today's true range). Verified 0.00% corrupt on the full 12,939-row universe
   afterward. See [[snapshot-csv-bounds-widen-aggregation-lag]].

4. **`delayed_sip`'s bar rolls ~15 min late (1.50.0).** Because the survey feed is intentionally 15-min
   delayed, `bar_is_today` (from fix 2) is False for the ENTIRE universe through every pre-market survey
   and for the first ~15 min of the session — measured 12,968/12,968 stock rows blank on `day_volume` at
   one point, only 47.5% rolled 17 min after the open. This is correct behavior per (2), not a bug — but
   it left the agent with only `pct_1d` to judge tradeability by pre-market, and it invented a proxy:
   "sub-penny = uninvestable" (GATE-rejected EOSER +86.6% as such). The proxy was backwards: EOSER
   ($0.0425) had traded $2.2M the prior session; XOCT ($39.71) had traded only $36.8k. Lesson: when the
   agent invents a crude proxy rule, look for the missing FACT before "fixing" its reasoning — heuristics
   are downstream of data. Fix: new `prev_volume`/`prev_notional` columns = the completed prior session's
   volume/dollars traded, read off whichever bar IS the previous session's (mirrors how `prev_close`
   already resolves) — never blank pre-market, because that session is genuinely over. Explicitly
   rejected fixes: buying a paid feed (no today-bar exists pre-market on ANY feed, at any price — the
   session hasn't started); falling back `min_volume` to `prev_volume` (would make the floor's basis
   drift with the clock, making the agent's journaled floor ambiguous); reading IEX for liquidity
   questions (a ~1-6% keyhole — always pass `feed='delayed_sip'` for volume). See
   [[survey-prev-session-liquidity-columns]].

## Derived columns added for the agent, not fixes (infra = arithmetic on facts, per Hard Boundary §2)

- **`day_range_pct`** = (day_high − day_low)/price × 100 (1.49.5). Origin: itrader self-diagnosed, in a
  live Q&A, that ranking the universe by raw `pct_1d` structurally favors low-priced names (a $4 stock
  physically posts bigger % moves than a $300 one on the same dollar move) — this blinded it to MPC for
  five cycles. The fix is a cheap always-on column, not a cognition change: `rank_instruments(by=...)`
  already accepted any snapshot column dynamically, so this only removes the need to hand-derive it every
  cycle. Blanks under the same not-yet-rolled rule as everything else. See
  [[snapshot-day-range-pct-column]].
- **`prev_volume`/`prev_notional`** — see item 4 above.

## Unresolved: `rel_vol` denominator mismatch (2026-07-20)

trader (/src/trader) and atrader both flagged "extremely low volume" ~1.5-2.5h into a session on the same
day — looked like a shared data outage across two independent codebases but wasn't. Verified against
Yahoo: survey volume numbers were correct (100-102% match) in both systems. The actual bug: both divide
TODAY-SO-FAR volume by a FULL prior session's volume (atrader: `rel_vol = dvol / prev_v` at
`broker_server.py:756`; trader: today-so-far ÷ 20-day full-day average with a hard 0.3x reject gate). At
21-24% of the session elapsed, a normal stock reads 0.16-0.34x — trader's 0.3x gate therefore rejects
nearly the whole universe every morning until midday, a clock artifact, not a liquidity fact. Aggravated
that day by the denominator being the July monthly OPEX Friday (highest-volume day of the month, SPY
+35% over a normal day). Proposed fix direction (not yet implemented): add `session_elapsed_pct` to the
survey CSV, or a time-of-day-normalized `rel_vol_tod` (today-so-far ÷ prior day's volume through the same
clock time) — explicitly do NOT fix by relocating trader's 0.3x threshold, since that just moves the
artifact. Two bugs found en route, both separate: IBKR's `dailyBar.v` returns nonsense magnitudes (1.4e13
for SPY) and `prevDailyBar.v` is always 0 — unfixed, IBKR-sourced volume is currently unusable; and the
dashboard's `/snapshot/{symbol}` endpoint reads `alpaca_data_feed` (IEX, ~3% of tape) rather than the
survey's `alpaca_survey_feed` (delayed_sip) — reading volume off the dashboard will always look
catastrophically low and is not evidence of a feed problem. See
[[volume-ratio-partial-vs-full-session-denominator]].
