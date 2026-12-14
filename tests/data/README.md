# tests/data

Recordings of real market data, replayed by the offline tests. Nothing here
is written by hand or generated.

- `ticks-*.jsonl`: the broker daemon's push stream (`GET /stream`) as
  `tests/control_record.py` wrote it: one JSON event a line, the first line
  saying when, from which backend, and which instrument id is which symbol.
  `tests/control_offline.py` replays them through the control plane's
  condition and fact code.
