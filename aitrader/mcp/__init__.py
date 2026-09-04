"""MCP infrastructure servers for aitrader.

Three stdio servers, each pure infrastructure (ZERO trading logic):
    broker_server     exec + market data + broker time facts (owns its connection)
    scheduler_server  blocking waits over the broker's time facts
    journal_server    the agent's durable notebook + reconciliation records
"""

import importlib.metadata
import importlib.util

# All three servers are built on FastMCP, which the MCP SDK's 2.0.0 REMOVED
# (mcp.server.fastmcp.FastMCP -> mcp.server.mcpserver.MCPServer). An unpinned
# upgrade therefore kills every aitrader tool at once and the agent comes up
# with no broker, no scheduler and no journal — a state whose only symptom is a
# bare ModuleNotFoundError three frames into a server module, and which the
# harness reports as "Connection closed". pyproject pins mcp<2; this says so out
# loud when something installs a 2.x anyway.
if importlib.util.find_spec("mcp.server.fastmcp") is None:
    try:
        found = importlib.metadata.version("mcp")
    except importlib.metadata.PackageNotFoundError:
        found = "not installed"
    raise ImportError(
        f"aitrader's MCP servers need the MCP SDK below 2.0 (found {found}): "
        "2.0 removed mcp.server.fastmcp. Fix with "
        "pip install --user --break-system-packages 'mcp<2', or re-run "
        "./install.sh with the pinned dependency."
    )
