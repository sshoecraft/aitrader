"""The refusals that name a broker.toml table say whether the file or the table
is missing.

    bash scripts/run-in-image tests/startup_refusals.py

A missing broker.toml reads as an empty one, so aitrader-memory,
aitrader-control, control-mcp and the control client used to report a missing
file as a missing table. Each is run here for real, in a fresh home per case:

  - no broker.toml               -> "<path> does not exist"
  - broker.toml with no tables   -> "<path> has no [<table>] table"
  - broker.toml with both tables -> the loaders still turn both on

The services are started as their own processes (HOME decides the path), and
only the refusal is awaited: with the tables present nothing is started.
"""

import os
import subprocess
import sys
import tempfile

TREE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROKER_ONLY = '[broker]\nbackend = "ibkr"\nlisten = "127.0.0.1:2488"\n'
BOTH = BROKER_ONLY + '\n[control]\nlisten = "127.0.0.1:2487"\n\n[memory]\nlisten = "127.0.0.1:2486"\n'

ENTRY = {
    "aitrader-memory": "from aitrader.memory.service import main; main()",
    "aitrader-control": "from aitrader.control.service import main; main()",
    "control-mcp": "from aitrader.control.mcp_server import main; main()",
    "control client": ("from aitrader.control import client, ControlError\n"
                       "try:\n    client.base_url()\nexcept ControlError as exc:\n"
                       "    raise SystemExit(f'ControlError: {exc}')"),
}
TABLE = {"aitrader-memory": "memory", "aitrader-control": "control", "control-mcp": "control",
         "control client": "control"}


def home(config):
    """A fresh home; config None leaves broker.toml out."""
    path = tempfile.mkdtemp(prefix="refusal-home-")
    if config is not None:
        os.makedirs(os.path.join(path, ".config", "aitrader"))
        with open(os.path.join(path, ".config", "aitrader", "broker.toml"), "w") as fh:
            fh.write(config)
    return path


def run(code, home_dir):
    env = {**os.environ, "HOME": home_dir, "PYTHONPATH": TREE}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    return done.returncode, done.stderr.strip().splitlines()[-1] if done.stderr.strip() else ""


def main():
    failures = 0

    def check(name, ok, detail):
        nonlocal failures
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {detail}")
        failures += 0 if ok else 1

    for case, config, expect in (("no broker.toml", None, "does not exist"),
                                 ("no tables", BROKER_ONLY, "has no [{table}] table")):
        h = home(config)
        path = os.path.join(h, ".config", "aitrader", "broker.toml")
        for name, code in ENTRY.items():
            rc, last = run(code, h)
            want = f"{path} {expect.format(table=TABLE[name])}"
            check(f"{case}, {name}", rc != 0 and last.endswith(want), f"exit {rc}: {last}")

    h = home(BOTH)
    code = ("from aitrader.memory import config as m; from aitrader.control import config as c\n"
            "print(m.load()['memory'] is not None, c.load()['control'] is not None)")
    env = {**os.environ, "HOME": h, "PYTHONPATH": TREE}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout.strip()
    check("both tables, loaders", out == "True True", f"memory and control on: {out}")

    print("PASS" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
