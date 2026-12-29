"""The one client of the broker daemon's HTTP API. broker-mcp (the trader's
tools) and the dashboard API both call the daemon through this module, so
there is a single implementation of the protocol.

    call("positions", {}, role="trader")          -> the result, or BrokerError
    await acall("quote", {"contracts": [...]}, role="trader")
"""

import asyncio
import http.client
import json
import urllib.error
import urllib.parse
import urllib.request

from aitrader.broker import BrokerError, config

# Longer than the daemon's own bound on a call, so the daemon's answer (or
# its timeout message) arrives rather than a client-side cut-off.
TIMEOUT_SEC = 330


def base_url():
    return config.base_url(config.load())


def call(tool, args=None, role="trader", url=None, timeout=TIMEOUT_SEC):
    body = json.dumps({"role": role, "args": args or {}}).encode()
    req = urllib.request.Request(f"{url or base_url()}/call/{tool}", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())["result"]
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read()).get("error")
        except ValueError:
            message = None
        raise BrokerError(message or f"broker daemon answered HTTP {exc.code}")
    except (urllib.error.URLError, OSError) as exc:
        raise BrokerError(f"the broker daemon is not reachable at {url or base_url()}: "
                          f"{getattr(exc, 'reason', exc)}")


async def acall(tool, args=None, role="trader", url=None, timeout=TIMEOUT_SEC):
    return await asyncio.to_thread(call, tool, args, role, url, timeout)


def record(url=None, timeout=60):
    """Ask the daemon to record the live state now."""
    req = urllib.request.Request(f"{url or base_url()}/record", data=b"", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise BrokerError(f"the broker daemon did not record: {getattr(exc, 'reason', exc)}")


def tradable(contract, url=None, timeout=5):
    """Whether the account's broker trades a contract: True, False, or None
    when it does not say. BrokerError when it could not be read."""
    try:
        req = urllib.request.Request(f"{url or base_url()}/tradable", data=json.dumps({"contract": contract}).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())["tradable"]
    except urllib.error.HTTPError as exc:
        raise BrokerError(f"broker daemon answered HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}")
    except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
        raise BrokerError(f"the broker daemon did not say whether it is tradable: {exc!r}")


def import_statement(fills, url=None, timeout=1800):
    """Hand a statement's fills (statement.parse) to the daemon to import.
    Each new contract costs the daemon a contract-details call, so it can
    take minutes."""
    body = json.dumps({"fills": fills}).encode()
    req = urllib.request.Request(f"{url or base_url()}/import/statement", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read()).get("error")
        except ValueError:
            message = None
        raise BrokerError(message or f"broker daemon answered HTTP {exc.code}")
    except (urllib.error.URLError, OSError) as exc:
        raise BrokerError(f"the broker daemon is not reachable at {url or base_url()}: "
                          f"{getattr(exc, 'reason', exc)}")


def stream(instruments=(), role="trader", url=None, idle_timeout=20):
    """The daemon's push stream (GET /stream), one event dict at a time:
    `hello` first (its `stream` is the id stream_instruments takes), then
    `tick`, `fill`, `order_status`, `connection` and `heartbeat` as they
    happen. Blocks between events, so it is read on a thread of its own.

    The daemon sends a heartbeat after any 5 s of silence, so `idle_timeout`
    seconds with nothing at all means the daemon or the connection is gone:
    that, a refusal and an unreachable daemon all raise BrokerError. Nothing
    is replayed after a reconnect; the reader must read the account's state
    again."""
    base = url or base_url()
    query = urllib.parse.urlencode({"role": role, "instruments": ",".join(str(i) for i in instruments)})
    try:
        resp = urllib.request.urlopen(f"{base}/stream?{query}", timeout=idle_timeout)
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read()).get("error")
        except ValueError:
            message = None
        raise BrokerError(message or f"broker daemon answered HTTP {exc.code}")
    except (urllib.error.URLError, OSError) as exc:
        raise BrokerError(f"the broker daemon is not reachable at {base}: {getattr(exc, 'reason', exc)}")
    try:
        with resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith("data: "):
                    yield json.loads(line[6:])
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise BrokerError(f"the broker daemon's stream ended: {exc!r}")
    raise BrokerError("the broker daemon closed the stream")


def stream_instruments(stream_id, add=(), remove=(), url=None, timeout=90):
    """Change which instruments' ticks an open stream is sent. Returns what
    became of each one added: {"instrument_id", "watching": true} or
    {"instrument_id", "error"}."""
    body = json.dumps({"add": list(add), "remove": list(remove)}).encode()
    req = urllib.request.Request(f"{url or base_url()}/stream/{stream_id}/instruments", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())["instruments"]
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read()).get("error")
        except ValueError:
            message = None
        raise BrokerError(message or f"broker daemon answered HTTP {exc.code}")
    except (urllib.error.URLError, OSError) as exc:
        raise BrokerError(f"the broker daemon is not reachable at {url or base_url()}: "
                          f"{getattr(exc, 'reason', exc)}")


def health(url=None, timeout=5):
    try:
        with urllib.request.urlopen(f"{url or base_url()}/health", timeout=timeout) as resp:
            return json.loads(resp.read())
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise BrokerError(f"the broker daemon is not reachable at {url or base_url()}: "
                          f"{getattr(exc, 'reason', exc)}")
