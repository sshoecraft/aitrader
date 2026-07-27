"""Cycle ledger reader — records what the tools did, so the model needn't.

Runs as its own oneshot timer (`bin/aitrader-cycle-ledger`), OUTSIDE the agent
loop, so it runs whether or not the agent wakes and the model can neither skip it
nor malform it. Reads the Claude Code session transcripts for the run dir
READ-ONLY and writes `cycles.db` only.

Everything here is transcription of facts the session already produced:

  cycles        one row per wake. A cycle STARTS at the first tool call after a
                returned wait (or at session start) and ENDS when a `wait_*` tool
                RETURNS — the constitution's own definition of a cycle boundary
                ("the cycle ends with a RETURNED wait, not with a plan to wait").
                A cycle with no returned wait stays open, which is itself the
                observable behind `atrader-announces-sleep-without-emitting-wait-call`.
  cycle_events  one row per tool call, in transcript order, with the named values
                its result returned — snapshot path and count, the movers a
                ranking returned, an order's broker id, a wait's waited_seconds,
                the journal row id, the exact search query that was run.

WHAT THIS DOES NOT DO (CLAUDE.md section 2): it never decides, ranks, scores or
gates anything. It does not judge whether a cycle was good, whether a thesis was
sound, whether a blocking number was persuasive, or whether a trade had merit. It
records WHICH OBSERVABLES OCCURRED. `ok` says the tool returned or errored — not
that the call was wise. The one judgement-shaped field, `closed_by`, names which
tool ended the cycle; it does not say the cadence was correct.

Why it exists: step 6 currently makes the model reproduce every artifact in full
into the journal, which is both an attention tax and the journal-poisoning engine
(217 thesis assertions against 11 records of being wrong, one belief becoming
dozens of documents). The harness already sees every tool call. Recording them
here is storage and observability; the journal then carries only what the tools
cannot produce.
"""

__version__ = "0.1.0"

import json
import os

from aitrader import cycle_db

# Tools whose RETURN closes a cycle (the scheduler's blocking waits).
WAIT_TOOLS = ("wait_seconds", "wait_until", "wait_until_market_open",
              "wait_until_session_close")

# Result keys worth lifting verbatim per tool family. Anything not named here is
# still recorded via the generic pass below; this list just guarantees the
# high-value observables are present under stable names.
SCALAR_KEYS = (
    "count", "connected", "as_of", "open_types", "path", "asset_type",
    "waited_seconds", "woke_reason", "target", "id", "ts", "unique_movers",
    "universe", "client_tag", "order_id", "status", "symbol", "side", "qty",
    "equity", "cash", "buying_power", "filled_qty", "filled_avg_price",
)


def transcript_dir(run_dir, home=None):
    """Claude Code stores a project's transcripts under ~/.claude/projects/<slug>,
    where the slug is the absolute path with '/' and '.' both replaced by '-'."""
    home = home or os.path.expanduser("~")
    slug = run_dir.replace("/", "-").replace(".", "-")
    return os.path.join(home, ".claude", "projects", slug)


def session_files(tdir):
    """Transcript files, oldest first. Missing dir is not an error — a node that
    has never run simply has no cycles to record."""
    if not os.path.isdir(tdir):
        return []
    out = []
    for name in os.listdir(tdir):
        if name.endswith(".jsonl"):
            p = os.path.join(tdir, name)
            if os.path.isfile(p):
                out.append(p)
    return sorted(out, key=lambda p: os.path.getmtime(p))


def short_tool(name):
    """mcp__broker__get_positions -> (get_positions, "mcp").

    The source matters downstream: ToolSearch, Bash, Read and friends are HARNESS
    actions, not loop steps. A validator asking "was broker_status the cycle's
    first call" must not be tripped by the schema-loading ToolSearch that
    necessarily precedes it.
    """
    if name.startswith("mcp__"):
        parts = name.split("__")
        if len(parts) >= 3:
            return parts[-1], "mcp"
    return name, "native"


def _result_text(block):
    """A tool_result's content is either a string or a list of content blocks."""
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(x.get("text", "") for x in c if isinstance(x, dict))
    return ""


def extract_facts(tool, text, args):
    """Lift the named observables out of a tool result. Returns a dict.

    This parses; it does not interpret. A ranking's movers are recorded because
    the tool returned them, not because they are good. Unparseable results record
    what we can see (length, a head) rather than guessing.
    """
    facts = {}
    if not text:
        return facts
    payload = None
    stripped = text.strip()
    if stripped[:1] in ("{", "["):
        try:
            payload = json.loads(stripped)
        except ValueError:
            payload = None

    if payload is None:
        # Not JSON (an error string, or prose). Record the shape, not a guess.
        facts["raw_chars"] = len(text)
        low = stripped[:200].lower()
        if "error" in low or "no such tool" in low:
            facts["error_head"] = stripped[:200]
        return facts

    # The MCP SDK renders a list return as one content block per element, so a
    # single-element list arrives as a bare object (memory
    # `mcp-list-results-render-per-element`). Normalize both shapes.
    items = payload if isinstance(payload, list) else [payload]
    facts["returned_items"] = len(items)

    for item in items:
        if not isinstance(item, dict):
            continue
        for k in SCALAR_KEYS:
            if k in item and k not in facts:
                v = item[k]
                if not isinstance(v, (dict, list)) or k == "open_types":
                    facts[k] = v
        # get_all_snapshots: {results: {stock: {path, count}, ...}}
        results = item.get("results")
        if isinstance(results, dict):
            per_type = {}
            for t, r in results.items():
                if isinstance(r, dict):
                    per_type[t] = {"count": r.get("count"), "path": r.get("path"),
                                   "error": r.get("error")}
            if per_type:
                facts["per_type"] = per_type
        # rank_instruments: single-lens {movers:[...]} or multi-lens {lenses:{...}}
        movers = item.get("movers")
        if isinstance(movers, list):
            facts["movers"] = [m.get("symbol") for m in movers
                               if isinstance(m, dict) and m.get("symbol")]
        lenses = item.get("lenses")
        if isinstance(lenses, dict):
            by_lens = {}
            for lens, r in lenses.items():
                if isinstance(r, dict) and isinstance(r.get("movers"), list):
                    by_lens[lens] = [m.get("symbol") for m in r["movers"]
                                     if isinstance(m, dict) and m.get("symbol")]
            if by_lens:
                facts["lenses"] = by_lens
        excluded = item.get("excluded")
        if isinstance(excluded, dict):
            facts["excluded"] = excluded
        filters = item.get("filters")
        if isinstance(filters, dict):
            facts["filters"] = filters

    # The search query is an argument, not a result, but it is the single fact
    # that makes idea-origin answerable ("did this name come from the tape or
    # from a query I shaped?"). Recording it decides nothing.
    if isinstance(args, dict) and "query" in args:
        facts["query"] = args.get("query")
    return facts


def iter_tool_calls(path, since_seq=-1):
    """Yield (seq, ts, tool, args, ok, facts) for each tool call in a transcript.

    seq is the ordinal of the tool_use across the whole file, so a resumed read
    picks up where the last pass stopped. A malformed line is skipped, never
    fatal: a timer must not die on one bad record.
    """
    pending = {}   # tool_use id -> (seq, ts, tool, args)
    results = {}   # tool_use id -> (ok, text)
    order = []
    seq = -1
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return
    with fh:
        for line in fh:
            line = line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            msg = rec.get("message")
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            ts = rec.get("timestamp") or ""
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "tool_use":
                    seq += 1
                    tid = block.get("id")
                    tool, source = short_tool(block.get("name") or "")
                    pending[tid] = (seq, ts, tool, source, block.get("input"))
                    order.append(tid)
                elif btype == "tool_result":
                    tid = block.get("tool_use_id")
                    if tid is not None:
                        results[tid] = (0 if block.get("is_error") else 1,
                                        _result_text(block))
    for tid in order:
        s, ts, tool, source, args = pending[tid]
        if s <= since_seq:
            continue
        ok, text = results.get(tid, (None, ""))
        yield s, ts, tool, source, args, ok, extract_facts(tool, text, args)


def rebuild(run_dir, conn, now, home=None):
    """Read every transcript for the run dir and record its cycles. Idempotent:
    re-reading the same file converges on the same rows. Returns a stats dict."""
    tdir = transcript_dir(run_dir, home=home)
    files = session_files(tdir)
    stats = {"transcript_dir": tdir, "sessions": 0, "events": 0, "cycles": 0,
             "cycles_unclosed": 0}

    for path in files:
        session_id = os.path.basename(path)[: -len(".jsonl")]
        since = cycle_db.max_seq(conn, session_id)

        # Resume state. Numbering must continue from what is already stored, and
        # the distinction that matters is whether the last stored cycle is still
        # OPEN: an open cycle is resumed in place (its index, start, journal id
        # and event count carry forward), while a closed one means the next
        # events belong to the NEXT index. Reusing a closed cycle's index would
        # silently overwrite it.
        row = conn.execute(
            "SELECT cycle_index, started_at, ended_at, journal_id, event_count "
            "FROM cycles WHERE session_id = ? ORDER BY cycle_index DESC LIMIT 1",
            (session_id,)).fetchone()
        if row is None:
            cycle_index, started_at, journal_id, n_events = 0, None, None, 0
        elif row["ended_at"] is None:
            cycle_index = int(row["cycle_index"])
            started_at = row["started_at"]
            journal_id = row["journal_id"]
            n_events = int(row["event_count"] or 0)
        else:
            cycle_index = int(row["cycle_index"]) + 1
            started_at, journal_id, n_events = None, None, 0

        touched = False

        for seq, ts, tool, source, args, ok, facts in iter_tool_calls(path, since_seq=since):
            touched = True
            cycle_id = f"{session_id}:{cycle_index}"
            if started_at is None:
                started_at = ts
            n_events += 1
            cycle_db.event_add(conn, cycle_id, session_id, seq, ts, tool,
                               args=args, ok=ok, facts=facts, source=source)
            stats["events"] += 1

            if tool == "journal_write" and ok and isinstance(facts.get("id"), int):
                journal_id = facts["id"]

            # A RETURNED wait closes the cycle. An errored/aborted wait does not:
            # the cycle stays open, which is the honest record of what happened.
            if tool in WAIT_TOOLS and source == "mcp" and ok:
                cycle_db.cycle_upsert(
                    conn, cycle_id, session_id, cycle_index, started_at or ts, now,
                    ended_at=ts, closed_by=tool,
                    waited_seconds=facts.get("waited_seconds"),
                    journal_id=journal_id, event_count=n_events)
                stats["cycles"] += 1
                cycle_index += 1
                started_at = None
                n_events = 0
                journal_id = None

        # Trailing events with no returned wait: record the cycle as still open.
        if started_at is not None and n_events:
            cycle_db.cycle_upsert(
                conn, f"{session_id}:{cycle_index}", session_id, cycle_index,
                started_at, now, ended_at=None, closed_by=None,
                waited_seconds=None, journal_id=journal_id, event_count=n_events)
            stats["cycles_unclosed"] += 1

        if touched:
            stats["sessions"] += 1

    return stats
