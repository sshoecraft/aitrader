#!/usr/bin/env python3
"""Dump Ironbeam's raw account records, read-only, to see what the API itself
says about fees.

    printf '%s' "$KEY" | docker run --rm -i --network host -v /src/aitrader:/src:ro \
        -v ~/.config/aitrader/secrets.toml:/home/aitrader/.config/aitrader/secrets.toml:ro \
        aitrader:latest python3 /src/tests/ironbeam_raw_account.py ENV [--username NAME]

ENV is demo or live. The API key is read from stdin; with no key on stdin,
secrets.toml [ironbeam] is used (username, key and password together).

Ironbeam's fills carry no commission field. The question here is whether
fees show up anywhere else the API answers: the balance's fields (a
commission or fee total, cash that differs from deposits + realized P&L),
or the raw fill and order records. Every field is printed as Ironbeam sent
it. Nothing is placed, modified or cancelled: only GETs are made.
"""

import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from aitrader.broker.backends import ironbeam as ib  # noqa: E402


def show(label, value):
    print(f"\n== {label}\n{json.dumps(value, indent=1, default=str)[:6000]}")


def main():
    args = sys.argv[1:]
    if not args or args[0] not in ib.HOSTS:
        raise SystemExit(f"first argument must be one of {sorted(ib.HOSTS)}")
    env = args.pop(0)
    username = None
    if "--username" in args:
        at = args.index("--username")
        username = args[at + 1]
    key = "" if sys.stdin.isatty() else sys.stdin.read().strip()
    if key:
        if not username:
            username = ib.load_keys()[0]
        password = None
    else:
        username, key, password = ib.load_keys()
    session = ib.Session(ib.HOSTS[env], username, key, password, [])
    ib.SESSION = session
    session.sign_in()
    account = session.load_accounts()[0]
    for label, path, params in (
            ("balance CURRENT_OPEN", f"/account/{account}/balance", {"balanceType": "CURRENT_OPEN"}),
            ("balance START_OF_DAY", f"/account/{account}/balance", {"balanceType": "START_OF_DAY"}),
            ("fills", f"/account/{account}/fills", None),
            ("orders ANY", f"/order/{account}/ANY", None),
            ("positions", f"/account/{account}/positions", None)):
        try:
            show(label, session.get(path, params))
        except Exception as exc:
            print(f"\n== {label}\nFAILED: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
