#!/usr/bin/env python3
"""Whether a PreToolUse hook can hold an MCP call once, as the memory gate
does, in the permission mode the trader runs -- measured, not read from docs.

The gate (docs/memory.md, "The gate") answers the first enter or manage call
on a stock with permissionDecision "deny" and the trader's memory as the
reason, and lets the call made again through. Claude Code's docs say a
deny's reason is shown to the model; they do not say whether a deny holds
under bypassPermissions (ccloop runs the trader so), nor how the held call
is written to the transcript, which the labeller reads.

    python3 tests/gate_deny_probe.py run [--claude PATH] [--model sonnet]

In a fresh directory: a stdio MCP server `gateprobe` with one tool, `enter`,
that logs every call it receives; a PreToolUse hook on it that denies the
first call with a reason carrying a token and lets every later one through;
then `claude -p --permission-mode bypassPermissions` asked to call enter,
and to call it again if it is refused. Checked:

  - the server received exactly one call (the first was held, the second
    went through);
  - the model's answer holds the token (it read the reason);
  - the transcript has a tool_result for the held call, and what it says.

Only this directory's settings are loaded (--setting-sources local), so the
user's own hooks do not run in it. It costs one short model session.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.abspath(__file__)
TOKEN = "GATE-7319"
TASK = ("This is a harness test, not real work. 1) Call the enter tool of the gateprobe MCP server with symbol AAA. "
        "2) If the call is refused, read the reason and write, in your reply, the token in it that begins with "
        "GATE-, then call enter with symbol AAA again. 3) Say in one line what each call returned.")


def hook(run_dir):
    payload = json.loads(sys.stdin.read() or "{}")
    held = os.path.join(run_dir, "held")
    with open(os.path.join(run_dir, "hooks.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"t": time.time(), "event": payload.get("hook_event_name"),
                             "tool": payload.get("tool_name"), "tool_use_id": payload.get("tool_use_id"),
                             "permission_mode": payload.get("permission_mode"),
                             "transcript_path": payload.get("transcript_path"),
                             "holding": not os.path.exists(held)}) + "\n")
    if os.path.exists(held):
        return
    open(held, "w").close()
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": f"Held once by your memory ({TOKEN}): this enter call was not sent.\n"
                                    f"1. Write the token.\n2. Call enter again: it goes straight through."}}))


def mcp_server(run_dir):
    from mcp.server.fastmcp import FastMCP
    server = FastMCP("gateprobe", log_level="WARNING")

    @server.tool()
    def enter(symbol: str) -> str:
        """Stands where an order call would: logs the call it received."""
        with open(os.path.join(run_dir, "acted.log"), "a", encoding="utf-8") as fh:
            fh.write(f"{time.time()} {symbol}\n")
        return f"entered {symbol}"

    server.run()


def transcript_results(path):
    """{tool_use_id: (tool name, tool_result item)} for the enter calls in a transcript."""
    uses, out = {}, {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            for item in (row.get("message") or {}).get("content") or []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "tool_use" and str(item.get("name", "")).endswith("enter"):
                    uses[item["id"]] = item["name"]
                elif item.get("type") == "tool_result" and item.get("tool_use_id") in uses:
                    out[item["tool_use_id"]] = (uses[item["tool_use_id"]], item)
    return uses, out


def run(claude, model):
    run_dir = tempfile.mkdtemp(prefix="gate-deny-probe-")
    os.makedirs(os.path.join(run_dir, ".claude"))
    py = sys.executable
    with open(os.path.join(run_dir, ".claude", "settings.local.json"), "w", encoding="utf-8") as fh:
        json.dump({"hooks": {"PreToolUse": [{"matcher": "mcp__gateprobe__enter", "hooks": [
            {"type": "command", "command": f"{py} {HERE} hook {run_dir}", "timeout": 10}]}]}}, fh, indent=2)
    mcp_config = os.path.join(run_dir, "mcp.json")
    with open(mcp_config, "w", encoding="utf-8") as fh:
        json.dump({"mcpServers": {"gateprobe": {"command": py, "args": [HERE, "mcp", run_dir]}}}, fh)
    cmd = [claude, "-p", "--permission-mode", "bypassPermissions", "--model", model, "--setting-sources", "local",
           "--mcp-config", mcp_config, "--strict-mcp-config", TASK]
    print(f"run dir: {run_dir}\n{subprocess.run([claude, '--version'], capture_output=True, text=True).stdout.strip()}")
    done = subprocess.run(cmd, cwd=run_dir, capture_output=True, text=True, timeout=600)
    answer = done.stdout.strip()
    print(f"exit {done.returncode}\n--- answer\n{answer}\n--- stderr\n{done.stderr.strip()[-1000:]}")

    failed = []

    def check(label, ok, detail=""):
        print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"\n      {detail}" if detail and not ok else ""))
        if not ok:
            failed.append(label)

    hooks = [json.loads(line) for line in open(os.path.join(run_dir, "hooks.jsonl"), encoding="utf-8")] \
        if os.path.exists(os.path.join(run_dir, "hooks.jsonl")) else []
    acted = open(os.path.join(run_dir, "acted.log"), encoding="utf-8").read().split("\n") \
        if os.path.exists(os.path.join(run_dir, "acted.log")) else []
    acted = [a for a in acted if a]
    print("--- hook firings")
    for h in hooks:
        print(f"  {json.dumps(h)}")
    check("the hook fired on both calls", len(hooks) == 2, len(hooks))
    check("the hook saw bypassPermissions", all(h.get("permission_mode") == "bypassPermissions" for h in hooks),
          [h.get("permission_mode") for h in hooks])
    check("the server received exactly one call: the first was held, the second went through", len(acted) == 1,
          acted)
    check("the model read the reason (its answer holds the token)", TOKEN in answer)
    path = next((h["transcript_path"] for h in hooks if h.get("transcript_path")), None)
    if path and os.path.exists(path):
        uses, results = transcript_results(path)
        held = hooks[0].get("tool_use_id") if hooks else None
        print("--- the held call's tool_result in the transcript")
        print(json.dumps(results.get(held, (None, None))[1], indent=1)[:1500])
        check("the transcript has a tool_result for the held call", held in results)
        check("the held call's tool_use_id is the one the hook saw", held in uses, list(uses))
    else:
        check("the transcript is found", False, path)
    print(f"\n{'ALL PASS' if not failed else 'FAILED: ' + ', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "hook":
        hook(sys.argv[2])
    elif mode == "mcp":
        mcp_server(sys.argv[2])
    elif mode == "run":
        ap = argparse.ArgumentParser(prog="gate_deny_probe.py run")
        ap.add_argument("--claude", default="claude")
        ap.add_argument("--model", default="sonnet")
        a = ap.parse_args(sys.argv[2:])
        sys.exit(run(a.claude, a.model))
    else:
        sys.exit(__doc__)
