"""control.db: the control plane's tasks and reports. aitrader-control is its
only writer; the dashboard API opens it read-only.

  tasks     one row per task the trader set. `body` is the whole task as JSON
            (what the trader wrote and what has happened to it since); `kind`,
            `state` and `instrument_id` are copied out of it for queries.
  reports   what the control plane did, in order: one row per event of a
            task's life. `delivered` is set once the trader has been handed
            the report, so a report raised while no session was listening,
            or between two sessions, is still handed to the next.

Times are UTC ISO-8601 strings.
"""

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL,
    state         TEXT NOT NULL,
    instrument_id INTEGER,
    created       TEXT NOT NULL,
    updated       TEXT NOT NULL,
    body          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_state ON tasks(state);

CREATE TABLE IF NOT EXISTS reports (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,
    task_id   INTEGER,
    kind      TEXT NOT NULL,
    body      TEXT NOT NULL,
    delivered INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_reports_delivered ON reports(delivered);
"""

# States in which a task still has something to do.
OPEN_STATES = ("armed", "firing", "working", "holding", "closing")


def utcnow_iso():
    return datetime.now(timezone.utc).isoformat()


def connect(path, readonly=False):
    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30, isolation_level=None,
                               check_same_thread=False)
    else:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        conn = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
    conn.row_factory = sqlite3.Row
    return conn


class Store:
    """The one write connection, serialized: the control thread writes, and
    the HTTP handlers read and mark reports delivered."""

    def __init__(self, path):
        self.conn = connect(path)
        self.lock = threading.Lock()

    def task_insert(self, body):
        """Store a new task; its id is set in `body` and returned."""
        now = utcnow_iso()
        with self.lock:
            cur = self.conn.execute(
                "INSERT INTO tasks (kind, state, instrument_id, created, updated, body) VALUES (?,?,?,?,?,?)",
                (body["kind"], body["state"], body.get("instrument_id"), now, now, "{}"))
            body["id"] = cur.lastrowid
            body["created"] = now
            self.conn.execute("UPDATE tasks SET body = ? WHERE id = ?", (json.dumps(body, default=str), body["id"]))
        return body["id"]

    def task_save(self, body):
        with self.lock:
            self.conn.execute("UPDATE tasks SET state = ?, updated = ?, body = ? WHERE id = ?",
                              (body["state"], utcnow_iso(), json.dumps(body, default=str), body["id"]))

    def tasks(self, states=None):
        sql, params = "SELECT body FROM tasks", ()
        if states:
            sql += f" WHERE state IN ({','.join('?' * len(states))})"
            params = tuple(states)
        with self.lock:
            rows = self.conn.execute(sql + " ORDER BY id", params).fetchall()
        return [json.loads(r["body"]) for r in rows]

    def finished_on(self, instrument_id, states, limit=20):
        """The newest tasks on a contract that ended in one of these states."""
        with self.lock:
            rows = self.conn.execute(
                f"SELECT body FROM tasks WHERE instrument_id = ? AND state IN ({','.join('?' * len(states))}) "
                "ORDER BY id DESC LIMIT ?", (instrument_id, *states, limit)).fetchall()
        return [json.loads(r["body"]) for r in rows]

    def report(self, task_id, kind, body, delivered=False):
        """Write one report; its id. `delivered` for one the trader is being
        handed this moment, in the answer to its own call."""
        with self.lock:
            cur = self.conn.execute("INSERT INTO reports (ts, task_id, kind, body, delivered) VALUES (?,?,?,?,?)",
                                    (utcnow_iso(), task_id, kind, json.dumps(body, default=str), int(delivered)))
            return cur.lastrowid

    def reports(self, after=0, limit=50, undelivered=False):
        sql = "SELECT * FROM reports WHERE id > ?"
        if undelivered:
            sql += " AND delivered = 0"
        with self.lock:
            rows = self.conn.execute(sql + " ORDER BY id LIMIT ?", (int(after), int(limit))).fetchall()
        return [{"report": r["id"], "at": r["ts"], "task": r["task_id"], "what": r["kind"],
                 **json.loads(r["body"])} for r in rows]

    def delivered(self, up_to):
        with self.lock:
            self.conn.execute("UPDATE reports SET delivered = 1 WHERE id <= ? AND delivered = 0", (int(up_to),))

    def delivered_ids(self, ids):
        with self.lock:
            self.conn.execute("UPDATE reports SET delivered = 1 WHERE delivered = 0 "
                              "AND id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))
