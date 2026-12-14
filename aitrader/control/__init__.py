"""The control plane: it carries out tasks the trader wrote.

The trader (the model) makes every decision and writes each one down as a
task through the `control` MCP tools: the contract, the conditions, the exact
order, the exits. This package tests each task's conditions on every tick and,
when they hold, sends the task's order exactly as written. It decides nothing.

The test for every line here: could it ever produce a different action than
the one the trader wrote? It may withhold (a condition it cannot evaluate, the
broker's refusal, the task's own expiry) and it says so every time. It never
substitutes: no default stop, size or price, no choice between tasks, no
retry at a price the trader did not give.

  conditions   the `fact op value` terms a task tests; three-valued
  facts        what is known of each instrument, from the broker's ticks
  tools        the tool surface, defined once (the MCP shim and the service)
  tasks        a task's validation and its record
  store        control.db: tasks and reports
  plane        the control thread: the one writer of task state
  service      aitrader-control: the long-lived process (HTTP + the thread)
  mcp_server   control-mcp: the stdio shim a Claude session talks to

It reaches the broker only through the broker daemon's HTTP surface
(aitrader.broker.client), so it is the same on every backend. See
docs/control.md.
"""


class ControlError(Exception):
    """A task or a call the control plane refuses; the message is the reason
    the trader reads."""
