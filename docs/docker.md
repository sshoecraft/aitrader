# docker — aitrader as a container image (`Dockerfile`, `docker/`)

## What it is

The base image, `aitrader-base`, built from this tree: every component and
the trader's runtime. Each app builds its own image `FROM` it
(`/src/smallcaps` → `smallcaps:latest`, `/src/futures` → `aitrader:latest`),
adding its report and its prompt, and each app's `compose.yml` runs these
services from its own image (`docs/packaging.md`):

| Service | Command | What it is |
|---|---|---|
| `aitrader-broker` | `aitrader-broker` | the broker daemon: every Gateway connection, `broker.db` (see `docs/broker.md`) |
| `aitrader-api` | `aitrader-api` | dashboard backend, read-only views of `broker.db` (see `docs/api.md`) |
| `aitrader-ui` | `aitrader-ui-run` | dashboard static files and `/config.js` |
| `aitrader` | `tmux new-session -s aitrader aitrader-run` | the trader: Claude Code under ccloop |
| `aitrader-watchdog` | `aitrader-watchdog` | texts and emails the owner when the broker, IBKR, the API or the control plane stops answering (see `docs/watchdog.md`) |
| `aitrader-control` | `aitrader-control` | the control plane: the tasks the trader wrote and the thread that executes them (see `docs/control.md`). Only in an instance whose `broker.toml` has a `[control]` table |
| `aitrader-memory` | `aitrader-memory` | the trader's memory of what happened, put in front of it by its hooks (see `docs/memory.md`). Only in an instance whose `broker.toml` has a `[memory]` table |

## More than one instance

An instance is one home and one set of these services. Two instances share
the Dockerfile and nothing else: each has its own trader, prompt, broker
daemon, `broker.db`, dashboard and (where configured) control plane. The
futures trader's home is `~/aitrader`; the small-cap trader's is `~/smallcaps`.

Each instance has **its own image tag** (`aitrader:latest`,
`smallcaps:latest`), built by its own app project on the base. With one tag
for both, a build made for either instance would be the other's next version
too: its containers would move the next time they were recreated, without
anyone having decided that instance should. An app's `scripts/build-image`
rebuilds `aitrader-base` from this tree and then that app's image only; the
other app's image is untouched until its own build.

At boot (`~/trading/scripts/run`) the second instance is brought up in a
`compose up` of its own, after the first's. One command for both would fail
as a whole on a problem with either (an image missing, a bad config) and
keep the healthy one down with it.

Inside every container the home is `/home/aitrader` whichever host directory
it is, so nothing in the image or in `agent-run` names an instance. What
tells two instances apart is all in the compose file and in each home's
config, because every service is on the host's network:

| Must differ | Where |
|---|---|
| the image tag | compose `image` (and one `build` per tag) |
| the host directory mounted as the home | compose `volumes` |
| container names | compose `container_name` |
| the broker daemon's port | `broker.toml` `[broker] listen` (2498) |
| the control plane's port | `broker.toml` `[control] listen` (2497) |
| the dashboard's ports and its portd name | `settings.toml` `api_port`, `ui_port`, `portd_name` |
| the dashboard's name in the browser tab (so two open tabs can be told apart) | `settings.toml` `ui_title` |
| IBKR client ids, when two instances use one Gateway | `broker.toml` `[ibkr.roles]` |
| the Claude login | each home's `~/.claude/.credentials.json`: a login nothing else uses |

Each trader's tmux session is named for its instance, in its compose
`command` (`tmux new-session -s smallcaps aitrader-run`), so the attach
command names the instance twice: `docker exec -it smallcaps tmux attach -t
smallcaps`. Nothing in the image reads the session's name.

The Codex variant of the small-cap trader (`smallcaps-codex:local`) belongs
to `/src/smallcaps` (`docker/Dockerfile.codex`, `docker/codex-run` there).

Every service runs on the host's network (Docker on clyde has no NAT for
bridge networks), so loopback reaches the Gateway, the broker daemon and
portd. All but the trader come back at boot with the stack
(`restart: unless-stopped`). The trader is in the `trader` profile: it
trades only when started by name (`docker compose up -d aitrader`).

## One home

All four services mount the host's `~/aitrader` at `/home/aitrader`, and
nothing else of aitrader's. Every path the code uses resolves from `~`, so
it is the same tree everywhere:

| In the home | What |
|---|---|
| `.config/aitrader/` | `settings.toml`, `broker.toml`, `secrets.toml` |
| `.local/state/aitrader/` | `logs/`, `api_port`; `broker/broker.db` and the backend's state |
| `.local/bin/`, `.local/share/aitrader/ui/` | the dashboard's launcher, static server and built UI, copied in by `aitrader-ui-run` |
| everything else | the trader's: its prompt, `~/.claude`, ccenv's install |

A build cannot write into a mounted home, so the image keeps the dashboard's
files in `/opt/aitrader`, and `aitrader-ui-run` (`docker/ui-run`) copies them
to `~/.local` on every start before running the launcher: a rebuild's UI
reaches the home when the service is recreated.

The trader's working dir holds the dashboard's config and the databases. It
can read them; nothing in its tools or prompt points it there.

## The agent

The trader is Claude Code as an **interactive TUI**, never `claude -p`: an
interactive session bills the Claude subscription, a headless one bills the
API. The TUI needs a terminal, so the service has `tty: true` and runs ccloop
inside tmux, which also makes it attachable at any time:

```
docker exec -it aitrader tmux attach -t aitrader      # detach: Ctrl-B d
```

tmux rather than `docker attach`: a Ctrl-C typed into `docker attach` goes
straight to ccloop, and a raw attach has no scrollback or second viewer.

`docker/agent-run` starts it in its home, which is also its working dir (the
host's `~/aitrader`, mounted at `/home/aitrader`):

- **System prompt:** `--system-prompt-file <run dir>/system-prompt.md`
  replaces Claude Code's default prompt. Left in place, the default frames the
  model as a software engineer finishing a task, and a run given only "grow
  the account" built a deterministic trading script and stopped. ccloop still
  appends its own relay prompt (`--append-system-prompt-file`).
- **Claude Code updates itself.** The one the trader runs is in the home
  (`~/.local/bin/claude`, first on the PATH), which the trader owns and which
  outlives the container. `agent-run` installs it when it is absent or does not
  run, and updates it on every start; while it runs it downloads new releases
  itself, and the next session (a ccloop relay or a restart) starts on them.
  The image's copy is root's and as old as its cached layer, so it
  never updates; it does the first install and is the fallback.
- **ccenv:** `/opt/ccenv/install.sh` runs into the home before ccloop, every
  start, so ccmemory, ccusage, the subagent roster and their hooks always
  match the image. A failed install is logged to `~/.cache/ccenv/install.log`
  and the trader starts anyway on the previous install.
- **The global CLAUDE.md is excluded.** The installer writes the owner's
  global rules to `~/.claude/CLAUDE.md`. They are rules for working on code,
  not for trading, and `--system-prompt-file` does not stop CLAUDE.md files
  from loading. `agent-run` merges that path into `claudeMdExcludes` in
  `~/.claude/settings.json` on every start, after the install and before
  claude runs. It used to be a hand edit in one machine's trader home, which
  is why a new home had no exclude at all.
- **MCP servers:** registered at user scope in `~/.claude.json`: `broker`
  (`broker-mcp`, from this package: the broker tools, the clock and the
  waits) by `agent-run` when absent (old `ibkr` and `scheduler`
  registrations are removed); `control` (`control-mcp`: the control plane's
  tools and its wait) by `agent-run` when `broker.toml` has a `[control]`
  table, and removed by it when the table is gone; `ccmemory`
  and `ccusage` by the ccenv installer. `broker-mcp` finds the daemon through
  `~/.config/aitrader/broker.toml` in the shared home.
- **Criteria:** never met, so ccloop's Stop hook keeps the session trading
  rather than looking for a way to finish.
- **Resume:** the newest run whose `criteria.md` matches the script's
  criteria is resumed; any other run in the dir is left alone; with none, a new
  run starts.
- `CCLOOP_DELEGATE=off`: no nudges to hand shell chains to subagents.
- `CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=0`: Claude Code otherwise moves any MCP
  call running past 2 minutes into a background task, which ends a `wait_*`
  sleep after 2 minutes. The waits' progress pings do not stop it.
- `--model=opus --effort=high --cutoff=0` on every start and resume: Opus,
  high effort, and no early relay — a session runs until its context window
  fills. The model is named because `default` means whatever Claude Code
  takes as the account's default, and that changed between two builds of the
  image: the same flag started one trader on Opus 5.5 and, three days later
  on Claude Code 2.1.332, another on Fable 5.2. A `--model` flag outranks the
  model `/model` saves, so the flag is the place the choice has to be made.

**Home is persistent** (the host's `~/aitrader`, shared with the other three
services). ccloop registers its hooks in `~/.claude/settings.json` and reads
transcripts from `~/.claude/projects/`, and Claude Code keeps its onboarding
and trust state in `~/.claude.json`; all of it has to survive a container
restart. It is not the host user's `~/.claude`: that one carries the host's
global instructions, hooks and plugins. Nothing else may run Claude Code in
this directory.

**Login:** the Linux credentials file, `~/.claude/.credentials.json` in that
home (mode 600). It must be a login nothing else uses: two installs refreshing
one login can invalidate each other's refresh token.

**First-run screens.** Nobody is at the terminal, so `agent-run` sets two
flags in `~/.claude.json` on every start, before claude runs:

- `hasCompletedOnboarding`: without it, onboarding ignores a valid
  `.credentials.json` and its login-method screen starts a new browser
  sign-in, which would replace the login.
- `projects["/home/aitrader"].hasTrustDialogAccepted`: accepting the trust
  screen for the home directory is not saved, so it would stop every start and
  every relay; a flag already set is honored.

The bypass-permissions confirmation is answered once, on the very first start,
and is kept (`skipDangerousModePermissionPrompt` in `~/.claude/settings.json`).

## Gateway

Only `aitrader-broker` talks to the Gateway, at the host and port in
`broker.toml` `[ibkr]` (the port picks the account: on clyde `~/trading/.env`
`IB_API_PORT`). The Gateway's `jts.ini` is mounted read-only into it at
`/etc/ib-gateway/jts.ini`: the broker reads the Gateway's time zone from it
for fill times.

## Mounts

| Host | `aitrader-broker` | `aitrader-api` | `aitrader-ui` | `aitrader` |
|---|---|---|---|---|
| `~/aitrader` | the home | the home | the home | the home |
| `~/Jts/jts.ini` | read-only | — | — | — |

## portd

The API and UI register with portd (Caddy's dynamic-port plugin, admin API
`settings.toml` `portd_admin`), so the dashboard is at `/<portd_name>/` and the
browser reaches the API at `/<portd_name>-api/`. Caddy's admin API refuses
(403) a request whose `Host` is not its own listen address, so
`aitrader/portd.py` always sends `Host: localhost:<port>`.

## Build

The trader's Claude Code harness, ccenv, is passed in as a compose
`additional_contexts` straight from GitHub
(`https://github.com/sshoecraft/ccenv.git#main`, so a rebuild takes main's
newest commit and never the local working tree; pin a commit in place of
`#main` to hold it). ccenv lands at `/opt/ccenv`, and its ccloop is also
installed system-wide so the trader can start before its first ccenv install.
Everything else — the broker, the control plane, their MCP servers, the
dashboard — is this package. `UID` is the host user's uid so the services can write their mounts.

aitrader's own code is the build context: the local tree, uncommitted edits
included, never GitHub. The dependencies are installed from `pyproject.toml`
alone, before the code is copied in, so a change to the code reuses that
layer instead of reinstalling every extra's libraries (aimemory's ML runtime
the largest). After the copy the package goes in with `--no-deps`, and the
direct-URL dependencies (aimemory) are taken again at their newest commit,
also `--no-deps`; `pip check` fails the build when a newer commit needs a
library the cached layer lacks. A change to `pyproject.toml` rebuilds the
dependency layer.

The image needs `rsync`: ccenv's installer stages each package with it, and its
fallback, `cp -R src/ stage/`, nests the directory under GNU cp, so pip finds
nothing to install.

The image's `mcp` must stay below 2.0 (`broker-mcp` is built on
`mcp.server.fastmcp`, which 2.0 removed); the build asserts it.
