"""The one client of aitrader-control's HTTP API: control-mcp (the trader's
tools) and anything else that asks the control plane go through here.

    call("enter", {...})            -> the result, or ControlError
    reports(undelivered=True, wait=20)
"""

import json
import urllib.error
import urllib.parse
import urllib.request

from aitrader.broker import config as broker_config
from aitrader.control import ControlError, config

TIMEOUT_SEC = 180


def base_url():
    cfg = config.load()
    if cfg["control"] is None:
        raise ControlError(f"no control plane: {broker_config.absent('control')}")
    return config.base_url(cfg["control"])


def request(method, path, body=None, url=None, timeout=TIMEOUT_SEC):
    base = url or base_url()
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"{base}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read()).get("error")
        except ValueError:
            message = None
        raise ControlError(message or f"the control plane answered HTTP {exc.code}")
    except (urllib.error.URLError, OSError) as exc:
        raise ControlError(f"the control plane is not reachable at {base}: {getattr(exc, 'reason', exc)}")


def call(tool, args=None, url=None, timeout=TIMEOUT_SEC):
    return request("POST", f"/call/{tool}", {"args": args or {}}, url, timeout)["result"]


def alert(source, text, data=None, url=None):
    """Hand the trader something another service noticed (service.py /alert)."""
    return request("POST", "/alert", {"source": source, "text": text, "data": data}, url=url, timeout=10)


def sell(contract, url=None):
    """Close the whole position in a contract for the owner (service.py /sell)."""
    return request("POST", "/sell", {"contract": contract}, url=url, timeout=60)


def reports(after=0, limit=50, undelivered=False, wait=0.0, url=None):
    """Reports after id `after`; with `wait`, blocks up to that many seconds
    for the first one."""
    query = urllib.parse.urlencode({"after": after, "limit": limit, "undelivered": int(undelivered), "wait": wait})
    return request("GET", f"/reports?{query}", url=url, timeout=wait + 30)["reports"]


def delivered(up_to, url=None):
    return request("POST", "/delivered", {"up_to": up_to}, url, 30)


def delivered_ids(ids, url=None):
    """These reports and no others have reached the trader."""
    return request("POST", "/delivered", {"ids": ids}, url, 30)


def health(url=None, timeout=5):
    return request("GET", "/health", url=url, timeout=timeout)
