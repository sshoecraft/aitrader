#!/usr/bin/env python3
"""aitrader-memory and its hook, end to end, in a temporary home.

    python3 tests/memory_service_probe.py [INSTANCE_HOME]      (default ~/smallcaps)

The instance's broker.db (and control.db) are snapshotted read-only into a
temporary home with its own broker.toml ([memory] on a spare port); nothing
in the instance home is written. aitrader-memory runs there as a subprocess,
as the service does, with the real embedder (its model cache is
FASTEMBED_CACHE_PATH, default under this repo's scratch: set it to reuse
one). Then, as Claude Code would:

  - aitrader-memory-hook gets a PostToolUse payload for a `bars` call on the
    instrument the instance traded most: observed, it prints nothing (memory
    speaks only at the gate);
  - a PreToolUse enter call goes through when the home has no situations
    to hold it with, and when the service is down;
  - it gets UserPromptSubmit "begin" (kept: no) and an owner line (kept: yes);
  - /health shows the writer caught up and nothing waiting to be labelled.
"""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 2593
FAILED = []


def check(label, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {label}{('   ' + str(detail)[:400]) if detail != '' else ''}", flush=True)
    if not ok:
        FAILED.append(label)


def snapshot(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as a, sqlite3.connect(dst) as b:
        a.backup(b)


def get(path):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=10) as resp:
        return json.loads(resp.read())


def hook(home, payload):
    env = {**os.environ, "HOME": home, "PYTHONPATH": REPO}
    out = subprocess.run([sys.executable, "-m", "aitrader.memory.hook"], input=json.dumps(payload),
                         capture_output=True, text=True, env=env, timeout=30)
    return out.stdout.strip(), out.returncode


def main():
    instance = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/smallcaps")
    home = tempfile.mkdtemp(prefix="memory-service-")
    state = os.path.join(home, ".local/state/aitrader")
    snapshot(os.path.join(instance, ".local/state/aitrader/broker/broker.db"), os.path.join(state, "broker/broker.db"))
    control = os.path.join(instance, ".local/state/aitrader/control/control.db")
    conf = os.path.join(home, ".config/aitrader")
    os.makedirs(conf)
    toml = (f'[broker]\nbackend = "ibkr"\nlisten = "127.0.0.1:{PORT + 1}"\n'
            f'state_dir = "{state}/broker"\n\n[memory]\nlisten = "127.0.0.1:{PORT}"\n'
            f'state_dir = "{state}/memory"\n')
    if os.path.exists(control):
        snapshot(control, os.path.join(state, "control/control.db"))
        toml += f'\n[control]\nlisten = "127.0.0.1:{PORT + 2}"\nstate_dir = "{state}/control"\n'
    with open(os.path.join(conf, "broker.toml"), "w") as fh:
        fh.write(toml)
    with sqlite3.connect(os.path.join(state, "broker/broker.db")) as db:
        iid, symbol = db.execute("SELECT f.instrument_id, i.local_symbol FROM account_fills f JOIN instruments i "
                                 "ON i.id = f.instrument_id GROUP BY f.instrument_id ORDER BY COUNT(*) DESC "
                                 "LIMIT 1").fetchone()
    cache = os.environ.get("FASTEMBED_CACHE_PATH") or os.path.join(tempfile.gettempdir(), "aitrader-fastembed")
    env = {**os.environ, "HOME": home, "PYTHONPATH": REPO, "FASTEMBED_CACHE_PATH": cache}
    log = open(os.path.join(home, "memory.log"), "w")
    proc = subprocess.Popen([sys.executable, "-m", "aitrader.memory.service"], env=env, stdout=log, stderr=log)
    try:
        deadline = time.time() + 300
        health = None
        while time.time() < deadline:
            try:
                health = get("/health")
                if health.get("written") and health["cursors"]["fills"]:
                    break
            except OSError:
                pass
            time.sleep(2)
        check("the service answers and the writer caught up", bool(health and health.get("written")),
              health)
        transcript = os.path.join(home, "session.jsonl")
        use_id = "toolu_probe_bars"
        with open(transcript, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": "begin"}}) + "\n")
            fh.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": use_id, "name": "mcp__broker__bars",
                 "input": {"contract": {"instrument_id": iid}}}]}}) + "\n")
            fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": use_id, "content": "{\"count\": 0}"}]}}) + "\n")
        out, code = hook(home, {"hook_event_name": "PostToolUse", "tool_name": "mcp__broker__bars",
                                "tool_input": {"contract": {"instrument_id": iid}},
                                "tool_response": "{\"count\": 0}", "session_id": "probe",
                                "transcript_path": transcript, "tool_use_id": use_id})
        check(f"PostToolUse on bars for {symbol} is observed and shows nothing (memory speaks at the gate)",
              code == 0 and out == "", out[:400])
        # This home configures no situations, so the gate has nothing to hold
        # with: the call goes through (the gate itself: memory_decisions_probe).
        enter = {"hook_event_name": "PreToolUse", "tool_name": "mcp__control__enter",
                 "tool_input": {"contract": {"symbol": symbol}}, "session_id": "probe",
                 "transcript_path": transcript, "tool_use_id": "toolu_probe_enter"}
        out, code = hook(home, enter)
        check("PreToolUse on enter with no situations configured lets the call through", code == 0 and out == "",
              out[:400])
        out, code = hook(home, {"hook_event_name": "UserPromptSubmit", "prompt": "begin", "session_id": "probe"})
        check("ccloop's 'begin' prints nothing and exits 0", code == 0 and out == "")
        line = "Owner: stop trading GNLN after 10:00 ET, the spread is too wide by then."
        out, code = hook(home, {"hook_event_name": "UserPromptSubmit", "prompt": line, "session_id": "probe"})
        check("an owner line is accepted", code == 0 and out == "")
        out, code = hook(home, {"hook_event_name": "PostToolUse", "tool_name": "mcp__broker__news",
                                "tool_input": {"contract": {"symbol": "GNLN"}}, "tool_response": "{}",
                                "session_id": "probe", "transcript_path": transcript, "tool_use_id": "x"})
        check("a read naming no broker instrument prints nothing", code == 0 and out == "", out)
        health = get("/health")
        check("nothing waits to be labelled (no hold was made)", health.get("labels_waiting") == 0, health)
        with sqlite3.connect(os.path.join(state, "memory/memory.db")) as db:
            kept = db.execute("SELECT text, attribution, kind FROM memories WHERE kind = 'utterance'").fetchall()
        check("the owner line is stored verbatim as the user's utterance",
              any(t == line and a == "user" for t, a, _ in kept) and not any(t == "begin" for t, _, _ in kept), kept)
        proc.terminate()
        proc.wait(timeout=30)
        stopped = subprocess.run([sys.executable, "-m", "aitrader.memory.hook"], input=json.dumps(
            {"hook_event_name": "PostToolUse", "tool_input": {"contract": {"instrument_id": iid}},
             "transcript_path": transcript, "tool_use_id": use_id}), capture_output=True, text=True,
            env={**os.environ, "HOME": home, "PYTHONPATH": REPO}, timeout=30)
        check("with the service down the hook prints nothing and exits 0",
              stopped.returncode == 0 and stopped.stdout.strip() == "", stopped.stdout[:200])
        out, code = hook(home, enter)
        check("with the service down an enter call goes through (the gate prints nothing)", code == 0 and out == "",
              out[:200])
    finally:
        if proc.poll() is None:
            proc.kill()
        log.close()
    print(f"\nhome left in {home} (memory.log there)")
    print(f"\n{'ALL PASS' if not FAILED else 'FAILED: ' + ', '.join(FAILED)}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
