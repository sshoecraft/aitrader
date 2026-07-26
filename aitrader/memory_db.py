"""Memory storage — the agent's settled record of its own claims.

This is the store the journal cannot be. The journal is an append-only DIARY:
step 6 requires reproducing every artifact in full, so one belief becomes dozens
of documents and a search for a name returns twenty copies of a single opinion
that reads as consensus. Measured on the live DBs: 217 atrader entries assert a
thesis, 11 record one was wrong; XRP appears in 61 entries restating "very strong
momentum" while the position ran 5,270 -> 25,226 units and then red. A store like
that cannot distinguish "I believed X five times" from "X was true five times".

Here a claim is ONE row with an identity, and it settles. Ported from
`/src/wowbot/docs/memory.md` (Layers 2-5) — entity-keyed upserted stores, lessons
retrieved by `scope_key`, evidence rows instead of a mutable confidence number,
invalidate-don't-delete, hard injection caps.

Six record kinds:
  instruments        per-SYMBOL counters, code-written from the fills ledger
  episodes           one row per round trip (flat -> position -> flat)
  decisions          one row per episode-opening entry, with a CODE-DERIVED
                     `expected` block, plus its terminal status
  decision_evidence  the facts that settled a decision, one row each
  lessons            the agent's OWN conclusions, code-gated and scored from
                     evidence rows — the only model-authored table here
  intentions         forward claims with a trigger and a fire limit

CLAUDE.md section 2 boundary, which this module sits directly on top of:
code may COUNT, FOLD, RETIRE and SURFACE. Code may never author a claim about an
instrument, score edge, or gate an entry. Nothing in this module returns a
buy/sell opinion, ranks instruments by quality, or can refuse an order. The
`score` column scores the EVIDENCE FOR A CLAIM THE MODEL WROTE — not an
instrument, not a setup's merit.

Separate file from journal.db on purpose: it is fully rebuildable by replay from
`journal.db.transactions`, so it can be dropped and re-derived without ever
touching the diary, and the reconciler never writes to a database the journal MCP
and the dashboard API hold open (see memory `live-journal-db-edit-in-place`).

Times are UTC ISO-8601 strings supplied by the caller — this module has no clock.
"""

__version__ = "0.1.0"

import json
import os
import sqlite3
import time

from aitrader.paths import MEMORY_DB

SCHEMA_VERSION = 1

# Lifecycle constants — straight port of the wowbot design. Staleness here is
# TIME + RE-VERIFICATION only: markets have no server epoch to retire against,
# and a regime term would be an opinion in code. Evidence never decays
# mathematically; only retrieval rank does, and rows are never deleted.
RECALL_MAX_ITEMS = 8            # hard cap on what one recall() may inject
LESSON_MAX_ACTIVE = 20          # per account
LESSON_MAX_PER_SCOPE = 3        # per scope_key
RETIRE_DAYS = 14                # no eligible observation in this long -> retired
REVERIFY_DAYS = 7
REVERIFY_USES = 10
TENTATIVE_SUPPORTS = 2          # candidate -> tentative
ACTIVE_TRIALS = 3               # tentative -> active
ACTIVE_SUPPORTS = 2
ACTIVE_MAX_CONTRADICTION_RATE = 0.25
INVALIDATE_CONTRADICTS = 2      # with score <= 0

# A lesson's test must come from this menu. The model PICKS one; it may not
# invent an executable predicate. What fits none of these is not a lesson.
TEST_KINDS = (
    "entry_outcome",      # entries of this shape on this scope resolve this way
    "stop_behaviour",     # how stops behave here (gapping, wicking, not firing)
    "fill_quality",       # whether orders of a given size actually fill
    "session_timing",     # what time of session this scope behaves differently
    "venue_liquidity",    # what the venue can absorb
)

EVIDENCE_KINDS = ("support", "contradict", "eligible_neutral")

DECISION_STATUSES = ("open", "succeeded", "failed", "stalled", "superseded", "abandoned")

TRIGGER_KINDS = ("at_time", "price_through", "session_open")


def get_db(path=None, check_same_thread=True):
    """Open (and initialize) the memory database. Returns a sqlite3.Connection."""
    if path is None:
        path = MEMORY_DB
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None,
                           check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    create_schema(conn)
    return conn


def create_schema(conn):
    """Create tables if absent. Idempotent."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            singleton       INTEGER PRIMARY KEY CHECK (singleton = 1),
            account         TEXT,
            broker          TEXT,
            created_at      TEXT,
            schema_version  INTEGER NOT NULL
        );

        -- Per-symbol counters. Pure counts folded from the fills ledger; the
        -- entity-keyed row the journal has no way to express. SURFACE, never
        -- gate (see memory `transactions-ledger-surface-not-gate`).
        CREATE TABLE IF NOT EXISTS instruments (
            symbol           TEXT PRIMARY KEY,
            asset_type       TEXT,
            first_traded     TEXT,
            last_traded      TEXT,
            episodes         INTEGER NOT NULL DEFAULT 0,
            entries          INTEGER NOT NULL DEFAULT 0,
            exits            INTEGER NOT NULL DEFAULT 0,
            stopped_out      INTEGER NOT NULL DEFAULT 0,
            unfilled_orders  INTEGER NOT NULL DEFAULT 0,
            realized_pnl     REAL    NOT NULL DEFAULT 0,
            wins             INTEGER NOT NULL DEFAULT 0,
            losses           INTEGER NOT NULL DEFAULT 0,
            last_verified    TEXT,
            updated_at       TEXT NOT NULL
        );

        -- One row per round trip: position leaves flat, returns to flat. This is
        -- the unit positions_of_record cannot hold (PK'd on symbol and upserted,
        -- so a re-entry overwrites the last thesis and a close loses it).
        -- `open_fill_id` is the natural key so a full rebuild is idempotent.
        CREATE TABLE IF NOT EXISTS episodes (
            episode_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol         TEXT NOT NULL,
            asset_type     TEXT,
            direction      TEXT NOT NULL,          -- long|short
            opened_at      TEXT NOT NULL,
            closed_at      TEXT,
            open_fill_id   TEXT NOT NULL UNIQUE,
            close_fill_id  TEXT,
            entry_qty      REAL,
            entry_avg      REAL,
            exit_avg       REAL,
            realized_pnl   REAL,
            status         TEXT NOT NULL DEFAULT 'open',  -- open|closed
            updated_at     TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ep_symbol ON episodes(symbol);
        CREATE INDEX IF NOT EXISTS idx_ep_status ON episodes(status);

        -- The decision record. `expected_json` is GENERATED BY CODE from the
        -- order the agent already placed (its own stop is the invalidation) —
        -- never authored by the model. `rationale_llm` is the agent's WRONG-IF /
        -- WORTH prose joined when present: an enrichment, never a dependency,
        -- because only 5 rows across both live nodes carry those tags today.
        CREATE TABLE IF NOT EXISTS decisions (
            decision_id     TEXT PRIMARY KEY,
            episode_id      INTEGER REFERENCES episodes(episode_id),
            symbol          TEXT NOT NULL,
            side            TEXT NOT NULL,
            qty             REAL,
            entry_price     REAL,
            opened_at       TEXT NOT NULL,
            expected_json   TEXT NOT NULL DEFAULT '{}',
            rationale_llm   TEXT,
            status          TEXT NOT NULL DEFAULT 'open',
            resolved_at     TEXT,
            resolution      TEXT,
            updated_at      TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_dec_symbol ON decisions(symbol);
        CREATE INDEX IF NOT EXISTS idx_dec_status ON decisions(status);

        -- Every fact that bore on a decision, one row each. The outcome is never
        -- reduced to one unexplained string. `dedupe_key` makes a rebuild
        -- idempotent without deleting anything.
        CREATE TABLE IF NOT EXISTS decision_evidence (
            evidence_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            decision_id    TEXT NOT NULL REFERENCES decisions(decision_id),
            kind           TEXT NOT NULL,   -- support|contradict|eligible_neutral
            observed_at    TEXT NOT NULL,
            source         TEXT NOT NULL,   -- fill|bar|order
            detail_json    TEXT NOT NULL DEFAULT '{}',
            classified_by  TEXT NOT NULL DEFAULT 'code',
            dedupe_key     TEXT NOT NULL UNIQUE
        );
        CREATE INDEX IF NOT EXISTS idx_ev_decision ON decision_evidence(decision_id);

        -- The ONLY model-authored table. Code enforces the creation gate, folds
        -- evidence, computes the score and runs the lifecycle; the model writes
        -- the conclusion. "Code records, the model concludes."
        CREATE TABLE IF NOT EXISTS lessons (
            lesson_id             INTEGER PRIMARY KEY AUTOINCREMENT,
            scope_key             TEXT NOT NULL,   -- symbol:AAVE/USD | setup:<slug> | venue:<slug>
            text                  TEXT NOT NULL,
            test_kind             TEXT NOT NULL,
            status                TEXT NOT NULL DEFAULT 'candidate',
            supports              INTEGER NOT NULL DEFAULT 0,
            contradicts           INTEGER NOT NULL DEFAULT 0,
            neutrals              INTEGER NOT NULL DEFAULT 0,
            score                 INTEGER NOT NULL DEFAULT 0,
            uses                  INTEGER NOT NULL DEFAULT 0,
            created_at            TEXT NOT NULL,
            last_observed_at      TEXT,
            last_used_at          TEXT,
            retired_at            TEXT,
            retired_reason        TEXT,
            source_decisions_json TEXT NOT NULL DEFAULT '[]',
            updated_at            TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_lesson_scope  ON lessons(scope_key);
        CREATE INDEX IF NOT EXISTS idx_lesson_status ON lessons(status);

        CREATE TABLE IF NOT EXISTS lesson_evidence (
            evidence_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson_id      INTEGER NOT NULL REFERENCES lessons(lesson_id),
            kind           TEXT NOT NULL,
            decision_id    TEXT,
            observed_at    TEXT NOT NULL,
            classified_by  TEXT NOT NULL DEFAULT 'code',
            dedupe_key     TEXT NOT NULL UNIQUE
        );
        CREATE INDEX IF NOT EXISTS idx_lev_lesson ON lesson_evidence(lesson_id);

        -- Prospective memory: what the agent is waiting for. max_fires so a
        -- stale promise can never wedge behaviour (the deliberate softening of
        -- ccprospect's fire-until-answered).
        CREATE TABLE IF NOT EXISTS intentions (
            intention_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            text             TEXT NOT NULL,
            symbol           TEXT,
            trigger_kind     TEXT NOT NULL,   -- at_time|price_through|session_open
            trigger_json     TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL,
            expires_at       TEXT,
            status           TEXT NOT NULL DEFAULT 'pending',
            fired_count      INTEGER NOT NULL DEFAULT 0,
            max_fires        INTEGER NOT NULL DEFAULT 3,
            last_fired_at    TEXT,
            acknowledged_at  TEXT,
            updated_at       TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_int_status ON intentions(status);
        CREATE INDEX IF NOT EXISTS idx_int_symbol ON intentions(symbol);

        -- Injection ledger: what was in context when it did that.
        CREATE TABLE IF NOT EXISTS recalls (
            recall_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            at             TEXT NOT NULL,
            symbol         TEXT,
            item_ids_json  TEXT NOT NULL DEFAULT '[]',
            item_count     INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_recall_at ON recalls(at);
        """
    )


def exec_retry(conn, sql, params=(), retries=4, base_delay=0.05):
    """Execute with retry on transient 'database is locked'."""
    for attempt in range(retries):
        try:
            return conn.execute(sql, params)
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower() and attempt < retries - 1:
                time.sleep(base_delay * (2 ** attempt))
                continue
            raise


def rows_of(cur):
    return [dict(r) for r in cur.fetchall()]


def meta_init(conn, now, account=None, broker=None):
    exec_retry(
        conn,
        """INSERT INTO meta (singleton, account, broker, created_at, schema_version)
           VALUES (1,?,?,?,?)
           ON CONFLICT(singleton) DO UPDATE SET
             account = COALESCE(excluded.account, meta.account),
             broker  = COALESCE(excluded.broker,  meta.broker),
             schema_version = excluded.schema_version""",
        (account, broker, now, SCHEMA_VERSION),
    )


# ── instruments (per-symbol counters) ──────────────────────────────────────

def instrument_upsert(conn, now, symbol, **fields):
    """Upsert a symbol's counter row. Absolute values, not deltas — the
    reconciler recomputes from the ledger, so a rerun converges rather than
    double-counting."""
    allowed = ("asset_type", "first_traded", "last_traded", "episodes", "entries",
               "exits", "stopped_out", "unfilled_orders", "realized_pnl", "wins",
               "losses", "last_verified")
    sets = {k: v for k, v in fields.items() if k in allowed and v is not None}
    exec_retry(conn, "INSERT OR IGNORE INTO instruments (symbol, updated_at) VALUES (?,?)",
               (symbol, now))
    if sets:
        clause = ", ".join(f"{k} = ?" for k in sets)
        exec_retry(conn, f"UPDATE instruments SET {clause}, updated_at = ? WHERE symbol = ?",
                   tuple(sets.values()) + (now, symbol))
    return instrument_get(conn, symbol)


def instrument_get(conn, symbol):
    rows = rows_of(exec_retry(conn, "SELECT * FROM instruments WHERE symbol = ?", (symbol,)))
    return rows[0] if rows else None


def instrument_list(conn, limit=200):
    return rows_of(exec_retry(
        conn, "SELECT * FROM instruments ORDER BY last_traded DESC LIMIT ?", (int(limit),)))


# ── episodes (round trips) ─────────────────────────────────────────────────

def episode_open(conn, now, symbol, direction, opened_at, open_fill_id,
                 asset_type=None, entry_qty=None, entry_avg=None):
    exec_retry(
        conn,
        """INSERT INTO episodes
           (symbol, asset_type, direction, opened_at, open_fill_id,
            entry_qty, entry_avg, status, updated_at)
           VALUES (?,?,?,?,?,?,?, 'open', ?)
           ON CONFLICT(open_fill_id) DO UPDATE SET
             entry_qty  = excluded.entry_qty,
             entry_avg  = excluded.entry_avg,
             asset_type = COALESCE(excluded.asset_type, episodes.asset_type),
             updated_at = excluded.updated_at""",
        (symbol, asset_type, direction, opened_at, open_fill_id,
         entry_qty, entry_avg, now),
    )
    return episode_by_open_fill(conn, open_fill_id)


def episode_close(conn, now, episode_id, closed_at, close_fill_id,
                  exit_avg=None, realized_pnl=None):
    exec_retry(
        conn,
        """UPDATE episodes SET closed_at = ?, close_fill_id = ?, exit_avg = ?,
                               realized_pnl = ?, status = 'closed', updated_at = ?
           WHERE episode_id = ?""",
        (closed_at, close_fill_id, exit_avg, realized_pnl, now, episode_id),
    )
    return episode_get(conn, episode_id)


def episode_get(conn, episode_id):
    rows = rows_of(exec_retry(conn, "SELECT * FROM episodes WHERE episode_id = ?", (episode_id,)))
    return rows[0] if rows else None


def episode_by_open_fill(conn, open_fill_id):
    rows = rows_of(exec_retry(conn, "SELECT * FROM episodes WHERE open_fill_id = ?", (open_fill_id,)))
    return rows[0] if rows else None


def episodes_for(conn, symbol=None, status=None, limit=50):
    sql = "SELECT * FROM episodes WHERE 1=1"
    params = []
    if symbol is not None:
        sql += " AND symbol = ?"; params.append(symbol)
    if status is not None:
        sql += " AND status = ?"; params.append(status)
    sql += " ORDER BY opened_at DESC LIMIT ?"
    params.append(int(limit))
    return rows_of(exec_retry(conn, sql, tuple(params)))


# ── decisions + evidence ───────────────────────────────────────────────────

def decision_write(conn, now, decision_id, symbol, side, opened_at, episode_id=None,
                   qty=None, entry_price=None, expected=None, rationale_llm=None):
    """Record (or refresh) a decision. `expected` is a dict written by CODE from
    the order — {invalidation, objective, horizon} — never by the model."""
    expected_json = json.dumps(expected or {}, sort_keys=True)
    exec_retry(
        conn,
        """INSERT INTO decisions
           (decision_id, episode_id, symbol, side, qty, entry_price, opened_at,
            expected_json, rationale_llm, status, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?, 'open', ?)
           ON CONFLICT(decision_id) DO UPDATE SET
             episode_id    = COALESCE(excluded.episode_id, decisions.episode_id),
             qty           = COALESCE(excluded.qty, decisions.qty),
             entry_price   = COALESCE(excluded.entry_price, decisions.entry_price),
             expected_json = excluded.expected_json,
             rationale_llm = COALESCE(excluded.rationale_llm, decisions.rationale_llm),
             updated_at    = excluded.updated_at""",
        (decision_id, episode_id, symbol, side, qty, entry_price, opened_at,
         expected_json, rationale_llm, now),
    )
    return decision_get(conn, decision_id)


def decision_resolve(conn, now, decision_id, status, resolution=None, resolved_at=None):
    if status not in DECISION_STATUSES:
        raise ValueError(f"status must be one of {DECISION_STATUSES}")
    exec_retry(
        conn,
        """UPDATE decisions SET status = ?, resolution = ?, resolved_at = ?, updated_at = ?
           WHERE decision_id = ?""",
        (status, resolution, resolved_at or now, now, decision_id),
    )
    return decision_get(conn, decision_id)


def decision_get(conn, decision_id):
    rows = rows_of(exec_retry(conn, "SELECT * FROM decisions WHERE decision_id = ?", (decision_id,)))
    return rows[0] if rows else None


def decisions_for(conn, symbol=None, status=None, limit=50):
    sql = "SELECT * FROM decisions WHERE 1=1"
    params = []
    if symbol is not None:
        sql += " AND symbol = ?"; params.append(symbol)
    if status is not None:
        sql += " AND status = ?"; params.append(status)
    sql += " ORDER BY opened_at DESC LIMIT ?"
    params.append(int(limit))
    return rows_of(exec_retry(conn, sql, tuple(params)))


def evidence_add(conn, decision_id, kind, observed_at, source, detail=None,
                 classified_by="code", dedupe_key=None):
    """Append one evidence row. Idempotent on dedupe_key so a rebuild converges."""
    if kind not in EVIDENCE_KINDS:
        raise ValueError(f"kind must be one of {EVIDENCE_KINDS}")
    detail_json = json.dumps(detail or {}, sort_keys=True)
    key = dedupe_key or f"{decision_id}|{kind}|{observed_at}|{source}|{detail_json}"
    exec_retry(
        conn,
        """INSERT INTO decision_evidence
           (decision_id, kind, observed_at, source, detail_json, classified_by, dedupe_key)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(dedupe_key) DO NOTHING""",
        (decision_id, kind, observed_at, source, detail_json, classified_by, key),
    )


def evidence_for(conn, decision_id):
    return rows_of(exec_retry(
        conn, "SELECT * FROM decision_evidence WHERE decision_id = ? ORDER BY observed_at",
        (decision_id,)))


# ── lessons (the model's own conclusions, code-gated) ──────────────────────

def lesson_gate_check(conn, scope_key, test_kind, source_decisions):
    """The creation gate. Returns (ok, reason). No gate, no lesson.

    Ported gate: two decisions sharing a normalized failure key, OR one severe
    event (a stop-out), OR a contradiction of an existing lesson. Code decides
    whether the gate is MET; it never decides whether the claim is true.
    """
    if test_kind not in TEST_KINDS:
        return False, f"test_kind must be one of {list(TEST_KINDS)} — the menu is fixed"
    if not scope_key or ":" not in scope_key:
        return False, "scope_key must look like symbol:<SYM>, setup:<slug> or venue:<slug>"

    active = rows_of(exec_retry(
        conn, "SELECT COUNT(*) AS n FROM lessons WHERE status IN ('tentative','active')"))[0]["n"]
    if active >= LESSON_MAX_ACTIVE:
        return False, f"cap reached: {active} active/tentative lessons (max {LESSON_MAX_ACTIVE})"

    in_scope = rows_of(exec_retry(
        conn, """SELECT COUNT(*) AS n FROM lessons
                 WHERE scope_key = ? AND status IN ('candidate','tentative','active')""",
        (scope_key,)))[0]["n"]
    if in_scope >= LESSON_MAX_PER_SCOPE:
        return False, f"cap reached: {in_scope} live lessons on {scope_key} (max {LESSON_MAX_PER_SCOPE})"

    ids = [d for d in (source_decisions or []) if d]
    if not ids:
        return False, ("no cited decisions — a lesson must cite the decisions it came "
                       "from (two sharing a failure, or one stop-out)")

    found = rows_of(exec_retry(
        conn,
        "SELECT decision_id, status, resolution FROM decisions "
        f"WHERE decision_id IN ({','.join('?' * len(ids))})",
        tuple(ids)))
    if len(found) < len(ids):
        missing = set(ids) - {r["decision_id"] for r in found}
        return False, f"unknown decision ids: {sorted(missing)}"

    # A settled decision keeps appearing in every later recall, so "write a
    # lesson when recall shows a settled decision" would fire EVERY cycle
    # forever. Refuse a second lesson built from the same evidence: the gate,
    # not the prompt, is what makes this once-only.
    already = rows_of(exec_retry(
        conn,
        "SELECT lesson_id, source_decisions_json FROM lessons WHERE scope_key = ?",
        (scope_key,)))
    cited_set = set(ids)
    for row in already:
        try:
            prior = set(json.loads(row["source_decisions_json"] or "[]"))
        except ValueError:
            continue
        if prior and prior == cited_set:
            return False, (f"lesson {row['lesson_id']} was already filed from exactly "
                           f"these decisions on {scope_key} — nothing new has settled")

    settled = [r for r in found if r["status"] != "open"]
    if len(settled) >= 2:
        return True, "two settled decisions cited"
    severe = [r for r in settled if r["status"] == "failed"]
    if severe:
        return True, "one severe outcome (a failed decision) cited"
    return False, ("gate unmet: cite two settled decisions, or one that FAILED. "
                   f"Cited {len(settled)} settled, {len(severe)} failed.")


def lesson_create(conn, now, scope_key, text, test_kind, source_decisions=None):
    """Create a candidate lesson. Caller MUST have passed lesson_gate_check."""
    exec_retry(
        conn,
        """INSERT INTO lessons
           (scope_key, text, test_kind, status, created_at, source_decisions_json, updated_at)
           VALUES (?,?,?, 'candidate', ?,?,?)""",
        (scope_key, text, test_kind, now,
         json.dumps(list(source_decisions or []), sort_keys=True), now),
    )
    rows = rows_of(exec_retry(conn, "SELECT * FROM lessons ORDER BY lesson_id DESC LIMIT 1"))
    return rows[0] if rows else None


def lesson_evidence_add(conn, now, lesson_id, kind, decision_id=None,
                        observed_at=None, classified_by="code", dedupe_key=None):
    if kind not in EVIDENCE_KINDS:
        raise ValueError(f"kind must be one of {EVIDENCE_KINDS}")
    seen = observed_at or now
    key = dedupe_key or f"{lesson_id}|{kind}|{decision_id}|{seen}"
    exec_retry(
        conn,
        """INSERT INTO lesson_evidence
           (lesson_id, kind, decision_id, observed_at, classified_by, dedupe_key)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT(dedupe_key) DO NOTHING""",
        (lesson_id, kind, decision_id, seen, classified_by, key),
    )
    return lesson_recompute(conn, now, lesson_id)


def lesson_recompute(conn, now, lesson_id):
    """Fold evidence rows into counts, score and lifecycle status.

    score = supports - 2*contradicts (contradictions count double: stale
    tactical advice is dangerous). The model never writes any of these numbers.
    """
    counts = {k: 0 for k in EVIDENCE_KINDS}
    for row in rows_of(exec_retry(
            conn, "SELECT kind, COUNT(*) AS n FROM lesson_evidence WHERE lesson_id = ? GROUP BY kind",
            (lesson_id,))):
        counts[row["kind"]] = row["n"]
    supports, contradicts, neutrals = (counts["support"], counts["contradict"],
                                       counts["eligible_neutral"])
    score = supports - 2 * contradicts
    trials = supports + contradicts + neutrals
    contra_rate = (contradicts / trials) if trials else 0.0

    current = rows_of(exec_retry(conn, "SELECT * FROM lessons WHERE lesson_id = ?", (lesson_id,)))
    if not current:
        return None
    status = current[0]["status"]
    if status not in ("retired", "invalidated"):
        if contradicts >= INVALIDATE_CONTRADICTS and score <= 0:
            status = "invalidated"
        elif (trials >= ACTIVE_TRIALS and supports >= ACTIVE_SUPPORTS
                and contra_rate <= ACTIVE_MAX_CONTRADICTION_RATE):
            status = "active"
        elif supports >= TENTATIVE_SUPPORTS:
            status = "tentative"

    last_observed = rows_of(exec_retry(
        conn, "SELECT MAX(observed_at) AS t FROM lesson_evidence WHERE lesson_id = ?",
        (lesson_id,)))[0]["t"]
    exec_retry(
        conn,
        """UPDATE lessons SET supports = ?, contradicts = ?, neutrals = ?, score = ?,
                              status = ?, last_observed_at = COALESCE(?, last_observed_at),
                              updated_at = ?
           WHERE lesson_id = ?""",
        (supports, contradicts, neutrals, score, status, last_observed, now, lesson_id),
    )
    return lesson_get(conn, lesson_id)


def lesson_get(conn, lesson_id):
    rows = rows_of(exec_retry(conn, "SELECT * FROM lessons WHERE lesson_id = ?", (lesson_id,)))
    return rows[0] if rows else None


def lessons_for_scope(conn, scope_keys, limit=LESSON_MAX_PER_SCOPE):
    """Live lessons for the given scope keys, best-supported first. Retired and
    invalidated rows are KEPT in the table but never returned here."""
    keys = [k for k in (scope_keys or []) if k]
    if not keys:
        return []
    placeholders = ",".join("?" * len(keys))
    return rows_of(exec_retry(
        conn,
        f"""SELECT * FROM lessons
            WHERE scope_key IN ({placeholders})
              AND status IN ('candidate','tentative','active')
            ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'tentative' THEN 1 ELSE 2 END,
                     score DESC, last_observed_at DESC
            LIMIT ?""",
        tuple(keys) + (int(limit),)))


def lesson_mark_used(conn, now, lesson_ids):
    for lesson_id in lesson_ids or []:
        exec_retry(conn,
                   "UPDATE lessons SET uses = uses + 1, last_used_at = ?, updated_at = ? "
                   "WHERE lesson_id = ?", (now, now, lesson_id))


def lesson_sweep(conn, now, cutoff):
    """Retire lessons with no eligible observation since `cutoff` (UTC ISO).

    Structural staleness — the model is never asked to notice. Rows are retired,
    never deleted: history survives for audit.
    """
    stale = rows_of(exec_retry(
        conn,
        """SELECT lesson_id FROM lessons
           WHERE status IN ('candidate','tentative','active')
             AND COALESCE(last_observed_at, created_at) < ?""",
        (cutoff,)))
    for row in stale:
        exec_retry(conn,
                   "UPDATE lessons SET status = 'retired', retired_at = ?, "
                   "retired_reason = ?, updated_at = ? WHERE lesson_id = ?",
                   (now, f"no eligible observation since {cutoff}", now, row["lesson_id"]))
    return [r["lesson_id"] for r in stale]


def lessons_needing_reverify(conn, cutoff):
    return rows_of(exec_retry(
        conn,
        """SELECT * FROM lessons
           WHERE status IN ('tentative','active')
             AND (uses >= ? OR COALESCE(last_observed_at, created_at) < ?)
           ORDER BY last_observed_at""",
        (REVERIFY_USES, cutoff)))


# ── intentions (forward claims) ────────────────────────────────────────────

def intention_add(conn, now, text, trigger_kind, trigger=None, symbol=None,
                  expires_at=None, max_fires=3):
    """File a forward claim. DEDUPED while live: the same thing the agent is
    holding off for still qualifies next cycle, so an undeduped file-it-every-
    cycle instruction would flood the table with rows that each get their own
    3 fires.
    An identical live intention is returned as-is instead of duplicated."""
    if trigger_kind not in TRIGGER_KINDS:
        raise ValueError(f"trigger_kind must be one of {TRIGGER_KINDS}")
    trigger_json = json.dumps(trigger or {}, sort_keys=True)
    duplicate = rows_of(exec_retry(
        conn,
        """SELECT * FROM intentions
           WHERE status IN ('pending','fired') AND fired_count < max_fires
             AND text = ? AND trigger_kind = ? AND trigger_json = ?
             AND (symbol IS ? OR symbol = ?)
           ORDER BY intention_id DESC LIMIT 1""",
        (text, trigger_kind, trigger_json, symbol, symbol)))
    if duplicate:
        return duplicate[0]
    exec_retry(
        conn,
        """INSERT INTO intentions
           (text, symbol, trigger_kind, trigger_json, created_at, expires_at,
            status, max_fires, updated_at)
           VALUES (?,?,?,?,?,?, 'pending', ?,?)""",
        (text, symbol, trigger_kind, trigger_json,
         now, expires_at, int(max_fires), now),
    )
    rows = rows_of(exec_retry(conn, "SELECT * FROM intentions ORDER BY intention_id DESC LIMIT 1"))
    return rows[0] if rows else None


def intentions_pending(conn, symbol=None):
    sql = ("SELECT * FROM intentions WHERE status IN ('pending','fired') "
           "AND fired_count < max_fires")
    params = []
    if symbol is not None:
        sql += " AND (symbol IS NULL OR symbol = ?)"; params.append(symbol)
    sql += " ORDER BY created_at"
    return rows_of(exec_retry(conn, sql, tuple(params)))


def intention_fire(conn, now, intention_id):
    exec_retry(
        conn,
        """UPDATE intentions SET status = 'fired', fired_count = fired_count + 1,
                                 last_fired_at = ?, updated_at = ?
           WHERE intention_id = ?""",
        (now, now, intention_id),
    )
    return intention_get(conn, intention_id)


def intention_ack(conn, now, intention_id):
    exec_retry(conn,
               "UPDATE intentions SET status = 'acknowledged', acknowledged_at = ?, "
               "updated_at = ? WHERE intention_id = ?", (now, now, intention_id))
    return intention_get(conn, intention_id)


def intention_expire(conn, now, cutoff):
    """Expire past-deadline intentions and any that hit max_fires. Rows survive."""
    exec_retry(
        conn,
        """UPDATE intentions SET status = 'expired', updated_at = ?
           WHERE status IN ('pending','fired')
             AND ((expires_at IS NOT NULL AND expires_at < ?) OR fired_count >= max_fires)""",
        (now, cutoff),
    )


def intention_get(conn, intention_id):
    rows = rows_of(exec_retry(conn, "SELECT * FROM intentions WHERE intention_id = ?",
                              (intention_id,)))
    return rows[0] if rows else None


# ── recall ledger ──────────────────────────────────────────────────────────

def recall_log(conn, now, symbol, item_ids):
    ids = list(item_ids or [])
    exec_retry(
        conn,
        "INSERT INTO recalls (at, symbol, item_ids_json, item_count) VALUES (?,?,?,?)",
        (now, symbol, json.dumps(ids, sort_keys=True), len(ids)),
    )
