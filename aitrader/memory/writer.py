"""What happened, from the instance's own records into its memory.

Reads, read-only and from cursors kept in <state_dir>/writer.json:

    broker.db  account_fills   each fill; a position back to flat is a closed
                               trade, its outcome and the root's running record
               actions         order_status Inactive: the broker refused an
                               order; connection down then up: an outage
    control.db reports         refused, cannot_evaluate, expired, foreign_fill

A restart resumes at the cursors, so nothing is missed and nothing written
twice (aimemory also takes a restated line as the same row). Each memory
carries its event's own time (`observed_at`), so writing late never changes
what a line says or when.

Episodes: one per trade, `trade:<instrument>:<n>`, n counting the trades on
that instrument. While flat, a block asked for on it is under the next
trade's number, so what the trader was shown before it opened belongs to the
trade it opened.
"""

import json
import logging
import os
import sqlite3

from aitrader.memory import facts

log = logging.getLogger("aitrader.memory")

REPORT_KINDS = ("refused", "cannot_evaluate", "expired", "foreign_fill")
BATCH = 500
EPSILON = 1e-9


def readonly(path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


class Writer:
    def __init__(self, memory, broker_db, control_db, state_path):
        self.memory = memory
        self.broker_db = broker_db
        self.control_db = control_db
        self.state_path = state_path
        self.state = {"cursors": {"fills": 0, "actions": 0, "reports": 0}, "positions": {}, "closed": {},
                      "records": {}, "down": {}, "rejected": {}}
        if os.path.exists(state_path):
            with open(state_path, encoding="utf-8") as fh:
                self.state.update(json.load(fh))
        self.written = 0

    def save(self):
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.state, fh)
        os.replace(tmp, self.state_path)

    def remember(self, text, at, source, key=None):
        self.memory.remember(text, kind="event", attribution="observed", observed_at=facts.when(at).timestamp(),
                             source=source, key=key)
        self.written += 1

    # -- episodes ----------------------------------------------------------

    def episode(self, instrument):
        """The episode a block on this instrument belongs to: the open trade's,
        or while flat the next one's."""
        key = str(instrument)
        pos = self.state["positions"].get(key)
        n = pos["n"] if pos and abs(pos["qty"]) > EPSILON else self.state["closed"].get(key, 0) + 1
        return f"trade:{key}:{n}"

    # -- the reading ---------------------------------------------------------

    def poll(self):
        """One pass over every source; how many memories it wrote."""
        before = self.written
        if os.path.exists(self.broker_db):
            with readonly(self.broker_db) as db:
                roots = {r["id"]: r["symbol"] for r in db.execute("SELECT id, symbol FROM instruments")}
                self.fills(db, roots)
                self.actions(db)
        if self.control_db and os.path.exists(self.control_db):
            with readonly(self.control_db) as db:
                self.reports(db)
        if self.written != before:
            self.save()
        return self.written - before

    def fills(self, db, roots):
        while True:
            rows = db.execute("SELECT rowid AS seq, * FROM account_fills WHERE rowid > ? ORDER BY rowid LIMIT ?",
                              (self.state["cursors"]["fills"], BATCH)).fetchall()
            if not rows:
                return
            for f in rows:
                root = roots.get(f["instrument_id"]) or f["symbol"]
                order = str(f["perm_id"] or f["order_id"] or f["exec_id"])
                seen = self.state.setdefault("order_fills", {})
                seen[order] = seen.get(order, 0) + 1
                if len(seen) > 5000:
                    for old in list(seen)[:1000]:
                        del seen[old]
                self.remember(facts.fill_text(f, root, seen[order]), f["fill_time"], f"broker:fill:{f['exec_id']}")
                self.position(f, root)
                self.state["cursors"]["fills"] = f["seq"]
            self.save()

    def position(self, f, root):
        key = str(f["instrument_id"] if f["instrument_id"] is not None else f["symbol"])
        qty = float(f["qty"]) * (1 if facts.bought(f["side"]) else -1)
        price = float(f["price"])
        pos = self.state["positions"].get(key)
        if not pos or abs(pos["qty"]) < EPSILON:
            self.state["positions"][key] = self.opened(key, f, root, qty, price)
            return
        if (pos["qty"] > 0) == (qty > 0):
            pos["qty"] += qty
            pos["entry_qty"] += abs(qty)
            pos["entry_value"] += abs(qty) * price
            return
        closing = min(abs(qty), abs(pos["qty"]))
        pos["exit_qty"] += closing
        pos["exit_value"] += closing * price
        pnl = facts.realized(f["realized_pnl"])
        if pnl is None:
            pos["realized_known"] = False
        else:
            pos["realized"] += pnl
        left = pos["qty"] + qty
        if abs(left) < EPSILON or (left > 0) != (pos["qty"] > 0):
            pos["closed_at"] = f["fill_time"]
            self.closed(key, pos, f)
            rest = left if abs(left) > EPSILON else 0.0
            self.state["positions"][key] = self.opened(key, f, root, rest, price) if rest else {"qty": 0.0}
        else:
            pos["qty"] = left

    def opened(self, key, f, root, qty, price):
        return {"qty": qty, "side": 1 if qty > 0 else -1, "n": self.state["closed"].get(key, 0) + 1,
                "symbol": f["symbol"], "root": root, "opened_at": f["fill_time"],
                "entry_qty": abs(qty), "entry_value": abs(qty) * price, "exit_qty": 0.0, "exit_value": 0.0,
                "realized": 0.0, "realized_known": True}

    def closed(self, key, pos, f):
        trade = {**pos, "realized": pos["realized"] if pos["realized_known"] else None}
        text = facts.trade_text(trade)
        self.remember(text, f["fill_time"], f"broker:trade:{key}:{pos['n']}")
        self.state["closed"][key] = pos["n"]
        if trade["realized"] is not None:
            self.memory.outcome(f"trade:{key}:{pos['n']}", "success" if trade["realized"] > 0 else "failure",
                                evidence=text)
            root = pos["root"] or pos["symbol"]
            rec = self.state["records"].setdefault(root, {"closed": 0, "gains": 0, "losses": 0, "net": 0.0,
                                                          "since": f["fill_time"]})
            rec["closed"] += 1
            rec["gains" if trade["realized"] > 0 else "losses"] += 1
            rec["net"] += trade["realized"]
            self.remember(facts.record_text(root, rec), f["fill_time"], f"broker:record:{root}",
                          key=f"record:{root}")

    def actions(self, db):
        while True:
            rows = db.execute("SELECT id, ts, kind, result FROM actions WHERE id > ? "
                              "AND kind IN ('order_status', 'connection') ORDER BY id LIMIT ?",
                              (self.state["cursors"]["actions"], BATCH)).fetchall()
            if not rows:
                return
            for row in rows:
                self.state["cursors"]["actions"] = row["id"]
                try:
                    data = json.loads(row["result"] or "{}")
                except ValueError:
                    continue
                if row["kind"] == "order_status":
                    self.order_status(data.get("order") or {}, row["ts"])
                else:
                    self.connection(data, row["ts"])
            self.save()

    def order_status(self, order, ts):
        perm = str(order.get("perm_id") or "")
        if order.get("status") != "Inactive" or not perm or perm in self.state["rejected"]:
            return
        self.state["rejected"][perm] = ts
        self.remember(facts.rejected_text(order, ts), ts, f"broker:rejected:{perm}")

    def connection(self, data, ts):
        role = data.get("role") or "all"
        key = f"{role}:{data.get('connection')}"
        if data.get("state") == "down":
            self.state["down"].setdefault(key, ts)
        elif data.get("state") == "up" and key in self.state["down"]:
            down = self.state["down"].pop(key)
            what = "broker" if role in ("all", "trader") else f"broker ({role})"
            self.remember(facts.outage_text(what, down, ts), ts, f"broker:outage:{key}:{down}")

    def reports(self, db):
        marks = ",".join("?" * len(REPORT_KINDS))
        while True:
            rows = db.execute(f"SELECT id, ts, kind, body FROM reports WHERE id > ? AND kind IN ({marks}) "
                              f"ORDER BY id LIMIT ?",
                              (self.state["cursors"]["reports"], *REPORT_KINDS, BATCH)).fetchall()
            if not rows:
                return
            for row in rows:
                self.state["cursors"]["reports"] = row["id"]
                try:
                    body = json.loads(row["body"] or "{}")
                except ValueError:
                    continue
                if body.get("text"):
                    self.remember(facts.report_text(body, row["ts"]), row["ts"], f"control:report:{row['id']}")
            self.save()
