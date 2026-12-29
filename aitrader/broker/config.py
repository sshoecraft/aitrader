"""broker.toml: the daemon's backend, its connections, and where clients reach it.

    ~/.config/aitrader/broker.toml

    [broker]
    backend   = "ibkr"                  # which module in aitrader.broker.backends
    listen    = "127.0.0.1:2498"        # the daemon's HTTP API
    data_backend = ""                   # another backend for market data only; "" = the same one
    state_dir = "~/.local/state/aitrader/broker"   # broker.db and backend state
    bars_db   = "~/.local/share/aitrader/bars.db"  # every bar downloaded (barstore.py)
    wake_floor_seconds = 5              # the shortest wait_seconds broker-mcp honours

    [ibkr]
    host = "127.0.0.1"
    port = 4001                         # the Gateway's API port: this picks the account
    jts_ini = "~/Jts/jts.ini"           # the Gateway's TimeZone= (fill times)
    market_data_type = 4                # 1 live only, 3 delayed where not subscribed,
                                        # 4 as 3 plus last values when closed
    crypto_exchange = "PAXOS"           # the crypto venue the account is permitted on
                                        # (PAXOS or ZEROHASH), when a spec names none

    [ibkr.roles]                        # one fixed client id per role
    trader    = 30
    dashboard = 80                      # the Gateway's Master API client id: it is
                                        # sent every client's executions

    [tradestation]                      # backend = "tradestation"
    environment = "sim"                 # "sim" or "live": which API (and which money)
    accounts = []                       # account ids to use; [] = every open account
                                        # (API key and secret: secrets.toml [tradestation])

    [tradestation.roles]                # a number per role, kept on the orders it places
    trader    = 30
    dashboard = 80

    [ironbeam]                          # backend = "ironbeam"
    environment = "demo"                # "demo" or "live": which API (and which money)
    accounts = []                       # account ids to use; [] = the login's accounts
                                        # (username and API key: secrets.toml [ironbeam])
    [ironbeam.commission_per_contract]  # all-in cost per contract per side, by root
    default = 0.0                       # (Ironbeam's fills carry no commission)

    [ironbeam.roles]
    trader    = 30
    dashboard = 80

    [alpaca]                            # backend = "alpaca"
    environment = "paper"               # "paper" or "live": which endpoint (the keys
                                        # in secrets.toml [alpaca] are issued for one)
    quote_feed  = "iex"                 # quotes and watched ticks: iex, sip or delayed_sip
    bars_feed   = "iex"                 # bars: iex or sip (no delayed_sip bars at Alpaca)

    [alpaca.roles]
    trader    = 30
    dashboard = 80

The same file is read by the daemon and by its clients (broker-mcp, the
dashboard API), so the address is written once. A backend section is passed
whole to that backend; [broker] keys are checked here.
"""

import os
import tomllib

CONFIG_PATH = os.path.expanduser("~/.config/aitrader/broker.toml")

BROKER_DEFAULTS = {
    "backend": "ibkr",
    "data_backend": "",
    "listen": "127.0.0.1:2498",
    "state_dir": "~/.local/state/aitrader/broker",
    "bars_db": "~/.local/share/aitrader/bars.db",
    "wake_floor_seconds": 5.0,
}

BACKEND_DEFAULTS = {
    "ibkr": {"host": "127.0.0.1", "port": 4002, "jts_ini": "~/Jts/jts.ini", "market_data_type": 4,
             "crypto_exchange": "PAXOS", "roles": {"trader": 30, "dashboard": 80}},
    "tradestation": {"environment": "sim", "accounts": [], "roles": {"trader": 30, "dashboard": 80}},
    "ironbeam": {"environment": "demo", "accounts": [], "commission_per_contract": {},
                 "roles": {"trader": 30, "dashboard": 80}},
    "alpaca": {"environment": "paper", "quote_feed": "iex", "bars_feed": "iex",
               "roles": {"trader": 30, "dashboard": 80}},
}


def load(path=CONFIG_PATH):
    data = {}
    if os.path.exists(path):
        with open(path, "rb") as f:
            data = tomllib.load(f)
    broker = dict(BROKER_DEFAULTS)
    section = data.get("broker") or {}
    unknown = set(section) - set(BROKER_DEFAULTS)
    if unknown:
        raise ValueError(f"{path} [broker]: unknown keys {sorted(unknown)}")
    broker.update(section)
    broker["state_dir"] = os.path.expanduser(broker["state_dir"])
    broker["bars_db"] = os.path.expanduser(broker["bars_db"])
    broker["wake_floor_seconds"] = float(broker["wake_floor_seconds"])
    if broker["wake_floor_seconds"] < 0:
        raise ValueError(f"{path} [broker]: wake_floor_seconds must be >= 0")
    out = {"broker": broker, "backend": backend_section(data, broker["backend"]), "data": None}
    source = broker["data_backend"]
    if source and source != broker["backend"]:
        out["data"] = {**backend_section(data, source), "data_only": True}
        missing = set(out["backend"].get("roles") or {}) - set(out["data"].get("roles") or {})
        if missing:
            raise ValueError(f"{path} [{source}.roles]: no {sorted(missing)}, which [{broker['backend']}.roles] "
                             f"has; a role reads its market data on its own connection")
    return out


def backend_section(data, name):
    backend = dict(BACKEND_DEFAULTS.get(name, {}))
    backend.update(data.get(name) or {})
    if "jts_ini" in backend:
        backend["jts_ini"] = os.path.expanduser(backend["jts_ini"])
    return backend


def absent(table, path=None):
    """Why broker.toml gave no [table]: the file is missing, or the table is.

    A missing file reads as an empty one (the daemon runs on its defaults), so
    a refusal for want of a table must say which: a missing file is a home not
    mounted or not written, a missing table is the instance's config."""
    path = path or CONFIG_PATH
    if not os.path.exists(path):
        return f"{path} does not exist"
    return f"{path} has no [{table}] table"


def listen_address(cfg):
    host, _, port = cfg["broker"]["listen"].rpartition(":")
    return host or "127.0.0.1", int(port)


def base_url(cfg):
    host, port = listen_address(cfg)
    return f"http://{host}:{port}"


def db_path(cfg):
    return os.path.join(cfg["broker"]["state_dir"], "broker.db")


def bars_path(cfg):
    """bars.db: the market's bars, apart from the account's broker.db."""
    return cfg["broker"]["bars_db"]
