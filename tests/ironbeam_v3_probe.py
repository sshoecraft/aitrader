#!/usr/bin/env python3
"""Ironbeam API v3, read-only: what each endpoint the backend uses really
answers, on the deployment the key belongs to.

    python3 tests/ironbeam_v3_probe.py [ROOT] [--host api.ironbeamapi.com]
    python3 tests/ironbeam_v3_probe.py --timing        (each account read timed, with and without accountId)
    python3 tests/ironbeam_v3_probe.py --stream-bars [--symbol XNYM:MCL.F27] [--minutes 15] [--load 12] [--dump FILE]
                                                       (every raw frame of a bars subscribe for 20 s)

Reads secrets.toml [ironbeam] api_key. Signs in once (no retry: a refused
key retried gets quarantined), calls only GET endpoints, prints each raw
answer, and logs out. Nothing is placed, modified or cancelled.

It settles what the v3 spec leaves open for the port:
  - which fields a security definition really carries (the spec shows no
    tick size or tick value, which v2 had);
  - what securityMargin, search/futures, quotes, depth and TimeBars return;
  - the shape of /order/updates, /account/positions and /account/fills.
"""

import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request

SECRETS = os.path.expanduser("~/.config/aitrader/secrets.toml")


def main():
    flags = ("--host", "--symbol", "--minutes", "--load", "--dump")
    args = [a for i, a in enumerate(sys.argv[1:], 1) if not a.startswith("--") and sys.argv[i - 1] not in flags]
    root = (args[0] if args else "MES").upper()
    host = sys.argv[sys.argv.index("--host") + 1] if "--host" in sys.argv else "api.ironbeamapi.com"
    if host in args:
        args.remove(host)
    key = tomllib.load(open(SECRETS, "rb"))["ironbeam"]["api_key"]
    base = f"https://{host}/v3"
    token = None

    def call(method, path, params=None, body=None, timeout=30):
        url = base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Accept": "application/json",
                                              **({"Authorization": f"Bearer {token}"} if token else {})})
        started = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                code, body = r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            code, body = e.code, e.read().decode()[:600]
        except (TimeoutError, urllib.error.URLError) as e:
            code, body = "timeout", f"{type(e).__name__}: {e}"
        print(f"   [{method} {path} {params or ''} -> {code} in {time.time() - started:.1f} s]")
        return code, body

    def show(label, code, body, limit=3000):
        text = json.dumps(body, indent=1, default=str) if not isinstance(body, str) else body
        print(f"\n== {label} [{code}]\n{text[:limit]}{' ...' if len(text) > limit else ''}")

    code, body = call("POST", "/auth/login", body={"apikey": key})
    if code not in (200, 201) or not isinstance(body, dict) or not body.get("token"):
        print(f"sign-in refused [{code}]: {body}; not asking again")
        return 1
    token = body["token"]
    try:
        if "--timing" in sys.argv:
            account = (call("GET", "/reference/userInfo")[1] or {}).get("accounts", [None])[0]
            for path in ("/account/positions", "/account/fills", "/account/balances"):
                for attempt in range(2):
                    call("GET", path, timeout=45)
                    call("GET", path, {"accountId": account}, timeout=45)
            call("GET", "/reference/securityMargin", {"symbols": f"XCME:{root}.Z26"}, timeout=45)
            return 0
        if "--stream-bars" in sys.argv:
            # Any contract and bar size: 2026-12-17's 15-minute MCL F27 bars came
            # back without high and close in every read, its 5-minute and the
            # other markets' complete.
            def opt(name, default):
                return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default
            stream_bars(host, token, opt("--symbol", f"XCME:{root}.Z26"), int(opt("--minutes", "5")),
                        int(opt("--load", "12")), opt("--dump", ""))
            return 0
        code, info = call("GET", "/reference/userInfo")
        show("userInfo", code, {k: v for k, v in info.items() if k not in ("emailAddress1", "phone1")}
             if isinstance(info, dict) else info)
        code, found = call("GET", "/search/symbolFinder", {"text": root, "limit": 20})
        show(f"symbolFinder {root}", code, found)
        mic = None
        for s in (found.get("symbols") or []) if isinstance(found, dict) else []:
            sym = s.get("symbol") or ""
            if sym.split(":", 1)[-1].startswith(root + "."):
                mic = sym.split(":", 1)[0]
                break
        code, curve = call("GET", "/search/futures", {"exchange": mic or "XCME", "marketGroup": root})
        show(f"search/futures {mic} {root}", code, curve)
        syms = [s["symbol"] for s in (curve.get("symbols") or [])] if isinstance(curve, dict) else []
        front = syms[0] if syms else f"XCME:{root}.Z26"
        code, defs = call("GET", "/reference/securityDefinitions", {"symbols": ",".join(syms[:3]) or front})
        show("securityDefinitions", code, defs, 6000)
        defs_rows = (defs.get("securityDefinitions") or []) if isinstance(defs, dict) else []
        if defs_rows:
            front = sorted(defs_rows, key=lambda d: d.get("expirationTime") or 0)[0]["exchSym"]
        code, body = call("GET", "/reference/securityMargin", {"symbols": front})
        show(f"securityMargin {front}", code, body)
        code, body = call("GET", "/reference/securityStatus", {"symbols": front})
        show(f"securityStatus {front}", code, body)
        code, body = call("GET", "/market/quotes", {"symbols": front})
        show(f"quotes {front}", code, body)
        code, body = call("GET", "/market/depth", {"symbols": front})
        show(f"depth {front}", code, body, 1500)
        code, body = call("GET", "/market/indicator/TimeBars", {"symbol": front, "barPeriod": 5, "timeScale": "MINUTE",
                                                                "barsToLoad": 5})
        show(f"TimeBars {front} 5 MINUTE x5", code, body, 4000)
        code, body = call("GET", "/account/balances")
        show("balances", code, body, 2000)
        code, body = call("GET", "/account/positions")
        show("positions", code, body)
        code, body = call("GET", "/account/fills")
        show("fills", code, body)
        code, body = call("GET", "/order/updates", {"orderState": "ALL", "limit": 5})
        show("order/updates ALL (5)", code, body, 6000)
    finally:
        code, _ = call("POST", "/auth/logout", body={})
        print(f"\nlogout [{code}]")
    return 0


def stream_bars(host, token, symbol, minutes=5, load=12, dump=""):
    """Every raw frame of a v3 bars subscribe for 20 s: the hello, the ack,
    the history frames and anything else."""
    from websockets.sync.client import connect
    with connect(f"wss://{host}/stream", additional_headers={"Authorization": f"Bearer {token}"},
                 open_timeout=15, max_size=None) as ws:
        print("\n== first frame:", ws.recv(timeout=15)[:500])
        sub = {"operation": "subscribe", "feed": "indicators", "symbol": symbol, "barType": "TIME",
               "eventAmt": minutes, "eventUnit": "MINUTE", "barsToLoad": load, "wantsProvisional": False}
        ws.send(json.dumps(sub))
        print("== sent:", json.dumps(sub))
        deadline = time.time() + 20
        n = 0
        while time.time() < deadline:
            try:
                frame = ws.recv(timeout=1.0)
            except TimeoutError:
                continue
            n += 1
            print(f"== frame {n} at +{20 - (deadline - time.time()):.1f} s: {frame[:1500]}")
            if dump:
                # Every frame whole, one per line: what tests/ironbeam_offline.py replays.
                with open(dump, "a", encoding="utf-8") as out:
                    out.write(frame.strip() + "\n")
            try:
                parsed = json.loads(frame)
            except ValueError:
                continue
            bars = parsed.get("bars") or []
            if bars:
                # Which fields the frame's bars carry, whole: a large history
                # comes as several frames, and bars stored from it lacked fields.
                shapes = {}
                for b in bars:
                    shape = ",".join(sorted(b))
                    shapes[shape] = shapes.get(shape, 0) + 1
                print(f"   {len(bars)} bars, isSnapshot={parsed.get('isSnapshot')}, keys {sorted(parsed)}, "
                      f"bar fields {shapes}")
        print(f"== {n} frames in 20 s")


if __name__ == "__main__":
    sys.exit(main())
