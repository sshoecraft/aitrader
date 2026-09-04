"""The weekly audit — an agentic review of what the system actually did.

Ported from `/src/trader/trader/audit.py`, with the same shape and a different
subject. The harness is the good part and comes across whole: a pluggable Claude
Code binary, the prompt fed on stdin, the system prompt passed by path, and a
`--from-file` path that re-renders and re-emails an existing result with no
model call at all.

WHAT DID NOT COME ACROSS, and why. The trader's audit prompt asks the model to
score five components. Three of them are trading opinion: **Return** graded
against hardcoded bands ("2.0: >=30% annualized"), **Risk-Adjusted** ranking by
edge ("a 35% WR with 2.5 PF is better than 60% WR with 1.1 PF"), and a component
named **Strategy Quality**. It also hardcodes a doctrine ("We are a
momentum/trend-following system... Diversification for its own sake dilutes
edge") and defines the auditor's job as emitting named threshold changes ("raise
stock min_score to 7 because X"). Its renderer even compiles a quality threshold
into code — `score > 7` paints green.

None of that crosses. This is the same cut `aitrader-report` already made when
it dropped its 0-10 daily score: reporting a fact about what happened is infra;
grading whether it was good is not code's call. What survives is the
reconciliation and process-integrity work, which is pure counting, plus what
aitrader has and the trader never did — cycle-ledger obligation pass rates, and
a settled record of claims against outcomes.

THREE FIXES applied while porting:

1. `--allowedTools` is passed. The flag exists in the trader's runner and its
   audit simply never uses it, so the auditor inherits a permissions bypass
   against a broker MCP carrying `place_market_order`, `close_position` and
   `global_cancel`. An auditor that can accidentally trade is restrained only by
   the prompt asking nicely.
2. The return code is CHECKED. The original captures it and never looks, so a
   run that timed out after writing a partial file earlier reads as success.
   Here the code must be 0 AND the output file must be newer than the run start.
3. The model still writes its own JSON to disk rather than returning it. That
   was deliberate in the original and is kept: `clyde` pins
   CLAUDE_CODE_MAX_OUTPUT_TOKENS=8000, so a whole audit cannot come back in one
   response.

The agent never reads any of this. Output goes to `state_dir/audit/` and to
email — never the run dir, never .ccmemory, never the journal.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

from aitrader.config import settings
from aitrader.timeutil import to_et, utcnow, utcnow_iso

__version__ = "0.1.0"

# Read-only reach. Everything the auditor needs to investigate, and nothing that
# can place, modify or cancel an order. Named explicitly rather than as a
# disallow list: a new order tool added later must not silently become reachable.
ALLOWED_TOOLS = [
    "Read", "Grep", "Glob", "Bash", "Write", "WebSearch", "TodoWrite",
    "mcp__broker__broker_status",
    "mcp__broker__get_account",
    "mcp__broker__get_positions",
    "mcp__broker__get_orders",
    "mcp__broker__get_fill_activities",
    "mcp__broker__get_portfolio_history",
    "mcp__broker__get_snapshot",
    "mcp__broker__get_bars",
    "mcp__broker__thesis_check",
    "mcp__journal__journal_read",
    "mcp__journal__journal_search",
    "mcp__journal__transactions_read",
    "mcp__journal__position_record_list",
    "mcp__journal__recall",
    "mcp__journal__campaigns",
    "mcp__ccmemory__memory_list",
    "mcp__ccmemory__memory_search",
    "mcp__ccmemory__memory_get",
]


def audit_dir():
    return os.path.join(settings().state_dir, "audit")


def resolve_claude_bin(name=None):
    """Resolve the configured Claude Code binary, and fail loudly on a typo.

    This value is editable from the dashboard's Settings, so a bad one is a
    plausible accident. Exec'ing whatever the string happens to be would fail
    somewhere far from the cause.
    """
    name = name or settings().audit_claude_bin or "claude"
    path = name if os.path.sep in name else shutil.which(name)
    if not path or not os.path.isfile(path) or not os.access(path, os.X_OK):
        raise FileNotFoundError(
            f"audit_claude_bin={name!r} did not resolve to an executable "
            f"(tried {path or 'PATH lookup'}). Set it to 'claude' or to an "
            f"absolute path such as /usr/local/bin/clyde.")
    return path


def week_range(end=None):
    """The most recent COMPLETE Monday-Sunday week, in ET.

    Sunday-inclusive because crypto trades through the weekend here — a
    Monday-Friday window would silently drop two sessions.
    """
    today = to_et(end or utcnow()).date()
    # weekday(): Monday=0. Step back to the Monday of this week, then back one
    # more week to the last complete one.
    monday_this = today.fromordinal(today.toordinal() - today.weekday())
    start = monday_this.fromordinal(monday_this.toordinal() - 7)
    end_date = start.fromordinal(start.toordinal() + 6)
    return start.isoformat(), end_date.isoformat()


def render_system_prompt(template_path, out_dir):
    """Substitute real paths into the prompt template and stage it.

    The template ships with {{TOKEN}} placeholders so no absolute path is baked
    into a file in the repo, and so the same prompt works for any instance user.
    """
    s = settings()
    repo = os.environ.get("AITRADER_REPO_ROOT", "/src/aitrader")
    tokens = {
        "{{AUDIT_DIR}}": audit_dir(),
        "{{STATE_DIR}}": s.state_dir,
        "{{JOURNAL_DB}}": s.journal_db,
        "{{MEMORY_DB}}": s.memory_db,
        "{{CYCLES_DB}}": s.cycles_db,
        "{{SETTINGS_TOML}}": s.path,
        "{{RUN_DIR}}": s.run_dir,
        "{{CHANGELOG}}": os.path.join(repo, "CHANGELOG.md"),
        "{{SOURCE_ROOT}}": repo,
    }
    body = open(template_path).read()
    for token, value in tokens.items():
        body = body.replace(token, str(value or ""))
    fd, path = tempfile.mkstemp(prefix="aitrader_audit_sys_", suffix=".md", dir=out_dir)
    with os.fdopen(fd, "w") as fh:
        fh.write(body)
    return path


def build_prompt(start_date, end_date, output_path):
    """The user prompt is deliberately three sentences; everything substantive
    lives in the system prompt."""
    return (
        f"Perform the weekly audit for {start_date} to {end_date} (ET).\n"
        f"Previous audits are in {audit_dir()}/ — read them for week-over-week trend.\n"
        f"When you are done, write your complete analysis as a single JSON object "
        f"to this file: {output_path}\n"
        f"Do not return the JSON in your response; write it to that file.\n")


def run_auditor(prompt, system_prompt_path, timeout, claude_bin=None,
                model=None, stream=True):
    """One model invocation. Prompt on STDIN, system prompt by PATH.

    Both details are load-bearing and come straight from the original: stdin
    keeps the prompt out of `ps`, and clear of the ~128KB single-argument limit
    that a large corpus would breach.

    ON `-p`, DELIBERATELY. Everywhere else in this project headless is banned:
    the trading loop runs the interactive TUI inside tmux so it bills the
    subscription, and ccloop refuses `-p` without an explicit cost opt-in.
    That ban is about the ALWAYS-ON path. This is a one-shot batch job that has
    to terminate and leave a file behind, which the interactive TUI cannot be
    driven to do — so `-p` is correct here and the cost is real. It is announced
    on every run rather than left to be discovered on a bill, and
    `audit_claude_bin` points at a local-model shim (clyde) for zero API cost.
    """
    binary = resolve_claude_bin(claude_bin)
    model = model if model is not None else settings().audit_model
    print(f"  billing: {os.path.basename(binary)} -p (headless) — metered API "
          f"credits, NOT the Claude subscription. Weekly. Set audit_claude_bin "
          f"to a local-model shim to avoid it.", flush=True)
    argv = [binary, "-p", "--output-format", "stream-json", "--verbose",
            "--system-prompt-file", system_prompt_path,
            "--allowedTools", *ALLOWED_TOOLS]
    if model:
        argv += ["--model", model]

    env = dict(os.environ)
    env.pop("CLAUDECODE", None)      # don't let it think it is nested

    started = time.time()
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE if stream else None,
                            stderr=None, text=True, env=env)
    try:
        proc.stdin.write(prompt)
        proc.stdin.close()
    except BrokenPipeError:
        pass

    turns = tools = 0
    if stream and proc.stdout is not None:
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get("type")
            if kind == "assistant":
                turns += 1
                for block in (event.get("message", {}).get("content") or []):
                    if block.get("type") == "tool_use":
                        tools += 1
                        print(f"    · {block.get('name')}", flush=True)
            elif kind == "result":
                print(f"    result: {event.get('subtype')} "
                      f"({event.get('num_turns')} turns)", flush=True)
    try:
        proc.wait(timeout=max(1, int(timeout) - int(time.time() - started)))
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return {"code": 124, "timed_out": True, "turns": turns, "tools": tools,
                "seconds": time.time() - started}
    return {"code": proc.returncode, "timed_out": False, "turns": turns,
            "tools": tools, "seconds": time.time() - started}


def read_result(path, started_epoch):
    """Load the audit JSON, refusing a stale or partial file.

    The original defines success as "did the file appear and parse", so a run
    that timed out after writing a partial file earlier reads as a clean audit.
    Both the freshness and the parse are checked here.
    """
    if not os.path.exists(path):
        return None, "the model wrote no output file"
    if os.path.getmtime(path) < started_epoch:
        return None, ("the output file predates this run — the model wrote "
                      "nothing and an older audit is still on disk")
    try:
        with open(path) as fh:
            return json.load(fh), None
    except ValueError as exc:
        return None, f"output file is not valid JSON: {exc}"


def render_text(data, start_date, end_date):
    """Plain text, facts only. No score, no grade, no composite verdict —
    the same line `aitrader-report` draws."""
    out = [f"aitrader audit · {start_date} to {end_date}", ""]
    narrative = data.get("narrative")
    if narrative:
        out += [str(narrative).strip(), ""]
    for key in ("reconciliation", "obligations", "claims_vs_settlements",
                "engineering_integrity", "activity"):
        section = data.get(key)
        if not section:
            continue
        out.append(key.replace("_", " ").upper())
        if isinstance(section, dict):
            for k, v in section.items():
                out.append(f"  {k}: {v}")
        elif isinstance(section, list):
            for item in section:
                out.append(f"  - {item}")
        else:
            out.append(f"  {section}")
        out.append("")
    findings = data.get("findings") or []
    if findings:
        out.append("FINDINGS")
        for f in findings:
            if isinstance(f, dict):
                out.append(f"  - {f.get('what', f)}")
                if f.get("evidence"):
                    out.append(f"      evidence: {f['evidence']}")
            else:
                out.append(f"  - {f}")
        out.append("")
    return "\n".join(out)


def render_html(data, start_date, end_date):
    import html
    body = html.escape(render_text(data, start_date, end_date))
    return (f"<html><body style=\"font-family:ui-monospace,Menlo,monospace;"
            f"font-size:13px;white-space:pre-wrap\">{body}</body></html>")


def send(subject, html_body):
    """Mail the audit through local postfix, same path the report uses.

    Implemented here rather than imported: the report's mailer lives inside the
    `bin/aitrader-report` SCRIPT, which is not importable as a module.

    The subject stays terse — week range only. Nothing about positions or P&L
    belongs in a header that traverses third-party servers in plaintext; that
    reasoning is the trader report's and it is right.
    """
    import smtplib
    import socket
    from email.mime.text import MIMEText

    s = settings()
    to = s.audit_email_to or s.report_email_to
    if not to:
        return False, "no audit_email_to or report_email_to configured"
    sender = s.report_email_from or f"aitrader@{socket.gethostname()}"
    msg = MIMEText(html_body, "html")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to
    with smtplib.SMTP("localhost") as smtp:
        smtp.sendmail(sender, to, msg.as_string())
    return True, None
