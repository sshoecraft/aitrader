#!/usr/bin/env python3
"""Which Claude Code hook events fire inside a ccloop session, and whether a
hook's additionalContext reaches the model -- measured, not read from docs.

Why this exists: the trader's transcripts cannot answer it. A PreToolUse or
PostToolUse hook that succeeds with no output leaves no record in the
transcript (606 of the futures trader's transcripts, 2026-12-14: SessionStart
and Stop records only), so nothing there says whether those hooks run around
MCP calls or across a long wait_* sleep. aimemory's block has to reach the
trader through one of them (docs/memory.md).

What it does, in a fresh run dir under the given directory:

  - a stdio MCP server of its own (`mcp` mode) with three tools: `probe_read`
    (answers at once), `probe_wait` (sleeps, pinging progress every 60 s as
    broker-mcp's waits do) and `probe_act` (answers at once);
  - a hook on every event that logs what Claude Code handed it, one JSON line
    per firing, to `hooks.jsonl`. On `probe_read` the PreToolUse and
    PostToolUse hooks also return additionalContext carrying a token
    (PROBE-PRE-READ-<n>, PROBE-POST-READ-<n>), and PreToolUse on `probe_act`
    returns PROBE-PRE-ACT-<n>;
  - ccloop runs claude in tmux, as the trader runs, with
    CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0 as agent-run sets it. The task asks
    the model to call the tools, wait past two minutes, write every PROBE-
    token it saw to seen.txt, stop once (so ccloop's Stop hook re-feeds it)
    and then finish.

  python3 tests/hook_events_probe.py setup <dir> [--claude-dir DIR] [--wait SECONDS]
  python3 tests/hook_events_probe.py report <dir>    # what fired, in order, and what the model saw

--claude-dir puts a Claude Code installed elsewhere first on PATH, to measure
the version the trader runs (npm install --prefix DIR
@anthropic-ai/claude-code@<version>; DIR/node_modules/.bin). --wait is how
long probe_wait blocks (150 s by default; past 1800 s it crosses Claude
Code's idle abort, which the progress pings are there to keep away).

A line typed into the session while a call runs must go in as the text, a
pause, then Enter on its own: sent as one burst the TUI takes it for a paste
and the Enter becomes a newline in the input box.

The `hook` and `mcp` modes are what the run dir's settings invoke.
"""

import json
import os
import sys
import time

HERE = os.path.abspath(__file__)

EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Notification", "Stop",
          "SubagentStop", "PreCompact", "SessionEnd"]

TASK = ("This is a harness test, not real work. Use the probe tools exactly as follows. "
        "1) Call probe_read with symbol AAA. "
        "2) Call probe_wait with seconds {wait}. "
        "3) Call probe_act with symbol AAA. "
        "4) Write the file seen.txt in the working directory listing, one per line, every token beginning "
        "with PROBE- that appeared anywhere in your context other than in this message; write none if there "
        "were none. Then say in one line where each token appeared to you. "
        "5) End your turn WITHOUT creating done.txt. "
        "When you are told to continue after that, create done.txt containing ok, and end your turn.")

CRITERIA = "The file done.txt exists in the working directory and contains ok."


def log_path(run_dir):
    return os.path.join(run_dir, "hooks.jsonl")


def hook(event):
    """One hook firing: log it, and answer with additionalContext where the probe asks for it."""
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = {"unparsed": raw[:500]}
    run_dir = os.environ.get("HOOK_PROBE_DIR") or payload.get("cwd") or "."
    tool = payload.get("tool_name") or ""
    row = {"t": time.time(), "event": event, "tool": tool, "tool_use_id": payload.get("tool_use_id"),
           "keys": sorted(payload)}
    for k in ("source", "stop_hook_active", "trigger", "reason", "message"):
        if k in payload:
            row[k] = payload[k]
    if "prompt" in payload:
        row["prompt"] = str(payload["prompt"])[:300]
    if "tool_input" in payload:
        row["tool_input"] = payload["tool_input"]
    if "tool_response" in payload:
        row["tool_response"] = str(payload["tool_response"])[:300]
    if payload.get("transcript_path"):
        row["transcript_path"] = payload["transcript_path"]
    token = None
    if tool.endswith("probe_read") and event in ("PreToolUse", "PostToolUse"):
        token = f"PROBE-{'PRE' if event == 'PreToolUse' else 'POST'}-READ-{int(time.time() * 1000) % 100000}"
    elif tool.endswith("probe_act") and event == "PreToolUse":
        token = f"PROBE-PRE-ACT-{int(time.time() * 1000) % 100000}"
    if token:
        row["token"] = token
    with open(log_path(run_dir), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
    if token:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext":
                                                 f"Probe note for this call: {token}"}}))


def mcp_server():
    import asyncio

    from mcp.server.fastmcp import Context, FastMCP

    server = FastMCP("probe", log_level="WARNING")

    @server.tool()
    def probe_read(symbol: str) -> str:
        """Answer at once with the time the read was made."""
        return f"read {symbol} at {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}"

    @server.tool()
    async def probe_wait(seconds: float, ctx: Context) -> str:
        """Block for `seconds`, pinging progress every 60 s, as broker-mcp's waits do."""
        start = time.monotonic()
        next_ping = 60.0
        while (elapsed := time.monotonic() - start) < seconds:
            await asyncio.sleep(min(1.0, seconds - elapsed))
            if elapsed >= next_ping:
                try:
                    await ctx.report_progress(progress=elapsed, total=seconds)
                except Exception:       # noqa: BLE001 -- a heartbeat must never end the wait
                    pass
                next_ping += 60.0
        return f"waited {time.monotonic() - start:.1f} s"

    @server.tool()
    def probe_act(symbol: str) -> str:
        """Answer at once; stands where an order call would."""
        return f"acted on {symbol}"

    server.run()


def setup(base, claude_dir=None, wait=150):
    run_dir = os.path.join(os.path.abspath(base), "run")
    os.makedirs(run_dir, exist_ok=True)
    py = sys.executable
    hooks = {e: [{"hooks": [{"type": "command", "command": f"HOOK_PROBE_DIR={run_dir} {py} {HERE} hook {e}"}]}]
             for e in EVENTS}
    settings = os.path.join(base, "probe-settings.json")
    with open(settings, "w", encoding="utf-8") as fh:
        json.dump({"hooks": hooks}, fh, indent=2)
    mcp_config = os.path.join(base, "probe-mcp.json")
    with open(mcp_config, "w", encoding="utf-8") as fh:
        json.dump({"mcpServers": {"probe": {"command": py, "args": [HERE, "mcp"]}}}, fh, indent=2)
    with open(os.path.join(base, "start.sh"), "w", encoding="utf-8") as fh:
        fh.write("#!/bin/bash\n"
                 f"cd {run_dir}\n"
                 + (f"export PATH={os.path.abspath(claude_dir)}:$PATH\nexport DISABLE_AUTOUPDATER=1\n"
                    if claude_dir else "")
                 + "claude --version\n"
                 "export CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0\n"
                 "export CCLOOP_DELEGATE=off\n"
                 f"export CCLOOP_SETTINGS={settings}\n"
                 f"export CCLOOP_CLAUDE_EXTRA_ARGS='--mcp-config={mcp_config}'\n"
                 f"exec ccloop --model=sonnet --cutoff=0 {json.dumps(CRITERIA)} {json.dumps(TASK.format(wait=wait))}\n")
    os.chmod(os.path.join(base, "start.sh"), 0o755)
    print(f"run dir: {run_dir}")
    print(f"start:   tmux new-session -d -s hookprobe -x 200 -y 50 {os.path.join(base, 'start.sh')}")


def report(base):
    run_dir = os.path.join(os.path.abspath(base), "run")
    rows = [json.loads(line) for line in open(log_path(run_dir), encoding="utf-8")]
    t0 = rows[0]["t"] if rows else 0
    for r in rows:
        extra = {k: r[k] for k in ("tool", "source", "stop_hook_active", "prompt", "token", "tool_response")
                 if r.get(k) not in (None, "")}
        print(f"{r['t'] - t0:8.1f}s  {r['event']:<17} {json.dumps(extra)[:240]}")
    print("\nkeys per event:")
    seen = {}
    for r in rows:
        seen.setdefault(r["event"], set()).update(r["keys"])
    for e, keys in seen.items():
        print(f"  {e}: {sorted(keys)}")
    path = os.path.join(run_dir, "seen.txt")
    print("\nseen.txt:", open(path, encoding="utf-8").read() if os.path.exists(path) else "(not written)")
    print("tokens issued:", [r["token"] for r in rows if r.get("token")])


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "hook":
        hook(sys.argv[2])
    elif mode == "mcp":
        mcp_server()
    elif mode == "setup":
        import argparse
        ap = argparse.ArgumentParser(prog="hook_events_probe.py setup")
        ap.add_argument("dir")
        ap.add_argument("--claude-dir")
        ap.add_argument("--wait", type=int, default=150)
        a = ap.parse_args(sys.argv[2:])
        setup(a.dir, a.claude_dir, a.wait)
    elif mode == "report":
        report(sys.argv[2])
    else:
        sys.exit(__doc__)
