"""The broker: one daemon that owns every backend connection, for any backend.

  aitrader-broker   the daemon (daemon.py): connections, the broker database,
                    recording, the action stream, account-id scrubbing
  broker-mcp        the thin stdio MCP server the trader registers as `broker`
                    (mcp_server.py); it forwards each tool call to the daemon
  client.py         the one client of the daemon's HTTP API, used by
                    broker-mcp and by the dashboard API

See docs/broker.md.
"""


class BrokerError(Exception):
    """A request the broker refused or could not complete. The message is
    what the caller is shown."""


class ConnectionInUse(Exception):
    """A backend refused one of the daemon's connections because another
    program holds it (IBKR: the client id). The daemon does not start."""
