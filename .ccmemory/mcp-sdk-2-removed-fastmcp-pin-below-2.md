---
name: mcp-sdk-2-removed-fastmcp-pin-below-2
description: 1.57.3: MCP SDK 2.0.0 removed mcp.server.fastmcp — a plain ./install.sh killed all 3 aitrader servers ("Connection closed"); pyproject now pins mcp<2.
metadata:
  type: project
tags: [mcp, install, dependencies, outage, fastmcp]
---

# MCP SDK 2.0.0 removed FastMCP — pin `mcp<2` (1.57.3)

**Symptom (atrader, 2026-08-07, after a routine `./install.sh`):**

```
broker:    ✘ Failed to connect — -32000: MCP error -32000: Connection closed
scheduler: ✘ Failed to connect — -32000: MCP error -32000: Connection closed
journal:   ✘ Failed to connect — -32000: MCP error -32000: Connection closed
```

`clyde mcp list` / `claude mcp list` says nothing but "Connection closed". Run
the binary by hand to get the truth — this is the general debugging move for any
MCP that won't connect:

```
sudo -u atrader /home/atrader/.local/bin/aitrader-broker-mcp < /dev/null
  from mcp.server.fastmcp import FastMCP
  ModuleNotFoundError: No module named 'mcp.server.fastmcp'
```

**Cause.** MCP SDK **2.0.0** removed `mcp.server.fastmcp`: `FastMCP` became
`mcp.server.mcpserver.MCPServer`, **no compatibility alias**. Our dep was
`mcp>=1.2.0` (no upper bound) and `install.sh` uses
`--user --break-system-packages --force-reinstall`, so the first install after
2.0.0 shipped pulled it in. All three aitrader servers are FastMCP → all three
die at import. The 2.0 layout is recognizable: `mcp/server/` gains `mcpserver/`,
`apps.py`, `caching.py`, `connection.py`, `_otel.py`.

Worst-shaped failure the runtime has: the agent still LAUNCHES and comes up with
NO broker, NO scheduler, NO journal.

**Fix (1.57.3).** `pyproject.toml` → `mcp>=1.2.0,<2`. `aitrader/mcp/__init__.py`
checks `importlib.util.find_spec("mcp.server.fastmcp")` at import and raises an
ImportError naming the installed version and the fix — one place, all three
servers. Lifting the cap = porting all three servers to the 2.0 API.

**Recovery on a node already carrying 2.0.0:** re-run `./install.sh` (the pin
downgrades under `--force-reinstall`), or
`pip install --user --break-system-packages 'mcp<2'`.

**Version drift across nodes:** atrader got 2.0.0; itrader was still on 1.28.1
and unaffected *until its next install*. Check with
`ls -d ~/.local/lib/python3.12/site-packages/mcp-*.dist-info`.

**Standing lesson:** an unpinned major on a dep the whole tool surface is built
on is a silent outage waiting for the next install. Same class as
[[aitrader-ibkr-extra-ib-async]].
