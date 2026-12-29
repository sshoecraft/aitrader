"""broker.db: the broker daemon's database. The daemon is its only writer; the
dashboard API opens it read-only.

  instruments      the broker's own instrument ids. A future has two levels: a
                   root row (sec_type FUT, no expiry) and one row per dated
                   contract under it, so a roll is a new contract row and an id
                   never changes meaning. `key` is the canonical identity two
                   backends must agree on for one row to serve both.
                   `price_magnifier` is filled from the contract's details the
                   first time the daemon reads them.
  instrument_map   (backend, native id) -> instrument: IBKR's con_id here, a
                   TradeStation symbol for that backend. Filled the first time a
                   backend reports or resolves the contract.
  orders           every order seen, with the connection that placed it (IBKR:
                   the client id), so a modify or cancel goes out on that one.
  live_state       the latest account / positions / orders the recorder read,
                   and the error when the last read failed.
  equity_snapshots account equity over time (one row per recorder snapshot).
  account_fills    every client's executions on the account.
  actions          one row per call the daemon handled and per event a backend
                   pushed (fills, order status, connection up/down): the log the
                   dashboard shows, streamed at GET /events.

Times are UTC ISO-8601 strings. Nothing here stores an account id.
"""

import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS instruments (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_id     INTEGER REFERENCES instruments(id),
    key           TEXT NOT NULL UNIQUE,
    sec_type      TEXT,
    symbol        TEXT,
    exchange      TEXT,
    currency      TEXT,
    expiry        TEXT,
    strike        REAL,
    "right"       TEXT,
    multiplier    TEXT,
    local_symbol  TEXT,
    trading_class TEXT,
    price_magnifier REAL,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS instrument_map (
    backend       TEXT NOT NULL,
    native_id     TEXT NOT NULL,
    instrument_id INTEGER NOT NULL REFERENCES instruments(id),
    PRIMARY KEY (backend, native_id)
);
CREATE INDEX IF NOT EXISTS idx_map_instrument ON instrument_map(instrument_id);

CREATE TABLE IF NOT EXISTS orders (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    backend       TEXT NOT NULL,
    perm_id       TEXT NOT NULL,
    order_id      INTEGER,
    connection    INTEGER,
    instrument_id INTEGER,
    action        TEXT,
    quantity      REAL,
    order_type    TEXT,
    status        TEXT,
    order_ref     TEXT,
    reason        TEXT,
    first_seen    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    UNIQUE (backend, perm_id)
);

CREATE TABLE IF NOT EXISTS live_state (
    kind        TEXT PRIMARY KEY,
    data        TEXT,
    recorded_at TEXT,
    error       TEXT,
    error_at    TEXT
);

CREATE TABLE IF NOT EXISTS equity_snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT NOT NULL,
    equity          REAL,
    cash            REAL,
    buying_power    REAL,
    realized_pnl    REAL,
    unrealized_pnl  REAL,
    notes           TEXT
);
CREATE INDEX IF NOT EXISTS idx_equity_ts ON equity_snapshots(ts);

CREATE TABLE IF NOT EXISTS account_fills (
    exec_id             TEXT PRIMARY KEY,
    instrument_id       INTEGER,
    symbol              TEXT NOT NULL,
    sec_type            TEXT,
    side                TEXT NOT NULL,
    qty                 REAL NOT NULL,
    price               REAL NOT NULL,
    fill_time           TEXT NOT NULL,
    client_id           INTEGER,
    order_id            TEXT,
    perm_id             TEXT,
    order_ref           TEXT,
    exchange            TEXT,
    commission          REAL,
    commission_currency TEXT,
    realized_pnl        REAL,
    synced_at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_af_time ON account_fills(fill_time);

CREATE TABLE IF NOT EXISTS actions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT NOT NULL,
    kind          TEXT NOT NULL,      -- call | fill | order_status | connection
    role          TEXT,
    tool          TEXT,
    instrument_id INTEGER,
    changes_account INTEGER NOT NULL DEFAULT 0,
    args          TEXT,
    result        TEXT,
    error         TEXT,
    latency_ms    REAL
);
CREATE INDEX IF NOT EXISTS idx_actions_ts ON actions(ts);

-- Bars are kept in bars.db (barstore.py), not here. A broker.db from before
-- 2.24.0 may still hold the tables `bars` and `bar_spans` it kept them in;
-- nothing reads them now.
"""


def utcnow_iso():
    return datetime.now(timezone.utc).isoformat()


def connect(path, readonly=False):
    """A connection to broker.db. Read-only opens never create the file or the
    schema (the daemon does both)."""
    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30,
                               isolation_level=None, check_same_thread=False)
    else:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        conn = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        # Columns added after a database was first created.
        have = {r[1] for r in conn.execute("PRAGMA table_info(orders)")}
        if "reason" not in have:
            conn.execute("ALTER TABLE orders ADD COLUMN reason TEXT")
        have = {r[1] for r in conn.execute("PRAGMA table_info(instruments)")}
        if "price_magnifier" not in have:
            conn.execute("ALTER TABLE instruments ADD COLUMN price_magnifier REAL")
    conn.row_factory = sqlite3.Row
    return conn


def execute(conn, sql, params=(), retries=4):
    """Execute, retrying a transient 'database is locked'."""
    for attempt in range(retries):
        try:
            return conn.execute(sql, params)
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower() and attempt < retries - 1:
                time.sleep(0.05 * (2 ** attempt))
                continue
            raise


def rows(cur):
    return [dict(r) for r in cur.fetchall()]


# ── instruments ──────────────────────────────────────────────────────

def instrument_key(f):
    """The canonical identity: the same contract named by two backends must
    produce the same key. A future's contract is keyed on its contract month
    (YYYYMM), which every broker shares; IBKR's last-trade day is kept in
    the row, not the key."""
    sec_type = (f.get("sec_type") or "").upper()
    expiry = str(f.get("expiry") or "")
    if sec_type == "FUT":
        expiry = expiry[:6]
    elif sec_type == "CONTFUT":
        expiry = ""
    strike = f.get("strike")
    strike = "" if strike in (None, "") else f"{float(strike):g}"
    parts = (sec_type, f.get("symbol") or "", f.get("exchange") or "", f.get("currency") or "",
             expiry, strike, f.get("right") or "")
    return "|".join(str(p).upper() for p in parts)


def root_fields(f):
    return {"sec_type": "FUT", "symbol": f.get("symbol"), "exchange": f.get("exchange"),
            "currency": f.get("currency")}


def insert_instrument(conn, f, parent_id=None):
    key = instrument_key(f)
    row = execute(conn, "SELECT id FROM instruments WHERE key = ?", (key,)).fetchone()
    if row:
        return row["id"]
    cur = execute(
        conn,
        """INSERT INTO instruments (parent_id, key, sec_type, symbol, exchange, currency, expiry,
           strike, "right", multiplier, local_symbol, trading_class, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (parent_id, key, f.get("sec_type"), f.get("symbol"), f.get("exchange"), f.get("currency"),
         f.get("expiry"), f.get("strike"), f.get("right"), f.get("multiplier"),
         f.get("local_symbol"), f.get("trading_class"), utcnow_iso()))
    return cur.lastrowid


def instrument_id(conn, backend, native_id, fields):
    """The broker's id for a backend's contract, created on first sight. A
    dated future is created under its root."""
    row = execute(conn, "SELECT instrument_id FROM instrument_map WHERE backend = ? AND native_id = ?",
                  (backend, native_id)).fetchone()
    if row:
        return row["instrument_id"]
    parent = None
    if (fields.get("sec_type") or "").upper() == "FUT" and fields.get("expiry"):
        parent = insert_instrument(conn, root_fields(fields))
    iid = insert_instrument(conn, fields, parent)
    execute(conn, "INSERT OR IGNORE INTO instrument_map (backend, native_id, instrument_id) VALUES (?,?,?)",
            (backend, native_id, iid))
    return iid


def instrument_twin(conn, backend, fields):
    """The stock another backend's contract is already kept as: by its symbol,
    whatever exchange the row was first seen on (F was kept from NYSE at IBKR and
    came from SMART at Alpaca, two instruments for one stock)."""
    row = execute(conn, """SELECT m.instrument_id FROM instrument_map m JOIN instruments i ON i.id = m.instrument_id
                           WHERE m.backend = ? AND i.sec_type = 'STK' AND i.symbol = ? AND i.currency = ?
                           ORDER BY m.rowid DESC LIMIT 1""",
                  (backend, fields.get("symbol"), fields.get("currency") or "USD")).fetchone()
    return row["instrument_id"] if row else None


def instrument_map_to(conn, backend, native_id, iid):
    """Name an instrument by one more backend's id for it."""
    execute(conn, """INSERT INTO instrument_map (backend, native_id, instrument_id) VALUES (?,?,?)
                     ON CONFLICT(backend, native_id) DO UPDATE SET instrument_id = excluded.instrument_id""",
            (backend, native_id, int(iid)))


def instrument_known(conn, backend, native_id):
    """The broker's id for a backend's contract it has seen, else None."""
    row = execute(conn, "SELECT instrument_id FROM instrument_map WHERE backend = ? AND native_id = ?",
                  (backend, native_id)).fetchone()
    return row["instrument_id"] if row else None


def instrument(conn, iid):
    row = execute(conn, "SELECT * FROM instruments WHERE id = ?", (int(iid),)).fetchone()
    return dict(row) if row else None


def instrument_set_magnifier(conn, iid, magnifier):
    """The contract's price magnifier (IBKR: 100 for a future quoted in cents,
    whose multiplier is in dollars), from its contract details."""
    execute(conn, "UPDATE instruments SET price_magnifier = ? WHERE id = ?", (float(magnifier), int(iid)))


def native_id(conn, backend, iid):
    """The backend's id for an instrument. A stock given a new one (a reverse
    split, a new CUSIP) has both here, and the newest is the one that trades:
    PMAX was asked for by its dead id and could not be watched (2026-12-22)."""
    row = execute(conn, """SELECT m.native_id FROM instrument_map m JOIN instruments i ON i.id = m.instrument_id
                           WHERE m.backend = ? AND m.instrument_id = ?
                           ORDER BY CASE WHEN i.sec_type = 'STK' THEN -m.rowid ELSE m.rowid END LIMIT 1""",
                  (backend, int(iid))).fetchone()
    return row["native_id"] if row else None


# ── orders ───────────────────────────────────────────────────────────

def order_upsert(conn, backend, perm_id, order_id=None, connection=None, instrument_id=None,
                 action=None, quantity=None, order_type=None, status=None, order_ref=None, reason=None):
    now = utcnow_iso()
    execute(
        conn,
        """INSERT INTO orders (backend, perm_id, order_id, connection, instrument_id, action, quantity,
           order_type, status, order_ref, reason, first_seen, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(backend, perm_id) DO UPDATE SET
             order_id      = COALESCE(excluded.order_id, orders.order_id),
             connection    = COALESCE(orders.connection, excluded.connection),
             instrument_id = COALESCE(excluded.instrument_id, orders.instrument_id),
             action        = COALESCE(excluded.action, orders.action),
             quantity      = COALESCE(excluded.quantity, orders.quantity),
             order_type    = COALESCE(excluded.order_type, orders.order_type),
             status        = COALESCE(excluded.status, orders.status),
             order_ref     = COALESCE(excluded.order_ref, orders.order_ref),
             reason        = COALESCE(orders.reason, excluded.reason),
             updated_at    = excluded.updated_at""",
        (backend, str(perm_id), order_id, connection, instrument_id, action, quantity, order_type,
         status, order_ref, reason or None, now, now))


def orders_by_perm(conn):
    return {r["perm_id"]: r for r in rows(execute(conn, "SELECT * FROM orders"))}


def order_connection(conn, backend, perm_id):
    row = execute(conn, "SELECT connection FROM orders WHERE backend = ? AND perm_id = ?",
                  (backend, str(perm_id))).fetchone()
    return row["connection"] if row and row["connection"] is not None else None


# ── live state ───────────────────────────────────────────────────────

def live_set(conn, kind, data):
    execute(conn, """INSERT INTO live_state (kind, data, recorded_at, error, error_at) VALUES (?,?,?,NULL,NULL)
                     ON CONFLICT(kind) DO UPDATE SET data = excluded.data, recorded_at = excluded.recorded_at,
                       error = NULL, error_at = NULL""",
            (kind, json.dumps(data), utcnow_iso()))


def live_error(conn, kind, error):
    """Record a failed read; the last good data stays, so a reader can show it
    with its age and the error."""
    execute(conn, """INSERT INTO live_state (kind, error, error_at) VALUES (?,?,?)
                     ON CONFLICT(kind) DO UPDATE SET error = excluded.error, error_at = excluded.error_at""",
            (kind, str(error), utcnow_iso()))


def live_read(conn):
    out = {}
    for r in rows(execute(conn, "SELECT * FROM live_state")):
        r["data"] = json.loads(r["data"]) if r["data"] else None
        out[r["kind"]] = r
    return out


# ── equity snapshots ─────────────────────────────────────────────────

def equity_write(conn, ts, equity=None, cash=None, buying_power=None, realized_pnl=None,
                 unrealized_pnl=None, notes=None):
    execute(conn, """INSERT INTO equity_snapshots (ts, equity, cash, buying_power, realized_pnl,
                     unrealized_pnl, notes) VALUES (?,?,?,?,?,?,?)""",
            (ts, equity, cash, buying_power, realized_pnl, unrealized_pnl, notes))


def equity_read(conn, limit=50, since=None):
    """Newest first by ts (the snapshot time, not insertion order: imported
    history is inserted out of time order)."""
    sql, params = "SELECT * FROM equity_snapshots WHERE 1=1", []
    if since is not None:
        sql += " AND ts >= ?"
        params.append(since)
    sql += " ORDER BY ts DESC, id DESC LIMIT ?"
    params.append(int(limit))
    return rows(execute(conn, sql, tuple(params)))


def equity_first_since(conn, since):
    """The equity of the earliest snapshot at or after `since`, or None."""
    row = execute(conn, """SELECT equity FROM equity_snapshots WHERE ts >= ? AND equity IS NOT NULL
                           ORDER BY ts ASC, id ASC LIMIT 1""", (since,)).fetchone()
    return row["equity"] if row else None


# ── account fills ────────────────────────────────────────────────────

def account_fill_upsert(conn, exec_id, symbol, side, qty, price, fill_time, instrument_id=None,
                        sec_type=None, client_id=None, order_id=None, perm_id=None, order_ref=None,
                        exchange=None, commission=None, commission_currency=None, realized_pnl=None):
    """Execution facts are written once; the commission report, which IBKR
    sends after the execution, fills in on a later sync."""
    execute(
        conn,
        """INSERT INTO account_fills (exec_id, instrument_id, symbol, sec_type, side, qty, price, fill_time,
           client_id, order_id, perm_id, order_ref, exchange, commission, commission_currency,
           realized_pnl, synced_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(exec_id) DO UPDATE SET
             commission          = COALESCE(account_fills.commission, excluded.commission),
             commission_currency = COALESCE(account_fills.commission_currency, excluded.commission_currency),
             realized_pnl        = COALESCE(account_fills.realized_pnl, excluded.realized_pnl),
             synced_at           = excluded.synced_at""",
        (exec_id, instrument_id, symbol, sec_type, side, qty, price, fill_time, client_id, order_id,
         perm_id, order_ref, exchange, commission, commission_currency, realized_pnl, utcnow_iso()))


def account_fill_exists(conn, exec_id):
    return execute(conn, "SELECT 1 FROM account_fills WHERE exec_id = ?", (exec_id,)).fetchone() is not None


def account_fills_first_recorded(conn, imported_prefix):
    """The time of the earliest fill the backend reported itself (not one
    imported from a statement), or None."""
    row = execute(conn, """SELECT fill_time FROM account_fills WHERE exec_id NOT LIKE ?
                           ORDER BY julianday(fill_time) LIMIT 1""", (imported_prefix + "%",)).fetchone()
    return row["fill_time"] if row else None


def account_fills_realized_since(conn, since):
    """The realized P&L of every fill at or after `since` (0 with none)."""
    row = execute(conn, """SELECT COALESCE(SUM(realized_pnl), 0) AS r FROM account_fills
                           WHERE julianday(fill_time) >= julianday(?)""", (since,)).fetchone()
    return float(row["r"])


def account_fills_read(conn, since=None, limit=1000):
    """Newest first. `since` is compared as an instant (julianday), never as
    a string: stored times and callers' times differ in separator."""
    sql, params = "SELECT * FROM account_fills WHERE 1=1", []
    if since is not None:
        if execute(conn, "SELECT julianday(?) AS j", (since,)).fetchone()["j"] is None:
            raise ValueError(f"since must be an ISO-8601 time, got {since!r}")
        sql += " AND julianday(fill_time) >= julianday(?)"
        params.append(since)
    sql += " ORDER BY julianday(fill_time) DESC, exec_id DESC LIMIT ?"
    params.append(int(limit))
    return rows(execute(conn, sql, tuple(params)))


# ── actions ──────────────────────────────────────────────────────────

def action_write(conn, kind, role=None, tool=None, instrument_id=None, changes_account=False,
                 args=None, result=None, error=None, latency_ms=None):
    cur = execute(
        conn,
        """INSERT INTO actions (ts, kind, role, tool, instrument_id, changes_account, args, result, error,
           latency_ms) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (utcnow_iso(), kind, role, tool, instrument_id, int(bool(changes_account)),
         None if args is None else json.dumps(args, default=str),
         None if result is None else json.dumps(result, default=str), error, latency_ms))
    return cur.lastrowid


def actions_read(conn, since_id=0, limit=500, include_reads=False):
    """Oldest first after since_id. Reads (calls that change nothing) are
    left out unless include_reads; fills, order status and connection events
    are always included."""
    sql = "SELECT * FROM actions WHERE id > ?"
    if not include_reads:
        sql += " AND NOT (kind = 'call' AND changes_account = 0 AND error IS NULL)"
    sql += " ORDER BY id LIMIT ?"
    out = rows(execute(conn, sql, (int(since_id), int(limit))))
    for r in out:
        for k in ("args", "result"):
            if r[k]:
                r[k] = json.loads(r[k])
    return out


def actions_tail(conn, limit=200, include_reads=False):
    """The newest `limit` actions, oldest first."""
    sql = "SELECT id FROM actions"
    if not include_reads:
        sql += " WHERE NOT (kind = 'call' AND changes_account = 0 AND error IS NULL)"
    sql += " ORDER BY id DESC LIMIT 1 OFFSET ?"
    row = execute(conn, sql, (max(0, int(limit) - 1),)).fetchone()
    return actions_read(conn, since_id=(row["id"] - 1) if row else 0, limit=limit,
                        include_reads=include_reads)


class Writer:
    """The daemon's one write connection, serialized: backends emit events
    from their own connection threads."""

    def __init__(self, path):
        self.conn = connect(path)
        self.lock = threading.Lock()

    def __call__(self, fn, *args, **kwargs):
        with self.lock:
            return fn(self.conn, *args, **kwargs)
