---
name: compiled-ibkr-futures-portfolio-units-traps
description: IBKR PortfolioItem.marketPrice is dollars for cents-quoted futures (MZW 6.27 vs 646); derive from marketValue/(qty x point_value); P&L% sign fix. 1.8…
metadata:
  type: project
tags: [compiled, ibkr, futures, units, trap]
---

# IBKR cents-quoted futures: the portfolio row is in dollars (assorted tail: single note)

Group was a one-note `assorted` tail; topic is IBKR futures price units.

## `PortfolioItem.marketPrice` is dollars, everything else is cents (`trap-ibkr-portfolio-marketprice-is-dollars-for-cents-futures`)
For the 12 cents-quoted roots (priceMagnifier 100), every futures price IBKR returns is in cents EXCEPT the portfolio row: `PortfolioItem.marketPrice` is dollars per unit, and `averageCost` is dollars per contract. Observed live 2026-10-23 for a short 3 MZW: marketPrice 6.27153825, marketValue -9407.31, entry 628.348 (avg_cost / point_value), stop/limit orders 646 / 595 cents.

The `ibkr.py` comment written in 1.76.2 assumed marketPrice was already in cents; nobody checked it against a live position. The dashboard showed 2,490% heat and 9,377% to-limit (6.27 vs 646), and the agent's `get_positions` carried the same mismatch. Fixed 1.80.3.

How to apply: a position's quoted price is `marketValue / (qty x futures.point_value(root))`; marketValue is dollars for every contract. When a units comment says "X is in quoted units", check it against a live row before building on it.

Second defect, same pass: P&L % was P&L over signed cost basis, so every short showed the wrong sign. Divide by |cost|.

Related: [[trap-ibkr-futures-quoted-in-cents-price-magnifier]].
