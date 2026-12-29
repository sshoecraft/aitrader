"""The traders' memory of what happened (docs/memory.md).

    config.py      the [memory] table of broker.toml
    facts.py       the text of each memory, from the instance's own records
    writer.py      reads broker.db and control.db from cursors; writes events,
                   closed trades, outcomes and the running record per root
    fills.py       the trader's fills, and those that closed its positions for it
    transcript.py  reads a Claude Code transcript: what the trader saw, said
                   and called
    service.py     aitrader-memory: the one process that opens the store
    hook.py        aitrader-memory-hook: what Claude Code runs; one HTTP call

Nothing here decides anything, and nothing the trader wrote is stored.
"""
