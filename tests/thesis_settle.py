#!/usr/bin/env python3
"""memory_reconcile.settle_theses — the three outcomes only the ledger can see.

`thesis_check` on the broker MCP settles the two LIVE outcomes (the invalidation
fired, the objective was reached). This covers the rest, which are only visible
after the fact and therefore belong in the timer:

    unfilled   the order carrying the tag never filled and is terminal
    closed     the position went flat after the thesis opened
    expired    past the horizon the agent itself wrote

    python3 tests/thesis_settle.py

Builds its own temp journal.db + memory.db. Never touches live data.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aitrader import journal_db, memory_db as M, memory_reconcile, thesis as T  # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def main():
    tmp = tempfile.mkdtemp(prefix="thesis_settle_")
    jpath = os.path.join(tmp, "journal.db")
    mpath = os.path.join(tmp, "memory.db")
    jc = journal_db.get_db(jpath)
    mc = M.get_db(mpath)
    now = "2026-09-10T00:00:00Z"
    inval = T.normalize(1.0, side="buy")

    # (1) WIF: six orders, zero fills — the case the unfilled bucket exists for.
    journal_db.order_record(jc, now, "entry_wif_1", "WIF", "buy", qty=1000,
                            intent="breakout", status="canceled")
    M.thesis_add(mc, "2026-09-01T00:00:00Z", "WIF", client_tag="entry_wif_1",
                 side="buy", setup="breakout", invalidation=inval)

    # (2) NVDA: filled, and the position later went flat.
    journal_db.order_record(jc, now, "entry_nvda_1", "NVDA", "buy", qty=46,
                            intent="continuation", status="filled")
    journal_db.tx_upsert(jc, now, fill_id="f1", symbol="NVDA", side="buy", qty=46,
                         price=189.5, transaction_time="2026-09-02T14:00:00Z",
                         order_ref="entry_nvda_1")
    M.thesis_add(mc, "2026-09-02T14:00:00Z", "NVDA", client_tag="entry_nvda_1",
                 side="buy", setup="continuation", invalidation=inval)
    ep = M.episode_open(mc, now, "NVDA", "long", "2026-09-02T14:00:00Z", "f1",
                        entry_qty=46, entry_avg=189.5)
    M.episode_close(mc, now, ep["episode_id"], "2026-09-05T18:00:00Z", "f2",
                    exit_avg=196.0, realized_pnl=299.0)

    # (3) SOL: past the horizon the agent wrote, nothing else happened.
    M.thesis_add(mc, "2026-09-01T00:00:00Z", "SOL/USD", client_tag="entry_sol_1",
                 side="buy", setup="coiling", invalidation=inval,
                 horizon_utc="2026-09-08T00:00:00Z")

    # (4) AMD: filled, still holding, no horizon — must stay open.
    journal_db.order_record(jc, now, "entry_amd_1", "AMD", "buy", qty=10,
                            intent="pullback", status="filled")
    journal_db.tx_upsert(jc, now, fill_id="f3", symbol="AMD", side="buy", qty=10,
                         price=100.0, transaction_time="2026-09-09T14:00:00Z",
                         order_ref="entry_amd_1")
    M.thesis_add(mc, "2026-09-09T14:00:00Z", "AMD", client_tag="entry_amd_1",
                 side="buy", setup="pullback", invalidation=inval)

    # (5) A thesis opened AFTER the NVDA round trip closed must not be settled
    #     by that older episode.
    M.thesis_add(mc, "2026-09-09T20:00:00Z", "NVDA", client_tag="entry_nvda_2",
                 side="buy", setup="continuation", invalidation=inval)

    jc.close()
    check("five theses open before the sweep", len(M.theses_open(mc)) == 5,
          str(len(M.theses_open(mc))))

    stats = memory_reconcile.settle_theses(jpath, mc, now)
    print(f"\n  settle_theses -> {stats}\n")

    def status_of(tag):
        row = M.thesis_get(mc, client_tag=tag)
        return row["status"] if row else None

    check("cancelled order with no fill -> unfilled",
          status_of("entry_wif_1") == "unfilled", status_of("entry_wif_1"))
    check("position went flat -> closed",
          status_of("entry_nvda_1") == "closed", status_of("entry_nvda_1"))
    check("past its own horizon -> expired",
          status_of("entry_sol_1") == "expired", status_of("entry_sol_1"))
    check("filled and still held -> stays open",
          status_of("entry_amd_1") == "open", status_of("entry_amd_1"))
    check("an OLDER episode does not settle a NEWER thesis",
          status_of("entry_nvda_2") == "open", status_of("entry_nvda_2"))
    check("counts agree with the rows",
          stats == {"unfilled": 1, "closed": 1, "expired": 1, "still_open": 2},
          str(stats))

    print("re-running must converge, not re-settle:")
    again = memory_reconcile.settle_theses(jpath, mc, now)
    check("second pass settles nothing new",
          again["unfilled"] == 0 and again["closed"] == 0 and again["expired"] == 0,
          str(again))
    check("the two open theses are still open", again["still_open"] == 2, str(again))
    check("resolutions unchanged", status_of("entry_wif_1") == "unfilled")

    print("\nthe unfilled bucket is visible in the tally, not hidden:")
    stats_bo = M.setup_stats(mc, "breakout")
    check("breakout shows 1 unfilled of 1", stats_bo["unfilled"] == 1 and stats_bo["n"] == 1,
          str(stats_bo["by_status"]))
    stats_cont = M.setup_stats(mc, "continuation")
    check("continuation shows 1 closed and 1 still open",
          stats_cont["closed"] == 1 and stats_cont["open"] == 1,
          str(stats_cont["by_status"]))

    mc.close()
    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    print(f"temp dir: {tmp}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
