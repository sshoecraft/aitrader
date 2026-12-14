---
name: compiled-docker-trader-build-and-home-traps
description: Assorted docker/trader traps: Mac NFS AppleDouble ._ files break colima docker build; hand edits in trader home do not travel to other machines.
metadata:
  type: project
tags: [compiled, trap, docker, mac, nfs, agent-run, trader-home]
---

Assorted group (no single topic): two docker/trader-deployment traps.

## Mac NFS AppleDouble files break docker build
Source: `trap-mac-nfs-appledouble-files-break-docker-build`
- Each file the Mac writes on the NFS tree (Edit/Write tools, py_compile's __pycache__) gets a 4 KB `._<name>` AppleDouble sidecar next to it.
- `docker compose build aitrader-broker` on the Mac (context colima-ib) then fails in BuildKit's sender: `failed to xattr /System/Volumes/Data/src/aitrader/._CHANGELOG.md: operation not permitted`.
- `.dockerignore` already has `**/._*`, but that does not stop it. It failed first on root-level files during "transferring dockerfile", then on `aitrader/.___init__.py` during the context copy.
- Fix: before building, list them with `find . -name '._*' -not -path './ui/node_modules/*' -not -path './.git/*'` and remove the ones the session created, each by name (no glob rm). The build then proceeds.
- The `.ccmemory/._*` files were left in place and the build still passed; `.ccmemory` is excluded from the context.
- Seen building 2.3.0 on 2026-10-30. Related: `aitrader-mac-deployment-frozen-clyde-is-live`.

## Hand edits in the trader home do not travel
Source: `trap-trader-home-hand-edits-do-not-travel`
- The trader's home (`~/aitrader` -> `/home/aitrader`) is a host mount, so nothing in the image reaches it and anything written into it by hand stays on that one machine.
- What bit us (2026-10-29): the `claudeMdExcludes` entry that keeps ccenv's global coding rules (`~/.claude/CLAUDE.md`, written by ccenv's installer on every start) out of the trader was a hand edit in the Mac's `~/aitrader/.claude/settings.json`. `docs/docker.md` and the CHANGELOG described it as if the image did it. clyde's fresh home had no exclude; its first trader session would have loaded the owner's coding rules. `--system-prompt-file` does NOT stop CLAUDE.md files loading.
- Fixed in 2.0.0: `docker/agent-run` merges the exclude into `$HOME/.claude/settings.json` every start, after the ccenv install.
- How to apply: when a trader-home setting matters, make `agent-run` (or the image) write it, and check a new home for it rather than trusting the docs. Before claiming the image does something, read `agent-run`/Dockerfile, not docs.
