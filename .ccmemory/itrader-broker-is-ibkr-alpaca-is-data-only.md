---
name: itrader-broker-is-ibkr-alpaca-is-data-only
description: CORRECTION: itrader EXECUTES on IBKR and uses Alpaca only as a data source — so install.sh does NOT auto-enable its services.
metadata:
  type: project
---

# itrader executes on IBKR; Alpaca is its DATA source only

Owner correction, 2026-09-04: *"itrader is on ibkr not alpaca — it uses alpaca as
a data source."*

## Why this is easy to get wrong

[[alpaca-two-accounts-sip-entitlement]] lists **atrader + itrader** under one
shared Alpaca key with Algo Trader Plus / real-time SIP entitlement. That is
true, and it is about the **data** side. It says nothing about execution, and it
reads as if both nodes trade on Alpaca. They do not.

This is the `data_broker` split from [[data-execution-broker-split]]:
`settings.broker` picks the execution backend, and an optional `data_broker`
fronts it. itrader is `broker = ibkr` with Alpaca as `data_broker`.

## The operational consequence

**`install.sh` behaves differently for `broker=ibkr`, and this is the part that
bites.** For any other broker it runs the enable list itself:

```
$ENABLE && info "services enabled + started"
```

For `ibkr` it only PRINTS it, because the gateway has to be up first:

```
broker=ibkr: bring the gateway up first (systemctl --user enable --now ibgateway), then:
  <the enable command>
```

So on itrader, `./install.sh` alone leaves every unit unstarted. The full
sequence:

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

The final **restart is not optional on an upgrade**: `enable --now` starts a
STOPPED unit but leaves a RUNNING one alone, so a live agent keeps the old
package and the old `CLAUDE.md` until restarted. 1.67.1 added that warning to
install.sh's closing banner.

## Access note

`/home/itrader` is mode-denied to uid 1000 (`steve`), confirmed during the
2026-09-04 audit run. Logs and databases there cannot be read from the build
account — they must be pasted, or read as the itrader user.
