#!/usr/bin/env python3
"""The broker daemon on the Alpaca backend, end to end, reading only.

    python3 tests/alpaca_daemon_readonly.py --keys FILE [--environment paper|live]

FILE holds the keys as for tests/alpaca_readonly.py. A temporary home gets a
broker.toml (backend alpaca, its own port) and a secrets.toml (mode 600)
with those keys; `aitrader-broker` runs in it as a subprocess, exactly as the
service does. Then, through the daemon's HTTP surface (aitrader.broker.client):

  - read tools answer, every contract in an answer carries an instrument_id,
    and a second call with {"instrument_id": N} reaches the same asset;
  - the push stream sends ticks for a watched coin;
  - the recorder's first run lands the account, positions and orders in
    live_state;
  - NO ACCOUNT NUMBER is anywhere in broker.db: every text column of every
    table is searched for the account's number and id, read from Alpaca
    directly.

Nothing is placed: the order tools are never called. The home is removed at
the end.
"""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker import BrokerError, client  # noqa: E402

PORT = 2591
URL = f"http://127.0.0.1:{PORT}"
FAILED = []


def keys_from(path):
    with open(path, "rb") as f:
        data = tomllib.load(f)
    section = data.get("alpaca") or {}
    key = section.get("api_key") or data.get("alpaca_api_key")
    secret = section.get("secret_key") or data.get("alpaca_secret_key")
    if not key or not secret:
        raise SystemExit(f"{path} holds no Alpaca keys in a known shape")
    return str(key), str(secret)


def check(label, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {label}{(': ' + detail) if detail else ''}", flush=True)
    if not ok:
        FAILED.append(label)


def account_numbers(key, secret, environment):
    host = {"paper": "paper-api.alpaca.markets", "live": "api.alpaca.markets"}[environment]
    req = urllib.request.Request(f"https://{host}/v2/account",
                                 headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
    with urllib.request.urlopen(req, timeout=30) as resp:
        a = json.loads(resp.read())
    return [str(v) for v in (a.get("account_number"), a.get("id")) if v]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keys", required=True)
    parser.add_argument("--environment", default="paper", choices=("paper", "live"))
    args = parser.parse_args()
    key, secret = keys_from(os.path.expanduser(args.keys))
    home = tempfile.mkdtemp(prefix="alpaca-daemon-")
    conf = os.path.join(home, ".config", "aitrader")
    state = os.path.join(home, ".local", "state", "aitrader", "broker")
    os.makedirs(conf)
    with open(os.path.join(conf, "broker.toml"), "w") as f:
        f.write(f'[broker]\nbackend = "alpaca"\nlisten = "127.0.0.1:{PORT}"\nstate_dir = "{state}"\n\n'
                f'[alpaca]\nenvironment = "{args.environment}"\n')
    secrets = os.path.join(conf, "secrets.toml")
    fd = os.open(secrets, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(f'[alpaca]\napi_key = "{key}"\nsecret_key = "{secret}"\n')
    env = {**os.environ, "HOME": home, "PYTHONPATH": REPO}
    log_path = os.path.join(home, "daemon.log")
    daemon = subprocess.Popen([sys.executable, "-m", "aitrader.broker.daemon"], env=env,
                              stdout=open(log_path, "w"), stderr=subprocess.STDOUT)
    try:
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                h = client.health(URL)
                if h:
                    break
            except BrokerError:
                pass
            time.sleep(1)
        else:
            raise SystemExit("the daemon did not answer /health within 60 s")
        check("daemon /health answers", True, json.dumps(h)[:200])

        q = client.call("quote", {"contracts": [{"symbol": "AAPL"}, {"symbol": "BTC/USD"}]}, url=URL)
        ids = [(row.get("contract") or {}).get("instrument_id") for row in q]
        check("quote: every contract has an instrument_id", all(ids), str(ids))
        again = client.call("quote", {"contracts": [{"instrument_id": ids[0]}]}, url=URL)
        check("quote by instrument_id reaches the same asset",
              again and again[0]["contract"].get("alpaca_symbol") == "AAPL",
              str(again[0].get("contract")) if again else "no answer")
        acct = client.call("account", url=URL, role="dashboard")
        check("account through the daemon has NetLiquidation", "NetLiquidation" in acct.get("summary", {}))
        check("the daemon filled pnl in", isinstance(acct.get("pnl"), dict), str(acct.get("pnl")))
        bars = client.call("bars", {"contract": {"instrument_id": ids[1]}, "duration": "1 D",
                                    "bar_size": "15 mins", "max_bars": 10}, url=URL)
        check("bars by instrument_id (BTC/USD)", bars.get("count", 0) > 0, f"count {bars.get('count')}")
        hours = client.call("market_status", {"contracts": [{"instrument_id": ids[0]}]}, url=URL)
        check("market_status by instrument_id", "open_now" in (hours[0] if hours else {}))

        ticks = []

        def read_stream():
            try:
                for event in client.stream([ids[1]], url=URL, idle_timeout=30):
                    if event.get("kind") == "tick":
                        ticks.append(event)
                    if len(ticks) >= 5:
                        return
            except BrokerError as exc:
                print(f"     stream: {exc}")

        reader = threading.Thread(target=read_stream, daemon=True)
        reader.start()
        reader.join(45)
        check("push stream: ticks for the watched coin", len(ticks) >= 2,
              f"{len(ticks)} ticks" + (f", last {json.dumps(ticks[-1])[:160]}" if ticks else ""))

        recorded = client.record(URL)
        check("recorder run", isinstance(recorded, dict), json.dumps(recorded)[:200])
        db = sqlite3.connect(os.path.join(state, "broker.db"))
        db.row_factory = sqlite3.Row
        live = {r["kind"]: r for r in db.execute("SELECT kind, data, error FROM live_state")}
        for kind in ("account", "positions", "orders"):
            row = live.get(kind)
            check(f"live_state {kind}", row is not None and row["data"] is not None,
                  (row["error"] or "") if row is not None else "missing")
        n_inst = db.execute("SELECT COUNT(*) FROM instruments").fetchone()[0]
        n_act = db.execute("SELECT COUNT(*) FROM actions").fetchone()[0]
        check("instruments and actions recorded", n_inst >= 2 and n_act >= 4, f"{n_inst} instruments, {n_act} actions")

        numbers = account_numbers(key, secret, args.environment)
        hits = []
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            cols = [c[1] for c in db.execute(f"PRAGMA table_info({table})")]
            for col in cols:
                for n in numbers:
                    found = db.execute(f'SELECT COUNT(*) FROM "{table}" WHERE CAST("{col}" AS TEXT) LIKE ?',
                                       (f"%{n}%",)).fetchone()[0]
                    if found:
                        hits.append(f"{table}.{col}")
        check(f"no account number in broker.db ({len(numbers)} searched)", not hits, ", ".join(hits))
        state_files = []
        for root, _, files in os.walk(os.path.join(state, "alpaca")):
            for name in files:
                with open(os.path.join(root, name), errors="replace") as f:
                    text = f.read()
                if any(n in text for n in numbers):
                    state_files.append(name)
        check("no account number in the backend's state files", not state_files, ", ".join(state_files))
    finally:
        daemon.terminate()
        try:
            daemon.wait(10)
        except subprocess.TimeoutExpired:
            daemon.kill()
        with open(log_path) as f:
            tail = f.read()[-1500:]
        shutil.rmtree(home, ignore_errors=True)
    print("\ndaemon log (tail):\n" + tail)
    print(f"\n{'FAILED: ' + ', '.join(FAILED) if FAILED else 'all checks passed'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
