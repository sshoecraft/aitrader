"""The Alpaca backend of the broker daemon: an Alpaca brokerage account (US
stocks and crypto) through Alpaca's REST APIs and its two WebSocket streams
(trade updates; market data). broker.toml [alpaca] environment picks the
trading endpoint, and with it which money: the keys in secrets.toml [alpaca]
are issued for one of them.

Its method bodies come from /src/trader's trader/brokers/alpaca.py (0.17.0),
moved off the alpaca-py SDK onto plain REST:

  - the SDK validates every response against closed enums, and one asset on
    an exchange it did not know (TXSE, 2026-11-02) failed the whole asset
    list; here every response is read as JSON, fields passed through as
    Alpaca spells them;
  - the SDK sends requests with no timeout, and a stalled socket once wedged
    every thread of /src/trader; every request here has one;
  - the SDK's replace request refuses a fractional quantity; the REST call
    takes a string.

It speaks the broker's IBKR-shaped tool surface (tools.py), so the recorder,
the dashboard, the control plane and broker-mcp read Alpaca like any backend:

  contracts   stocks {"symbol" (Alpaca's spelling, BRK.B), "sec_type" STK,
              "exchange" SMART, "primary_exchange", "currency" USD}; crypto
              {"symbol" (the base, BTC), "sec_type" CRYPTO, "exchange" ALPACA,
              "currency" (the quote, USD)}; both carry "alpaca_symbol"
              (AAPL, BTC/USD), this backend's native id.
  orders      order_id = perm_id = Alpaca's order id. Status Submitted /
              PreSubmitted (a bracket leg held until its entry fills) /
              Filled / Cancelled / Inactive (rejected) / Replaced, with
              Alpaca's own word beside it (ib_status).
  executions  Alpaca's FILL activities, exec_id the activity id. Alpaca
              reports no realized P&L: it is computed by average cost
              (cost_basis.py).

What the daemon places is what it is asked for, and nothing it chose:

  - Alpaca takes no stop-market order on crypto. /src/trader's adapter sent
    such a stop as a stop-limit 0.5% through it; here the order is refused,
    naming STP LMT with the caller's own limit.
  - Alpaca has no bracket for crypto. /src/trader's adapter simulated one
    (market buy, wait, then a stop); here it is refused, naming the control
    plane's `enter` with exits, which holds a stop exactly as written.
  - A modify on Alpaca replaces the order: the replacement has a new id and
    the old one ends "replaced". The answer is the replacement, carrying the
    same order_ref; the old order reads Replaced with no order_ref, so
    nothing that tracks an order by its tag takes the replacement for a
    cancellation.

Roles: one API key serves every role. Each order this broker places carries
client_order_id "ai<client id>:<order_ref>:<8 hex>", so the role that placed
it is read off the order itself and survives a restart with nothing kept
locally. A bracket's legs carry ids Alpaca generates; they are recorded
under their entry's tag (<state_dir>/alpaca/legs.json). Orders placed by
anything else are listed and never modified or cancelled.

Fees: Alpaca charges no commission on stocks; its regulatory fees (FEE) and
crypto fees (CFEE, taken in the coin) are separate account activities tied
to no fill. They are not in an execution's commission or realized_pnl.
"""

import asyncio
import datetime as dt
import json
import logging
import math
import os
import threading
import time
import tomllib
import uuid
from zoneinfo import ZoneInfo

import requests
from websockets.sync.client import connect as ws_connect

from aitrader import __version__
from aitrader.broker import BrokerError as ToolError
from aitrader.broker.backends import session_hours
from aitrader.broker.backends.cost_basis import AverageCost

log = logging.getLogger("aitrader.broker.alpaca")

TRADING_HOSTS = {"paper": "paper-api.alpaca.markets", "live": "api.alpaca.markets"}
DATA_URL = "https://data.alpaca.markets"
DATA_STREAM = "wss://stream.data.alpaca.markets"
FEEDS = ("iex", "sip", "delayed_sip")
SECRETS_PATH = os.path.expanduser("~/.config/aitrader/secrets.toml")
UTC = dt.timezone.utc
ET = ZoneInfo("America/New_York")
HTTP_TIMEOUT_SEC = 30.0
# Alpaca allows 200 requests a minute on the trading API and (on the free
# plan) on the data API. Spaced at 0.3 s per host.
MIN_GAP_SEC = 0.3
ASSET_TTL_SEC = 6 * 3600
FILL_KEEP_DAYS = 35
CANONICAL_KEYS = ("sec_type", "symbol", "exchange", "currency", "local_symbol")

ORDER_TYPES = {"MKT": "market", "LMT": "limit", "STP": "stop", "STP LMT": "stop_limit", "TRAIL": "trailing_stop"}
SURFACE_TYPES = {v: k for k, v in ORDER_TYPES.items()}
TIFS = {"DAY": "day", "GTC": "gtc", "IOC": "ioc", "FOK": "fok", "OPG": "opg", "CLS": "cls"}
WORKING = {"new", "accepted", "pending_new", "accepted_for_bidding", "partially_filled", "pending_cancel",
           "pending_replace", "held", "calculated", "stopped", "suspended"}
BAR_UNITS = {"min": "Min", "mins": "Min", "hour": "Hour", "hours": "Hour", "day": "Day", "days": "Day",
             "week": "Week", "weeks": "Week", "month": "Month", "months": "Month"}
DURATION_UNITS = {"S": 1, "D": 86400, "W": 7 * 86400, "M": 31 * 86400, "Y": 366 * 86400}
TICK_KEYS = ("bid", "bid_size", "ask", "ask_size", "last", "last_size", "high", "low", "prior_close", "volume",
             "vwap")
SCANS = {"TOP_PERC_GAIN": ("movers", "gainers"), "TOP_PERC_LOSE": ("movers", "losers"),
         "MOST_ACTIVE": ("most-actives", "volume"), "TOP_TRADE_COUNT": ("most-actives", "trades")}
STOCKS_AND_CRYPTO = "Alpaca trades US stocks and crypto here"
NO_API = "Alpaca's API has no {what}"
#: Alpaca's refusal to replace an order it holds until the exchange opens.
HELD_FOR_OPEN = "cannot replace order in accepted status"
#: What an order is made of, as Alpaca lists it and takes it.
ORDER_FIELDS = ("symbol", "side", "type", "time_in_force", "qty", "limit_price", "stop_price", "trail_price",
                "trail_percent")


def num(x):
    if x in (None, ""):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def decimal_text(x):
    """A number as Alpaca takes it: a string, never rounded past what float
    already holds (1.1 stays "1.1", not "1.1000000000000001")."""
    return f"{float(x):.10f}".rstrip("0").rstrip(".")


def now_utc():
    return dt.datetime.now(UTC)


def parse_time(stamp):
    """Alpaca's RFC 3339 stamp (nanoseconds, Z or an offset) as an aware
    datetime, or None."""
    if not stamp:
        return None
    s = str(stamp).replace("Z", "+00:00")
    head, dot, rest = s.partition(".")
    if dot:
        # Only the digits right after the point are the fraction; the zone
        # (-05:00, +00:00) follows them.
        n = 0
        while n < len(rest) and rest[n].isdigit():
            n += 1
        s = f"{head}.{rest[:n][:6].ljust(6, '0')}{rest[n:]}"
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def iso(stamp):
    t = parse_time(stamp)
    return t.astimezone(UTC).isoformat() if t else None


def no_slash(symbol):
    return str(symbol).replace("/", "").upper()


def load_keys(path=SECRETS_PATH):
    """(api_key, secret_key) from secrets.toml [alpaca]."""
    try:
        with open(path, "rb") as f:
            section = tomllib.load(f).get("alpaca") or {}
    except FileNotFoundError:
        raise ToolError(f"{path} is missing: it needs [alpaca] api_key and secret_key")
    if not section.get("api_key") or not section.get("secret_key"):
        raise ToolError(f"{path} [alpaca] needs api_key and secret_key")
    return str(section["api_key"]), str(section["secret_key"])


def error_text(resp):
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:300]
    if isinstance(body, dict):
        code, message = body.get("code"), body.get("message")
        if message:
            return f"{message} (code {code})" if code else str(message)
    return json.dumps(body)[:300]


def tag_for(client_id, order_ref):
    """The client_order_id this broker gives an order: who placed it, its
    order_ref, and 8 hex that make it unique (Alpaca refuses a repeated
    client_order_id, and a replacement is a new order)."""
    ref = (order_ref or "aitrader")[:100]
    return f"ai{client_id}:{ref}:{uuid.uuid4().hex[:8]}"


def parse_tag(client_order_id):
    """(client id, order_ref) of a client_order_id this broker gave, else None."""
    s = str(client_order_id or "")
    head, sep, rest = s.partition(":")
    if not sep or not head.startswith("ai") or not head[2:].isdigit():
        return None
    ref, sep, suffix = rest.rpartition(":")
    if not sep or len(suffix) != 8:
        ref = rest
    return int(head[2:]), ref or "aitrader"


def surface_status(status):
    s = str(status or "").lower()
    if s == "filled":
        return "Filled"
    if s == "replaced":
        return "Replaced"
    if s in ("canceled", "cancelled", "expired", "done_for_day"):
        return "Cancelled"
    if s == "rejected":
        return "Inactive"
    if s == "held":
        return "PreSubmitted"
    return "Submitted"


# ── the session ──────────────────────────────────────────────────────

class Session:
    """The HTTP session: both API keys on every request, a timeout on every
    request, and one pacer per host."""

    def __init__(self, trading_url, api_key, secret_key):
        self.trading_url = trading_url
        self.api_key = api_key
        self.secret_key = secret_key
        self.http = requests.Session()
        self.http.headers.update({"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key,
                                  "User-Agent": f"aitrader/{__version__}"})
        self.pace_lock = threading.Lock()
        self.last_sent = {}
        self.healthy = False
        self.error = None
        self.reconnects = 0
        self.connected_at = None

    def mark(self, ok, error=None):
        if ok and not self.healthy:
            if self.connected_at is not None:
                self.reconnects += 1
            self.connected_at = now_utc().isoformat()
        self.healthy = ok
        self.error = None if ok else error

    def pace(self, host):
        with self.pace_lock:
            wait = self.last_sent.get(host, 0.0) + MIN_GAP_SEC - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.last_sent[host] = time.monotonic()

    def request(self, method, url, params=None, body=None, missing_ok=False):
        host = url.split("/")[2]
        self.pace(host)
        try:
            resp = self.http.request(method, url, params=params, json=body, timeout=HTTP_TIMEOUT_SEC)
        except requests.RequestException as exc:
            self.mark(False, str(exc))
            raise ToolError(f"Alpaca did not answer: {exc}")
        if resp.status_code == 404 and missing_ok:
            self.mark(True)
            return None
        if resp.status_code >= 400:
            if resp.status_code in (401, 403) and "subscription" not in resp.text.lower():
                self.mark(False, error_text(resp))
            raise ToolError(f"Alpaca {resp.status_code}: {error_text(resp)}")
        self.mark(True)
        if not resp.content:
            return None
        try:
            return resp.json()
        except ValueError:
            raise ToolError(f"Alpaca answered {method} {url.split('/', 3)[-1]} with no JSON")

    def trading(self, method, path, params=None, body=None, missing_ok=False):
        return self.request(method, f"{self.trading_url}/v2{path}", params, body, missing_ok)

    def data(self, path, params=None):
        return self.request("GET", f"{DATA_URL}{path}", params)


class Conn:
    def __init__(self, role, client_id):
        self.role = role
        self.client_id = client_id


# ── the backend's state: assets, legs, fills, hours ──────────────────

class Assets:
    """Alpaca's asset rows by symbol (no slash, upper case), read once per
    ASSET_TTL_SEC; the whole active list for search_symbols."""

    def __init__(self, session):
        self.session = session
        self.lock = threading.Lock()
        self.rows = {}
        self.by_id = {}
        self.listing = (0.0, [])

    def keep(self, row):
        self.rows[no_slash(row["symbol"])] = (time.time() + ASSET_TTL_SEC, row)
        self.by_id[str(row.get("id"))] = row
        return row

    def get(self, symbol, fresh=False):
        """The row kept, or with `fresh` the one Alpaca has now."""
        key = no_slash(symbol)
        with self.lock:
            hit = self.rows.get(key)
            if hit and not fresh and time.time() < hit[0]:
                return hit[1]
        row = self.session.trading("GET", f"/assets/{key}", missing_ok=True)
        if not row:
            raise ToolError(f"Alpaca lists no asset {symbol!r}")
        with self.lock:
            return self.keep(row)

    def of_id(self, asset_id):
        row = self.by_id.get(str(asset_id))
        if row is None:
            row = self.session.trading("GET", f"/assets/{asset_id}", missing_ok=True)
            if not row:
                raise ToolError(f"Alpaca lists no asset {asset_id!r}")
            with self.lock:
                self.keep(row)
        return row

    def active(self):
        with self.lock:
            until, rows = self.listing
            if time.time() < until:
                return rows
        rows = self.session.trading("GET", "/assets", {"status": "active"}) or []
        with self.lock:
            self.listing = (time.time() + ASSET_TTL_SEC, rows)
        return rows


def contract_of(asset):
    """The surface's contract for an Alpaca asset row."""
    symbol = str(asset.get("symbol") or "")
    if str(asset.get("class") or "") == "crypto":
        base, _, quote = symbol.partition("/")
        c = {"symbol": base, "sec_type": "CRYPTO", "exchange": "ALPACA", "currency": quote or "USD"}
    else:
        c = {"symbol": symbol, "sec_type": "STK", "exchange": "SMART",
             "primary_exchange": asset.get("exchange") or None, "currency": "USD"}
    c.update(local_symbol=symbol, alpaca_symbol=symbol, long_name=asset.get("name") or None)
    return {k: v for k, v in c.items() if v is not None}


def quick_contract(symbol):
    """A contract for a symbol a list named, without reading its asset row
    (a scanner's rows, which name stocks only)."""
    return {"symbol": symbol, "sec_type": "STK", "exchange": "SMART", "currency": "USD",
            "local_symbol": symbol, "alpaca_symbol": symbol}


class Legs:
    """Which order each bracket leg belongs to: leg id -> its entry's id,
    kept so a leg (whose client_order_id Alpaca generated) is known as this
    broker's after a restart."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.parents = {}
        if os.path.exists(path):
            with open(path) as f:
                self.parents = json.load(f)

    def record(self, order):
        legs = [str(leg.get("id")) for leg in (order.get("legs") or []) if leg.get("id")]
        self.adopt(legs, str(order.get("id")))

    def adopt(self, leg_ids, parent_id):
        """These legs belong to that entry (a replaced leg's replacement
        included)."""
        with self.lock:
            fresh = [leg for leg in leg_ids if self.parents.get(leg) != parent_id]
            if not fresh:
                return
            for leg in fresh:
                self.parents[leg] = parent_id
            tmp = f"{self.path}.tmp"
            with open(tmp, "w") as f:
                json.dump(self.parents, f)
            os.replace(tmp, self.path)


class Hours:
    """US stock sessions from Alpaca's calendar: each trading day's regular
    session (open/close) and every session it trades (session_open/
    session_close, pre-market through after-hours). Holidays are the
    weekdays the calendar leaves out; early closes carry their own times.
    Read once per ET day. Crypto trades continuously."""

    def __init__(self, session):
        self.session = session
        self.lock = threading.Lock()
        self.cache = {}

    def calendar(self, start, end):
        key = (start.isoformat(), end.isoformat())
        today = now_utc().astimezone(ET).date().isoformat()
        with self.lock:
            hit = self.cache.get(key)
            if hit and hit[0] == today:
                return hit[1]
        rows = self.session.trading("GET", "/calendar", {"start": start.isoformat(), "end": end.isoformat()}) or []
        with self.lock:
            self.cache[key] = (today, rows)
        return rows

    @staticmethod
    def stamp(day, hhmm):
        digits = str(hhmm).replace(":", "")
        local = dt.datetime(day.year, day.month, day.day, int(digits[:2]), int(digits[2:4]), tzinfo=ET)
        return local.astimezone(UTC)

    def stock(self, start=None, end=None):
        """(trading windows, regular windows, closed weekdays, covered until)."""
        today = now_utc().astimezone(ET).date()
        start = start or today - dt.timedelta(days=1)
        end = end or today + dt.timedelta(days=14)
        trading, regular, open_days = [], [], set()
        for row in self.calendar(start, end):
            day = dt.date.fromisoformat(str(row["date"]))
            open_days.add(day)
            o, c = self.stamp(day, row["open"]), self.stamp(day, row["close"])
            regular.append((o, c))
            if row.get("session_open") and row.get("session_close"):
                trading.append((self.stamp(day, row["session_open"]), self.stamp(day, row["session_close"])))
            else:
                trading.append((o, c))
        closed = []
        d = start
        while d <= end:
            if d.weekday() < 5 and d not in open_days:
                closed.append(d.isoformat())
            d += dt.timedelta(days=1)
        covered = dt.datetime(end.year, end.month, end.day, tzinfo=ET) + dt.timedelta(days=1)
        return sorted(trading), sorted(regular), closed, covered.astimezone(UTC)

    @staticmethod
    def crypto(days=15):
        """Continuous: one window from the start of today (UTC) to `days` on."""
        start = now_utc().replace(hour=0, minute=0, second=0, microsecond=0)
        windows = [(start, start + dt.timedelta(days=days))]
        return windows, windows, [], windows[0][1]

    @staticmethod
    def render(windows, zone):
        """Windows in IBKR's trading-hours string, in `zone`."""
        parts = []
        for o, c in windows:
            a, b = o.astimezone(zone), c.astimezone(zone)
            parts.append(f"{a:%Y%m%d}:{a:%H%M}-{b:%Y%m%d}:{b:%H%M}")
        return ";".join(parts)


class FillLedger:
    """Alpaca's FILL activities (each an execution, exec_id the activity id),
    kept with realized P&L by average cost. The cost basis starts from the
    account's positions the first time this runs; fills from before then
    have no realized P&L. Every fill seen is kept FILL_KEEP_DAYS."""

    def __init__(self, path, backend):
        self.path = path
        self.backend = backend
        self.lock = threading.Lock()
        self.state = {"seeded": False, "seen": {}, "basis": {}, "fills": [], "after": None}
        if os.path.exists(path):
            with open(path) as f:
                self.state = json.load(f)

    def save(self):
        cutoff = (now_utc() - dt.timedelta(days=FILL_KEEP_DAYS)).isoformat()
        self.state["fills"] = [r for r in self.state["fills"] if (r.get("time") or "") >= cutoff]
        self.state["seen"] = {k: v for k, v in self.state["seen"].items() if (v or "") >= cutoff}
        tmp = f"{self.path}.tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f)
        os.replace(tmp, self.path)

    def activities(self):
        after = self.state.get("after") or (now_utc() - dt.timedelta(days=FILL_KEEP_DAYS)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        rows, token = [], None
        while True:
            params = {"after": after, "direction": "asc", "page_size": 100}
            if token:
                params["page_token"] = token
            page = self.backend.session.trading("GET", "/account/activities/FILL", params) or []
            if not isinstance(page, list) or not page:
                break
            rows.extend(page)
            if len(page) < 100:
                break
            token = page[-1].get("id")
        return rows

    def sync(self):
        """Read new fills, and push each once, whoever asked: the trade stream or
        a call of the trader's own. The first run's are the account's past and
        are kept without being pushed."""
        new, seeding = self.read_new()
        for row in [] if seeding else new:
            self.backend.emit("fill", {"role": "all", "connection": "alpaca", **row})
        return new

    def read_new(self):
        """(the new rows, oldest first; whether this is the first run)."""
        with self.lock:
            fresh = [a for a in self.activities() if a.get("id") and a["id"] not in self.state["seen"]
                     and (num(a.get("qty")) or 0) > 0]
            fresh.sort(key=lambda a: (a.get("transaction_time") or "", a["id"]))
            seeding = not self.state["seeded"]
            basis = AverageCost(self.state["basis"])
            if seeding:
                for p in self.backend.session.trading("GET", "/positions") or []:
                    qty = abs(num(p.get("qty")) or 0.0) * (-1 if str(p.get("side")) == "short" else 1)
                    basis.seed(self.backend.symbol_of_position(p), qty, num(p.get("avg_entry_price")))
            new = []
            for a in fresh:
                asset = self.backend.assets.get(a.get("symbol"))
                symbol = asset["symbol"]
                qty, price = num(a.get("qty")), num(a.get("price"))
                side = "BOT" if str(a.get("side") or "").lower() == "buy" else "SLD"
                realized = None if seeding else basis.apply(symbol, side, qty, price, None, 1.0)
                owner = self.backend.owner_of(a.get("order_id"))
                when = iso(a.get("transaction_time")) or now_utc().isoformat()
                row = {"exec_id": a["id"], "time": when, "contract": contract_of(asset), "side": side,
                       "shares": qty, "price": price, "order_id": a.get("order_id"), "perm_id": a.get("order_id"),
                       "client_id": owner[0] if owner else None, "order_ref": owner[1] if owner else None,
                       "realized_pnl": realized}
                row = {k: v for k, v in row.items() if v is not None}
                self.state["seen"][a["id"]] = when
                self.state["fills"].append(row)
                new.append(row)
                self.state["after"] = a.get("transaction_time") or self.state.get("after")
            self.state["seeded"] = True
            if new or seeding:
                self.save()
            return new, seeding


# ── the streams ──────────────────────────────────────────────────────

class TradeStream:
    """Alpaca's trade-updates stream: every change to an order of the
    account, pushed as order_status, and its fills, pushed as fill once the
    FILL activity is readable (fills are read from one place, the
    activities, so the stream and the recorder give a fill one exec_id).
    Reopened whenever it closes."""

    def __init__(self, backend):
        self.backend = backend
        self.stopping = threading.Event()
        self.last_message = None

    def run(self):
        backoff = 1.0
        url = f"wss://{self.backend.host}/stream"
        while not self.stopping.is_set():
            try:
                with ws_connect(url, open_timeout=15, close_timeout=5, max_size=None) as ws:
                    ws.send(json.dumps({"action": "auth", "key": self.backend.session.api_key,
                                        "secret": self.backend.session.secret_key}))
                    reply = self.decode(ws.recv(timeout=15))
                    status = ((reply.get("data") or {}).get("status") or "")
                    if status != "authorized":
                        raise ToolError(f"trade stream not authorized: {reply.get('data')}")
                    ws.send(json.dumps({"action": "listen", "data": {"streams": ["trade_updates"]}}))
                    self.backend.connected(True)
                    backoff = 1.0
                    while not self.stopping.is_set():
                        try:
                            raw = ws.recv(timeout=30)
                        except TimeoutError:
                            continue
                        self.last_message = time.time()
                        msg = self.decode(raw)
                        if msg.get("stream") == "trade_updates":
                            self.on_update(msg.get("data") or {})
            except Exception as exc:
                self.backend.connected(False, f"trade stream: {exc}")
                log.warning("Alpaca trade stream: %s; reopening in %.0f s", exc, backoff)
                self.stopping.wait(backoff)
                backoff = min(backoff * 2, 60.0)

    @staticmethod
    def decode(raw):
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        try:
            return json.loads(raw)
        except ValueError:
            return {}

    def on_update(self, data):
        order = data.get("order") or {}
        if not order.get("id"):
            return
        b = self.backend
        b.legs.record(order)
        b.emit("order_status", {"role": "all", "connection": "alpaca", "order": b.order_dict(order)})
        if data.get("event") in ("fill", "partial_fill"):
            for row in b.fills_for(order):
                b.emit("fill", {"role": "all", "connection": "alpaca", **row})


class QuoteStream:
    """One market-data WebSocket (stocks on the configured feed, or crypto):
    trades, quotes and daily bars of the watched symbols, merged into what is
    known of each and pushed as tick events. The session's volume and range
    start from the symbol's snapshot and move with each trade; a daily-bar
    message replaces them with Alpaca's own figures."""

    def __init__(self, backend, url):
        self.backend = backend
        self.url = url
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.watched = set()
        self.known = {}
        self.ws = None
        self.thread = None

    def start(self):
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self.run, name=f"alpaca-data-{self.url.rsplit('/', 1)[-1]}",
                                           daemon=True)
            self.thread.start()

    def send(self, message):
        with self.lock:
            ws = self.ws
        if ws is not None:
            ws.send(json.dumps(message))

    def channels(self, symbols):
        return {"trades": symbols, "quotes": symbols, "dailyBars": symbols}

    def watch(self, symbol, seed):
        with self.lock:
            self.watched.add(symbol)
            self.known[symbol] = {k: v for k, v in (seed or {}).items() if k in TICK_KEYS and v is not None}
        self.start()
        self.send({"action": "subscribe", **self.channels([symbol])})
        self.push(symbol)

    def unwatch(self, symbols):
        with self.lock:
            gone = [s for s in symbols if s in self.watched]
            self.watched.difference_update(gone)
            for s in gone:
                self.known.pop(s, None)
        if gone:
            self.send({"action": "unsubscribe", **self.channels(gone)})

    def push(self, symbol):
        with self.lock:
            known = dict(self.known.get(symbol) or {})
        if known:
            self.backend.emit("tick", {"role": "all", "native_id": symbol, **known,
                                       "data": "delayed" if self.url.endswith("delayed_sip") else "live"})

    def on_message(self, m):
        kind, symbol = m.get("T"), m.get("S")
        if kind == "error":
            for s in list(self.watched):
                self.backend.emit("tick_error", {"role": "all", "native_id": s,
                                                 "error": f"Alpaca data stream: {m.get('msg')} (code {m.get('code')})"})
            return
        if symbol not in self.watched or kind not in ("t", "q", "d"):
            return
        with self.lock:
            k = self.known.setdefault(symbol, {})
            if kind == "t":
                price, size = num(m.get("p")), num(m.get("s"))
                if price is None:
                    return
                k.update(last=price, last_size=size)
                k["high"] = price if k.get("high") is None else max(k["high"], price)
                k["low"] = price if k.get("low") is None else min(k["low"], price)
                if size is not None and k.get("volume") is not None:
                    k["volume"] = k["volume"] + size
            elif kind == "q":
                k.update({key: v for key, v in (("bid", num(m.get("bp"))), ("bid_size", num(m.get("bs"))),
                                                 ("ask", num(m.get("ap"))), ("ask_size", num(m.get("as"))))
                          if v is not None})
            else:
                k.update({key: v for key, v in (("high", num(m.get("h"))), ("low", num(m.get("l"))),
                                                 ("volume", num(m.get("v"))), ("vwap", num(m.get("vw"))))
                          if v is not None})
        self.push(symbol)

    def run(self):
        backoff = 1.0
        while not self.stopping.is_set():
            try:
                with ws_connect(self.url, open_timeout=15, close_timeout=5, max_size=None) as ws:
                    TradeStream.decode(ws.recv(timeout=15))           # [{"T":"success","msg":"connected"}]
                    ws.send(json.dumps({"action": "auth", "key": self.backend.session.api_key,
                                        "secret": self.backend.session.secret_key}))
                    reply = TradeStream.decode(ws.recv(timeout=15))
                    if not any(isinstance(r, dict) and r.get("msg") == "authenticated" for r in reply or []):
                        raise ToolError(f"data stream not authenticated: {reply}")
                    with self.lock:
                        self.ws = ws
                        symbols = sorted(self.watched)
                    if symbols:
                        ws.send(json.dumps({"action": "subscribe", **self.channels(symbols)}))
                    backoff = 1.0
                    while not self.stopping.is_set():
                        try:
                            raw = ws.recv(timeout=30)
                        except TimeoutError:
                            continue
                        msgs = TradeStream.decode(raw)
                        for m in msgs if isinstance(msgs, list) else [msgs]:
                            if isinstance(m, dict):
                                self.on_message(m)
            except Exception as exc:
                with self.lock:
                    self.ws = None
                    watched = list(self.watched)
                for s in watched:
                    self.backend.emit("tick_error", {"role": "all", "native_id": s,
                                                     "error": f"Alpaca's quote stream is down: {exc}"})
                log.warning("Alpaca data stream %s: %s; reopening in %.0f s", self.url, exc, backoff)
                self.stopping.wait(backoff)
                backoff = min(backoff * 2, 60.0)


# ── the backend the daemon loads ─────────────────────────────────────

class Backend:
    """Alpaca for the daemon: one key for every role, the trade-updates
    stream for order status and fills, and a market-data stream per asset
    class for watched quotes."""

    name = "alpaca"

    def __init__(self, cfg, state_dir, emit):
        environment = str(cfg.get("environment") or "").lower()
        if environment not in TRADING_HOSTS:
            raise ValueError(f"broker.toml [alpaca] environment must be one of {sorted(TRADING_HOSTS)}")
        self.quote_feed = str(cfg.get("quote_feed") or "iex").lower()
        self.bars_feed = str(cfg.get("bars_feed") or "iex").lower()
        if self.quote_feed not in FEEDS:
            raise ValueError(f"broker.toml [alpaca] quote_feed must be one of {list(FEEDS)}")
        if self.bars_feed not in ("iex", "sip"):
            raise ValueError("broker.toml [alpaca] bars_feed must be iex or sip (Alpaca serves no "
                             "delayed_sip bars)")
        roles = dict(cfg.get("roles") or {})
        if "trader" not in roles:
            raise ValueError("broker.toml [alpaca.roles] needs trader = <number>")
        self.host = TRADING_HOSTS[environment]
        api_key, secret_key = load_keys()
        self.session = Session(f"https://{self.host}", api_key, secret_key)
        self.state_dir = os.path.join(state_dir, "alpaca")
        os.makedirs(self.state_dir, exist_ok=True)
        self.emit = emit
        self.conns = {role: Conn(role, int(cid)) for role, cid in roles.items()}
        self.assets = Assets(self.session)
        self.legs = Legs(os.path.join(self.state_dir, "legs.json"))
        self.hours = Hours(self.session)
        self.fills = FillLedger(os.path.join(self.state_dir, "fills.json"), self)
        self.tags = {}
        self.stood_in = set()       # orders cancelled for a new one that takes their place
        self.account_numbers = []
        self.trade_stream = TradeStream(self)
        self.stock_stream = QuoteStream(self, f"{DATA_STREAM}/v2/{self.quote_feed}")
        self.crypto_stream = QuoteStream(self, f"{DATA_STREAM}/v1beta3/crypto/us")
        self.was_up = None

    # -- lifecycle --------------------------------------------------------

    def start(self, timeout=30):
        try:
            self.load_account_numbers()
            self.connected(True)
        except Exception as exc:
            log.error("Alpaca not ready yet (%s); the trade stream retries in the background", exc)
        threading.Thread(target=self.trade_stream.run, name="alpaca-trade-stream", daemon=True).start()

    def stop(self):
        for s in (self.trade_stream, self.stock_stream, self.crypto_stream):
            s.stopping.set()

    def connected(self, up, error=None):
        self.session.mark(up, error)
        if up != self.was_up:
            self.was_up = up
            self.emit("connection", {"role": "all", "connection": "alpaca", "state": "up" if up else "down",
                                     **({"error": error} if error else {})})

    def load_account_numbers(self):
        a = self.session.trading("GET", "/account") or {}
        self.account_numbers = [str(v) for v in (a.get("account_number"), a.get("id")) if v]
        return a

    # -- the daemon's contract --------------------------------------------

    def connection(self, role):
        try:
            return self.conns[role]
        except KeyError:
            raise ToolError(f"unknown role {role!r}; broker.toml [alpaca.roles] has {sorted(self.conns)}")

    def by_client(self, client_id):
        return next((c for c in self.conns.values() if c.client_id == int(client_id)), None)

    async def call_tool(self, role, tool, args, client_id=None):
        fn = getattr(self, f"tool_{tool}", None)
        if fn is None:
            raise ToolError(f"unknown tool {tool!r}")
        conn = (self.by_client(client_id) if client_id is not None else None) or self.connection(role)
        try:
            return await asyncio.wait_for(asyncio.to_thread(fn, conn, **args), 90)
        except asyncio.TimeoutError:
            raise ToolError("Alpaca did not answer within 90 s")

    async def watch(self, role, specs):
        def go():
            out = []
            for spec in specs:
                try:
                    asset = self.resolve(spec)
                    symbol = asset["symbol"]
                    seed = self.snapshots([asset]).get(symbol) or {}
                    stream = self.crypto_stream if asset.get("class") == "crypto" else self.stock_stream
                    stream.watch(symbol, seed)
                    out.append({"native_id": symbol, "contract": contract_of(asset)})
                except ToolError as exc:
                    out.append({"error": str(exc)})
            return out
        return await asyncio.to_thread(go)

    async def unwatch(self, role, native_ids):
        ids = list(native_ids)
        await asyncio.to_thread(self.stock_stream.unwatch, [s for s in ids if "/" not in s])
        await asyncio.to_thread(self.crypto_stream.unwatch, [s for s in ids if "/" in s])

    def identify(self, d):
        if isinstance(d, dict) and d.get("alpaca_symbol") and d.get("sec_type"):
            return str(d["alpaca_symbol"]), {k: d.get(k) for k in CANONICAL_KEYS}
        return None

    def native_spec(self, instrument, native_id):
        if native_id:
            return {"alpaca_symbol": native_id}
        return {k: instrument[k] for k in ("symbol", "sec_type", "currency") if instrument.get(k)}

    def order_identity(self, d):
        if isinstance(d, dict) and d.get("perm_id") and "status" in d and "action" in d:
            return str(d["perm_id"]), d.get("order_id"), d.get("client_id")
        return None

    def account_ids(self):
        return list(self.account_numbers)

    def health(self):
        s = self.session
        return {role: {"client_id": c.client_id, "healthy": s.healthy, "reconnects": s.reconnects,
                       "connected_at": s.connected_at, "error": s.error}
                for role, c in self.conns.items()}

    # -- contracts --------------------------------------------------------

    def resolve(self, spec):
        """The Alpaca asset row a contract spec names."""
        if not isinstance(spec, dict):
            raise ToolError(f"a contract spec is a dict, got {spec!r}")
        if spec.get("alpaca_symbol"):
            return self.assets.get(spec["alpaca_symbol"])
        if spec.get("con_id"):
            raise ToolError("con_id is IBKR's; name the contract by symbol (and sec_type CRYPTO for a coin)")
        sec_type = str(spec.get("sec_type") or "STK").upper()
        symbol = str(spec.get("local_symbol") or spec.get("symbol") or "").strip().upper()
        if not symbol:
            raise ToolError("the contract spec names no symbol")
        if sec_type == "CRYPTO" or "/" in symbol:
            if "/" not in symbol:
                symbol = f"{symbol}/{str(spec.get('currency') or 'USD').upper()}"
        elif sec_type == "STK":
            symbol = symbol.replace(" ", ".")           # IBKR's BRK B is Alpaca's BRK.B
        else:
            raise ToolError(f"{STOCKS_AND_CRYPTO}; sec_type {sec_type} is not offered")
        return self.assets.get(symbol)

    def tradable(self, spec):
        """Whether Alpaca marks the asset a spec names tradable; None when its
        row does not say."""
        asset = self.resolve(spec)
        if asset.get("tradable") is False:
            # Read again: a row is kept for hours, and an entry is refused on
            # this answer, which must not outlast Alpaca's own.
            asset = self.assets.get(asset["symbol"], fresh=True)
        return asset.get("tradable")

    def symbol_of_position(self, p):
        """A position's symbol as Alpaca spells it elsewhere (positions name a
        coin BTCUSD; orders and data BTC/USD)."""
        if str(p.get("asset_class")) == "crypto" and p.get("asset_id"):
            return self.assets.of_id(p["asset_id"])["symbol"]
        return str(p.get("symbol"))

    # -- orders -----------------------------------------------------------

    def owner_of(self, order_id, order=None):
        """(client id, order_ref) of an order this broker placed, else None:
        its own tag, or for a bracket leg its entry's."""
        if not order_id:
            return None
        oid = str(order_id)
        if oid in self.tags:
            return self.tags[oid]
        parent = self.legs.parents.get(oid)
        if parent:
            found = self.owner_of(parent)
        else:
            if order is None:
                order = self.session.trading("GET", f"/orders/{oid}", missing_ok=True) or {}
            found = parse_tag(order.get("client_order_id"))
        # A bracket leg's client_order_id is Alpaca's own, so it reads as
        # nobody's until its entry's answer has recorded the legs; the stream
        # can deliver the leg's first event before that. Nobody is not cached
        # for a leg, or the leg would stay nobody's for the process's life.
        leg_unknown = found is None and str((order or {}).get("order_class") or "") in ("bracket", "oto", "oco")
        if (found is not None or order is not None) and not leg_unknown:
            self.tags[oid] = found
        return found

    def order_dict(self, o, mine_id=None, parent=None):
        oid = str(o.get("id"))
        owner = self.owner_of(parent.get("id"), parent) if parent else self.owner_of(oid, o)
        try:
            contract = contract_of(self.assets.get(o.get("symbol")))
        except ToolError:
            contract = quick_contract(str(o.get("symbol")))
        status = surface_status(o.get("status"))
        if status == "Cancelled" and oid in self.stood_in:
            status = "Replaced"
        qty = num(o.get("qty"))
        filled = num(o.get("filled_qty")) or 0.0
        ot = SURFACE_TYPES.get(str(o.get("type") or o.get("order_type") or "").lower(), o.get("type"))
        d = {"order_id": oid, "perm_id": oid, "client_id": owner[0] if owner else None,
             "contract": contract, "action": "BUY" if str(o.get("side")).lower() == "buy" else "SELL",
             "quantity": qty, "cash_quantity": num(o.get("notional")), "order_type": ot,
             "limit_price": num(o.get("limit_price")), "stop_price": num(o.get("stop_price")),
             "trail_amount": num(o.get("trail_price")), "trail_percent": num(o.get("trail_percent")),
             # IBKR's meaning: where the trailing stop now triggers (Alpaca's
             # stop_price); the price it trails from is the high-water mark.
             "trail_stop_price": num(o.get("stop_price")) if ot == "TRAIL" else None,
             "trail_high_water": num(o.get("hwm")) if ot == "TRAIL" else None,
             "tif": str(o.get("time_in_force") or "").upper() or None,
             "outside_rth": bool(o.get("extended_hours")),
             "order_ref": (owner[1] if owner else None) if status != "Replaced" else None,
             "status": status, "ib_status": o.get("status"), "filled": filled,
             "remaining": None if qty is None else round(qty - filled, 9),
             "avg_fill_price": num(o.get("filled_avg_price")),
             # A leg listed or replaced on its own carries no link to its
             # entry at Alpaca; the link is the one Legs kept.
             "parent_id": str(parent["id"]) if parent else self.legs.parents.get(oid),
             "linked": [{"order_id": str(leg.get("id"))} for leg in (o.get("legs") or [])] or None,
             "replaces": o.get("replaces") or None, "replaced_by": o.get("replaced_by") or None,
             "submitted_at": iso(o.get("submitted_at")), "filled_at": iso(o.get("filled_at"))}
        if mine_id is not None:
            d["mine"] = bool(owner) and owner[0] == mine_id
        return {k: v for k, v in d.items() if v is not None}

    def flatten(self, orders, mine_id=None):
        out = []
        for o in orders or []:
            self.legs.record(o)
            out.append(self.order_dict(o, mine_id))
            for leg in o.get("legs") or []:
                out.append(self.order_dict(leg, mine_id, parent=o))
        return out

    def mine_or_refuse(self, conn, order_id):
        order = self.session.trading("GET", f"/orders/{order_id}", missing_ok=True)
        if not order:
            raise ToolError(f"Alpaca has no order {order_id}")
        owner = self.owner_of(order_id, order)
        if not owner or owner[0] != conn.client_id:
            raise ToolError(f"order {order_id} was not placed by this connection; it is never modified or "
                            "cancelled from here")
        return order, owner

    def order_body(self, conn, contract, action, quantity, order_type, limit_price, stop_price, trail_amount,
                   trail_percent, tif, outside_rth, order_ref, cash_quantity):
        asset = self.resolve(contract)
        crypto = asset.get("class") == "crypto"
        action = str(action).upper()
        if action not in ("BUY", "SELL"):
            raise ToolError(f"action must be BUY or SELL, got {action!r}")
        ot = str(order_type or "").upper().replace("_", " ")
        if ot not in ORDER_TYPES:
            raise ToolError(f"order_type at Alpaca: one of {list(ORDER_TYPES)}, got {order_type!r}")
        if crypto and ot == "STP":
            raise ToolError("Alpaca takes no stop-market order on crypto: send order_type \"STP LMT\" with "
                            "stop_price and your own limit_price")
        tif_key = str(tif or "DAY").upper()
        if tif_key not in TIFS:
            raise ToolError(f"tif at Alpaca: one of {list(TIFS)}, got {tif!r}")
        if crypto and tif_key not in ("GTC", "IOC"):
            raise ToolError(f"Alpaca takes crypto orders GTC or IOC only, not {tif_key}: pass tif \"GTC\" or \"IOC\"")
        if (quantity is None) == (cash_quantity is None):
            raise ToolError("give quantity or cash_quantity, one of them")
        body = {"symbol": asset["symbol"], "side": action.lower(), "type": ORDER_TYPES[ot],
                "time_in_force": TIFS[tif_key], "client_order_id": tag_for(conn.client_id, order_ref)}
        if quantity is not None:
            if float(quantity) <= 0:
                raise ToolError("quantity must be positive")
            body["qty"] = decimal_text(quantity)
        else:
            if float(cash_quantity) <= 0:
                raise ToolError("cash_quantity must be positive")
            body["notional"] = decimal_text(cash_quantity)
        if ot in ("LMT", "STP LMT"):
            if limit_price is None:
                raise ToolError(f"{ot} needs limit_price")
            body["limit_price"] = decimal_text(limit_price)
        if ot in ("STP", "STP LMT"):
            if stop_price is None:
                raise ToolError(f"{ot} needs stop_price")
            body["stop_price"] = decimal_text(stop_price)
        if ot == "TRAIL":
            if (trail_amount is None) == (trail_percent is None):
                raise ToolError("TRAIL needs trail_amount or trail_percent, one of them")
            if trail_amount is not None:
                body["trail_price"] = decimal_text(trail_amount)
            else:
                body["trail_percent"] = decimal_text(trail_percent)
        if outside_rth and ot not in ("STP", "STP LMT", "TRAIL"):
            # Alpaca takes extended_hours on a limit order alone and refuses any
            # other with it. A stop refused leaves the position with none, so a
            # stop is sent without it: it triggers in regular hours, and outside
            # them the control plane acts on it. A market order keeps it and is
            # refused: sent without, it would wait for the next open.
            body["extended_hours"] = True
        return body, asset

    def placed(self, conn, order):
        """Remember who placed an order (and its legs) before anything asks."""
        tag = parse_tag(order.get("client_order_id"))
        if tag:
            self.tags[str(order["id"])] = tag
        self.legs.record(order)

    def open_rows(self, symbol=None):
        """Every working order, a bracket's held legs included: once a
        bracket's entry has filled, Alpaca's open listing shows its target
        leg alone and leaves out the stop it holds until then (seen on paper,
        2026-12-14). Those are read from the entry, which this broker knows
        from Legs."""
        params = {"status": "open", "nested": "true", "limit": 500}
        if symbol:
            params["symbols"] = symbol
        rows = self.session.trading("GET", "/orders", params) or []
        listed = set()
        for o in rows:
            listed.add(str(o.get("id")))
            listed.update(str(leg.get("id")) for leg in (o.get("legs") or []))
        entries = {self.legs.parents[i] for i in listed if i in self.legs.parents} - listed
        for entry_id in sorted(entries):
            entry = self.session.trading("GET", f"/orders/{entry_id}", {"nested": "true"}, missing_ok=True) or {}
            for leg in entry.get("legs") or []:
                if str(leg.get("id")) not in listed and str(leg.get("status")) in WORKING:
                    rows.append(leg)
                    listed.add(str(leg.get("id")))
        return rows

    def wait_ended(self, order_ids, seconds=5.0):
        """Wait until none of these orders is still working (a cancel
        acknowledged is not yet a cancel done); the ones still working."""
        left = set(order_ids)
        deadline = time.monotonic() + seconds
        while left and time.monotonic() < deadline:
            open_ids = set()
            for o in self.open_rows():
                open_ids.add(str(o.get("id")))
                open_ids.update(str(leg.get("id")) for leg in (o.get("legs") or []))
            left &= open_ids
            if left:
                time.sleep(0.5)
        return left

    def cancel_ids(self, order_ids):
        for oid in order_ids:
            self.session.trading("DELETE", f"/orders/{oid}", missing_ok=True)

    # -- market data ------------------------------------------------------

    def snapshots(self, assets):
        """{alpaca symbol: the surface's quote fields} from Alpaca's snapshots."""
        stocks = [a["symbol"] for a in assets if a.get("class") != "crypto"]
        coins = [a["symbol"] for a in assets if a.get("class") == "crypto"]
        got = {}
        for i in range(0, len(stocks), 100):
            batch = stocks[i:i + 100]
            data = self.session.data("/v2/stocks/snapshots", {"symbols": ",".join(batch), "feed": self.quote_feed})
            for sym, snap in (data or {}).items():
                got[sym] = self.snapshot_fields(snap, "delayed" if self.quote_feed == "delayed_sip" else "live",
                                                self.quote_feed)
        if coins:
            data = self.session.data("/v1beta3/crypto/us/snapshots", {"symbols": ",".join(coins)})
            for sym, snap in ((data or {}).get("snapshots") or {}).items():
                got[sym] = self.snapshot_fields(snap, "live", "alpaca crypto")
        return got

    @staticmethod
    def snapshot_fields(snap, data, feed):
        trade = (snap or {}).get("latestTrade") or {}
        quote = (snap or {}).get("latestQuote") or {}
        day = (snap or {}).get("dailyBar") or {}
        prior = (snap or {}).get("prevDailyBar") or {}
        out = {"bid": num(quote.get("bp")), "bid_size": num(quote.get("bs")), "ask": num(quote.get("ap")),
               "ask_size": num(quote.get("as")), "last": num(trade.get("p")), "last_size": num(trade.get("s")),
               "open": num(day.get("o")), "high": num(day.get("h")), "low": num(day.get("l")),
               "volume": num(day.get("v")), "vwap": num(day.get("vw")), "prior_close": num(prior.get("c")),
               "time": iso(trade.get("t")), "quote_time": iso(quote.get("t")), "data": data, "feed": feed}
        return {k: v for k, v in out.items() if v is not None}

    @staticmethod
    def timeframe(bar_size):
        amount, _, unit = str(bar_size).strip().lower().partition(" ")
        if unit in ("sec", "secs"):
            raise ToolError(NO_API.format(what="bars under one minute"))
        if unit not in BAR_UNITS or not amount.isdigit():
            raise ToolError(f"bar_size like \"5 mins\", \"1 hour\", \"1 day\", got {bar_size!r}")
        n, unit = int(amount), BAR_UNITS[unit]
        limits = {"Min": 59, "Hour": 23, "Day": 1, "Week": 1, "Month": 12}
        if not 1 <= n <= limits[unit]:
            raise ToolError(f"Alpaca's bars take 1-{limits[unit]} {unit}, got {bar_size!r}")
        return f"{n}{unit}"

    @staticmethod
    def parse_end(end):
        """The surface's end ("" for now, "YYYYMMDD HH:MM:SS [zone]" or
        "YYYYMMDD-HH:MM:SS" in UTC) as an aware datetime."""
        s = str(end or "").strip()
        if not s:
            return now_utc()
        if len(s) > 8 and s[8] == "-":
            return dt.datetime.strptime(s, "%Y%m%d-%H:%M:%S").replace(tzinfo=UTC)
        stamp, _, zone = s.partition(" ")
        clock, _, zone = zone.partition(" ")
        try:
            t = dt.datetime.strptime(f"{stamp} {clock}".strip(), "%Y%m%d %H:%M:%S" if clock else "%Y%m%d")
        except ValueError:
            raise ToolError(f"end like \"20261001 16:00:00 US/Eastern\", got {end!r}")
        return t.replace(tzinfo=ZoneInfo(zone) if zone else UTC).astimezone(UTC)

    # -- hours ------------------------------------------------------------

    def hours_of(self, asset_class):
        if asset_class == "crypto":
            return "UTC", *Hours.crypto()
        return "America/New_York", *self.hours.stock()

    def hours_answer(self, label, asset_class, now):
        tz, trading, regular, closed, covered = self.hours_of(asset_class)
        session = session_hours.status(trading, now)
        liquid = session_hours.status(regular, now)
        return {**label, "time_zone": tz,
                "open_now": session["open_now"], "session_close_utc": session["close_utc"],
                "session_close_et": session["close_et"], "next_open_utc": session["next_open_utc"],
                "next_open_et": session["next_open_et"], "next_close_utc": session["next_close_utc"],
                "regular_open_now": liquid["open_now"], "regular_close_utc": liquid["close_utc"],
                "next_regular_open_utc": liquid["next_open_utc"],
                "next_regular_open_et": liquid["next_open_et"],
                "next_regular_close_utc": liquid["next_close_utc"],
                "hours_cover_until_utc": session_hours.iso(covered),
                "source": "continuous" if asset_class == "crypto" else "Alpaca calendar"}

    def hours_items(self, contracts, asset_classes):
        """[(label, asset class or None, error or None)] for market_status."""
        if not contracts and not asset_classes:
            asset_classes = ["stock", "crypto"]
        items = []
        for spec in contracts or []:
            try:
                asset = self.resolve(spec)
                items.append(({"contract": contract_of(asset)},
                              "crypto" if asset.get("class") == "crypto" else "stock", None))
            except ToolError as exc:
                items.append(({"contract": spec}, None, str(exc)))
        for cls in asset_classes or []:
            cls = str(cls).strip().lower()
            if cls not in ("stock", "futures", "forex", "crypto"):
                raise ToolError(f"asset_classes: unknown {cls!r}")
            items.append(({"asset_class": cls}, cls if cls in ("stock", "crypto") else None,
                          None if cls in ("stock", "crypto") else STOCKS_AND_CRYPTO))
        return items

    # -- fills ------------------------------------------------------------

    def fills_for(self, order, attempts=10):
        """This order's fill rows once Alpaca's activities show its filled
        quantity (they can trail the stream by a moment). All of them, not only
        those this read brought: another caller may have read one first, and the
        daemon takes each exec_id once."""
        want = num(order.get("filled_qty")) or 0.0
        oid = str(order.get("id"))
        rows = []
        for _ in range(attempts):
            self.fills.sync()
            rows = [r for r in list(self.fills.state["fills"]) if str(r.get("order_id")) == oid]
            if sum(r.get("shares") or 0.0 for r in rows) + 1e-9 >= want:
                break
            time.sleep(0.5)
        return rows

    # ═════════════════════════ the tools ═════════════════════════════

    def tool_status(self, conn):
        """Connection health. No account id and nothing that says which kind
        of account this is."""
        clock = self.session.trading("GET", "/clock") or {}
        age = self.trade_stream.last_message
        return {"version": __version__, "backend": "alpaca", "healthy": self.session.healthy,
                "client_id": conn.client_id, "server_time": iso(clock.get("timestamp")),
                "reconnects": self.session.reconnects,
                "market_data": {"quotes": self.quote_feed, "bars": self.bars_feed},
                "trade_stream_message_age_sec": None if age is None else round(time.time() - age, 1)}

    def tool_account(self, conn):
        """Account summary in IBKR's tags, from Alpaca's account."""
        a = self.load_account_numbers()
        long_mv, short_mv = num(a.get("long_market_value")), num(a.get("short_market_value"))
        summary = {"NetLiquidation": num(a.get("equity")), "TotalCashValue": num(a.get("cash")),
                   "BuyingPower": num(a.get("buying_power")),
                   "RegTBuyingPower": num(a.get("regt_buying_power")),
                   "DayTradingBuyingPower": num(a.get("daytrading_buying_power")),
                   "NonMarginableBuyingPower": num(a.get("non_marginable_buying_power")),
                   "InitMarginReq": num(a.get("initial_margin")),
                   "MaintMarginReq": num(a.get("maintenance_margin")),
                   "LongMarketValue": long_mv, "ShortMarketValue": short_mv,
                   "GrossPositionValue": None if long_mv is None or short_mv is None else long_mv + abs(short_mv),
                   "Multiplier": num(a.get("multiplier")),
                   "AccountType": "Margin" if (num(a.get("multiplier")) or 1) > 1 else "Cash",
                   "PatternDayTrader": a.get("pattern_day_trader"),
                   "DayTradeCount": a.get("daytrade_count"),
                   "Currency": a.get("currency") or "USD"}
        return {"summary": {k: v for k, v in summary.items() if v is not None},
                "cash_by_currency": {a.get("currency") or "USD": num(a.get("cash"))},
                "pnl": {"daily": None, "unrealized": None, "realized": None}}

    def tool_positions(self, conn):
        """Every position: quantity (negative short), average cost, market
        price and value, unrealized P&L."""
        out = []
        for p in self.session.trading("GET", "/positions") or []:
            symbol = self.symbol_of_position(p)
            qty = abs(num(p.get("qty")) or 0.0) * (-1 if str(p.get("side")) == "short" else 1)
            out.append({"contract": contract_of(self.assets.get(symbol)), "position": qty,
                        "avg_cost": num(p.get("avg_entry_price")), "market_price": num(p.get("current_price")),
                        "market_value": num(p.get("market_value")), "unrealized_pnl": num(p.get("unrealized_pl")),
                        "realized_pnl": None})
        return out

    def tool_search_symbols(self, conn, pattern):
        """Assets whose symbol is or starts with the pattern, then those whose
        name contains it (Alpaca's active asset list)."""
        p = str(pattern or "").strip().upper()
        if not p:
            raise ToolError("pattern is empty")
        rows = self.assets.active()
        exact = [r for r in rows if no_slash(r.get("symbol")) == no_slash(p)]
        start = [r for r in rows if r not in exact and str(r.get("symbol") or "").upper().startswith(p)]
        named = [r for r in rows if r not in exact and r not in start and p in str(r.get("name") or "").upper()]
        out = []
        for r in (exact + start + named)[:25]:
            c = contract_of(r)
            c.update(asset_class=r.get("class"), tradable=r.get("tradable"))
            out.append(c)
        return out

    def tool_contract_details(self, conn, contract, limit=25):
        """The asset a spec names, with its trading facts and hours."""
        asset = self.resolve(contract)
        crypto = asset.get("class") == "crypto"
        tz, trading, regular, _, _ = self.hours_of("crypto" if crypto else "stock")
        zone = ZoneInfo(tz)
        row = {"contract": contract_of(asset), "long_name": asset.get("name"), "category": asset.get("class"),
               "min_tick": num(asset.get("price_increment")), "min_size": num(asset.get("min_order_size")),
               "size_increment": num(asset.get("min_trade_increment")), "price_magnifier": 1,
               "tradable": asset.get("tradable"), "shortable": asset.get("shortable"),
               "easy_to_borrow": asset.get("easy_to_borrow"), "marginable": asset.get("marginable"),
               "fractionable": asset.get("fractionable"), "status": asset.get("status"),
               "maintenance_margin_requirement": num(asset.get("maintenance_margin_requirement")),
               "time_zone": tz, "trading_hours": Hours.render(trading, zone),
               "liquid_hours": Hours.render(regular, zone),
               "hours_source": "continuous" if crypto else "Alpaca calendar"}
        return [{k: v for k, v in row.items() if v is not None}]

    def tool_market_status(self, conn, contracts=None, asset_classes=None):
        """Whether each contract or asset class trades right now: stocks from
        Alpaca's calendar, crypto continuous."""
        now = now_utc()
        out = []
        for label, cls, error in self.hours_items(contracts, asset_classes):
            out.append({**label, "error": error} if error else self.hours_answer(label, cls, now))
        return out

    def tool_get_market_schedule(self, conn, days=7, contracts=None, asset_classes=None):
        """market_status plus every session over the coming `days` and the
        weekdays the market is closed."""
        now = now_utc()
        until = now + dt.timedelta(days=max(1, min(float(days), 14)))
        out = []
        for label, cls, error in self.hours_items(contracts, asset_classes):
            if error:
                out.append({**label, "error": error})
                continue
            answer = self.hours_answer(label, cls, now)
            _, trading, regular, closed, _ = self.hours_of(cls)
            answer["sessions"] = session_hours.spans(trading, now, until)
            answer["regular_sessions"] = session_hours.spans(regular, now, until)
            answer["closed_days"] = [d for d in closed if now.date().isoformat() <= d <= until.date().isoformat()]
            out.append(answer)
        return out

    def tool_quote(self, conn, contracts, timeout_sec=4.0):
        """Current quote from Alpaca's snapshots: bid/ask/last with sizes,
        the day's open/high/low/volume/VWAP, prior close, and which feed."""
        if not contracts:
            raise ToolError("contracts is empty")
        if len(contracts) > 50:
            raise ToolError("at most 50 contracts per call")
        resolved = []
        for spec in contracts:
            try:
                resolved.append((self.resolve(spec), None))
            except ToolError as exc:
                resolved.append((None, str(exc)))
        got = self.snapshots([a for a, _ in resolved if a is not None])
        out = []
        for (asset, error), spec in zip(resolved, contracts):
            if asset is None:
                out.append({"contract": spec, "errors": [error]})
            elif asset["symbol"] in got:
                out.append({"contract": contract_of(asset), **got[asset["symbol"]]})
            else:
                out.append({"contract": contract_of(asset), "errors": ["Alpaca returned no snapshot"]})
        return out

    def tool_bars(self, conn, contract, duration="1 D", bar_size="5 mins", what_to_show="", use_rth=False,
                  end="", max_bars=500):
        """Historical trade bars: the last max_bars of the window `duration`
        back from `end`. use_rth keeps the bars inside the regular session."""
        if what_to_show and what_to_show.upper() != "TRADES":
            raise ToolError(NO_API.format(what=f"{what_to_show} bars; only trade bars"))
        tf = self.timeframe(bar_size)
        amount, _, unit = str(duration).strip().partition(" ")
        if unit.upper()[:1] not in DURATION_UNITS:
            raise ToolError(f"duration like \"30 D\": units S D W M Y, got {duration!r}")
        stop = self.parse_end(end)
        start = stop - dt.timedelta(seconds=float(amount) * DURATION_UNITS[unit.upper()[:1]])
        asset = self.resolve(contract)
        crypto = asset.get("class") == "crypto"
        symbol = asset["symbol"]
        path = "/v1beta3/crypto/us/bars" if crypto else "/v2/stocks/bars"
        params = {"symbols": symbol, "timeframe": tf, "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "end": stop.strftime("%Y-%m-%dT%H:%M:%SZ"), "limit": 10000, "sort": "asc"}
        if not crypto:
            params.update(feed=self.bars_feed, adjustment="raw")
        rows, token = [], None
        while True:
            if token:
                params["page_token"] = token
            data = self.session.data(path, params) or {}
            rows.extend(((data.get("bars") or {}).get(symbol)) or [])
            token = data.get("next_page_token")
            if not token:
                break
        bars = [{"time": iso(b.get("t")), "open": num(b.get("o")), "high": num(b.get("h")), "low": num(b.get("l")),
                 "close": num(b.get("c")), "volume": num(b.get("v")), "wap": num(b.get("vw")),
                 "count": num(b.get("n"))} for b in rows]
        if use_rth and not crypto and tf.endswith(("Min", "Hour")):
            _, _, regular, _, _ = self.hours_of_range(start, stop)
            bars = [b for b in bars if any(o <= parse_time(b["time"]) < c for o, c in regular)]
        out = {"contract": contract_of(asset), "what_to_show": "TRADES", "count": len(bars),
               "bars": bars[-max(1, int(max_bars)):], "feed": "alpaca crypto" if crypto else self.bars_feed}
        if not bars:
            out["error"] = "Alpaca delivered no bars for this window"
        return out

    def hours_of_range(self, start, stop):
        s, e = start.astimezone(ET).date(), stop.astimezone(ET).date()
        return ("America/New_York", *self.hours.stock(s, e))

    def tool_scanner(self, conn, scan_code, instrument="STK", location="STK.US.MAJOR", rows=25,
                     above_price=None, below_price=None, above_volume=None, market_cap_above=None,
                     market_cap_below=None, filters=None):
        """Alpaca's screener: TOP_PERC_GAIN / TOP_PERC_LOSE (the day's top
        movers by percent), MOST_ACTIVE (by volume), TOP_TRADE_COUNT (by
        trades). US stocks; Alpaca's screener takes no price, volume or
        market-cap filter."""
        code = str(scan_code or "").upper()
        if code not in SCANS:
            raise ToolError(f"scan_code at Alpaca: one of {sorted(SCANS)}, got {scan_code!r}")
        if str(instrument or "STK").upper() != "STK" or not str(location or "").upper().startswith("STK.US"):
            raise ToolError("Alpaca's screener ranks US stocks only (instrument STK, location STK.US...)")
        if any(v is not None for v in (above_price, below_price, above_volume, market_cap_above,
                                       market_cap_below)) or filters:
            raise ToolError(NO_API.format(what="screener filters (price, volume, market cap)"))
        top = max(1, min(int(rows), 50 if SCANS[code][0] == "movers" else 100))
        endpoint, which = SCANS[code]
        if endpoint == "movers":
            data = self.session.data("/v1beta1/screener/stocks/movers", {"top": top}) or {}
            listed = data.get(which) or []
            return [{"rank": i, "contract": quick_contract(m.get("symbol")), "percent_change": num(m.get("percent_change")),
                     "change": num(m.get("change")), "price": num(m.get("price")),
                     "as_of": iso(data.get("last_updated"))} for i, m in enumerate(listed, 1)]
        data = self.session.data("/v1beta1/screener/stocks/most-actives", {"by": which, "top": top}) or {}
        return [{"rank": i, "contract": quick_contract(m.get("symbol")), "volume": num(m.get("volume")),
                 "trade_count": num(m.get("trade_count")), "as_of": iso(data.get("last_updated"))}
                for i, m in enumerate(data.get("most_actives") or [], 1)]

    def tool_news(self, conn, contract, limit=10, providers=None):
        """Recent news for a symbol from Alpaca's news API: headline, summary,
        link and the source each article came from (provider)."""
        if providers:
            raise ToolError("Alpaca's news API takes no choice of provider; each article says its source")
        asset = self.resolve(contract)
        data = self.session.data("/v1beta1/news", {"symbols": asset["symbol"], "limit": max(1, min(int(limit), 50)),
                                                   "sort": "desc"}) or {}
        return [{"time": iso(n.get("created_at")), "provider": n.get("source"), "article_id": str(n.get("id")),
                 "headline": n.get("headline"), "summary": n.get("summary") or None, "url": n.get("url"),
                 "symbols": n.get("symbols")} for n in data.get("news") or []]

    def tool_news_article(self, conn, provider, article_id):
        raise ToolError(NO_API.format(what="article lookup; news returns each article's summary and url"))

    def tool_depth(self, conn, contract, rows=10, seconds=2.0, smart=True):
        raise ToolError(NO_API.format(what="order book depth"))

    def tool_option_chain(self, conn, underlying, expiry="", exchange=""):
        raise ToolError(f"{STOCKS_AND_CRYPTO}; options are not offered")

    def tool_option_quotes(self, conn, underlying, expiry, right="both", strikes_each_side=5, trading_class="",
                           timeout_sec=6.0):
        raise ToolError(f"{STOCKS_AND_CRYPTO}; options are not offered")

    def tool_option_calc(self, conn, contract, underlying_price, volatility=None, option_price=None):
        raise ToolError(f"{STOCKS_AND_CRYPTO}; options are not offered")

    def tool_exercise_option(self, conn, contract, quantity, lapse=False, override=False):
        raise ToolError(f"{STOCKS_AND_CRYPTO}; options are not offered")

    def tool_preview_order(self, conn, contract, action, quantity=None, order_type="LMT", limit_price=None,
                           stop_price=None, trail_amount=None, trail_percent=None, trail_stop_price=None,
                           limit_offset=None, tif="DAY", good_till="", outside_rth=False, cash_quantity=None):
        raise ToolError(NO_API.format(what="order preview (what-if)"))

    def tool_place_order(self, conn, contract, action, quantity=None, order_type="LMT", limit_price=None,
                         stop_price=None, trail_amount=None, trail_percent=None, trail_stop_price=None,
                         limit_offset=None, tif="DAY", good_till="", outside_rth=False, oca_group="", order_ref="",
                         cash_quantity=None):
        """Place one order exactly as given."""
        if trail_stop_price is not None or limit_offset is not None:
            raise ToolError(NO_API.format(what="initial trail stop price or trailing-limit offset"))
        if good_till:
            raise ToolError("good_till: Alpaca orders are DAY GTC IOC FOK OPG or CLS")
        if oca_group:
            raise ToolError("oca_group: Alpaca links orders only as a bracket's stop and target "
                            "(place_bracket_order)")
        body, _ = self.order_body(conn, contract, action, quantity, order_type, limit_price, stop_price,
                                  trail_amount, trail_percent, tif, outside_rth, order_ref, cash_quantity)
        order = self.session.trading("POST", "/orders", body=body)
        self.placed(conn, order)
        return self.order_dict(order, conn.client_id)

    def tool_place_bracket_order(self, conn, contract, action, quantity, take_profit, stop_loss, entry_type="LMT",
                                 limit_price=None, stop_limit_price=None, tif="DAY", outside_rth=False,
                                 order_ref=""):
        """A stock entry with Alpaca's own bracket: a take-profit limit and a
        stop-loss (a stop-limit when stop_limit_price is given), one
        cancelling the other once the entry fills."""
        entry_type = str(entry_type).upper()
        if entry_type not in ("LMT", "MKT"):
            raise ToolError("entry_type must be LMT or MKT")
        asset = self.resolve(contract)
        if asset.get("class") == "crypto":
            raise ToolError("Alpaca has no bracket order for crypto: place the entry, then its stop as "
                            "\"STP LMT\", or set it with the control plane's enter and its exits")
        action_up = str(action).upper()
        if action_up == "BUY" and not float(stop_loss) < float(take_profit):
            raise ToolError("a long bracket needs stop_loss below take_profit")
        if action_up == "SELL" and not float(stop_loss) > float(take_profit):
            raise ToolError("a short bracket needs stop_loss above take_profit")
        body, _ = self.order_body(conn, contract, action, quantity, entry_type, limit_price, None, None, None, tif,
                                  outside_rth, order_ref, None)
        body["order_class"] = "bracket"
        body["take_profit"] = {"limit_price": decimal_text(take_profit)}
        body["stop_loss"] = {"stop_price": decimal_text(stop_loss)}
        if stop_limit_price is not None:
            body["stop_loss"]["limit_price"] = decimal_text(stop_limit_price)
        order = self.session.trading("POST", "/orders", body=body)
        self.placed(conn, order)
        legs = [self.order_dict(leg, conn.client_id, parent=order) for leg in order.get("legs") or []]
        out = {"entry": self.order_dict(order, conn.client_id)}
        for leg in legs:
            out["stop_loss" if leg.get("order_type") in ("STP", "STP LMT") else "take_profit"] = leg
        return out

    def tool_modify_order(self, conn, order_id=None, perm_id=None, quantity=None, limit_price=None,
                          stop_price=None, trail_amount=None, trail_percent=None, tif=""):
        """Change an open order this connection placed. Alpaca replaces it:
        the answer is the replacement (a new order id, the same order_ref),
        and the old order reads Replaced."""
        oid = perm_id if perm_id is not None else order_id
        if oid is None:
            raise ToolError("give order_id or perm_id")
        order, owner = self.mine_or_refuse(conn, oid)
        body = {}
        if quantity is not None:
            body["qty"] = decimal_text(quantity)
        if limit_price is not None:
            body["limit_price"] = decimal_text(limit_price)
        if stop_price is not None:
            body["stop_price"] = decimal_text(stop_price)
        if trail_amount is not None or trail_percent is not None:
            # Alpaca's replace takes one `trail`, read in the unit the order
            # already trails by: a percent trail given 0.50 becomes 0.50%.
            # So the unit asked for must be the order's own.
            by_percent = order.get("trail_percent") is not None
            if (trail_amount is not None and trail_percent is not None) or str(order.get("type")) != "trailing_stop":
                raise ToolError("give trail_amount or trail_percent, one of them, and only for a TRAIL order")
            if by_percent and trail_amount is not None:
                raise ToolError("this trailing stop trails by a percent: give trail_percent (Alpaca cannot change "
                                "a percent trail into an amount; cancel it and place a new one)")
            if not by_percent and trail_percent is not None:
                raise ToolError("this trailing stop trails by an amount: give trail_amount (Alpaca cannot change "
                                "an amount trail into a percent; cancel it and place a new one)")
            body["trail"] = decimal_text(trail_percent if by_percent else trail_amount)
        if tif:
            if str(tif).upper() not in TIFS:
                raise ToolError(f"tif at Alpaca: one of {list(TIFS)}, got {tif!r}")
            body["time_in_force"] = TIFS[str(tif).upper()]
        if not body:
            raise ToolError("nothing to change")
        if not self.legs.parents.get(str(oid)):
            body["client_order_id"] = tag_for(owner[0], owner[1])
        try:
            new = self.session.trading("PATCH", f"/orders/{oid}", body=body)
        except ToolError as exc:
            if HELD_FOR_OPEN not in str(exc) or self.legs.parents.get(str(oid)) \
                    or str(order.get("order_class") or "simple") != "simple":
                raise
            new = self.stand_in(order, owner, body)
        else:
            self.wait_replaced(str(oid))
        if self.legs.parents.get(str(oid)):
            # A leg's replacement is still its entry's.
            self.legs.adopt([str(new["id"])], self.legs.parents[str(oid)])
        self.placed(conn, new)
        return self.order_dict(new, conn.client_id)

    def wait_replaced(self, oid, seconds=5.0):
        """Wait until a replaced order has let go of its shares. Alpaca answers
        a replace 2 to 3 s before that: a target sent into the room a smaller
        stop had just made was refused, no shares available (RGP, 2026-12-24)."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                old = self.session.trading("GET", f"/orders/{oid}", missing_ok=True) or {}
            except ToolError:
                return                  # the replacement was made: its answer stands
            if str(old.get("status")) not in WORKING and str(old.get("status")) != "pending_replace":
                return
            time.sleep(0.25)

    def stand_in(self, order, owner, changes):
        """The replacement Alpaca will not make while it holds an order for the
        open (a stop written before 09:30 ET): the order cancelled and placed
        again with the changes. The old one then reads Replaced, as after
        Alpaca's own replace; were it Cancelled, the control plane would take
        its stop for lost and place a second. If the new order is refused the
        old one is placed again as it was, and if that is refused too it reads
        Cancelled, so nobody believes a stop is there."""
        oid = str(order["id"])
        self.stood_in.add(oid)
        try:
            self.session.trading("DELETE", f"/orders/{oid}", missing_ok=True)
            if self.wait_ended([oid], 5.0):
                raise ToolError(f"order {oid} was not cancelled in time to be replaced; it is still working")
        except ToolError:
            self.stood_in.discard(oid)
            raise
        ended = self.session.trading("GET", f"/orders/{oid}") or {}
        if surface_status(ended.get("status")) != "Cancelled" or num(ended.get("filled_qty")):
            self.lost(oid, ended)
            raise ToolError(f"order {oid} ended {ended.get('status')} with {ended.get('filled_qty')} filled before "
                            "it could be replaced; nothing was placed")
        same = {k: order[k] for k in ORDER_FIELDS if order.get(k) is not None}
        if order.get("extended_hours"):
            same["extended_hours"] = True
        if same["type"] == "trailing_stop":
            same.pop("stop_price", None)        # where it triggers now, not a term of the order
        changes = dict(changes)
        if "trail" in changes:
            changes["trail_percent" if same.get("trail_percent") is not None else "trail_price"] = changes.pop("trail")
        try:
            return self.session.trading("POST", "/orders", body={**same, **changes})
        except ToolError as exc:
            try:
                back = self.session.trading("POST", "/orders", body={**same, "client_order_id": tag_for(*owner)})
            except ToolError as again:
                self.lost(oid, ended)
                raise ToolError(f"{exc}. The order was cancelled to change it and could not be placed again "
                                f"({again}): IT IS NO LONGER WORKING")
            log.warning("order %s could not be changed (%s); placed again as it was, %s", oid, exc, back["id"])
            return back

    def lost(self, oid, order):
        """An order cancelled for one that never came: told as Cancelled."""
        self.stood_in.discard(oid)
        self.emit("order_status", {"role": "all", "connection": "alpaca", "order": self.order_dict(order)})

    def tool_cancel_order(self, conn, order_id=None, perm_id=None):
        """Cancel an open order this connection placed (a bracket entry takes
        its legs with it)."""
        oid = perm_id if perm_id is not None else order_id
        if oid is None:
            raise ToolError("give order_id or perm_id")
        self.mine_or_refuse(conn, oid)
        self.session.trading("DELETE", f"/orders/{oid}", missing_ok=True)
        self.wait_ended([str(oid)], 3.0)
        order = self.session.trading("GET", f"/orders/{oid}")
        return self.order_dict(order, conn.client_id)

    def tool_cancel_my_orders(self, conn):
        """Cancel every open order this connection placed."""
        mine = [o for o in self.open_rows() if (self.owner_of(o.get("id"), o) or (None,))[0] == conn.client_id]
        self.cancel_ids([str(o["id"]) for o in mine])
        left = self.wait_ended([str(o["id"]) for o in mine], 5.0)
        return [{"order_id": str(o["id"]), "contract": contract_of(self.assets.get(o.get("symbol"))),
                 "status": "Submitted" if str(o["id"]) in left else "Cancelled"} for o in mine]

    def tool_open_orders(self, conn, all_clients=True):
        """Open orders: every client's (each marked mine true/false), or only
        this connection's."""
        rows = self.flatten(self.open_rows(), conn.client_id)
        return rows if all_clients else [r for r in rows if r.get("mine")]

    def tool_completed_orders(self, conn, api_only=False, limit=100):
        """Today's (ET) filled, cancelled, expired and rejected orders."""
        start = now_utc().astimezone(ET).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
        rows = self.session.trading("GET", "/orders", {"status": "closed", "nested": "true",
                                                       "after": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                       "limit": max(1, min(int(limit), 500))}) or []
        return self.flatten(rows, conn.client_id)

    def tool_get_order(self, conn, order_id=None, perm_id=None):
        """One order by its id, whatever its status or age (Alpaca looks up
        any order of the account). A bracket entry comes with its legs in
        `linked`."""
        oid = perm_id if perm_id is not None else order_id
        if oid is None:
            raise ToolError("give order_id or perm_id")
        order = self.session.trading("GET", f"/orders/{oid}", {"nested": "true"}, missing_ok=True)
        if not order:
            raise ToolError(f"Alpaca has no order {oid}")
        self.legs.record(order)
        parent_id = self.legs.parents.get(str(oid))
        parent = {"id": parent_id} if parent_id else None
        return self.order_dict(order, conn.client_id, parent=parent)

    def tool_executions(self, conn, symbol="", sec_type="", since="", mine_only=False):
        """Fills with realized P&L by average cost: today's (UTC) by default,
        or since "YYYYMMDD HH:MM:SS" (35 days kept)."""
        self.fills.sync()
        if since:
            s = str(since).strip()
            if len(s) > 8 and s[8] == "-":
                s = s[:8] + " " + s[9:]
            start = None
            for fmt in ("%Y%m%d %H:%M:%S", "%Y%m%d"):
                try:
                    start = dt.datetime.strptime(s.split(" US/")[0].strip(), fmt).replace(tzinfo=UTC)
                    break
                except ValueError:
                    continue
            if start is None:
                raise ToolError(f"since must be YYYYMMDD HH:MM:SS, got {since!r}")
        else:
            start = now_utc().replace(hour=0, minute=0, second=0, microsecond=0)
        out = []
        for r in self.fills.state["fills"]:
            c = r.get("contract") or {}
            if (r.get("time") or "") < start.isoformat():
                continue
            if symbol and symbol.upper() not in (str(c.get("symbol") or "").upper(),
                                                 str(c.get("alpaca_symbol") or "").upper()):
                continue
            if sec_type and sec_type.upper() != str(c.get("sec_type") or "").upper():
                continue
            mine = r.get("client_id") == conn.client_id
            if mine_only and not mine:
                continue
            out.append({**r, "mine": mine})
        out.sort(key=lambda r: r.get("time") or "")
        return out

    def left_to_close(self, symbol, held, quantity, cancelled):
        """How much of a close is still to be sent once the orders resting on
        the position are cancelled; None when nothing changed since `held` was
        read. `quantity` None closes everything.

        The cancelled orders are asked what they filled, beside the position:
        a stop's last shares can be in its order before they are off the
        position. What they closed counts towards the quantity asked for."""
        side, before, closed, opened = "sell" if held > 0 else "buy", abs(held), 0.0, 0.0
        for o in cancelled:
            for row in (o, *(o.get("legs") or [])):
                try:
                    now = self.session.trading("GET", f"/orders/{row['id']}", missing_ok=True) or {}
                except ToolError as exc:
                    # The position, read next, still tells; not going on would
                    # leave it with neither its stop nor its close.
                    log.warning("order %s could not be read after its cancel: %s", row["id"], exc)
                    continue
                more = max(0.0, (num(now.get("filled_qty")) or 0.0) - (num(row.get("filled_qty")) or 0.0))
                if str(row.get("side")) == side:
                    closed += more
                else:
                    opened += more
        p = self.session.trading("GET", f"/positions/{no_slash(symbol)}", missing_ok=True) or {}
        left = abs(num(p.get("qty")) or 0.0)
        if left and (str(p.get("side")) == "short") != (held < 0):
            left = 0.0
        if abs(left - before) < 1e-9 and not closed and not opened:
            return None
        left = min(left, before - closed + opened)
        size = left if quantity is None else min(quantity - closed, left)
        if size < 1e-9:
            raise ToolError(f"the position in {symbol} closed while this was being sent: {before:g} held, "
                            f"{closed:g} filled by the orders cancelled for it; nothing was sent")
        return size

    def tool_close_position(self, conn, contract, quantity=None, order_type="MKT", limit_price=None, tif="DAY",
                            outside_rth=False):
        """Close (or reduce) a position: sells a long, buys back a short.
        This connection's own open orders on it are cancelled first, and
        waited out (Alpaca holds a position's quantity against its resting
        orders and refuses a close otherwise); others' are listed, never
        cancelled."""
        asset = self.resolve(contract)
        symbol = asset["symbol"]
        p = self.session.trading("GET", f"/positions/{no_slash(symbol)}", missing_ok=True)
        if not p:
            raise ToolError(f"no position in {symbol}")
        held_text = str(p.get("qty") or "").lstrip("-")
        held = (num(held_text) or 0.0) * (-1 if str(p.get("side")) == "short" else 1)
        if not held:
            raise ToolError(f"no position in {symbol}")
        if quantity is not None and float(quantity) <= 0:
            raise ToolError("quantity must be positive")
        whole = quantity is None or float(quantity) >= abs(held)
        # The closing order is built, and so checked, before anything is
        # cancelled: a refusal after the cancels would leave the position
        # without the stop the caller had resting on it.
        body, _ = self.order_body(conn, {"alpaca_symbol": symbol}, "SELL" if held > 0 else "BUY",
                                  1.0, order_type, limit_price, None, None, None, tif, outside_rth, "", None)
        body["qty"] = held_text if whole else decimal_text(quantity)
        working = list(self.open_rows(symbol))
        mine = [o for o in working if (self.owner_of(o.get("id"), o) or (None,))[0] == conn.client_id]
        others = [o for o in working if o not in mine]
        self.cancel_ids([str(o["id"]) for o in mine])
        left = self.wait_ended([str(o["id"]) for o in mine], 5.0)
        if left:
            raise ToolError(f"this connection's orders {sorted(left)} on {symbol} were still working 5 s after "
                            "their cancel; nothing was sent")
        # Read again: what was cancelled, or another program's order, can have
        # filled since, and selling the first count would open a short.
        size = self.left_to_close(symbol, held, None if quantity is None else float(quantity), mine)
        if size is not None:
            body["qty"] = decimal_text(size)
        order = self.session.trading("POST", "/orders", body=body)
        self.placed(conn, order)
        out = {"position_before": held, "close_order": self.order_dict(order, conn.client_id),
               "cancelled_own_orders": [str(o["id"]) for o in mine]}
        if others:
            out["other_clients_open_orders"] = self.flatten(others, conn.client_id)
        return out
