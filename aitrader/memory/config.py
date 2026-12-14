"""The memory service's settings: the [memory] table of broker.toml.

    ~/.config/aitrader/broker.toml

    [memory]
    listen    = "127.0.0.1:2496"                  # aitrader-memory's HTTP API (loopback)
    state_dir = "~/.local/state/aitrader/memory"  # memory.db and the service's cursors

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
}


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
