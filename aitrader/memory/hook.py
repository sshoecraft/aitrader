"""aitrader-memory-hook: what Claude Code runs in the trader's session.

Registered by docker/agent-run when broker.toml has a [memory] table:

    PostToolUse, on the reads that put an instrument in front of the trader
        -> POST /context; the block comes back as additionalContext
    UserPromptSubmit
        -> POST /utterance: a line the owner typed, kept verbatim (ccloop's
           own "begin" and "continue" are not the owner's and are not kept)

One HTTP call to aitrader-memory on loopback, a short timeout, and never an
error: whatever fails, the hook prints nothing and exits 0, so memory can
never stop or slow a trade.
"""

import json
import sys
import urllib.request

TIMEOUT_SEC = 3.0
# The tools whose PostToolUse brings a block (agent-run's matcher says the same).
MATCHER = ("mcp__broker__(bars|quote|contract_details|news|depth|get_market_schedule)"
           "|mcp__control__(watch|enter|manage)")


def post(url, path, body):
    req = urllib.request.Request(f"{url}{path}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
        return json.loads(resp.read())


def run():
    payload = json.loads(sys.stdin.read() or "{}")
    from aitrader.memory import config
    m = config.load()["memory"]
    if m is None:
        return
    url = config.base_url(m)
    event = payload.get("hook_event_name")
    if event == "PostToolUse":
        answer = post(url, "/context", {k: payload.get(k) for k in (
            "tool_name", "tool_input", "tool_response", "session_id", "transcript_path", "tool_use_id")})
        text = (answer or {}).get("context") or ""
        if text:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))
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
