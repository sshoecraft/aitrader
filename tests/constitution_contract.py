#!/usr/bin/env python3
"""The constitution must stay under its ceiling and name only tools that exist.

    python3 tests/constitution_contract.py

`prompts/constitution.md` deploys verbatim to the run dir's `CLAUDE.md`. Two
things about it have broken live trading before, and neither is caught by any
other test:

1. **The 40,000-CHARACTER ceiling.** Claude Code warns past it, and the prompt
   has spent months within a few dozen characters of the line. Note characters,
   not bytes: the file is full of `—`, `·` and `²`, so `wc -c` reads ~430 higher
   than the number that matters and would hide a real overrun.

2. **A tool named in the prompt that does not exist, or whose arguments have
   drifted.** The agent templates its calls off this file. A step that names a
   tool wrongly does not degrade gracefully — the call fails, and a weak model
   retries the same wrong form until it wedges. This has happened.

Parses the MCP servers' source rather than importing them: importing
`broker_server` constructs a broker and would reach for a gateway.
"""

import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CEILING = 40000

SERVERS = ("aitrader/mcp/broker_server.py",
           "aitrader/mcp/scheduler_server.py",
           "aitrader/mcp/journal_server.py")

# Backticked words in the prompt that are deliberately not tool names.
NOT_TOOLS = {
    "asset_type", "timeframe", "symbol", "kind", "body", "tags", "limit",
    "start", "op", "n", "fit_id", "own_record", "first-trade", "NO-LINE",
    "WRONG-IF:", "WORTH:", "reconcile", "positions_of_record", "card-",
    "CLAUDE.md", "settings.toml", "stop_loss", "take_profit", "invalidation",
    "objective", "setup", "local", "data_types", "unique_movers", "notice",
    "status", "price", "side", "qty", "connected", "true", "false",
}

# Tools the agent really does call that live in MCP servers this repo does not
# own, so they cannot be found by parsing aitrader's own sources. Registered at
# user scope in ~/.claude.json alongside the three aitrader servers.
EXTERNAL_TOOLS = {"memory_get", "memory_list", "memory_search", "memory_write"}

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def mcp_tool_names():
    """Every function carrying an @mcp.tool() decorator, across all servers."""
    names = set()
    for rel in SERVERS:
        try:
            src = read(rel)
        except FileNotFoundError:
            continue
        # The decorator may carry arguments and may sit above other decorators.
        # `async def` is NOT optional here: every blocking scheduler tool
        # (wait_seconds, wait_until, wait_until_market_open) is async, and a
        # pattern matching only plain `def` silently sees none of them — it then
        # reports the constitution as naming tools that do not exist, which is
        # exactly backwards.
        for match in re.finditer(r"@mcp\.tool\([^)]*\)\s*(?:@[^\n]+\s*)*\n"
                                 r"(?:async\s+)?def\s+(\w+)", src):
            names.add(match.group(1))
    return names


def main():
    text = read("prompts/constitution.md")
    tools = mcp_tool_names()

    print("\nthe ceiling:")
    chars = len(text)
    check(f"under {CEILING} characters", chars < CEILING, f"{chars}")
    check("measured in CHARACTERS, not bytes — the difference is real here",
          len(text.encode("utf-8")) > chars,
          f"{len(text.encode('utf-8'))} bytes vs {chars} chars")

    print("\nevery tool the prompt names exists:")
    check("the servers were parsed at all", len(tools) > 20, f"{len(tools)} tools")
    # `name(` — the prompt writes a call whenever it wants one made.
    called = set(re.findall(r"`(\w+)\(", text))
    known = tools | EXTERNAL_TOOLS
    unknown = sorted(c for c in called if c not in known and c not in NOT_TOOLS)
    check("no call names a tool that does not exist", not unknown, str(unknown))
    check("the blocking scheduler waits were seen (they are async)",
          {"wait_seconds", "wait_until"} <= tools,
          str(sorted({"wait_seconds", "wait_until"} - tools)))

    # The `name(` pattern above only catches tools the prompt writes as a CALL.
    # Several are named bare — "run `measure` with `op=pivots`" — and a typo
    # there is just as fatal and would sail past. Those are listed explicitly,
    # so a rename in the server breaks this test rather than the agent.
    # `recall` is deliberately NOT here. 4(f) used to mandate a `recall(symbol)`
    # call whose output the agent then pasted; that obligation measured 1 call
    # per 24 orders. Its content — past verdicts and the agent's own lessons —
    # now rides in on `own_record` with the bars, so the prompt no longer names
    # it. The tool still exists and is still callable for the full read.
    BARE_NAMED = {"measure", "fit_line", "get_bars", "get_orders",
                  "get_all_snapshots", "broker_status", "now",
                  "position_record_upsert", "modify_order"}
    missing = sorted(BARE_NAMED - known)
    check("every bare-named tool exists too", not missing, str(missing))
    for name in sorted(BARE_NAMED):
        check(f"{name} is named in the prompt and exists",
              f"`{name}`" in text and name in known)

    for name in sorted(called & known):
        check(f"{name} exists", True)

    print("\nthe shape slot is wired end to end:")
    # The whole point of 1.67.0: nothing in the loop had ever ASKED for a shape.
    check("the prompt asks for pivots", "op=pivots" in text)
    check("and for a fit", "fit_line" in text)
    check("`measure` and `fit_line` are real tools",
          {"measure", "fit_line"} <= tools, str(sorted({"measure", "fit_line"} - tools)))
    check("NO-LINE is offered as an equal answer, not a penalty",
          "NO-LINE costs nothing" in text)

    # The shape read first landed in the TAKEN cell, which fires only when the
    # agent ENTERS something. A flat book then did no shape work at all, and the
    # read arrived after the decision it was supposed to inform — the same
    # mistake as own_record's attach() running after dispatch. It belongs in
    # RANK, which runs every cycle whether or not anything is held or taken.
    check("the shape read runs every cycle, in RANK",
          "top THREE get a shape read" in text)
    check("and is NOT gated on taking a position",
          "shape is how you DECIDE" in text)
    check("the TAKEN cell no longer carries the fit requirement",
          "(3) EITHER `fit_line`" not in text)
    # The trap is stated in fit_line's DOCSTRING, not the prompt: the agent
    # reads it at the moment it makes the call, and a tool description costs
    # none of the 40,000 characters. It has to be stated SOMEWHERE, though —
    # a mandatory fit plus an unmentioned r²=1 shortcut is a trap.
    server = read("aitrader/mcp/broker_server.py")
    check("the 2-point r2=1 trap is stated on the tool that produces it",
          "TWO points always give r2 = 1.0" in server)
    check("and n_points is returned so the agent can see it",
          "n_points" in server)
    check("a fit must carry its receipt", "`fit_id`" in text)
    check("the line is NOT mandated as the invalidation",
          "invalidation` you pass with the order" not in text)

    print("\nthe history channel:")
    check("own_record is named", "`own_record`" in text)
    check("first-trade sentinel is named", "`first-trade`" in text)
    check("the dead transactions_read paste is gone",
          "PASTE the rows it returns" not in text)

    print("\nforcing functions stay legible:")
    # Three separate NOT DONE clauses on one cell dilute all three; the TAKEN
    # cell states its requirements once, as a numbered composite.
    check("the TAKEN cell has exactly ONE composite NOT DONE clause",
          text.count("or the row = step 4 NOT DONE") == 1,
          str(text.count("or the row = step 4 NOT DONE")))

    print("\nno malformed tool examples:")
    # A weak model templates off the LAST example it saw, so a negative example
    # gets copied verbatim. This has cost real orders.
    for bad in ("WRONG:", "WRONG CALL", "do NOT call it like", "incorrect:"):
        check(f"no {bad!r} example", bad not in text)

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
