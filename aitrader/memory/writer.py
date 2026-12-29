"""What happened, from the instance's own records into its memory.

Reads, read-only and from cursors kept in <state_dir>/writer.json:

    broker.db  account_fills   each fill; a position back to flat is a closed
                               trade, its outcome and the root's running record;
                               a result that comes after the fill is waited for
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

import copy
import json
import logging
import os
import sqlite3
from contextlib import contextmanager

from aitrader.memory import facts

log = logging.getLogger("aitrader.memory")

REPORT_KINDS = ("refused", "cannot_evaluate", "expired", "foreign_fill")
BATCH = 500
EPSILON = 1e-9


@contextmanager
def readonly(path):
    """`with readonly(path) as db:` a database opened read-only, and closed at
    the block's end. A sqlite3 connection's own `with` ends its transaction and
    leaves it open: the files stayed open until the collector ran, and the
    service reached its limit of 1024 (futures, 2026-12-23)."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    try:
        conn.row_factory = sqlite3.Row
        yield conn
    finally:
        conn.close()


class Writer:
    def __init__(self, memory, broker_db, control_db, state_path):
        self.memory = memory
        self.broker_db = broker_db
        self.control_db = control_db
        self.state_path = state_path
        self.state = {"cursors": {"fills": 0, "actions": 0, "reports": 0}, "positions": {}, "closed": {},
                      "records": {}, "down": {}, "rejected": {}, "waiting": None}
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
                if self.state["waiting"] is None:
                    self.recount(db, roots)
                if any("even" not in rec for rec in self.state["records"].values()):
                    self.count_even(db, roots)
                self.fills(db, roots)
                self.results(db)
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
                trade = self.position(f, root)
                if trade:
                    self.closed(db, trade)
                self.state["cursors"]["fills"] = f["seq"]
            self.save()

    def position(self, f, root):
        """Move the instrument's position by one fill; the trade that closed, or None."""
        key = str(f["instrument_id"] if f["instrument_id"] is not None else f["symbol"])
        qty = float(f["qty"]) * (1 if facts.bought(f["side"]) else -1)
        price = float(f["price"])
        pos = self.state["positions"].get(key)
        if not pos or abs(pos["qty"]) < EPSILON:
            self.state["positions"][key] = self.opened(key, f, root, qty, price)
            return None
        if (pos["qty"] > 0) == (qty > 0):
            pos["qty"] += qty
            pos["entry_qty"] += abs(qty)
            pos["entry_value"] += abs(qty) * price
            return None
        closing = min(abs(qty), abs(pos["qty"]))
        pos["exit_qty"] += closing
        pos["exit_value"] += closing * price
        pos["closes"].append(f["exec_id"])
        left = pos["qty"] + qty
        if abs(left) < EPSILON or (left > 0) != (pos["qty"] > 0):
            pos["closed_at"] = f["fill_time"]
            self.state["closed"][key] = pos["n"]
            rest = left if abs(left) > EPSILON else 0.0
            self.state["positions"][key] = self.opened(key, f, root, rest, price) if rest else {"qty": 0.0}
            return pos
        pos["qty"] = left
        return None

    def opened(self, key, f, root, qty, price):
        return {"key": key, "qty": qty, "side": 1 if qty > 0 else -1, "n": self.state["closed"].get(key, 0) + 1,
                "symbol": f["symbol"], "root": root, "opened_at": f["fill_time"],
                "entry_qty": abs(qty), "entry_value": abs(qty) * price, "exit_qty": 0.0, "exit_value": 0.0,
                "closes": []}

    # -- a trade's result ----------------------------------------------------

    def realized(self, db, trade):
        """The P&L of the fills that closed the trade, as the table has it now;
        None while one of them has none."""
        marks = ",".join("?" * len(trade["closes"]))
        found = [facts.realized(r["realized_pnl"]) for r in db.execute(
            f"SELECT realized_pnl FROM account_fills WHERE exec_id IN ({marks})", trade["closes"])]
        return None if len(found) < len(trade["closes"]) or None in found else sum(found)

    def tell(self, trade):
        """Write the trade's line; its text. The key is the trade's last fill, so
        the line with the result replaces the one written before it was known.
        The episode's id would not do: its numbers start again with a new
        broker.db, and the line of another trade would be replaced."""
        text = facts.trade_text(trade)
        self.remember(text, trade["closed_at"], f"broker:trade:{trade['key']}:{trade['n']}",
                      key=f"trade:{trade['closes'][-1]}")
        return text

    def closed(self, db, trade):
        realized = self.realized(db, trade)
        if realized is None:
            self.tell(trade)
            self.state["waiting"].append(trade)
        else:
            self.result(trade, realized)

    def results(self, db):
        """Give each trade that waits for its P&L its result, once it is there.
        IBKR's commission report follows the execution, and the recorder
        reads it up to 5 minutes later."""
        for trade in list(self.state["waiting"]):
            realized = self.realized(db, trade)
            if realized is not None:
                self.result(trade, realized)

    def result(self, trade, realized):
        # A sum of cents that comes to nothing can leave 1e-17 in binary, of either sign.
        if abs(realized) < EPSILON:
            realized = 0.0
        text = self.tell({**trade, "realized": realized})
        # Off the list before it is counted, so that a write failing below does
        # not count it again at the next pass.
        self.state["waiting"] = [t for t in self.state["waiting"] if t is not trade]
        if realized:
            self.memory.outcome(f"trade:{trade['key']}:{trade['n']}", "success" if realized > 0 else "failure",
                                evidence=text)
        root, at = trade["root"] or trade["symbol"], trade["closed_at"]
        rec = self.state["records"].setdefault(root, {"closed": 0, "gains": 0, "losses": 0, "even": 0, "net": 0.0,
                                                      "since": at})
        rec["closed"] += 1
        rec["gains" if realized > 0 else "losses" if realized < 0 else "even"] += 1
        rec["net"] += realized
        # Results can come out of order. The record carries the time of the
        # newest trade it counts: aimemory never shows a value older than the
        # one it holds.
        rec["since"] = min(rec["since"], at, key=facts.when)
        rec["at"] = max(rec.get("at", at), at, key=facts.when)
        self.remember(facts.record_text(root, rec), rec["at"], f"broker:record:{root}", key=f"record:{root}")

    def walk(self, db, roots):
        """The trades closed in the fills already read, walked again from flat."""
        self.state["positions"], self.state["closed"] = {}, {}
        return [trade for trade in
                [self.position(f, roots.get(f["instrument_id"]) or f["symbol"]) for f in db.execute(
                    "SELECT * FROM account_fills WHERE rowid <= ? ORDER BY rowid", (self.state["cursors"]["fills"],))]
                if trade]

    def count_even(self, db, roots):
        """Once, for records kept before a trade at $0 had a count of its own
        (2.34.18): move each one counted from the gains or losses to it."""
        # A copy walks: the gate reads the open positions from another thread meanwhile.
        again = copy.copy(self)
        again.state = dict(self.state)
        waiting = {trade["closes"][-1] for trade in self.state["waiting"]}
        records = {root: {**rec, "even": 0} for root, rec in self.state["records"].items()}
        for trade in again.walk(db, roots):
            rec, realized = records.get(trade["root"] or trade["symbol"]), self.realized(db, trade)
            if rec and realized is not None and abs(realized) < EPSILON and trade["closes"][-1] not in waiting:
                rec["gains" if realized > 0 else "losses"] -= 1
                rec["even"] += 1
        for root, rec in records.items():
            if rec["even"]:
                self.remember(facts.record_text(root, rec), rec["at"], f"broker:record:{root}", key=f"record:{root}")
        self.state["records"] = records
        self.save()

    def recount(self, db, roots):
        """Once, for a state kept before results were waited for (2.34.8): walk
        the fills already read again, and put each trade whose line has no
        result on the waiting list, its line under its key."""
        trades = self.walk(db, roots)
        lines = {m.text: m for m in self.memory.all() if m.source.startswith("broker:trade:")}
        waiting = []
        for trade in trades:
            rec = self.state["records"].get(trade["root"] or trade["symbol"])
            if rec:
                rec["at"] = trade["closed_at"]
            line = lines.get(facts.trade_text(trade))
            if line is None:
                continue
            self.tell(trade)
            if not line.key:
                self.memory.revoke(line.id)
            waiting.append(trade)
        self.state["waiting"] = waiting
        self.save()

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
