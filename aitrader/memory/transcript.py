"""A Claude Code session transcript (JSONL), read for what the trader saw,
said and called. Used to label replies (docs/memory.md, "How replies are
labelled") and to give `context` its `present`.

Records: `user` (a prompt, or tool results), `assistant` (text and tool_use
blocks), `attachment` (hook output, queued prompts), `system`.
"""

import json

WAIT_TOOLS = ("wait_until", "wait_seconds", "wait_until_market_open", "wait_until_session_close",
              "wait_for_report")


def read(path):
    rows = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        return []
    return rows


def content_text(content):
    if isinstance(content, str):
        return content
    parts = []
    for item in content or []:
        if not isinstance(item, dict):
            parts.append(str(item))
        elif item.get("type") == "text":
            parts.append(item.get("text", ""))
        elif item.get("type") == "tool_use":
            parts.append(json.dumps(item.get("input", {}), ensure_ascii=False))
        elif item.get("type") == "tool_result":
            parts.append(content_text(item.get("content")))
    return "\n".join(p for p in parts if p)


def record_text(row):
    kind = row.get("type")
    if kind in ("user", "assistant"):
        return content_text((row.get("message") or {}).get("content"))
    if kind == "attachment":
        a = row.get("attachment") or {}
        for key in ("content", "prompt", "text"):
            if isinstance(a.get(key), (str, list)):
                return content_text(a[key])
    return ""


def text(rows):
    return "\n".join(t for t in (record_text(r) for r in rows) if t)


def result_index(rows, tool_use_id):
    """Index of the user record carrying this tool call's result, or None."""
    for i, row in enumerate(rows):
        if row.get("type") != "user":
            continue
        content = (row.get("message") or {}).get("content")
        if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result"
                                             and c.get("tool_use_id") == tool_use_id for c in content):
            return i
    return None


def tool_name_short(name):
    return str(name or "").rsplit("__", 1)[-1]


def reply_span(rows, start, max_calls=10, thinking=False):
    """What the trader did after `start`: (its text, its tool calls' arguments,
    whether the span is complete). The span ends at the trader's next wait,
    or after `max_calls` tool calls. With `thinking`, its thinking is part of
    its text: at OCC's re-entry hold (2026-12-17 13:37) the trader named the
    past trade it was shown ("my tighter 3-6% stops have lost on NWGL") only
    in its thinking, and its visible text was a status line."""
    texts, args, calls = [], [], 0
    for row in rows[start + 1:]:
        if row.get("type") != "assistant":
            continue
        for item in (row.get("message") or {}).get("content") or []:
            if not isinstance(item, dict):
                continue
            if thinking and item.get("type") == "thinking" and item.get("thinking"):
                texts.append(item["thinking"])
            elif item.get("type") == "text" and item.get("text"):
                texts.append(item["text"])
            elif item.get("type") == "tool_use":
                calls += 1
                args.append(item.get("input") or {})
                if tool_name_short(item.get("name")) in WAIT_TOOLS or calls >= max_calls:
                    return "\n".join(texts), args, True
    return "\n".join(texts), args, False
