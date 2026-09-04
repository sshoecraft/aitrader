"""File logging for the long-running processes.

Why this exists. The package installed **no logging handler at all** — no
`basicConfig`, no `FileHandler`, nothing. The MCP servers run as stdio
subprocesses of Claude Code under tmux, so their stderr goes to a socket nobody
reads, and there is no systemd unit whose journal would catch it. The state log
directory was empty.

The cost was concrete. On 2026-09-04 three protective stops on a futures
position came back `validationerror` with no reason. ib_async had logged IBKR's
actual warning — `wrapper.py` emits "IBKR API validation warning: {trade}" — and
it went nowhere. The one piece of evidence that would have identified the cause
in minutes did not exist, and the position had to be closed rather than
protected.

Deliberately quiet by default: WARNING and above, so this is a record of things
that went wrong rather than a transcript of everything that happened. Set
`log_level` in settings.toml to widen it.

Never fatal. A process that cannot open its log file still runs — losing the log
is bad, refusing to trade because of it is worse.
"""

import logging
import logging.handlers
import os

MAX_BYTES = 5 * 1024 * 1024
BACKUPS = 3
FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"

# ib_async logs IBKR's own order warnings and errors here — the messages that
# were missing when a rejected-looking stop had no stated reason.
ALWAYS_CAPTURE = ("ib_async", "aitrader")


def log_dir():
    """`<state_dir>/logs`, resolved through settings so it follows the config."""
    from aitrader.config import settings
    return os.path.join(settings().state_dir, "logs")


def setup(name, level=None):
    """Attach a rotating file handler for `name`.log. Idempotent per process.

    `name` is the process, not the module — "broker-mcp", "api", "audit" — so
    each long-running component gets its own file and they do not interleave.
    """
    root = logging.getLogger()
    marker = f"aitrader-file-log:{name}"
    if any(getattr(h, "aitrader_marker", None) == marker for h in root.handlers):
        return None

    if level is None:
        try:
            from aitrader.config import settings
            level = getattr(settings(), "log_level", None) or "WARNING"
        except Exception:
            level = "WARNING"
    level = getattr(logging, str(level).upper(), logging.WARNING)

    try:
        directory = log_dir()
        os.makedirs(directory, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            os.path.join(directory, f"{name}.log"),
            maxBytes=MAX_BYTES, backupCount=BACKUPS,
        )
    except Exception:
        # No log is survivable; refusing to start is not.
        return None

    handler.setFormatter(logging.Formatter(FORMAT))
    handler.setLevel(level)
    handler.aitrader_marker = marker
    root.addHandler(handler)
    root.setLevel(min(root.level or logging.WARNING, level)
                  if root.level else level)

    for logger_name in ALWAYS_CAPTURE:
        logging.getLogger(logger_name).setLevel(level)

    logging.getLogger(__name__).warning(
        "logging to %s at %s", handler.baseFilename, logging.getLevelName(level))
    return handler
