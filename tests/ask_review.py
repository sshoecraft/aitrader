#!/usr/bin/env python3
"""Send a constitution-review corpus to an external model, reading every source
document off disk so nothing is retyped into a tool-call string.

Per ccmemory `ask-api-fable-adaptive-thinking`: the ask_* MCP tools take the
prompt as one string parameter, which for a 60k-char corpus is both expensive
and a transcription-fidelity risk. This drives the vendor REST APIs directly.

    python3 tests/ask_review.py --smoke                  # verify request shape, ~free
    python3 tests/ask_review.py --provider openai  --out /path/reply.md
    python3 tests/ask_review.py --provider anthropic --extra FILE --out ...

Credentials come from ~/.claude.json's ask_gpt / ask_fable MCP server env.
"""

import argparse
import json
import os
import sys
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (label, path) — order is the order the model sees them.
CORPUS = [
    ("FOUNDING DESIGN BRIEF (BRIEF.md)", os.path.join(REPO, "BRIEF.md")),
    ("PROJECT CONSTITUTION — the §2 hard boundary (CLAUDE.md)",
     os.path.join(REPO, "CLAUDE.md")),
    ("THE DEPLOYED AGENT PROMPT — the artifact in question (prompts/constitution.md)",
     os.path.join(REPO, "prompts", "constitution.md")),
]


def load_keys():
    """Pull the ask_* server API keys out of the Claude Code config."""
    cfg = json.load(open(os.path.expanduser("~/.claude.json")))
    servers = cfg.get("mcpServers", {})
    out = {}
    for name, provider in (("ask_gpt", "openai"), ("ask_fable", "anthropic")):
        env = servers.get(name, {}).get("env", {})
        if env.get("ASK_API_KEY"):
            out[provider] = (env["ASK_API_KEY"], env.get("ASK_MODEL"))
    return out


def build_prompt(problem_path, extra):
    parts = []
    for label, path in CORPUS:
        with open(path) as f:
            parts.append(f"===== BEGIN {label} =====\n{f.read()}\n===== END {label} =====")
    for label, path in extra:
        with open(path) as f:
            parts.append(f"===== BEGIN {label} =====\n{f.read()}\n===== END {label} =====")
    with open(problem_path) as f:
        parts.append(f"===== BEGIN THE QUESTION =====\n{f.read()}\n===== END THE QUESTION =====")
    return "\n\n".join(parts)


def post(url, payload, headers, timeout=1800):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers={"content-type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def call_openai(key, model, prompt, max_tokens):
    """gpt-5.x reasoning models take max_completion_tokens, not max_tokens."""
    body = post("https://api.openai.com/v1/chat/completions", {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_completion_tokens": max_tokens,
    }, {"authorization": f"Bearer {key}"})
    choice = body["choices"][0]
    return choice["message"]["content"], {
        "finish_reason": choice.get("finish_reason"),
        "usage": body.get("usage"),
    }


def call_anthropic(key, model, prompt, max_tokens, effort="medium"):
    """Fable 5 uses ADAPTIVE thinking; thinking tokens are billed as output and
    drawn from the SAME max_tokens budget, so keep the ceiling high and cap
    spend with effort. An empty reply is an ERROR, not a success."""
    body = post("https://api.anthropic.com/v1/messages", {
        "model": model,
        "max_tokens": max_tokens,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": effort},
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt,
             "cache_control": {"type": "ephemeral"}}]}],
    }, {"x-api-key": key, "anthropic-version": "2023-06-01"})
    text = "".join(b.get("text", "") for b in body.get("content", [])
                   if b.get("type") == "text")
    return text, {"stop_reason": body.get("stop_reason"), "usage": body.get("usage")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["openai", "anthropic"], default="openai")
    ap.add_argument("--problem", default=None, help="path to the question document")
    ap.add_argument("--extra", action="append", default=[],
                    help="LABEL=PATH, appended to the corpus before the question")
    ap.add_argument("--out", default=None)
    ap.add_argument("--max-tokens", type=int, default=64000)
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--smoke", action="store_true",
                    help="send a 2-token prompt to verify the request shape")
    args = ap.parse_args()

    keys = load_keys()
    if args.provider not in keys:
        sys.exit(f"no API key found for {args.provider} in ~/.claude.json")
    key, model = keys[args.provider]

    if args.smoke:
        prompt, max_tokens = "hi", 2048
    else:
        if not args.problem:
            sys.exit("--problem is required unless --smoke")
        extra = []
        for spec in args.extra:
            label, _, path = spec.partition("=")
            extra.append((label, path))
        prompt, max_tokens = build_prompt(args.problem, extra), args.max_tokens
        print(f"corpus: {len(prompt):,} chars (~{len(prompt)//4:,} tokens) "
              f"→ {model}", file=sys.stderr)

    if args.provider == "openai":
        text, meta = call_openai(key, model, prompt, max_tokens)
    else:
        text, meta = call_anthropic(key, model, prompt, max_tokens, args.effort)

    print(json.dumps(meta, indent=2), file=sys.stderr)
    if not text.strip():
        sys.exit("EMPTY RESPONSE — treat as an error; check stop_reason/usage above")
    if meta.get("stop_reason") == "max_tokens" or meta.get("finish_reason") == "length":
        print("WARNING: reply was TRUNCATED by the token ceiling", file=sys.stderr)

    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
        print(f"wrote {len(text):,} chars to {args.out}", file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()
