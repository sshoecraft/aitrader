---
name: compiled-alpaca-adapter
description: Alpaca adapter: broker-model split, TIF/side/rounding bugs, sector, schedule scoping, crypto stop-limit/bracket/close_position fixes.
metadata:
  type: project
tags: [compiled, alpaca, broker, crypto, orders]
---

# Alpaca broker adapter: quirks the execution layer had to absorb

Data-feed, bars-window, volume, paper-fill and `/status` resilience facts are in [[compiled-alpaca-data-feed-and-paper-behavior]].

## Broker model (0.13.0)

Alpaca is one of three execution backends behind aitrader's `Broker` ABC (`ibkr` default, `alpaca`, `myse`), with an independent `data_broker` split. Mirrors `/src/trader`'s factory model — `data-execution-broker-split`.

- `settings.broker` in {ibkr, alpaca, myse} picks execution; `build_execution_broker()` constructs it. IBKR claims the clientId flock lease (`broker-clientid-lease`); alpaca/myse just connect. Paper-only fuse per backend: IBKR refuses non-DU/DF; Alpaca connects `paper=(not allow_live)`. aitrader stays `broker=ibkr` (live account is IBKR DU0000000, do not change); a pure-Alpaca box sets `broker=alpaca`.
- `settings.data_broker` (optional, e.g. "alpaca") + `data_broker_types` (default ["stock","crypto"]). `BrokerRouter` routes those asset types' bars/snapshots/tradeable-list to the data broker; account/orders/fills, other asset types and omitted asset_type go to execution. With no data_broker the execution broker serves data too. `get_fill_activities` stays on IBKR.
- Backends in `aitrader/brokers/`: `ibkr.py` (pools/lease), `alpaca.py` (FULL data + execution; 0.13.0 added execution, was data-only refuse-stubs in 0.11.0), `myse.py` (REST, stocks-only, localhost:7777, new 0.13.0), `router.py`. The `sim` backtester (4th /src/trader backend) is NOT ported.
- Adaptations vs /src/trader: `client_tag` becomes Alpaca `client_order_id`/MYSE body, surfaced as `order_ref` for idempotent reconcile; signatures match MCP tool calls (cancel_order timeout/poll); NO long-only enforcement (`check_no_short` dropped, agent owns sizing, CLAUDE.md section 2); options + Alpaca/MYSE bracket raise NotImplementedError (clear, not AttributeError). Config: `credentials.load_alpaca_credentials`/`load_myse_credentials`; deps `alpaca-py`, `requests`. Related [[gateway-topology]], [[config-no-env-vars]], `src-nfs-all-squash-root`.
- Live-verified 2026-06-17: Alpaca DATA (pre-market AAPL 299.26 vs IBKR 0.0) and EXECUTION (paper PA000000000000: place limit with client_tag -> order_ref, then cancel).

### itrader is the concrete data_broker instance

Owner correction 2026-09-04: *"itrader is on ibkr not alpaca — it uses alpaca as a data source."* [[alpaca-two-accounts-sip-entitlement]] lists atrader + itrader under one Alpaca key; that is the data side only and reads as if both trade on Alpaca. They do not — `itrader-broker-is-ibkr-alpaca-is-data-only`.

- `install.sh` for `broker=ibkr` only PRINTS the enable command (gateway must be up first); other brokers run `$ENABLE && info "services enabled + started"`. On itrader `./install.sh` alone leaves every unit unstarted. Sequence:
```sh
cd /src/aitrader
./install.sh
systemctl --user enable --now ibgateway          # if not already up
systemctl --user enable --now aitrader aitrader-api aitrader-ui \
  aitrader-snapshot.timer aitrader-memory.timer aitrader-cycle-ledger.timer \
  aitrader-universe.timer aitrader-thesis-check.timer aitrader-audit.timer \
  aitrader-report@{daily,weekly,monthly,yearly}.timer
systemctl --user restart aitrader aitrader-api aitrader-ui
```
- The final restart is not optional on upgrade: `enable --now` starts a STOPPED unit but leaves a RUNNING one alone, so a live agent keeps the old package and old `CLAUDE.md`. 1.67.1 added that warning to install.sh's banner.
- `/home/itrader` is mode-denied to uid 1000 (steve) (2026-09-04 audit); logs/databases there must be pasted or read as the itrader user.

## Adapter correctness bugs (faithful ports of `/src/trader`, not aitrader regressions)

- **Case-sensitive TIF/side with silent fallback** — `alpaca-tif-case-insensitive`. The same two bugs exist independently in EACH adapter; fixing one does not fix the others.
  - Alpaca (`brokers/alpaca.py`), fixed 0.13.1. `tif_enum`: seen live 2026-06-18, uppercase `"GTC"` failed cryptically while lowercase `"gtc"` placed; lowercase-keyed dict + `.get(tif, DAY)` silently made it DAY. Fix: `str(tif).strip().lower()`, DAY only for empty/None, else `ValueError`. `side_enum`: `BUY if side=="buy" else SELL` turned any non-exact case (`"BUY"`, `"Buy"`) into a silent SELL, wrong direction, no error. Fix: case-insensitive match, `ValueError` otherwise.
  - IBKR (`brokers/ibkr.py`), TIF fixed 1.12.1. Seen live 2026-06-24: itrader asked for a GTC stop and the adapter recorded DAY (would expire at close, unprotected overnight into a binary catalyst); `TIF_MAP.get(tif, "DAY")` against a lowercase-keyed map. Fix: new `normalize_tif()` (lowercase/strip, RAISE on unknown), applied at all 5 placement sites. The agent had worked around it by retrying lowercase.
  - IBKR SIDE still latent: 17 `side == "buy"/"sell"` comparisons, uppercase `"BUY"` falls to the else = SELL. Not hit because the constitution mandates lowercase side and the agent complies; should be hardened by normalizing side at each public `place_*` entry (bump and note if fixed).
  - Deploy: package code (`brokers/*.py`) needs `./install.sh` + service restart; a running broker MCP picks up new adapter code only on relay/restart. `/src/trader/trader/brokers/*.py` still carries all of these latent.
- **No sector/industry data** — `alpaca-sector-via-yahoo-search`. Dashboard "By Sector" donut showed all "Unclassified · N" on the atrader node. `enrich_positions_with_sector` (`aitrader/api.py:215`) calls `b.get_classification(sym)` per `us_equity` position; only `IBKRBroker` had it (`ibkr.py:694`, `reqContractDetails`), it is NOT on the `Broker` ABC, so every Alpaca call raised `AttributeError`, swallowed by `except Exception: continue`, leaving `sector` null (`AllocationPanel.tsx` buckets it Unclassified). Frontend was fine. Alpaca's API exposes no fundamentals. Fix 1.14.0 (alpaca.py 0.3.0 to 0.4.0): `AlpacaBroker.get_classification(symbol)` returns IBKR's `{sector, industry}` shape from `https://query1.finance.yahoo.com/v1/finance/search?q=<sym>` (keyless; needs only a browser User-Agent; quotes carry `sector`/`industry`/`sectorDisp`/`industryDisp`). `quoteSummary?modules=assetProfile` needs crumb/cookie and 401s. Search is fuzzy (q=AAPL also returns AAPL34.SA) so exact-match the symbol; normalize `BRK.B`->`BRK-B` (without it BRK.B/BF.B returned option chains/empty). ETFs/funds bucket "ETF"/"Fund" by `quoteType`, mirroring IBKR `stockType`. Lazy `requests.Session` on `self.yf_session`. Failure returns `{}` (degrade to Unclassified); caller caches definitive answer. Factual reference data, not a screen. Routing: pure-Alpaca node uses raw AlpacaBroker; a BrokerRouter sends `get_classification` (not in `DATA_METHODS`) to the execution broker.
- **`get_market_schedule` showed forex/futures on Alpaca** — `market-schedule-broker-scoping`. `get_available_types()` correctly reports Alpaca `{stock, crypto}`, but the scheduler MCP's `market_calendar.week_schedule()` is pure and broker-agnostic and built stock/futures/forex/crypto for everyone, so Alpaca/myse instances saw `open_now`/`next_open` for classes they can never trade (reported by owner on atrader). Fix 1.44.1 (`aitrader/mcp/scheduler_server.py` 0.4.0 to 0.4.1): filter `classes` through static map and add a `broker` field:
```python
BROKER_ASSET_TYPES = {
    "ibkr": {"stock", "crypto", "forex", "futures", "options"},
    "alpaca": {"stock", "crypto"},
    "myse": {"stock"},
}
```
  Deliberately NOT made broker-aware in the calendar (zero broker connection by design; a second process can't share IBKR's socket; scheduler is ZERO-trading-logic). Map is a static capability fact; it already reads `settings()` for `wake_floor_seconds`. Unrecognized broker degrades to unfiltered, not empty. Verified standalone (Settings(path=<temp toml>)): raw -> {crypto, forex, futures, options, stock}; alpaca -> {crypto, stock}; ibkr -> all 5; myse -> {stock}. Keep in sync with each `Broker.get_available_types()` key set; nothing enforces it. Docs: `docs/scheduler-mcp.md` (design decision 5), `docs/market-calendar.md`. Deploy is package install/restart; `make const` alone won't ship it.
- **`close_position` blocked by the position's own protective stop** — `alpaca-close-position-held-by-own-stop`. Symptom (2026-08-07, atrader): dashboard Sell -> `500 Internal Server Error`, explanation only in the journal (`sudo journalctl _UID=1006`; atrader uid 1006; api on :5501 via portd, NOT the 2499 in settings.toml):
```
POST /sell?symbol=DOT%2FUSD HTTP/1.1" 500 Internal Server Error
alpaca.common.exceptions.APIError: {"available":"0","balance":"24969.999999999",
 "code":40310000,"message":"insufficient balance for DOT
 (requested: 24969.999999999, available: 0)","symbol":"USD"}
```
  Alpaca RESERVES a position's qty against its own resting orders. DOT/USD held 24,969.999999999 with a stop-limit for exactly that size (`entry_dot_20260803_1_sl`) so `DELETE /v2/positions` refused. Since 1.55.0 every crypto entry gets a stop on fill, so this is the NORMAL protected state; the Sell button and the agent's `close_position` tool both hit it. "insufficient balance" reads like cash and the payload says `"symbol":"USD"` — it isn't; `balance` is position qty. Fix 1.57.2: `AlpacaBroker.close_position` (0.7.2) on code 40310000 only: cancel `get_open_orders_for_symbol` and retry close 3x 1s apart (venue lags releasing the reserve); other APIErrors propagate. `is_insufficient_balance(exc)` helper: `APIError.code` is a lazy property that json-parses the body and RAISES on non-JSON, so `getattr(exc,"code",None)` does NOT swallow it — guard with try/except. `api.py` (0.7.2): `/sell` + `/cancel` return 502 with the broker's message; `ui/src/api.ts` (1.6.3) `sellPosition` reads that body. `tests/close_held_position.py` is read-only by default (classifier check against captured payload + each position with resting orders and whether a close would reject); `--close SYMBOL` runs the real close. IBKR unaffected (doesn't reserve qty). Deploy (owner-run): `make build && make install` + restart `aitrader-api`; UI change also needs `make ui`. Not verified end-to-end (needs flattening a live position).

## Crypto-specific order handling

- **No naked stop-market on crypto** — `alpaca-crypto-no-stop-market`. Alpaca crypto accepts only stop-limit; plain `StopOrderRequest` on crypto is rejected (bracket code already knew: "no naked crypto stop-market"). Every live crypto stop is `stop_limit`, every stock stop `stop`. Hit 2026-07-04 (journal 161): agent trailing its XRP stop 1.12 -> 1.144 got a tool error; constitution step 9(c) said "use place_stop_order (stop-market), NOT a stop-limit" (equity-correct, crypto-broken). Trailing by PLACING a new full-qty stop also fails: coins are held by the resting stop (`qty_available` ~0), insufficient-quantity rejection. Fix 1.28.1: `alpaca.py place_stop_order` with `is_crypto(symbol)` routes to `place_stop_limit_order`, limit = stop*0.995 sell / *1.005 buy (same as `_place_crypto_bracket`); caller's `stop_price` untouched; order reads `stop_limit` on reconcile. Constitution 9(c) carve-out: call `place_stop_order` for crypto too; MOVE any stop via `modify_order` on the EXISTING order, never a second stop. Crypto stop-limits gap through unfilled (step 11 warns): an off-hours crypto book is protected by the agent being AWAKE; don't "fix" the type. Deploy: package `make build && install`; constitution `make const`; broker MCP respawns from installed package on agent restart ([[api-service-deploy-path]]). Related [[crypto-hard-lessons-provenance]].
- **Crypto stop rounding to 2dp caused a real loss** — `modify-order-crypto-rounding-churn`. 2026-07-04, live Alpaca paper: agent trailed XRP via `modify_order(stop_price=1.165)` with no symbol. Alpaca `modify_order` used `round_price(price, symbol or "")`, so omitted symbol was a STOCK (2dp): 1.165 -> 1.17, 0.3% under a 1.1732 market, instant wick-out of ~25k XRP (`round_price(1.165,"XRP/USD")==1.165`, proven in-repl). Agent misread it as "modify_order acted as a market sell — I accidentally liquidated my position", re-bought 25k @ ~1.178 (higher), stopped out again at 1.165 (even correct 1.165, 0.7% under, tripped: last-candle-low crypto stops are hair-triggers, judgment not code). Day P&L +$387 to ~-$1,100. IBKR `modify_order` had the same un-branched `round(x,2)` for crypto (latent; IBKR crypto = Paxos, live-only/untradeable on paper). `round_price`/`pround` are ALPACA-ONLY; IBKR rounds inline per-branch, so fix EACH broker. Fixes 1.30.0: alpaca `modify_order` looks up the order's symbol when omitted (crypto 8dp); ibkr `modify_order` crypto branch passes prices RAW (matches its `place_stop_limit_order`); ibkr `place_stop_order` crypto sends stop-MARKET — UNVERIFIED on Paxos; GO-LIVE checklist: verify on live IBKR crypto, if rejected route to stop-limit like Alpaca. Constitution 9(e): crypto stops need far more room (swing low several bars back, never last candle). Agent was halted (`systemctl --user stop aitrader`) during fix; make build+install redeploys constitution via run-dir, does not restart; restart = `systemctl --user start aitrader`.
- **Crypto bracket orders are the fix for the entry/stop wash-trade conflict (1.55.0)** — `crypto-bracket-is-the-wash-trade-answer`. Alpaca refuses a resting opposite-side stop while your own entry is working: `code 40310000, "potential wash trade detected. use complex orders"`, `reject_reason: opposite side`, `existing_order_id` = your entry. Entry-then-stop is structurally broken for a new crypto position from flat (2026-07-25 WIF stop rejected 3x, journal reported it "planned"). `place_bracket_order` sequences entry -> wait for fill -> stop. The constitution named it once in a bare signature list at line 120.
  - Was broken five ways (alpaca.py 0.7.0 fix): `_place_crypto_bracket` used `take_profit` and `limit_price` only in its signature, so entries always market, no target ever placed, non-fill `raise`d (retry burst), failed stop swallowed by `except: pass`, protective side hardcoded `"sell"`, and `pround(x, 2)` made a $0.153 stop-limit `0.15`/`0.00` — same defect as `modify-order-crypto-rounding-churn`. Now `round_price(..., symbol)`.
  - Fill path live (2026-07-26 03:33 UTC, BTC/USD paper, driver 0.7.0 from /src):
```
03:33:03.574  buy  0.001      limit       -> FILLED 0.001     @ 64539.23
03:33:03.758  sell 0.0009978  stop_limit  -> resting `new` at the broker
03:33:25.654  sell 0.0009978  market      -> FILLED @ 64478.218  (unwind)
```
  Stop attached 184 ms after fill, no rejection. `stop_qty 0.0009978` != requested 0.001 because the crypto fee comes out of the asset; the `get_position` adjustment is load-bearing (requested qty would be rejected). `entry_type:"limit"` honored; `take_profit_order_id: null` + notice. Use BTC (not AVAX, already held; not WIF, never fills).
  - Timeout path live (2026-07-26 13:27:54 UTC): BTC last 64,415.59, `buy 0.001 @ 57,974.03` (-10%), `stop_loss=56,685.72`, `take_profit=67,636.37`:
```
13:27:54.855  buy 0.001 limit 57974.03 -> rested `new`, filled_qty 0
13:32:55.426  returns, elapsed 300.6s; broker status `canceled`, filled_qty 0
{"entry_filled": false, "entry_cancelled": true, "stop_order_id": null,
 "take_profit_order_id": null, "notice": "entry did not fill within 300s and
 was cancelled — no position was opened and no stop was placed"}
```
  Returns a VALUE not an exception; no orphan; positions empty before and after. `stop_order_id: null` here means "no stop needed" — read the notice, not the ids. Verifier trap: `normalize_order` carries neither `canceled_at` nor `updated_at` (read None on a cancelled order); use elapsed wall clock + terminal status.
  - Live-test recipe `tests/bracket_live.py`: run as `atrader` with `PYTHONPATH=/src/aitrader`; fill path = marketable limit (`last*1.002`), timeout path = `last*0.90` given full 300s + margin (Bash timeout under ~320s kills the cleanup); unwind after fill path.
  - Constitution (1.55.1): one bullet in Stop/protection mechanics scoped to "a new crypto position from flat" (backup `constitution.md.backup-20260726-prebracket`, reviewed by gpt-5.6-sol per [[constitution-edit-protocol]]). Lessons: scope to opening FROM FLAT (first draft "an entry and its stop cannot coexist" would discourage stopping an open position); say "wait for it, do not retry" (300s block looks like a hang; agent's failure mode was a retry burst); `entry_filled: false` does NOT mean nothing rests — cancel-failed branch leaves the entry WORKING, send agent to `notice`; a reviewer LLM confidently kept an error from our own prompt. Prompt budget after: 698 characters under the 40,000-CHARACTER ceiling ([[constitution-40k-char-limit]], `wc -m` not `wc -c`). Deploy is owner's ([[deploys-are-owner-run]]); edit in `/src` only.
  - Design note: cleanup lives INSIDE the 300s blocking call, so any interruption strands the entry — the first timeout attempt was interrupted mid-`wait_for_fill`, killing the process before cancel, leaving a 500-unit WIF limit resting ~3 min (`filled_qty: 0`, cancelled by hand, no position). Consider cancel-on-disconnect or recording before waiting.
  - Method: the rounding bug was found by a control-flow test (extract function source, exec with helpers, stub broker methods recording call order); check each stub's real signature — hand-written stubs pass while production throws `TypeError`. Check `order_ref` before attributing an order: the orphan carried the tester's own tag, not the agent's.
