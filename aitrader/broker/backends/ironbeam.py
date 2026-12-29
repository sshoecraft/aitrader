"""The Ironbeam backend of the broker daemon: an Ironbeam futures account
through its API v2 or v3 (REST and one WebSocket stream; broker.toml
[ironbeam] api). Futures only: Ironbeam is a futures clearing firm.

The two APIs differ in how a bracket exists:
  - v2: the entry, its stop and its target are three orders. Cancelling one
    exit makes Ironbeam cancel the whole bracket and re-create the entry and
    the other exit under NEW order ids, with nothing linking them to the old
    ones (demo, 2026-11-20). The backend finds the re-created orders by what
    they are (contract, side, size, type, price) and keeps them as the
    placer's, and a cancel or close sweeps them up.
  - v3: a bracket is one order with one orderId. Its stop and target are
    legs, shown here as <orderId>.SL and <orderId>.TP, and each is cancelled
    or moved by its role. Ironbeam measures a bracket's exits from the
    entry's fill, so they are sent as offsets from the entry price and set
    again from the actual fill, landing on the prices that were asked.
v3 is served by Ironbeam's simulated deployment (api.ironbeamapi.com); its
live deployment answered v2 only (2026-11-20).

It speaks the broker's IBKR-shaped tool surface (tools.py), so the trader,
the recorder and the dashboard read the same dicts from any backend:

  contracts   {"symbol" (the root, e.g. MES), "sec_type" FUT, "exchange" (CME
              CBOT NYMEX COMEX), "expiry" (contract month YYYYMM),
              "multiplier" (dollars per point), ...} plus "exch_sym",
              Ironbeam's own symbol (XCME:MES.Z26) and this backend's native
              id. Price x multiplier is dollars; the price magnifier is 1.
  account     summary tags NetLiquidation, TotalCashValue, AvailableFunds,
              InitMarginReq ... from Ironbeam's balance. Ironbeam reports no
              buying power, so there is no BuyingPower tag.
  orders      order_id = perm_id = Ironbeam's orderId; status Submitted /
              Filled / Cancelled / Inactive (rejected), ib_status beside it.
  executions  Ironbeam's fills (exec_id = its orderUpdateId). Ironbeam
              reports no commission and no realized P&L: the commission is
              broker.toml's commission_per_contract when given, and
              realized_pnl is computed by average cost (cost_basis.py).

What Ironbeam's API does not have, and how each is met:
  - no REST bars: `bars` opens a stream and subscribes a time-bar indicator
    with a history load (loadSize), and returns what it delivers
  - quotes over REST can be empty for a symbol the session has not
    subscribed: `quote` subscribes the missing ones on the event stream
    (10 at most) and asks again
  - no client order id: a placement is not retried here; the order book
    (orders.json) records what this broker placed
  - live order frames on the stream have been reported with a status that
    never changes: a status change is read from REST, never from the frame
  - brackets: Ironbeam attaches the stop and target to the entry itself. A
    bracket whose exits Ironbeam did not create is refused and its entry
    cancelled, never left working without its stop
  - no trailing stop, no IOC/FOK/GTD, no market hours (exchange_hours.py)
  - 10 requests a second, with a 15-30 s lockout past it: every request goes
    through one pacer

What it shares: the ACCOUNT, with anything else on the login. There are no
client ids: one session serves every role, and each order this broker
placed is remembered with the role that placed it
(<state_dir>/ironbeam/orders.json). Orders placed elsewhere are listed but
never modified or cancelled.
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
from zoneinfo import ZoneInfo

import requests
from websockets.sync.client import connect as ws_connect

from aitrader import __version__
from aitrader.broker import BrokerError as ToolError
from aitrader.broker.backends import exchange_hours, session_hours
from aitrader.broker.backends.cost_basis import AverageCost

log = logging.getLogger("aitrader.broker.ironbeam")

HOSTS = {"live": "live.ironbeamapi.com", "demo": "demo.ironbeamapi.com"}
# API v3, by environment. The live deployment served no v3 when this was
# written; broker.toml [ironbeam] host names one when Ironbeam gives it.
HOSTS_V3 = {"demo": "api.ironbeamapi.com"}
APIS = ("v2", "v3")
SECRETS_PATH = os.path.expanduser("~/.config/aitrader/secrets.toml")
MONTH_CODES = "FGHJKMNQUVXZ"
DETAILS_TTL_SEC = 6 * 3600
UTC = dt.timezone.utc
# Ironbeam allows 10 requests a second and locks a caller out for 15-30 s
# past it, counting the refused requests too. Spaced at 4 a second.
MIN_GAP_SEC = 0.25
STREAM_SYMBOL_CAP = 10
# What a held subscription pushes as a tick: the fields the IBKR backend's
# ticks carry that Ironbeam publishes too (no VWAP, no halt flag).
TICK_KEYS = ("bid", "bid_size", "ask", "ask_size", "last", "last_size", "high", "low", "prior_close", "volume")

# Ironbeam's exchange (MIC) prefixes and the names the surface uses.
MIC_NAMES = {"XCME": "CME", "XCBT": "CBOT", "XNYM": "NYMEX", "XCEC": "COMEX"}
NAME_MICS = {v: k for k, v in MIC_NAMES.items()}
# The exchange each root lists on, for a spec that names none. A fact table.
ROOT_MICS = {
    **{r: "XCME" for r in ("ES", "MES", "NQ", "MNQ", "RTY", "M2K", "EMD", "6E", "6J", "6B", "6A", "6C",
                           "6S", "6N", "6M", "M6E", "M6A", "M6B", "MJY", "MCD", "MSF", "BTC", "MBT", "ETH",
                           "MET", "LE", "GF", "HE")},
    **{r: "XCBT" for r in ("YM", "MYM", "ZC", "ZS", "ZW", "ZM", "ZL", "ZO", "ZN", "ZB", "ZF", "ZT", "UB", "TN",
                           "XC", "XW", "XK", "MZC", "MZS", "MZW", "MZM", "MZL")},
    **{r: "XNYM" for r in ("CL", "MCL", "QM", "NG", "QG", "MNG", "RB", "HO", "PL")},
    **{r: "XCEC" for r in ("GC", "MGC", "1OZ", "SI", "SIL", "HG", "MHG")},
}

WORKING = {"SUBMITTED", "NEW", "PARTIALLY_FILLED", "PENDING_CANCEL", "PENDING_NEW", "PENDING_REPLACE",
           "ACCEPTED_FOR_BIDDING", "QUEUED_NEW", "QUEUED_CANCEL", "SUSPENDED", "STOPPED", "CALCULATED",
           "WAITING"}
FILLED = {"FILLED"}
# v2's REPLACED is an order that a replacement superseded. v3's REPLACED is
# a modified order still working, so the v3 reader reports it as NEW.
CANCELLED = {"CANCELLED", "CANCELED", "EXPIRED", "DONE_FOR_DAY", "REPLACED"}
REJECTED = {"REJECTED"}
ORDER_TYPES = {"MKT": "MARKET", "LMT": "LIMIT", "STP": "STOP", "STP LMT": "STOP_LIMIT"}
SURFACE_TYPES = {"MARKET": "MKT", "LIMIT": "LMT", "STOP": "STP", "STOP_LIMIT": "STP LMT",
                 "1": "MKT", "2": "LMT", "3": "STP", "4": "STP LMT"}
DURATIONS = {"DAY": "DAY", "GTC": "GOOD_TILL_CANCEL"}
SPEC_KEYS = {"exch_sym", "con_id", "symbol", "sec_type", "exchange", "primary_exchange", "currency",
             "expiry", "strike", "right", "multiplier", "trading_class", "local_symbol", "include_expired",
             "legs"}
CANONICAL_KEYS = ("sec_type", "symbol", "exchange", "currency", "expiry", "strike", "right",
                  "multiplier", "local_symbol", "trading_class")
FUTURES_ONLY = "Ironbeam trades futures only"
NO_API = "Ironbeam's API has no {what}"
BAR_TYPES = {"1 min": (1, "MINUTE"), "2 mins": (2, "MINUTE"), "3 mins": (3, "MINUTE"), "5 mins": (5, "MINUTE"),
             "10 mins": (10, "MINUTE"), "15 mins": (15, "MINUTE"), "20 mins": (20, "MINUTE"),
             "30 mins": (30, "MINUTE"), "1 hour": (1, "HOUR"), "2 hours": (2, "HOUR"), "4 hours": (4, "HOUR"),
             "1 day": (1, "DAILY")}
BAR_SECONDS = {"MINUTE": 60, "HOUR": 3600, "DAILY": 86400}
BAR_UNITS_V3 = {"MINUTE": "MINUTE", "HOUR": "HOUR", "DAILY": "DAY"}
# A v3 bracket's exit legs, as roles and as the suffix of the id the surface
# shows for them.
EXIT_ROLES = {"SL": "STOP_LOSS", "TP": "TAKE_PROFIT"}
ROLE_SUFFIX = {"STOP_LOSS": "SL", "TAKE_PROFIT": "TP", "POSITION_STOP_LOSS": "SL", "POSITION_TAKE_PROFIT": "TP"}
# An exit that closes the whole position, by its order type here: Ironbeam
# keeps it at the position's size and cancels it when the position is flat.
POSITION_EXITS = {"STP": "POSITION_STOP_LOSS", "LMT": "POSITION_TAKE_PROFIT"}
# How long a position may take to show the fill an exit is placed for.
POSITION_WAIT_SEC = 6.0
DURATION_UNITS = {"S": 1, "D": 86400, "W": 7 * 86400, "M": 31 * 86400, "Y": 366 * 86400}

# Set by Backend.
SESSION = None
REF = None        # v3 only: a v2 session read for tick size and tick value, which v3 publishes nowhere
WIRE = None       # V2() or V3(): the calls that differ between the APIs
API = "v2"
ENVIRONMENT = None
BOOK = None
FILLS = None
STREAM = None
CFG = {}


def num(x):
    if x in (None, ""):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def now_iso():
    return dt.datetime.now(UTC).isoformat()


def ms_iso(ms):
    return dt.datetime.fromtimestamp(float(ms) / 1000, UTC).isoformat() if ms else None


def epoch_ms(stamp):
    """Milliseconds since the epoch from an Ironbeam stamp in seconds,
    milliseconds, microseconds or nanoseconds (v3's timeOrderEvent is
    nanoseconds), told apart by size; None for a missing or unreadable one."""
    v = num(stamp)
    if not v or v <= 0:
        return None
    while v > 1e14:
        v /= 1000.0
    return v * 1000.0 if v < 1e11 else v


def load_keys(path=SECRETS_PATH):
    """(username, api_key, password or None) from secrets.toml [ironbeam]."""
    try:
        with open(path, "rb") as f:
            section = tomllib.load(f).get("ironbeam") or {}
    except FileNotFoundError:
        raise ToolError(f"{path} is missing: it needs [ironbeam] username and api_key")
    if not section.get("username") or not section.get("api_key"):
        raise ToolError(f"{path} [ironbeam] needs username and api_key")
    return str(section["username"]), str(section["api_key"]), section.get("password") or None


def error_text(resp):
    """Ironbeam's error message, wherever this response put it."""
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:300]
    for b in (body, body.get("result") if isinstance(body, dict) else None):
        if isinstance(b, dict):
            for k in ("error1", "error", "message"):
                if b.get(k) and b.get(k) != "Error":
                    return str(b[k])
    return json.dumps(body)[:300]


# ── the session ──────────────────────────────────────────────────────

class Session:
    """Ironbeam over HTTPS: one token every role shares, every request
    paced under Ironbeam's 10-a-second limit."""

    def __init__(self, host, username, api_key, password, accounts, api="v2"):
        self.host = host
        self.api = api
        self.base = f"https://{host}/{api}"
        self.username = username
        self.api_key = api_key
        self.password = password
        self.wanted = [str(a) for a in accounts]
        self.http = requests.Session()
        self.token = None
        self.refused = None
        self.lock = threading.Lock()
        self.pace = threading.Lock()
        self.last = 0.0
        self.accounts = []
        self.healthy = False
        self.error = None
        self.connected_at = None
        self.reconnects = 0
        self.details = {}

    def mark(self, ok, error=None):
        if ok and not self.healthy:
            if self.connected_at is not None:
                self.reconnects += 1
            self.connected_at = time.time()
        self.healthy = ok
        self.error = None if ok else error

    def paced(self, method, url, **kwargs):
        with self.pace:
            wait = self.last + MIN_GAP_SEC - time.time()
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
        return self.http.request(method, url, timeout=kwargs.pop("timeout", 30), **kwargs)

    def sign_in(self):
        """A new token. Retail keys sign in with the username and API key;
        the password is sent too only if Ironbeam refuses without it.

        A refusal of the credentials themselves (400/401/403) is kept, and
        every later sign-in fails with it without asking Ironbeam again until
        the daemon restarts with new keys. Asking again cannot succeed, and
        on live, a wrong key retried by the stream's reconnects got the
        caller quarantined (403) within seconds."""
        with self.lock:
            if self.refused:
                raise ToolError(self.refused)
            if self.api == "v3":
                # A standard v3 key signs in alone; a tenant-owner key also
                # needs the sub-account and its password.
                path, bodies = "/auth/login", [{"apikey": self.api_key}]
                if self.password:
                    bodies.append({**bodies[0], "username": self.username, "password": self.password})
            else:
                path, bodies = "/auth", [{"username": self.username, "apiKey": self.api_key}]
                if self.password:
                    bodies.append({**bodies[0], "password": self.password})
            last = None
            for body in bodies:
                resp = self.paced("POST", f"{self.base}{path}", json=body)
                if resp.status_code in (200, 201) and (resp.json() or {}).get("token"):
                    self.token = resp.json()["token"]
                    return self.token
                last = f"{resp.status_code}: {error_text(resp)}"
                if resp.status_code not in (400, 401, 403):
                    break
            self.mark(False, f"sign-in refused: {last}")
            message = f"Ironbeam refused the sign-in ({last})"
            if resp.status_code in (400, 401, 403):
                self.refused = (f"{message}; not asking again until the broker restarts with corrected "
                                f"secrets.toml [ironbeam] username/api_key")
                raise ToolError(self.refused)
            raise ToolError(message)

    def request(self, method, path, params=None, body=None, timeout=30, retried=False):
        token = self.token or self.sign_in()
        try:
            resp = self.paced(method, f"{self.base}{path}", params=params, json=body, timeout=timeout,
                              headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
        except requests.RequestException as exc:
            self.mark(False, repr(exc))
            raise ToolError(f"Ironbeam did not answer: {exc}")
        if resp.status_code == 401 and not retried:
            self.token = None
            return self.request(method, path, params, body, timeout, retried=True)
        if resp.status_code == 429:
            self.mark(False, "rate limited")
            raise ToolError(f"Ironbeam's rate limit was hit ({error_text(resp)}); it locks out for 15-30 s")
        if resp.status_code >= 400:
            if resp.status_code >= 500:
                self.mark(False, error_text(resp))
            raise ToolError(f"Ironbeam {resp.status_code}: {error_text(resp)}")
        reply = resp.json() if resp.content else {}
        if isinstance(reply, dict) and reply.get("status") in ("ERROR", "FATAL"):
            self.mark(True)
            raise ToolError(f"Ironbeam: {error_text(resp)}")
        self.mark(True)
        return reply

    def get(self, path, params=None, timeout=30):
        return self.request("GET", path, params=params, timeout=timeout)

    def load_accounts(self):
        # Straight after a sign-in Ironbeam answered the account list empty,
        # and listed the account a moment later (demo, 2026-11-06).
        ids = []
        path = "/reference/userInfo" if self.api == "v3" else "/account/getAllAccounts"
        for attempt in range(4):
            ids = [str(a) for a in (self.get(path).get("accounts") or []) if a]
            if ids:
                break
            time.sleep(1.0)
        if self.wanted:
            ids = [a for a in ids if a in self.wanted]
        if not ids:
            raise ToolError("the Ironbeam login has no account" + (" among broker.toml [ironbeam] accounts"
                                                                   if self.wanted else ""))
        self.accounts = ids
        return ids

    def account(self):
        if not self.accounts:
            self.load_accounts()
        return self.accounts[0]

    def definitions(self, symbols):
        """{exch_sym: security definition}, cached; a symbol Ironbeam does
        not define (or does not entitle) is left out. Asked 10 at a time,
        and one by one when a batch comes back empty: one bad symbol
        empties the whole batch."""
        want = [s for s in dict.fromkeys(symbols) if s]
        now = time.time()
        missing = [s for s in want if not (s in self.details and self.details[s][0] > now)]

        def ask(chunk):
            rows = self.get("/info/security/definitions", {"symbols": ",".join(chunk)}).get("securityDefinitions") or []
            for d in rows:
                self.details[d.get("exchSym")] = (now + DETAILS_TTL_SEC, d)
            return rows
        for i in range(0, len(missing), 10):
            chunk = missing[i:i + 10]
            if not ask(chunk) and len(chunk) > 1:
                for s in chunk:
                    ask([s])
        return {s: self.details[s][1] for s in want if s in self.details}


def contract_of(d, exch_sym=None):
    """A contract dict from an Ironbeam security definition (or, with none,
    from the symbol itself)."""
    sym = exch_sym or d.get("exchSym")
    mic, _, rest = str(sym).partition(":")
    root, _, code = rest.partition(".")
    c = {"symbol": d.get("marketSymbol") or root, "sec_type": "FUT" if (d.get("securityType") or "FUT") == "FUT"
         else ("FOP" if d.get("securityType") == "OPT" else d.get("securityType")),
         "exchange": MIC_NAMES.get(mic, mic), "currency": d.get("currencyCode") or "USD",
         "exch_sym": sym, "local_symbol": f"{root}{code}"}
    if len(code) == 3 and code[0] in MONTH_CODES and code[1:].isdigit():
        c["expiry"] = f"20{code[1:]}{MONTH_CODES.index(code[0]) + 1:02d}"
    tick, tick_value = num(d.get("minPriceIncrement")), num(d.get("minPriceIncrementValue"))
    if tick and tick_value:
        c["multiplier"] = round(tick_value / tick, 6)
    elif num(d.get("pointValue")):
        # v3 with no v2 definition: one contract's value / its price, from
        # Ironbeam's margin snapshot.
        c["multiplier"] = num(d["pointValue"])
    if d.get("expirationTime"):
        c["last_trade_date"] = ms_iso(d["expirationTime"])[:10].replace("-", "")
    return {k: v for k, v in c.items() if v is not None}


def contracts_for(symbols):
    found = WIRE.definitions(symbols)
    return {s: contract_of(found[s]) if s in found else contract_of({}, s) for s in symbols}


def mic_for(spec_exchange, root):
    if spec_exchange:
        name = str(spec_exchange).upper()
        return name if name.startswith("X") and name in MIC_NAMES else NAME_MICS.get(name) or name
    mic = ROOT_MICS.get(root)
    if mic:
        return mic
    for s in WIRE.search(WIRE.root_text(root), 20):
        sym = str(s.get("symbol") or "")
        if ":" in sym and sym.split(":", 1)[1].startswith(f"{root}."):
            return sym.split(":", 1)[0]
    raise ToolError(f"Ironbeam lists no futures for root {root}")


def curve(mic, root):
    """The listed contract months of a root, nearest first, still trading."""
    names = WIRE.futures(mic, root)
    defs = WIRE.definitions(names)
    now_ms = time.time() * 1000
    live = [n for n in names if n in defs and (defs[n].get("expirationTime") or now_ms + 1) > now_ms
            and defs[n].get("allowTrading", True)]
    live.sort(key=lambda n: defs[n].get("expirationTime") or 0)
    return live


def resolve(spec):
    """(Ironbeam exch_sym, note) for a contract spec."""
    if isinstance(spec, str):
        spec = {"symbol": spec}
    if not isinstance(spec, dict):
        raise ToolError(f"contract must be an object, got {type(spec).__name__}")
    unknown = set(spec) - SPEC_KEYS
    if unknown:
        raise ToolError(f"unknown contract keys {sorted(unknown)}; allowed: {sorted(SPEC_KEYS)}")
    if spec.get("exch_sym"):
        return str(spec["exch_sym"]), None
    if spec.get("con_id"):
        raise ToolError("con_id is an IBKR contract id; name the contract by symbol (or instrument_id)")
    sec = str(spec.get("sec_type") or "FUT").upper()
    if sec not in ("FUT", "CONTFUT", "FOP"):
        raise ToolError(f"{FUTURES_ONLY}; {sec} is not one")
    root = str(spec.get("symbol") or "").upper().strip()
    local = str(spec.get("local_symbol") or "")
    if local and ":" in local:
        return local, None
    if local and not root:
        raise ToolError("give symbol with local_symbol, or exch_sym (e.g. XCME:MES.Z26)")
    if not root:
        raise ToolError("contract needs symbol, exch_sym or instrument_id")
    if sec == "FOP":
        raise ToolError("name a futures option by exch_sym: its Ironbeam symbol (e.g. XCME:ES.Z26.P5680)")
    mic = mic_for(spec.get("exchange"), root)
    expiry = str(spec.get("expiry") or "").replace("-", "")
    if sec == "FUT" and len(expiry) >= 6:
        return f"{mic}:{root}.{MONTH_CODES[int(expiry[4:6]) - 1]}{int(expiry[:4]) % 100:02d}", None
    months = curve(mic, root)
    if not months:
        raise ToolError(f"Ironbeam lists no trading contract for {mic}:{root}")
    note = f"front month {months[0]}" + (" (Ironbeam has no continuous series)" if sec == "CONTFUT" else "")
    return months[0], note


# ── plumbing ─────────────────────────────────────────────────────────

class Conn:
    def __init__(self, role, client_id):
        self.role = role
        self.client_id = client_id


async def run(fn, timeout=60):
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn), timeout)
    except asyncio.TimeoutError:
        raise ToolError(f"Ironbeam did not answer within {timeout:.0f} s")


def short_id(order_id):
    """The order id the surface shows. Ironbeam's orderId has looked like
    "10789381793652034829-137792297" (demo); its docs show
    "<account>-<number>". An id that does begin with the account loses it
    here, because no account id leaves the broker: the daemon would scrub it
    to "[account]-<number>", an id nothing could act on."""
    s = str(order_id or "")
    account = SESSION.accounts[0] if SESSION is not None and SESSION.accounts else None
    if account and s.startswith(account + "-"):
        s = s[len(account) + 1:]
    return int(s) if s.isdigit() else s


def full_id(order_id):
    """Ironbeam's orderId for an id the surface showed. A v3 id is used as
    given: it carries no account."""
    s = str(order_id)
    if API == "v3":
        return s
    return s if "-" in s else f"{SESSION.account()}-{s}"


def split_id(order_id):
    """(the v3 order, the exit role or None) of an id the surface showed:
    "830195844766160.SL" is that order's stop-loss leg."""
    s = str(order_id)
    head, _, tail = s.rpartition(".")
    if head and tail in EXIT_ROLES:
        return head, EXIT_ROLES[tail]
    return s, None


class OrderBook:
    """The orders this broker placed: orderId -> role, client id, order_ref,
    and for a v3 bracket the prices its exits were asked at."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.orders = {}
        if os.path.exists(path):
            with open(path) as f:
                self.orders = json.load(f)

    def save(self):
        tmp = f"{self.path}.tmp"
        with open(tmp, "w") as f:
            json.dump(self.orders, f)
        os.replace(tmp, self.path)

    def add(self, order_id, conn, order_ref, **extra):
        with self.lock:
            self.orders[str(order_id)] = {"role": conn.role, "client_id": conn.client_id,
                                          "order_ref": order_ref or "aitrader", "placed": now_iso(), **extra}
            self.save()

    def adopt(self, order_id, stored, replaced):
        """Record an order Ironbeam created in place of one this broker
        placed, under the same role, client id and order_ref."""
        with self.lock:
            self.orders[str(order_id)] = {**{k: stored[k] for k in ("role", "client_id", "order_ref")},
                                          "placed": now_iso(), "replaces": str(replaced)}
            self.save()

    def update(self, order_id, **fields):
        with self.lock:
            entry = self.orders.get(str(order_id))
            if entry is not None:
                entry.update(fields)
                self.save()

    def get(self, order_id):
        return self.orders.get(str(order_id))


def owner(order_id, row=None):
    """The order book's record for an order (a v3 exit is its order's), or,
    for a v3 order the book does not hold, the client id and order_ref this
    broker tagged it with (clOrdId "ai<client id>:<order_ref>"): a lost
    orders.json does not orphan the orders."""
    if BOOK is None:
        return None
    base, _ = split_id(order_id)
    stored = BOOK.get(order_id) or BOOK.get(base)
    if stored is None and row is not None:
        tag = str(row.get("clOrdId") or "")
        head, _, ref = tag.partition(":")
        if head.startswith("ai") and head[2:].isdigit():
            stored = {"role": None, "client_id": int(head[2:]), "order_ref": ref or "aitrader"}
    return stored


def client_tag(conn, order_ref):
    return f"ai{conn.client_id}:{order_ref or 'aitrader'}"[:128]


def status_of(o):
    st = str(o.get("status") or "").upper()
    if st in FILLED or (st == "COMPLETE" and num(o.get("fillQuantity")) == num(o.get("quantity"))):
        return "Filled"
    if st in CANCELLED or st == "COMPLETE":
        return "Cancelled"
    if st in REJECTED:
        return "Inactive"
    return "Submitted"


def done(o):
    return str(o.get("status") or "").upper() not in WORKING


def trade_dict(o, contracts, mine_id=None):
    stored = owner(o.get("orderId"), o)
    sym = o.get("exchSym")
    ot = SURFACE_TYPES.get(str(o.get("orderType") or "").upper(), o.get("orderType"))
    duration = str(o.get("duration") or "").upper()
    d = {"order_id": short_id(o.get("orderId")), "perm_id": short_id(o.get("orderId")),
         "client_id": stored["client_id"] if stored else None,
         "contract": contracts.get(sym) or contract_of({}, sym),
         "action": "BUY" if str(o.get("side") or "").upper() == "BUY" else "SELL",
         "quantity": num(o.get("quantity")), "order_type": ot,
         "limit_price": num(o.get("limitPrice")) if ot in ("LMT", "STP LMT") else None,
         "stop_price": num(o.get("stopPrice")) if ot in ("STP", "STP LMT") else None,
         "tif": {"GOOD_TILL_CANCEL": "GTC", "GTC": "GTC", "1": "GTC", "0": "DAY"}.get(duration, duration or None),
         "order_ref": stored["order_ref"] if stored else None,
         "status": status_of(o), "ib_status": o.get("status"),
         "filled": num(o.get("fillQuantity")) or 0.0,
         "remaining": None if num(o.get("quantity")) is None else
         round(num(o.get("quantity")) - (num(o.get("fillQuantity")) or 0.0), 6),
         "avg_fill_price": num(o.get("fillPrice")) or None,
         "parent_id": short_id(o.get("parentOrderId")) if o.get("parentOrderId") else None,
         "linked": [{"order_id": short_id(c)} for c in (o.get("childOrders") or [])] or None}
    if str(o.get("orderType3") or "") in POSITION_EXITS.values():
        d["linked_exit"] = True
    if mine_id is not None:
        d["mine"] = bool(stored) and stored["client_id"] == mine_id
    err = o.get("orderError") or {}
    messages = []
    if err.get("errorText"):
        messages.append(f"{err.get('errorCode')}: {err.get('errorText')}")
    if o.get("statusMsg"):
        messages.append(str(o["statusMsg"]))
    if o.get("note"):
        messages.append(str(o["note"]))
    if messages:
        d["messages"] = messages
    return {k: v for k, v in d.items() if v is not None}


def all_orders(status="ANY"):
    """Every order of the account, as rows of v2's shape (orderId, exchSym,
    side, quantity, orderType, limitPrice, stopPrice, duration, status,
    fillQuantity, fillPrice, parentOrderId, childOrders); under v3 one row per
    leg, an exit's orderId being <orderId>.SL or <orderId>.TP."""
    return WIRE.orders(status)


def v2_orders(status="ANY"):
    return SESSION.get(f"/order/{SESSION.account()}/{status}").get("orders") or []


def orders_by_id(ids, attempts=10):
    ids = [str(i) for i in ids]
    rows = {}
    for _ in range(attempts):
        rows = {str(o.get("orderId")): o for o in all_orders()}
        if all(i in rows for i in ids):
            break
        time.sleep(0.5)
    return [rows[i] for i in ids if i in rows]


def dicts(orders, mine_id=None):
    contracts = contracts_for([o.get("exchSym") for o in orders])
    return [trade_dict(o, contracts, mine_id) for o in orders]


def position_rows():
    """Every position as [Position], however Ironbeam nests them."""
    reply = WIRE.positions()
    out, stack = [], [reply.get("positions")]
    while stack:
        v = stack.pop()
        if isinstance(v, list):
            stack.extend(v)
        elif isinstance(v, dict):
            if v.get("exchSym"):
                out.append(v)
            else:
                stack.extend(v.values())
    return out


def signed(p):
    q = abs(num(p.get("quantity")) or 0.0)
    return -q if str(p.get("side") or "").upper() == "SHORT" else q


def held(exch_sym):
    return sum(signed(p) for p in position_rows() if p.get("exchSym") == exch_sym)


def fills_net(exch_sym):
    """The position the fill ledger's basis holds in one contract."""
    return float((FILLS.state["basis"].get(exch_sym) or {}).get("qty") or 0.0)


def close_size(symbol, quantity):
    """(position, quantity to close) for close_position: the whole position
    Ironbeam lists, or quantity capped at it. The listing is the account
    (FillLedger.reconcile): on 2026-12-17 a close sized from it bought 2 6J
    while the fill ledger put the short at 1, and the listing was right."""
    position = held(symbol)
    if not position:
        raise ToolError(f"no position in {symbol}")
    qty = abs(position) if quantity is None else min(float(quantity), abs(position))
    if qty <= 0:
        raise ToolError("quantity must be positive")
    return position, qty


def order_body(symbol, action, quantity, order_type, limit_price=None, stop_price=None, tif="DAY"):
    action = str(action).upper()
    if action not in ("BUY", "SELL"):
        raise ToolError(f"action must be BUY or SELL, got {action!r}")
    if quantity is None or float(quantity) <= 0:
        raise ToolError("quantity must be positive")
    ot = str(order_type).upper().replace("_", " ")
    if ot not in ORDER_TYPES:
        raise ToolError(f"order_type at Ironbeam: one of {sorted(ORDER_TYPES)} (no trailing stop), got {ot!r}")
    if ot in ("LMT", "STP LMT") and limit_price is None:
        raise ToolError(f"{ot} needs limit_price")
    if ot in ("STP", "STP LMT") and stop_price is None:
        raise ToolError(f"{ot} needs stop_price (the trigger)")
    tif = str(tif or "DAY").upper()
    if tif not in DURATIONS:
        raise ToolError(f"tif at Ironbeam: DAY or GTC, got {tif!r}")
    body = {"accountId": SESSION.account() if SESSION else "", "exchSym": symbol, "side": action,
            "quantity": float(quantity), "orderType": ORDER_TYPES[ot], "duration": DURATIONS[tif],
            "waitForOrderId": True}
    if limit_price is not None and ot in ("LMT", "STP LMT"):
        body["limitPrice"] = float(limit_price)
    if stop_price is not None and ot in ("STP", "STP LMT"):
        body["stopPrice"] = float(stop_price)
    return body


def refuse_unsupported(trail_amount=None, trail_percent=None, trail_stop_price=None, limit_offset=None,
                       good_till="", oca_group="", cash_quantity=None):
    if trail_amount is not None or trail_percent is not None or trail_stop_price is not None \
            or limit_offset is not None:
        raise ToolError(NO_API.format(what="trailing stop (\"currently not supported\")"))
    if good_till:
        raise ToolError("good_till: Ironbeam orders are DAY or GTC only")
    if oca_group:
        raise ToolError("oca_group: Ironbeam links orders only as a bracket's stop and target "
                        "(place_bracket_order)")
    if cash_quantity is not None:
        raise ToolError(f"cash_quantity: {FUTURES_ONLY}, sized in contracts")


def place(body):
    reply = SESSION.request("POST", f"/order/{body['accountId']}/place", body=body)
    order_id = reply.get("orderId")
    if not order_id:
        raise ToolError(f"Ironbeam returned no order id ({reply.get('message')}; strategyId "
                        f"{reply.get('strategyId')}); check open_orders before placing again")
    return str(order_id)


def mine_or_refuse(order_id, row=None):
    stored = owner(order_id, row)
    if stored is None:
        raise ToolError(f"order {order_id} was not placed through this broker; it is left alone")
    return stored


def commission_for(c, qty):
    """broker.toml commission_per_contract (per side, all-in) for this
    root, or None when not given: Ironbeam's fills carry none."""
    table = CFG.get("commission_per_contract") or {}
    rate = table.get(c.get("symbol")) if isinstance(table, dict) else table
    if rate is None and isinstance(table, dict):
        rate = table.get("default")
    return None if rate is None else round(float(rate) * qty, 4)


# ── the two APIs: what differs between v2 and v3 ─────────────────────
#
# Each answers in one shape, v2's field names, so the tools below read the
# same rows whichever API is behind them.

def quote_fields_v2(q):
    return {"bid": num(q.get("b")), "bid_size": num(q.get("bs")), "ask": num(q.get("a")),
            "ask_size": num(q.get("as")), "last": num(q.get("l")), "last_size": num(q.get("sz")),
            "open": num(q.get("op")), "high": num(q.get("hi")), "low": num(q.get("lo")),
            "prior_close": num(q.get("pstt")), "settle": num(q.get("stt")), "volume": num(q.get("tv")),
            "open_interest": num(q.get("oi")), "time": ms_iso(q.get("tt")), "session_date": q.get("sdt")}


def quote_fields_v3(q):
    return {"bid": num(q.get("bid")), "bid_size": num(q.get("bidSize")), "ask": num(q.get("ask")),
            "ask_size": num(q.get("askSize")), "last": num(q.get("last")), "last_size": num(q.get("lastSize")),
            "open": num(q.get("open")), "high": num(q.get("high")), "low": num(q.get("low")),
            "prior_close": num(q.get("previousSettlementPrice")), "settle": num(q.get("settlementPrice")),
            "volume": num(q.get("totalVolume")), "open_interest": num(q.get("openInterest")),
            "time": ms_iso(q.get("tradeTime")),
            "session_date": str(q["sessionDate"]) if q.get("sessionDate") is not None else None}


class V2:
    """Ironbeam API v2 (demo.ironbeamapi.com, live.ironbeamapi.com)."""

    name = "v2"

    def definitions(self, symbols):
        return SESSION.definitions(symbols)

    def root_text(self, root):
        """Search text that finds a root's contracts: v2 searches by symbol
        prefix ("MES.")."""
        return f"{root.upper()}."

    def search_text(self, pattern):
        return pattern if len(pattern) >= 3 else f"{pattern.upper()}."

    def search(self, text, limit):
        """[{symbol, description, min_tick}] for Ironbeam's symbol search."""
        rows = SESSION.get("/info/symbols", {"text": text, "limit": limit}).get("symbols") or []
        return [{"symbol": r.get("symbol"), "description": r.get("description"), "min_tick": num(r.get("minTick"))}
                for r in rows]

    def futures(self, mic, root):
        rows = []
        for exchange in (mic, mic[1:] if mic.startswith("X") else mic):
            try:
                rows = SESSION.get(f"/info/symbol/search/futures/{exchange}/{root}").get("symbols") or []
            except ToolError:
                rows = []
            if rows:
                break
        return [s if ":" in s else f"{mic}:{s}" for s in (str(r.get("symbol") or "") for r in rows)]

    def quotes(self, symbols):
        reply = SESSION.get("/market/quotes", {"symbols": ",".join(symbols)})
        rows = reply.get("Quotes") or reply.get("quotes") or []
        return {q.get("s"): quote_fields_v2(q) for q in rows if q.get("s")}

    def depth(self, symbol):
        reply = SESSION.get("/market/depth", {"symbols": symbol})
        books = reply.get("Depths") or reply.get("depths") or []
        book = next((b for b in books if b.get("s") == symbol), None)
        if not book:
            return None

        def levels(side):
            return [{"price": num(x.get("p")), "size": num(x.get("sz")), "orders": x.get("o")}
                    for x in sorted(book.get(side) or [], key=lambda x: x.get("l") or 0)]
        return levels("b"), levels("a")

    def balance(self):
        rows = SESSION.get(f"/account/{SESSION.account()}/balance", {"balanceType": "CURRENT_OPEN"}).get("balances") or []
        return rows[0] if rows else None

    def positions(self):
        return SESSION.get(f"/account/{SESSION.account()}/positions")

    def margin(self, symbol):
        return (SESSION.get("/info/security/margin", {"symbols": symbol}).get("securityMarginAndValues") or [{}])[0]

    def fills(self):
        return SESSION.get(f"/account/{SESSION.account()}/fills").get("fills") or []

    def orders(self, status="ANY"):
        return v2_orders(status)

    def ping(self):
        SESSION.get("/account/getAllAccounts")


class V3:
    """Ironbeam API v3 (api.ironbeamapi.com, the simulated deployment)."""

    name = "v3"

    def __init__(self):
        self.lock = threading.Lock()
        self.details = {}
        self.legs = {}          # legId -> the id the surface shows for that leg
        self.ref_warned = False

    # contracts

    def definitions(self, symbols):
        """v2's definition (it has the tick size and tick value; v3 publishes
        neither) when the v2 session can read it, else v3's, with dollars
        per point from the margin snapshot (contract value / price)."""
        want = [s for s in dict.fromkeys(symbols) if s]
        got = {}
        if REF is not None and not REF.refused:
            try:
                got = REF.definitions(want)
            except ToolError as exc:
                if not self.ref_warned:
                    log.warning("Ironbeam v2 definitions unreadable (%s); tick size and value are not known", exc)
                    self.ref_warned = True
        missing = [s for s in want if s not in got]
        now = time.time()
        ask = [s for s in missing if not (s in self.details and self.details[s][0] > now)]
        for i in range(0, len(ask), 10):
            chunk = ask[i:i + 10]
            rows = SESSION.get("/reference/securityDefinitions", {"symbols": ",".join(chunk)}).get(
                "securityDefinitions") or []
            for d in rows:
                sym = d.get("exchSym")
                if sym not in chunk:
                    continue
                entry = {"exchSym": sym, "securityType": d.get("securityType"),
                         "productDescription": d.get("productDescription"), "marketComplex": d.get("marketComplex"),
                         "marketGroup": d.get("marketGroup"), "expirationTime": d.get("expirationTime")}
                try:
                    m = self.margin(sym)
                    price, value = num(m.get("currentPrice")), num(m.get("currentValue"))
                    if price and value:
                        entry["pointValue"] = round(value / price, 6)
                except ToolError:
                    pass
                self.details[sym] = (now + DETAILS_TTL_SEC, entry)
        got.update({s: self.details[s][1] for s in missing if s in self.details})
        return got

    def root_text(self, root):
        """v3's finder matches a product code exactly ("MES")."""
        return root.upper()

    def search_text(self, pattern):
        return pattern

    def search(self, text, limit):
        rows = SESSION.get("/search/symbolFinder", {"text": text[:20], "limit": limit}).get("symbols") or []
        return [{"symbol": r.get("symbol"), "description": r.get("description")} for r in rows
                if (r.get("symbolType") or "FUT") == "FUT"]

    def futures(self, mic, root):
        rows = SESSION.get("/search/futures", {"exchange": mic, "marketGroup": root, "limit": 5000}).get("symbols") or []
        return [str(r.get("symbol")) for r in rows if r.get("symbol")]

    # market data

    def quotes(self, symbols):
        out = {}
        for i in range(0, len(symbols), 10):
            reply = SESSION.get("/market/quotes", {"symbols": ",".join(symbols[i:i + 10])})
            for q in reply.get("quotes") or reply.get("Quotes") or []:
                if q.get("exchSym"):
                    out[q["exchSym"]] = quote_fields_v3(q)
        return out

    def depth(self, symbol):
        reply = SESSION.get("/market/depth", {"symbols": symbol})
        book = next((b for b in reply.get("depths") or [] if b.get("exchSym") == symbol), None)
        if not book:
            return None

        def levels(side):
            return [{"price": num(x.get("price")), "size": num(x.get("size")), "orders": x.get("orderCount")}
                    for x in sorted(book.get(side) or [], key=lambda x: x.get("level") or 0)]
        return levels("bids"), levels("asks")

    # account

    def balance(self):
        rows = SESSION.get("/account/balances", {"accountId": SESSION.account(), "type": "CURRENT_OPEN"}).get(
            "balances") or []
        return rows[0] if rows else None

    def positions(self):
        return SESSION.get("/account/positions", {"accountId": SESSION.account()})

    def margin(self, symbol):
        return (SESSION.get("/reference/securityMargin", {"symbols": symbol}).get("securityMarginAndValues") or [{}])[0]

    def fills(self):
        """Today's fills in v2's shape. A v3 fill names its leg
        (<account>-<legId>); orderId here is the id the surface shows for
        that leg, so a fill is matched to the order that placed it."""
        rows = SESSION.get("/account/fills", {"accountId": SESSION.account()}).get("fills") or []
        account = SESSION.account()
        legs = []
        for f in rows:
            leg = str(f.get("orderId") or "")
            acct = str(f.get("accountId") or account)
            if leg.startswith(acct + "-"):
                leg = leg[len(acct) + 1:]
            legs.append(leg)
        if any(leg not in self.legs for leg in legs):
            self.orders()
        out = []
        for f, leg in zip(rows, legs):
            # The fill's time is timeOrderEvent (nanoseconds since the epoch).
            # fillDate is the ORDER's time: a stop placed at 08:41:20 CST that
            # filled at 09:18:32 carried fillDate 08:41:20 (demo, 2026-11-23).
            when = epoch_ms(f.get("timeOrderEvent")) or num(f.get("fillDate"))
            ordered, total = num(f.get("quantity")), num(f.get("fillTotalQuantity"))
            out.append({"orderUpdateId": f.get("orderUpdateId"), "orderId": self.legs.get(leg, leg),
                        "exchSym": f.get("exchSym"), "side": f.get("side"),
                        "fillQuantity": abs(num(f.get("fillQuantity")) or 0.0), "fillPrice": num(f.get("fillPrice")),
                        "quantity": None if ordered is None else abs(ordered),
                        "fillTotalQuantity": None if total is None else abs(total),
                        "fillDate": ms_iso(when) if when else None, "timeOrderEvent": when or 0})
        return out

    # orders

    def orders(self, status="ANY"):
        reply = SESSION.get("/order/updates", {"accountId": SESSION.account(), "orderState": "ALL"})
        raw = reply.get("orders") or []
        rows = []
        for o in raw:
            rows.extend(self.leg_rows(o))
        self.anchor(rows)
        return rows

    def order(self, order_id):
        """The rows of one v3 order (its legs), or [] when Ironbeam does
        not list it (yet)."""
        try:
            reply = SESSION.get(f"/order/{order_id}")
        except ToolError as exc:
            if "404" in str(exc) or "not found" in str(exc).lower():
                return []
            raise
        o = reply.get("order") or {}
        return self.leg_rows(o) if o else []

    def leg_rows(self, o):
        """One v3 order as rows of v2's shape: the entry under the order's
        id, each exit under <orderId>.SL / .TP with the entry as its parent.
        An exit Ironbeam has not sent yet (it sends them when the entry
        fills) is shown from the prices this broker asked for, WAITING."""
        oid = str(o.get("orderId"))
        legs = {str(leg.get("role") or "").upper(): leg for leg in o.get("legs") or []}
        main = legs.get("MAIN") or next(iter(legs.values()), None)
        if main is None:
            return []
        stored = owner(oid, o) or {}
        bracket = stored.get("bracket")
        entry = self.row(main, oid, None, o)
        if "MAIN" not in legs:
            return [entry]          # an exit standing alone on the position: one order, one row
        exits = []
        for role, suffix in (("STOP_LOSS", "SL"), ("TAKE_PROFIT", "TP")):
            leg = legs.get(role) or legs.get(f"POSITION_{role}")
            if leg is not None:
                exits.append(self.row(leg, f"{oid}.{suffix}", oid, o))
            elif bracket:
                exits.append(self.unsent_exit(entry, f"{oid}.{suffix}", role, bracket, o))
        entry["childOrders"] = [e["orderId"] for e in exits]
        return [entry] + exits

    def unsent_exit(self, entry, sid, role, bracket, o):
        """A bracket exit Ironbeam holds back until the entry fills, from
        the prices this broker asked for. Cancelled when it was switched off
        or its entry ended unfilled."""
        disabled = role in (bracket.get("disabled") or [])
        dead = done(entry) and not (num(entry.get("fillQuantity")) or 0)
        stop = role == "STOP_LOSS"
        return {"orderId": sid, "exchSym": entry.get("exchSym"),
                "side": "SELL" if str(entry.get("side")).upper() == "BUY" else "BUY",
                "quantity": entry.get("quantity"), "orderType": "STOP" if stop else "LIMIT",
                "stopPrice": num(bracket.get("stop")) if stop else None,
                "limitPrice": None if stop else num(bracket.get("target")),
                "duration": entry.get("duration"), "status": "CANCELED" if disabled or dead else "WAITING",
                "fillQuantity": 0, "parentOrderId": entry["orderId"], "childOrders": [],
                "updateTime": entry.get("updateTime"), "clOrdId": o.get("clOrdId"),
                "note": None if disabled or dead else "Ironbeam sends this exit when the entry fills"}

    def row(self, leg, sid, parent, o, children=None):
        if leg.get("legId"):
            self.legs[str(leg["legId"])] = sid
        status = str(leg.get("status") or "").upper()
        if status == "REPLACED":
            status = "NEW"
        return {"orderId": sid, "exchSym": leg.get("exchSym"), "side": leg.get("side"),
                "quantity": num(leg.get("quantity")), "orderType": leg.get("kind"),
                "limitPrice": num(leg.get("limitPrice")), "stopPrice": num(leg.get("stopPrice")),
                "duration": leg.get("duration"), "status": status,
                "fillQuantity": num(leg.get("filledQuantity")) or 0, "fillPrice": num(leg.get("avgFillPrice")),
                "parentOrderId": parent or "", "childOrders": children or [],
                "updateTime": leg.get("updateTime") or o.get("updateTime"), "statusMsg": leg.get("statusMsg"),
                "clOrdId": o.get("clOrdId"), "orderType3": o.get("orderType")}

    def anchor(self, rows):
        """Set a filled bracket's exits from its actual fill price, so they
        sit at the prices the placer asked for. Ironbeam measures a v3
        bracket's exits from the entry's average fill; they were sent as
        distances from the entry price, which a fill at another price moves.
        Done once per bracket, after the entry has filled in full. The
        stream and a tool call can both get here; one does it."""
        if BOOK is None or not self.lock.acquire(blocking=False):
            return
        try:
            self.anchor_all(rows)
        finally:
            self.lock.release()

    def anchor_all(self, rows):
        by_id = {r["orderId"]: r for r in rows}
        for oid, stored in list(BOOK.orders.items()):
            bracket = stored.get("bracket")
            if not bracket or bracket.get("anchored"):
                continue
            main = by_id.get(oid)
            if main is None:
                continue
            filled, qty, avg = num(main.get("fillQuantity")) or 0, num(main.get("quantity")), num(main.get("fillPrice"))
            if done(main) and not filled:
                BOOK.update(oid, bracket={**bracket, "anchored": True})
                continue
            if not (qty and filled >= qty and avg):
                continue
            buy = str(main.get("side")).upper() == "BUY"
            legs = []
            for role, key in (("STOP_LOSS", "stop"), ("TAKE_PROFIT", "target")):
                if role in (bracket.get("disabled") or []) or bracket.get(key) is None:
                    continue
                price = float(bracket[key])
                offset = (avg - price) if (buy == (role == "STOP_LOSS")) else (price - avg)
                sent = offset_from(bracket, role)
                if offset <= 0:
                    log.warning("Ironbeam bracket %s: filled at %s, beyond its %s at %s; left at its distance "
                                "from the entry price", oid, avg, key, price)
                    BOOK.update(oid, bracket={**bracket, "anchored": True,
                                              "anchor_error": f"filled at {avg}, beyond the {key} at {price}"})
                    legs = []
                    break
                if sent is None or abs(offset - sent) > 1e-9:
                    legs.append({"role": role, "priceOffset": round(offset, 10)})
            else:
                if legs:
                    try:
                        SESSION.request("PUT", "/order/modify", body={"orderId": oid, "legs": legs})
                    except ToolError as exc:
                        log.warning("Ironbeam bracket %s: setting its exits from the fill at %s failed: %s",
                                    oid, avg, exc)
                        continue
                BOOK.update(oid, bracket={**bracket, "anchored": True, "fill": avg})

    def ping(self):
        SESSION.get("/reference/userInfo", {"includeAccounts": "false"})


def offset_from(bracket, role):
    """The distance a v3 bracket exit was last sent at, from its reference
    (the entry price before the fill)."""
    ref = num(bracket.get("ref"))
    price = num(bracket.get("stop" if role == "STOP_LOSS" else "target"))
    if ref is None or price is None:
        return None
    buy = bracket.get("side") == "BUY"
    return (ref - price) if (buy == (role == "STOP_LOSS")) else (price - ref)


# ── fills and realized P&L ───────────────────────────────────────────

class FillLedger:
    """Ironbeam's fills (each an execution, exec_id its orderUpdateId), kept
    with realized P&L by average cost. Ironbeam's fills endpoint takes no
    date range and its depth is undocumented, so every fill seen is kept
    here (35 days). The cost basis starts from the account's positions the
    first time this runs; fills from before then have no realized P&L.

    A fill that adds nothing to its order is a repeated report, not an
    execution: its fillTotalQuantity is not above what the order has already
    filled, or it would take the order past its quantity. Ironbeam reported
    one 6A sell twice under two ids (2026-12-15, an order for 1). Such a
    report is kept under "duplicates" and left out of the fills and the
    basis.

    Ironbeam's listed positions are the account, and the basis follows them
    (`reconcile`): the demo account's fills did not add up to its book
    (2026-12-14..17), and the book was what settled."""

    KEEP_DAYS = 35

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.state = {"seeded": False, "seen": {}, "basis": {}, "fills": []}
        if os.path.exists(path):
            with open(path) as f:
                self.state = json.load(f)
        self.state.setdefault("filled", {})
        self.state.setdefault("duplicates", [])
        self.state.setdefault("reconciled", [])

    def reconcile(self, rows):
        """Bring the basis to the positions Ironbeam lists (`rows`, as
        position_rows gives them); the entries it changed.

        Ironbeam's book is the account. On the demo account its fills did
        not add up to it: a close was booked to cash while the position it
        closed stayed listed and marked, and a later opposite fill closed it
        again (MES, closed at 7015 on 2026-12-16, listed short until bought
        on 12-17). The listing was what settled. At 2026-12-17 13:14 UTC the
        trader bought back every listed position: net liquidity went from
        51,028.75 (cash 51,285, open equity -256.25) to 51,005 in cash with
        nothing listed and no margin, while the basis held four longs that
        were not there. A realized P&L figured against such a basis is
        wrong, so each contract whose basis differs from the listing is
        seeded again from it (its net quantity, the rows' average price),
        logged, and kept under "reconciled" with both numbers.

        A listing read a moment before it shows a fill just taken is seeded
        back and set right at the next read; a fill between the two would
        be figured against the older position."""
        with self.lock:
            listed = {}
            for p in rows:
                q = signed(p)
                if q:
                    net, size, cost = listed.get(p["exchSym"], (0.0, 0.0, 0.0))
                    listed[p["exchSym"]] = (net + q, size + abs(q), cost + abs(q) * (num(p.get("price")) or 0.0))
            basis = AverageCost(self.state["basis"])
            held_by_basis = {s for s, b in self.state["basis"].items() if b.get("qty")}
            moved = []
            for s in sorted(set(listed) | held_by_basis):
                net, size, cost = listed.get(s, (0.0, 0.0, 0.0))
                had = float((self.state["basis"].get(s) or {}).get("qty") or 0.0)
                if abs(net - had) <= 1e-9:
                    continue
                basis.seed(s, net, cost / size if size else 0.0)
                entry = {"time": now_iso(), "exch_sym": s, "basis_qty": had, "listed_qty": net}
                self.state["reconciled"].append(entry)
                moved.append(entry)
                log.warning("fill ledger basis for %s was %+g, Ironbeam lists %+g: seeded from the listing",
                            s, had, net)
            if moved:
                self.save()
            return moved

    def save(self):
        cutoff = (dt.datetime.now(UTC) - dt.timedelta(days=self.KEEP_DAYS)).isoformat()
        self.state["fills"] = [r for r in self.state["fills"] if (r.get("time") or "") >= cutoff]
        self.state["duplicates"] = [r for r in self.state["duplicates"] if (r.get("time") or "") >= cutoff]
        self.state["reconciled"] = [r for r in self.state["reconciled"] if (r.get("time") or "") >= cutoff]
        tmp = f"{self.path}.tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f)
        os.replace(tmp, self.path)

    def take(self, fills, seeding=False):
        """Record fills not yet seen, oldest first; the new rows."""
        fresh = [f for f in fills if f.get("orderUpdateId") and f["orderUpdateId"] not in self.state["seen"]
                 and (num(f.get("fillQuantity")) or 0) > 0]
        fresh.sort(key=lambda f: f.get("timeOrderEvent") or 0)
        contracts = contracts_for([f.get("exchSym") for f in fresh])
        basis = AverageCost(self.state["basis"])
        new = []
        for f in fresh:
            qty = num(f.get("fillQuantity"))
            order = f.get("orderId")
            before = self.state["filled"].get(order, 0.0) if order else 0.0
            total = num(f.get("fillTotalQuantity"))
            ordered = num(f.get("quantity"))
            if order and ((total is not None and total <= before)
                          or (ordered is not None and before + qty > ordered + 1e-9)):
                when = f.get("fillDate") or ms_iso(f.get("timeOrderEvent")) or now_iso()
                self.state["seen"][f["orderUpdateId"]] = when
                self.state["duplicates"].append({
                    "exec_id": f["orderUpdateId"], "time": when, "exch_sym": f.get("exchSym"),
                    "order_id": short_id(order), "side": f.get("side"), "shares": qty,
                    "price": num(f.get("fillPrice")), "order_quantity": ordered,
                    "fill_total_quantity": total, "already_filled": before})
                log.warning("fill %s on order %s adds nothing to it (already filled %s of %s, total %s): "
                            "kept as a repeated report", f["orderUpdateId"], order, before, ordered, total)
                continue
            if order:
                self.state["filled"][order] = total if total is not None else before + qty
            c = contracts.get(f.get("exchSym")) or contract_of({}, f.get("exchSym"))
            price = num(f.get("fillPrice"))
            side = "BOT" if str(f.get("side") or "").upper() == "BUY" else "SLD"
            commission = commission_for(c, qty)
            realized = None if seeding else basis.apply(f["exchSym"], side, qty, price, commission,
                                                        float(c.get("multiplier") or 1.0))
            stored = owner(f.get("orderId"))
            row = {"exec_id": f["orderUpdateId"],
                   "time": f.get("fillDate") or ms_iso(f.get("timeOrderEvent")) or now_iso(),
                   "contract": c, "side": side, "shares": qty, "price": price,
                   "order_id": short_id(f.get("orderId")), "perm_id": short_id(f.get("orderId")),
                   "client_id": stored["client_id"] if stored else None,
                   "order_ref": stored["order_ref"] if stored else None,
                   "commission": commission, "realized_pnl": realized}
            row = {k: v for k, v in row.items() if v is not None}
            self.state["seen"][f["orderUpdateId"]] = row["time"]
            self.state["fills"].append(row)
            new.append(row)
        return new

    def sync(self):
        with self.lock:
            fills = WIRE.fills()
            seeding = not self.state["seeded"]
            if seeding:
                basis = AverageCost(self.state["basis"])
                for p in position_rows():
                    basis.seed(p["exchSym"], signed(p), num(p.get("price")))
            new = self.take(fills, seeding)
            self.state["seeded"] = True
            if new or seeding:
                self.save()
            return new


# ── the stream ───────────────────────────────────────────────────────

class Stream:
    """Ironbeam's one WebSocket: account updates (orders, fills, positions,
    balances) arrive on it unasked; quotes for up to 10 symbols when
    subscribed. Reopened (new stream id, subscriptions again) whenever it
    closes. A status change is read from REST, never from an order frame
    (live frames have been reported carrying a status that never changes)."""

    # How many symbols a watch may hold: v2 carries 10 quote symbols a stream.
    watch_cap = STREAM_SYMBOL_CAP

    def __init__(self, emit):
        self.emit = emit
        self.stopping = threading.Event()
        self.stream_id = None
        self.quotes = []
        self.lock = threading.Lock()
        self.last_ping = None
        self.order_state = {}
        # The daemon's push stream: symbols held until unwatched, and what is
        # known of each one's quote (a frame may carry only what changed).
        self.watched = set()
        self.known = {}

    def room(self):
        """How many symbols nobody watches may stay subscribed (quote()
        subscribes one so REST will answer for it)."""
        return max(0, STREAM_SYMBOL_CAP - len(self.watched))

    def keep(self, symbols):
        """The symbols to hold subscribed after these are asked for: every
        watched one, and the most recently quoted others that fit."""
        with self.lock:
            for s in symbols:
                if s in self.quotes:
                    self.quotes.remove(s)
                self.quotes.append(s)
            room = self.room()
            recent = [s for s in self.quotes if s not in self.watched]
            recent = recent[-room:] if room else []
            self.quotes = [s for s in self.quotes if s in self.watched or s in recent]
            return list(self.quotes)

    def watch(self, symbol, seed):
        """Hold `symbol` and push its quote updates as `tick` events, the
        first one from `seed` (its quote as REST gives it now)."""
        with self.lock:
            if symbol not in self.watched and len(self.watched) >= self.watch_cap:
                raise ToolError(f"Ironbeam's stream carries quotes for {self.watch_cap} symbols and "
                                f"{len(self.watched)} are held")
            self.watched.add(symbol)
            self.known[symbol] = {k: v for k, v in (seed or {}).items() if v is not None}
        self.subscribe_quotes([symbol])
        self.push(symbol)

    def unwatch(self, symbols):
        with self.lock:
            self.watched.difference_update(symbols)
            self.quotes = [s for s in self.quotes if s not in symbols]
            for s in symbols:
                self.known.pop(s, None)
            left = list(self.quotes)
        self.release(symbols, left)

    def release(self, symbols, left):
        """v2 has one list per stream: sending it again without these drops
        them, and with none left they are unsubscribed by name."""
        if not self.stream_id:
            return
        if left:
            SESSION.get(f"/market/quotes/subscribe/{self.stream_id}", {"symbols": ",".join(left)})
        else:
            SESSION.get(f"/market/quotes/unsubscribe/{self.stream_id}", {"symbols": ",".join(symbols)})

    def push(self, symbol):
        known = self.known.get(symbol)
        if known:
            self.emit("tick", {"role": "all", "native_id": symbol,
                               **{k: known[k] for k in TICK_KEYS if k in known}})

    def on_quotes(self, rows, key, fields):
        """Quote frames. Each is merged into what is known of its symbol,
        because v3 sends only the fields that changed; a watched symbol's
        merged quote is pushed as a tick."""
        for q in rows or []:
            symbol = q.get(key)
            if symbol not in self.watched:
                continue
            with self.lock:
                known = self.known.setdefault(symbol, {})
                known.update({k: v for k, v in fields(q).items() if v is not None})
            self.push(symbol)

    def feed_down(self, why):
        """The socket is gone: every watched symbol's quote is unreadable
        until the stream is back and sends it again."""
        for symbol in list(self.watched):
            self.emit("tick_error", {"role": "all", "native_id": symbol,
                                     "error": f"Ironbeam's quote stream is down: {why}"})

    def open_socket(self):
        token = SESSION.token or SESSION.sign_in()
        self.stream_id = SESSION.get("/stream/create").get("streamId")
        if not self.stream_id:
            raise ToolError("Ironbeam gave no stream id")
        return ws_connect(f"wss://{SESSION.host}/v2/stream/{self.stream_id}?token={token}",
                          open_timeout=15, close_timeout=5, max_size=None)

    def subscribe_quotes(self, symbols):
        """Keep these symbols subscribed: the watched ones, and the most
        recent others up to the stream's 10."""
        want = self.keep(symbols)
        if self.stream_id and want:
            SESSION.get(f"/market/quotes/subscribe/{self.stream_id}", {"symbols": ",".join(want)})

    def on_orders(self):
        """Order status from REST: an order_status event for each change,
        and the fill ledger synced when anything filled."""
        rows = all_orders()
        changed, filled = [], False
        for o in rows:
            state = (o.get("status"), o.get("fillQuantity"))
            if self.order_state.get(o.get("orderId")) != state:
                self.order_state[o.get("orderId")] = state
                changed.append(o)
                filled = filled or (num(o.get("fillQuantity")) or 0) > 0
        for d in dicts(changed):
            self.emit("order_status", {"role": "all", "connection": "ironbeam", "order": d})
        if filled:
            for row in FILLS.sync():
                self.emit("fill", {"role": "all", "connection": "ironbeam", **row})

    def run(self):
        backoff = 1.0
        while not self.stopping.is_set():
            try:
                with self.open_socket() as ws:
                    SESSION.mark(True)
                    backoff = 1.0
                    if self.quotes:
                        self.subscribe_quotes([])
                    while not self.stopping.is_set():
                        msg = json.loads(ws.recv(timeout=30))
                        if "p" in msg:
                            self.last_ping = time.time()
                        if "q" in msg:
                            self.on_quotes(msg["q"], "s", quote_fields_v2)
                        if "o" in msg or "f" in msg:
                            self.on_orders()
                        if "r" in msg:
                            log.info("Ironbeam stream reset notice: %s", msg["r"])
            except Exception as exc:
                SESSION.mark(False, f"stream: {exc}")
                self.feed_down(exc)
                log.warning("Ironbeam stream: %s; reopening in %.0f s", exc, backoff)
                self.stopping.wait(backoff)
                backoff = min(backoff * 2, 60.0)


def open_v3_socket():
    """A v3 WebSocket (wss://<host>/stream, the token in the header), past
    its hello frame: only the hello proves the token was taken."""
    token = SESSION.token or SESSION.sign_in()
    ws = ws_connect(f"wss://{SESSION.host}/stream", additional_headers={"Authorization": f"Bearer {token}"},
                    open_timeout=15, close_timeout=5, max_size=None)
    deadline = time.time() + 15
    while time.time() < deadline:
        msg = json.loads(ws.recv(timeout=max(0.1, deadline - time.time())))
        if msg.get("operation") == "hello":
            return ws
    ws.close()
    raise ToolError("Ironbeam's stream sent no hello")


class StreamV3(Stream):
    """Ironbeam v3's WebSocket: orderUpdates for the account, quotes when
    subscribed. Server pings keep the socket up (the library answers them);
    an application ping every 10 s gives the liveness shown in status."""

    PING_SEC = 10.0
    # v3's quotes feed is capped per user, 1,000 symbols by default
    # (docs/ironbeam-api-v3/stream-spec.json). Past it Ironbeam answers
    # SUBSCRIPTION_LIMIT, which is pushed as that symbol's tick_error.
    watch_cap = 1000

    def __init__(self, emit):
        super().__init__(emit)
        self.ws = None
        self.send_lock = threading.Lock()

    def room(self):
        return STREAM_SYMBOL_CAP

    def release(self, symbols, left):
        self.send({"operation": "unsubscribe", "feed": "quotes", "symbols": list(symbols)})

    def send(self, msg):
        ws = self.ws
        if ws is None:
            return False
        with self.send_lock:
            ws.send(json.dumps(msg))
        return True

    def subscribe_quotes(self, symbols):
        want = self.keep(symbols)
        if want:
            self.send({"operation": "subscribe", "feed": "quotes", "symbols": want})

    def run(self):
        backoff = 1.0
        while not self.stopping.is_set():
            try:
                with open_v3_socket() as ws:
                    self.ws = ws
                    SESSION.mark(True)
                    backoff = 1.0
                    self.send({"operation": "subscribe", "feed": "orderUpdates", "accountId": SESSION.account(),
                               "sendPrior": False})
                    if self.quotes:
                        self.subscribe_quotes([])
                    next_ping = 0.0
                    while not self.stopping.is_set():
                        if time.time() >= next_ping:
                            self.send({"operation": "ping"})
                            next_ping = time.time() + self.PING_SEC
                        try:
                            msg = json.loads(ws.recv(timeout=self.PING_SEC))
                        except TimeoutError:
                            continue
                        op = msg.get("operation")
                        if op == "pong":
                            self.last_ping = time.time()
                        elif op == "error":
                            log.warning("Ironbeam stream error frame: %s", msg.get("message"))
                            if msg.get("feed") == "quotes" and msg.get("symbol") in self.watched:
                                self.emit("tick_error", {"role": "all", "native_id": msg["symbol"],
                                                         "error": f"Ironbeam: {msg.get('message')}"})
                        elif msg.get("Quotes"):
                            self.on_quotes(msg["Quotes"], "exchSym", quote_fields_v3)
                        elif msg.get("orders"):
                            self.on_orders()
            except Exception as exc:
                SESSION.mark(False, f"stream: {exc}")
                self.feed_down(exc)
                log.warning("Ironbeam stream: %s; reopening in %.0f s", exc, backoff)
                self.stopping.wait(backoff)
                backoff = min(backoff * 2, 60.0)
            finally:
                self.ws = None


# ── tools: connection and account ────────────────────────────────────

async def status(conn) -> dict:
    """Connection health. No account id and nothing that says which kind of
    account this is."""
    def go():
        WIRE.ping()
        return {"version": __version__, "backend": "ironbeam", "healthy": SESSION.healthy,
                "client_id": conn.client_id, "server_time": now_iso(), "reconnects": SESSION.reconnects,
                "stream_ping_age_sec": None if STREAM.last_ping is None else round(time.time() - STREAM.last_ping, 1)}
    return await run(go)


async def account(conn) -> dict:
    """Account summary in IBKR's tags, from Ironbeam's current balance and
    margin. Ironbeam reports no buying power."""
    def go():
        b = WIRE.balance()
        if not b:
            raise ToolError("Ironbeam returned no balance")
        margin = (b.get("marginInfo") or {}).get("marginO") or {}
        with_orders = (b.get("marginInfo") or {}).get("marginOW") or {}
        summary = {"NetLiquidation": num(b.get("netLiquidity")), "TotalCashValue": num(b.get("cashBalance")),
                   "AvailableFunds": num(b.get("netLiquidityAvailable")),
                   "EquityWithLoanValue": num(b.get("totalEquity")),
                   "InitMarginReq": num(margin.get("initialTotalMargin")),
                   "MaintMarginReq": num(margin.get("maintenanceTotalMargin")),
                   "InitMarginWithOrders": num(with_orders.get("initialTotalMargin")),
                   "UnrealizedPnL": num(b.get("openTradeEquity")),
                   "CashAvailable": num(b.get("cashBalanceAvailable")),
                   "AccountType": "Futures", "Currency": b.get("currencyCode") or "USD"}
        return {"summary": {k: v for k, v in summary.items() if v is not None},
                "cash_by_currency": {b.get("currencyCode") or "USD": num(b.get("cashBalance"))},
                "pnl": {"daily": None, "unrealized": None, "realized": None}}
    return await run(go)


def quotes_for(symbols):
    """{exch_sym: the surface's quote fields}. A symbol Ironbeam answers
    nothing for is subscribed on the stream and asked once more."""
    got = WIRE.quotes(symbols)
    missing = [s for s in symbols if s not in got]
    if missing and STREAM is not None and (STREAM.stream_id or getattr(STREAM, "ws", None) is not None):
        STREAM.subscribe_quotes(missing)
        time.sleep(1.0)
        got.update(WIRE.quotes(missing))
    return got


async def positions(conn) -> list:
    """Every position Ironbeam lists: quantity (negative short), average cost
    per contract (multiplier included), market price and value, unrealized
    P&L, and Ironbeam's position_id and date_opened. The fill ledger's basis
    is brought to this list on every read (FillLedger.reconcile)."""
    def go():
        FILLS.sync()
        rows = [p for p in position_rows() if signed(p)]
        FILLS.reconcile(rows)
        symbols = list(dict.fromkeys(p["exchSym"] for p in rows))
        contracts = contracts_for(symbols)
        quotes = quotes_for(symbols) if symbols else {}
        out = []
        for p in rows:
            s = p["exchSym"]
            c = contracts[s]
            mult = float(c.get("multiplier") or 1.0)
            q = signed(p)
            last = (quotes.get(s) or {}).get("last")
            avg = num(p.get("price"))
            row = {"contract": c, "position": q,
                   "avg_cost": None if avg is None else round(avg * mult, 4),
                   "market_price": last, "market_value": None if last is None else round(q * last * mult, 2),
                   "unrealized_pnl": num(p.get("unrealizedPL")), "realized_pnl": None,
                   "position_id": p.get("positionId"), "date_opened": p.get("dateOpened")}
            out.append(row)
        return out
    return await run(go)


# ── tools: contracts ─────────────────────────────────────────────────

async def search_symbols(conn, pattern: str) -> list:
    """Find futures by root or name (Ironbeam's symbol search; at least 3
    characters, e.g. "MES." or "Gold")."""
    def go():
        out = []
        for r in WIRE.search(WIRE.search_text(pattern), 50):
            c = contract_of({}, r.get("symbol"))
            c.update(description=r.get("description"), min_tick=r.get("min_tick"))
            out.append({k: v for k, v in c.items() if v is not None})
        return out
    return await run(go)


def detail_row(d):
    c = contract_of(d)
    hours = exchange_hours.hours_strings("FUT", c.get("symbol"))
    row = {"contract": c, "long_name": d.get("productDescription"), "min_tick": num(d.get("minPriceIncrement")),
           "tick_value": num(d.get("minPriceIncrementValue")), "price_magnifier": 1,
           "multiplier": c.get("multiplier"), "contract_month": c.get("expiry"),
           "last_trade_time": ms_iso(d.get("expirationTime")), "category": d.get("marketComplex"),
           "industry": d.get("marketGroup"), "allow_trading": d.get("allowTrading")}
    if hours:
        row["time_zone"], row["trading_hours"], row["liquid_hours"] = hours
        row["hours_source"] = "exchange calendar (pandas_market_calendars)"
    return {k: v for k, v in row.items() if v is not None}


async def contract_details(conn, contract: dict, limit: int = 25) -> list:
    """Every contract matching a spec. A futures spec with no expiry lists
    the curve, nearest first."""
    def go():
        spec = contract if isinstance(contract, dict) else {"symbol": contract}
        if not spec.get("expiry") and not spec.get("exch_sym") and str(spec.get("sec_type") or "FUT").upper() == "FUT":
            root = str(spec.get("symbol") or "").upper()
            names = curve(mic_for(spec.get("exchange"), root), root)[:max(1, int(limit))]
        else:
            names = [resolve(spec)[0]]
        defs = WIRE.definitions(names)
        if not defs:
            raise ToolError(f"Ironbeam defines none of {names} (or the login has no data entitlement for them)")
        return [detail_row(defs[n]) for n in names if n in defs]
    return await run(go)


# ── tools: market hours ──────────────────────────────────────────────

hours_cache = {}


def contract_hours(spec):
    key = json.dumps(spec, sort_keys=True)
    hit = hours_cache.get(key)
    if hit and time.time() < hit[0]:
        return hit[1]
    symbol, _ = resolve(spec)
    c = contracts_for([symbol])[symbol]
    hours = exchange_hours.hours_strings("FUT", c.get("symbol"))
    if hours is None:
        raise ToolError(f"no exchange calendar here for {c.get('symbol')}; its hours are not guessed from "
                        "another product's")
    tz, trading_s, liquid_s = hours
    trading, closed, covered = session_hours.parse(trading_s, tz)
    liquid, _, _ = session_hours.parse(liquid_s, tz)
    value = (c, tz, trading, liquid, closed, covered)
    local = dt.datetime.now(ZoneInfo(tz))
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)
    hours_cache[key] = (midnight.timestamp(), value)
    return value


def hours_items(contracts, asset_classes):
    if not contracts and not asset_classes:
        asset_classes = ["futures"]
    items = [({"contract": c}, c) for c in (contracts or [])]
    for cls in asset_classes or []:
        cls = str(cls).strip().lower()
        if cls not in ("stock", "futures", "forex", "crypto"):
            raise ToolError(f"asset_classes: unknown {cls!r}")
        items.append(({"asset_class": cls, "reference": "ES" if cls == "futures" else None},
                      {"symbol": "ES", "sec_type": "FUT"} if cls == "futures" else None))
    return items


def hours_answer(label, hours, now):
    contract, tz, trading, liquid, closed, covered = hours
    session = session_hours.status(trading, now)
    regular = session_hours.status(liquid, now)
    return {**label, "contract": contract, "time_zone": tz,
            "open_now": session["open_now"], "session_close_utc": session["close_utc"],
            "session_close_et": session["close_et"], "next_open_utc": session["next_open_utc"],
            "next_open_et": session["next_open_et"], "next_close_utc": session["next_close_utc"],
            "regular_open_now": regular["open_now"], "regular_close_utc": regular["close_utc"],
            "next_regular_open_utc": regular["next_open_utc"],
            "next_regular_open_et": regular["next_open_et"],
            "next_regular_close_utc": regular["next_close_utc"],
            "hours_cover_until_utc": session_hours.iso(covered), "source": "exchange calendar"}


async def market_status(conn, contracts: list | None = None, asset_classes: list | None = None) -> list:
    """Whether each contract (or futures, ES standing for them) trades right
    now, from its exchange calendar. Stocks, forex and crypto answer that
    Ironbeam trades futures only."""
    def go():
        now = dt.datetime.now(UTC)
        out = []
        for label, spec in hours_items(contracts, asset_classes):
            if spec is None:
                out.append({**label, "error": FUTURES_ONLY})
                continue
            try:
                out.append(hours_answer(label, contract_hours(spec), now))
            except Exception as exc:
                out.append({**label, "error": str(exc)})
        return out
    return await run(go)


async def get_market_schedule(conn, days: float = 7, contracts: list | None = None,
                              asset_classes: list | None = None) -> list:
    """market_status plus every session over the coming `days` and the
    weekdays the exchange is closed."""
    def go():
        now = dt.datetime.now(UTC)
        until = now + dt.timedelta(days=max(1, min(float(days), 14)))
        out = []
        for label, spec in hours_items(contracts, asset_classes):
            if spec is None:
                out.append({**label, "error": FUTURES_ONLY})
                continue
            try:
                hours = contract_hours(spec)
                answer = hours_answer(label, hours, now)
                answer["sessions"] = session_hours.spans(hours[2], now, until)
                answer["regular_sessions"] = session_hours.spans(hours[3], now, until)
                answer["closed_days"] = [d for d in hours[4]
                                         if now.date().isoformat() <= d <= until.date().isoformat()]
                out.append(answer)
            except Exception as exc:
                out.append({**label, "error": str(exc)})
        return out
    return await run(go)


# ── tools: market data ───────────────────────────────────────────────

def quote_dict(q, c):
    d = {"contract": c, **q}
    return {k: v for k, v in d.items() if v is not None}


async def quote(conn, contracts: list[dict], timeout_sec: float = 4.0) -> list:
    """Current quote for up to 50 futures: bid/ask/last with sizes,
    open/high/low, prior settle, volume, open interest."""
    if not contracts:
        raise ToolError("contracts is empty")
    if len(contracts) > 50:
        raise ToolError("at most 50 contracts per call")

    def go():
        resolved = [resolve(spec) for spec in contracts]
        symbols = list(dict.fromkeys(s for s, _ in resolved))
        got = quotes_for(symbols)
        info = contracts_for(symbols)
        out = []
        for symbol, note in resolved:
            row = quote_dict(got[symbol], info[symbol]) if symbol in got else \
                {"contract": info[symbol], "errors": ["Ironbeam returned no quote (no data entitlement, or "
                                                      "not subscribed yet)"]}
            if note:
                row["note"] = note
            out.append(row)
        return out
    return await run(go, timeout=timeout_sec + 30)


async def depth(conn, contract: dict, rows: int = 10, seconds: float = 2.0, smart: bool = True) -> dict:
    """Order book for one future: price levels with size and order count."""
    def go():
        symbol, note = resolve(contract)
        book = WIRE.depth(symbol)
        if not book:
            raise ToolError(f"Ironbeam returned no depth for {symbol}")
        bids, asks = book
        out = {"contract": contracts_for([symbol])[symbol], "bids": bids[:max(1, int(rows))],
               "asks": asks[:max(1, int(rows))]}
        if note:
            out["note"] = note
        return out
    return await run(go)


async def bars(conn, contract: dict, duration: str = "1 D", bar_size: str = "5 mins",
               what_to_show: str = "", use_rth: bool = False, end: str = "",
               max_bars: int = 500) -> dict:
    """Historical trade bars, through Ironbeam's stream: a time-bar
    indicator subscribed with a history load. bar_size 1 min to 1 day; end
    must be now (Ironbeam loads history back from the present)."""
    size = BAR_TYPES.get(str(bar_size).strip().lower())
    if size is None:
        raise ToolError(f"bar_size at Ironbeam: one of {list(BAR_TYPES)} (nothing under 1 minute)")
    if what_to_show and what_to_show.upper() != "TRADES":
        raise ToolError(NO_API.format(what=f"{what_to_show} bars; only trade bars"))
    if end:
        raise ToolError("Ironbeam's bar history loads back from now: end must be empty")
    amount, _, unit = str(duration).strip().partition(" ")
    if unit.upper()[:1] not in DURATION_UNITS:
        raise ToolError(f"duration like \"30 D\": units S D W M Y, got {duration!r}")
    span = float(amount) * DURATION_UNITS[unit.upper()[:1]]
    count = max(1, min(int(math.ceil(span / (size[0] * BAR_SECONDS[size[1]]))), int(max_bars)))

    def go():
        symbol, note = resolve(contract)
        rows = bars_v3(symbol, size, count) if API == "v3" else bars_v2(symbol, size, count)
        ordered = [rows[k] for k in sorted(rows, key=lambda k: (str(k)))]
        out = {"contract": contracts_for([symbol])[symbol], "what_to_show": "TRADES", "count": len(ordered),
               "bars": ordered[-max(1, int(max_bars)):], "requested": count}
        if not ordered:
            out["error"] = "Ironbeam delivered no bars for this request"
        if note:
            out["note"] = note
        return out
    return await run(go, timeout=90)


BARS_V3 = threading.Lock()
#: A v3 bar's fields, by Ironbeam's key, under the surface's names.
FIELDS_V3 = {"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume", "tc": "count"}


def bars_v3(symbol, size, count):
    """{bar time: bar} from v3's indicators feed in its bars mode: the
    history arrives as snapshot frames (isSnapshot true), then live bars,
    which end the read. One at a time: Ironbeam allows 3 sockets per user
    and the broker's own stream holds one."""
    rows = {}
    with BARS_V3, open_v3_socket() as ws:
        ws.send(json.dumps({"operation": "subscribe", "feed": "indicators", "symbol": symbol, "barType": "TIME",
                            "eventAmt": size[0], "eventUnit": BAR_UNITS_V3[size[1]], "barsToLoad": count,
                            "wantsProvisional": False}))
        indicator = None
        quiet_until = time.time() + 8.0
        deadline = time.time() + 40.0
        while time.time() < min(quiet_until, deadline):
            try:
                msg = json.loads(ws.recv(timeout=1.0))
            except TimeoutError:
                continue
            if msg.get("operation") == "subscribed":
                indicator = msg.get("indicatorId")
                continue
            if msg.get("operation") == "error":
                raise ToolError(f"Ironbeam refused the bars: {msg.get('message')}")
            if indicator and msg.get("indicatorId") not in (None, indicator):
                continue
            # A bar's fields are merged across frames, never replaced: a large
            # history comes as two passes over the same bars, each with some of
            # the fields (2026-12-17, 15-minute MCL F27 at 1,500 bars: c,d,l,v
            # in one pass, c,h,o,tc in the other). Replaced whole, every bar
            # kept only the last pass's fields, and the others were stored
            # missing (bars.db: high and close null on whole reads).
            for b in msg.get("bars") or []:
                given = FIELDS_V3.items()
                row = rows.setdefault(b.get("t"), {"time": ms_iso(b.get("t")), **{name: None for _, name in given}})
                for key, name in given:
                    if b.get(key) is not None:
                        row[name] = b.get(key) if name == "count" else num(b.get(key))
            if msg.get("bars") is not None:
                if msg.get("isSnapshot") is False and rows:
                    break
                quiet_until = time.time() + 2.0
        if indicator:
            try:
                ws.send(json.dumps({"operation": "unsubscribe", "feed": "indicators", "indicatorId": indicator}))
            except Exception as exc:
                log.info("Ironbeam indicator unsubscribe: %s", exc)
    return rows


def bars_v2(symbol, size, count):
    """{bar time: bar} from v2's stream: a time-bar indicator subscribed
    with a history load, read until the stream goes quiet."""
    token = SESSION.token or SESSION.sign_in()
    stream_id = SESSION.get("/stream/create").get("streamId")
    rows, indicator = {}, None
    with ws_connect(f"wss://{SESSION.host}/v2/stream/{stream_id}?token={token}", open_timeout=15,
                    close_timeout=5, max_size=None) as ws:
        sub = SESSION.request("POST", f"/indicator/{stream_id}/timeBars/subscribe",
                              body={"symbol": symbol, "period": size[0], "barType": size[1],
                                    "loadSize": count})
        indicator = sub.get("indicatorId")
        names = sub.get("valueNames") or []
        quiet_until = time.time() + 6.0
        deadline = time.time() + 30.0
        while time.time() < min(quiet_until, deadline):
            try:
                msg = json.loads(ws.recv(timeout=1.0))
            except TimeoutError:
                continue
            got = False
            for b in msg.get("ti") or []:
                if indicator and b.get("i") not in (None, indicator):
                    continue
                rows[b.get("t")] = {"time": ms_iso(b.get("t")), "open": num(b.get("o")), "high": num(b.get("h")),
                                    "low": num(b.get("l")), "close": num(b.get("c")), "volume": num(b.get("v")),
                                    "count": b.get("tc")}
                got = True
            for ind in msg.get("i") or []:
                if indicator and ind.get("fi") not in (None, indicator) and ind.get("n") not in (None, indicator):
                    continue
                for values in ind.get("v") or []:
                    named = dict(zip(names, values[-len(names):])) if names else {}
                    t = values[0] if len(values) > len(names) else None
                    key = t if t is not None else len(rows)
                    rows[key] = {"time": ms_iso(t) if t and str(t).isdigit() else t,
                                 "open": num(named.get("open")), "high": num(named.get("high")),
                                 "low": num(named.get("low")), "close": num(named.get("close")),
                                 "volume": num(named.get("volume")), "count": named.get("tradeCount")}
                    got = True
            if got:
                quiet_until = time.time() + 2.0
        if indicator:
            try:
                SESSION.request("DELETE", f"/indicator/{stream_id}/unsubscribe/{indicator}")
            except ToolError as exc:
                log.info("Ironbeam indicator unsubscribe: %s", exc)
    return rows


async def option_chain(conn, underlying: dict, expiry: str = "", exchange: str = "") -> list:
    raise ToolError("the Ironbeam backend trades futures, not options on them")


async def option_quotes(conn, underlying: dict, expiry: str, right: str = "both",
                        strikes_each_side: int = 5, trading_class: str = "",
                        timeout_sec: float = 6.0) -> dict:
    raise ToolError("the Ironbeam backend trades futures, not options on them")


async def option_calc(conn, contract: dict, underlying_price: float, volatility: float | None = None,
                      option_price: float | None = None) -> dict:
    raise ToolError(NO_API.format(what="option model"))


async def scanner(conn, scan_code: str, instrument: str = "STK",
                  location: str = "STK.US.MAJOR", rows: int = 25,
                  above_price: float | None = None, below_price: float | None = None,
                  above_volume: int | None = None, market_cap_above: float | None = None,
                  market_cap_below: float | None = None, filters: dict | None = None) -> list:
    raise ToolError(NO_API.format(what="market scanner"))


async def news(conn, contract: dict, limit: int = 10, providers: list[str] | None = None) -> list:
    raise ToolError(NO_API.format(what="news; use web search"))


async def news_article(conn, provider: str, article_id: str) -> dict:
    raise ToolError(NO_API.format(what="news; use web search"))


# ── tools: orders ────────────────────────────────────────────────────

async def place_order(conn, contract: dict, action: str, quantity: float | None = None, order_type: str = "LMT",
                      limit_price: float | None = None, stop_price: float | None = None,
                      trail_amount: float | None = None, trail_percent: float | None = None,
                      trail_stop_price: float | None = None, limit_offset: float | None = None,
                      tif: str = "DAY", good_till: str = "", outside_rth: bool = False,
                      oca_group: str = "", order_ref: str = "", cash_quantity: float | None = None) -> dict:
    refuse_unsupported(trail_amount, trail_percent, trail_stop_price, limit_offset, good_till, oca_group,
                       cash_quantity)

    def go():
        symbol, note = resolve(contract)
        order_id = place(order_body(symbol, action, quantity, order_type, limit_price, stop_price, tif))
        BOOK.add(order_id, conn, order_ref)
        rows = orders_by_id([order_id])
        out = dicts(rows, conn.client_id)[0] if rows else \
            {"order_id": short_id(order_id), "perm_id": short_id(order_id), "status": "Submitted",
             "contract": contracts_for([symbol])[symbol], "note": "placed; Ironbeam has not listed it yet"}
        if note:
            out["note"] = note
        return out
    return await run(go)


async def preview_order(conn, contract: dict, action: str, quantity: float | None = None, order_type: str = "LMT",
                        limit_price: float | None = None, stop_price: float | None = None,
                        trail_amount: float | None = None, trail_percent: float | None = None,
                        trail_stop_price: float | None = None, limit_offset: float | None = None,
                        tif: str = "DAY", good_till: str = "", outside_rth: bool = False,
                        cash_quantity: float | None = None) -> dict:
    """Ironbeam has no order preview: this checks the order's form and
    answers the contract's margin from Ironbeam (initial and maintenance,
    long and short, for this account) and the cash available."""
    refuse_unsupported(trail_amount, trail_percent, trail_stop_price, limit_offset, good_till, "", cash_quantity)

    def go():
        symbol, note = resolve(contract)
        body = order_body(symbol, action, quantity, order_type, limit_price, stop_price, tif)
        m = WIRE.margin(symbol)
        long_side = body["side"] == "BUY"
        per = num(m.get("initialMarginLong") if long_side else (m.get("initialMarginShort") or m.get("initialMaginShort")))
        maint = num(m.get("maintMarginLong") if long_side else m.get("maintMarginShort"))
        qty = float(body["quantity"])
        bal = WIRE.balance() or {}
        out = {"contract": contracts_for([symbol])[symbol], "status": "checked (Ironbeam has no preview)",
               "order": {k: body[k] for k in ("side", "quantity", "orderType", "duration") if k in body},
               "init_margin": {"per_contract": per, "for_order": None if per is None else round(per * qty, 2)},
               "maint_margin": {"per_contract": maint, "for_order": None if maint is None else round(maint * qty, 2)},
               "margin_schedule": m.get("marginScheduleDetails") or None,
               "net_liquidity_available": num(bal.get("netLiquidityAvailable")),
               "commission": commission_for(contracts_for([symbol])[symbol], qty), "note": note}
        return {k: v for k, v in out.items() if v is not None}
    return await run(go)


async def place_bracket_order(conn, contract: dict, action: str, quantity: float, take_profit: float,
                              stop_loss: float, entry_type: str = "LMT", limit_price: float | None = None,
                              stop_limit_price: float | None = None, tif: str = "DAY",
                              outside_rth: bool = False, order_ref: str = "") -> dict:
    """Entry with its stop-loss and take-profit attached by Ironbeam (the
    exits come back as the entry's child orders). If Ironbeam did not create
    both exits, the entry is cancelled and the bracket refused: an entry is
    never left working without its stop."""
    entry_type = str(entry_type).upper()
    if entry_type not in ("LMT", "MKT"):
        raise ToolError("entry_type must be LMT or MKT")
    if stop_limit_price is not None:
        raise ToolError("Ironbeam's bracket stop is a stop order; stop_limit_price is not offered")
    action = str(action).upper()
    if action == "BUY" and not stop_loss < take_profit:
        raise ToolError("a long bracket needs stop_loss below take_profit")
    if action == "SELL" and not stop_loss > take_profit:
        raise ToolError("a short bracket needs stop_loss above take_profit")

    def go():
        symbol, note = resolve(contract)
        body = order_body(symbol, action, quantity, entry_type, limit_price, None, tif)
        body["stopLoss"] = float(stop_loss)
        body["takeProfit"] = float(take_profit)
        entry_id = place(body)
        BOOK.add(entry_id, conn, order_ref)
        entry = None
        for _ in range(10):
            rows = orders_by_id([entry_id], attempts=1)
            entry = rows[0] if rows else None
            if entry and len(entry.get("childOrders") or []) >= 2:
                break
            time.sleep(0.5)
        children = [str(c) for c in ((entry or {}).get("childOrders") or [])]
        if len(children) < 2:
            if entry and not done(entry):
                try:
                    SESSION.request("DELETE", f"/order/{SESSION.account()}/cancel/{entry_id}")
                except ToolError as exc:
                    raise ToolError(f"Ironbeam created no stop and target for the bracket, and cancelling its "
                                    f"entry {entry_id} failed ({exc}): cancel it now")
            raise ToolError(f"Ironbeam created {len(children)} of the bracket's two exits; the entry {entry_id} "
                            f"was {'cancelled' if entry and not done(entry) else 'already done: protect it'}"
                            f"{'' if not entry or not done(entry) else ' with a stop now'}")
        for c in children:
            BOOK.add(c, conn, order_ref)
        named = dicts(orders_by_id([entry_id] + children), conn.client_id)
        shown = str(short_id(entry_id))
        out = {"entry": next((d for d in named if str(d["order_id"]) == shown), None)}
        for d in named:
            if str(d["order_id"]) != shown:
                out["take_profit" if d.get("order_type") == "LMT" else "stop_loss"] = d
        if note:
            out["note"] = note
        return {k: v for k, v in out.items() if v is not None}
    return await run(go)


def wait_for(order_id, test, seconds=8.0):
    deadline = time.time() + seconds
    row = None
    while time.time() < deadline:
        rows = orders_by_id([order_id], attempts=1)
        row = rows[0] if rows else None
        if row and test(row):
            return row
        time.sleep(0.5)
    return row


async def modify_order(conn, order_id: int | None = None, perm_id: int | None = None,
                       quantity: float | None = None, limit_price: float | None = None,
                       stop_price: float | None = None, trail_amount: float | None = None,
                       trail_percent: float | None = None, tif: str = "") -> dict:
    """Change an open order placed through this broker: quantity,
    limit_price, stop_price. A bracket's exit is changed by its own
    order_id (a bracket's quantity cannot change: cancel and place again)."""
    target = order_id if order_id is not None else perm_id
    if target is None:
        raise ToolError("give order_id or perm_id")
    target = full_id(target)
    if trail_amount is not None or trail_percent is not None:
        raise ToolError(NO_API.format(what="trailing stop"))
    if tif:
        raise ToolError("Ironbeam cannot change an order's time in force; cancel it and place it again")
    if quantity is None and limit_price is None and stop_price is None:
        raise ToolError("nothing to change: give quantity, limit_price or stop_price")

    def go():
        mine_or_refuse(target)
        before = v2_orders()
        current = [r for r in before if str(r.get("orderId")) == str(target)]
        if not current or done(current[0]):
            raise ToolError(f"order {target} is not working")
        o = current[0]
        family = family_v2(target, before)
        seen = {str(r.get("orderId")) for r in before}
        body = {"orderId": str(target), "quantity": int(quantity if quantity is not None else num(o.get("quantity")))}
        if limit_price is not None:
            body["limitPrice"] = float(limit_price)
        if stop_price is not None:
            body["stopPrice"] = float(stop_price)
        SESSION.request("PUT", f"/order/{SESSION.account()}/update/{target}", body=body)

        def applied(r):
            return ((limit_price is None or num(r.get("limitPrice")) == float(limit_price))
                    and (stop_price is None or num(r.get("stopPrice")) == float(stop_price))
                    and (quantity is None or num(r.get("quantity")) == float(quantity)))
        row = wait_for(target, lambda r: applied(r) or done(r))
        moved = {}
        if len(family) > 1 or row is None or done(row):
            # The order may have been replaced, and on a bracket the rest of
            # it re-created: find them under their new ids.
            changed = {**o, "quantity": float(body["quantity"]),
                       **({"limitPrice": float(limit_price)} if limit_price is not None else {}),
                       **({"stopPrice": float(stop_price)} if stop_price is not None else {})}
            expect = [changed if str(m.get("orderId")) == str(target) else m for m in (family or [o])]
            moved = adopt_replacements_v2(expect, seen)
            if str(target) in moved:
                row = wait_for(moved[str(target)], lambda r: applied(r) or done(r))
        if row is None:
            raise ToolError(f"Ironbeam no longer lists order {target}")
        out = dicts([row], conn.client_id)[0]
        if moved:
            out["replaced"] = {str(short_id(k)): short_id(v) for k, v in moved.items()}
            out["note"] = ("Ironbeam re-created the bracket under new order ids (replaced: old id -> new id); "
                           "use the new ids from here on")
        if not applied(row):
            raise ToolError(f"the change did not apply within 8 s; the order reads {out}")
        return out
    return await run(go)


def family_v2(order_id, rows):
    """A v2 bracket's orders (the entry first, then its exits), given any
    one of them; just the order when it is not part of one."""
    by_id = {str(r.get("orderId")): r for r in rows}
    o = by_id.get(str(order_id))
    if o is None:
        return []
    parent = str(o.get("parentOrderId") or "") or str(o.get("orderId"))
    p = by_id.get(parent)
    if p is None:
        return [o]
    ids = [parent] + [str(c) for c in p.get("childOrders") or []]
    return [by_id[i] for i in ids if i in by_id]


def signature(r):
    """What an order is, apart from its id: Ironbeam's re-created order
    carries the same contract, side, size, type and prices."""
    return (r.get("exchSym"), str(r.get("side") or "").upper(), num(r.get("quantity")),
            str(r.get("orderType") or "").upper(), num(r.get("limitPrice")) or 0.0, num(r.get("stopPrice")) or 0.0)


def adopt_replacements_v2(members, seen, seconds=10.0):
    """After a change to one order of a v2 bracket, Ironbeam may cancel the
    others and re-create them under new ids, with nothing linking the two
    (demo, 2026-11-20). For each member that is no longer working, find
    the order that took its place: working, not listed before the change,
    held by nobody, the same contract, side, size, type and prices. Record
    it under the member's owner. {old id: new id}.

    A member still working under its own id needs nothing; when every
    member is that, or found, for 3 s, the search ends early."""
    want = {str(m.get("orderId")): signature(m) for m in members}
    keep = {str(m.get("orderId")): owner(m.get("orderId")) for m in members}
    moved, taken = {}, set()
    start = time.time()
    while time.time() < start + seconds:
        rows = v2_orders()
        by_id = {str(r.get("orderId")): r for r in rows}
        settled = True
        for old, sig in want.items():
            if old in moved:
                continue
            cur = by_id.get(old)
            if cur is not None and not done(cur):
                continue
            new = next((str(r.get("orderId")) for r in rows
                        if not done(r) and str(r.get("orderId")) not in seen and str(r.get("orderId")) not in taken
                        and owner(r.get("orderId")) is None and signature(r) == sig), None)
            if new is None:
                settled = False
                continue
            if keep.get(old):
                BOOK.adopt(new, keep[old], old)
            moved[old] = new
            taken.add(new)
        if settled and time.time() - start >= 3.0:
            break
        time.sleep(0.5)
    for old in want:
        if old not in moved and old in keep:
            log.info("Ironbeam order %s: no replacement found after the change", old)
    return moved


async def cancel_order(conn, order_id: int | None = None, perm_id: int | None = None) -> dict:
    """Cancel an open order placed through this broker. Orders placed
    elsewhere are refused, never cancelled. Cancelling a bracket's exit can
    make Ironbeam re-create the entry and the other exit under new ids; the
    result's "replaced" names them."""
    target = order_id if order_id is not None else perm_id
    if target is None:
        raise ToolError("give order_id or perm_id")
    target = full_id(target)

    def go():
        mine_or_refuse(target)
        before = v2_orders()
        family = family_v2(target, before)
        seen = {str(r.get("orderId")) for r in before}
        SESSION.request("DELETE", f"/order/{SESSION.account()}/cancel/{target}")
        row = wait_for(target, done)
        if row is None:
            raise ToolError(f"cancel sent; Ironbeam no longer lists order {target}")
        out = dicts([row], conn.client_id)[0]
        entry = family[0] if family else None
        # Cancelling the entry ends the bracket; cancelling an exit leaves
        # the rest working, possibly under new ids.
        rest = [m for m in family if str(m.get("orderId")) != str(target) and not done(m)]
        if entry is not None and str(entry.get("orderId")) != str(target) and rest:
            moved = adopt_replacements_v2(rest, seen)
            if moved:
                out["replaced"] = {str(short_id(k)): short_id(v) for k, v in moved.items()}
                out["note"] = ("Ironbeam re-created the rest of the bracket under new order ids (replaced: "
                               "old id -> new id); use the new ids from here on")
        return out
    return await run(go)


def cancel_all_v2(orders):
    """Cancel these orders, entries before exits, and any order Ironbeam
    re-creates in place of one of them: the cancel of a bracket's exit can
    leave a re-created entry and stop working under new ids. Returns every
    order cancelled."""
    seen = {str(r.get("orderId")) for r in v2_orders()}
    sigs = {}
    cancelled = []
    pending = sorted(orders, key=lambda o: 0 if o.get("childOrders") else 1)
    for attempt in range(4):
        if not pending:
            break
        bracket = False
        for o in pending:
            oid = str(o.get("orderId"))
            sigs[oid] = (signature(o), owner(oid))
            bracket = bracket or bool(o.get("childOrders") or o.get("parentOrderId"))
            try:
                SESSION.request("DELETE", f"/order/{SESSION.account()}/cancel/{oid}")
            except ToolError as exc:
                log.info("Ironbeam cancel %s: %s", oid, exc)
        for o in pending:
            cancelled.append(wait_for(o["orderId"], done) or o)
        pending = []
        if not bracket:
            break
        deadline = time.time() + 4.0
        while time.time() < deadline and not pending:
            rows = v2_orders()
            for r in rows:
                rid = str(r.get("orderId"))
                if done(r) or rid in seen or owner(rid) is not None:
                    continue
                match = next((old for old, (sig, stored) in sigs.items() if sig == signature(r)), None)
                if match is not None:
                    if sigs[match][1]:
                        BOOK.adopt(rid, sigs[match][1], match)
                    pending.append(r)
                    seen.add(rid)
            if not pending:
                time.sleep(0.5)
    return cancelled


async def cancel_my_orders(conn) -> list:
    """Cancel every open order this role placed, and any Ironbeam
    re-creates in their place."""
    def go():
        mine = [o for o in all_orders() if not done(o)
                and (owner(o.get("orderId"), o) or {}).get("client_id") == conn.client_id]
        return dicts(cancel_all_v2(mine), conn.client_id)
    return await run(go)


async def open_orders(conn, all_clients: bool = True) -> list:
    """Open orders (each marked mine true/false); all_clients = false lists
    only this role's."""
    def go():
        rows = [o for o in all_orders() if not done(o)]
        if not all_clients:
            rows = [o for o in rows if (owner(o.get("orderId"), o) or {}).get("client_id") == conn.client_id]
        return dicts(rows, conn.client_id)
    return await run(go)


async def completed_orders(conn, api_only: bool = False, limit: int = 100) -> list:
    """Today's filled, cancelled and rejected orders (api_only: only those
    placed through this broker)."""
    def go():
        rows = [o for o in all_orders() if done(o)]
        if api_only:
            rows = [o for o in rows if owner(o.get("orderId"), o)]
        rows.sort(key=lambda o: str(o.get("fillDate") or o.get("updateTime") or ""))
        return dicts(rows[-max(1, int(limit)):], conn.client_id)
    return await run(go)


async def get_order(conn, order_id: int | str | None = None, perm_id: int | str | None = None) -> dict:
    """One order by its id (a v3 bracket's exit as <orderId>.SL / .TP),
    whatever its status, among the orders Ironbeam lists: the current
    session's."""
    target = perm_id if perm_id is not None else order_id
    if target is None:
        raise ToolError("give order_id or perm_id")
    target = full_id(target)

    def go():
        rows = orders_by_id([target], attempts=1)
        if not rows:
            raise ToolError(f"Ironbeam lists no order {short_id(target)}: it lists the current session's orders")
        return dicts(rows, conn.client_id)[0]
    return await run(go)


def parse_since(since):
    s = str(since or "").strip()
    if len(s) > 8 and s[8] == "-":
        s = s[:8] + " " + s[9:]
    for fmt in ("%Y%m%d %H:%M:%S", "%Y%m%d"):
        try:
            return dt.datetime.strptime(s.split(" US/")[0].strip(), fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    raise ToolError(f"since must be YYYYMMDD HH:MM:SS, got {since!r}")


async def executions(conn, symbol: str = "", sec_type: str = "", since: str = "", mine_only: bool = False) -> list:
    """Fills with realized P&L by average cost: today's by default, or since
    "YYYYMMDD HH:MM:SS" (35 days kept). Commission is broker.toml's
    commission_per_contract when given; Ironbeam reports none."""
    def go():
        FILLS.sync()
        start = parse_since(since) if since else dt.datetime.now(UTC).replace(hour=0, minute=0, second=0,
                                                                              microsecond=0)
        rows = []
        for r in FILLS.state["fills"]:
            c = r.get("contract") or {}
            if (r.get("time") or "") < start.isoformat():
                continue
            if symbol and symbol.upper() not in (str(c.get("symbol") or "").upper(),
                                                 str(c.get("exch_sym") or "").upper(),
                                                 str(c.get("local_symbol") or "").upper()):
                continue
            if sec_type and sec_type.upper() != str(c.get("sec_type") or "").upper():
                continue
            mine = r.get("client_id") == conn.client_id
            if mine_only and not mine:
                continue
            rows.append({**r, "mine": mine})
        rows.sort(key=lambda r: r.get("time") or "")
        return rows
    return await run(go)


async def close_position(conn, contract: dict, quantity: float | None = None, order_type: str = "MKT",
                         limit_price: float | None = None, tif: str = "DAY",
                         outside_rth: bool = False) -> dict:
    """Close (or reduce) a position: sells a long, buys back a short. This
    role's own open orders on it are cancelled first; others' are listed,
    never cancelled."""
    def go():
        symbol, _ = resolve(contract)
        position, qty = close_size(symbol, quantity)
        # Built, and so checked, before anything is cancelled: a refusal
        # after the cancels would leave the position without its stop.
        body = order_body(symbol, "SELL" if position > 0 else "BUY", qty, order_type, limit_price, None, tif)
        working = [o for o in all_orders() if not done(o) and o.get("exchSym") == symbol]
        mine = [o for o in working if (owner(o.get("orderId"), o) or {}).get("client_id") == conn.client_id]
        others = [o for o in working if o not in mine]
        cancelled = cancel_all_v2(mine)
        order_id = place(body)
        BOOK.add(order_id, conn, "")
        rows = orders_by_id([order_id])
        out = {"position_before": position,
               "close_order": dicts(rows, conn.client_id)[0] if rows else {"order_id": short_id(order_id),
                                                                         "status": "Submitted"},
               "cancelled_own_orders": [short_id(o["orderId"]) for o in cancelled]}
        if others:
            out["other_clients_open_orders"] = dicts(others, conn.client_id)
        return out
    return await run(go)


async def exercise_option(conn, contract: dict, quantity: int, lapse: bool = False,
                          override: bool = False) -> dict:
    raise ToolError("the Ironbeam backend trades futures, not options on them")


# ── tools: orders, API v3 ────────────────────────────────────────────
#
# A v3 order is one id with legs: an entry (MAIN) and, for a bracket, a
# STOP_LOSS and a TAKE_PROFIT, shown on the surface as <orderId>.SL and
# <orderId>.TP. Each order carries clOrdId "ai<client id>:<order_ref>", so
# its owner is known even without orders.json.

def main_leg(symbol, action, quantity, order_type, limit_price=None, stop_price=None, tif="DAY"):
    body = order_body(symbol, action, quantity, order_type, limit_price, stop_price, tif)
    if not float(body["quantity"]).is_integer():
        raise ToolError("Ironbeam takes whole contracts")
    leg = {"role": "MAIN", "accountId": SESSION.account(), "exchSym": symbol, "side": body["side"],
           "quantity": int(body["quantity"]), "kind": body["orderType"],
           "duration": "GTC" if body["duration"] == "GOOD_TILL_CANCEL" else "DAY"}
    for k in ("limitPrice", "stopPrice"):
        if k in body:
            leg[k] = body[k]
    return leg


def place_v3(order):
    reply = SESSION.request("POST", "/order/place", body=order)
    oid = reply.get("orderId") or ((reply.get("orders") or [{}])[0]).get("orderId")
    if not oid:
        raise ToolError(f"Ironbeam returned no order id ({reply.get('message') or reply}); check open_orders "
                        f"before placing again")
    return str(oid)


def rows_v3(order_id, attempts=10):
    """The rows of one order; an order placed a moment ago is listed once
    its first status report arrives."""
    for attempt in range(attempts):
        rows = WIRE.order(order_id)
        if rows:
            return rows
        time.sleep(0.5)
    return []


def working_v3(order_id):
    rows = WIRE.order(order_id)
    return rows, any(not done(r) for r in rows)


def bracket_reference(symbol, action, entry_type, limit_price):
    """The price a v3 bracket's exits are measured from until the entry
    fills: the limit price, or for a market entry the side it would fill
    on (ask to buy, bid to sell; the last trade when the book is empty)."""
    if entry_type == "LMT":
        return float(limit_price)
    q = WIRE.quotes([symbol]).get(symbol) or {}
    ref = q.get("ask") if action == "BUY" else q.get("bid")
    ref = ref or q.get("last")
    if not ref:
        raise ToolError(f"no quote for {symbol} to measure the bracket's exits from; place it with a limit entry")
    return float(ref)


def exit_offsets(action, ref, stop_loss, take_profit):
    buy = action == "BUY"
    sl = (ref - stop_loss) if buy else (stop_loss - ref)
    tp = (take_profit - ref) if buy else (ref - take_profit)
    if sl <= 0 or tp <= 0:
        raise ToolError(f"Ironbeam measures a bracket's exits from the entry ({ref}): the stop must be on the "
                        f"losing side of it and the target on the winning side")
    return round(sl, 10), round(tp, 10)


def place_exit_v3(conn, symbol, action, quantity, order_type, limit_price, stop_price, order_ref):
    """An oca_group order: a stop or a limit that closes the whole position,
    placed as Ironbeam's exit on the position. Any others on it are cancelled
    by Ironbeam when one fills, and each is resized as the position changes
    (tests/ironbeam_position_exits.py). It lasts the session, whatever tif
    was asked."""
    ot = str(order_type).upper().replace("_", " ")
    price = {"STP": stop_price, "LMT": limit_price}.get(ot)
    if ot not in POSITION_EXITS or price is None:
        raise ToolError("oca_group at Ironbeam: a STP with stop_price or a LMT with limit_price, closing the whole "
                        "position")
    wanted = float(quantity or 0) * (-1 if str(action).upper() == "BUY" else 1)
    deadline = time.time() + POSITION_WAIT_SEC

    def covered(position):
        # More is held than was asked when an entry filled again meanwhile.
        return wanted and position * wanted > 0 and abs(position) >= abs(wanted)
    position = held(symbol)
    while not covered(position) and time.time() < deadline:
        time.sleep(0.3)
        position = held(symbol)
    if not covered(position):
        raise ToolError(f"oca_group at Ironbeam closes the whole position: {action} {quantity} was asked and the "
                        f"position in {symbol} is {position:g}")
    role = POSITION_EXITS[ot]
    oid = place_v3({"orderType": role, "clOrdId": client_tag(conn, order_ref),
                    "legs": [{"role": role, "accountId": SESSION.account(), "exchSym": symbol, "isTrail": False,
                              ("stopPrice" if ot == "STP" else "limitPrice"): float(price)}]})
    BOOK.add(oid, conn, order_ref)
    return oid


async def place_order_v3(conn, contract: dict, action: str, quantity: float | None = None, order_type: str = "LMT",
                         limit_price: float | None = None, stop_price: float | None = None,
                         trail_amount: float | None = None, trail_percent: float | None = None,
                         trail_stop_price: float | None = None, limit_offset: float | None = None,
                         tif: str = "DAY", good_till: str = "", outside_rth: bool = False,
                         oca_group: str = "", order_ref: str = "", cash_quantity: float | None = None) -> dict:
    refuse_unsupported(trail_amount, trail_percent, trail_stop_price, limit_offset, good_till, "", cash_quantity)

    def go():
        symbol, note = resolve(contract)
        if oca_group:
            oid = place_exit_v3(conn, symbol, action, quantity, order_type, limit_price, stop_price, order_ref)
        else:
            oid = place_v3({"orderType": "FAST_ORDER", "clOrdId": client_tag(conn, order_ref),
                            "legs": [main_leg(symbol, action, quantity, order_type, limit_price, stop_price, tif)]})
            BOOK.add(oid, conn, order_ref)
        rows = rows_v3(oid)
        out = dicts(rows[:1], conn.client_id)[0] if rows else \
            {"order_id": short_id(oid), "perm_id": short_id(oid), "status": "Submitted",
             "contract": contracts_for([symbol])[symbol], "note": "placed; Ironbeam has not listed it yet"}
        if note:
            out["note"] = note
        return out
    return await run(go)


async def place_bracket_order_v3(conn, contract: dict, action: str, quantity: float, take_profit: float,
                                 stop_loss: float, entry_type: str = "LMT", limit_price: float | None = None,
                                 stop_limit_price: float | None = None, tif: str = "DAY",
                                 outside_rth: bool = False, order_ref: str = "") -> dict:
    """An entry with its stop-loss and take-profit as one Ironbeam order.
    Ironbeam sends the exits when the entry fills, measured from the fill;
    they are sent as distances from the entry price and set again from the
    actual fill, so they rest at stop_loss and take_profit."""
    entry_type = str(entry_type).upper()
    if entry_type not in ("LMT", "MKT"):
        raise ToolError("entry_type must be LMT or MKT")
    if stop_limit_price is not None:
        raise ToolError("Ironbeam's bracket stop is a stop order; stop_limit_price is not offered")
    action = str(action).upper()
    if action == "BUY" and not stop_loss < take_profit:
        raise ToolError("a long bracket needs stop_loss below take_profit")
    if action == "SELL" and not stop_loss > take_profit:
        raise ToolError("a short bracket needs stop_loss above take_profit")
    if entry_type == "LMT" and limit_price is None:
        raise ToolError("a limit entry needs limit_price")

    def go():
        symbol, note = resolve(contract)
        main = main_leg(symbol, action, quantity, entry_type, limit_price, None, tif)
        ref = bracket_reference(symbol, action, entry_type, limit_price)
        sl, tp = exit_offsets(action, ref, float(stop_loss), float(take_profit))
        oid = place_v3({"orderType": "ORDER", "clOrdId": client_tag(conn, order_ref),
                        "legs": [main, {"role": "STOP_LOSS", "enabled": True, "priceOffset": sl},
                                 {"role": "TAKE_PROFIT", "enabled": True, "priceOffset": tp}]})
        BOOK.add(oid, conn, order_ref, bracket={"side": action, "ref": ref, "stop": float(stop_loss),
                                                "target": float(take_profit), "anchored": False, "disabled": []})
        rows = rows_v3(oid)
        named = {r["orderId"]: r for r in rows}
        out = {}
        for key, sid in (("entry", oid), ("stop_loss", f"{oid}.SL"), ("take_profit", f"{oid}.TP")):
            if sid in named:
                out[key] = dicts([named[sid]], conn.client_id)[0]
        if not out:
            out["entry"] = {"order_id": short_id(oid), "perm_id": short_id(oid), "status": "Submitted",
                            "note": "placed; Ironbeam has not listed it yet"}
        if note:
            out["note"] = note
        return out
    return await run(go)


async def modify_order_v3(conn, order_id: int | None = None, perm_id: int | None = None,
                          quantity: float | None = None, limit_price: float | None = None,
                          stop_price: float | None = None, trail_amount: float | None = None,
                          trail_percent: float | None = None, tif: str = "") -> dict:
    """Change an open order placed through this broker. A bracket's stop is
    moved by its own id (<order>.SL, stop_price) and its target by its own
    (<order>.TP, limit_price); the order keeps its id. A bracket's size is
    changed on its entry."""
    target = order_id if order_id is not None else perm_id
    if target is None:
        raise ToolError("give order_id or perm_id")
    oid, role = split_id(full_id(target))
    if trail_amount is not None or trail_percent is not None:
        raise ToolError(NO_API.format(what="trailing stop on this order"))
    if tif:
        raise ToolError("Ironbeam cannot change an order's time in force; cancel it and place it again")
    if quantity is None and limit_price is None and stop_price is None:
        raise ToolError("nothing to change: give quantity, limit_price or stop_price")

    def go():
        rows, working = working_v3(oid)
        by_id = {r["orderId"]: r for r in rows}
        sid = f"{oid}.{ROLE_SUFFIX[role]}" if role else oid
        row = by_id.get(sid)
        mine_or_refuse(oid, row)
        if row is None or done(row):
            raise ToolError(f"order {short_id(sid)} is not working")
        stored = owner(oid) or {}
        bracket = stored.get("bracket") if BOOK.get(oid) else None
        entry = by_id.get(oid)
        standing = row.get("orderType3") if row.get("orderType3") in POSITION_EXITS.values() else None

        def applied(r):
            return ((limit_price is None or num(r.get("limitPrice")) == float(limit_price))
                    and (stop_price is None or num(r.get("stopPrice")) == float(stop_price))
                    and (quantity is None or num(r.get("quantity")) == float(quantity)))
        if standing:
            # Its size follows the position by itself; only its price is sent.
            field, price = ("stopPrice", stop_price) if standing == "POSITION_STOP_LOSS" else ("limitPrice", limit_price)
            legs = [] if price is None or num(row.get(field)) == float(price) else [{"role": standing,
                                                                                    field: float(price)}]
        elif role is None:
            leg = {"role": "MAIN"}
            if quantity is not None:
                leg["quantity"] = int(quantity)
            if limit_price is not None:
                leg["limitPrice"] = float(limit_price)
            if stop_price is not None:
                leg["stopPrice"] = float(stop_price)
            legs = [leg]
            if bracket and limit_price is not None and not (num(entry.get("fillQuantity")) or 0):
                # The exits are measured from the entry: send them again from
                # the new entry price, so they stay at the prices asked.
                sl, tp = exit_offsets(bracket["side"], float(limit_price), bracket["stop"], bracket["target"])
                for r, off in (("STOP_LOSS", sl), ("TAKE_PROFIT", tp)):
                    if r not in (bracket.get("disabled") or []):
                        legs.append({"role": r, "priceOffset": off})
                BOOK.update(oid, bracket={**bracket, "ref": float(limit_price)})
        else:
            if quantity is not None:
                raise ToolError("a bracket exit's size follows its entry: change the entry's quantity")
            price = stop_price if role == "STOP_LOSS" else limit_price
            if price is None:
                raise ToolError("move the stop with stop_price" if role == "STOP_LOSS"
                                else "move the target with limit_price")
            price = float(price)
            side = str(entry.get("side")).upper() if entry else (bracket or {}).get("side")
            filled = entry is not None and (num(entry.get("fillQuantity")) or 0) > 0 and entry.get("fillPrice")
            ref = num(entry.get("fillPrice")) if filled else num((bracket or {}).get("ref") or
                                                                 (entry or {}).get("limitPrice"))
            if ref is None:
                raise ToolError("no entry price to measure the exit from")
            buy = side == "BUY"
            offset = (ref - price) if (buy == (role == "STOP_LOSS")) else (price - ref)
            if offset <= 0:
                raise ToolError(f"Ironbeam measures this exit from the entry ({ref}); {price} is on the wrong side "
                                f"of it")
            legs = [{"role": role, "priceOffset": round(offset, 10)}]
            if bracket:
                key = "stop" if role == "STOP_LOSS" else "target"
                BOOK.update(oid, bracket={**bracket, key: price, **({"ref": ref} if not filled else {})})

            def applied(r):
                got = num(r.get("stopPrice") if role == "STOP_LOSS" else r.get("limitPrice"))
                return got is not None and abs(got - price) < 1e-9
        if legs:
            SESSION.request("PUT", "/order/modify", body={"orderId": oid, "legs": legs})
        if role is not None and str(row.get("status")).upper() == "WAITING":
            # Not sent yet: Ironbeam holds the exit until the entry fills.
            out = dicts([r for r in rows_v3(oid) if r["orderId"] == sid] or [row], conn.client_id)[0]
            out["note"] = "Ironbeam holds this exit until the entry fills; it is set from the fill price then"
            return out
        deadline = time.time() + 8.0
        got = row
        while time.time() < deadline:
            got = next((r for r in WIRE.order(oid) if r["orderId"] == sid), got)
            if applied(got) or done(got):
                break
            time.sleep(0.5)
        out = dicts([got], conn.client_id)[0]
        if not applied(got):
            raise ToolError(f"the change did not apply within 8 s; the order reads {out}")
        return out
    return await run(go)


async def cancel_order_v3(conn, order_id: int | None = None, perm_id: int | None = None) -> dict:
    """Cancel an order placed through this broker. A bracket's entry id
    cancels the whole bracket; its <order>.SL or <order>.TP switches off
    that exit alone. Once the entry has filled, cancel its exits by their
    own ids."""
    target = order_id if order_id is not None else perm_id
    if target is None:
        raise ToolError("give order_id or perm_id")
    oid, role = split_id(full_id(target))

    def go():
        rows = WIRE.order(oid)
        by_id = {r["orderId"]: r for r in rows}
        sid = f"{oid}.{ROLE_SUFFIX[role]}" if role else oid
        row = by_id.get(sid)
        mine_or_refuse(oid, row)
        if row is None:
            raise ToolError(f"Ironbeam does not list order {short_id(sid)}")
        if done(row):
            if role is None and any(not done(r) for r in rows):
                raise ToolError(f"the entry {short_id(oid)} has filled; cancel its stop or target by their own ids")
            raise ToolError(f"order {short_id(sid)} is not working")
        body = {"orderId": oid} if role is None else {"orderId": oid, "legs": [{"role": role}]}
        SESSION.request("POST", "/order/cancel", body=body)
        if role is not None and BOOK.get(oid) and BOOK.get(oid).get("bracket"):
            bracket = BOOK.get(oid)["bracket"]
            BOOK.update(oid, bracket={**bracket, "disabled": sorted(set(bracket.get("disabled") or []) | {role})})
        deadline = time.time() + 8.0
        got = row
        while time.time() < deadline:
            got = next((r for r in WIRE.order(oid) if r["orderId"] == sid), got)
            if done(got):
                break
            time.sleep(0.5)
        if not done(got):
            raise ToolError(f"cancel sent; order {short_id(sid)} still reads working after 8 s")
        return dicts([got], conn.client_id)[0]
    return await run(go)


def cancel_all_v3(order_ids):
    """Cancel these whole orders (entry and exits), 20 to a request, and
    their rows once each has stopped working."""
    ids = list(dict.fromkeys(order_ids))
    for i in range(0, len(ids), 20):
        SESSION.request("POST", "/order/cancel", body=[{"orderId": oid} for oid in ids[i:i + 20]])
    out = []
    for oid in ids:
        deadline = time.time() + 8.0
        rows = WIRE.order(oid)
        while time.time() < deadline and any(not done(r) for r in rows):
            time.sleep(0.5)
            rows = WIRE.order(oid)
        out.extend(rows)
    return out


def mine_v3(conn, symbol=None):
    """(ids of this role's working orders, other programs' working rows),
    on one contract or all."""
    mine, others = [], []
    for r in all_orders():
        if done(r) or (symbol and r.get("exchSym") != symbol):
            continue
        oid, _ = split_id(r["orderId"])
        if (owner(oid, r) or {}).get("client_id") == conn.client_id:
            mine.append(oid)
        else:
            others.append(r)
    return list(dict.fromkeys(mine)), others


async def cancel_my_orders_v3(conn) -> list:
    """Cancel every open order this role placed (each whole)."""
    def go():
        mine, _ = mine_v3(conn)
        return dicts(cancel_all_v3(mine), conn.client_id) if mine else []
    return await run(go)


async def close_position_v3(conn, contract: dict, quantity: float | None = None, order_type: str = "MKT",
                            limit_price: float | None = None, tif: str = "DAY",
                            outside_rth: bool = False) -> dict:
    """Close (or reduce) a position: sells a long, buys back a short. This
    role's own open orders on it, bracket exits included, are cancelled
    first; others' are listed, never cancelled."""
    def go():
        symbol, _ = resolve(contract)
        position, qty = close_size(symbol, quantity)
        # Built, and so checked, before anything is cancelled: a refusal
        # after the cancels would leave the position without its stop.
        leg = main_leg(symbol, "SELL" if position > 0 else "BUY", qty, order_type, limit_price, None, tif)
        mine, others = mine_v3(conn, symbol)
        cancelled = cancel_all_v3(mine) if mine else []
        oid = place_v3({"orderType": "FAST_ORDER", "clOrdId": client_tag(conn, "close"), "legs": [leg]})
        BOOK.add(oid, conn, "")
        rows = rows_v3(oid)
        out = {"position_before": position,
               "close_order": dicts(rows[:1], conn.client_id)[0] if rows else {"order_id": short_id(oid),
                                                                              "status": "Submitted"},
               "cancelled_own_orders": [short_id(r["orderId"]) for r in cancelled]}
        if others:
            out["other_clients_open_orders"] = dicts(others, conn.client_id)
        return out
    return await run(go)


TOOLS = {f.__name__: f for f in (
    status, account, positions, search_symbols, contract_details, market_status,
    get_market_schedule, quote, depth, bars, option_chain, option_quotes, option_calc, scanner,
    news, news_article, place_order, preview_order, place_bracket_order, modify_order,
    cancel_order, cancel_my_orders, open_orders, completed_orders, get_order, executions, close_position,
    exercise_option)}

# The same surface on API v3: the order tools that differ, under the names
# the daemon calls.
TOOLS_V3 = {**TOOLS, "place_order": place_order_v3, "place_bracket_order": place_bracket_order_v3,
            "modify_order": modify_order_v3, "cancel_order": cancel_order_v3,
            "cancel_my_orders": cancel_my_orders_v3, "close_position": close_position_v3}


# ── the backend the daemon loads ─────────────────────────────────────

class Backend:
    """Ironbeam for the daemon: one session for every role, and the stream
    that reports order status changes and fills."""

    name = "ironbeam"

    def __init__(self, cfg, state_dir, emit):
        global SESSION, REF, WIRE, API, ENVIRONMENT, BOOK, FILLS, STREAM
        environment = str(cfg.get("environment") or "").lower()
        if environment not in HOSTS:
            raise ValueError(f"broker.toml [ironbeam] environment must be one of {sorted(HOSTS)}")
        api = str(cfg.get("api") or "v2").lower()
        if api not in APIS:
            raise ValueError(f"broker.toml [ironbeam] api must be one of {list(APIS)}")
        roles = dict(cfg.get("roles") or {})
        if "trader" not in roles:
            raise ValueError("broker.toml [ironbeam.roles] needs trader = <number>")
        if api == "v3":
            host = str(cfg.get("host") or HOSTS_V3.get(environment) or "")
            if not host:
                raise ValueError(f"no Ironbeam v3 host is known for {environment}: set broker.toml [ironbeam] "
                                 f"host to the one Ironbeam gave, or api = \"v2\"")
        else:
            host = str(cfg.get("host") or HOSTS[environment])
        CFG.clear()
        CFG.update(cfg)
        API, ENVIRONMENT = api, environment
        self.state_dir = os.path.join(state_dir, "ironbeam")
        os.makedirs(self.state_dir, exist_ok=True)
        username, api_key, password = load_keys()
        SESSION = Session(host, username, api_key, password, cfg.get("accounts") or [], api=api)
        # v3 publishes no tick size or tick value; the environment's v2
        # deployment does, for the same login.
        REF = Session(HOSTS[environment], username, api_key, password, cfg.get("accounts") or [], api="v2") \
            if api == "v3" else None
        WIRE = V3() if api == "v3" else V2()
        BOOK = OrderBook(os.path.join(self.state_dir, "orders.json"))
        FILLS = FillLedger(os.path.join(self.state_dir, "fills.json"))
        STREAM = StreamV3(emit) if api == "v3" else Stream(emit)
        self.tools = TOOLS_V3 if api == "v3" else TOOLS
        self.emit = emit
        self.conns = {role: Conn(role, int(cid)) for role, cid in roles.items()}
        self.streamer = None

    def start(self, timeout=30):
        try:
            SESSION.load_accounts()
            self.emit("connection", {"role": "all", "connection": "ironbeam", "state": "up"})
        except Exception as exc:
            log.error("Ironbeam not ready yet (%s); retrying in the background", exc)
        self.streamer = threading.Thread(target=STREAM.run, name="ironbeam-stream", daemon=True)
        self.streamer.start()

    def stop(self):
        STREAM.stopping.set()

    def connection(self, role):
        try:
            return self.conns[role]
        except KeyError:
            raise ToolError(f"unknown role {role!r}; broker.toml [ironbeam.roles] has {sorted(self.conns)}")

    def by_client(self, client_id):
        return next((c for c in self.conns.values() if c.client_id == int(client_id)), None)

    async def call_tool(self, role, tool, args, client_id=None):
        fn = self.tools[tool]
        conn = self.by_client(client_id) if client_id is not None else None
        return await fn(conn or self.connection(role), **args)

    async def watch(self, role, specs):
        """Hold each contract's quote on the stream; its updates arrive as
        `tick` events (one token serves every role, so `role` picks
        nothing). Per spec: {"native_id", "contract"} or {"error"}."""
        def go():
            out = []
            for spec in specs:
                try:
                    symbol, _ = resolve(spec)
                    info = contracts_for([symbol])[symbol]
                    STREAM.watch(symbol, quotes_for([symbol]).get(symbol))
                    out.append({"native_id": symbol, "contract": info})
                except ToolError as exc:
                    out.append({"error": str(exc)})
            return out
        return await run(go)

    async def unwatch(self, role, native_ids):
        return await run(lambda: STREAM.unwatch(list(native_ids)))

    def identify(self, d):
        if isinstance(d, dict) and d.get("exch_sym") and d.get("sec_type"):
            return str(d["exch_sym"]), {k: d.get(k) for k in CANONICAL_KEYS}
        return None

    def native_spec(self, instrument, native_id):
        if native_id:
            return {"exch_sym": native_id}
        return {k: instrument[k] for k in ("symbol", "sec_type", "exchange", "expiry") if instrument.get(k)}

    def order_identity(self, d):
        if isinstance(d, dict) and d.get("perm_id") and "status" in d and "action" in d:
            return str(d["perm_id"]), d.get("order_id"), d.get("client_id")
        return None

    def account_ids(self):
        ids = list(SESSION.accounts)
        if SESSION.username:
            ids.append(SESSION.username)
        return ids

    def health(self):
        return {role: {"client_id": c.client_id, "healthy": SESSION.healthy, "reconnects": SESSION.reconnects,
                       "connected_at": SESSION.connected_at, "error": SESSION.error}
                for role, c in self.conns.items()}
