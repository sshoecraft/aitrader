---
name: alpaca-two-accounts-sip-entitlement
description: There are TWO Alpaca accounts, not one: aitrader (atrader+itrader, shared key) is Algo Trader Plus/real-time SIP; /src/trader is a different key, fre…
metadata:
  type: project
tags: [alpaca, sip, iex, delayed_sip, data-feed, entitlement, trader, 1.57.1, 5.8.0]
---

## The correction: TWO accounts, not one

`alpaca-data-feed-iex-default` says "Both nodes share ONE Alpaca account
(identical keys)." True — but only of **atrader + itrader**. `/src/trader` uses a
**different Alpaca key on a different plan**, and that difference is now
load-bearing. Verified 2026-07-27 by sha256 fingerprint (never print the keys):

| user | key | plan | sip |
|---|---|---|---|
| atrader | `PKZ7…RPCJ` (sha8 `3de262aa`) | **Algo Trader Plus** | ✅ real-time |
| itrader | `PKZ7…RPCJ` (sha8 `3de262aa`) | same account as atrader | ✅ real-time |
| trader  | `PKVA…6PE2` (sha8 `70a69940`) | **free/basic** | ❌ 403 |

An in-flight edit pinned `feed=DataFeed.SIP` in `/src/trader` on the assumption
of one shared account. It would have **403'd every snapshot call**. Caught only
because the fix was measured against trader's own key before shipping. Never
generalize an Alpaca entitlement across the two trees.

## Measured feed behaviour (2026-07-27, both accounts, AAPL prior-session volume)

| feed | volume | latest-trade age | aitrader acct | trader acct |
|---|---|---|---|---|
| `iex` | 1,772,167 | 0.0 min | ✅ | ✅ |
| `sip` | 47,696,046 | 0.0 min | ✅ | ❌ 403 |
| `delayed_sip` | 47,696,046 | **exactly** 15.0 min | ✅ | ✅ |

IEX is a **26.9x under-report** (NVDA 26.0x, SPY 29.3x) — the ~4% keyhole, not
the ~2.5% figure in older notes.

## Entitlement fails SILENTLY — always measure

Three distinct silent modes, all observed on these accounts:
1. SIP **snapshots** 403 loudly, but SIP **bars** return ~15-min-stale data with
   **no error** (the 1.20.1 bug).
2. This account has been seen returning **IEX's numbers under `feed=sip`**
   rather than erroring (`survey-prev-session-liquidity-columns`).
3. `AlpacaBroker.resolve_feed` in aitrader **swallows a 403 and falls back**, so
   testing through it masks exactly what you are testing.

Harness: **`/src/aitrader/tests/feed_entitlement.py`** — calls the SDK directly
(bypassing resolve_feed), compares all three feeds, and fails the
silent-fallback case (identical prev_volume across iex/sip). Run it per account:
`sudo -u atrader env PYTHONPATH=/src/aitrader python3 tests/feed_entitlement.py`.
Passwordless sudo to atrader/itrader/trader works from the `steve` account;
their `~/.config` is NOT readable directly.

## What each tree now does

**aitrader 1.57.1** — real-time SIP dominates both old feeds, so the split
collapsed: `alpaca_data_feed` iex→**sip**, `alpaca_survey_feed` delayed_sip→**sip**.
Neither node pins these in `~/.config/aitrader/settings.toml` (checked), so the
repo defaults take effect on install. Also retires the 1.50.0 trap where
delayed_sip's `dailyBar` didn't roll to today until ~15 min into the session.
Pre-market blankness is unchanged and correct.

**trader 5.8.0** — free tier, so the split is REQUIRED and became config
(`trader/settings.py`, new `alpaca.*` namespace):
- `alpaca.data_feed` = `iex` — the PRICE feed, must stay real-time (% since
  open, entry limits, sizing).
- `alpaca.survey_feed` = `delayed_sip` — the VOLUME/BREADTH feed; prior-day
  volume is a completed static fact, so 15-min lag costs nothing.

New `AlpacaBroker.resolve_feed()` (explicit arg → instance `data_feed` →
setting → IEX) + `feed=` on both snapshot methods + `data_feed=None` ctor param
so the 3 construction sites are untouched. `get_stock_bars` stays pinned to SIP
deliberately (needs full-session coverage; completed historical sessions are
where free-tier SIP still works). `trader/data/fetchers/alpaca.py` already
pinned SIP at both call sites — only the broker snapshot path was ever wrong.

## The original bug, for the record

Both trader snapshot methods built `StockSnapshotRequest` with **no `feed=`**, so
the server default (IEX) applied while `get_stock_bars` was on SIP — one adapter
reporting two markets. Presented as "movers filters everything out": the $50M
dollar-volume floor was being applied to ~4% of real volume. But the blast radius
was wider — `latestTrade.p` (price behind % since open, entry, sizing) and
`dailyBar.o` (the open the ranking is measured from) were also IEX-only. Movers
wasn't just over-filtering, it was ranking and sizing off the wrong tape.

**Do NOT lower `movers.min_dollar_volume` to compensate** — against real volume it
behaves as designed. Two agents in a row proposed zeroing it; both were treating
the symptom.

## Still open

Nothing yet **passes** `alpaca.survey_feed` — movers/bandwagon liquidity filters
must request it at their call sites, or trader's account needs the same upgrade
(then set both keys to `sip` and the split disappears). Until then the broker can
serve the real number but the scans still ask for the default.

Related: [[alpaca-data-feed-iex-default]], [[survey-feed-delayed-sip]],
[[survey-prev-session-liquidity-columns]], [[crypto-volume-venue-only]],
[[deploys-are-owner-run]].
