#!/usr/bin/env python3
"""The audit harness — everything except the model call.

    python3 tests/audit_harness.py

No network, no model, no email. The two checks that matter most are the ones the
original got wrong: a stale output file must not read as a successful run, and
the auditor's tool allowlist must contain nothing that can place an order.
"""

import json
import os
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader import audit   # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def main():
    tmp = tempfile.mkdtemp(prefix="audit_")

    print("\nthe auditor cannot reach an order tool:")
    danger = ("place_market_order", "place_limit_order", "place_stop_order",
              "place_stop_limit_order", "place_bracket_order", "modify_order",
              "cancel_order", "global_cancel", "close_position",
              "flatten_currency", "flatten_all_residual_currencies")
    hits = [t for t in audit.ALLOWED_TOOLS if any(d in t for d in danger)]
    check("no order tool in the allowlist", not hits, str(hits))
    check("it is an ALLOW list, not a deny list",
          isinstance(audit.ALLOWED_TOOLS, list) and len(audit.ALLOWED_TOOLS) > 5,
          f"{len(audit.ALLOWED_TOOLS)} tools")
    check("it can still read the broker for ground truth",
          "mcp__broker__get_positions" in audit.ALLOWED_TOOLS)
    check("and still query the stores", "Bash" in audit.ALLOWED_TOOLS)

    print("\nthe binary is validated before exec:")
    try:
        audit.resolve_claude_bin("no-such-binary-anywhere")
        check("a bad audit_claude_bin is refused", False)
    except FileNotFoundError as exc:
        check("a bad audit_claude_bin is refused", True, str(exc)[:48])
    try:
        resolved = audit.resolve_claude_bin("claude")
        check("'claude' resolves through PATH", os.path.isabs(resolved), resolved)
    except FileNotFoundError:
        check("'claude' resolves through PATH", False, "claude not installed here")
    try:
        audit.resolve_claude_bin("/etc/hostname")     # exists, not executable
        check("a non-executable path is refused", False)
    except FileNotFoundError:
        check("a non-executable path is refused", True)

    print("\nweek_range is the last COMPLETE Monday-Sunday, in ET:")
    import datetime
    # 2026-09-03 is a Thursday; the last complete week is Mon 24 - Sun 30 Aug.
    start, end = audit.week_range(datetime.datetime(2026, 9, 3, 18, 0,
                                                    tzinfo=datetime.timezone.utc))
    check("start is the Monday", start == "2026-08-24", start)
    check("end is the Sunday", end == "2026-08-30", end)
    check("seven days inclusive",
          (datetime.date.fromisoformat(end) - datetime.date.fromisoformat(start)).days == 6)
    # Sunday must still report the week that ended the PREVIOUS Sunday.
    s2, e2 = audit.week_range(datetime.datetime(2026, 9, 6, 18, 0,
                                                tzinfo=datetime.timezone.utc))
    check("run on a Sunday, still a complete week", s2 == "2026-08-24", f"{s2}..{e2}")

    print("\na stale output file must NOT read as a successful run:")
    path = os.path.join(tmp, "audit.json")
    with open(path, "w") as fh:
        json.dump({"window": {"start": "old", "end": "old"}}, fh)
    old_mtime = os.path.getmtime(path)
    data, err = audit.read_result(path, old_mtime + 60)     # run started later
    check("a file predating the run is refused", data is None and err, str(err)[:60])
    data, err = audit.read_result(path, old_mtime - 60)     # run started earlier
    check("a fresh file is accepted", data is not None and err is None)
    data, err = audit.read_result(os.path.join(tmp, "nope.json"), time.time())
    check("a missing file is refused", data is None and "no output file" in (err or ""))
    with open(path, "w") as fh:
        fh.write("{not json")
    data, err = audit.read_result(path, 0)
    check("unparseable output is refused, not silently empty",
          data is None and "not valid JSON" in (err or ""), str(err)[:50])

    print("\nthe system prompt renders with real paths, and no token survives:")
    template = os.path.join(REPO, "prompts", "audit_system_prompt.md")
    check("the template ships in the repo", os.path.exists(template))
    staged = audit.render_system_prompt(template, tmp)
    body = open(staged).read()
    check("no {{TOKEN}} left unreplaced", "{{" not in body,
          body[body.find("{{"):body.find("{{") + 30] if "{{" in body else "")
    check("real paths substituted in", "/audit" in body and ".db" in body)

    print("\nthe prompt asks for process, not opinion:")
    low = body.lower()
    for phrase in ("do not grade the week", "do not recommend a threshold",
                   "do not rank instruments"):
        check(f"prohibition present: {phrase!r}", phrase in low)
    for banned in ("profit factor", "annualized", "min_score", "momentum",
                   "strategy quality", "diversification"):
        check(f"the trader's doctrine did NOT come across: {banned!r}",
              banned not in low)

    print("\nrendering is decoupled from generation:")
    result = {"window": {"start": "2026-08-24", "end": "2026-08-30"},
              "reconciliation": {"broker_fills": 12, "ledger_rows": 12, "orphans": 0},
              "findings": [{"what": "one equity snapshot gap", "evidence": "equity_snapshots"}],
              "narrative": "Everything reconciled."}
    text = audit.render_text(result, "2026-08-24", "2026-08-30")
    check("text render carries the numbers", "broker_fills: 12" in text, text[:60])
    check("and the findings", "one equity snapshot gap" in text)
    html = audit.render_html(result, "2026-08-24", "2026-08-30")
    check("html render wraps it", html.startswith("<html>") and "broker_fills" in html)
    check("no score or grade is rendered",
          not any(w in text.lower() for w in ("score", "grade", "rating", "/10")))

    print("\n--from-file makes NO model call:")
    src = os.path.join(tmp, "prior.json")
    json.dump(result, open(src, "w"))
    r = subprocess.run([sys.executable, os.path.join(REPO, "bin", "aitrader-audit"),
                        "--from-file", src, "--no-email"],
                       capture_output=True, text=True, timeout=60)
    check("exits 0", r.returncode == 0, r.stderr.strip()[-160:])
    check("re-renders the stored audit", "broker_fills: 12" in r.stdout, r.stdout[:80])

    print("\n--dry-run shows the command without running it:")
    r = subprocess.run([sys.executable, os.path.join(REPO, "bin", "aitrader-audit"),
                        "--dry-run"], capture_output=True, text=True, timeout=60)
    check("exits 0", r.returncode == 0, r.stderr.strip()[-160:])
    check("names the binary and the window",
          "binary:" in r.stdout and "window:" in r.stdout)
    check("states the allowlist is read-only",
          "no place_*" in r.stdout, r.stdout[-90:].strip()[:60])

    print("\nthe staged system prompt is a temp file and must not accumulate:")
    # It leaked on every --dry-run and on every run killed before the auditor
    # returned, because the unlink sat after run_auditor instead of in a
    # `finally`. Ten piled up in one evening. The audit found them itself, by
    # reading its own output directory — and reported them as a finding against
    # the tool that wrote them.
    import glob
    from aitrader import audit as audit_mod

    pattern = os.path.join(audit_mod.audit_dir(), "aitrader_audit_sys_*.md")
    before = set(glob.glob(pattern))
    r2 = subprocess.run([sys.executable, os.path.join(REPO, "bin", "aitrader-audit"),
                         "--dry-run"], capture_output=True, text=True, timeout=60)
    leaked = sorted(set(glob.glob(pattern)) - before)
    check("--dry-run leaves no staged prompt behind", not leaked, str(leaked))
    check("and still exits 0", r2.returncode == 0)

    src = open(os.path.join(REPO, "bin", "aitrader-audit"), encoding="utf-8").read()
    check("the unlink is in a finally, not after the happy path",
          "finally:" in src and "os.unlink(system_prompt)" in src)
    # A bare SIGTERM skips `finally` entirely, and SIGTERM is what an outer
    # `timeout` and systemd's TimeoutStopSec both send.
    check("SIGTERM is turned into SystemExit so the finally runs",
          "signal.SIGTERM" in src and "SystemExit" in src)
    check("progress output is flushed, or a piped run looks like it did nothing",
          "flush=True" in src)

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
