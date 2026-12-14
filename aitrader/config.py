"""Configuration — XDG defaults, overridable via settings.toml. NO env vars.

aitrader is NOT configured through environment variables. Every setting has a
default following the XDG base-directory layout, and ANY of them can be
overridden in the config file:

    ~/.config/aitrader/settings.toml

That config-file path is the one fixed location (it's where the overrides live,
so it can't itself be overridden by them). The broker daemon's own settings
(backend, connections, listen address) are in ~/.config/aitrader/broker.toml;
see aitrader/broker/config.py.

Example settings.toml (all keys optional — shown values are the defaults):

    # state_dir  = "~/.local/state/aitrader"
    # portd_name = "aitrader"       # portd route name; default "<unix-user>-aitrader"
    # ui_title   = "AITrader"       # the dashboard's name in the browser tab
"""

__version__ = "1.0.0"

import getpass
import os
import tomllib
from functools import lru_cache

HOME = os.path.expanduser("~")

# Fixed: the config directory and the settings file within it. Everything else
# defaults relative to XDG and may be overridden inside settings.toml.
CONFIG_DIR = os.path.join(HOME, ".config", "aitrader")
SETTINGS_PATH = os.path.join(CONFIG_DIR, "settings.toml")

DEFAULTS = {
    "state_dir": os.path.join(HOME, ".local", "state", "aitrader"),
    # File logging for the dashboard processes (<state_dir>/logs). WARNING
    # keeps it a record of what went wrong rather than a transcript; widen it
    # when diagnosing.
    "log_level": "WARNING",
    # dashboard API server (UI backend). Default product port block is 2499 (api)
    # + 2500 (ui). ui_port is its OWN key, NOT derived as api_port+1: a hidden +1
    # coupling is fragile (one stray service on api_port+1 silently breaks the UI).
    "api_host": "0.0.0.0",
    "api_port": 2499,
    "ui_port": 2500,
    # portd registration name (Caddy dynamic-port plugin). The UI registers under
    # this name (public path /<portd_name>/) and the API under "<portd_name>-api".
    # MUST be unique per stack on a shared host: portd is keyed by name. Empty
    # ("") -> "<unix-user>-aitrader" (see portd_name).
    "portd_name": "",
    # portd's admin API (Caddy's admin listener).
    "portd_admin": "http://127.0.0.1:2019",
    # What the dashboard calls itself in the browser tab. Two instances on one
    # host each name their own, so their tabs can be told apart.
    "ui_title": "AITrader",
    # aitrader-watchdog (aitrader/watchdog.py): who is told when the stack
    # stops working, and through which SMTP server. Empty alert_to and the
    # watchdog refuses to start: a watchdog that tells no one is worse than
    # none, because it looks like one.
    "alert_to": [],
    "alert_smtp": "127.0.0.1:25",
    "alert_from": "",
    # Seconds. The recorder retries a full live read every 30 s, so a
    # live_at older than watch_stale_after is several missed reads in a row.
    "watch_every": 60,
    "watch_stale_after": 180,
    "watch_grace": 60,
    "watch_repeat": 1800,
}


def expand(p):
    return os.path.expanduser(p) if isinstance(p, str) and p else p


class Settings:
    """Loaded settings.toml merged over XDG defaults. Pass an explicit path for
    tests; production uses the fixed SETTINGS_PATH."""

    def __init__(self, path=None):
        self.path = path or SETTINGS_PATH
        self.data = {}
        if os.path.exists(self.path):
            with open(self.path, "rb") as f:
                self.data = tomllib.load(f)

    def get(self, key):
        val = self.data.get(key)
        return val if val not in (None, "") else DEFAULTS.get(key)

    @property
    def config_dir(self):
        return CONFIG_DIR

    @property
    def state_dir(self):
        return expand(self.get("state_dir"))

    @property
    def log_dir(self):
        return os.path.join(self.state_dir, "logs")

    @property
    def log_level(self):
        return self.get("log_level")

    @property
    def api_port_file(self):
        # The port the running API actually bound, written by aitrader-api at
        # startup, for readers that cannot ask portd.
        return os.path.join(self.state_dir, "api_port")

    @property
    def api_host(self):
        return self.get("api_host")

    @property
    def api_port(self):
        return int(self.get("api_port"))

    @property
    def ui_port(self):
        return int(self.get("ui_port"))

    @property
    def portd_name(self):
        """portd registration name for this stack. An explicit settings.toml
        value wins; otherwise "<unix-user>-aitrader", unique per Unix user on
        a shared host. The API registers under "<portd_name>-api"."""
        val = self.data.get("portd_name")
        return val if val else f"{getpass.getuser()}-aitrader"

    @property
    def portd_admin(self):
        return self.get("portd_admin").rstrip("/")

    @property
    def ui_title(self):
        return str(self.get("ui_title"))


@lru_cache(maxsize=1)
def settings():
    """The process-wide settings, loaded once from SETTINGS_PATH."""
    return Settings()
