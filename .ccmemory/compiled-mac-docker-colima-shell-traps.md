---
name: compiled-mac-docker-colima-shell-traps
description: Mac deploy traps: wrong docker context (colima vs colima-ib), /src NFS empty mounts, failed build then up -d on old image, zsh no word-split
metadata:
  type: project
tags: [compiled, trap, docker, colima, mac, zsh, deploy]
---

Shared topic: running the trading stack's docker/compose work from the Mac Bash tool (zsh, Colima VM, NFS `/src`). See also [[compiled-docker-trader-build-and-home-traps]].

## Docker context
`trap-mac-docker-default-context-is-not-the-trading-stack`
- Default docker context is `colima` (`docker context show`). The trading stack (aitrader-*, smallcaps-*, anything from `~/trading/docker-compose.yml`) runs in Colima profile `ib`, context **`colima-ib`**.
- Incident (2026-11-28): asked whether warrior still held anything, `docker ps -a ... | grep -i warrior` with no context returned nothing and the owner was told no warrior container existed. It did: exited two weeks earlier, two images (3.5 GB). Wrong VM; the grep hid that the listing held none of the stack's containers.
- Apply: every stack command uses `docker --context colima-ib ...` (or `DOCKER_CONTEXT=colima-ib`). Before reporting a container/image absent, check the listing shows the known-running smallcaps and aitrader services; if not it is the wrong context. Never pipe an existence check straight into `grep`; read the unfiltered listing first.

## /src is NFS, invisible to the Colima VM
`trap-colima-vm-does-not-see-src-nfs-bind-mounts-arrive-empty`
- Context `colima-ib` does not see `/src` (NFS on the Mac; `~/src` resolves to it). Bind mounts arrive EMPTY with no error: `docker --context colima-ib run -v /src/aitrader:/src:ro aitrader:latest python3 /src/tests/x.py` -> "can't open file '/src/tests/x.py'". Same for `-v ~/src/aitrader:...` and `-v /System/Volumes/Data/src/aitrader:...` (all three checked 2026-11-27).
- Older test docstrings (`tests/ironbeam_offline.py`, `tests/ironbeam_live_readonly.py`) still show `-v ~/src/aitrader:/src:ro`; that works on clyde, not here.
- Apply: `bash scripts/run-in-image tests/<script>.py [args]`. It tars `aitrader/` and `tests/` to the container's stdin, unpacks under `/tmp/src`, host network (loopback reaches a broker daemon, LAN reaches the Gateway). Consequences: script cannot read stdin; only `aitrader/` and `tests/` exist there, so `tests/version_consistency.py` (needs `pyproject.toml`, `CHANGELOG.md`) runs on the host via `python3 tests/version_consistency.py`; output files die with the container, so write to stdout and redirect on the host (as `tests/control_record.py > tests/data/ticks-<date>.jsonl`); extra `docker run` args go in `AITRADER_RUN_ARGS` (e.g. a home mount under `/Users/steve/...`, which the VM sees).
- `scripts/ui-typecheck` does the same for `ui/` in a `node:22-slim` container (tree has no `node_modules`).
- NFS writes leave `._*` AppleDouble sidecars that break `docker compose build`; `python3 scripts/clean-appledouble --delete` removes them.

## Failed build then `up -d` recreates on the old image
`trap-failed-image-build-then-compose-up-recreates-on-old-image` (seen 2026-11-30, smallcaps 2.13.0 deploy, session d0804f7c)
- `scripts/clean-appledouble` is **Python**: `python3 scripts/clean-appledouble --delete`. `bash scripts/clean-appledouble` is a syntax error and removes nothing.
- With `._*` sidecars present, `docker compose build` fails: `failed to xattr /System/Volumes/Data/src/aitrader/._CHANGELOG.md: operation not permitted`.
- `set -e` does not stop a chain whose failing step is piped into `tail` (pipe status is tail's). The next `compose up -d --no-deps ...` then recreates every named container from the already-tagged OLD image, and the trader restarts for nothing.
- Apply: build as its own step, capture exit status without a pipe, check the image version (`docker run --rm --entrypoint python3 <image> -c 'import aitrader;print(aitrader.__version__)'`), only then `up -d`. Verify each container's version afterwards.

## zsh does not word-split variables
`trap-zsh-command-in-variable-not-word-split` (2026-11-23, Mac)
- Tried `C="docker --context colima-ib compose -f $HOME/trading/docker-compose.yml"` then `$C stop ...`, `$C build ...`, `$C up -d ...`. The Bash tool's shell is zsh, which does not word-split an unquoted variable; every `$C ...` failed with `no such file or directory: docker --context ...`.
- `set -e` did not stop the script because each failing command was piped into `grep`. The stack was never stopped, yet the later edits went through: `fills.json` was edited while the broker ran; the broker holds that state in memory and would have overwritten the edit on its next save.
- Apply: write commands out in full; if one must be stored use a zsh array (`C=(docker --context colima-ib compose -f ...)`, `"${C[@]}" stop ...`) or `${=C}`. Before editing a file a service holds open, confirm in the same script that `docker ps -a` shows it Exited and abort if not. Never pipe a must-abort step into `grep`.
