---
name: compiled-ib-gateway-hangs-and-login-ops
description: IB Gateway (clyde, gnzsnz) failure modes: TLS-read wedge, GC/heap thrash, 2FA device choice, cold-restart TZ; watchdog, diagnosis tooling.
metadata:
  type: project
tags: [compiled, ibkr, gateway, ibc, 2fa, diagnosis, clyde, watchdog]
---

Central topic: operating the IB Gateway container (`ib-gateway`, clyde, TRADING_MODE=both, paper+live JVMs under IBC): two distinct hang modes, 2FA/login behaviour, restart scheduling, and the tooling to diagnose them. Both hangs look identical on the dashboard (offline/stale numbers while broker connection `healthy: true`).

## Hang mode 1: GC thrash / portfolio worker dies (`trap-ib-gateway-portfolio-worker-dies-heap-fills`)
What happened (2026-10-30, clyde):
- Paper Gateway JVM thread `JTS-PortfolioPartitionMgr-Queue-N` died. Its `LinkedBlockingQueue` (owned by `feature.partitions.ac`) kept receiving portfolio/position/account updates: 6.82 M nodes, 710 MB, 90% of the -Xmx768m heap (IBKR's own default in ibgateway.vmoptions).
- JVM then spent about 5.5 h CPU in G1 GC threads. About 08:37 CT it stopped answering API clients: positions/open_orders/executions timed out at 60 s, account summary still streamed. New handshakes (apiStart) timed out.
- 08:50 IBKR dropped the session (error 1100). Re-login failed, leaving a modal "Connection to server failed: Server disconnected, please try again" dialog. IBC neither handles it nor logs back in after OK.
- The live Gateway in the same container kept its worker thread (`...-Queue-107`) and sat at 124 MB.
- Why the worker died is unknown; the exception is in the encrypted log (.ibgzenc). The Mac's 10.50.1e ran for weeks without this.
- Trap reading the thread dump: N in `JTS-<name>-N` is a thread-numbering counter shared by all JTS threads, not a connection count. Highest N among live `JTS-EServerSocket` threads was 11,486 paper vs 99 live (99 = oldest live connection's number). A test connection to live got N=5664. Fair comparison was threads created since restart: paper 12,465, live ~5,660; not churn. I first called it "11,486 API connections vs 99" and had to retract. Prove a counter's meaning with a held-open test connection first.

It hit the LIVE Gateway too (found 2026-11-04):
- Live JVM stopped answering 2026-11-02 21:09 CST. At diagnosis: 200% CPU, RSS 1.37 GB, all 20 `GC Thread#N` at ~5.7 h CPU (per-thread utime+stime from `/proc/<pid>/task/*/stat`).
- `jattach` failed with "Could not start attach mechanism" while paper attached fine. An attach failure on one JVM while the other attaches is itself a sign of the hang.
- IBC's nightly 23:45 auto-restart never ran for the hung live JVM (still the Nov 1 23:45 process; paper restarted on schedule). The nightly restart does not rescue a hung Gateway.
- Showed up when the owner deposited $4k and the dashboard kept showing the old $978. ib_async's `accountSummaryAsync` (ib.py:2233) returns `wrapper.acctSummary` from cache once populated with no request to IBKR, so the broker re-recorded the pre-hang summary every minute with fresh `recorded_at`. A current-looking account snapshot proves nothing; check positions/orders `recorded_at` and the recorder error in daemon `/health`.
- Daemon connection `healthy: true` stayed true (it only checks the socket). A trader on it is blind: no positions, orders or fills.

Diagnosing:
- Dashboard "offline"/stale numbers with healthy connections = recorder reads timing out; check daemon `/health` recorder error.
- Gateway screen: x11vnc in container plus vncdo, from a venv; ask the owner where it lives rather than searching the filesystem.
- JVM internals: Gateway JRE (Zulu 25) has no jcmd/jmap. Use jattach 2.2 (static binary, `https://github.com/jattach/jattach/releases/download/v2.2/jattach-linux-x64.tgz`), docker cp'd to /tmp in the container: `jattach <pid> jcmd GC.heap_info` (no pause); `GC.class_histogram` (forces full GC); `threaddump`; `dumpheap /tmp/x.hprof` (3 s for 768 MB). Without attach, per-thread CPU from `/proc/<pid>/task/*/{comm,stat}` still shows GC thrash.
- Which JVM: `/proc/<pid>/cmdline` names Jts_live or Jts_paper.
- Dump analysis: Eclipse MAT headless on clyde's Java 21, `org.eclipse.mat.api:suspects`; names the accumulation point and thread, ~5 min for 1.26 GB. Per-node OQL over millions of nodes is too slow.
- Health check: a live `JTS-PortfolioPartitionMgr` thread in the thread dump.
- Related: `trap-ibkr-paper-market-data-needs-same-device-as-live`.

## Hang mode 2: wedge after IBKR server reconnect (`trap-ib-gateway-wedges-after-server-reconnect`)
NOT the GC/heap failure, same dashboard symptom. Clyde paper Gateway: hung 2026-11-10 02:23 CST, diagnosed/restarted 2026-11-11.

Root cause (jattach threaddump): thread `JTS-Login-922` RUNNABLE in `SSLSocketImpl.startHandshake -> SocketInputStream.read -> Net.poll`, from `twslaunch.jconnection.z.a`, holding `(a twslaunch.jconnection.C)`. Elapsed time matched the 02:23 IBKR server reconnect. The read has no timeout and the server went silent on a half-open TLS connection; thread waited 37 h. 1,521 other threads BLOCKED on that monitor. IBKR's own code.

Signature:
- Heap normal (103 of 768 MB, `jattach <pid> jcmd GC.heap_info`), CPU idle.
- TCP connects but handshake returns 0 bytes. Probe: `python3 tests/ibhandshake.py <host> <port> 10`, or `ssh clyde 'python3 - 127.0.0.1 4002 10' < tests/ibhandshake.py`.
- Threads pile up per client retry: 2,442 against 181 on live.
- IBC's 23:45 restart is skipped.
- Broker positions/orders `live_state.recorded_at` stop at the hang; account summary (ib_async cache) looks fresh.
- IBC log: `Attempt 3: connecting to server...`, an `IBKR Gateway` dialog with empty body, `Starting application... Closed`, then silence.

Handled automatically: `~/src/ib-gateway/watchdog/gateway-watchdog.sh` (ib-gateway 0.4.0), run in container via `IBC_SCRIPTS: watchdog`, mounted from clyde `~/trading/ib-gateway/watchdog`.
- Every 30 s a version handshake to 4001 and 4002. A port that connects but stays silent 5 min gets that mode's JVM restarted; if IBC exits, the watchdog relaunches it with original environ and cmdline held in memory.
- Refused port is left alone (starting, login or 2FA in progress).
- Logs to `docker logs ib-gateway` (grep `gateway-watchdog`); sends no messages, by owner's choice: restart, don't text.
- Tested 2026-11-11 with `kill -STOP` on paper JVM: silent, restart, TERM ignored, KILL, IBC relaunched, answering in 2 min with a 60 s stall setting.
- First instance started by hand with `docker exec`. Clyde's compose has the mount and env, but the running container predates it, so the hook takes effect only at next container recreate (forces a live 2FA tap). Until then, if the container restarts without recreate: `docker exec -d ib-gateway bash -c 'exec >>/proc/1/fd/1 2>&1; bash /home/ibgateway/watchdog/gateway-watchdog.sh'`.
- Blind spot: a Gateway that completes the version handshake but fails real requests (the GC-thrash case) is not detected.

Restarting one mode by hand (never recreate the container; forces a live 2FA tap):
- `run.sh` waits on both IBC pids, so the container survives one mode exiting.
- With no `autorestart` file in `Jts_<mode>`, ibcstart.sh exits after its JVM dies ("full authentication will be required / Gateway finished"). Start again with original environ and cmdline (`/proc/<ibcstart pid>/environ`, `cmdline`); environ holds TWS_PASSWORD.
- Paper login needs no 2FA (~8 s).

Tooling: image has no python3, ss or pgrep, but bash `/dev/tcp` works for probes. jattach does not persist in clyde's /tmp; re-fetch into a `mktemp -d`.

Note: GTC futures stops live on IBKR's servers and keep working during a hang; what's lost is the trader's view of fills.

## 2FA device selection (`ibkr-live-gateway-2fa-device-selection`)
- Live username (spshoecraft) is enrolled in IB Key (IBKR Mobile push) and a TOTP "Mobile Authenticator app". A full login shows "Second Factor Authentication — Select second factor device"; unanswered it goes nowhere. If TOTP is picked it asks for a 6-digit code typed into the Gateway screen and no push reaches the phone; approving in IBKR Mobile does nothing.
- Fix (ib-gateway 0.3.0): `TWOFA_DEVICE: IB Key` in ~/src/ib-gateway/docker-compose.yml (gnzsnz image maps it to IBC `SecondFactorDevice`). Verified on clyde 2026-10-29: IBC answers the device dialog within 1 s, push goes to phone, "Login has completed" follows the tap.
- IBC's log names dialogs, never contents; "Second Factor Authentication initiated" looks the same for push, TOTP and device selection. To see the screen: `docker exec -d ib-gateway x11vnc -display :1 -localhost -rfbport 5999 -nopw -forever -quiet`, capture with `vncdo -s 127.0.0.1::5999 capture x.png`. On clyde ports 5900-5903 belong to other consoles (5901 is VM test15's: wrong machine). Kill x11vnc afterwards.
- After every full login on a recreated container expect an "API client needs write access" popup: aitrader-api reconnects before IBC clears Read-Only API. Harmless; IBC sets ReadOnlyApi=false shortly after.
- A full login (container recreate, reboot, Sunday cold restart) needs the push approved. The nightly auto-restart reuses the token, no approval.

## Cold restart timezone (`trap-ibc-cold-restart-uses-container-tz-not-time-zone`)
- IBC's Sunday cold restart (`TWS_COLD_RESTART` -> `ColdRestartTime`) forces a full login, so live sends an IB Key push. IBC evaluates the time in the container's system zone (`TZ`), NOT the image's `TIME_ZONE` (which only sets TWS/jts.ini's zone).
- clyde compose had `TIME_ZONE: America/Chicago`, no `TZ`, `TWS_COLD_RESTART: "13:00"` with a comment claiming Central; it fired 13:00 UTC = 7 AM CST on 2026-11-01; owner denied the unexplained push and live stayed down.
- Owner directive: cold restart must be when the owner is up: Sunday 22:00 Central. Fixed with `TZ: America/Chicago` and `TWS_COLD_RESTART: "22:00"` (backup `docker-compose.yml.backup`), recreated via `cd ~/trading && docker compose up -d ib-gateway`. Verify: `docker exec ib-gateway sh -c 'echo $TZ'` and log line `IBC: Gateway will be cold restarted at <date> 22:00`.
- Constraints: after IBKR's weekly token reset (Sunday 01:00 ET) and before next daily `AUTO_RESTART_TIME` (11:45 PM Central), else that auto-restart fails at the login screen. Recreating on a Sunday before 22:00 schedules a cold restart that same night (second 2FA push). Any container recreate sends a live 2FA push; warn the owner first. The Mac's `~/src/ib-gateway` copy diverged from clyde's (no `TWOFA_DEVICE`) and was not changed.
