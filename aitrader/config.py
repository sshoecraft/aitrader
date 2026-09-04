"""Configuration — XDG defaults, overridable via settings.toml. NO env vars.

aitrader is NOT configured through environment variables. Every setting has a
default following the XDG base-directory layout, and ANY of them can be
overridden in the config file:

    ~/.config/aitrader/settings.toml

That config-file path is the one fixed location (it's where the overrides live,
so it can't itself be overridden by them). Secrets (IBKR connection) stay in a
separate ~/.config/aitrader/secrets.toml — config here is non-secret.

Every process (harness + each MCP server) loads this independently at startup,
so they all agree without anything being passed between them. Change a value,
restart the service.

Example settings.toml (all keys optional — shown values are the defaults):

    # data_dir  = "~/.local/share/aitrader"
    # state_dir = "~/.local/state/aitrader"
    wake_floor_seconds = 5          # cadence fuse: shortest wake the scheduler allows
    allow_live         = false      # paper-only fuse; true is REFUSED unless you mean it
    # portd_name       = "alpaca"   # portd route name; default "<unix-user>-aitrader"

The MODEL is NOT here — it's a Claude-session setting in the ccloop run dir's
.claude/settings.json (the runtime is ccloop, see CLAUDE.md).
"""

__version__ = "0.4.0"

import getpass
import os
import socket
import tomllib
from functools import lru_cache

HOME = os.path.expanduser("~")

# Fixed: the config directory and the settings file within it. Everything else
# defaults relative to XDG and may be overridden inside settings.toml.
CONFIG_DIR = os.path.join(HOME, ".config", "aitrader")
SETTINGS_PATH = os.path.join(CONFIG_DIR, "settings.toml")

# NOTE: model + the claude binary are NOT configured here — the runtime is
# ccloop, and those are Claude-session concerns (the run dir's
# .claude/settings.json sets the model; ccloop owns the claude binary). This
# file configures only the aitrader runtime the MCP servers read.
DEFAULTS = {
    "data_dir": os.path.join(HOME, ".local", "share", "aitrader"),
    "state_dir": os.path.join(HOME, ".local", "state", "aitrader"),
    # File logging for the long-running processes (<state_dir>/logs).
    # WARNING keeps it a record of what went wrong rather than a
    # transcript; widen it when diagnosing. Flat key, so it shows up in
    # the dashboard's General settings with no UI work.
    "log_level": "WARNING",
    "wake_floor_seconds": 5.0,
    "allow_live": False,
    # EXECUTION broker backend: "ibkr" (default), "alpaca", or "myse". Selects
    # where orders/positions/account live. Mirrors /src/trader's `broker` setting.
    "broker": "ibkr",
    # Optional market-DATA broker (separate from execution). None -> the
    # execution broker serves data too. "alpaca" -> route the data_broker_types'
    # bars/snapshots to Alpaca (better pre-market + full-tape coverage). Mirrors
    # /src/trader's broker + data_broker split.
    "data_broker": None,
    # Which asset types' market data the data_broker serves; the rest stay on
    # IBKR. Alpaca only covers stock + crypto (no forex/futures).
    "data_broker_types": ["stock", "crypto"],
    # Alpaca stock data feed: "sip" (full consolidated tape), "iex" (real-time
    # but only IEX's ~4% of volume), or "delayed_sip" (full tape, 15 min stale).
    # Default SIP — this account is on Algo Trader Plus, where SIP is real-time
    # AND consolidated, so it dominates the other two on both axes. Verified
    # 2026-07-27: AAPL prior-session volume 47.7M (sip) vs 1.77M (iex), sip
    # latest-trade age 0.0 min vs delayed_sip's 15.0 min. On a free/basic plan
    # SIP snapshots 403 and SIP bars go ~15 min stale — use "iex" there. Confirm
    # with tests/feed_entitlement.py, which defeats the silent-fallback mode
    # where feed=sip returns IEX's numbers instead of erroring.
    "alpaca_data_feed": "sip",
    # Feed for the WHOLE-TAPE survey CSVs only. Also "sip" now: real-time SIP is
    # strictly better than delayed_sip (same 100% of volume, none of the 15-min
    # lag), which also retires the delayed_sip trap where dailyBar did not roll
    # to today until ~15 min into the session. Kept as its own knob so a plan
    # downgrade can put breadth back on delayed_sip without touching live quotes.
    "alpaca_survey_feed": "sip",
    # explicit path overrides; "" -> derived from data_dir/state_dir/CONFIG_DIR
    "secrets_path": "",
    "journal_db": "",
    "memory_db": "",
    "cycles_db": "",
    "universe_db": "",
    "prompts_dir": "",
    "run_dir": "",
    # ccloop invocation. criteria + task are the two ccloop positional args (text
    # in settings.toml). ccloop_cutoff = relay cutoff in thousands of tokens.
    "criteria": "",
    "task": "",
    "ccloop_cutoff": 500,
    # dashboard API server (UI backend). Default product port block is 2499 (api)
    # + 2500 (ui) — low + memorable, and out of the contended 7000-9000 range that
    # other dev tooling grabs. ui_port is its OWN DEFAULTS key, NOT derived as
    # api_port+1: a hidden +1 coupling is fragile (one stray service on api_port+1
    # silently breaks the UI), so both ports are explicit.
    "api_host": "0.0.0.0",
    "api_port": 2499,
    "ui_port": 2500,
    # portd registration name (Caddy dynamic-port plugin). The UI registers under
    # this name (public path /<portd_name>/) and the API under "<portd_name>-api".
    # MUST be unique per stack on a shared host: portd is keyed by name, so two
    # instances sharing a name make the second's allocate() overwrite the first's
    # route. Empty ("") -> auto-derive "<unix-user>-aitrader" (see portd_name
    # property), which is collision-proof since the OS guarantees one running
    # user per name. Set explicitly for a descriptive path (e.g. "aitrader-alpaca").
    "portd_name": "",
    # ── Daily report (aitrader-report + its systemd timer) ──────────────────
    # report_email_to: recipient of the EOD report email (empty -> the report
    # timer runs but sends nothing; run `aitrader-report --no-email` to see it).
    # report_email_from: envelope/From address (empty -> "aitrader@<hostname>").
    # report_name: instance label in report subjects/headers (empty -> the unix
    # user, e.g. "atrader" vs "itrader") so multiple stacks on one host are distinct.
    # ── audit (bin/aitrader-audit) ────────────────────────────────────────
    # The auditor is an AGENTIC Claude Code run: it reads files, greps the
    # source, queries the sqlite stores and calls the MCP servers, because that
    # investigative reach IS the product. Which binary runs it is a setting:
    # "claude" uses the subscription, "/usr/local/bin/clyde" points the same
    # Claude Code at the local model instead.
    "audit_claude_bin": "claude",
    # Passed as --model only when non-empty. Leave empty for clyde, which pins
    # --model opus to its own served slot.
    "audit_model": "",
    "audit_timeout_seconds": 3600,
    # Falls back to report_email_to when empty.
    "audit_email_to": "",
    "report_email_to": "",
    "report_email_from": "",
    "report_name": "",
}


def _expand(p):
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

    def _get(self, key):
        val = self.data.get(key)
        return val if val not in (None, "") else DEFAULTS.get(key)

    # ── base dirs ───────────────────────────────────────────────────────
    @property
    def config_dir(self):
        return CONFIG_DIR

    @property
    def data_dir(self):
        return _expand(self._get("data_dir"))

    @property
    def state_dir(self):
        return _expand(self._get("state_dir"))

    @property
    def log_dir(self):
        return os.path.join(self.state_dir, "logs")

    # ── derived file paths (explicit override else derived) ─────────────
    @property
    def secrets_path(self):
        return _expand(self.data.get("secrets_path")) or os.path.join(CONFIG_DIR, "secrets.toml")

    @property
    def journal_db(self):
        return _expand(self.data.get("journal_db")) or os.path.join(self.state_dir, "journal.db")

    @property
    def memory_db(self):
        # The settled-record store (episodes, decisions, lessons, intentions).
        # Deliberately a SEPARATE file from journal.db: it is rebuildable by
        # replay from journal.db's transactions, so dropping it never risks the
        # diary, and the reconciler timer never writes to a database the journal
        # MCP and the dashboard API hold open.
        return _expand(self.data.get("memory_db")) or os.path.join(self.state_dir, "memory.db")

    @property
    def cycles_db(self):
        # The mechanical cycle ledger (what the tools actually did, per wake).
        # Separate file for the same reasons as memory_db: it is rebuildable by
        # re-reading the session transcripts, and its timer never writes to a
        # database the journal MCP and the dashboard API hold open.
        return _expand(self.data.get("cycles_db")) or os.path.join(self.state_dir, "cycles.db")

    @property
    def universe_db(self):
        # Multi-horizon facts per symbol, recomputed daily from adjusted bars.
        # A derived CACHE: droppable and rebuildable from the broker at any time,
        # so it never belongs in journal.db.
        return _expand(self.data.get("universe_db")) or os.path.join(self.state_dir, "universe.db")

    @property
    def harness_state(self):
        return os.path.join(self.state_dir, "harness.json")

    @property
    def api_port_file(self):
        # The port the running API actually bound, written by aitrader-api at
        # startup. Out-of-process readers (the snapshot recorder timer) read
        # this instead of api_port so they reach the API regardless of portd
        # dynamic allocation (see portd_name / api.py).
        return os.path.join(self.state_dir, "api_port")

    @property
    def prompts_dir(self):
        return _expand(self.data.get("prompts_dir")) or os.path.join(self.data_dir, "prompts")

    @property
    def run_dir(self):
        # The ccloop run dir: holds CLAUDE.md, .claude/settings.json,
        # criteria.md, task.md. The `aitrader` launcher chdirs here. (MCP
        # servers live at user scope in ~/.claude.json, not in the run dir.)
        return _expand(self.data.get("run_dir")) or os.path.join(self.data_dir, "run")

    # ── scalars ─────────────────────────────────────────────────────────
    @property
    def wake_floor_seconds(self):
        return float(self._get("wake_floor_seconds"))

    @property
    def allow_live(self):
        return bool(self._get("allow_live"))

    @property
    def broker(self):
        # Execution backend: "ibkr" | "alpaca" | "myse".
        return self._get("broker")

    @property
    def data_broker(self):
        # None -> the execution broker serves market data too. "alpaca" -> route
        # data for data_broker_types to Alpaca regardless of the execution broker.
        return self.data.get("data_broker") or DEFAULTS.get("data_broker")

    @property
    def data_broker_types(self):
        # Asset types whose market data the data_broker serves (rest -> IBKR).
        val = self.data.get("data_broker_types")
        return list(val) if val else list(DEFAULTS.get("data_broker_types"))

    @property
    def alpaca_data_feed(self):
        # "sip" (full tape, real-time on a SIP-entitled plan) | "iex" | "delayed_sip".
        return (self.data.get("alpaca_data_feed")
                or DEFAULTS.get("alpaca_data_feed"))

    @property
    def alpaca_survey_feed(self):
        # Feed for the whole-tape survey CSVs: "sip" | "delayed_sip" | "iex".
        return (self.data.get("alpaca_survey_feed")
                or DEFAULTS.get("alpaca_survey_feed"))

    @property
    def criteria(self):
        # ccloop's first arg — the never-completing success criteria.
        return self.data.get("criteria") or ""

    @property
    def task(self):
        # ccloop's second arg — the initial task / wake instructions.
        return self.data.get("task") or ""

    @property
    def ccloop_cutoff(self):
        # ccloop --cutoff=N (relay cutoff in thousands of tokens).
        return int(self._get("ccloop_cutoff"))

    @property
    def api_host(self):
        return self._get("api_host")

    @property
    def api_port(self):
        return int(self._get("api_port"))

    @property
    def ui_port(self):
        return int(self._get("ui_port"))

    @property
    def portd_name(self):
        """portd registration name for this stack. An explicit settings.toml
        value wins; otherwise derive "<unix-user>-aitrader" so each Unix user's
        instance is unique on a shared host with zero config. portd is keyed by
        name, so two stacks sharing a name make the second's allocate() clobber
        the first's route — username is collision-proof (one running user per
        name). The API registers under "<portd_name>-api" (see api.py / bin)."""
        val = self.data.get("portd_name")
        return val if val else f"{getpass.getuser()}-aitrader"

    # ── weekly audit ────────────────────────────────────────────────────
    @property
    def audit_claude_bin(self):
        """Which Claude Code binary runs the auditor. "claude" uses the
        subscription; "/usr/local/bin/clyde" points the same Claude Code at the
        local model. Validated before exec — a typo fails with the resolved
        path rather than somewhere far from the cause."""
        return self._get("audit_claude_bin")

    @property
    def audit_model(self):
        """Passed as --model only when non-empty. Leave empty for clyde, which
        pins --model opus to its own served slot."""
        return self._get("audit_model")

    @property
    def audit_timeout_seconds(self):
        return int(self._get("audit_timeout_seconds") or 3600)

    @property
    def audit_email_to(self):
        """Recipient of the weekly audit. Empty -> falls back to
        report_email_to; empty there too -> the audit renders but sends
        nothing."""
        return self._get("audit_email_to")

    # ── daily report ────────────────────────────────────────────────────
    @property
    def report_email_to(self):
        """Recipient of the EOD report email. Empty -> the timer runs but the
        report sends nothing (aitrader-report --no-email still prints it)."""
        return self._get("report_email_to")

    @property
    def report_email_from(self):
        """From/envelope address for the report email. Empty -> derive
        "aitrader@<hostname>" so postfix has a plausible sender."""
        val = self.data.get("report_email_from")
        return val if val else f"aitrader@{socket.gethostname()}"

    @property
    def report_name(self):
        """Instance label for report subjects/headers, distinguishing multiple
        stacks on one host (e.g. "atrader" vs "itrader"). Empty -> the unix user,
        which is already per-instance and needs no config."""
        val = self.data.get("report_name")
        return val if val else getpass.getuser()


@lru_cache(maxsize=1)
def settings():
    """The process-wide settings, loaded once from SETTINGS_PATH."""
    return Settings()
