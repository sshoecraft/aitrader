---
name: trap-tmux-send-keys-text-and-enter-is-a-paste
description: Typing into a Claude Code TUI via tmux: text+Enter in one send-keys is a paste (Enter becomes newline). Send text, pause, Enter alone.
metadata:
  type: project
tags: [trap, claude-code, tmux, hooks, probe]
---

`tmux send-keys -t S "some text" Enter` delivers the text and the Enter as one burst; Claude Code's TUI treats it as a paste, so the Enter becomes a newline in the input box and nothing is submitted.

Cost, 2026-12-14: a hook probe concluded that a line the owner types while the trader sleeps in a blocking MCP wait "never fires UserPromptSubmit and never reaches the model", which shaped the aimemory design question about capturing the owner's words. Re-measured on Claude Code 2.1.332 with `send-keys -l "text"`, a 1.5 s pause, then `send-keys Enter` alone: the line showed "Queued" and UserPromptSubmit fired at once with the text, mid-wait.

**How to apply:** any probe that simulates a person typing into a Claude Code TUI sends the text with `-l`, sleeps ~1 s, then sends Enter by itself. Check the screen for "Queued" before drawing a conclusion. Documented in `tests/hook_events_probe.py`'s docstring. Related: [[compiled-sleep-wake-liveness-bugs]].
