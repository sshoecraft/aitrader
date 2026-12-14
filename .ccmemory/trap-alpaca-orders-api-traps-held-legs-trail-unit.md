---
name: trap-alpaca-orders-api-traps-held-legs-trail-unit
description: Alpaca orders API traps found on paper 2026-12-14: open listing omits held bracket legs; PATCH trail uses the order's own unit; crypto tif GTC/IOC on…
metadata:
  type: project
tags: [trap, alpaca, orders, bracket, trailing-stop, crypto]
---

Found trading brackets, trailing stops, crypto and partial fills through aitrader's Alpaca backend (`tests/alpaca_paper_orders.py --extended`), 2026-12-14:

1. **`GET /v2/orders?status=open&nested=true` leaves out `held` legs.** Once a bracket's entry fills, the listing shows the target leg alone, at top level, and the stop (status `held`) is absent. The held leg is only seen through `GET /v2/orders/<entry>?nested=true`. The backend's `open_rows` now reads held legs from their entry (known from `legs.json`).
2. **`PATCH /v2/orders/{id}` `trail` is read in the order's own unit.** `trail=0.50` sent to a `trail_percent=5` order made a 0.5% trail. A unit change is impossible; cancel and replace. The backend refuses the wrong unit.
3. **A bracket leg's client_order_id is Alpaca's (a UUID)**, not ours; its owner is known only through the entry. A trade-stream event for a leg can arrive before the placement answer records the legs; caching "nobody" then stuck the leg as not ours (order_ref None, modify refused). Never cache an unknown owner for an `order_class` bracket/oto/oco order.
4. **Crypto orders take tif GTC or IOC only**; DAY is a 422 (code 42210000). Refuse before sending.
5. **Cancelling one leg of a filled bracket cancels the other** (OCO), held stop included.
6. **Partial fills are real on paper**: a 1,500-share marketable LMT on F filled in 2-4 FILL activities; the order can read `filled` before the activities are readable, so poll executions until they sum to the filled qty.
7. A paper test that stops half way leaves positions and legs the next run's fresh backend does not own; `tests/alpaca_paper_inspect.py --cancel-raw ID --close SYM --tif GTC` cleans up.

Related: [[compiled-alpaca-adapter]], [[compiled-alpaca-data-feed-and-paper-behavior]].
