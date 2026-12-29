#!/usr/bin/env python3
"""Dump Ironbeam's raw account records, read-only, to see what the API itself
says about fees.

    printf '%s' "$KEY" | docker run --rm -i --network host -v /src/aitrader:/src:ro \
        -v ~/.config/aitrader/secrets.toml:/home/aitrader/.config/aitrader/secrets.toml:ro \
        aitrader:latest python3 /src/tests/ironbeam_raw_account.py ENV [--username NAME] [--v3]

ENV is demo or live. The API key is read from stdin; with no key on stdin,
secrets.toml [ironbeam] is used (username, key and password together).

Ironbeam's fills carry no commission field. The question here is whether
fees show up anywhere else the API answers: the balance's fields (a
commission or fee total, cash that differs from deposits + realized P&L),
or the raw fill and order records. Every field is printed as Ironbeam sent
it. Nothing is placed, modified or cancelled: only GETs are made.

--v3 reads the v3 deployment (the one the demo backend runs on) with the
backend's own v3 paths: balances, positions and fills. Positions are printed
whole, then counted by positionId and by contract, because the demo account
listed one position several times (2026-12-14..17): the same positionId
repeated means one position shown several times; distinct positionIds mean
the ledger holds that many.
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
    v3 = "--v3" in args
    key = "" if sys.stdin.isatty() else sys.stdin.read().strip()
    if key:
        if not username:
            username = ib.load_keys()[0]
        password = None
    else:
        username, key, password = ib.load_keys()
    if v3:
        if env not in ib.HOSTS_V3:
            raise SystemExit(f"no v3 host is known for {env}")
        session = ib.Session(ib.HOSTS_V3[env], username, key, password, [], api="v3")
    else:
        session = ib.Session(ib.HOSTS[env], username, key, password, [])
    ib.SESSION = session
    session.sign_in()
    account = session.load_accounts()[0]
    if v3:
        return read_v3(session, account)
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


def read_v3(session, account):
    for label, path in (("balances CURRENT_OPEN", "/account/balances"), ("fills", "/account/fills")):
        params = {"accountId": account}
        if label.startswith("balances"):
            params["type"] = "CURRENT_OPEN"
        try:
            show(label, session.get(path, params))
        except Exception as exc:
            print(f"\n== {label}\nFAILED: {type(exc).__name__}: {exc}")
    reply = session.get("/account/positions", {"accountId": account})
    print(f"\n== positions (whole reply)\n{json.dumps(reply, indent=1, default=str)}")
    rows = [p for p in reply.get("positions") or [] if isinstance(p, dict)]
    by_id, by_contract = {}, {}
    for p in rows:
        by_id.setdefault(p.get("positionId"), []).append(p)
        signed = abs(float(p.get("quantity") or 0)) * (-1 if str(p.get("side")).upper() == "SHORT" else 1)
        by_contract[p.get("exchSym")] = by_contract.get(p.get("exchSym"), 0) + signed
    print(f"\n== positions: {len(rows)} rows, {len(by_id)} distinct positionId")
    for pid, same in by_id.items():
        p = same[0]
        print(f"  positionId {pid}: {len(same)}x  {p.get('exchSym')} {p.get('side')} {p.get('quantity')} "
              f"@ {p.get('price')} opened {p.get('dateOpened')}")
    print("== net by contract, summed over rows")
    for sym, q in by_contract.items():
        print(f"  {sym}: {q:+g}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
