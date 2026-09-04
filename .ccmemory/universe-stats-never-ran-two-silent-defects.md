---
name: universe-stats-never-ran-two-silent-defects
description: 1.70.1: ret20/pos52/atr_pct/sector NEVER reached the survey — runner crashed nightly for 6 weeks (BrokerRouter(settings())), and behind it rows were…
metadata:
  type: project
tags: [universe_stats, survey, silent-failure, timer, 1.70.1]
---

# The multi-horizon columns never existed

2026-09-04, found while deciding whether to widen the survey's mandated lenses:
a trend lens on `ret20` or `pos52` returns nothing if the column is absent, so
the first check was whether itrader's `snapshots_stock.csv` carried them.
It did not. It never had.

## Two defects, one hiding the other

1. **`bin/aitrader-universe` built `BrokerRouter(settings())`** — a Settings
   object where the router wants a broker. Every nightly run since install
   died with `'Settings' object has no attribute 'get_available_types'`.
   `universe.db` on itrader: 16 KB, empty, mtime = creation day (Jul 26).
2. **`refresh_type` keyed rows by `str(asset_type)`** = `"AssetType.STOCK"`,
   while `snapshot_type_to_csv` asks `load_for_type(conn, "stock")`. Found
   only by running the fixed runner live against a scratch db: 39/40 stored,
   wrong key. Fixing (1) alone would have yielded a full db and a survey CSV
   still without the columns.

## Why six weeks of silence

The join is additive BY DESIGN ("a node that has never run the job is
unaffected"), so absence looked like a fresh node, not a failure. A timer
unit's failure goes to the user journal and nowhere else. And the doc claimed
the pull was "verified at deploy" — it was not; only the arithmetic was.
Meanwhile the constitution's step 3 kept offering `ret20/pos52/atr_pct/sector`
to the agent as lenses "that work on a shut tape". Every survey since 1.5x was
single-session only, which is exactly the "what jumped today" failure the
module was built to end.

## The lesson

**An additive/optional data path needs a positive liveness check, not just
"no error".** Verify the presence of the columns at the consumer, not the
exit code at the producer. For this one:

    ls -la ~/.local/state/aitrader/universe.db          # mtime = last night
    head -1 ~/.local/state/aitrader/snapshots_stock.csv  # has ret20 ... industry

Also: a timer script that needs a broker uses `aitrader.mcp.broker_server.
broker()` — never constructs a router by hand. `tests/installer_coverage.py`
now refuses a `bin/` script that does. `tests/universe_stats_store.py` drives
`refresh_type` with the enum and reads back as the survey does.

## Follow-through

After deploy the first real population is the 21:30 CDT timer run (or run
`aitrader-universe` by hand once; ~66 batches of 200). Only THEN does the
`docs/universe-stats.md` "Open work" item apply: relax step 3(c)'s fixed lens
string once the columns are live. Related: [[stock-universe-carried-warrants-rights-units]].
