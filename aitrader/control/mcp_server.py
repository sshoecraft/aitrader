"""control-mcp: the trader's control-plane tools, as a stdio MCP server.

Claude Code starts one per session, so this process holds nothing: every
tool call is forwarded to aitrader-control, the long-lived process that holds
the tasks and the thread that executes them (service.py says why they are two
processes). The tools, their parameters and their descriptions are tools.py's.

wait_for_report is answered here, not forwarded whole: it is one tool call
that does not return until the control plane has something to say or the
time is up, so the session is suspended in place (the trader's sleep while
its tasks are in force). It asks aitrader-control for a report in short
long-polls and reports progress to the client between them, for the same two
reasons broker-mcp's waits do (aitrader/broker/mcp_server.py): Claude Code
aborts a tool call silent for 1800 s, and CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0
in the client's environment keeps a long call from being backgrounded.
"""

import asyncio
import functools
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from aitrader.broker import config as broker_config
from aitrader.control import ControlError, client, config, tasks, tools

mcp = FastMCP("control", log_level="WARNING")
URL = None
WAKE_FLOOR_SECONDS = 5.0
POLL_SECONDS = 20.0
PROGRESS_PING_SECONDS = 60.0
# How long aitrader-control may be unreachable (a restart) before the wait
# gives up and says so: a trader asleep on a control plane that is down would
# be waiting for reports that cannot come.
UNREACHABLE_SECONDS = 90.0
ET = ZoneInfo("America/New_York")


def forwarder(stub):
    @functools.wraps(stub)
    async def forward(**kwargs):
        try:
            result = await asyncio.to_thread(client.call, stub.__name__, kwargs, URL)
        except ControlError as exc:
            raise ToolError(str(exc))
        if stub is tools.reports and result:
            # Marked from here and not by the service when it answers: only
            # this process knows the reader is the trader. By id and not up to
            # the last one: a report older than `after` may not have been read.
            try:
                await asyncio.to_thread(client.delivered_ids, [row["report"] for row in result], URL)
            except ControlError:
                pass                # the next wait hands them over again, never lost
        return result
    return forward


for stub in tools.TOOLS.values():
    mcp.add_tool(forwarder(stub))


def utcnow():
    return datetime.now(timezone.utc)


def et_display(when):
    return when.astimezone(ET).strftime("%Y-%m-%d %H:%M:%S %Z")


@mcp.tool()
async def wait_for_report(ctx: Context, until: str = "", seconds: float | None = None) -> dict:
    """Block until the control plane reports something, or until the time
    limit, whichever is first. This is your sleep while tasks are in force:
    a task firing, an order placed, a fill, a refusal, an expiry or a
    condition that cannot be evaluated each wakes you. So does an alert from
    another service (what: "alert", task: null), if this instance runs one.

    until: a time, ISO-8601 (UTC when no offset is given) or "HH:MM ET" for
    today in New York. seconds: instead of until, a length of time. Give one.
    Returns woke_reason "report" with every report not yet handed to you
    (oldest first, each with age_seconds: how long ago it was written), or "condition_met" when the time came with none."""
    start = utcnow()
    if seconds is not None:
        target = start + timedelta(seconds=max(float(seconds), WAKE_FLOOR_SECONDS))
    elif until:
        try:
            target = datetime.fromtimestamp(tasks.parse_time(until, start.timestamp(), "until"), timezone.utc)
        except ControlError as exc:
            raise ToolError(str(exc))
    else:
        raise ToolError("give until or seconds: a wait needs a time limit")
    last_ping, down_since = start, None
    while True:
        now = utcnow()
        left = (target - now).total_seconds()
        try:
            rows = await asyncio.to_thread(client.reports, 0, 100, True, max(0.0, min(POLL_SECONDS, left)), URL)
            down_since = None
        except ControlError as exc:
            down_since = down_since or now
            if (now - down_since).total_seconds() >= UNREACHABLE_SECONDS:
                raise ToolError(f"{exc}. Tasks are not being executed or reported while it is down; only orders "
                                f"resting at the broker are working")
            rows = []
            await asyncio.sleep(min(2.0, max(0.0, left)))
        now = utcnow()
        if rows:
            try:
                await asyncio.to_thread(client.delivered, rows[-1]["report"], URL)
            except ControlError:
                pass                # handed over again next time, never lost
            for row in rows:
                row["age_seconds"] = round((now - datetime.fromisoformat(row["at"])).total_seconds())
            return {"woke_reason": "report", "reports": rows, "waited_seconds": (now - start).total_seconds(),
                    "now_utc": now.isoformat(), "now_et": et_display(now), "target": target.isoformat()}
        if now >= target:
            return {"woke_reason": "condition_met" if target > start else "already_past", "reports": [],
                    "waited_seconds": (now - start).total_seconds(), "now_utc": now.isoformat(),
                    "now_et": et_display(now), "target": target.isoformat()}
        if (now - last_ping).total_seconds() >= PROGRESS_PING_SECONDS:
            try:
                await ctx.report_progress(progress=(now - start).total_seconds(),
                                          total=(target - start).total_seconds())
            except Exception:
                pass                # a heartbeat must never end the wait it protects
            last_ping = now


def main():
    global URL, WAKE_FLOOR_SECONDS
    # stderr goes to Claude Code's MCP log.
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = config.load()
    if cfg["control"] is None:
        raise SystemExit(f"control-mcp: {broker_config.absent('control')}")
    URL = config.base_url(cfg["control"])
    WAKE_FLOOR_SECONDS = broker_config.load()["broker"]["wake_floor_seconds"]
    mcp.run()


if __name__ == "__main__":
    main()
