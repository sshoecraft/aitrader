"""journal MCP — the agent's durable notebook + reconciliation records.

Infrastructure only. This server stores and returns what the agent writes; it
NEVER decides anything. `thesis`, `planned_exit`, and `intent` are free-form
prose the agent authors in its own words.

Run: aitrader-journal-mcp  (stdio)
"""

__version__ = "0.4.0"

import json
import re

from mcp.server.fastmcp import FastMCP

from aitrader import journal_db as J
from aitrader import memory_db as M
# aliased: `thesis` is also a PARAMETER name on position_record_upsert, and a
# bare import would be shadowed inside it the moment that function needs this.
from aitrader import thesis as TH
from aitrader.asset_types import clean_symbol
from aitrader.timeutil import utcnow_iso, parse_iso, local_display, et_display

mcp = FastMCP("aitrader-journal")

# One process-wide connection each. sqlite WAL handles concurrent readers; this
# server is single-threaded over stdio so a shared handle is fine. memory.db is
# a SEPARATE file from journal.db on purpose (rebuildable, and the reconciler
# timer writes it without contending with this server's journal handle).
_conn = None
_memory_conn = None


def conn():
    global _conn
    if _conn is None:
        _conn = J.get_db()
    return _conn


# ── reconcile-clock normalization ──────────────────────────────────────────
# The agent hand-types a "Local: <date> HH:MM TZ / HH:MM UTC" line in its
# reconcile body. Over a long looping session the local model can reach past the
# big step-3..5 tables and copy a PRIOR cycle's now() result, writing a
# ~one-cycle-stale time (observed live: journal entries 375/376 sat ~2h06m
# behind their own row ts). The row's server-stamped ts is always authoritative,
# so a grossly-drifted Local line is rewritten to the canonical ts-derived
# value. The legitimate ~2-3 min gap between the step-1 now() read and this
# write is BELOW tolerance and left untouched (fresh entries keep their
# reconcile-time semantics); only gross lag is corrected, and the correction is
# marked in-body, never silent.
CLOCK_DRIFT_TOLERANCE_MIN = 10
LOCAL_LINE_RE = re.compile(
    r'^(?P<prefix>[ \t]*[-*]?[ \t]*Local:[ \t]*)(?P<val>[^\n]*)$',
    re.IGNORECASE | re.MULTILINE)
UTC_TOKEN_RE = re.compile(r'(\d{1,2}):(\d{2})\s*UTC', re.IGNORECASE)


def normalize_reconcile_clock(body, ts):
    """Rewrite a grossly-stale 'Local: … / HH:MM UTC' line to match the row's
    authoritative `ts`. Returns `body` unchanged when there is no such line, no
    parseable UTC token, or the stated time is within tolerance. NEVER raises —
    a normalization failure must not fail the write."""
    from datetime import timedelta
    try:
        m = LOCAL_LINE_RE.search(body)
        if not m:
            return body
        um = UTC_TOKEN_RE.search(m.group("val"))
        if not um:
            return body
        dt = parse_iso(ts)
        stated_h, stated_m = int(um.group(1)) % 24, int(um.group(2)) % 60
        base = dt.replace(hour=stated_h, minute=stated_m, second=0, microsecond=0)
        # Resolve the stated HH:MM against the row date ±1 day so a legitimate
        # near-midnight time is never mistaken for a ~24h drift.
        drift = min(abs((base + timedelta(days=off)) - dt) for off in (-1, 0, 1))
        if drift <= timedelta(minutes=CLOCK_DRIFT_TOLERANCE_MIN):
            return body
        parts = local_display(dt).split()
        ldate, ltime = parts[0], parts[1][:5]
        ltz = parts[2] if len(parts) > 2 else ""
        canon = f"{ldate} {ltime}" + (f" {ltz}" if ltz else "") + \
                f" / {dt.strftime('%H:%M')} UTC"
        canon += f" [clock auto-corrected — body said {stated_h:02d}:{stated_m:02d} UTC]"
        return body[:m.start("val")] + canon + body[m.end("val"):]
    except Exception:
        return body


# ── notebook ──────────────────────────────────────────────────────────────

@mcp.tool()
def journal_write(kind: str = None, body: str = None, symbol: str = None, tags: str = None) -> dict:
    """Append a timestamped entry to the durable notebook.

    kind: a free tag you choose (e.g. thesis, entry, exit, watch, note,
          reconcile). symbol/tags optional. The entry is stamped with the
          current UTC time. Returns {id, ts, local, et} — `ts` is the
          authoritative UTC stamp; `local`/`et` are that stamp rendered in the
          host and NYSE clocks so you never hand-derive them.

    A grossly-stale reconcile `Local:` line in the body (a prior cycle's clock
    copied across the survey tables) is rewritten to match `ts` — see
    normalize_reconcile_clock.
    """
    # The local model's parser mangles long calls: it appends a stray backtick
    # to the last string arg and can FUSE the next arg into it (observed:
    # body ending `...exposure.\n`,kind: "reconcile"` with kind missing).
    # Recover the fused kind from the body tail instead of failing the write.
    body = str(body or "")
    if not kind:
        m = re.search(r'[`\s]*[,;]\s*kind\s*[:=]\s*["\']?([\w-]+)["\']?\s*$', body)
        if m:
            kind = m.group(1)
            body = body[:m.start()]
    body = body.rstrip().rstrip("`").rstrip()
    if not body:
        raise ValueError("journal_write needs a non-empty body")
    kind = (str(kind).strip().strip("`") if kind else "") or "note"
    tags = str(tags).strip().strip("`") if tags else tags
    ts = utcnow_iso()
    body = normalize_reconcile_clock(body, ts)
    rowid = J.journal_write(conn(), ts, kind, body, symbol=clean_symbol(symbol), tags=tags)
    dt = parse_iso(ts)
    return {"id": rowid, "ts": ts, "local": local_display(dt), "et": et_display(dt)}


# A journal body is the agent's own prose and has no natural size. A `reconcile`
# entry is a page; twenty of them came to 97,861 characters and the tool call was
# REFUSED outright — the agent got an error and no journal at all, at the top of
# the cycle where it recovers what it was thinking. The same failure class as
# get_bars' 80-calendar-day default, which killed a session.
BODY_CAP = 1200          # characters kept per entry
TOTAL_CAP = 24000        # characters of body across the whole result


def cap_entries(entries):
    """Trim entry bodies to the caps above, newest first.

    Returns (entries, notice); notice is None when nothing was dropped. Silence
    would read as "that IS the whole entry", so every truncation is reported —
    on the entry itself as `truncated`, and once in the notice.
    """
    entries = entries or []
    kept, used, cut_bodies, dropped = [], 0, 0, 0
    for row in entries:
        row = dict(row)
        body = row.get("body") or ""
        if used >= TOTAL_CAP:
            dropped += 1
            continue
        room = min(BODY_CAP, TOTAL_CAP - used)
        if len(body) > room:
            row["body"] = body[:room]
            row["truncated"] = True
            row["full_length"] = len(body)
            cut_bodies += 1
            used += room
        else:
            used += len(body)
        kept.append(row)

    if not cut_bodies and not dropped:
        return kept, None
    parts = []
    if cut_bodies:
        parts.append(f"{cut_bodies} of {len(entries)} bodies truncated to "
                     f"{BODY_CAP} chars (each says so, with its full_length)")
    if dropped:
        parts.append(f"{dropped} entries omitted past the {TOTAL_CAP}-char total")
    return kept, ("; ".join(parts) +
                  ". Ask for one entry at a time (limit=1), or narrow by "
                  "symbol/kind/since, to read anything in full.")


@mcp.tool()
def journal_read(limit: int = 20, kind: str = None, symbol: str = None,
                 since: str = None) -> dict:
    """Read recent notebook entries, newest first, as {count, entries: [...]}.

    Filter by kind, symbol, and/or since (UTC ISO-8601). Read this at the top
    of every cycle to recover what you were thinking and waiting for.

    Long bodies are TRUNCATED and the whole result is capped — see `notice` and
    each entry's `truncated` flag. A reconcile entry is a page of prose, so 20 of
    them ran to ~98,000 characters and the call failed outright. To read one in
    full, ask for it alone: `journal_read(limit=1)`, or narrow with symbol/kind.
    """
    entries = J.journal_read(conn(), limit=limit, kind=kind, symbol=clean_symbol(symbol), since=since)
    entries, notice = cap_entries(entries)
    out = {"count": len(entries), "entries": entries}
    if notice:
        out["notice"] = notice
    return out


@mcp.tool()
def journal_search(query: str, limit: int = 20) -> dict:
    """Full-text-ish substring search over notebook bodies, newest first, as
    {count, entries: [...]}. Bodies are truncated and the result capped the same
    way `journal_read` describes; `notice` says when anything was dropped."""
    entries = J.journal_search(conn(), query, limit=limit)
    entries, notice = cap_entries(entries)
    out = {"count": len(entries), "entries": entries}
    if notice:
        out["notice"] = notice
    return out


# ── positions of record (the "why" behind broker positions) ───────────────

@mcp.tool()
def position_record_upsert(symbol: str, asset_type: str = None, thesis: str = None,
                           entry_rationale: str = None, planned_exit: str = None,
                           status: str = None) -> dict:
    """Record/update the *intent* behind a position — the thing the broker
    cannot tell you. All text fields are your own prose; only fields you pass
    are changed. planned_exit is a NOTE, not a rule the system enforces.
    """
    return J.por_upsert(conn(), utcnow_iso(), clean_symbol(symbol), asset_type=asset_type,
                        thesis=thesis, entry_rationale=entry_rationale,
                        planned_exit=planned_exit, status=status)


@mcp.tool()
def position_record_get(symbol: str) -> dict:
    """Get the position-of-record for a symbol, or null if none."""
    return J.por_get(conn(), clean_symbol(symbol))


@mcp.tool()
def position_record_list(status: str = None) -> dict:
    """List positions-of-record, optionally filtered by status
    (open/closing/closed/watch), as {count, records: [...]}."""
    recs = J.por_list(conn(), status=status)
    return {"count": len(recs), "records": recs}


@mcp.tool()
def position_record_delete(symbol: str) -> dict:
    """Remove a position-of-record (e.g. after a fully closed position is reconciled)."""
    symbol = clean_symbol(symbol)
    J.por_delete(conn(), symbol)
    return {"deleted": symbol}


# ── equity snapshots ──────────────────────────────────────────────────────

@mcp.tool()
def equity_snapshot_write(equity: float = None, cash: float = None,
                          buying_power: float = None, realized_pnl: float = None,
                          unrealized_pnl: float = None, notes: str = None) -> dict:
    """Record a point-in-time account snapshot (your own time series, for
    tracking P&L over the run). Stamped with the current UTC time.
    """
    ts = utcnow_iso()
    rowid = J.equity_write(conn(), ts, equity=equity, cash=cash,
                           buying_power=buying_power, realized_pnl=realized_pnl,
                           unrealized_pnl=unrealized_pnl, notes=notes)
    return {"id": rowid, "ts": ts}


@mcp.tool()
def equity_snapshot_read(limit: int = 50, since: str = None) -> dict:
    """Read recent equity snapshots, newest first, as {count, snapshots: [...]}."""
    snaps = J.equity_read(conn(), limit=limit, since=since)
    return {"count": len(snaps), "snapshots": snaps}


# ── orders of record (idempotency) ────────────────────────────────────────

@mcp.tool()
def order_record(client_tag: str, symbol: str, side: str, qty: float = None,
                 intent: str = None, broker_order_id: str = None,
                 status: str = None) -> dict:
    """Record an order under a DETERMINISTIC client_tag BEFORE/AFTER placing it.

    The client_tag is your idempotency key: derive it deterministically (e.g.
    from symbol + side + date + thesis) so that if you crash and relaunch you
    can look it up and recognize your own in-flight order instead of double-
    submitting. Upsert — call again with broker_order_id/status to update it.
    """
    return J.order_record(conn(), utcnow_iso(), client_tag, clean_symbol(symbol), side,
                          qty=qty, intent=intent, broker_order_id=broker_order_id,
                          status=status)


@mcp.tool()
def order_record_get(client_tag: str) -> dict:
    """Look up an order-of-record by client_tag, or null. Use on reconcile to
    detect whether an order you intended was already placed/filled."""
    return J.order_get(conn(), client_tag)


@mcp.tool()
def order_record_list(status: str = None, symbol: str = None) -> dict:
    """List orders-of-record, optionally filtered by status and/or symbol, as
    {count, records: [...]}."""
    recs = J.order_list(conn(), status=status, symbol=clean_symbol(symbol))
    return {"count": len(recs), "records": recs}


# ── transactions (your own trade history) ──────────────────────────────────

@mcp.tool()
def transactions_read(symbol: str = None, since: str = None, limit: int = 100) -> list:
    """Your own trade history — every fill you've had (bought / sold), newest
    first, each with its reason.

    This is the durable record of what you ACTUALLY DID, synced from the broker:
    `transaction_time, side, symbol, qty, price, reason`. `reason` is your own
    recorded rationale where you wrote one, otherwise the factual exit mechanism
    (stopped out / take profit / manual) — never a score or opinion.

    Filter by `symbol` and/or `since` (UTC ISO-8601) to see exactly what you did
    with a name over a window BEFORE you act on it again — e.g. whether you have
    been buying and selling the same ticker back and forth. It reports the facts;
    what you conclude from them is yours to decide.

    Returns {count, transactions: [...]} — the same shape at 0, 1, or many;
    count==0 is the ONLY form of "no recent activity".
    """
    tx = J.tx_read(conn(), symbol=clean_symbol(symbol), since=since, limit=limit)
    return {"count": len(tx), "transactions": tx}


# ── memory: the settled record (memory.db, beside the journal) ─────────────
# The journal above is a DIARY — append-only, and every cycle restates the last
# cycle's artifacts, so one belief becomes dozens of documents that all agree
# because they are copies. These tools read a different store, where a claim is
# ONE row with an identity and a verdict. Written by the reconciler timer from
# broker facts; the agent reads it and writes only lessons and intentions.


def memory_conn():
    global _memory_conn
    if _memory_conn is None:
        _memory_conn = M.get_db()
    return _memory_conn


@mcp.tool()
def recall(symbol: str) -> dict:
    """What you already know about ONE name, with the outcomes attached.

    Call this before you act on a symbol. It returns your own settled record for
    it — not prose you have to re-read, but counted facts and the verdict on each
    past decision:

    - record: how many round trips you have had in this name, how many you won,
      how many ended on your own stop, how many orders you placed that NEVER
      filled, and the gross realized total.
    - decisions: your past entries here, each with the expectation that was
      recorded when you opened it and how it actually ended — succeeded (closed
      in profit with your stop untouched), failed (your own invalidation fired),
      abandoned (you exited before invalidation), or still open.
    - lessons: conclusions YOU wrote about this name, each carrying how much
      evidence supports and contradicts it. A lesson that has been contradicted
      is shown with that count, so you can weigh it instead of believing it.
    - intentions: what you said you were waiting for on this name.

    Capped at 8 items, most decision-relevant first. This SURFACES your record;
    it decides nothing, ranks no instrument, and never blocks an order — what you
    conclude from it is yours.

    Returns {symbol, record, decisions, lessons, intentions, item_count, capped}.
    """
    name = clean_symbol(symbol)
    now = utcnow_iso()
    mem = memory_conn()

    record = M.instrument_get(mem, name)
    decisions = M.decisions_for(mem, symbol=name, limit=20)
    open_decisions = [d for d in decisions if d["status"] == "open"]
    closed_decisions = [d for d in decisions if d["status"] != "open"]
    lessons = M.lessons_for_scope(mem, [f"symbol:{name}"])
    intentions = [i for i in M.intentions_pending(mem, symbol=name) if i["symbol"] == name]

    budget = M.RECALL_MAX_ITEMS
    chosen_open = open_decisions[:budget]
    budget -= len(chosen_open)
    chosen_lessons = lessons[:max(budget, 0)]
    budget -= len(chosen_lessons)
    chosen_intentions = intentions[:max(budget, 0)]
    budget -= len(chosen_intentions)
    chosen_closed = closed_decisions[:max(budget, 0)]

    total_available = (len(open_decisions) + len(lessons) + len(intentions)
                       + len(closed_decisions))
    shown = chosen_open + chosen_closed

    def as_decision(d):
        return {"decision_id": d["decision_id"], "opened_at": d["opened_at"],
                "side": d["side"], "qty": d["qty"], "entry_price": d["entry_price"],
                "expected": json.loads(d["expected_json"] or "{}"),
                "status": d["status"], "resolution": d["resolution"],
                "your_words": d["rationale_llm"]}

    def as_lesson(l):
        return {"lesson_id": l["lesson_id"], "text": l["text"],
                "test_kind": l["test_kind"], "status": l["status"],
                "supports": l["supports"], "contradicts": l["contradicts"],
                "score": l["score"], "last_observed_at": l["last_observed_at"]}

    M.lesson_mark_used(mem, now, [l["lesson_id"] for l in chosen_lessons])
    M.recall_log(mem, now, name,
                 [d["decision_id"] for d in shown]
                 + [f"lesson:{l['lesson_id']}" for l in chosen_lessons]
                 + [f"intention:{i['intention_id']}" for i in chosen_intentions])

    item_count = len(shown) + len(chosen_lessons) + len(chosen_intentions)
    return {
        "symbol": name,
        "record": record,
        "decisions": [as_decision(d) for d in shown],
        "lessons": [as_lesson(l) for l in chosen_lessons],
        "intentions": chosen_intentions,
        "item_count": item_count,
        "capped": total_available > item_count,
        "note": ("no record for this name yet" if not record and not shown
                 else None),
    }


@mcp.tool()
def lesson_write(scope_key: str, text: str, test_kind: str,
                 source_decisions: str = None) -> dict:
    """Write down a conclusion you have reached, so a future you meets it again.

    This is yours to author — nothing else in the system writes a conclusion.
    What the tool enforces is only that a lesson is EARNED and CHECKABLE:

    - scope_key says where it applies: symbol:<SYM> for one name, setup:<slug>
      for a recurring situation, venue:<slug> for a market's own behaviour.
    - test_kind must be one of entry_outcome, stop_behaviour, fill_quality,
      session_timing, venue_liquidity — pick the one your claim would be checked
      by. A claim that fits none of them is a journal note, not a lesson.
    - source_decisions is a comma-separated list of the decision ids this came
      from (recall gives you them). The gate: cite two settled decisions, or one
      that FAILED. One observation is an anecdote and is refused, with the reason.

    A new lesson starts as a candidate. As later decisions in the same scope
    support or contradict it, code folds that evidence in and moves it to
    tentative, then active — or invalidates it. You never write the counts.

    Returns {created, lesson, reason} — created false means the gate refused it
    and reason says what is missing.
    """
    mem = memory_conn()
    now = utcnow_iso()
    cited = [s.strip() for s in (source_decisions or "").replace(";", ",").split(",") if s.strip()]
    ok, reason = M.lesson_gate_check(mem, scope_key, test_kind, cited)
    if not ok:
        return {"created": False, "lesson": None, "reason": reason}
    lesson = M.lesson_create(mem, now, scope_key, text, test_kind, cited)
    return {"created": True, "lesson": lesson, "reason": reason}


@mcp.tool()
def intend(text: str, trigger_kind: str, trigger_value: str = None,
           symbol: str = None, expires_at: str = None) -> dict:
    """File something you are waiting for, so it comes back to you.

    A claim about the future dies unless something returns it to you at the
    moment it matters. This is that mechanism.

    trigger_kind is one of:
      at_time        — trigger_value is a UTC ISO-8601 timestamp
      price_through  — trigger_value is the price level you are waiting on
      session_open   — trigger_value is the asset type whose open you want

    It fires at most 3 times and then expires, so nothing you file can nag you
    forever. expires_at (UTC ISO-8601) retires it regardless.

    Returns {filed, intention}.
    """
    mem = memory_conn()
    now = utcnow_iso()
    try:
        intention = M.intention_add(
            mem, now, text, trigger_kind,
            trigger={"value": trigger_value} if trigger_value else {},
            symbol=clean_symbol(symbol), expires_at=expires_at)
    except ValueError as exc:
        return {"filed": False, "intention": None, "error": str(exc)}
    return {"filed": True, "intention": intention}


@mcp.tool()
def intentions_due() -> dict:
    """What you said you were waiting for, and which of it has come due.

    Read this at reconcile. Time triggers are evaluated here against the clock —
    anything past its moment comes back marked due, and reading it counts as one
    of its firings. Price triggers cannot be evaluated without a quote, so they
    are returned with their level for you to compare against the price you
    already have in hand; the same goes for a session open.

    Returns {due, waiting} — due are the ones whose moment has arrived, waiting
    are the rest with their levels.
    """
    mem = memory_conn()
    now = utcnow_iso()
    M.intention_expire(mem, now, now)
    due, waiting = [], []
    for row in M.intentions_pending(mem):
        trigger = json.loads(row["trigger_json"] or "{}")
        value = trigger.get("value")
        if row["trigger_kind"] == "at_time" and value and str(value) <= now:
            M.intention_fire(mem, now, row["intention_id"])
            row = M.intention_get(mem, row["intention_id"])
            due.append(row)
        else:
            waiting.append({**row, "trigger_value": value})
    out = {"due": due, "waiting": waiting,
           "note": ("price_through and session_open triggers are listed under "
                    "waiting with their level — this server has no quote feed, "
                    "so you compare them against the price you already read")}
    # Campaigns ride along on the call reconcile already makes, so the plan
    # arrives without costing a step or a line of the prompt.
    try:
        out["campaigns"] = TH.check_campaigns(mem, now)
    except Exception as exc:
        out["campaigns"] = {"unavailable": f"{type(exc).__name__}: {exc}"}
    return out


# ── campaigns ──────────────────────────────────────────────────────────────
#
# The layer above one cycle. Everything else this system stores looks backward:
# the journal is what you did, transactions what filled, episodes how it ended,
# lessons what you concluded. A campaign is the only thing that says what you
# are TRYING to do, and it is the reason a fresh session need not start from
# nothing.
#
# The agent authors every one. Code holds them, checks them, and hands them
# back. Nothing here writes a goal, ranks one, or judges whether it was worth
# running — and a campaign never filters what you look at. Step 3 still surveys
# the whole tape every wake; the moment a goal narrows that, it has become the
# screener this system exists to avoid.


@mcp.tool()
def campaign_open(title: str, fails_when_key: str, fails_when_value: float,
                  fails_when_op: str = "<=", intent: str = None,
                  succeeds_when_key: str = None, succeeds_when_value: float = None,
                  succeeds_when_op: str = ">=", horizon_utc: str = None,
                  parent_id: int = None) -> dict:
    """File a goal that spans days to months — what you are working toward.

    A campaign is not a theme and not a stance. It is a named objective with a
    number that ends it, and code re-checks that number every cycle whether or
    not you think to. That is what makes carrying it across sessions safe: it is
    re-won on current facts automatically, and it dies on its own terms.

    `fails_when_*` is REQUIRED — what would make you abandon this. A goal that
    cannot be shown wrong never resolves; the last open-ended layer here
    produced 571 observations, 6 hypotheses and zero resolutions.

    Conditions compare a counter you maintain (`campaign_progress`) against your
    number. Some counters are folded in for you from the theses filed under this
    campaign: theses_total, theses_open, theses_invalidated, theses_objective_met,
    theses_closed, theses_unfilled.

      campaign_open(title="Cut energy under 20% of equity",
                    intent="one driver wearing five tickers stops out as one loss",
                    fails_when_key="energy_pct", fails_when_op=">=", fails_when_value=45,
                    succeeds_when_key="energy_pct", succeeds_when_op="<=",
                    succeeds_when_value=20, horizon_utc="2026-09-19T20:00:00Z")

    Filing one does not commit you to any trade, and it never narrows your
    survey. Returns the stored campaign."""
    failure = {"kind": "counter",
               "params": {"key": fails_when_key, "op": fails_when_op,
                          "target": fails_when_value, "source": "world"}}
    success = None
    if succeeds_when_key is not None and succeeds_when_value is not None:
        success = {"kind": "counter",
                   "params": {"key": succeeds_when_key, "op": succeeds_when_op,
                              "target": succeeds_when_value, "source": "world"}}
    try:
        row = M.campaign_open(memory_conn(), utcnow_iso(), title, failure,
                              intent=intent, success=success,
                              horizon_utc=horizon_utc, parent_id=parent_id)
    except ValueError as exc:
        return {"filed": False, "error": str(exc)}
    return {"filed": True, "campaign": dict(row),
            "fails_when": TH.describe(failure),
            "succeeds_when": TH.describe(success) if success else None}


@mcp.tool()
def campaigns() -> dict:
    """Your open campaigns, each re-evaluated against its own numbers right now.

    Returns the same buckets the reconcile call returns: `open` with their
    progress and what would end them, plus anything that just failed, succeeded
    or ran past its horizon. Reading this changes nothing you have to act on —
    a campaign that ended is a fact, and what you do about it is your call."""
    return TH.check_campaigns(memory_conn(), utcnow_iso())


@mcp.tool()
def campaign_progress(campaign_id: int, key: str, value: float = None,
                      delta: float = None) -> dict:
    """Update one number a campaign's conditions read.

    Pass `value` to set it or `delta` to add to it. The counters folded from
    your theses are maintained for you; this is for the ones only you can
    measure — a concentration percentage, a size accumulated, a count of
    something you decided to track."""
    row = M.campaign_progress(memory_conn(), utcnow_iso(), campaign_id, key,
                              value=value, delta=delta)
    if row is None:
        return {"updated": False, "error": f"no campaign {campaign_id}"}
    return {"updated": True, "campaign_id": campaign_id,
            "progress": json.loads(row["progress_json"] or "{}")}


@mcp.tool()
def campaign_close(campaign_id: int, resolution: str,
                   status: str = "abandoned") -> dict:
    """End a campaign yourself, with your reason.

    status: abandoned (you changed your mind), succeeded, or failed. Use this
    when the outcome is one only you can see — the numeric conditions settle the
    rest on their own."""
    row = M.campaign_resolve(memory_conn(), utcnow_iso(), campaign_id, status,
                             resolution=resolution)
    if row is None:
        return {"closed": False, "error": f"no campaign {campaign_id}"}
    return {"closed": True, "campaign": dict(row)}


def main():
    from aitrader.logsetup import setup as setup_logging
    setup_logging("journal-mcp")
    mcp.run()


if __name__ == "__main__":
    main()
