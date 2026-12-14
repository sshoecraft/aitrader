"""aitrader-control: the control plane's long-lived process.

It holds the control thread (plane.py) and a small loopback HTTP API that
control-mcp, the trader's stdio shim, forwards to. It is its own process and
not a thread of the MCP server because the thread must outlive the trader's
Claude sessions: ccloop starts a fresh session every time a context window
fills, and a stdio MCP server dies with its session. Tasks would stop being
executed at every relay.

    POST /call/<tool>   {"args": {...}}  -> {"result": ...} | 422 {"error": "..."}
    GET  /reports       ?after=<id>&limit=&undelivered=1&wait=<seconds>
                        reports, oldest first; with wait, blocks for the first
    POST /delivered     {"up_to": <id>}: these reports have reached the trader
    GET  /health        the plane's state and the broker stream's

A tool that sets a task is checked here before the control thread sees it:
its arguments against the tool's signature, the task against tasks.build,
and its contract against the broker (one quote, which also says whether the
account has data for it). All of that blocks, so it runs on the HTTP
server's threads and never on the control thread.
"""

import logging
import sys
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from aitrader import __version__
from aitrader.broker import BrokerError
from aitrader.broker import client as broker
from aitrader.broker import config as broker_config
from aitrader.control import ControlError, config, tasks, tools
from aitrader.control.plane import ROLE, Plane
from aitrader.control.store import OPEN_STATES, Store

log = logging.getLogger("aitrader.control")

app = FastAPI(title="aitrader-control", version=__version__)
PLANE = None
STORE = None
BROKER_URL = None
REPORT_WAIT_MAX = 30.0


def resolve(spec, needs_quote):
    """(instrument id, the contract as the broker names it, a note) for a
    contract spec, through one quote: the broker resolves it exactly as it
    does for the trader's own quote call, and says at once whether the
    account has data for it."""
    try:
        [row] = broker.call("quote", {"contracts": [spec]}, role=ROLE, url=BROKER_URL)
    except BrokerError as exc:
        raise ControlError(f"the broker could not resolve {spec}: {exc}")
    contract = row.get("contract") or {}
    if contract.get("instrument_id") is None:
        raise ControlError(f"the broker named no instrument for {spec}: {row.get('errors')}")
    if needs_quote and row.get("errors"):
        raise ControlError(f"the broker has no quote for {contract.get('local_symbol') or contract.get('symbol')}"
                           f": {row['errors']}. A task that tests or prices off its quote could never act")
    return contract["instrument_id"], contract, row.get("note")


def prepare(kind, args):
    """A checked, resolved task body for a set-task tool."""
    now = time.time()
    body = tasks.build(kind, args, now)
    x = body["exits"] or {}
    needs_quote = bool(body["when"] or x.get("targets") or x.get("trail") is not None
                       or x.get("flatten_offset") is not None
                       or (body["close"] or {}).get("limit_offset") is not None)
    body["instrument_id"], body["contract_shown"], note = resolve(body["contract"], needs_quote)
    if note:
        body["note"] = note
    for alias, spec in body["others"].items():
        body["aliases"][alias], _, _ = resolve(spec, True)
    if kind == "manage":
        try:
            rows = broker.call("positions", {}, role=ROLE, url=BROKER_URL)
        except BrokerError as exc:
            raise ControlError(f"the position could not be read: {exc}")
        held = next((p for p in rows if (p.get("contract") or {}).get("instrument_id") == body["instrument_id"]),
                    None)
        body["position"] = float((held or {}).get("position") or 0)
        if not body["position"]:
            raise ControlError(f"the account holds no position in "
                               f"{body['contract_shown'].get('local_symbol') or body['contract_shown'].get('symbol')}"
                               f": there is nothing to manage")
        # The exits' sides are checked now that the position's side is known.
        side = 1 if body["position"] > 0 else -1
        body["exits"] = tasks.exits_of(args, now, side)
        if sum(t["quantity"] for t in body["exits"]["targets"]) > abs(body["position"]) + 1e-9:
            raise ControlError(f"the targets cover more than the position of {body['position']:g}")
    return body


@app.post("/call/{tool}")
async def call(tool: str, request: Request):
    try:
        args = (await request.json()).get("args") or {}
    except (ValueError, AttributeError):
        return JSONResponse({"error": "the body must be JSON: {\"args\": {...}}"}, 400)
    if tool not in tools.TOOLS:
        return JSONResponse({"error": f"unknown tool {tool!r}"}, 404)
    try:
        return {"result": await run_in_threadpool(run_tool, tool, args)}
    except (ControlError, TypeError) as exc:
        return JSONResponse({"error": f"{tool}: {exc}" if isinstance(exc, TypeError) else str(exc)}, 422)


def run_tool(tool, args):
    bound = tools.bind(tool, args)
    if tool in tools.SETS_TASK:
        return PLANE.ask("arm", prepare(tool, bound))
    if tool == "reports":
        return STORE.reports(bound["after"], bound["limit"])
    return PLANE.ask(tool, bound)


@app.get("/reports")
def reports(after: int = 0, limit: int = 50, undelivered: int = 0, wait: float = 0.0):
    deadline = time.time() + min(max(wait, 0.0), REPORT_WAIT_MAX)
    while True:
        rows = STORE.reports(after, limit, bool(undelivered))
        left = deadline - time.time()
        if rows or left <= 0:
            return {"reports": rows}
        with PLANE.news:
            # A second at most: a report written between the read above and
            # this wait is then found on the next pass.
            PLANE.news.wait(min(1.0, left))


@app.post("/delivered")
async def delivered(request: Request):
    try:
        up_to = int((await request.json()).get("up_to"))
    except (ValueError, TypeError, AttributeError):
        return JSONResponse({"error": "the body must be JSON: {\"up_to\": <report id>}"}, 400)
    STORE.delivered(up_to)
    return {"delivered": up_to}


@app.get("/health")
def health():
    return {"version": __version__, "healthy": PLANE.is_alive() and PLANE.stream is not None,
            "thread_alive": PLANE.is_alive(), "broker_stream": "up" if PLANE.stream is not None else "down",
            "broker_stream_error": PLANE.stream_why, "open_tasks": len(PLANE.tasks),
            "instruments": sorted(PLANE.subscribed), "calls_in_flight": len(PLANE.flight)}


def main():
    global PLANE, STORE, BROKER_URL
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("aitrader").setLevel(logging.INFO)
    import uvicorn

    cfg = config.load()
    if cfg["control"] is None:
        log.error("not starting: %s", broker_config.absent("control"))
        sys.exit(2)
    BROKER_URL = cfg["broker_url"]
    STORE = Store(config.db_path(cfg["control"]))
    PLANE = Plane(STORE, BROKER_URL)
    PLANE.start()
    host, port = config.listen_address(cfg["control"])
    log.info("aitrader-control %s: broker at %s, listening on %s:%d, %d open tasks", __version__, BROKER_URL,
             host, port, len(STORE.tasks(OPEN_STATES)))
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning")
    finally:
        PLANE.stop()


if __name__ == "__main__":
    main()
