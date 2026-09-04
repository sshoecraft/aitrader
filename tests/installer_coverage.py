#!/usr/bin/env python3
"""The three installers must agree on what they install and remove.

    python3 tests/installer_coverage.py

aitrader is installed by two independent paths — `./install.sh` and `make
install` — and removed by a third, `./uninstall.sh`. Each carries its own
hand-maintained list of systemd units and CLI scripts. Nothing has ever checked
that the three lists match, and they have already drifted twice with real
consequences:

  * `aitrader-cycle-ledger`, `aitrader-universe` and `aitrader-report` were
    installed but absent from uninstall.sh, so an uninstall left three timers
    behind STILL ENABLED, firing against a package that was gone.
  * The Makefile lagged install.sh by six units and by the `.ccloop/state.sh`
    forward-state hook, so `make install` produced a node whose sessions woke up
    with no commitments and whose thesis checker and auditor never ran — a
    silent difference between two supposedly equivalent install paths.

Both were found by reading. This finds them by running, and no model or network
is involved: it parses the three files as text and compares sets.

The `systemd/` directory is ground truth for what units exist. A unit file
nobody installs is as much a defect as an install of a unit that is missing.
"""

import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ibgateway.service is installed by gateway/install.sh only when broker=ibkr, so
# it is deliberately absent from all three universal lists.
GATEWAY_OWNED = {"ibgateway.service"}

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def units_on_disk():
    """Every real unit file in systemd/, ignoring backups."""
    out = set()
    for name in os.listdir(os.path.join(REPO, "systemd")):
        if name.endswith((".service", ".timer")) and not name.endswith(".backup"):
            out.add(name)
    return out - GATEWAY_OWNED


def units_from_makefile():
    """Expand the Makefile's own UNITS variable with make itself, not a regex.

    Asking make to print its database is the only reading that cannot disagree
    with what make will actually do.
    """
    db = subprocess.run(["make", "-pn"], cwd=REPO, capture_output=True, text=True).stdout
    for line in db.splitlines():
        if line.startswith("UNITS :=") or line.startswith("UNITS ="):
            return set(line.split("=", 1)[1].split())
    return set()


def units_from_install_sh():
    """The `install -m 644 systemd/... "$SVC_DIR"/` invocation."""
    return set(re.findall(r"systemd/([\w@.-]+\.(?:service|timer))", read("install.sh")))


def units_from_uninstall_sh():
    """The UNITS="..." assignment, line continuations included."""
    text = read("uninstall.sh").replace("\\\n", " ")
    m = re.search(r'^UNITS="([^"]*)"', text, re.M)
    return set(m.group(1).split()) if m else set()


def scripts_in_bin():
    d = os.path.join(REPO, "bin")
    return {n for n in os.listdir(d) if os.path.isfile(os.path.join(d, n))}


def console_scripts():
    """[project.scripts] entry points — installed by pip, removed by hand."""
    text = read("pyproject.toml")
    body = text.split("[project.scripts]", 1)[1].split("\n[", 1)[0]
    return set(re.findall(r"^([\w-]+)\s*=", body, re.M))


def scripts_from_uninstall_sh():
    """The `for f in ...; do rm -f "$LOCAL_BIN/$f"` removal list."""
    text = read("uninstall.sh").replace("\\\n", " ")
    m = re.search(r"for f in ([^;]*?); do\s*\n?\s*rm -f \"\$LOCAL_BIN", text, re.S)
    return set(m.group(1).split()) if m else set()


def main():
    print("\nsystemd units — three lists, one ground truth:")
    disk = units_on_disk()
    mk = units_from_makefile()
    inst = units_from_install_sh()
    uninst = units_from_uninstall_sh()

    check("systemd/ holds units", len(disk) >= 15, f"{len(disk)} files")
    check("Makefile UNITS parsed", len(mk) >= 15, f"{len(mk)} units")
    check("install.sh units parsed", len(inst) >= 15, f"{len(inst)} units")
    check("uninstall.sh UNITS parsed", len(uninst) >= 15, f"{len(uninst)} units")

    check("Makefile installs every unit on disk", mk == disk,
          f"missing {sorted(disk - mk)} extra {sorted(mk - disk)}")
    check("install.sh installs every unit on disk", inst == disk,
          f"missing {sorted(disk - inst)} extra {sorted(inst - disk)}")
    check("uninstall.sh removes every unit on disk", uninst == disk,
          f"missing {sorted(disk - uninst)} extra {sorted(uninst - disk)}")
    check("Makefile and install.sh agree", mk == inst,
          f"only-make {sorted(mk - inst)} only-sh {sorted(inst - mk)}")
    check("nothing is installed that cannot be removed", (mk | inst) <= uninst,
          f"orphans {sorted((mk | inst) - uninst)}")

    print("\nevery unit references a program that exists:")
    # Units invoke their program as %h/.local/bin/<name> — systemd's %h, not a
    # shell expansion — and aitrader.service reaches its own launcher through
    # tmux, so the program is not always the first token of the Exec line. Match
    # the install prefix wherever it appears instead of parsing the command.
    known_programs = scripts_in_bin() | console_scripts()
    referenced = 0
    for unit in sorted(disk):
        for line in read(f"systemd/{unit}").splitlines():
            if not line.startswith("Exec"):
                continue
            for name in re.findall(r"%h/\.local/bin/([\w.-]+)", line):
                referenced += 1
                check(f"{unit} -> {name}", name in known_programs)
    # A section that silently checks nothing passes for the wrong reason. The
    # first draft of this block matched none of the 14 Exec lines (it split the
    # path on "%", which is the FIRST character of every one of them) and
    # reported all-clear.
    check("Exec lines were actually parsed", referenced >= 10, f"{referenced} references")

    print("\nCLI scripts — installed wholesale, removed by name:")
    binscripts = scripts_in_bin()
    entry = console_scripts()
    removed = scripts_from_uninstall_sh()

    check("bin/ scripts found", len(binscripts) >= 10, f"{len(binscripts)}")
    check("console scripts found", len(entry) >= 5, f"{len(entry)}")
    check("uninstall.sh removal list parsed", len(removed) >= 10, f"{len(removed)}")

    # trader_ui comes from ui/bin, not bin/, and is installed by `make ui`.
    installed = binscripts | entry
    check("uninstall.sh removes every bin/ script", binscripts <= removed,
          f"left behind {sorted(binscripts - removed)}")
    check("uninstall.sh removes every console script", entry <= removed,
          f"left behind {sorted(entry - removed)}")
    check("uninstall.sh removes nothing that is never installed",
          removed - installed <= {"trader_ui"},
          f"phantom {sorted(removed - installed - {'trader_ui'})}")

    print("\nan upgrade reads the config it is upgrading:")
    # $BROKER used to come only from --broker/--answers/the wizard, so re-running
    # install.sh on a configured node left it at its "alpaca" default whatever
    # the node was. On an IBKR node that dropped ",ibkr" from EXTRAS, skipped the
    # gateway step, and — with no ALPACA_KEY in the environment — set TEMPLATE=1,
    # hence NO_SERVICES=1, so the services were never enabled and the
    # fresh-install banner was printed to a node that had run for months.
    sh_up = read("install.sh")
    check("install.sh parses the existing settings.toml",
          'done < "$SETTINGS"' in sh_up)
    check("and assigns BROKER from it",
          re.search(r"broker\)\s+BROKER=", sh_up) is not None)
    check("an existing secrets.toml marks the node CONFIGURED",
          "CONFIGURED=1" in sh_up)
    check("CONFIGURED clears TEMPLATE, so an upgrade still enables services",
          '[ "$CONFIGURED" -eq 1 ] && TEMPLATE=0' in sh_up)
    check("the ibkr pip extra is still keyed off BROKER",
          '[ "$BROKER" = "ibkr" ] && EXTRAS="$EXTRAS,ibkr"' in sh_up)

    print("\nthe enable list is written once, not copied:")
    # install.sh built $ENABLE and then ALSO printed a hand-copied literal of it
    # in the fresh-install NEXT block. The copy drifted: it was missing
    # aitrader-thesis-check.timer and aitrader-audit.timer, so anyone following
    # the printed instructions got a node whose invalidations were never checked
    # while it slept and whose auditor never ran.
    sh = read("install.sh")
    timers = [u for u in sorted(disk) if u.endswith(".timer") and "@" not in u]
    enable_lines = [ln for ln in sh.splitlines()
                    if "systemctl --user enable --now" in ln and "aitrader-snapshot" in ln]
    check("only one line enumerates the enable list", len(enable_lines) == 1,
          f"{len(enable_lines)} lines")
    for unit in timers:
        check(f"{unit} is in the enable list",
              any(unit in ln for ln in enable_lines), unit)

    print("\nthe forward-state hook is written by BOTH install paths:")
    # ccloop injects <run dir>/.ccloop/state.sh into every new session's prompt.
    # An install path that skips it produces a node that wakes up with nothing.
    mk_text = read("Makefile")
    sh_text = read("install.sh")
    for label, text in (("Makefile", mk_text), ("install.sh", sh_text)):
        check(f"{label} creates .ccloop/state.sh", ".ccloop/state.sh" in text)
        check(f"{label} points it at aitrader-state", "aitrader-state" in text)
        check(f"{label} makes it executable",
              bool(re.search(r"chmod 755 .*state\.sh|-m 755", text)))
    check("uninstall.sh removes the run dir that holds it",
          "$DATA_DIR/run" in read("uninstall.sh"))

    print("\na timer-driven script builds its broker the way the servers do:")
    # bin/aitrader-universe did `BrokerRouter(settings())` — a Settings object
    # where the router wants a broker — and failed every night for six weeks
    # with "'Settings' object has no attribute 'get_available_types'". Nothing
    # noticed: the survey join is additive, so the multi-horizon columns simply
    # never appeared, and the constitution kept offering them to the agent.
    for name in sorted(scripts_in_bin()):
        code = [ln for ln in read(f"bin/{name}").splitlines()
                if not ln.lstrip().startswith("#")]
        if any("BrokerRouter(" in ln.split("#", 1)[0] for ln in code):
            check(f"bin/{name} does not construct BrokerRouter by hand", False)
        if any("broker_server import broker" in ln for ln in code):
            check(f"bin/{name} uses the shared broker factory", True)

    print(f"\n{'FAILED: ' + ', '.join(FAILURES) if FAILURES else 'all checks passed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
