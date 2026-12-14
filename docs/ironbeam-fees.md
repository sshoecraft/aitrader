# Ironbeam fees

Ironbeam's API reports **no commission** on a fill (`docs/ironbeam.md`,
"Fills and realized P&L"). The cost of a trade comes from Ironbeam's
published schedules instead, set in `broker.toml`:

```toml
[ironbeam.commission_per_contract]   # all-in, per contract per side, by root
MES = 1.04                           # Standard tier, from the tables below
default = 2.50
```

A root with no entry gets `default`. That only skews realized P&L; it never
blocks a trade. `realized_pnl` subtracts both sides' costs, so a wrong figure
shows a trade as better or worse than it was.

## Source

Ironbeam's four 2026 schedules, all marked "UPDATED: 1/15/2026", are kept in
`/data/trader/ironbeam/`:

| File | Tier |
|---|---|
| `2026 Commission Schedule.pdf` | Standard |
| `2026 IRON Discount C.pdf` | IRON Discount C |
| `2026 Lifetime Rates.pdf` | Lifetime |
| `2026 Pro Pricing.pdf` | Pro |

Each lists, per product, Exchange & NFA + Clearing + Commission, and the
all-in sum. All fees are **per contract, per side**. Exchange and NFA fees
are the same in every tier and "subject to change". Only clearing and
commission differ:

| Tier | Clearing / commission (most products) | Micro equity indexes and nanos |
|---|---|---|
| Standard | 0.99 / 0.99 | 0.18 / 0.49 |
| IRON Discount C | 0.79 / 0.99 | 0.18 / 0.39 |
| Lifetime | 0.10 / 0.55 | 0.10 / 0.19 |
| Pro | 0.15 / 0.85 | 0.15 / 0.25 |

The account's tier decides which column goes in `commission_per_contract`.

## All-in per side, by tier

### CME

| Root | Product | Standard | Discount C | Lifetime | Pro |
|---|---|---|---|---|---|
| ES, NQ, RTY | E-mini S&P / Nasdaq / Russell | 3.38 | 3.18 | 2.05 | 2.40 |
| MES, MNQ, M2K | Micro S&P / Nasdaq / Russell | 1.04 | 0.94 | 0.66 | 0.77 |
| BTC | Bitcoin | 9.50 | 9.30 | 8.17 | 8.52 |
| MBT | Micro bitcoin | 3.15 | 2.95 | 1.82 | 2.17 |
| ETH | Ether | 7.50 | 7.30 | 6.17 | 6.52 |
| MET | Micro ether | 2.10 | 1.90 | 0.77 | 1.12 |
| SOL, XRP | SOL / XRP | 9.50 | 9.30 | 8.17 | 8.52 |
| MSL, MXP | Micro SOL / XRP | 3.15 | 2.95 | 1.82 | 2.17 |
| 6A 6B 6C 6E 6J 6L 6M 6N 6S | FX majors | 3.60 | 3.40 | 2.27 | 2.62 |
| 6Z | South African rand | 2.76 | 3.40 | 2.27 | 2.62 |
| E7, J7 | E-mini euro / yen | 2.85 | 2.65 | 1.52 | 1.87 |
| M6A M6B MCD M6E MJY MSF | E-micro FX | 2.24 | 2.04 | 0.91 | 1.26 |
| GF, HE, LE | Feeder cattle / lean hogs / live cattle | 4.10 | 3.90 | 2.77 | 3.12 |
| LBR | Lumber | 3.50 | 3.30 | 2.61 | 2.66 |
| SR3 | Three-month SOFR | 2.75 | 2.55 | 1.42 | 1.77 |

### NYMEX

| Root | Product | Standard | Discount C | Lifetime | Pro |
|---|---|---|---|---|---|
| CL | Crude oil | 2.12 * | 2.12 * | 2.12 * | 2.12 * |
| QM | E-mini crude | 3.20 | 3.00 | 1.87 | 2.22 |
| MCL | Micro crude | 2.50 | 2.30 | 1.17 | 1.52 |
| HO, RB | Heating oil / RBOB | 3.50 | 3.30 | 2.17 | 2.52 |
| NG | Natural gas | 3.60 | 3.40 | 2.27 | 2.62 |
| QG | E-mini natural gas | 2.50 | 2.30 | 1.17 | 1.52 |
| MNG | Micro natural gas | 2.30 | 2.10 | 0.97 | 1.32 |
| PA, PL | Palladium / platinum | 3.58 | 3.38 | 2.25 | 2.60 |

\* Every schedule prints CL's all-in as 2.12, but its own components add up
to 3.50 / 3.30 / 2.17 / 2.52. One of the two numbers is wrong; ask before
trading CL.

### COMEX

| Root | Product | Standard | Discount C | Lifetime | Pro |
|---|---|---|---|---|---|
| GC, HG, SI | Gold / copper / silver | 3.60 | 3.40 | 2.27 | 2.62 |
| QO, QI, SIL | E-mini gold / mini silver / micro silver | 3.00 | 2.80 | 1.67 | 2.02 |
| MGC, MHG | Micro gold / micro copper | 2.60 | 2.40 | 1.27 | 1.62 |
| 1OZ | 1-ounce gold | 2.25 | 2.05 | 0.92 | 1.27 |

### CBOT

| Root | Product | Standard | Discount C | Lifetime | Pro |
|---|---|---|---|---|---|
| YM | E-mini Dow | 3.38 | 3.18 | 2.05 | 2.40 |
| MYM | Micro Dow | 1.04 | 0.94 | 0.66 | 0.77 |
| ZN | 10-year note | 2.80 | 2.60 | 1.47 | 1.82 |
| ZB | 30-year bond | 2.87 | 2.67 | 1.54 | 1.89 |
| ZF, ZT | 5-year / 2-year note | 2.65 | 2.45 | 1.32 | 1.67 |
| UB | Ultra bond | 2.82 | 2.62 | 1.49 | 1.84 |
| ZQ | 30-day fed funds | 2.96 | 2.76 | 1.63 | 1.98 |
| 10Y 30Y 5Y 2YR | Micro yield futures | 2.30 | 2.10 | 0.97 | 1.32 |
| ZC ZS ZW ZL ZM ZO ZR | Grains, oilseeds, oats, rice | 4.13 | 3.93 | 2.80 | 3.15 |
| KE | KC HRW wheat | 3.90 | 3.70 | 2.57 | 2.92 |
| XC, XK, XW | Mini corn / soybeans / wheat | 3.03 | 2.83 | 1.70 | 2.05 |

### Coinbase Derivatives

| Root | Product | Standard | Discount C | Lifetime | Pro |
|---|---|---|---|---|---|
| BIT, ET, SOL, XRP | Nano bitcoin / ether / Solana / XRP | 0.79 | 0.69 | 0.41 | 0.52 |

### ICE

| Root | Product | Standard | Discount C | Lifetime | Pro |
|---|---|---|---|---|---|
| CC CT KC OJ SB | Cocoa, cotton, coffee, orange juice, sugar | 4.10 | 3.90 | 2.77 | 3.12 |
| DX | US dollar index | 3.35 | 3.15 | 2.02 | 2.37 |

## Gaps in the schedules

- **The micro grains (MZC, MZS, MZW, MZM, MZL) are on no schedule,** though
  Ironbeam lists and quotes them. Their cost has to come from Ironbeam or
  from a statement.
- **A root is not unique across exchanges.** `SOL` and `XRP` are both a CME
  future and a Coinbase nano, at very different costs. `commission_per_contract`
  is keyed by root alone and cannot tell them apart.
- Anything traded that is not listed here costs `default` until it is
  configured. Ironbeam's daily statement shows the fees actually charged on
  each fill, and is the check on every figure above.
