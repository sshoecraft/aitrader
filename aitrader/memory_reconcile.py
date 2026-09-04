"""Memory reconciler — derives the settled record from the fills ledger.

Runs as its own oneshot timer (`bin/aitrader-memory`), OUTSIDE the agent loop,
so it runs whether or not the agent wakes and the model can neither skip it nor
malform it. Reads `journal.db` (never writes it); writes `memory.db` only.

Everything here is arithmetic over facts the broker already gave us:

  episodes    replay signed fills per symbol — position leaves flat, returns to
              flat. The unit `positions_of_record` cannot hold, since that table
              is PK'd on symbol and upserted (4 rows against 73 traded symbols on
              atrader — every earlier thesis overwritten or lost on close).
  decisions   one per episode-opening entry, carrying a CODE-DERIVED `expected`
              block. The agent's WRONG-IF / WORTH prose is joined when present
              and is an ENRICHMENT, never a dependency: 5 rows across both live
              nodes carry those tags today, so a design that needed them would
              score nothing.
  evidence    one row per fill that bore on the decision — the outcome is never
              reduced to a single unexplained string.
  counters    per-symbol totals folded from the above, including the fills-less
              orders that are currently recorded nowhere (the WIF fact: six
              orders, zero fills).

WHAT THIS DOES NOT DO (CLAUDE.md section 2): it never says a trade was good, never
ranks instruments by quality, never gates anything. A decision's terminal status
names WHICH OBSERVABLE ENDED IT — the agent's own stop fired, or it closed in
profit, or the agent exited before invalidation — not whether the idea had merit.
"""

__version__ = "0.1.0"

import json
import re
import sqlite3

from aitrader import memory_db

# A position within this fraction of its own peak size counts as flat. Crypto
# fees come out of the asset, so a "closed" position routinely leaves a dust
# remainder (199.759999999 against a 200 entry) and exact-zero would leave every
# crypto episode open forever. Dust closures are COUNTED and reported by
# rebuild() rather than being silently folded in.
DUST_FRACTION = 0.01

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)

# The FACTUAL exit labels the broker sync writes off the order type. Matched
# EXACTLY, never as a substring: `transactions.reason` falls back to the agent's
# own prose when the sync cannot classify the exit, and that prose says things
# like "EXIT on falsified mechanism, NOT on the stop" — a substring search for
# "stop" reads that as a stop-out and records the precise opposite of what
# happened. It misclassified 26 of itrader's 29 episodes before this was fixed.
STOP_LABELS = ("stopped out", "stop loss", "stop-loss")

# A level inside a WORTH: tag, e.g. "WORTH: 1.28 target" / "WORTH: to $105".
WORTH_LEVEL_RE = re.compile(r"WORTH:[^\n]*?\$?(\d+(?:\.\d+)?)", re.I)
# An ISO date inside a WORTH: tag — the catalyst/horizon the agent named.
WORTH_DATE_RE = re.compile(r"WORTH:[^\n]*?(\d{4}-\d{2}-\d{2})", re.I)
WRONG_IF_LEVEL_RE = re.compile(r"WRONG-IF:[^\n]*?\$?(\d+(?:\.\d+)?)", re.I)


def open_journal(path):
    """Read-only connection to the diary. We never write it."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def is_dust(position, peak):
    return abs(position) <= DUST_FRACTION * max(abs(peak), 1e-12)


def signed(fill):
    qty = float(fill["qty"] or 0)
    return qty if str(fill["side"]).lower() == "buy" else -qty


def looks_like_client_tag(ref):
    """A broker UUID in order_ref means no client_tag was set on that order —
    it identifies the order but carries no intent, so it makes a poor decision
    id. (Only 112 of atrader's 724 fills carry a real tag; the crypto bracket's
    stop leg was one source of that, fixed in alpaca.py 0.7.1.)"""
    return bool(ref) and not UUID_RE.match(str(ref))


def build_episodes(fills):
    """Replay one symbol's fills into episodes. Pure function over the ledger.

    Returns a list of dicts. An episode opens when the running position leaves
    flat and closes when it returns (within dust). A position still open at the
    end of the ledger yields an episode with status 'open'.
    """
    episodes, current, position, peak = [], None, 0.0, 0.0
    for fill in fills:
        delta = signed(fill)
        if current is None:
            current = {
                "symbol": fill["symbol"],
                "asset_type": fill.get("asset_type"),
                "direction": "long" if delta > 0 else "short",
                "opened_at": fill["transaction_time"],
                "open_fill_id": fill["fill_id"],
                "entry_qty": 0.0, "entry_notional": 0.0,
                "exit_qty": 0.0, "exit_notional": 0.0,
                "fills": [], "closed_by_dust": False,
            }
            position, peak = 0.0, 0.0
        current["fills"].append(fill)
        opening_side = 1 if current["direction"] == "long" else -1
        price = float(fill["price"] or 0)
        qty = abs(float(fill["qty"] or 0))
        if (delta > 0) == (opening_side > 0):
            current["entry_qty"] += qty
            current["entry_notional"] += qty * price
        else:
            current["exit_qty"] += qty
            current["exit_notional"] += qty * price
        position += delta
        peak = max(peak, abs(position))

        if position == 0 or is_dust(position, peak):
            current["closed_by_dust"] = position != 0
            current["closed_at"] = fill["transaction_time"]
            current["close_fill_id"] = fill["fill_id"]
            current["status"] = "closed"
            episodes.append(finish(current))
            current, position, peak = None, 0.0, 0.0

    if current is not None:
        current["closed_at"] = None
        current["close_fill_id"] = None
        current["status"] = "open"
        episodes.append(finish(current))
    return episodes


def finish(episode):
    """Averages and gross realized P&L. GROSS: the ledger carries no fees, and
    crypto fees come out of the asset — so this is what the fill prices say, not
    a broker P&L figure."""
    entry_qty, exit_qty = episode["entry_qty"], episode["exit_qty"]
    episode["entry_avg"] = (episode["entry_notional"] / entry_qty) if entry_qty else None
    episode["exit_avg"] = (episode["exit_notional"] / exit_qty) if exit_qty else None
    if episode["entry_avg"] is not None and episode["exit_avg"] is not None:
        matched = min(entry_qty, exit_qty)
        spread = episode["exit_avg"] - episode["entry_avg"]
        if episode["direction"] == "short":
            spread = -spread
        episode["realized_pnl"] = spread * matched
    else:
        episode["realized_pnl"] = None
    return episode


def exit_was_a_stop(episode):
    """Did the agent's own protective stop end this?

    Two STRUCTURAL signals only — the order's identity, and the sync's factual
    exit label matched exactly. Never a substring search over `reason`, which
    carries free prose (see STOP_LABELS).
    """
    entry_ref = str(episode["fills"][0].get("order_ref") or "")
    for fill in reversed(episode["fills"]):
        ref = str(fill.get("order_ref") or "")
        label = str(fill.get("reason") or "").strip().lower()
        if entry_ref and ref in (f"{entry_ref}_sl", f"{entry_ref}_sl2"):
            return True, f"protective stop {ref} filled"
        if ref.lower().startswith("sl_"):
            return True, f"protective stop {ref} filled"
        if label in STOP_LABELS:
            return True, f"exit labelled '{label}' by the broker sync"
    return False, None


def derive_expected(episode, thesis):
    """The `expected` block — written by CODE, never by the model.

    invalidation: the WRONG-IF level when the agent recorded one, else the price
    its own protective stop actually filled at (observable after the fact only).
    objective/horizon: parsed from the WORTH: tag when present. All three may be
    null, and a null is recorded honestly rather than invented.
    """
    expected = {"invalidation": None, "objective": None, "horizon": None,
                "source": "code-derived from the fills ledger"}
    if thesis:
        wrong = WRONG_IF_LEVEL_RE.search(thesis)
        worth = WORTH_LEVEL_RE.search(thesis)
        when = WORTH_DATE_RE.search(thesis)
        if wrong:
            expected["invalidation"] = float(wrong.group(1))
        if worth:
            expected["objective"] = float(worth.group(1))
        if when:
            expected["horizon"] = when.group(1)
    stopped, _ = exit_was_a_stop(episode)
    if expected["invalidation"] is None and stopped and episode.get("exit_avg"):
        expected["invalidation"] = episode["exit_avg"]
        expected["source"] = "invalidation observed from the stop fill (none pre-registered)"
    return expected


def classify(episode):
    """Which observable ended it. Returns (status, resolution).

    Deliberately NOT a verdict on the idea: 'failed' means the agent's own
    invalidation fired, 'abandoned' means it exited before that point.
    """
    if episode["status"] == "open":
        return "open", None
    stopped, how = exit_was_a_stop(episode)
    pnl = episode.get("realized_pnl")
    if stopped:
        return "failed", f"invalidation fired — {how}"
    if pnl is not None and pnl > 0:
        return "succeeded", f"closed in profit ({pnl:+.2f} gross) without the stop firing"
    if pnl is not None:
        return "abandoned", f"exited before invalidation ({pnl:+.2f} gross)"
    return "abandoned", "closed with no matched exit price"


# Factual labels the sync writes; anything else in `reason` is the agent's prose.
FACTUAL_LABELS = set(STOP_LABELS) | {"manual", "take profit", "take-profit", ""}


def rationale_for(journal, symbol, episode):
    """The agent's own prose for THIS episode, when it wrote any.

    Preferred source is the ENTRY FILL's `reason`, because it is attached to the
    fill and therefore survives a re-entry. `positions_of_record` is the fallback
    only: it is PK'd on symbol and upserted, so the fourth AAVE thesis overwrites
    the first and closing the position loses it entirely — 4 rows against 73
    traded symbols on atrader. Neither source is the journal, which is the
    restatement pile this store exists to replace.
    """
    entry_reason = str((episode["fills"][0].get("reason") or "")).strip()
    if entry_reason and entry_reason.lower() not in FACTUAL_LABELS:
        return entry_reason
    found = rows(journal,
                 "SELECT thesis, entry_rationale FROM positions_of_record WHERE symbol = ?",
                 (symbol,))
    if not found:
        return None
    row = found[0]
    text = " ".join(t for t in (row.get("thesis"), row.get("entry_rationale")) if t)
    return text or None


def rebuild(journal_path, memory_conn, now, account=None, broker=None):
    """Derive the whole store from the ledger. Idempotent: reruns converge
    (episodes key on open_fill_id, evidence on dedupe_key, counters are absolute).
    """
    journal = open_journal(journal_path)
    memory_db.meta_init(memory_conn, now, account=account, broker=broker)

    fills = rows(journal,
                 "SELECT * FROM transactions ORDER BY transaction_time, fill_id")
    by_symbol = {}
    for fill in fills:
        by_symbol.setdefault(fill["symbol"], []).append(fill)

    stats = {"symbols": 0, "fills": len(fills), "episodes": 0, "episodes_open": 0,
             "episodes_dust_closed": 0, "decisions": 0, "evidence": 0,
             "resolved": {"succeeded": 0, "failed": 0, "abandoned": 0,
                          "stalled": 0, "open": 0},
             "expectation_source": {"pre_registered": 0, "observed_stop": 0, "none": 0},
             "decision_ids_from_tag": 0, "decision_ids_synthesized": 0}

    for symbol, symbol_fills in by_symbol.items():
        stats["symbols"] += 1
        episodes = build_episodes(symbol_fills)
        counters = {"episodes": 0, "entries": 0, "exits": 0, "stopped_out": 0,
                    "realized_pnl": 0.0, "wins": 0, "losses": 0}
        first_at = symbol_fills[0]["transaction_time"]
        last_at = symbol_fills[-1]["transaction_time"]

        for episode in episodes:
            stats["episodes"] += 1
            thesis = rationale_for(journal, symbol, episode)
            if episode["closed_by_dust"]:
                stats["episodes_dust_closed"] += 1
            stored = memory_db.episode_open(
                memory_conn, now, symbol, episode["direction"], episode["opened_at"],
                episode["open_fill_id"], asset_type=episode.get("asset_type"),
                entry_qty=episode["entry_qty"], entry_avg=episode["entry_avg"])
            episode_id = stored["episode_id"]

            status, resolution = classify(episode)
            if episode["status"] == "closed":
                memory_db.episode_close(
                    memory_conn, now, episode_id, episode["closed_at"],
                    episode["close_fill_id"], exit_avg=episode["exit_avg"],
                    realized_pnl=episode["realized_pnl"])
                counters["episodes"] += 1
                if episode["realized_pnl"] is not None:
                    counters["realized_pnl"] += episode["realized_pnl"]
                    if episode["realized_pnl"] > 0:
                        counters["wins"] += 1
                    else:
                        counters["losses"] += 1
            else:
                stats["episodes_open"] += 1

            entry_fill = episode["fills"][0]
            ref = entry_fill.get("order_ref")
            if looks_like_client_tag(ref):
                decision_id = str(ref)
                stats["decision_ids_from_tag"] += 1
            else:
                decision_id = f"ep:{episode['open_fill_id']}"
                stats["decision_ids_synthesized"] += 1

            expected = derive_expected(episode, thesis)
            if expected["invalidation"] is not None:
                if expected["source"].startswith("code-derived"):
                    stats["expectation_source"]["pre_registered"] += 1
                else:
                    stats["expectation_source"]["observed_stop"] += 1
            else:
                stats["expectation_source"]["none"] += 1

            memory_db.decision_write(
                memory_conn, now, decision_id, symbol, episode["direction"],
                episode["opened_at"], episode_id=episode_id,
                qty=episode["entry_qty"], entry_price=episode["entry_avg"],
                expected=expected, rationale_llm=thesis)
            stats["decisions"] += 1

            for fill in episode["fills"]:
                is_entry = (signed(fill) > 0) == (episode["direction"] == "long")
                counters["entries" if is_entry else "exits"] += 1
                if is_entry:
                    kind = "eligible_neutral"
                elif status == "failed":
                    kind = "contradict"
                elif status == "succeeded":
                    kind = "support"
                else:
                    kind = "eligible_neutral"
                memory_db.evidence_add(
                    memory_conn, decision_id, kind, fill["transaction_time"], "fill",
                    detail={"side": fill["side"], "qty": fill["qty"],
                            "price": fill["price"], "order_ref": fill.get("order_ref")},
                    dedupe_key=f"{decision_id}|{fill['fill_id']}")
                stats["evidence"] += 1

            if status == "failed":
                counters["stopped_out"] += 1
            memory_db.decision_resolve(
                memory_conn, now, decision_id, status, resolution=resolution,
                resolved_at=episode.get("closed_at"))
            stats["resolved"][status] = stats["resolved"].get(status, 0) + 1

        unfilled = rows(journal,
                        """SELECT COUNT(*) AS n FROM orders_of_record o
                           WHERE o.symbol = ?
                             AND NOT EXISTS (SELECT 1 FROM transactions t
                                             WHERE t.order_ref = o.client_tag)""",
                        (symbol,))[0]["n"]
        memory_db.instrument_upsert(
            memory_conn, now, symbol,
            asset_type=(symbol_fills[0].get("asset_type") or None),
            first_traded=first_at, last_traded=last_at,
            episodes=counters["episodes"], entries=counters["entries"],
            exits=counters["exits"], stopped_out=counters["stopped_out"],
            unfilled_orders=unfilled, realized_pnl=counters["realized_pnl"],
            wins=counters["wins"], losses=counters["losses"], last_verified=now)

    # Symbols that were ORDERED but never filled have no episode and would other-
    # wise be invisible — exactly the WIF case (six orders, zero fills, and the
    # journal booked it at 18.3% of equity). Give them a counter row too.
    for row in rows(journal,
                    """SELECT o.symbol AS symbol, COUNT(*) AS n
                       FROM orders_of_record o
                       WHERE NOT EXISTS (SELECT 1 FROM transactions t
                                         WHERE t.order_ref = o.client_tag)
                       GROUP BY o.symbol"""):
        if row["symbol"] not in by_symbol:
            memory_db.instrument_upsert(memory_conn, now, row["symbol"],
                                        unfilled_orders=row["n"], last_verified=now)

    journal.close()
    return stats


def sweep(memory_conn, now, retire_cutoff, expire_cutoff):
    """Structural staleness: retire unobserved lessons, expire dead intentions.
    Time and re-verification only — markets have no epoch, and a regime term
    would be an opinion living in code."""
    retired = memory_db.lesson_sweep(memory_conn, now, retire_cutoff)
    memory_db.intention_expire(memory_conn, now, expire_cutoff)
    return {"lessons_retired": retired}


# ── theses ─────────────────────────────────────────────────────────────────

UNFILLED_ORDER_STATUSES = ("canceled", "cancelled", "rejected", "expired")


def settle_theses(journal_path, memory_conn, now):
    """Close out theses whose outcome the LEDGER already settled.

    `thesis_check` on the broker MCP handles the two live outcomes — the
    invalidation firing and the objective being reached. This handles the three
    that are only visible from the record afterwards, and it runs in the timer
    because encoding is not a decision the agent makes:

      unfilled  the order carrying this tag never produced a fill and has
                reached a terminal non-filled state. Counted, never hidden: six
                orders and zero fills on one name, while the journal booked it
                at 18.3% of equity, is exactly the blindness `unfilled_orders`
                was added for.
      closed    the position went flat after the thesis opened. The thesis was
                neither proven wrong nor reached — the agent exited on its own
                judgement, which is a legitimate and different outcome.
      expired   past the horizon the agent itself wrote, still unresolved.

    Nothing here judges whether any of those was the right call.
    """
    journal = open_journal(journal_path)
    stats = {"unfilled": 0, "closed": 0, "expired": 0, "still_open": 0}

    for row in memory_db.theses_open(memory_conn, limit=1000):
        tag = row["client_tag"]
        opened_at = row["opened_at"]

        if tag:
            filled = rows(journal,
                          "SELECT 1 FROM transactions WHERE order_ref = ? LIMIT 1",
                          (tag,))
            if not filled:
                order = rows(journal,
                             "SELECT status FROM orders_of_record WHERE client_tag = ?",
                             (tag,))
                status = (order[0]["status"] or "").strip().lower() if order else ""
                if status in UNFILLED_ORDER_STATUSES:
                    memory_db.thesis_resolve(
                        memory_conn, now, row["thesis_id"], "unfilled",
                        resolution=f"order {status} without a fill")
                    stats["unfilled"] += 1
                    continue

        # A round trip that closed after this thesis opened settles it. Episodes
        # are derived from broker fills, so this is the ledger's own verdict.
        closed = memory_db.rows_of(memory_db.exec_retry(
            memory_conn,
            """SELECT closed_at FROM episodes
               WHERE symbol = ? AND status = 'closed' AND closed_at >= ?
               ORDER BY closed_at LIMIT 1""",
            (row["symbol"], opened_at)))
        if closed:
            memory_db.thesis_resolve(
                memory_conn, now, row["thesis_id"], "closed",
                resolution=f"position flat at {closed[0]['closed_at']}")
            stats["closed"] += 1
            continue

        horizon = row["horizon_utc"]
        if horizon and str(horizon) <= str(now):
            memory_db.thesis_resolve(
                memory_conn, now, row["thesis_id"], "expired",
                resolution=f"past its own horizon {horizon}")
            stats["expired"] += 1
            continue

        stats["still_open"] += 1

    return stats
