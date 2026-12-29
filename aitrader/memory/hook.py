"""aitrader-memory-hook: what Claude Code runs in the trader's session.

Registered by docker/agent-run when broker.toml has a [memory] table:

    PreToolUse, on the control calls that make a decision (enter, manage)
        -> POST /gate; a call to hold comes back denied, its reason the
           trader's memory of that decision, and the call made again goes
           through (the gate, docs/memory.md)
    PostToolUse, on a quote or a bars read
        -> POST /context: what the read tells of the stock's situation is
           kept for the gate; nothing comes back (memory speaks only at the
           gate)
    UserPromptSubmit
        -> POST /utterance: a line the owner typed, kept verbatim (ccloop's
           own "begin" and "continue" are not the owner's and are not kept)

One HTTP call to aitrader-memory on loopback, a short timeout, and never an
error: whatever fails, the hook prints nothing and exits 0, so the call goes
through. Memory holds a decision only by answering that it should; down,
slow or broken, it never stops a trade.
"""

import json
import sys
import urllib.request

TIMEOUT_SEC = 3.0
#: The gate searches the trader's experiences with the embedder, as a read's
#: block does, and reads its transcript: a little longer, still well inside
#: the hook's own 10 s.
GATE_TIMEOUT_SEC = 6.0
# The reads whose PostToolUse is observed: they tell a stock's price and gap.
MATCHER = "mcp__broker__(bars|quote)"
# The tools whose PreToolUse goes through the gate.
GATE_MATCHER = "mcp__control__(enter|manage)"


def post(url, path, body, timeout=TIMEOUT_SEC):
    req = urllib.request.Request(f"{url}{path}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def run():
    payload = json.loads(sys.stdin.read() or "{}")
    from aitrader.memory import config
    m = config.load()["memory"]
    if m is None:
        return
    url = config.base_url(m)
    event = payload.get("hook_event_name")
    if event == "PreToolUse":
        answer = post(url, "/gate", {k: payload.get(k) for k in (
            "tool_name", "tool_input", "session_id", "transcript_path", "tool_use_id")}, timeout=GATE_TIMEOUT_SEC)
        if (answer or {}).get("hold") and answer.get("text"):
            # Measured on Claude Code 2.1.346 under bypassPermissions
            # (tests/gate_deny_probe.py): the call is not made, the model is
            # handed the reason, and its call made again goes through.
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": answer["text"]}}))
    elif event == "PostToolUse":
        # Observed only: nothing is printed, so nothing reaches the trader.
        post(url, "/context", {k: payload.get(k) for k in ("tool_name", "tool_input", "tool_response", "session_id")})
    elif event == "UserPromptSubmit":
        post(url, "/utterance", {"prompt": payload.get("prompt"), "session_id": payload.get("session_id")})


def main():
    try:
        run()
    except Exception:                 # noqa: BLE001 -- memory never stops the trader
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
