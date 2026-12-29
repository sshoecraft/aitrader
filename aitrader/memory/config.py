"""The memory service's settings: the [memory] table of broker.toml.

    ~/.config/aitrader/broker.toml

    [memory]
    listen    = "127.0.0.1:2496"                  # aitrader-memory's HTTP API (loopback)
    state_dir = "~/.local/state/aitrader/memory"  # memory.db and the service's cursors
    situations = "aitrader_smallcaps.situations"  # optional: the app's module that defines
                                                  # its trader's situations (situations.py)
    count_from = "2026-12-16T19:38:00+00:00"      # optional: count only trades opened from here

count_from: the trader's record (its records by situation, its stop-move
counts, its trades in a stock at the gate) counts only the closed trades
opened at or after this moment (ISO, with its offset). What the system did
before a fundamental change to it says nothing about how it trades now. Its
trades before stay in the account's fills, and their experiences, the
trader's own words, stay in the store and can still be recalled. Empty: every
trade counts.

The table's presence turns memory on for an instance: without it
aitrader-memory refuses to start, `docker/agent-run` registers no hooks, and
the hook (if left registered) does nothing. Its port differs per instance,
since every container is on one network.
"""

import os
import tomllib

from aitrader.broker import config as broker_config

DEFAULTS = {
    "listen": "127.0.0.1:2496",
    "state_dir": "~/.local/state/aitrader/memory",
    "situations": "",
    "count_from": "",
}


def parse_count_from(value, path):
    """count_from as an aware datetime, or None for every trade."""
    if not value:
        return None
    from datetime import datetime
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{path} [memory]: count_from {value!r} is not an ISO time") from None
    if at.tzinfo is None:
        raise ValueError(f"{path} [memory]: count_from {value!r} has no offset (write ...+00:00)")
    return at


def load(path=None):
    """{"memory": {...} or None, "broker": the broker config, "control_db": path or None}."""
    path = path or broker_config.CONFIG_PATH
    data = {}
    if os.path.exists(path):
        with open(path, "rb") as f:
            data = tomllib.load(f)
    memory = None
    if "memory" in data:
        section = data.get("memory") or {}
        unknown = set(section) - set(DEFAULTS)
        if unknown:
            raise ValueError(f"{path} [memory]: unknown keys {sorted(unknown)}")
        memory = {**DEFAULTS, **section}
        memory["state_dir"] = os.path.expanduser(memory["state_dir"])
        memory["count_from"] = parse_count_from(memory["count_from"], path)
    control_db = None
    if "control" in data:
        from aitrader.control import config as control_config
        control = control_config.load(path)["control"]
        control_db = control_config.db_path(control)
    return {"memory": memory, "broker": broker_config.load(path), "control_db": control_db}


def listen_address(memory):
    host, _, port = memory["listen"].rpartition(":")
    return host or "127.0.0.1", int(port)


def base_url(memory):
    host, port = listen_address(memory)
    return f"http://{host}:{port}"


def db_path(memory):
    return os.path.join(memory["state_dir"], "memory.db")


def state_path(memory):
    return os.path.join(memory["state_dir"], "writer.json")
