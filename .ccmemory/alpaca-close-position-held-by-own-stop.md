---
name: alpaca-close-position-held-by-own-stop
description: 1.57.2: UI Sell 500 = Alpaca reserves position qty against its OWN protective stop (code 40310000); close_position now cancels+retries, /sell returns…
metadata:
  type: project
tags: [alpaca, close_position, api, ui, crypto, stops]
---

# Alpaca close_position: the position's own stop blocks the close (1.57.2)

**Symptom (2026-08-07, atrader).** Dashboard Sell button → `500 Internal Server
Error`. Nothing visible in the browser; the whole explanation was in the service
journal (`sudo journalctl _UID=1006`, atrader = uid 1006, api on :5501 via portd
— NOT the 2499 in settings.toml):

```
POST /sell?symbol=DOT%2FUSD HTTP/1.1" 500 Internal Server Error
alpaca.common.exceptions.APIError: {"available":"0","balance":"24969.999999999",
 "code":40310000,"message":"insufficient balance for DOT
 (requested: 24969.999999999, available: 0)","symbol":"USD"}
```

**Cause.** Alpaca RESERVES a position's qty against its own resting orders. DOT/USD
held 24,969.999999999 units with a protective stop-limit for exactly that size
(`entry_dot_20260803_1_sl`) → `available=0` → `DELETE /v2/positions` refuses. The
qty was never missing; it was held by the very order the close would retire.
Since 1.55.0 every crypto entry gets a stop on fill, so this is the NORMAL state
of a protected position — the Sell button could not close anything the agent had
protected. It hit the agent's `close_position` MCP tool identically.

Note "insufficient balance" reads like a cash problem and the payload even says
`"symbol":"USD"` — it is not. `balance` is the position qty.

**Fix (1.57.2).**
- `AlpacaBroker.close_position` (0.7.2): on code 40310000 only → cancel
  `get_open_orders_for_symbol` + retry the close 3× 1s apart (the venue lags a
  beat releasing the reserve). Any other APIError propagates.
- `is_insufficient_balance(exc)` helper. **`APIError.code` is a lazy property
  that json-parses the raw body on access — it RAISES when the body isn't JSON,
  so `getattr(exc, "code", None)` does NOT swallow it.** Guard with try/except.
- `api.py` (0.7.2): `/sell` + `/cancel` return **502 with the broker's message**
  as the body instead of an unhandled 500. `ui/src/api.ts` (1.6.3) `sellPosition`
  now reads that body (cancelOrder already did).
- `tests/close_held_position.py` — read-only by default: classifier check against
  the captured payload + every position with its resting orders and whether a
  close would reject. `--close SYMBOL` runs the real close.

**IBKR is unaffected** — it doesn't reserve position qty against resting orders.

**Deploy (owner-run):** `make build && make install` + restart `aitrader-api`;
the UI change also needs `make ui`. Not verified end-to-end — proving the retry
path means actually flattening a live position.
