---
name: trap-close-position-must-validate-before-cancelling-stops
description: Every backend's close_position cancelled the caller's stop before building the close; a refused close left the position naked. Fixed 2.16.0.
metadata:
  type: project
tags: [trap, broker, close_position, stops, all-backends]
---

All four backends (IBKR, Ironbeam v2/v3, TradeStation, Alpaca) had `close_position` do: cancel this role's own orders on the contract, wait, then build the closing order. Building validates (order type, limit price, tif), so a close refused for its own arguments raised AFTER the resting stop was gone: the position was left with no stop and the caller got an error. Found 2026-12-14 on Alpaca paper (crypto close at default tif DAY refused, BTC position left stopless); the other three had the same order of steps.

**Why it matters:** the control plane's `flatten_at` and the trader both use `close_position`; a refused close silently removing protection is the "naked position" failure the house fuses exist for.

**How to apply:** in any tool that cancels or replaces protective orders and then sends something, build and validate the new order first; cancel only once it is known good. The rule is written into `docs/broker.md`'s backend contract (`close_position` row). Related: [[trap-alpaca-orders-api-traps-held-legs-trail-unit]], [[compiled-ibkr-broker-order-session-bugs]].
