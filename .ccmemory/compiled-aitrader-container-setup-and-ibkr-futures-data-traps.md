---
name: compiled-aitrader-container-setup-and-ibkr-futures-data-traps
description: Assorted: aitrader container bring-up traps, clyde/Mac topology, IBKR paper market-data device rule, itrader retirement, IBKR futures data traps.
metadata:
  type: project
tags: [compiled, ibkr, futures, container, claude-code, trap, clyde, topology]
---

# aitrader container bring-up, stack location, and IBKR data traps

Assorted group (no single topic): (A) bringing up the unattended trader container, (B) where the stack lives (clyde vs Mac) and the retired itrader experiment, (C) IBKR data/futures traps that distorted the agent's view of the market.

## A. Container bring-up traps

### ccenv install `cp -R` fallback nests on Linux — `trap-ccenv-install-cp-fallback-nests-on-linux`
- ccenv `install.sh` `pip_install_local` stages each package into a mktemp dir with `rsync -a src/ stage/`, or without rsync `cp -R "$src"/ "$stage"/`.
- macOS (BSD cp): trailing slash copies contents. Linux GNU cp copies the directory itself (`stage/ccenvmcp/…`). pip then fails: "Directory '/tmp/ccenv-ccenvmcp.XXXX' is not installable. Neither 'setup.py' nor 'pyproject.toml' found." and `set -e` ends the install at the first package.
- Hit 2026-10-04 in the aitrader container (python:3.12-slim has no rsync); confirmed `cp -R /opt/ccenv/ccenvmcp/ $stage/` left `$stage/ccenvmcp`.
- Apply: any Linux image running the ccenv installer needs rsync (aitrader Dockerfile installs it). Real fix is in ccenv: `cp -R "$src"/. "$stage"/` — owner's call (needs a ccenv commit). Related: [[feedback-trader-environment-includes-ccenv]].

### Claude Code does not persist folder trust for a home directory — `trap-claude-trust-not-saved-for-home-directory`
- Seen 2026-10-04 (Claude Code 2.1.289) on the `aitrader` container, working dir `/home/aitrader`. Trust accepted interactively reappeared on next start; `~/.claude.json` `projects["/home/aitrader"].hasTrustDialogAccepted: false`. Setting it `true` by hand (container stopped) skipped the screen and stayed true: accepting is not persisted, a pre-set flag is honored.
- Matters: an unattended agent hangs at that screen every start AND every ccloop relay (each relay = new claude session).
- Apply: the launcher sets `hasTrustDialogAccepted` for the working dir (and `hasCompletedOnboarding`) in `~/.claude.json` before claude starts — `docker/agent-run` does it every start. Verified by resetting to false and restarting.

### Onboarding ignores a valid credentials file — `trap-claude-onboarding-ignores-credentials-file`
- Fresh home with a valid readable `~/.claude/.credentials.json` still runs onboarding: theme, then "Select login method"; choosing subscription starts a NEW browser OAuth sign-in (URL + paste code), which would replace the deliberately copied login.
- The file was fine (Claude Code had already fetched the profile into `~/.claude.json` `oauthAccount`). Only `"hasCompletedOnboarding": true` was missing.
- Apply: stop container, add that key to `~/.claude.json`, start; goes straight to folder trust and bypass-permissions screens, each answered once. Seen 2026-10-04, Claude Code 2.1.289.

## B. Stack location, deployment topology, and retired experiment

### Current topology — `aitrader-mac-deployment-frozen-clyde-is-live`
**clyde (live):**
- `~/trading` compose stack: ib-gateway in `TRADING_MODE=both` (live and paper), aitrader-broker/api/ui, and aitrader in the `trader` profile.
- Home `~/aitrader`, system prompt `~/aitrader/system-prompt.md`, config `~/.config/aitrader`. The live account is shared with no other program.

**Mac (paper test bed):**
- The owner said early on 2026-10-29 that the Mac was a dead end. Later that day they had it brought onto 2.2.x as the paper test bed for the order path, which clyde can't test because it trades live money.
- `~/trading` (Colima `ib`, all host network) runs warrior, aitrader-broker/api/ui and aitrader, built from `/src/aitrader` through the `~/src/aitrader` symlink.
- The broker reaches clyde's paper relay `192.168.1.166:4004` (broker.toml), trader 30 / dashboard 80. warrior shares the paper account (DUQ124417) on 17/18.
- The Mac runs no Gateway (see C-0 below).
- The Mac's trader home keeps its own `CLAUDE.md`, `scripts/` and `.ccmemory`. Those are the owner's; leave them.
- Don't assume a change made on one is deployed on the other: each builds its own image from the same NFS tree.

### Trading stack and gateway (historical Mac layout) — `reference-trading-stack-and-gateway-location`
- SUPERSEDED 2026-10-29: the Mac runs no IB Gateway any more. Both Gateways (live and paper) run on clyde in one ib-gateway container (`TRADING_MODE=both`), and the Mac's desks reach the paper one at `192.168.1.166:4004`. What follows described the Mac's own Gateway.
- The project is `~/src/ib-gateway` (gnzsnz image, IBC + Xvfb). The Mac copy ran in Colima profile `ib`, docker context `colima-ib`. One session per IBKR login: the old native gateway (`~/Library/LaunchAgents/local.ibc-gateway.plist`, `~/ibc`) must stay unloaded.
- Paper login `anrcxp584` (account DUQ124417). warrior trades small-cap stocks in the same account on clients 17/18.
- `~/trading/docker-compose.yml` on the Mac: warrior, aitrader-broker, aitrader-api, aitrader-ui and `aitrader` (the trader; tmux session `aitrader`, attach `docker --context colima-ib exec -it aitrader tmux attach -t aitrader`), all on host network, built from `~/src/aitrader/Dockerfile` (`docs/docker.md`).
- The container is named `aitrader` by the owner's choice, never `aitrader-agent`. It mounts `~/aitrader` as its home AND working dir, so no Mac-side Claude session may run in `~/aitrader`, and nothing but the trader's own files belongs there.
- Before saying "the gateway is down", look in `~/src/ib-gateway` and `~/trading` on clyde, not this project. A session that didn't once misdiagnosed a missing native gateway as an outage. Related: [[feedback-opus-is-the-trader-never-a-strategy-script]].

### itrader (opus) experiment retired — `itrader-opus-experiment-retired`
- 2026-09-25 owner shut itrader down on clyde for good: "opus was never able to make money trading" with the current method. Deliberate, not an outage.
- Every itrader user unit `disable --now`'d: aitrader, aitrader-api, aitrader-ui, ibgateway, ibgateway-ready, and all 10 timers (reports, snapshot, thesis-check, cycle-ledger, memory, audit, universe).
- Paper account DUQ124417 flattened before stop (equity ~ $44.3k). Equities closed after hours with limit orders because `close_position`'s market order was rejected (Error 10311, direct-route precaution). Last 80 ONON left as a DAY outside-RTH limit at 29.40 (ref `shutdown-flatten-ONON-2`) with gateway already stopped; fill unconfirmed. Code, journal.db, ~/.local installs left in place.
- Apply: don't treat silence/missing reports/dead gateway as outage; don't restart unless owner asks (earlier temporary stop: `itrader-aug22-shutdown-was-deliberate`). Owner may revisit with an ALPACA paper account, possibly a different method; don't assume ccloop/constitution carries over. If resumed use `enable --now`, not `start` (`itrader-aitrader-service-was-disabled-not-enabled-at-boot`). atrader (local vLLM) is separate, untouched.

## C. IBKR data and futures traps

### C-0. Paper market data needs the same device as live — `trap-ibkr-paper-market-data-needs-same-device-as-live`
- A paper username has no market-data subscriptions of its own and borrows the live username's. IBKR serves them to a paper session only when it runs on the same device as the live session. Once clyde's Gateway logged in live (2026-10-29), the Mac's paper Gateway got: quotes 10197 "No market data during competing live session"; bars 162 "Trading TWS session is connected from a different IP address". Orders still worked. An aitrader on that paper Gateway would have traded blind.
- Fix, verified 2026-10-29: clyde's ib-gateway runs `IB_TRADING_MODE=both` (gnzsnz image dual mode). One container holds the live Gateway (4001, relay 4003) and the paper one (4002, relay 4004). The paper relay listens on `192.168.1.166:4004` with socat `range=192.168.1.193/32` (the Mac only). The Mac's `broker.toml` and warrior's `[ibkr]` point at it. After the switch the paper account quoted MES and served bars.
- Traps on the way: (1) no second Gateway container on clyde's host network — the image's `run.sh` hardcodes Xvfb `:1`, whose abstract socket is per network namespace; dual mode avoids it. (2) socat rejects `range=a.b.c.d/32` on `TCP-LISTEN` ("unspecified address family"); needs `TCP4-LISTEN`. (3) Restart the paper relay alone inside the container (kill its loop by pid, `docker exec -d` the script with `TRADING_MODE=paper API_PORT=4002 SOCAT_PORT=4004`); recreating the container forces a live 2FA tap. (4) One session per username: never start a Gateway on the Mac with the paper login; it knocks clyde's off.

### Snapshot burst throttle drops the tail — `trap-ibkr-snapshot-burst-throttle-drops-the-tail`
- Symptom: futures survey intermittently ~49 of 70 rows; missing roots always the TAIL of `futures.SPECS` (grains, softs, livestock, CME crypto, VIX). Standalone probes priced 70/70, so it was misread as market hours, a line cap, a dead connection; agent called it "sessions shut". All wrong.
- Cause (repro `tests/snapshot_repeat_probe.py`): in one process first call priced 70/70 in 23 s, every later call 44/70 in exactly 2.0 s. `ib_async` throttles ~45 req/s; `IBKRBroker.get_snapshots` fired all reqMktData, `asyncio.sleep(2)`, then read. With front months cached the burst went out at once; requests queued past the first second hadn't returned. A fresh probe hid it because ~20 s cold resolution drained the queue.
- Fix (1.77.5): wait until every ticker has `last` or `close`, poll every 0.25 s up to 2 s + 1 s per 20 contracts (15 s cap). Warm calls price 70/70 in 2.6–3.3 s. Snapshot result now reports `dropped` with reasons; read it before theorizing.
- A short survey hid a third of the futures board for weeks, feeding the crude fixation below.
- Apply: any IBKR burst of >~40 market-data/historical requests waits on data arrival, not a fixed sleep. Reproduce "intermittent" holes with REPEATED calls in ONE process.

### Raw %-move ranking crowns the most volatile complex — `trap-raw-pct-move-ranking-crowns-the-most-volatile-complex`
- Owner complained 9/22 and 9/23 the agent "will not get off MCL". Prose challenges failed; agent wrote its own note `four-lenses-on-seventy-contracts-is-not-a-futures-survey` and still traded only crude next night.
- Layer 1, survey (fixed 1.77.0): on live futures CSV the step 3(c) lens (pct_1d up/down, day_notional, rel_vol) had `day_notional` and `rel_vol` filled on 0 of 50 rows (IBKR gives no prior-day volume; futures dollars traded never computed) so it was top-3 by % move each way. Energy ATR 3–4% vs board median ~0.96%, so energy wins an ordinary day. No futures sector column. Survey dropped 20 roots (ag, VIX, CME crypto) silently. Fix added `sector`, `move_atr` (pct_1d/atr_pct), futures day_notional, `rank_instruments(per=...)`, `dropped` report, and constitution step 3(c2): SECTORS line plus a GATE row per sector leader.
- Layer 2, agent's own gate (1.77.1): after 1.77.0 all ten complexes surveyed and GATEd, every non-energy leader rejected as "X ATR < 1.0" — a threshold on TODAY's move present in the journal since at least 9/16, set by no note or rule; a habit. A one-day gate cannot see a multi-week trend. 1.77.1 requires a row blocked only by today's move to also write `ret20` · `pos52` — a confrontation, not a prescribed level.
- Apply: when the agent tunnel-visions, measure what its mandated calls return per type and read GATE rows for one repeated blocking reason. Fix empty/biased facts in infra; for a habit-gate require the evidence it ignores, never set a level or direction. Related: [[compiled-survey-rank-gate-pipeline]].

### get_bars serial pool timeout — `trap-ibkr-get-bars-serial-pool-timeout-batch-size`
- `IBKRBroker.get_bars` loops symbols serially; each costs make_contract/front-month resolution (volume quote on up to 4 months since 1.76.1) plus up to two 280-day HMDS windows, all inside one `@route_to("data_pool", timeout=120)`. On limit it raises `TimeoutError` for the ENTIRE list; partial results lost.
- 18 futures fit in 120 s; 70 did not. `aitrader-universe` stored 0/70; survey showed `atr_pct` blank on every futures root, which looked like "timer hasn't run".
- `universe_stats.refresh_type` swallowed the exception as bare "1 failed batches". First diagnosis ("timer hasn't run since SPECS grew") was stated to owner as fact without running the job; running it disproved it.
- Apply: batch callers — universe runner uses `BATCH_BY_TYPE = {"futures": 10}` (1.76.3). When a derived column is blank, run the producer (`aitrader-universe --asset-type <t>`) before concluding staleness. `tests/universe_futures_probe.py --per-symbol` names failing roots. Related: `universe-stats-never-ran-two-silent-defects`.

### Futures quoted in cents (priceMagnifier) — `trap-ibkr-futures-quoted-in-cents-price-magnifier`
- `ContractDetails.priceMagnifier` is 100 for ZC MZC ZS MZS ZW MZW ZL KC SB CT LE HE, 1 for every other root in `futures.SPECS` (verified `tests/futures_contract_probe.py --check`, 2026-09-22). For those 12, prices in snapshots/bars/fills/orders are CENTS; `multiplier` and `minTick` are dollars.
- Dollars per 1.0 of quoted price = `futures.point_value(root)` = multiplier/magnifier (sugar 1,120, not 112,000). Order tick in quoted units = `futures.quoted_tick(root)` = minTick × magnifier (corn 0.25, not 0.0025). CC (cocoa) and ZM (soybean meal) quote in dollars; a hand-written "ag = cents" list gets both wrong.
- Raw multiplier showed one sugar contract at $2.08M notional instead of $20.8k; agent discarded the whole ag board; position_size and order risk receipts were 100× wrong; round_to_tick gave off-grid prices. Fixed 1.76.2.
- Apply: new code turning a futures price into dollars or rounding goes through point_value/quoted_tick, never spec["multiplier"]/spec["tick"]. When adding a root run `--check` (now compares magnifier).

### Flat futures bars mean wrong contract month — `trap-flat-futures-bars-mean-wrong-contract-month`
- Symptom: 5-min futures bars with `v=0` and `high == low == close` on gold, silver, euro.
- Cause (2026-09-22): `resolve_front_month` returned the NEAREST expiry; with serial months the nearest is nearly empty: GC Sep 2 contracts/day vs Dec 92,273; SIL Sep 1 vs Dec 29,891; SI, MHG, 6E same. The agent read those bars 2026-08-05, concluded "futures carry no structure", wrote `route-commodity-theses-to-equity-etfs-not-futures`, and routed every commodity thesis to ETFs for seven weeks. MCL escaped because its nearest month is also active — part of why it traded only MCL.
- Fix (1.76.1): choose among nearest 4 non-expiring months by quote volume. IBKR CONTFUT is NOT the active month (GC → Oct, 2,974, over Dec).
- Second trap: the volume read must call `reqMarketDataType(3)` itself; `get_bars` reaches `resolve_front_month` without the snapshot path having set delayed data, so on paper every volume reads 0 and every root falls back to nearest. First cut did exactly that; re-measure showed no change.
- Check: `tests/futures_bar_structure_probe.py` (flat/zero-volume share per root via agent's path), `tests/futures_month_liquidity_probe.py` (volume per month). Genuinely thin products (10Y micro yield, MZC micro corn) are thin in EVERY month.
- Lesson: when the agent concludes a whole asset class is unusable from a data read, check the data path before believing the market.
