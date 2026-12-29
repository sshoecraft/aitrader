"""aitrader — infrastructure for a persistent autonomous AI trader.

This package contains ZERO trading logic. It is plumbing only:
  aitrader.broker     the broker daemon (any backend, config-selected), its
                      database, and the thin stdio MCP server the trader uses
                      (broker tools, market hours, the clock, blocking waits)
  aitrader.control    the control plane: holds the tasks the agent wrote and
                      sends each task's order exactly as written when its
                      conditions hold; it may withhold and say why, and never
                      substitutes (docs/control.md)
  aitrader.api        the dashboard backend (reads the broker's database)
  aitrader.watchdog   texts and emails the owner when the stack stops answering
Every decision (what to trade, when, how much, when to exit) is made by the AI
agent through reasoning — never by code in this package.
"""

# THE version. pyproject.toml reads it from here at build time, so this is the
# only place a release is revved. Keep it a plain string literal: setuptools
# finds it by parsing this file, not by importing the package.
__version__ = "2.34.22"
