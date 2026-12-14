#!/usr/bin/env python3
"""The control plane end to end, on an IB Gateway's PAPER account.

    bash scripts/run-in-image tests/control_paper.py [--fill] [--symbol SPY]
        [--host H] [--port P] [--trader-id N] [--dashboard-id N]

It starts a broker daemon and an aitrader-control of its own from this tree,
in a temporary home, on spare client ids and spare ports: no running daemon,
database or other program's connection is touched. It drives the control
plane the way control-mcp does, through aitrader.control.client.

Without --fill nothing can fill: the one order it has placed is a limit 15%
under the market, cancelled again. With --fill it trades 2 shares of SYMBOL
on the paper account, at market, and closes them: it refuses to run that
part on anything but a paper Gateway port.

What it checks (each step prints what the control plane answered):
  - a task is refused, with the reason, when it cannot be read
  - a watch fires when its conditions hold, and expires when they never do
  - a condition whose fact is not known is shown as not evaluable
  - the premarket range is read from today's bars
  - an entry is sent when its conditions hold, tagged, and cancel_task
    cancels it at the broker
  - a wait for a report returns the moment one is written
  - control-mcp over stdio, spoken to by an MCP client as Claude Code does:
    its tools and schemas, a wait that ends at its limit, one that ends at a
    report, a refusal as the tool's error (--shim runs only this)
  - the dashboard API's view of the open tasks and reports
  --fill:
  - the entry fills and its stop is resting at the broker, sized to the fill;
    how long from the fill to the stop
  - a target is sold when the bid reaches it and the stop is resized
  - the control plane is killed and started again mid-position: it sends no
    second stop
  - manage moves the resting stop in place (same order)
  - flatten closes the rest and nothing of the task is left working
  --more (only these; one share at a time):
  - a trailing stop: placed at the offset from the bid, moved only upward,
    and the broker's resting stop taking the position out
  - a timed flatten priced the trader's offset through the market
  - a stop cancelled at the broker: placed again once, then reported missing
  - the broker daemon killed with a task armed: the task does not fire, the
    trader is told after 30 s, and the plane reconnects when it is back
  --stop-through [--cases long,plain,short,trail,unfilled] (only this; one
  share at a time; any session):
  - a stop-limit with outside_rth that the market is already through: the
    broker fills it, or 5 s later the control plane sends its limit order
  - a plain stop the same way: the broker fills it, or the trader is told
    and nothing is sent
  - a short's stop (a buy stop-limit) the same way
  - a trailing stop-limit, the market coming back through it
  - a stop-limit whose limit cannot fill: the limit sent from here rests,
    and the task's flatten time closes the position in its place
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError  # noqa: E402
from aitrader.broker import client as broker  # noqa: E402
from aitrader.control import ControlError, client  # noqa: E402

FAILED = 0
PAPER_PORTS = (4002, 4004, 7497)


def check(label, ok, detail=""):
    global FAILED
    if not ok:
        FAILED += 1
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   {detail}" if detail else ""), flush=True)


def wait_for(fn, timeout, every=0.2):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(every)
    return fn()


def refused(curl, tool, args):
    try:
        client.call(tool, args, url=curl)
    except ControlError as exc:
        return str(exc)
    return None


class Stack:
    """The two processes, in a temporary home."""

    def __init__(self, args):
        self.home = tempfile.mkdtemp(prefix="control-probe-")
        os.makedirs(os.path.join(self.home, ".config", "aitrader"))
        self.state = os.path.join(self.home, "state")
        with open(os.path.join(self.home, ".config", "aitrader", "broker.toml"), "w") as f:
            f.write(f'[broker]\nbackend = "ibkr"\nlisten = "127.0.0.1:{args.listen}"\n'
                    f'state_dir = "{self.state}/broker"\n\n'
                    f'[ibkr]\nhost = "{args.host}"\nport = {args.port}\nmarket_data_type = 3\n\n'
                    f'[ibkr.roles]\ntrader = {args.trader_id}\ndashboard = {args.dashboard_id}\n\n'
                    f'[control]\nlisten = "127.0.0.1:{args.listen - 1}"\nstate_dir = "{self.state}/control"\n')
        self.burl = f"http://127.0.0.1:{args.listen}"
        self.curl = f"http://127.0.0.1:{args.listen - 1}"
        self.logs = {}
        self.procs = {}

    def start(self, name, module):
        self.logs.setdefault(name, open(os.path.join(self.home, f"{name}.log"), "a"))
        self.procs[name] = subprocess.Popen([sys.executable, "-m", module], cwd=REPO, stdout=self.logs[name],
                                            stderr=self.logs[name],
                                            env={**os.environ, "HOME": self.home, "PYTHONPATH": REPO})

    def stop(self, name, hard=False):
        p = self.procs.pop(name, None)
        if p is None:
            return
        p.kill() if hard else p.terminate()
        try:
            p.wait(20)
        except subprocess.TimeoutExpired:
            p.kill()

    def control_up(self):
        def ok():
            try:
                return client.health(url=self.curl).get("healthy")
            except ControlError:
                return False
        return wait_for(ok, 40, every=0.5)

    def close(self, out=None):
        for name in list(self.procs):
            self.stop(name)
        for name, log in self.logs.items():
            log.close()
            with open(os.path.join(self.home, f"{name}.log")) as f:
                tail = "\n".join(line for line in f.read().splitlines()
                                 if "DeprecationWarning" not in line and "on_event" not in line
                                 and "lifespan" not in line.lower() and "fastapi.tiangolo" not in line
                                 and line.strip())[-2500:]
            if tail.strip():
                print(f"\n== {name} log\n{tail}", file=out or sys.stdout)
        shutil.rmtree(self.home, ignore_errors=True)


def reports_of(curl, task, after=0):
    return [r for r in client.reports(after=after, limit=500, url=curl) if r.get("task") == task]


def kinds(curl, task):
    return [r["what"] for r in reports_of(curl, task)]


def tagged(burl, task):
    """The working orders at the broker that carry a task's tag."""
    return [o for o in broker.call("open_orders", {"all_clients": False}, url=burl)
            if str(o.get("order_ref") or "").startswith(f"cp:{task}:")]


def no_fill_part(s, spec, q):
    curl, burl = s.curl, s.burl
    last = q.get("last") or q.get("bid")

    print("\nrefusals when a task is set:")
    for label, tool, args in (
            ("a condition that cannot be read", "watch",
             {"contract": spec, "when": ["price above 4"], "expires": "23:59 ET"}),
            ("a fact that does not exist", "watch", {"contract": spec, "when": ["rsi >= 70"], "expires": "23:59 ET"}),
            ("no expiry", "watch", {"contract": spec, "when": ["last >= 1"], "expires": ""}),
            ("an alias nobody named", "watch", {"contract": spec, "when": ["QQQ.last >= 1"], "expires": "23:59 ET"}),
            ("a limit order with no limit", "enter",
             {"contract": spec, "when": ["last >= 1"], "expires": "23:59 ET", "action": "BUY", "quantity": 1}),
            ("a stop on the wrong side of the entry", "enter",
             {"contract": spec, "when": ["last >= 1"], "expires": "23:59 ET", "action": "BUY", "quantity": 1,
              "limit_price": 100.0, "stop_loss": 101.0}),
            ("an argument the tool does not have", "watch",
             {"contract": spec, "when": ["last >= 1"], "expires": "23:59 ET", "size": 5})):
        why = refused(curl, tool, args)
        check(label, why is not None, why or "it was accepted")

    print("\nwatch:")
    fired = client.call("watch", {"contract": spec, "when": ["last >= 1", "spread <= 5"], "expires": "23:59 ET",
                                  "reason": "probe watch"}, url=curl)
    print(json.dumps(fired))
    got = wait_for(lambda: "fired" in kinds(curl, fired["task"]), 20)
    check("a watch whose conditions hold fires", bool(got), str(kinds(curl, fired["task"])))
    if got:
        print("   " + next(r["text"] for r in reports_of(curl, fired["task"]) if r["what"] == "fired"))
    soon =time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 12))
    never = client.call("watch", {"contract": spec, "when": [f"last >= {last * 10:g}"], "expires": soon}, url=curl)

    def valued():
        row = next((t for t in client.call("tasks", {}, url=curl) if t["task"] == never["task"]), None)
        return row if row and any("(now " in c for c in row.get("conditions") or []) else None
    shown = wait_for(valued, 8, every=0.5)
    check("an armed task shows each condition with its value now", bool(shown),
          json.dumps(shown or client.call("tasks", {}, url=curl)))
    got = wait_for(lambda: "expired" in kinds(curl, never["task"]), 20)
    check("a watch whose conditions never hold expires", bool(got), str(kinds(curl, never["task"])))

    print("\na fact that is not known:")
    young = client.call("watch", {"contract": spec, "when": ["volume_30m >= 1"], "expires": "23:59 ET"}, url=curl)
    time.sleep(3)
    shown = next(t for t in client.call("tasks", {}, url=curl) if t["task"] == young["task"])
    check("a window with too little history cannot be evaluated, and does not fire",
          shown["state"] == "armed" and "is not known" in " ".join(shown.get("conditions") or []),
          json.dumps(shown.get("conditions")))
    client.call("cancel_task", {"task_id": young["task"]}, url=curl)

    print("\nthe premarket range:")
    pm = client.call("watch", {"contract": spec, "when": ["premarket_high >= 1000000"], "expires": "23:59 ET"},
                     url=curl)
    def known():
        row = next((t for t in client.call("tasks", {}, url=curl) if t["task"] == pm["task"]), {})
        text = " ".join(row.get("conditions") or [])
        return text if ("(now " in text or "premarket range is not known: the" in text
                        or "has no session" in text or "nothing traded" in text) else None
    text = wait_for(known, 60, every=1.0) or str(next(
        (t for t in client.call("tasks", {}, url=curl) if t["task"] == pm["task"]), {}).get("conditions"))
    check("read from today's bars", "(now " in text, text)
    client.call("cancel_task", {"task_id": pm["task"]}, url=curl)

    print("\nan entry that cannot fill, and its cancel:")
    limit = round(last * 0.85, 2)
    mark = max([r["report"] for r in client.reports(limit=500, url=curl)] or [0])
    waiter = {}
    threading.Thread(target=lambda: waiter.update(rows=client.reports(after=mark, wait=25, url=curl),
                                                  at=time.time()), daemon=True).start()
    time.sleep(1.0)
    sent = time.time()
    entry = client.call("enter", {"contract": spec, "when": ["last >= 1"], "expires": "23:59 ET", "action": "BUY",
                                  "quantity": 1, "order_type": "LMT", "limit_price": limit, "stop_loss": limit * 0.9,
                                  "reason": "probe entry"}, url=curl)
    print(json.dumps(entry))
    placed = wait_for(lambda: "placed" in kinds(curl, entry["task"]), 30)
    check("the entry is sent when its conditions hold", bool(placed), str(kinds(curl, entry["task"])))
    wait_for(lambda: "rows" in waiter, 10)
    check("a wait for a report returns when one is written",
          bool(waiter.get("rows")) and waiter["at"] - sent < 10,
          f"{waiter.get('at', 0) - sent:.2f} s after the task was set, {len(waiter.get('rows') or [])} report(s)")
    orders = wait_for(lambda: tagged(burl, entry["task"]), 10)
    check("it is at the broker under the task's tag, as the trader's own",
          len(orders) == 1 and orders[0].get("order_ref") == f"cp:{entry['task']}:entry"
          and orders[0].get("mine") is True and orders[0].get("limit_price") == limit,
          json.dumps([{k: o.get(k) for k in ("order_ref", "mine", "action", "quantity", "order_type",
                                             "limit_price", "status")} for o in orders]))
    shown = next(t for t in client.call("tasks", {}, url=curl) if t["task"] == entry["task"])
    check("no stop is placed before anything fills", shown["state"] == "working" and "stop" not in shown["orders"],
          json.dumps(shown))
    answer = client.call("cancel_task", {"task_id": entry["task"], "reason": "probe over"}, url=curl)
    gone = wait_for(lambda: not tagged(burl, entry["task"]), 20)
    check("cancel_task cancels the unfilled entry at the broker", bool(gone), json.dumps(answer))


def api_part(s, spec):
    """The dashboard API's view of the control plane (GET /tasks), read from
    control.db by a process of its own, as aitrader-api is."""
    print("\nthe dashboard's view (GET /tasks):")
    held = client.call("watch", {"contract": spec, "when": ["last >= 100000000"], "expires": "23:59 ET",
                                 "reason": "probe dashboard"}, url=s.curl)["task"]
    out = subprocess.run([sys.executable, "-c", "import json; from aitrader import api; "
                          "print(json.dumps(api.control_tasks()))"], cwd=REPO, capture_output=True, text=True,
                         env={**os.environ, "HOME": s.home, "PYTHONPATH": REPO})
    try:
        seen = json.loads(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        seen = {"error": (out.stderr or out.stdout)[-400:]}
    check("it lists the open task in the trader's words, and the reports",
          seen.get("enabled") is True and not seen.get("error")
          and any(t["task"] == held and t["state"] == "armed" and "last >= 100000000" in t["text"]
                  for t in seen.get("tasks") or [])
          and any(r["task"] == held and r["what"] == "armed" for r in seen.get("reports") or []),
          json.dumps(seen)[:500])
    client.call("cancel_task", {"task_id": held}, url=s.curl)


def shim_part(s, spec):
    """control-mcp as a Claude session meets it: spoken to over stdio by an
    MCP client, with nothing between."""
    import asyncio

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    print("\ncontrol-mcp over stdio (as Claude Code runs it):")

    async def go():
        server = StdioServerParameters(command=sys.executable, args=["-m", "aitrader.control.mcp_server"],
                                       env={**os.environ, "HOME": s.home, "PYTHONPATH": REPO}, cwd=REPO)
        async with stdio_client(server) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = {t.name: t for t in (await session.list_tools()).tools}
                check("it offers the eight tools",
                      set(listed) == {"watch", "enter", "manage", "flatten", "cancel_task", "tasks", "reports",
                                      "wait_for_report"}, str(sorted(listed)))
                schema = listed["enter"].inputSchema
                check("enter's schema requires the contract, the conditions, the expiry and the order's side and "
                      "size, and nothing else",
                      set(schema.get("required") or []) == {"contract", "when", "expires", "action", "quantity"},
                      str(schema.get("required")))
                check("the tool descriptions reach the client", "exactly as written" in (listed["enter"].description
                                                                                         or ""))
                check("wait_for_report shows the model only its time limit",
                      set(listed["wait_for_report"].inputSchema.get("properties") or {}) == {"until", "seconds"},
                      str(listed["wait_for_report"].inputSchema.get("properties")))

                def data(result):
                    text = "".join(c.text for c in result.content if getattr(c, "text", None))
                    return None if result.isError else json.loads(text), text

                # Whatever earlier steps left undelivered is handed over first.
                await session.call_tool("wait_for_report", {"seconds": 5})
                started = time.time()
                quiet, _ = data(await session.call_tool("wait_for_report", {"seconds": 6}))
                check("with nothing to report, the wait returns at its limit",
                      quiet and quiet["woke_reason"] == "condition_met" and 5.5 <= time.time() - started < 9,
                      f"{time.time() - started:.1f} s, {quiet and quiet['woke_reason']}")
                armed, text = data(await session.call_tool("watch", {
                    "contract": spec, "when": ["last >= 1"], "expires": "23:59 ET", "reason": "probe shim"}))
                check("a task is set through it, and its answer carries the armed report",
                      bool(armed) and armed.get("state") == "armed"
                      and [r["what"] for r in armed.get("reports") or []] == ["armed"], text[:200])
                started = time.time()
                woke, text = data(await session.call_tool("wait_for_report", {"until": "23:59 ET"}))
                whats = [r["what"] for r in (woke or {}).get("reports") or []]
                check("the wait is not ended by the report of the call just made, and returns when the task "
                      "fires, long before its limit",
                      bool(woke) and woke["woke_reason"] == "report" and whats == ["fired"]
                      and time.time() - started < 15, f"{time.time() - started:.2f} s, {whats}")
                again, _ = data(await session.call_tool("wait_for_report", {"seconds": 5}))
                check("a report handed over is not handed over twice",
                      again and again["woke_reason"] == "condition_met" and not again["reports"], str(again))
                bad = await session.call_tool("watch", {"contract": spec, "when": ["price above 4"],
                                                        "expires": "23:59 ET"})
                check("a refusal reaches the model as the tool's error, with the reason",
                      bad.isError and "cannot read the condition" in data(bad)[1], data(bad)[1][:200])
                none = await session.call_tool("wait_for_report", {})
                check("a wait with no time limit is refused", none.isError, data(none)[1][:200])
    asyncio.run(go())


def fill_part(s, spec, q):
    curl, burl = s.curl, s.burl
    bid = q["bid"]
    stop = round(bid * 0.95, 2)
    target = round(bid - 0.5, 2)        # under the bid: reached the moment the position exists

    print("\nan entry that fills, with a stop, a target and the rest left to run:")
    entry = client.call("enter", {"contract": spec, "when": ["last >= 1"], "expires": "23:59 ET", "action": "BUY",
                                  "quantity": 2, "order_type": "MKT", "stop_loss": stop,
                                  "targets": [{"price": target, "quantity": 1}], "reason": "probe round trip"},
                        url=curl)
    task = entry["task"]
    print(json.dumps(entry))

    def state():
        return next((t for t in client.call("tasks", {"state": "all"}, url=curl) if t["task"] == task), {})
    settled = wait_for(lambda: (state().get("position") == 1.0
                                and (state().get("orders", {}).get("stop") or {}).get("quantity") == 1.0), 60)
    rows = reports_of(curl, task)
    for r in rows:
        print(f"   {r['at'][11:23]}  {r['what']:<10} {r['text']}")
    check("the entry filled", any(r["what"] == "filled" and "entry" in r["text"] for r in rows))
    fills = [r for r in rows if r["what"] == "filled" and " entry" in r["text"]]
    stops = [r for r in rows if r["what"] == "placed" and "stop resting" in r["text"]]
    check("a stop was placed at the broker after the fill", bool(stops))
    if fills and stops:
        from datetime import datetime
        gap = (datetime.fromisoformat(stops[0]["at"]) - datetime.fromisoformat(fills[0]["at"])).total_seconds()
        print(f"   first fill reported → stop acknowledged by the broker: {gap * 1000:.0f} ms")
    check("the target was sold when the bid had reached it", any(r["what"] == "filled" and "target1" in r["text"]
                                                                 for r in rows))
    check("the stop was resized to what is left", bool(settled), json.dumps(state()))
    at_broker = tagged(burl, task)
    check("one stop rests at the broker for the position, at the trader's price",
          len(at_broker) == 1 and at_broker[0].get("order_ref") == f"cp:{task}:stop"
          and at_broker[0].get("quantity") == 1.0 and at_broker[0].get("stop_price") == stop
          and at_broker[0].get("action") == "SELL",
          json.dumps([{k: o.get(k) for k in ("order_ref", "action", "quantity", "order_type", "stop_price",
                                             "status", "perm_id")} for o in at_broker]))
    perm = at_broker[0].get("perm_id") if at_broker else None

    print("\nthe control plane killed and started again mid-position:")
    s.stop("control", hard=True)
    time.sleep(2)
    s.start("control", "aitrader.control.service")
    check("it comes back", bool(s.control_up()))
    time.sleep(6)
    after = tagged(burl, task)
    check("it holds the same task and sent no second stop",
          state().get("state") == "holding" and len(after) == 1 and after[0].get("perm_id") == perm,
          json.dumps({"state": state().get("state"),
                      "orders": [{k: o.get(k) for k in ("order_ref", "quantity", "perm_id")} for o in after]}))

    print("\nmanage: new exits for the position, the stop moved in place:")
    higher = round(stop + 1.0, 2)
    managed = client.call("manage", {"contract": spec, "expires": "23:59 ET", "stop_loss": higher,
                                     "reason": "probe manage"}, url=curl)
    print(json.dumps(managed))
    moved = wait_for(lambda: [o for o in tagged(burl, task) if o.get("stop_price") == higher], 30)
    check("the earlier task is superseded", state().get("state") == "superseded", str(state().get("state")))
    check("the resting stop is the same order at the new price, never cancelled",
          bool(moved) and moved[0].get("perm_id") == perm and len(tagged(burl, task)) == 1
          and not tagged(burl, managed["task"]),
          json.dumps([{k: o.get(k) for k in ("order_ref", "quantity", "stop_price", "perm_id", "status")}
                      for o in tagged(burl, task) + tagged(burl, managed["task"])]))

    print("\nflatten:")
    flat = client.call("flatten", {"contract": spec, "reason": "probe flatten"}, url=curl)
    print(json.dumps(flat))
    done = wait_for(lambda: "done" in kinds(curl, flat["task"]) or "refused" in kinds(curl, flat["task"]), 60)
    for r in reports_of(curl, flat["task"]):
        print(f"   {r['at'][11:23]}  {r['what']:<10} {r['text']}")
    check("the position is closed", bool(done) and "done" in kinds(curl, flat["task"]))
    time.sleep(2)
    left = [o for o in broker.call("open_orders", {"all_clients": False}, url=burl)
            if str(o.get("order_ref") or "").startswith("cp:")]
    check("nothing of any task is left working at the broker", not left,
          json.dumps([{k: o.get(k) for k in ("order_ref", "quantity", "status")} for o in left]))
    held = [p for p in broker.call("positions", {}, url=burl)
            if (p.get("contract") or {}).get("instrument_id") == entry.get("instrument_id")]
    print("   open tasks: " + json.dumps(client.call("tasks", {}, url=curl)))


def show(curl, task, after=0):
    for r in reports_of(curl, task, after):
        print(f"   {r['at'][11:23]}  {r['what']:<14} {r['text']}", flush=True)


def more_part(s, spec, two_sided):
    """--more: a trail, a timed flatten priced off the market, a stop
    cancelled at the broker, and the broker daemon going away. Trades one
    share at a time on the paper account."""
    curl, burl = s.curl, s.burl

    def state(task):
        return next((t for t in client.call("tasks", {"state": "all"}, url=curl) if t["task"] == task), {})

    def entry_with(**exits):
        args = {"contract": spec, "when": ["last >= 1"], "expires": "23:59 ET", "action": "BUY", "quantity": 1,
                "order_type": "MKT", **exits}
        return client.call("enter", args, url=curl)["task"]

    print("\na trailing stop:")
    task = entry_with(trail=0.30, reason="probe trail")
    wait_for(lambda: state(task).get("state") in ("done", "holding")
             and (state(task).get("orders", {}).get("stop") or {}).get("perm_id"), 30)
    first = (state(task).get("orders", {}).get("stop") or {}).get("stop_price")
    check("with no stop_loss the first stop is the offset from the bid at the fill", first is not None, str(first))
    ended = wait_for(lambda: state(task).get("state") == "done", 240, every=1.0)
    rows = reports_of(curl, task)
    show(curl, task)
    stops = [first] + [r["order"]["stop_price"] for r in rows if r["what"] == "stop_moved"]
    check("the stop only ever moved up", all(b >= a for a, b in zip(stops, stops[1:])),
          f"{len(stops) - 1} moves: {stops[:1]} … {stops[-1:]}")
    if ended:
        check("stopped out by the broker's resting stop, and the task is done",
              any(r["what"] == "filled" and " stop:" in r["text"] for r in rows))
    else:
        print("   not stopped out within 4 minutes; closing it")
        check("the stop moved at least once in 4 minutes of tape", len(stops) > 1, str(stops))
        flat = client.call("flatten", {"contract": spec, "reason": "probe"}, url=curl)["task"]
        wait_for(lambda: "done" in kinds(curl, flat), 60)

    print("\na timed flatten, priced off the market:")
    q = wait_for(two_sided, 20, every=1.0)
    at = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 15))
    task = entry_with(stop_loss=round(q["bid"] * 0.95, 2), flatten_at=at, flatten_offset=0.05,
                      reason="probe timed flatten")
    done = wait_for(lambda: state(task).get("state") == "done", 60)
    rows = reports_of(curl, task)
    show(curl, task)
    close = next((r for r in rows if r["what"] == "placed" and "closing order" in r["text"]), None)
    check("at the time, one closing order was sent", close is not None)
    if close:
        order = close["order"]["close_order"]
        bid = close["quote"].get("bid")
        check("it is a limit the trader's offset under the bid of that moment",
              order.get("order_type") == "LMT" and bid is not None and abs(order["limit_price"] - (bid - 0.05)) < 0.03,
              f"limit {order.get('limit_price')}, bid as the report recorded it {bid}")
    check("the position is closed and the task done", bool(done), str(state(task).get("state")))
    check("its stop went with it", not tagged(burl, task), json.dumps(tagged(burl, task)))

    print("\na stop cancelled at the broker with the position open:")
    q = wait_for(two_sided, 20, every=1.0)
    task = entry_with(stop_loss=round(q["bid"] * 0.95, 2), reason="probe stop cancel")
    first = wait_for(lambda: [o for o in tagged(burl, task)
                              if o.get("order_ref", "").endswith(":stop") and o.get("perm_id")], 30)
    check("the stop is resting", bool(first))
    if first:
        broker.call("cancel_order", {"perm_id": first[0]["perm_id"]}, url=burl)
        again = wait_for(lambda: [o for o in tagged(burl, task)
                                  if o.get("perm_id") and o["perm_id"] != first[0]["perm_id"]], 30)
        check("it is placed again, once, and the trader is told",
              bool(again) and "stop_replaced" in kinds(curl, task), str(kinds(curl, task)))
        if again:
            broker.call("cancel_order", {"perm_id": again[0]["perm_id"]}, url=burl)
            told = wait_for(lambda: any(r["what"] == "refused" and "NO STOP" in r["text"]
                                        for r in reports_of(curl, task)), 30)
            time.sleep(3)
            check("cancelled a second time, it is not placed a third and the trader is told the position "
                  "has no stop", bool(told) and not tagged(burl, task), str(kinds(curl, task)))
    show(curl, task)
    flat = client.call("flatten", {"contract": spec, "reason": "probe"}, url=curl)["task"]
    check("flatten closes it", bool(wait_for(lambda: "done" in kinds(curl, flat), 60)), str(kinds(curl, flat)))

    print("\nthe broker daemon goes away with a task armed:")
    q = wait_for(two_sided, 20, every=1.0)
    task = client.call("watch", {"contract": spec, "when": [f"last <= {q['bid'] * 0.5:g}"], "expires": "23:59 ET",
                                 "reason": "probe outage"}, url=curl)["task"]
    wait_for(lambda: any("(now " in c for c in state(task).get("conditions") or []), 15)
    s.stop("broker")
    time.sleep(3)
    shown = state(task)
    check("the task's fact is not known, and it has not fired (an absent price is not a low price)",
          shown.get("state") == "armed" and "is not known" in " ".join(shown.get("conditions") or []),
          json.dumps(shown.get("conditions")))
    why = refused(curl, "watch", {"contract": spec, "when": ["last >= 1"], "expires": "23:59 ET"})
    check("a new task is refused while the broker cannot be asked", why is not None, str(why))
    told = wait_for(lambda: "cannot_evaluate" in kinds(curl, task), 50, every=1.0)
    check("after 30 s the trader is told it cannot be evaluated", bool(told), str(kinds(curl, task)))
    s.start("broker", "aitrader.broker.daemon")
    back = wait_for(lambda: any("(now " in c for c in state(task).get("conditions") or []), 90, every=1.0)
    check("the daemon back, the control plane reconnects, subscribes again and reads the fact",
          bool(back) and "readable" in kinds(curl, task), json.dumps(state(task).get("conditions")))
    show(curl, task)
    client.call("cancel_task", {"task_id": task}, url=curl)


STOP_CASES = ("long", "plain", "short", "trail", "unfilled")


def stop_part(s, spec, two_sided, cases=STOP_CASES):
    """--stop-through: a stop the market is already through, which the
    broker either fills itself or does not. One share at a time, opened with
    a limit that may work outside regular hours, so the part runs in the
    pre-market as well as the regular session; which of the two filled the
    stop is printed, since that is what the run is for.

    Each stop is placed 10 cents through the touch: a sell stop 10 cents
    ABOVE the bid, a buy stop 10 cents BELOW the ask. It is through the
    moment it exists, so a broker whose stops work fills it at once.

    The cases (--cases picks some):
      long      a sell stop-limit with outside_rth
      plain     a sell stop (no limit)
      short     a buy stop-limit with outside_rth, for a short share
      trail     a trailing sell stop-limit with outside_rth, 3 cents under
                the bid, left for the market to come back through it
      unfilled  a sell stop-limit with outside_rth whose limit is 50 cents
                over the bid, so neither the broker's triggered stop nor the
                limit sent from here can fill; the task's flatten_at, 30 s
                on, must close the position instead"""
    curl, burl = s.curl, s.burl

    def state(task):
        return next((t for t in client.call("tasks", {"state": "all"}, url=curl) if t["task"] == task), {})

    def held():
        return sum(float(p.get("position") or 0) for p in broker.call("positions", {}, url=burl)
                   if (p.get("contract") or {}).get("symbol") == spec["symbol"])

    def open_one(side):
        q = wait_for(two_sided, 20, every=1.0)
        before = held()
        task = client.call("enter", {"contract": spec, "when": ["last >= 1"], "expires": "23:59 ET",
                                     "action": "BUY" if side > 0 else "SELL", "quantity": 1, "order_type": "LMT",
                                     "limit_price": round(q["ask"] + 0.05 if side > 0 else q["bid"] - 0.05, 2),
                                     "outside_rth": True, "reason": "probe stop through"}, url=curl)["task"]
        filled = wait_for(lambda: state(task).get("position") == float(side), 60)
        if not filled:
            show(curl, task)
            client.call("cancel_task", {"task_id": task}, url=curl)
        else:
            wait_for(lambda: abs(held() - before - side) < 1e-9, 15, every=0.5)
        return bool(filled)

    def mine_working():
        """This probe's working orders on the symbol, tagged or not
        (close_position's closing orders carry no task tag)."""
        return [{k: o.get(k) for k in ("order_ref", "action", "order_type", "limit_price", "quantity", "status")}
                for o in broker.call("open_orders", {"all_clients": False}, url=burl)
                if (o.get("contract") or {}).get("symbol") == spec["symbol"]]

    def close_left(task):
        """Whatever the case left open is closed before the next."""
        if abs(held()) < 1e-9 and not tagged(burl, task) and not mine_working():
            return
        if abs(held()) < 1e-9:
            broker.call("cancel_my_orders", {}, url=burl)
            check("orders the case left with no position are cancelled",
                  bool(wait_for(lambda: not mine_working(), 20)), json.dumps(mine_working()))
            return
        flat = client.call("flatten", {"contract": spec, "limit_offset": 0.10, "outside_rth": True,
                                       "reason": "probe"}, url=curl)["task"]
        check("flatten closes what the case left", bool(wait_for(lambda: "done" in kinds(curl, flat), 60)),
              str(kinds(curl, flat)))
        show(curl, flat)

    def run(label, side, exits, until=None, limit=45):
        """Open one share on `side`, set a manage holding `exits(quote)` and
        wait until the task is done, or the trader has been told something,
        or `until(rows)`."""
        print(f"\n{label}:", flush=True)
        before = held()
        if not open_one(side):
            check("one share was opened to hold the stop for", False, "the entry did not fill in 60 s")
            return None, []
        q = wait_for(two_sided, 20, every=1.0)
        task = client.call("manage", {"contract": spec, "expires": "23:59 ET", "reason": "probe stop through",
                                      **exits(q)}, url=curl)["task"]
        print("   " + state(task).get("text", ""), flush=True)
        wait_for(lambda: state(task).get("state") == "done"
                 or any(r["what"] in ("stop_unfilled", "refused") for r in reports_of(curl, task))
                 or (until is not None and until(reports_of(curl, task))), limit, every=0.5)
        time.sleep(2)
        rows = reports_of(curl, task)
        show(curl, task)
        check("the stop was resting at the broker", any(r["what"] == "placed" and "stop resting" in r["text"]
                                                        for r in rows))
        print(f"   {spec['symbol']} on the account: {before:g} before, {held():g} now")
        return task, rows

    def outcome(task, rows, side):
        """Who closed a stop-limit with outside_rth: the broker, or the plane."""
        by_broker = any(r["what"] == "filled" and " stop:" in r["text"] for r in rows)
        from_here = next((r for r in rows if r["what"] == "fired" and "from here" in r["text"]), None)
        print("   OUTCOME: " + ("the broker filled its own stop; nothing was sent from here" if by_broker
                                else "the broker did not fill its stop; its limit order was sent from here"
                                if from_here else "neither the broker nor the control plane closed it"), flush=True)
        check("the position was closed by its stop, by the broker or from here", bool(by_broker or from_here)
              and state(task).get("state") == "done", str(state(task).get("state")))
        if from_here and not by_broker:
            marked = next((r for r in rows if r["what"] == "placed" and "stop resting" in r["text"]), None)
            if marked:
                from datetime import datetime
                gap = (datetime.fromisoformat(from_here["at"]) - datetime.fromisoformat(marked["at"])).total_seconds()
                print(f"   stop resting at the broker → sent from here: {gap:.1f} s")
            close = next((r for r in rows if r["what"] == "placed" and "closing order" in r["text"]), None)
            order = ((close or {}).get("order") or {}).get("close_order") or {}
            check(f"what was sent is the stop's own limit order: a {'sell' if side > 0 else 'buy'} limit at the "
                  f"trader's stop_limit_price",
                  order.get("order_type") == "LMT" and order.get("limit_price") is not None
                  and order.get("action") == ("SELL" if side > 0 else "BUY"),
                  json.dumps({k: order.get(k) for k in ("action", "order_type", "limit_price", "quantity",
                                                        "status")}))
        # A finished task no longer lists its orders: the broker is asked.
        check("nothing of the task is left at the broker", not tagged(burl, task), json.dumps(tagged(burl, task)))

    def case_long():
        task, rows = run("a stop-limit with outside_rth, already through", 1,
                         lambda q: {"stop_loss": round(q["bid"] + 0.10, 2),
                                    "stop_limit_price": round(q["bid"] - 0.10, 2), "outside_rth": True})
        if task is not None:
            outcome(task, rows, 1)
            close_left(task)

    def case_plain():
        task, rows = run("a plain stop, already through", 1, lambda q: {"stop_loss": round(q["bid"] + 0.10, 2)})
        if task is not None:
            by_broker = any(r["what"] == "filled" and " stop:" in r["text"] for r in rows)
            told = next((r for r in rows if r["what"] == "stop_unfilled"), None)
            print("   OUTCOME: " + ("the broker filled its own stop" if by_broker
                                    else "the broker did not fill its stop; the trader was told and nothing was "
                                         "sent" if told else "the broker did not fill it and nothing was reported"),
                  flush=True)
            check("the broker filled it, or the trader was told it had not", bool(by_broker or told))
            if told and not by_broker:
                check("nothing was sent from here: the position is open and the task still holds it",
                      state(task).get("state") == "holding" and state(task).get("position") == 1.0
                      and not any(r["what"] == "fired" for r in rows), json.dumps(state(task)))
            close_left(task)

    def case_short():
        task, rows = run("a short's stop: a buy stop-limit with outside_rth, already through", -1,
                         lambda q: {"stop_loss": round(q["ask"] - 0.10, 2),
                                    "stop_limit_price": round(q["ask"] + 0.10, 2), "outside_rth": True})
        if task is not None:
            outcome(task, rows, -1)
            stop = next((r for r in rows if r["what"] == "placed" and "stop resting" in r["text"]), None)
            check("the resting stop was a BUY", stop is not None and (stop.get("order") or {}).get("action") == "BUY",
                  json.dumps((stop or {}).get("order")))
            close_left(task)

    def case_trail():
        def moved_and_closed(rows):
            return any(r["what"] == "done" for r in rows)
        task, rows = run("a trailing stop-limit with outside_rth, 3 cents under the bid, traded through", 1,
                         lambda q: {"stop_loss": round(q["bid"] - 1.00, 2),
                                    "stop_limit_price": round(q["bid"] - 1.10, 2), "trail": 0.03,
                                    "outside_rth": True},
                         until=moved_and_closed, limit=300)
        if task is not None:
            placed = next((r for r in rows if r["what"] == "placed" and "stop resting" in r["text"]), None)
            moves = [r for r in rows if r["what"] == "stop_moved"]
            print(f"   the stop moved {len(moves)} time(s) after it was placed", flush=True)
            if state(task).get("state") == "done":
                outcome(task, rows, 1)
            else:
                check("the market came back through the trailing stop within 5 minutes", False,
                      f"state {state(task).get('state')}, stop {state(task).get('stop')}")
            # Until the quote of a contract just subscribed is in, the trail
            # cannot move, so the first stop may rest at the far stop_loss
            # (the "placed" report's quote is read when the broker answers,
            # after the price was chosen). The first move must take it to
            # the trail.
            moved = next((r for r in rows if r["what"] == "stop_moved"), None)
            at = (moved or {}).get("order") or {}
            bid = ((moved or {}).get("quote") or {}).get("bid")
            check("the first move took the stop to the trail (about 3 cents under the bid), off the far stop_loss",
                  at.get("stop_price") is not None and bid is not None and bid - at["stop_price"] < 0.10,
                  f"first stop {(placed or {}).get('order', {}).get('stop_price')}; first move to "
                  f"{at.get('stop_price')} with the bid at {bid}")
            close_left(task)

    def case_unfilled():
        task, rows = run("a stop-limit whose limit cannot fill, with a flatten time 40 s on", 1,
                         lambda q: {"stop_loss": round(q["bid"] + 1.00, 2),
                                    "stop_limit_price": round(q["bid"] + 0.50, 2), "outside_rth": True,
                                    "flatten_at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00",
                                                                time.gmtime(time.time() + 40)),
                                    "flatten_offset": 0.10},
                         until=lambda rows: any(r["what"] == "done" for r in rows), limit=90)
        if task is not None:
            fired = [r["text"] for r in rows if r["what"] == "fired"]
            sent = any("from here" in t for t in fired)
            late = any("with the stop's limit order not filled" in t for t in fired)
            by_broker = any(r["what"] == "filled" and " stop:" in r["text"] for r in rows)
            check("the broker's stop did not fill (its limit is over the bid)", not by_broker)
            check("the stop's limit order was sent from here and rested unfilled", sent, str(fired))
            check("at the flatten time the close was sent in its place", late, str(fired))
            check("the position is closed and the task done", state(task).get("state") == "done"
                  and abs(held()) < 1e-9, f"state {state(task).get('state')}, held {held():g}")
            check("nothing of the task is left at the broker, the untagged closing orders included",
                  not tagged(burl, task) and not mine_working(),
                  json.dumps(tagged(burl, task) + mine_working()))
            close_left(task)

    by_name = {"long": case_long, "plain": case_plain, "short": case_short, "trail": case_trail,
               "unfilled": case_unfilled}
    for name in cases:              # a case named twice runs twice
        by_name[name]()

    time.sleep(2)
    left = [o for o in broker.call("open_orders", {"all_clients": False}, url=burl)
            if str(o.get("order_ref") or "").startswith("cp:")]
    check("nothing of any task is left working at the broker", not left,
          json.dumps([{k: o.get(k) for k in ("order_ref", "quantity", "status")} for o in left]))


def stop_timing_part(s, spec, two_sided, trials, watch):
    """--stop-timing N: how long the BROKER takes to fill a stop-limit with
    outside_rth that the market is already through. No control-plane task
    holds the share, so nothing but the broker can act. One share a trial:
    bought with a limit, a sell stop-limit placed 10 cents above the bid
    (limit 10 cents under it), watched for `watch` seconds, then whatever is
    left is cancelled and sold."""
    burl = s.burl
    symbol = spec["symbol"]

    def fills_of(perm):
        return [f for f in broker.call("executions", {"symbol": symbol, "mine_only": True}, url=burl)
                if str(f.get("perm_id")) == str(perm)]

    # A watch that can never fire keeps the contract's quote line open at the
    # daemon, so each quote below is answered from memory in milliseconds.
    line = client.call("watch", {"contract": spec, "when": ["last <= 0.0001"], "expires": "23:59 ET",
                                 "reason": "probe stop timing"}, url=s.curl)["task"]
    time.sleep(3)
    took = []
    for n in range(1, trials + 1):
        q = wait_for(two_sided, 20, every=1.0)
        if not q:
            print(f"   trial {n}: no two-sided quote for {symbol}; skipped", flush=True)
            continue
        buy = broker.call("place_order", {"contract": spec, "action": "BUY", "quantity": 1, "order_type": "LMT",
                                          "limit_price": round(q["ask"] + 0.05, 2), "outside_rth": True,
                                          "order_ref": "probe-timing-buy", "reason": "probe stop timing"}, url=burl)
        if not wait_for(lambda: fills_of(buy.get("perm_id")), 60, every=0.5):
            print(f"   trial {n}: the buy did not fill in 60 s; cancelled", flush=True)
            broker.call("cancel_order", {"perm_id": buy.get("perm_id")}, url=burl)
            continue
        q = wait_for(two_sided, 20, every=1.0)
        stop_at, limit = round(q["bid"] + 0.10, 2), round(q["bid"] - 0.10, 2)
        began = time.time()
        stop = broker.call("place_order", {"contract": spec, "action": "SELL", "quantity": 1,
                                           "order_type": "STP LMT", "stop_price": stop_at, "limit_price": limit,
                                           "outside_rth": True, "order_ref": "probe-timing-stop",
                                           "reason": "probe stop timing"}, url=burl)
        acked = time.time() - began
        perm = stop.get("perm_id")
        # The tape while the stop rests: every change of the last price and
        # of the session's volume, with its time since the stop was sent. A
        # stop triggers on a trade, so what matters is whether one printed.
        prints, volume0, volume1, seen, filled = [], q.get("volume"), q.get("volume"), q.get("last"), None
        while time.time() - began < watch and not filled:
            [row] = broker.call("quote", {"contracts": [spec]}, url=burl)
            if row.get("last") is not None and row.get("last") != seen:
                seen = row["last"]
                prints.append(f"+{time.time() - began:.1f}s {seen}")
            if row.get("volume") is not None:
                volume0 = row["volume"] if volume0 is None else volume0
                volume1 = row["volume"]
            filled = fills_of(perm)
            time.sleep(0.2)
        seconds = time.time() - began
        now = (wait_for(two_sided, 5, every=1.0) or {})
        traded = None if volume0 is None or volume1 is None else volume1 - volume0
        tape = (f"last price changed {len(prints)} time(s)" + (f" ({'; '.join(prints[:4])})" if prints else "")
                + f", volume moved {traded}")
        if filled:
            took.append(seconds)
            print(f"   trial {n}: {symbol} bid {q['bid']} last {q.get('last')}; STP LMT {stop_at}/{limit} "
                  f"acknowledged in {acked:.2f} s ({stop.get('status')}); FILLED by the broker at "
                  f"{filled[0].get('price')} within {seconds:.1f} s of being sent; {tape}", flush=True)
            continue
        took.append(None)
        row = next((o for o in broker.call("open_orders", {"all_clients": False}, url=burl)
                    if str(o.get("perm_id")) == str(perm)), {})
        print(f"   trial {n}: {symbol} bid {q['bid']} last {q.get('last')}; STP LMT {stop_at}/{limit} "
              f"acknowledged in {acked:.2f} s ({stop.get('status')}); NOT FILLED in {watch:g} s: now "
              f"{row.get('status')}, bid {now.get('bid')} last {now.get('last')}; {tape}", flush=True)
        closed = broker.call("close_position", {"contract": spec, "quantity": 1, "order_type": "LMT",
                                                "limit_price": round((now.get("bid") or q["bid"]) - 0.10, 2),
                                                "outside_rth": True, "reason": "probe stop timing"}, url=burl)
        wait_for(lambda: fills_of((closed.get("close_order") or {}).get("perm_id")), 30, every=0.5)
    client.call("cancel_task", {"task_id": line}, url=s.curl)
    done = [t for t in took if t is not None]
    print(f"\n   {symbol}: the broker filled {len(done)} of {len(took)} within {watch:g} s"
          + (f"; times {', '.join(f'{t:.1f}' for t in done)} s" if done else ""), flush=True)
    left = [o for o in broker.call("open_orders", {"all_clients": False}, url=burl)
            if str(o.get("order_ref") or "").startswith("probe-timing")]
    check("no order of the timing trials is left working", not left,
          json.dumps([{k: o.get(k) for k in ("order_ref", "quantity", "status")} for o in left]))


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--host", default="192.168.1.166")
    p.add_argument("--port", type=int, default=4004)
    p.add_argument("--trader-id", type=int, default=94)
    p.add_argument("--dashboard-id", type=int, default=95)
    p.add_argument("--listen", type=int, default=2598, help="the daemon's port; the control plane takes the one below")
    p.add_argument("--symbol", default="SPY")
    p.add_argument("--fill", action="store_true", help="trade 2 shares on the paper account and close them")
    p.add_argument("--only-fill", action="store_true", help="skip the part that cannot fill")
    p.add_argument("--shim", action="store_true", help="only: control-mcp over stdio")
    p.add_argument("--left", action="store_true",
                   help="only, read-only: SYMBOL's position on the account and any cp:-tagged working order")
    p.add_argument("--more", action="store_true",
                   help="only: a trail, a timed flatten, a stop cancelled at the broker, the daemon going away")
    p.add_argument("--stop-through", action="store_true",
                   help="only: a stop the market is already through, in any session; says whether the broker "
                        "filled it or the control plane had to")
    p.add_argument("--stop-timing", type=int, default=0, metavar="N",
                   help="only: N trials of how long the broker itself takes to fill a stop-limit with "
                        "outside_rth that the market is already through")
    p.add_argument("--cases", default=",".join(STOP_CASES),
                   help=f"--stop-through: which cases, comma-separated, of {','.join(STOP_CASES)}")
    p.add_argument("--watch", type=float, default=30.0, help="--stop-timing: seconds to watch each stop")
    args = p.parse_args()
    if (args.fill or args.only_fill or args.more or args.stop_through or args.stop_timing) \
            and args.port not in PAPER_PORTS:
        print(f"--fill trades: port {args.port} is not a paper Gateway port {PAPER_PORTS}; not running")
        sys.exit(2)

    s = Stack(args)
    s.start("broker", "aitrader.broker.daemon")
    try:
        def healthy():
            try:
                return broker.health(url=s.burl).get("healthy")
            except BrokerError:
                return False
        check("the broker daemon started", bool(wait_for(healthy, 60, every=0.5)))
        s.start("control", "aitrader.control.service")
        check("aitrader-control started and has the daemon's stream", bool(s.control_up()),
              json.dumps(client.health(url=s.curl)) if s.control_up() else "")
        spec = {"symbol": args.symbol.upper()}

        def two_sided():
            # quote() returns as soon as a last price is in; the bid and ask
            # of a line just opened can be a moment behind it.
            [row] = broker.call("quote", {"contracts": [spec]}, url=s.burl)
            return row if row.get("bid") and row.get("ask") else None
        q = wait_for(two_sided, 20, every=1.0) or broker.call("quote", {"contracts": [spec]}, url=s.burl)[0]
        check(f"{args.symbol.upper()} has a live quote", q.get("data") == "live" and q.get("bid") and q.get("ask"),
              json.dumps({k: q.get(k) for k in ("data", "bid", "ask", "last", "errors")}))
        if not (q.get("bid") and q.get("ask")):
            return
        if args.left:
            # Read-only: what the trading parts of this probe could have left
            # behind on the account, had one been interrupted.
            held = [p for p in broker.call("positions", {}, url=s.burl)
                    if (p.get("contract") or {}).get("symbol") == args.symbol.upper()]
            ours = [o for o in broker.call("open_orders", {"all_clients": True}, url=s.burl)
                    if str(o.get("order_ref") or "").startswith("cp:")]
            print(f"\n{args.symbol.upper()} position on the account: "
                  + json.dumps([{"position": p.get("position"), "avg_cost": p.get("avg_cost")} for p in held]))
            print("working orders tagged cp: (any client): "
                  + json.dumps([{k: o.get(k) for k in ("order_ref", "client_id", "action", "quantity",
                                                       "order_type", "stop_price", "status")} for o in ours]))
            check("no control-plane order is left working", not ours)
            return
        if args.more:
            more_part(s, spec, two_sided)
            return
        if args.stop_through:
            cases = [c.strip() for c in args.cases.split(",") if c.strip()]
            unknown = sorted(set(cases) - set(STOP_CASES))
            if unknown:
                check(f"--cases names only known cases {STOP_CASES}", False, str(unknown))
                return
            print(f"\nstops already through ({time.strftime('%H:%M:%S', time.gmtime())} UTC): "
                  f"{', '.join(cases)}", flush=True)
            stop_part(s, spec, two_sided, cases)
            return
        if args.stop_timing:
            print(f"\nhow long the broker takes to fill a stop-limit with outside_rth, already through "
                  f"({time.strftime('%H:%M:%S', time.gmtime())} UTC):", flush=True)
            stop_timing_part(s, spec, two_sided, args.stop_timing, args.watch)
            return
        if args.shim:
            shim_part(s, spec)
            api_part(s, spec)
            return
        if not args.only_fill:
            no_fill_part(s, spec, q)
            shim_part(s, spec)
            api_part(s, spec)
        if args.fill or args.only_fill:
            fill_part(s, spec, wait_for(two_sided, 20, every=1.0) or q)
    finally:
        s.close()
        print(f"\n{'ALL PASS' if not FAILED else f'{FAILED} FAILED'}")


if __name__ == "__main__":
    main()
    sys.exit(1 if FAILED else 0)
