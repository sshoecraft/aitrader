"""Cycle ledger storage — what the TOOLS actually did, per wake.

The agent currently proves that infrastructure happened by transcribing it. Step
6 requires reproducing every artifact in full into the journal, so each cycle's
tool output is written twice: once into the in-cycle tables (where reading it off
the tool result is the anti-confabulation mechanism, and must stay), and again
into the journal body (pure transcription, and the journal-poisoning engine —
measured on the live DBs at 217 thesis assertions against 11 records of being
wrong, one belief becoming dozens of documents).

This store holds the second copy, generated mechanically. The harness already
observes every tool call in the session transcript; recording paths, counts,
returned movers, order results and the wait call is storage and observability,
never cognition. The agent's journal then carries only what the tools cannot
produce — interpretation, thesis, invalidation, verdicts and their reasons.

Two record kinds:
  cycles         one row per wake — session, boundaries, and the journal entry
                 it produced (the join key for the human-facing cycle report)
  cycle_events   one row per tool call within a cycle, in order, with the facts
                 extracted from its result

CLAUDE.md section 2 boundary: code may RECORD, COUNT and SURFACE. Nothing here
ranks an instrument, scores a decision, judges whether a cycle was any good, or
can refuse anything. A cycle row says which observables occurred — never whether
the trading was sound. `ok` records whether the TOOL errored, not whether the
call was wise.

Separate file from journal.db on purpose, for the same reasons as memory.db: it
is fully rebuildable by re-reading the transcripts, so it can be dropped and
re-derived without ever touching the diary, and its timer never writes to a
database the journal MCP and the dashboard API hold open (see memory
`live-journal-db-edit-in-place`).

Times are UTC ISO-8601 strings taken from the transcript — this module has no
clock and invents no timestamps.
"""

__version__ = "0.1.0"

import json
import os
import sqlite3
import time

from aitrader.paths import CYCLES_DB

SCHEMA_VERSION = 1

# Arguments and extracted result facts are stored as JSON text. A snapshot call
# can return a large structure and a bars pull larger still; we keep the facts we
# name explicitly and cap the raw blob so one pathological call cannot bloat the
# ledger. Truncation is recorded, never silent.
MAX_JSON_CHARS = 4000


def get_db(path=None, check_same_thread=True):
    """Open (and initialize) the cycle ledger. Returns a sqlite3.Connection."""
    if path is None:
        path = CYCLES_DB
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None,
                           check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    create_schema(conn)
    return conn


def create_schema(conn):
    """Create tables if absent. Idempotent."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS cycles (
            cycle_id      TEXT PRIMARY KEY,   -- "<session_id>:<index>" — stable across re-reads
            session_id    TEXT NOT NULL,      -- Claude Code session uuid (the transcript file)
            cycle_index   INTEGER NOT NULL,   -- 0-based ordinal within that session
            started_at    TEXT NOT NULL,      -- UTC ISO-8601, first event of the cycle
            ended_at      TEXT,               -- UTC ISO-8601, the returned wait (NULL = still open)
            closed_by     TEXT,               -- wait_seconds | wait_until | ... | NULL if unclosed
            waited_seconds REAL,              -- what the wait actually returned, not what was asked
            journal_id    INTEGER,            -- journal.db rowid of this cycle's entry, when identified
            event_count   INTEGER NOT NULL DEFAULT 0,
            synced_at     TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_cycles_session ON cycles(session_id);
        CREATE INDEX IF NOT EXISTS idx_cycles_started ON cycles(started_at);
        CREATE INDEX IF NOT EXISTS idx_cycles_journal ON cycles(journal_id);

        -- One row per tool call. `facts` holds the named values we extract from
        -- the result (snapshot path + count, the movers a ranking returned, an
        -- order's broker id and status, a wait's waited_seconds). It is a
        -- RECORD of what came back, never an interpretation of it.
        CREATE TABLE IF NOT EXISTS cycle_events (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            cycle_id    TEXT NOT NULL,
            session_id  TEXT NOT NULL,
            seq         INTEGER NOT NULL,     -- ordinal within the SESSION, from the transcript
            ts          TEXT NOT NULL,        -- UTC ISO-8601, from the transcript record
            tool        TEXT NOT NULL,        -- short name, e.g. get_positions
            source      TEXT,                 -- mcp | native (ToolSearch, Bash, ... are
                                              -- harness actions, not loop steps)
            args        TEXT,                 -- JSON, capped at MAX_JSON_CHARS
            ok          INTEGER,              -- 1 returned · 0 errored · NULL unknown
            facts       TEXT,                 -- JSON of extracted values (see above)
            UNIQUE(session_id, seq)
        );
        CREATE INDEX IF NOT EXISTS idx_ev_cycle ON cycle_events(cycle_id);
        CREATE INDEX IF NOT EXISTS idx_ev_tool  ON cycle_events(tool);
        CREATE INDEX IF NOT EXISTS idx_ev_ts    ON cycle_events(ts);

        CREATE TABLE IF NOT EXISTS meta (
            key   TEXT PRIMARY KEY,
            value TEXT
        );
        """
    )
    conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
                 (str(SCHEMA_VERSION),))


def _exec(conn, sql, params=(), retries=4, base_delay=0.05):
    """Execute with retry on transient 'database is locked'."""
    for attempt in range(retries):
        try:
            return conn.execute(sql, params)
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or attempt == retries - 1:
                raise
            time.sleep(base_delay * (2 ** attempt))


def dump_json(obj):
    """Serialize to JSON, capped. Truncation is recorded in the value itself so a
    reader can never mistake a clipped blob for the whole thing."""
    if obj is None:
        return None
    try:
        text = json.dumps(obj, default=str)
    except (TypeError, ValueError):
        text = json.dumps({"unserializable": str(type(obj).__name__)})
    if len(text) > MAX_JSON_CHARS:
        return json.dumps({"truncated": True, "chars": len(text),
                           "head": text[:MAX_JSON_CHARS]})
    return text


def cycle_upsert(conn, cycle_id, session_id, cycle_index, started_at, synced_at,
                 ended_at=None, closed_by=None, waited_seconds=None,
                 journal_id=None, event_count=0):
    """Insert or update one cycle row. Idempotent on cycle_id so a re-read of the
    same transcript converges rather than duplicating."""
    _exec(conn,
          """
          INSERT INTO cycles(cycle_id, session_id, cycle_index, started_at, ended_at,
                             closed_by, waited_seconds, journal_id, event_count, synced_at)
          VALUES (?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(cycle_id) DO UPDATE SET
              ended_at=excluded.ended_at,
              closed_by=excluded.closed_by,
              waited_seconds=excluded.waited_seconds,
              journal_id=COALESCE(excluded.journal_id, cycles.journal_id),
              event_count=excluded.event_count,
              synced_at=excluded.synced_at
          """,
          (cycle_id, session_id, cycle_index, started_at, ended_at, closed_by,
           waited_seconds, journal_id, event_count, synced_at))


def event_add(conn, cycle_id, session_id, seq, ts, tool, args=None, ok=None,
              facts=None, source=None):
    """Record one tool call. Idempotent on (session_id, seq)."""
    _exec(conn,
          """
          INSERT INTO cycle_events(cycle_id, session_id, seq, ts, tool, source, args, ok, facts)
          VALUES (?,?,?,?,?,?,?,?,?)
          ON CONFLICT(session_id, seq) DO UPDATE SET
              cycle_id=excluded.cycle_id, ts=excluded.ts, tool=excluded.tool,
              source=excluded.source, args=excluded.args, ok=excluded.ok,
              facts=excluded.facts
          """,
          (cycle_id, session_id, seq, ts, tool, source, dump_json(args), ok,
           dump_json(facts)))


def max_seq(conn, session_id):
    """Highest transcript ordinal already recorded for a session, or -1. Lets the
    reader resume mid-file instead of re-parsing a 500KB transcript every pass."""
    row = conn.execute("SELECT MAX(seq) AS m FROM cycle_events WHERE session_id = ?",
                       (session_id,)).fetchone()
    return -1 if row is None or row["m"] is None else int(row["m"])


def cycles_read(conn, limit=50, since=None):
    sql = "SELECT * FROM cycles"
    params = []
    if since:
        sql += " WHERE started_at >= ?"
        params.append(since)
    sql += " ORDER BY started_at DESC LIMIT ?"
    params.append(limit)
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def events_read(conn, cycle_id):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM cycle_events WHERE cycle_id = ? ORDER BY seq", (cycle_id,)).fetchall()]


def tool_counts(conn, cycle_id):
    """{tool: n} for one cycle — the shape the validator and the report both want."""
    return {r["tool"]: r["n"] for r in conn.execute(
        "SELECT tool, COUNT(*) AS n FROM cycle_events WHERE cycle_id = ? GROUP BY tool",
        (cycle_id,)).fetchall()}


def stats(conn):
    """Store shape, for the runner's --stats and for telemetry."""
    out = {}
    for label, sql in (
            ("cycles", "SELECT COUNT(*) FROM cycles"),
            ("cycles_open", "SELECT COUNT(*) FROM cycles WHERE ended_at IS NULL"),
            ("cycles_journaled", "SELECT COUNT(*) FROM cycles WHERE journal_id IS NOT NULL"),
            ("events", "SELECT COUNT(*) FROM cycle_events"),
            ("sessions", "SELECT COUNT(DISTINCT session_id) FROM cycles")):
        out[label] = conn.execute(sql).fetchone()[0]
    return out
