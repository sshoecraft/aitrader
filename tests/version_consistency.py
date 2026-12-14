#!/usr/bin/env python3
"""Is there exactly ONE version, and does everything report it?

    PYTHONPATH=/src/aitrader python3 tests/version_consistency.py

The version lives in `aitrader/__init__.py` as `__version__` and nowhere else.
`pyproject.toml` declares `dynamic = ["version"]` and reads it from there at
build time, so pip, the wheel filename, `importlib.metadata` and the dashboard's
`/status` all derive from the same string.

Why this is a test and not just a convention: until 2026-09-21 there were two
literals — one in pyproject.toml, one in __init__.py — and the release process
bumped only the first. They drifted five releases apart. The dashboard reported
`1.70.1` on a process running 1.75.0 code, so every deploy since 1.71.0
announced a version that was not the one running, which is the only thing a
version string is for.

The checks below fail if a second literal ever comes back, not merely if two
literals happen to disagree today — agreement between two copies is exactly the
state that decays.
"""

import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

FAILED = 0


def check(label, ok, detail=""):
    global FAILED
    if not ok:
        FAILED += 1
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   {detail}" if detail else ""))


def main():
    with open(os.path.join(REPO, "pyproject.toml")) as f:
        pyproject = f.read()
    project = re.search(r"^\[project\]\n(.*?)(?=^\[)", pyproject, re.M | re.S)
    project = project.group(1) if project else ""

    print("\none source:")
    literal = re.search(r'^version\s*=\s*"([^"]+)"', project, re.M)
    check("pyproject.toml [project] holds NO version literal",
          literal is None,
          f"found {literal.group(1)!r} — that is a second copy" if literal else "")
    check("pyproject.toml declares the version dynamic",
          re.search(r'^dynamic\s*=\s*\[[^\]]*"version"', project, re.M) is not None)
    dyn = re.search(r"^\[tool\.setuptools\.dynamic\]\n(.*?)(?=^\[|\Z)",
                    pyproject, re.M | re.S)
    check("and reads it from aitrader.__version__",
          bool(dyn and re.search(
              r'^version\s*=\s*\{\s*attr\s*=\s*"aitrader\.__version__"\s*\}',
              dyn.group(1), re.M)))

    with open(os.path.join(REPO, "aitrader", "__init__.py")) as f:
        init = f.read()
    found = re.findall(r'^__version__\s*=\s*"([^"]+)"', init, re.M)
    check("aitrader/__init__.py declares __version__ exactly once, as a literal",
          len(found) == 1, str(found))
    version = found[0] if found else None

    # setuptools reads it by AST; if it ever becomes an expression the build
    # has to import the package to learn its own version.
    check("it is a plain version string",
          bool(version and re.fullmatch(r"\d+\.\d+\.\d+", version)), str(version))

    print("\neverything reports it:")
    import aitrader
    check("aitrader.__version__ (what /status returns)",
          aitrader.__version__ == version, aitrader.__version__)

    with open(os.path.join(REPO, "CHANGELOG.md")) as f:
        head = re.search(r"^## \[([^\]]+)\]", f.read(), re.M)
    head = head.group(1) if head else None
    check("the newest CHANGELOG entry is that version",
          head == version, f"CHANGELOG head {head} vs {version}")

    print(f"\n{'ALL PASS' if FAILED == 0 else f'{FAILED} FAILED'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
