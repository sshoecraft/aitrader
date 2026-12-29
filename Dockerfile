# The base image: every component of aitrader and the trader's runtime. An
# app (/src/smallcaps, /src/futures) builds its own image FROM this one and
# adds its own things (its report, its prompt); the base names no app
# (docs/packaging.md). Tag it aitrader-base:
#
#   docker build --build-arg UID=$(id -u) \
#       --build-context ccenv=https://github.com/sshoecraft/ccenv.git#main \
#       -t aitrader-base:latest .
#
# (an app's scripts/build-image runs exactly this, then its own build).
#
# The services an app runs from it (docs/docker.md):
#
#   aitrader-broker the broker daemon: every backend connection, broker.db
#   aitrader-api,   the dashboard: `aitrader-api` and `aitrader-ui`, read-only
#   aitrader-ui     views of broker.db
#   aitrader-watchdog  texts the owner when the stack stops answering
#   aitrader-control   the control plane, where broker.toml has a [control]
#                   table: the tasks the trader wrote, and the thread that
#                   executes them (docs/control.md)
#   aitrader        the trader: Claude Code as an interactive TUI under ccloop,
#                   inside tmux session `aitrader` (docker/agent-run, installed
#                   as aitrader-run; attach: docker exec -it aitrader tmux attach -t aitrader).
#                   Its MCP servers, broker-mcp and control-mcp, come from this
#                   package.
#
# The trader's Claude Code harness is a separate project, passed in as a named
# build context (compose `additional_contexts`):
#   ccenv          https://github.com/sshoecraft/ccenv.git#main
# ccenv's source sits at /opt/ccenv; aitrader-run runs its install.sh into the
# trader's home on every start (the home is a mount, so a build cannot reach it).
#
# Nothing secret or stateful is baked in. Every service mounts one home, the
# host's ~/aitrader, at /home/aitrader: settings.toml, broker.toml and
# secrets.toml in ~/.config/aitrader, broker.db and journal.db under
# ~/.local/state/aitrader, and the trader's working dir (its prompt, and
# Claude Code's login, config and the transcripts ccloop reads from ~/.claude).

FROM node:22-slim AS ui
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY ui/ ./
RUN npm run build

FROM python:3.12-slim
# nodejs + the claude CLI for the agent; tmux gives its TUI a terminal to attach to.
# This Claude Code is as old as the cached layer. It installs the one the trader
# runs, in the home, where it updates itself (docker/agent-run), and runs in its
# place when that one cannot.
# git: the memory extra installs aimemory from GitHub.
# rsync: ccenv's installer stages each package with it. Its fallback,
# `cp -R src/ stage/`, nests the directory under GNU cp and the install fails.
RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs npm tmux procps ca-certificates rsync git \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g --no-fund --no-audit @anthropic-ai/claude-code \
    && npm cache clean --force

WORKDIR /build
COPY pyproject.toml ./aitrader/
# Every dependency of every extra, from pyproject.toml alone and before the
# code is copied in, so a change to the code reuses this layer: installing
# them all (aimemory's ML runtime among them) took most of a build that
# changed one docstring. requirements.txt is everything; refresh.txt the
# direct-URL ones (aimemory), taken again below at their newest commit.
RUN python3 -c "import tomllib; p = tomllib.load(open('aitrader/pyproject.toml', 'rb'))['project']; extras = p['optional-dependencies']; deps = p['dependencies'] + [d for name, ds in extras.items() if name not in ('all', 'dev') for d in ds]; open('requirements.txt', 'w').write('\n'.join(deps) + '\n'); open('refresh.txt', 'w').write('\n'.join(d for d in deps if ' @ ' in d) + '\n')" \
    && pip install --no-cache-dir -r requirements.txt
COPY aitrader/ ./aitrader/aitrader/
# The package without its dependencies (installed above); the direct-URL
# dependencies again at their newest commit, as every build took them before;
# pip check fails the build if a newer commit needs a package not installed.
# The ADD makes a new aimemory commit rerun this step: Docker re-reads the
# branch head's description on every build and reuses the cached step only
# when it is unchanged. Without it, a build with no change to aitrader's code
# kept the aimemory of the last such build.
ADD https://api.github.com/repos/sshoecraft/aimemory/commits/main /build/aimemory-head.json
RUN pip install --no-cache-dir --no-deps ./aitrader \
    && pip install --no-cache-dir --no-deps --force-reinstall -r refresh.txt \
    && pip check
COPY --from=ccenv . /opt/ccenv/
# ccloop system-wide as well, so the trader can start even before the first
# ccenv install into its home has succeeded.
RUN pip install --no-cache-dir /opt/ccenv/ccloop \
    && python3 -c "import mcp, importlib.metadata as m; assert m.version('mcp') < '2', m.version('mcp')"

COPY docker/agent-run /usr/local/bin/aitrader-run
COPY docker/ui-run /usr/local/bin/aitrader-ui-run
# The dashboard's launcher, static server and built UI. They look in ~/.local
# (bin/aitrader-ui, bin/trader_ui, share/aitrader/ui), as on a host install,
# but the home is a mount: aitrader-ui-run copies them there on every start.
COPY bin/aitrader-ui ui/bin/trader_ui /opt/aitrader/bin/
COPY --from=ui /ui/dist /opt/aitrader/ui

ARG UID=1000
RUN useradd --uid "$UID" --create-home aitrader \
    && chmod 755 /usr/local/bin/aitrader-run /usr/local/bin/aitrader-ui-run \
                 /opt/aitrader/bin/aitrader-ui /opt/aitrader/bin/trader_ui
USER aitrader
ENV PYTHONUNBUFFERED=1 \
    PATH=/home/aitrader/.local/bin:/usr/local/bin:/usr/bin:/bin
WORKDIR /home/aitrader
EXPOSE 2499 2500
CMD ["aitrader-api"]
