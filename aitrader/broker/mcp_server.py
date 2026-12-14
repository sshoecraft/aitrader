"""broker-mcp: the trader's broker tools, as a stdio MCP server.

Claude Code starts one per session, and ccloop starts a fresh session every
time a context window fills, so this process holds nothing: every broker
tool call is forwarded to the broker daemon (aitrader-broker), which owns the
connections and outlives every session. The tools, their parameters and
their descriptions are tools.py's; a refusal from the daemon becomes the
tool's error text.

The clock and the waits are answered here, not forwarded: a wait is one tool
call that does not return until its time arrives, so the session is
suspended in place for the duration (that is the trader's sleep), and it can
outlast any call to the daemon. A wait for a market open or close asks the
daemon for the contract's hours (market_status), then sleeps here.

The sleep is chunked (CHUNK_SECONDS) so a multi-day wait ends promptly when
the process is stopped. Two client limits apply to a long tool call:

  - Claude Code aborts a tool call that sends no response and no progress for
    1800 s. Every wait therefore reports progress each PROGRESS_PING_SECONDS.
  - Claude Code 2.1.212+ moves an MCP call running over 2 minutes into a
    background task in interactive sessions, which ends the suspension. That
    is a client setting: CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0 in the client's
    environment turns it off.
"""

import asyncio
import functools
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from aitrader import __version__
from aitrader.broker import BrokerError, client, config, tools

mcp = FastMCP("broker", log_level="WARNING")
URL = None
WAKE_FLOOR_SECONDS = 5.0
CHUNK_SECONDS = 1.0
# Well under Claude Code's 1800 s silent-call abort.
PROGRESS_PING_SECONDS = 60.0
ET = ZoneInfo("America/New_York")


def forwarder(stub):
    @functools.wraps(stub)
    async def forward(**kwargs):
        try:
            return await client.acall(stub.__name__, kwargs, role="trader", url=URL)
        except BrokerError as exc:
            raise ToolError(str(exc))
    return forward


for stub in tools.TOOLS.values():
    mcp.add_tool(forwarder(stub))


# ── the clock and the waits ──────────────────────────────────────────

def utcnow():
    return datetime.now(timezone.utc)


def et_display(when):
    return when.astimezone(ET).strftime("%Y-%m-%d %H:%M:%S %Z")


def parse_iso(text):
    """ISO-8601 to a tz-aware datetime; a naive time is taken as UTC."""
    when = datetime.fromisoformat(text)
    return when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when


async def sleep_until(target, label, ctx=None):
    """Sleep until `target` (UTC), reporting progress to the client every
    PROGRESS_PING_SECONDS. A client that sent no progress token makes
    report_progress raise; that is ignored, because a heartbeat must never end
    the wait it exists to protect."""
    start = utcnow()
    if target <= start:
        return {"waited_seconds": 0.0, "woke_reason": "already_past", "label": label,
                "now_utc": start.isoformat(), "now_et": et_display(start), "target": target.isoformat()}
    total = (target - start).total_seconds()
    last_ping = start
    while True:
        now = utcnow()
        remaining = (target - now).total_seconds()
        if remaining <= 0:
            return {"waited_seconds": (now - start).total_seconds(), "woke_reason": "condition_met",
                    "label": label, "now_utc": now.isoformat(), "now_et": et_display(now),
                    "target": target.isoformat()}
        await asyncio.sleep(min(CHUNK_SECONDS, remaining))
        if ctx is not None:
            now = utcnow()
            if (now - last_ping).total_seconds() >= PROGRESS_PING_SECONDS:
                try:
                    await ctx.report_progress(progress=(now - start).total_seconds(), total=total)
                except Exception:
                    pass
                last_ping = now


async def hours_of(contract):
    """market_status for one contract, or for stocks (SPY's hours) when none
    is named."""
    args = {"contracts": [contract]} if contract else {"asset_classes": ["stock"]}
    try:
        answer = (await client.acall("market_status", args, role="trader", url=URL))[0]
    except BrokerError as exc:
        raise ToolError(str(exc))
    if answer.get("error"):
        raise ToolError(answer["error"])
    return answer


@mcp.tool()
def now() -> dict:
    """Current time. `utc` is canonical; `local` is the host's wall clock; `et`
    is the NYSE session clock."""
    n = utcnow()
    return {"utc": n.isoformat(), "local": n.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
            "et": et_display(n), "server_version": __version__}


@mcp.tool()
async def wait_seconds(seconds: float, ctx: Context) -> dict:
    """Block for `seconds`, then return. Raised to the configured floor
    (broker.toml wake_floor_seconds, default 5) when shorter."""
    secs = max(float(seconds), WAKE_FLOOR_SECONDS)
    return await sleep_until(utcnow() + timedelta(seconds=secs), label=f"wait_seconds({secs})", ctx=ctx)


@mcp.tool()
async def wait_until(iso_utc: str, ctx: Context) -> dict:
    """Block until the given ISO-8601 time (UTC when no offset is given), then
    return. A time already past returns immediately."""
    target = parse_iso(iso_utc).astimezone(timezone.utc)
    return await sleep_until(target, label=f"wait_until({iso_utc})", ctx=ctx)


@mcp.tool()
async def wait_until_market_open(ctx: Context, contract: dict | None = None, regular: bool = True) -> dict:
    """Block until a market's next open, from IBKR's hours (see
    market_status), then return. Returns immediately when it is open now.

    contract: a contract spec or {"instrument_id": N}; none = US stocks
    (SPY's hours). regular: true waits for the regular session's open (NYSE
    9:30 ET for a stock), false for the next session of any kind (a stock's
    pre-market, a future's evening reopen)."""
    status = await hours_of(contract)
    open_now, next_open = (("regular_open_now", "next_regular_open_utc") if regular
                           else ("open_now", "next_open_utc"))
    n = utcnow()
    if status[open_now]:
        return {"waited_seconds": 0.0, "woke_reason": "already_open",
                "now_utc": n.isoformat(), "now_et": et_display(n)}
    if not status[next_open]:
        raise ToolError(f"no open within the hours IBKR lists (to {status.get('hours_cover_until_utc')})")
    return await sleep_until(parse_iso(status[next_open]), label="wait_until_market_open", ctx=ctx)


@mcp.tool()
async def wait_until_session_close(ctx: Context, contract: dict | None = None, regular: bool = True) -> dict:
    """Block until a market's session closes, from IBKR's hours, then return:
    the close of the session open now, or of the session still to open
    today (in the contract's time zone). Returns immediately when no session
    is left today.

    contract: a contract spec or {"instrument_id": N}; none = US stocks
    (SPY's hours, so the NYSE regular close). regular: true for the regular
    session's close, false for the end of every session (a stock's
    after-hours)."""
    status = await hours_of(contract)
    if regular:
        open_now, close, next_open, next_close = ("regular_open_now", "regular_close_utc",
                                                  "next_regular_open_utc", "next_regular_close_utc")
    else:
        open_now, close, next_open, next_close = ("open_now", "session_close_utc",
                                                  "next_open_utc", "next_close_utc")
    n = utcnow()
    if status[open_now]:
        target = parse_iso(status[close])
    else:
        zone = ZoneInfo(status["time_zone"])
        upcoming = parse_iso(status[next_open]) if status[next_open] else None
        if upcoming is None or upcoming.astimezone(zone).date() != n.astimezone(zone).date():
            return {"waited_seconds": 0.0, "woke_reason": "no_session_today",
                    "now_utc": n.isoformat(), "now_et": et_display(n)}
        target = parse_iso(status[next_close])
    return await sleep_until(target, label="wait_until_session_close", ctx=ctx)


def main():
    global URL, WAKE_FLOOR_SECONDS
    # stderr goes to Claude Code's MCP log.
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = config.load()
    URL = config.base_url(cfg)
    WAKE_FLOOR_SECONDS = cfg["broker"]["wake_floor_seconds"]
    mcp.run()


if __name__ == "__main__":
    main()
