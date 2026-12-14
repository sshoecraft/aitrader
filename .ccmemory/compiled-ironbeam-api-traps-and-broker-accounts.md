---
name: compiled-ironbeam-api-traps-and-broker-accounts
description: Ironbeam API v2/v3 traps, demo data, billing terms; owner broker-account state (IBKR kept, TradeStation dropped); smallcaps trader on Codex
metadata:
  type: project
tags: [compiled, ironbeam, brokers, v3, owner, smallcaps]
---

# Ironbeam API, accounts and owner broker decisions

Central topic: the Ironbeam futures broker (v2/v3 API behaviour, demo data, billing, sign-in traps) plus the owner's broker-account state. The last section (small-cap trader on Codex) is a loose tail item.

## Deployments and hosts
Observed 2026-11-20 (`ironbeam-v3-host-is-demo-live-is-v2-only`):
- v3 lives on its own host: `https://api.ironbeamapi.com/v3/reference/versionInfo` answers major 3, current. `live.ironbeamapi.com` and `demo.ironbeamapi.com` return 404 for every `/v3/...` path and serve v2 only, which is what our backend uses.
- The v3 host is demo: the demo API key logged in first try at `api.ironbeamapi.com/v3/auth/login`, body `{"apikey": ...}`, no username. It showed trader/account DEMO-ACCOUNT with $49,985. The v3 guide says "A key logs in only on the deployment for its environment".
- Oddity: `/v3/simulated/cashReport` answered 403, which the guide lists as what a live deployment answers. May need parameters or integrator permission.
- No live v3 host found. Guide says some brokers run dedicated deployments named in onboarding; ask the Ironbeam rep (Martin).
- v3 fixes the bracket-leg problem (one `orderId`, leg cancelled by role, modify keeps id), but while live is v2-only a v3 backend can't trade live and the live (clyde) backend still needs the v2 fix.
- Don't test the live key against `api.ironbeamapi.com` (quarantine risk). Re-check `versionInfo` on the live host before assuming this holds. v3 docs saved in `docs/ironbeam-api-v3/`.

## v3 traps (2026-11-20, 2026-11-22) (`trap-ironbeam-v3-exits-offset-only-and-no-tick-size`)
Read from `docs/ironbeam-api-v3/openapi.json` and checked on demo.
- Bracket exits have no absolute price. STOP_LOSS and TAKE_PROFIT legs of an `ORDER` take only `priceOffset` from the entry's average fill. `limitPrice`/`stopPrice` on an enabled exit leg is a 400; `PUT /order/modify` on an exit also takes only `priceOffset`. Exit legs don't exist until the entry fills (only MAIN is listed). Absolute prices exist only on standalone `POSITION_STOP_LOSS` / `POSITION_TAKE_PROFIT`, which need an open position (flat account = 400). Backend 2.9.0 sends offsets from the entry price, then re-sends after the fill (`V3.anchor`).
- No tick size/value in v3: `/reference/securityDefinitions` returns exchSym, marketComplex, marketGroup, maturity, expirationTime, productDescription, securityType only. v3 mode reads them from v2's `/info/security/definitions` with the same login on the environment's v2 host. Fallback multiplier = `securityMargin` currentValue ÷ currentPrice (MES: 34832.5 / 6966.5 = 5.0).
- v3 demo account/trading side hangs while health says UP. 2026-11-20 after Friday close: `/account/positions`, `/account/fills`, `/reference/securityMargin` 504 after 30 s, with or without accountId; balances 0.1 s. 2026-11-22 ~8:50 PM CST, market OPEN: same via backend (`tests/ironbeam_demo.py --v3 --fill`): positions, margin (`preview_order`), `/order/updates`, `POST /order/place` all read-timed out at 30 s; sign-in, userInfo, balance, quotes (real-time), depth, definitions answered; bars 0 delivered. The two timed-out placements did NOT reach the account (v2 showed no orders/positions/fills). Still check over v2 after any v3 placement timeout. Not a closed-market artifact; don't plan on v3 demo for orders until a probe shows placement answering; re-run `tests/ironbeam_demo.py --v3 --read-only` / `--fill` first.
- A v3 `orderId` is v2's `strategyId`; a v3 `legId` is v2's orderId. Orders v2 placed show in v3 with role "???". Ironbeam allows 3 WebSockets per user.

## v2 bracket-leg cancel recreates the bracket (`trap-ironbeam-bracket-leg-cancel-recreates-bracket-under-new-ids`)
- Cancelling one exit (seen with take-profit) of a working bracket cancels the whole bracket; Ironbeam re-places entry and remaining exit under new order ids with new `strategyId` (old + 1), no field linking to old. The leg `DELETE` answers Cancelled.
- Without the fix the order book (ownership by id) reads them `mine: false`: `modify_order`/`cancel_order` refuse them, `cancel_my_orders` skips them, `close_position` leaves them working so they can open a new position after the close.
- Evidence 2026-11-20, demo DEMO-ACCOUNT, MES: `tests/ironbeam_demo.py` cancelled target, stop, entry, all Cancelled, yet a re-created entry with stop stayed working. `tests/ironbeam_bracket_leg_cancel.py` reproduced it twice: entry `…99748958`, target `…99748982`, stop `…99748988`; after target cancel `…99750464` (entry) and `…99750479` (stop) appeared. Raw `DELETE` cancels can take >3 s to apply.
- Fix (2.9.0): `adopt_replacements_v2` matches by `signature()` (exchSym, side, quantity, type, both prices), must be new and owned by nobody, recorded with `replaces`. `cancel_all_v2` cancels entries first then sweeps re-created orders up to 4 rounds. `tests/ironbeam_offline.py` checks the matcher against the real records.
- Unknown: whether a v2 modify of a bracket leg also re-creates the bracket; what a leg cancel does after entry filled. Run `tests/ironbeam_bracket_leg_cancel.py --modify` with market open (closed market only queues orders).

## Sign-in quarantine and network (`trap-ironbeam-refused-signin-retries-get-quarantined`)
- 2026-11-20 first live probe: live API key sent with the demo login's username from `secrets.toml [ironbeam]` gave `400: Invalid api key for this user`. Demo and live keys are separate, each tied to its own username (the account number).
- The stream thread retried the refused sign-in at 1, 2, 4 s; within seconds every request got `403: quarantined`; duration unknown.
- Fix: `Session.refused` latches a 400/401/403 sign-in refusal; later sign-ins raise without calling Ironbeam until process restart. `tests/ironbeam_live_readonly.py` also stops at a refused sign-in.
- Never retry a refused sign-in in a loop (hand, probe or code); wait after a quarantine; check username matches the environment's key before touching live.
- Clyde: `docker run` on the default bridge timed out TCP-connecting to `live.ironbeamapi.com:443` while the host connects in ~0.04 s. Use `--network host` for ad-hoc probes; the stack's `aitrader-broker` already uses host network.

## Demo market data (`ironbeam-demo-account-has-real-time-data`)
- Owner subscribed demo account **DEMO-ACCOUNT** to the $99/month real-time demo package (billed from account balance, applied by the rep). Evidence 2026-11-20 (`tests/ironbeam_demo.py`, v2): MESZ26 quote stamped ~2 s after broker server_time; before the package, demo data was 10 minutes delayed.
- 2026-11-22 ~8:55 PM CST, market open, v2 demo went empty: raw v2 REST `/market/quotes` 200 "No quotes found" after 10 s; `/market/depth` and `/info/security/status` empty lists; balance 0.2 s. v2 stream bars subscribe: `400: Can't subscribe to time bars`. Over the same login v3 (`api.ironbeamapi.com`) quotes and depth were real-time. v2 stream had sent `{'status': 3, 'message': 'Account RESET'}` at 2026-11-20 22:10 UTC after Friday close.
- Reading: v3 real-time on the same login argues the package is NOT gone; likelier v2 demo's own data service (separate deployments/feeds). Not ruled out: entitlements per deployment wiped by the reset. Unknown whether v3 demo serves real-time without the package. Question for rep: is v2 demo market data still supported and is the package attached to both deployments?
- Apply: empty v2 demo quote is Ironbeam's side (raw REST proved it); check v3 quote and ask the rep before touching the backend. Don't call the package "down". Older notes and `docs/ironbeam.md` describing delayed demo data were true only before the package.

## API pricing terms (2026-12-14) (`ironbeam-api-free-only-with-5-contracts-a-month`)
- Ironbeam support (pasted by owner): API, live and/or demo, is free for accounts that keep a minimum balance of $1,000 and trade at least 5 contracts per month. Months below get offered a **read-only** plan at $249/month for connectivity and account data.
- Unsettled (ask Ironbeam): whether demo contracts count; round turn = one contract or two; micros vs full-size; whether read-only plan is automatic or opt-in; whether API trading is cut off in a missed month.
- Consequence: the futures trader runs on the Ironbeam demo API; a live month under 5 contracts can leave demo API read-only or paid. Owner asked for 5 quick MES round trips on the live account: `tests/ironbeam_live_roundtrips.py` (live key via `--key-file`, explicit `--username`, signs in once, never retries). No live API key or username is stored on the Mac; only demo ones in secrets.toml.

## Owner broker accounts (2026-11-27) (`owner-broker-accounts-ibkr-kept-tradestation-dropped`)
- Correction of an earlier belief (from the 2026-11-04 remark in [[compiled-owner-feedback-trader-hands-off-and-ops-corrections]]) that the owner was draining/closing IBKR live. Owner: *"no i kept both the live and paper accounts for now ... i am not going with tradestation. ironbeam is fully funded with 10k and working with the demo account running on this node."*
- IBKR live and paper both stay open; paper Gateway on clyde (relay 192.168.1.166:4004, accepts the Mac). TradeStation dropped: don't propose it or count its backend as a deployment target. Ironbeam live funded $10,000. Ironbeam demo DEMO-ACCOUNT run by the Mac trader on API v3 since 2026-11-23.
- Under discussion: a second aitrader instance trading small-cap stocks 07:00-09:30 ET, tested locally on IBKR paper (Warrior used it before and is stopped).
- Never say IBKR is being closed or paper going away. Supersedes the "drain IBKR" line in the compiled article; its other IBKR facts (futures permission denied, no permission workarounds) stand.

## Loose tail: small-cap trader runs Codex (`owner-smallcaps-trader-runs-codex-not-opus`)
- Seen 2026-12-07: `smallcaps` container tmux runs Codex; image `smallcaps-codex:local`. Owner: "smallcaps is running codex because opus failed horribly." Opus record: -$284 (11/27), about -$608 (11/30), -$62 (12/01); every loss a breakout bought into a spike with stops inside the one-minute range.
- Futures trader unaffected (still Claude, Ironbeam demo). Codex keeps the same memory store: `~/.codex/config.toml` registers `[mcp_servers.ccmemory]` as `python -m cxenv.memory`; `~/smallcaps/.ccmemory/` holds Opus's notes (wake time, selection, stop distance).
- Don't call it "Opus" or assume Claude Code behaviour (hooks, `.claude/settings.json`, `CLAUDE.md`); check its Codex setup. Owner made the switch; don't revert or comment unasked. Related: [[feedback-smallcaps-is-not-primed-live-facts-go-in-tools]], [[trap-trader-memory-lives-in-home-ccmemory-not-claude-projects]].
