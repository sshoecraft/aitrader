"""The control plane's settings: the [control] table of broker.toml.

    ~/.config/aitrader/broker.toml

    [control]
    listen    = "127.0.0.1:2497"                   # aitrader-control's HTTP API
    state_dir = "~/.local/state/aitrader/control"  # control.db
    targets   = "held"                             # or "resting": see below

targets: "held" (the default) keeps a target here and sends it when the
market is at its price. "resting" puts it at the broker beside the stop from
the fill, the two linked so that one filling cancels the other. It needs a
broker that sizes and cancels linked exits itself: Ironbeam's API v3.

The table's presence is what turns the control plane on for an instance:
without it `docker/agent-run` registers no control tools and aitrader-control
refuses to start. It is in broker.toml because the control plane is a client
of the broker daemon and reads the daemon's address from the same file
(aitrader.broker.config), so each address is written once.
"""

import os
import tomllib

from aitrader.broker import config as broker_config

DEFAULTS = {
    "listen": "127.0.0.1:2497",
    "state_dir": "~/.local/state/aitrader/control",
    "targets": "held",
}


def load(path=None):
    """{"control": {...} or None, "broker_url": ...}. `control` is None when
    broker.toml has no [control] table."""
    path = path or broker_config.CONFIG_PATH
    data = {}
    if os.path.exists(path):
        with open(path, "rb") as f:
            data = tomllib.load(f)
    control = None
    if "control" in data:
        section = data.get("control") or {}
        unknown = set(section) - set(DEFAULTS)
        if unknown:
            raise ValueError(f"{path} [control]: unknown keys {sorted(unknown)}")
        control = {**DEFAULTS, **section}
        if control["targets"] not in ("held", "resting"):
            raise ValueError(f"{path} [control]: targets is \"held\" or \"resting\", not {control['targets']!r}")
        control["state_dir"] = os.path.expanduser(control["state_dir"])
    return {"control": control, "broker_url": broker_config.base_url(broker_config.load(path))}


def listen_address(control):
    host, _, port = control["listen"].rpartition(":")
    return host or "127.0.0.1", int(port)


def base_url(control):
    host, port = listen_address(control)
    return f"http://{host}:{port}"


def db_path(control):
    return os.path.join(control["state_dir"], "control.db")
