"""Cycle validator — did the mechanical obligations actually happen?

Reads the cycle ledger (`cycles.db`, written by `cycle_ledger.py`) and reports,
per cycle, which of the loop's MECHANICAL obligations were met. Every check here
is a statement about EVENTS — which tool was called, whether it returned, how many
times — and every one of them is currently enforced by asking the model to police
itself in prose, once per cycle, forever. That self-policing is a third of the
deployed prompt and it is the attention tax.

WHAT THIS DOES NOT DO (CLAUDE.md section 2, and the line is load-bearing):
it NEVER validates cognition. It does not decide whether a thesis was falsified,
whether a blocking number was persuasive, whether a swing point was real, whether
enough of an objective was captured, whether concentration was justified, or
whether an exit should have happened. Encoding any of those would rebuild the
inversion this project exists to reject — the same screener, just inside a parser
instead of a strategy module. If a proposed check needs a threshold or an opinion
about the market, it does not belong here.

It also GATES nothing. Nothing in this module can refuse an order, block a cycle,
or change what the agent does next. It reports. Same posture as the transactions
ledger: surface, never gate.

Two consumers:
  - telemetry for the clause registry — a clause whose observable never fails on
    either node for weeks is a migration candidate, which is the only removal
    criterion this project has that does not require waiting for a loss;
  - a single positive correction line for the harness hook ("Next required
    action: call wait_seconds(seconds=N)") — the proven one-clean-example form,
    never a negative example (weak models template off the last example they saw).
"""

__version__ = "0.1.0"

import json

from aitrader import cycle_db

# The scheduler's blocking waits — a cycle is not over until one RETURNS.
WAIT_TOOLS = set(cycle_db and ("wait_seconds", "wait_until",
                               "wait_until_market_open", "wait_until_session_close"))

# Tools that place or change an order. Each must carry a deterministic client tag
# so a relaunched agent recognizes its own in-flight orders (CLAUDE.md section 6).
ORDER_TOOLS = ("place_market_order", "place_limit_order", "place_stop_order",
               "place_bracket_order", "modify_order", "close_position")

CHECKS = (
    "ready_first",       # broker_status called before anything else
    "reconcile_read",    # positions AND orders pulled from the broker
    "survey_calls",      # 2 x T rank_instruments for T types with a path
    "journaled",         # journal_write called exactly once
    "wait_returned",     # a wait tool was called AND returned
    "orders_tagged",     # every order call carried a client_tag
)


def _facts(ev):
    try:
        return json.loads(ev["facts"] or "{}")
    except (ValueError, TypeError):
        return {}


def _args(ev):
    try:
        return json.loads(ev["args"] or "{}")
    except (ValueError, TypeError):
        return {}


def validate_cycle(conn, cycle_id):
    """Return {check: True|False|None} plus context. None = not applicable to this
    cycle (e.g. no order was placed, so `orders_tagged` cannot fail)."""
    events = cycle_db.events_read(conn, cycle_id)
    row = conn.execute("SELECT * FROM cycles WHERE cycle_id = ?", (cycle_id,)).fetchone()
    tools = [e["tool"] for e in events if e["source"] == "mcp"]
    result = {c: None for c in CHECKS}
    detail = {"cycle_id": cycle_id, "events": len(events)}

    if not events:
        return result, detail

    # READY — broker_status is the first AGENT-TOOL call of the cycle and reported
    # connected. Harness actions (ToolSearch loading a deferred schema, a Bash
    # scratch script) are not loop steps and must not displace it: ToolSearch
    # necessarily precedes the first MCP call of a session.
    agent_events = [e for e in events if e["source"] == "mcp"]
    detail["agent_events"] = len(agent_events)
    if agent_events:
        first = agent_events[0]
        result["ready_first"] = (first["tool"] == "broker_status"
                                 and bool(_facts(first).get("connected")))

    # RECONCILE — the broker was actually asked for positions and open orders.
    result["reconcile_read"] = ("get_positions" in tools and "get_orders" in tools)

    # SURVEY — T = types whose snapshot returned a path; 2 ranking calls per type.
    snap = next((e for e in events if e["tool"] in
                 ("get_all_snapshots", "get_type_snapshots")), None)
    if snap is not None:
        per_type = _facts(snap).get("per_type") or {}
        T = sum(1 for v in per_type.values()
                if isinstance(v, dict) and v.get("path") and not v.get("error"))
        ranks = sum(1 for t in tools if t == "rank_instruments")
        detail["types_with_path"], detail["rank_calls"], detail["rank_expected"] = T, ranks, 2 * T
        # Only meaningful once a type actually produced a file.
        result["survey_calls"] = (ranks >= 2 * T) if T else None

    # JOURNAL — exactly once, and it must have returned.
    jw = [e for e in events if e["tool"] == "journal_write" and e["ok"]]
    detail["journal_writes"] = len(jw)
    result["journaled"] = (len(jw) == 1)

    # WAKE — a wait was called AND returned. The ledger already models this: a
    # cycle with no returned wait was never closed.
    result["wait_returned"] = bool(row and row["ended_at"])
    if row and row["waited_seconds"] is not None:
        detail["waited_seconds"] = row["waited_seconds"]

    # ORDERS — every order-placing call carried a client tag.
    placed = [e for e in events if e["tool"] in ORDER_TOOLS]
    if placed:
        tagged = sum(1 for e in placed
                     if _args(e).get("client_tag") or _facts(e).get("client_tag"))
        detail["orders"], detail["orders_tagged"] = len(placed), tagged
        result["orders_tagged"] = (tagged == len(placed))

    return result, detail


def next_required_action(result):
    """One POSITIVE line naming the next mechanical action, or None if the cycle
    is mechanically complete. Never a prohibition and never a list — a weak model
    templates off the last example it saw, so it must see a correct call form.
    """
    if result.get("ready_first") is False:
        return "Next required action: call `broker_status` and write the READY line before anything else."
    if result.get("reconcile_read") is False:
        return "Next required action: call `get_positions` and `get_orders(status=\"open\")`."
    if result.get("survey_calls") is False:
        return "Next required action: call `rank_instruments` for each type with a snapshot path — one floorless, then one floored."
    if result.get("journaled") is False:
        return "Next required action: call `journal_write(kind=\"reconcile\", body=<this cycle's reasoning>)` once."
    if result.get("wait_returned") is False:
        return "Next required action: call `wait_seconds(seconds=N)` and let it return."
    return None


def validate_recent(conn, limit=50, since=None):
    """Validate the most recent cycles. Returns (rows, totals)."""
    rows = []
    for c in cycle_db.cycles_read(conn, limit=limit, since=since):
        res, det = validate_cycle(conn, c["cycle_id"])
        rows.append({"cycle_id": c["cycle_id"], "started_at": c["started_at"],
                     "journal_id": c["journal_id"], **res, **det})
    totals = {}
    for c in CHECKS:
        vals = [r[c] for r in rows if r.get(c) is not None]
        totals[c] = {"applicable": len(vals), "passed": sum(1 for v in vals if v),
                     "failed": sum(1 for v in vals if not v)}
    return rows, totals
