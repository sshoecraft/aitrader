#!/usr/bin/env python3
"""Ask the trader what it would do in a frozen situation, under a given rules file.

Runs `claude -p` inside the trader's own container, so the Claude Code version,
model, settings and system prompt are the ones the trader runs with. The rules
file under test is placed as CLAUDE.md in a scratch working dir inside the
container (not the trader's home), so a variant can be tried without touching
the live trader.

Nothing in a probe can trade:
  --tools ""            no built-in tools
  --strict-mcp-config   no MCP servers, so no broker tools
  --no-session-persistence   no transcript is written into the trader's
                             project dir, where the next ccloop relay would
                             read it as the previous session

The scenario is the user message. End it by asking for one machine-readable
line, e.g. "SIZES: MHG=<n> MGC=<n>"; every line starting with --tag is
collected from each run.

Headless `claude -p` bills API credits, not the subscription. Each run's cost
is printed, and the total.

    python3 tests/trader_prompt_probe.py --rules A.md --scenario s.txt --runs 5 --label A
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time

INNER = r'''
set -e
d="/tmp/trader-probe/$PROBE_RUN"
mkdir -p "$d"
cd "$d"
printf %s "$RULES_B64" | base64 -d > CLAUDE.md
exec claude -p --model "$PROBE_MODEL" --effort "$PROBE_EFFORT" \
    --system-prompt-file /home/aitrader/system-prompt.md \
    --tools "" --strict-mcp-config --no-session-persistence \
    --output-format json
'''


def run_once(args, rules_b64, scenario, name):
    cmd = ["docker", "--context", args.context, "exec", "-i",
           "-e", "RULES_B64=" + rules_b64, "-e", "PROBE_RUN=" + name,
           "-e", "PROBE_MODEL=" + args.model, "-e", "PROBE_EFFORT=" + args.effort,
           args.container, "bash", "-c", INNER]
    start = time.time()
    proc = subprocess.run(cmd, input=scenario, capture_output=True, text=True,
                          timeout=args.timeout)
    took = time.time() - start
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"error": "no JSON from claude (exit %d): %s" % (proc.returncode,
                                                                 (proc.stderr or proc.stdout)[-800:]),
                "seconds": took}
    return {"text": out.get("result") or "", "cost": out.get("total_cost_usd") or 0.0,
            "is_error": out.get("is_error"), "seconds": took}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rules", required=True, help="rules file to use as the trader's CLAUDE.md")
    ap.add_argument("--scenario", required=True, help="the user message: the frozen situation")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--label", default="probe")
    ap.add_argument("--tag", default="SIZES:", help="answer line prefix to collect")
    ap.add_argument("--out", help="dir to save each run's full answer")
    ap.add_argument("--context", default="colima-ib", help="docker context of the trader")
    ap.add_argument("--container", default="aitrader")
    ap.add_argument("--model", default="default")
    ap.add_argument("--effort", default="high")
    ap.add_argument("--timeout", type=int, default=900)
    args = ap.parse_args()

    with open(args.rules, encoding="utf-8") as fh:
        rules_b64 = base64.b64encode(fh.read().encode()).decode()
    with open(args.scenario, encoding="utf-8") as fh:
        scenario = fh.read()
    if args.out:
        os.makedirs(args.out, exist_ok=True)

    total = 0.0
    for i in range(1, args.runs + 1):
        name = "%s-%d" % (args.label, i)
        r = run_once(args, rules_b64, scenario, name)
        if "error" in r:
            print("%s  ERROR  %s" % (name, r["error"]), flush=True)
            continue
        total += r["cost"]
        lines = [ln.strip() for ln in r["text"].splitlines() if ln.strip().startswith(args.tag)]
        print("%s  $%.3f  %3.0fs  %s" % (name, r["cost"], r["seconds"],
                                          " | ".join(lines) or "(no %s line)" % args.tag), flush=True)
        if args.out:
            with open(os.path.join(args.out, name + ".md"), "w", encoding="utf-8") as fh:
                fh.write(r["text"])
    print("%s total cost $%.3f" % (args.label, total), flush=True)


if __name__ == "__main__":
    sys.exit(main())
