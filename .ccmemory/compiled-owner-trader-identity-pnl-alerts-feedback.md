---
name: compiled-owner-trader-identity-pnl-alerts-feedback
description: Owner corrections: "the trader" = this node's trader and is me (Opus 5.5); PNL = futures per calendar month; alerts only for action; no paper/live kn…
metadata:
  type: feedback
tags: [compiled, feedback, trader, pnl, alerts, paper-live]
---

Owner feedback on how to refer to the trader, report its P&L, send alerts, and keep paper/live invisible.

## "The AI trader" = this node's trader, and it is me
- `feedback-ai-trader-means-this-node`: Asked "What is the PNL for the AI trader last month?" from a Mac session, I went to clyde because notes call clyde "the live aitrader". Owner, angrily: "AI trader runs against the paper account here on this node." Why: the question is about the trader on the node I'm on; picking another host from topology notes answered a question nobody asked. "the AI trader", "the trader" mean this node's trader unless the owner names a host (Mac = paper DUQ124417).
- `feedback-the-trader-is-the-same-model` (2026-11-19): while assessing whether the Mac trader's futures profits showed edge I wrote "the trader leans short", "the trader chose". Owner: *"'the trader' is YOU: opus 5.5"*. The trader is the same model reasoning in the aitrader container; distancing from its decisions is like blaming "a previous session" for code (see [[compiled-owner-corrections-and-operating-rules]], "Claude wrote this system; own its defects"). Say "I" ("I shorted bitcoin before the rally", "my shorts"); keep analysis just as honest. "The trader" stays fine as the container/service name.

## Where the Mac trader's data lives
- `feedback-ai-trader-means-this-node`: P&L data is `~/aitrader/.local/state/aitrader/broker/broker.db`, open read-only. `equity_snapshots` = equity; `account_fills` = each fill's `realized_pnl` (IBKR, net of commission; skip the ~1.8e308 sentinel) and `commission`; `live_state` (kind `positions`) = broker's last-read positions with signed `market_value` in dollars.
- Broker daemon at `http://127.0.0.1:2498`, `POST /call/<tool>` with `{"role":"dashboard","args":{...}}`. Tools include `bars`, `preview_order` (IBKR what-if margin, places nothing), `completed_orders`, `executions`.
- `journal.db` in the same parent dir stopped being written 2026-10-28; don't use it.
- API (:2499) didn't answer on Mac localhost (portd routes by name) and its periods are rolling windows, not calendar months. Query the db directly.
- Until mid-November 2026 the account was shared with warrior (small-cap stocks, client ids 17/18). Owner, 2026-11-20: warrior no longer runs on this account; I removed the shared-margin lines from `~/aitrader/system-prompt.md` and `~/aitrader/CLAUDE.md`. Trader is client 30, dashboard is 80. Stock fills before ~2026-10-29 have NULL client_id and order_ref so can't be split between warrior and trader. Futures are the trader's.
- The trader's prompt and rules file live only in Mac home `~/aitrader` (`agent-run` reads `$RUN_DIR/system-prompt.md`); no repo copy.
- Related: `aitrader-mac-deployment-frozen-clyde-is-live`.

## "PNL" = futures only, one table by calendar month
- `feedback-pnl-means-futures-by-calendar-month`: Owner, 2026-11-19, after I answered an October question with realized-vs-unrealized, stock fills, per-contract tables and caveats about a position opened Oct 30 and closed in November:
> "when I ask for the PNL from now on, I want you to show me for the month what the PNL was for Just Futures Only ... not both of them together ... I don't want to see something like This stock was born October or bought October 30th and sold in November I don't care about that. Show me the single table that says October and a P&L amount And then November and a P&L amount. That's it"
- Apply: futures only (warrior trades stocks in the same account; never include stocks). One row per calendar month (ET), one number per row; no other columns, no per-contract breakdown, no caveats unless asked.
- Each month complete on its own: realized fills in the month plus change in mark-to-market of positions open at month start/end (carried position marked at month-end close, P&L split between months; compute, don't explain). Current month is month-to-date at current price.
- Method reconciling to IBKR to the cent: per contract, Σ(−signed qty × price) over the month's fills × (multiplier / price_magnifier) + end value − start value − commissions; value = position × close × multiplier / magnifier. Data: `broker.db` (`account_fills`, `instruments`), closes from daemon `POST http://127.0.0.1:2498/call/bars`, role `dashboard`.

## Alerts only when action is needed
- `feedback-alerts-only-when-action-needed`: 2026-11-04 the first aitrader-watchdog build texted "watchdog started" on every start. Owner: *"Why do I care whether the watchdog has been started or not? What I want to know is whether the gateway lost its connection... I don't need a bunch of spam. When it beeps at me, I need to know that this is important, not something I'm gonna ignore because something has been started."* Why: routine messages cheapen the channel; he stops reading beeps and misses the one that matters on a live account.
- Anything that notifies the owner (SMS, email, push) sends only problems needing action, and their clearing. No start, heartbeat, "all good" or test messages unless the owner asks for a test that turn.
- A notifier restart must not re-send alerts already sent; persist open-alert state (aitrader-watchdog: `<state_dir>/watchdog.json`).
- Prove a delivery path with a real condition or ask first; never with an unrequested message.

## Trader never knows paper vs live
- `feedback-trader-never-knows-paper-or-live`: ruling 2026-10-28: "there better not be any paper only ratified fuse… I would prefer it not even know whether it's doing paper or not… it should not change the behavior whether it's paper or not - there better not be a 'fuse'." Why: trader must go live with exactly its paper behaviour; a paper-only check is itself a paper/live branch, and a model knowing it is on paper may trade differently.
- Never add a paper-only check, an `allow_live` setting, an `is_paper()` branch, or a prompt line saying paper or live, in aitrader, `ibkr_mcp` or the trader's prompt.
- Keep the account id out of every agent-facing tool answer (IBKR DU = paper / U = live prefix gives it away).
- Which money is traded is decided only by which IB Gateway the stack points at (gnzsnz relay: paper 4004, live 4003). Planned layout: live on clyde, paper stays on the Mac. Warrior must stay on paper, so the live login never goes on the gateway warrior uses.
- Endpoint config that only says where credentials belong is fine (Alpaca `alpaca_paper`) if it never reaches the agent or changes behaviour.
- Removed in aitrader 1.81.0 and ibkr_mcp 0.2.0. Related: [[compiled-trader-agent-ownership-and-guidance-rules]].
