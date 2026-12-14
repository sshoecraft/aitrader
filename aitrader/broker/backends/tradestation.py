"""The TradeStation backend of the broker daemon: a TradeStation account
through its WebAPI v3 (REST and HTTP streams). Stocks, stock options and
futures are traded; crypto is data only (TradeStation: "they cannot be
traded").

It speaks the broker's IBKR-shaped tool surface (tools.py), so the trader,
the recorder and the dashboard read the same dicts from either backend:

  contracts   {"symbol", "sec_type" (STK FUT CONTFUT OPT FOP IND), "exchange",
              ...} plus "ts_symbol", TradeStation's own symbol and this
              backend's native id. A stock's exchange is SMART (the listing
              venue is primary_exchange), so a stock keeps one instrument
              across backends. A future's multiplier is TradeStation's
              PointValue and its price magnifier is 1: price x PointValue is
              dollars.
  account     summary tags NetLiquidation, TotalCashValue, BuyingPower ...
              summed over the login's accounts (TradeStation keeps equities
              and futures in separate accounts).
  orders      order_id = perm_id = TradeStation's OrderID; status Submitted /
              Filled / Cancelled / Inactive (rejected), with ts_status beside it.
  executions  TradeStation has no executions endpoint: a fill is an order's
              filled quantity at its average price, recorded once the order is
              done (filled, or cancelled after a partial fill). realized_pnl is
              computed here by average cost and is net of both sides'
              commissions (see FillLedger).

What it shares: the ACCOUNTS, with anything else on the login (TradeStation's
own platform included). There are no client ids: one signed-in session serves
every role. An order this broker placed is remembered with the role that
placed it (<state_dir>/tradestation/orders.json); orders placed elsewhere are
listed but never modified or cancelled.

Not offered by TradeStation's API, and answered as such: news, the market
scanner, an option model (option_calc), option exercise, forex orders, and
crypto orders. Market hours come from exchange calendars
(exchange_hours.py): the API publishes none.
"""

import asyncio
import datetime as dt
import json
import logging
import math
import os
import secrets
import threading
import time
from zoneinfo import ZoneInfo

import requests

from aitrader import __version__
from aitrader.broker import BrokerError as ToolError
from aitrader.broker.backends import session_hours, exchange_hours
from aitrader.broker.backends.cost_basis import AverageCost
from aitrader.broker.backends.tradestation_auth import Tokens, load_keys

log = logging.getLogger("aitrader.broker.tradestation")

BASE_URLS = {"live": "https://api.tradestation.com", "sim": "https://sim-api.tradestation.com"}
MONTH_CODES = "FGHJKMNQUVXZ"
DETAILS_TTL_SEC = 6 * 3600
UTC = dt.timezone.utc

# TradeStation's order Status codes, by what they mean for the surface.
OPEN_CODES = {"ACK", "ASS", "BRO", "CHG", "CND", "COR", "DIS", "DON", "ECN", "EXE", "FPR", "LAT",
              "OPN", "OSO", "OTHER", "PLA", "REC", "RJC", "RPD", "RSN", "STP", "STT", "SUS", "UCN", "CSN"}
CANCELLED_CODES = {"CAN", "EXP", "OUT", "RJR", "SCN", "TSC", "UCH", "BRC", "DOA"}
FILLED_CODES = {"FLL", "FLP", "BRF"}
REJECTED_CODES = {"REJ"}
ORDER_TYPES = {"Market": "MKT", "Limit": "LMT", "StopMarket": "STP", "StopLimit": "STP LMT"}
TS_ORDER_TYPES = {"MKT": "Market", "LMT": "Limit", "STP": "StopMarket", "STP LMT": "StopLimit",
                  "MOC": "Market", "LOC": "Limit", "TRAIL": "StopMarket"}
CATEGORIES = {"Stock": "STK", "Future": "FUT", "Index": "IND", "Forex": "CASH", "StockOption": "OPT",
              "FutureOption": "FOP"}
ASSET_SEC_TYPES = {"STOCK": "STK", "FUTURE": "FUT", "STOCKOPTION": "OPT", "INDEXOPTION": "OPT",
                   "FUTUREOPTION": "FOP", "INDEX": "IND", "FOREX": "CASH"}
SPEC_KEYS = {"ts_symbol", "con_id", "symbol", "sec_type", "exchange", "primary_exchange", "currency",
             "expiry", "strike", "right", "multiplier", "trading_class", "local_symbol", "include_expired",
             "legs"}
CANONICAL_KEYS = ("sec_type", "symbol", "exchange", "currency", "expiry", "strike", "right",
                  "multiplier", "local_symbol", "trading_class")
NO_API = "TradeStation's WebAPI has no {what}"

# Set by Backend: the one signed-in session, the remembered orders, the fills.
SESSION = None
BOOK = None
FILLS = None


def num(x):
    """A TradeStation number (sent as a string) as float, or None."""
    if x in (None, ""):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def ymd(stamp):
    """'2026-12-18T00:00:00Z' -> '20261218'; None for none."""
    return str(stamp)[:10].replace("-", "") if stamp else None


def now_iso():
    return dt.datetime.now(UTC).isoformat()


def parse_since(since):
    """IBKR's "YYYYMMDD HH:MM:SS" (or YYYYMMDD-HH:MM:SS, or YYYYMMDD) as UTC."""
    s = str(since or "").strip().replace("-", " ", 1) if len(str(since or "")) > 8 else str(since or "").strip()
    for fmt in ("%Y%m%d %H:%M:%S", "%Y%m%d"):
        try:
            return dt.datetime.strptime(s.split(" US/")[0].strip(), fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    raise ToolError(f"since must be YYYYMMDD HH:MM:SS, got {since!r}")


# ── the session ──────────────────────────────────────────────────────

class Session:
    """TradeStation over HTTPS: one signed-in session every role shares. Its
    health is the last request's outcome."""

    def __init__(self, base_url, tokens, accounts):
        self.base = base_url
        self.tokens = tokens
        self.wanted = [str(a) for a in accounts]
        self.http = requests.Session()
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

    def request(self, method, path, params=None, body=None, timeout=30, retried=False):
        try:
            token = self.tokens.access_token()
        except ToolError as exc:
            self.mark(False, str(exc))
            raise
        try:
            resp = self.http.request(method, self.base + path, params=params, json=body, timeout=timeout,
                                     headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
        except requests.RequestException as exc:
            self.mark(False, repr(exc))
            raise ToolError(f"TradeStation did not answer: {exc}")
        if resp.status_code == 401 and not retried:
            # An access token revoked before its time: refresh once and retry.
            self.tokens.data["expires_at"] = 0
            return self.request(method, path, params, body, timeout, retried=True)
        if resp.status_code >= 400:
            try:
                err = resp.json()
                message = f"{err.get('Error') or resp.status_code}: {err.get('Message') or resp.text[:300]}"
            except ValueError:
                message = f"{resp.status_code}: {resp.text[:300]}"
            if resp.status_code >= 500 or resp.status_code == 429:
                self.mark(False, message)
            else:
                self.mark(True)
            raise ToolError(f"TradeStation {message}")
        self.mark(True)
        return resp.json() if resp.content else {}

    def get(self, path, params=None, timeout=30):
        return self.request("GET", path, params=params, timeout=timeout)

    def stream(self, path, params=None, seconds=3.0, stop=None):
        """JSON objects from one of TradeStation's HTTP streams for `seconds`
        (or until `stop()` is true). Heartbeats and stream-status messages are
        left out; a stream error is raised."""
        token = self.tokens.access_token()
        out = []
        deadline = time.time() + seconds
        with self.http.get(self.base + path, params=params, stream=True, timeout=(10, max(5.0, seconds + 5)),
                           headers={"Authorization": f"Bearer {token}"}) as resp:
            if resp.status_code >= 400:
                raise ToolError(f"TradeStation stream {resp.status_code}: {resp.text[:300]}")
            for line in resp.iter_lines(decode_unicode=True):
                if line:
                    msg = json.loads(line)
                    if "Error" in msg:
                        raise ToolError(f"TradeStation stream: {msg.get('Error')}: {msg.get('Message')}")
                    if "Heartbeat" not in msg and "StreamStatus" not in msg:
                        out.append(msg)
                if time.time() >= deadline or (stop and stop(out)):
                    break
        return out

    # accounts

    def load_accounts(self):
        rows = self.get("/v3/brokerage/accounts").get("Accounts") or []
        rows = [a for a in rows if a.get("Status") not in ("Closed", "Inactive")]
        if self.wanted:
            rows = [a for a in rows if a.get("AccountID") in self.wanted]
        if not rows:
            raise ToolError("the TradeStation login has no open account"
                            + (f" among broker.toml [tradestation] accounts" if self.wanted else ""))
        self.accounts = rows
        return rows

    def account_ids(self, kind=None):
        """Every account id, or those of one kind: "futures" or "equities"."""
        if not self.accounts:
            self.load_accounts()
        if kind == "futures":
            return [a["AccountID"] for a in self.accounts if a.get("AccountType") == "Futures"]
        if kind == "equities":
            return [a["AccountID"] for a in self.accounts if a.get("AccountType") in ("Margin", "Cash")]
        return [a["AccountID"] for a in self.accounts]

    def account_for(self, sec_type):
        kind = "futures" if sec_type in ("FUT", "CONTFUT", "FOP") else "equities"
        ids = self.account_ids(kind)
        if not ids:
            raise ToolError(f"the TradeStation login has no {kind} account to trade {sec_type} in")
        return ids[0]

    # symbols

    def symbol_details(self, symbols):
        """{symbol: TradeStation symbol details}, cached; a symbol TradeStation
        does not know is left out."""
        want = [s for s in dict.fromkeys(symbols) if s]
        now = time.time()
        missing = [s for s in want if not (s in self.details and self.details[s][0] > now)]
        for i in range(0, len(missing), 50):
            chunk = missing[i:i + 50]
            reply = self.get("/v3/marketdata/symbols/" + ",".join(chunk))
            for d in reply.get("Symbols") or []:
                self.details[d["Symbol"]] = (now + DETAILS_TTL_SEC, d)
        return {s: self.details[s][1] for s in want if s in self.details}


def contract_of(d):
    """A contract dict from TradeStation symbol details."""
    sym = d.get("Symbol")
    sec = ASSET_SEC_TYPES.get(d.get("AssetType"), d.get("AssetType"))
    pf = d.get("PriceFormat") or {}
    c = {"symbol": sym, "sec_type": sec, "currency": d.get("Currency") or "USD", "ts_symbol": sym,
         "local_symbol": sym}
    if sec == "STK":
        c.update(exchange="SMART", primary_exchange=d.get("Exchange"))
    elif sec == "FUT":
        root = d.get("Root") or sym
        c.update(symbol=root, exchange=d.get("Exchange"))
        if sym.startswith("@"):
            c["sec_type"] = "CONTFUT"
            c["front"] = d.get("Underlying")
        else:
            # The contract month from the symbol's own month code (MCLZ26 ->
            # 202612): the broker keys a future on it, and a contract's last
            # trading day can fall in the month before (crude).
            code = sym[len(root):] if sym.startswith(root) else sym[-3:]
            if len(code) == 3 and code[0] in MONTH_CODES and code[1:].isdigit():
                c["expiry"] = f"20{code[1:]}{MONTH_CODES.index(code[0]) + 1:02d}"
            c["last_trade_date"] = ymd(d.get("ExpirationDate"))
        c["multiplier"] = num(pf.get("PointValue"))
    elif sec in ("OPT", "FOP"):
        c.update(symbol=d.get("Root") or d.get("Underlying") or sym, exchange=d.get("Exchange"),
                 expiry=ymd(d.get("ExpirationDate")), strike=num(d.get("StrikePrice")),
                 right=(str(d.get("OptionType") or "")[:1].upper() or None),
                 multiplier=num(pf.get("PointValue")), underlying=d.get("Underlying"))
    else:
        c["exchange"] = d.get("Exchange")
    return {k: v for k, v in c.items() if v is not None}


def contracts_for(symbols):
    """{symbol: contract} for TradeStation symbols; a symbol it does not
    describe gets a bare {"symbol", "ts_symbol"}."""
    found = SESSION.symbol_details(symbols)
    return {s: contract_of(found[s]) if s in found else {"symbol": s, "ts_symbol": s} for s in symbols}


def point_value(c):
    return float(c.get("multiplier") or 1.0) if c.get("sec_type") in ("FUT", "OPT", "FOP") else 1.0


def resolve(spec):
    """(TradeStation symbol, note) for a contract spec."""
    if isinstance(spec, str):
        spec = {"symbol": spec}
    if not isinstance(spec, dict):
        raise ToolError(f"contract must be an object, got {type(spec).__name__}")
    unknown = set(spec) - SPEC_KEYS
    if unknown:
        raise ToolError(f"unknown contract keys {sorted(unknown)}; allowed: {sorted(SPEC_KEYS)}")
    if spec.get("ts_symbol"):
        return str(spec["ts_symbol"]), None
    if spec.get("local_symbol"):
        return str(spec["local_symbol"]), None
    if spec.get("con_id"):
        raise ToolError("con_id is an IBKR contract id; name the contract by symbol (or instrument_id)")
    sec = str(spec.get("sec_type") or "STK").upper()
    sym = str(spec.get("symbol") or "").upper().strip()
    if not sym:
        raise ToolError("contract needs symbol, local_symbol or instrument_id")
    if sec == "STK":
        return sym, None
    if sec == "CONTFUT":
        return "@" + sym, None
    if sec == "FUT":
        expiry = str(spec.get("expiry") or "").replace("-", "")
        if len(expiry) >= 6:
            return f"{sym}{MONTH_CODES[int(expiry[4:6]) - 1]}{int(expiry[:4]) % 100:02d}", None
        cont = SESSION.symbol_details(["@" + sym]).get("@" + sym)
        if not cont or not cont.get("Underlying"):
            raise ToolError(f"TradeStation has no continuous contract @{sym} to find the front month from")
        return cont["Underlying"], f"front month {cont['Underlying']}"
    if sec == "OPT":
        expiry = str(spec.get("expiry") or "").replace("-", "")
        right = str(spec.get("right") or "").upper()[:1]
        if len(expiry) != 8 or right not in ("C", "P") or spec.get("strike") in (None, ""):
            raise ToolError("an option needs expiry YYYYMMDD, strike and right (C/P)")
        return f"{sym} {expiry[2:]}{right}{float(spec['strike']):g}", None
    if sec == "IND":
        return sym, None
    if sec == "CRYPTO":
        return f"{sym}USD", "data only: TradeStation does not trade crypto"
    if sec == "FOP":
        raise ToolError("name a futures option by local_symbol: its TradeStation symbol")
    if sec == "CASH":
        raise ToolError(NO_API.format(what="forex symbols in its documentation") +
                        "; give local_symbol to try a TradeStation symbol directly")
    raise ToolError(f"sec_type {sec!r} is not one TradeStation trades")


# ── plumbing ─────────────────────────────────────────────────────────

class Conn:
    """A role's handle on the shared session. client_id is the role's fixed
    number from broker.toml, kept so orders read the same as IBKR's."""

    def __init__(self, role, client_id, session):
        self.role = role
        self.client_id = client_id
        self.session = session


async def run(fn, timeout=60):
    """fn() on a worker thread (TradeStation's calls block); its result."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn), timeout)
    except asyncio.TimeoutError:
        raise ToolError(f"TradeStation did not answer within {timeout:.0f} s")


class OrderBook:
    """The orders this broker placed: OrderID -> role, client id, order_ref.
    TradeStation keeps no client id or tag on an order, so this is how an
    order is known as ours."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.orders = {}
        if os.path.exists(path):
            with open(path) as f:
                self.orders = json.load(f)

    def add(self, order_id, conn, order_ref):
        with self.lock:
            self.orders[str(order_id)] = {"role": conn.role, "client_id": conn.client_id,
                                          "order_ref": order_ref or "aitrader", "placed": now_iso()}
            tmp = f"{self.path}.tmp"
            with open(tmp, "w") as f:
                json.dump(self.orders, f)
            os.replace(tmp, self.path)

    def get(self, order_id):
        return self.orders.get(str(order_id))


def status_of(code):
    if code in FILLED_CODES:
        return "Filled"
    if code in CANCELLED_CODES:
        return "Cancelled"
    if code in REJECTED_CODES:
        return "Inactive"
    return "Submitted"


def done(o):
    return o.get("Status") not in OPEN_CODES


def order_symbol(o):
    legs = o.get("Legs") or []
    return legs[0].get("Symbol") if legs else o.get("Symbol")


def oid(x):
    s = str(x)
    return int(s) if s.isdigit() else s


def trade_dict(o, contracts, mine_id=None):
    legs = o.get("Legs") or [{}]
    leg = legs[0]
    side = str(leg.get("BuyOrSell") or "")
    trail = o.get("TrailingStop") or {}
    ot = ORDER_TYPES.get(o.get("OrderType"), o.get("OrderType"))
    if trail and ot == "STP":
        ot = "TRAIL"
    duration = str(o.get("Duration") or "")
    stored = BOOK.get(o.get("OrderID")) if BOOK else None
    d = {"order_id": oid(o["OrderID"]), "perm_id": oid(o["OrderID"]),
         "client_id": stored["client_id"] if stored else None,
         "contract": contracts.get(order_symbol(o)) or {"symbol": order_symbol(o), "ts_symbol": order_symbol(o)},
         "action": "BUY" if side.startswith("Buy") else "SELL",
         "quantity": num(leg.get("QuantityOrdered")), "order_type": ot,
         "limit_price": num(o.get("LimitPrice")), "stop_price": num(o.get("StopPrice")) if not trail else None,
         "trail_amount": num(trail.get("Amount")), "trail_percent": num(trail.get("Percent")),
         "tif": duration.rstrip("+") or None, "good_till": o.get("GoodTillDate") or None,
         "outside_rth": duration.endswith("+") or None,
         "oca_group": o.get("GroupName") or None, "order_ref": stored["order_ref"] if stored else None,
         "status": status_of(o.get("Status")), "ts_status": o.get("Status"),
         "filled": num(leg.get("ExecQuantity")) or 0.0, "remaining": num(leg.get("QuantityRemaining")),
         "avg_fill_price": num(o.get("FilledPrice")) or None,
         "opened": o.get("OpenedDateTime"), "closed": o.get("ClosedDateTime"),
         "linked": [{"order_id": oid(x.get("OrderID")), "relationship": x.get("Relationship")}
                    for x in (o.get("ConditionalOrders") or [])] or None}
    if mine_id is not None:
        d["mine"] = bool(stored) and stored["client_id"] == mine_id
    messages = [m for m in (o.get("RejectReason"), o.get("StatusDescription")) if m]
    if messages:
        d["messages"] = messages
    return {k: v for k, v in d.items() if v is not None}


def all_orders(status=None):
    """Today's and open orders over every account."""
    params = {"status": status} if status else None
    reply = SESSION.get(f"/v3/brokerage/accounts/{','.join(SESSION.account_ids())}/orders", params)
    return reply.get("Orders") or []


def orders_by_id(ids, attempts=10):
    """The orders with these ids, waiting up to ~5 s for a just-placed order
    to appear."""
    ids = [str(i) for i in ids]
    for _ in range(attempts):
        reply = SESSION.get(f"/v3/brokerage/accounts/{','.join(SESSION.account_ids())}/orders/{','.join(ids)}")
        rows = {o["OrderID"]: o for o in reply.get("Orders") or []}
        if all(i in rows for i in ids):
            return [rows[i] for i in ids]
        time.sleep(0.5)
    return [rows[i] for i in ids if i in rows]


def dicts(orders, mine_id=None):
    contracts = contracts_for([order_symbol(o) for o in orders])
    return [trade_dict(o, contracts, mine_id) for o in orders]


def held(symbol):
    """The account position in one TradeStation symbol (negative short)."""
    reply = SESSION.get(f"/v3/brokerage/accounts/{','.join(SESSION.account_ids())}/positions",
                        {"symbol": symbol})
    total = 0.0
    for p in reply.get("Positions") or []:
        if p.get("Symbol") == symbol:
            q = abs(num(p.get("Quantity")) or 0.0)
            total += -q if p.get("LongShort") == "Short" else q
    return total


def trade_action(sec_type, action, quantity, position):
    """TradeStation's TradeAction for an order: futures BUY/SELL; a stock
    sells short or buys to cover, an option opens or closes, by the
    position held. An order that would turn a position the other way is
    refused: TradeStation takes it as two orders."""
    action = str(action).upper()
    if action not in ("BUY", "SELL"):
        raise ToolError(f"action must be BUY or SELL, got {action!r}")
    if sec_type in ("FUT", "CONTFUT", "FOP"):
        return action
    flips = (action == "SELL" and 0 < position < quantity) or (action == "BUY" and 0 > position > -quantity)
    if flips:
        raise ToolError(f"{action} {quantity:g} against a position of {position:g} would turn it the other "
                        f"way; TradeStation takes that as two orders: close the {abs(position):g} first")
    if sec_type == "OPT":
        if action == "BUY":
            return "BUYTOCLOSE" if position < 0 else "BUYTOOPEN"
        return "SELLTOCLOSE" if position > 0 else "SELLTOOPEN"
    if action == "BUY":
        return "BUYTOCOVER" if position < 0 else "BUY"
    return "SELL" if position > 0 else "SELLSHORT"


def expiration(good_till):
    """IBKR's "YYYYMMDD HH:MM:SS zone" as the RFC3339 date TradeStation takes."""
    day = str(good_till).strip()[:8]
    if len(day) != 8 or not day.isdigit():
        raise ToolError(f"good_till must start YYYYMMDD, got {good_till!r}")
    return f"{day[:4]}-{day[4:6]}-{day[6:]}T00:00:00Z"


def time_in_force(tif, good_till, outside_rth, sec_type, order_type):
    tif = str(tif or "DAY").upper()
    if good_till and tif == "DAY":
        tif = "GTD"
    if order_type in ("MOC", "LOC"):
        return {"Duration": "CLO"}
    plus = bool(outside_rth) and sec_type == "STK"
    durations = {"DAY": "DYP" if plus else "DAY", "GTC": "GCP" if plus else "GTC",
                 "GTD": "GDP" if plus else "GTD", "IOC": "IOC", "FOK": "FOK", "OPG": "OPG"}
    if tif not in durations:
        raise ToolError(f"tif must be one of {sorted(durations)}, got {tif!r}")
    out = {"Duration": durations[tif]}
    if tif == "GTD":
        if not good_till:
            raise ToolError("GTD needs good_till")
        out["Expiration"] = expiration(good_till)
    return out


def order_request(account, symbol, sec_type, action, quantity, order_type, limit_price=None, stop_price=None,
                  trail_amount=None, trail_percent=None, tif="DAY", good_till="", outside_rth=False,
                  position=0.0):
    """One TradeStation OrderRequest from the surface's order arguments."""
    if quantity is None or float(quantity) <= 0:
        raise ToolError("quantity must be positive")
    quantity = float(quantity)
    ot = str(order_type).upper().replace("_", " ")
    if ot not in TS_ORDER_TYPES:
        raise ToolError(f"order_type must be one of {sorted(TS_ORDER_TYPES)} at TradeStation, got {ot!r}")
    if ot in ("LMT", "STP LMT", "LOC") and limit_price is None:
        raise ToolError(f"{ot} needs limit_price")
    if ot in ("STP", "STP LMT") and stop_price is None:
        raise ToolError(f"{ot} needs stop_price (the trigger)")
    if ot == "TRAIL" and (trail_amount is None) == (trail_percent is None):
        raise ToolError("TRAIL needs trail_amount or trail_percent (one of them)")
    body = {"AccountID": account, "Symbol": symbol, "Quantity": f"{quantity:g}",
            "OrderType": TS_ORDER_TYPES[ot],
            "TradeAction": trade_action(sec_type, action, quantity, position),
            "TimeInForce": time_in_force(tif, good_till, outside_rth, sec_type, ot)}
    if limit_price is not None and ot in ("LMT", "STP LMT", "LOC"):
        body["LimitPrice"] = f"{float(limit_price):g}"
    if stop_price is not None and ot in ("STP", "STP LMT"):
        body["StopPrice"] = f"{float(stop_price):g}"
    if ot == "TRAIL":
        body["AdvancedOptions"] = {"TrailingStop": {"Amount": f"{float(trail_amount):g}"} if trail_amount is not None
                                   else {"Percent": f"{float(trail_percent):g}"}}
    return body


def refuse_unsupported(trail_stop_price=None, limit_offset=None, oca_group="", cash_quantity=None):
    if cash_quantity is not None:
        raise ToolError("cash_quantity: TradeStation sizes orders in units, and does not trade crypto")
    if oca_group:
        raise ToolError("oca_group: TradeStation links one-cancels-other orders only when they are placed "
                        "together (place_bracket_order)")
    if trail_stop_price is not None or limit_offset is not None:
        raise ToolError("TradeStation's trailing stop takes trail_amount or trail_percent only "
                        "(no trail_stop_price, no TRAIL LIMIT)")


def placed(reply):
    """The OrderIDs a placement returned; its errors raised."""
    errors = reply.get("Errors") or []
    if errors:
        raise ToolError("TradeStation rejected the order: " +
                        "; ".join(f"{e.get('Error')}: {e.get('Message')}" for e in errors))
    ids = [o["OrderID"] for o in reply.get("Orders") or [] if o.get("OrderID")]
    if not ids:
        raise ToolError(f"TradeStation returned no order id: {reply}")
    return ids


def confirm_id():
    """OrderConfirmID: TradeStation drops a second order carrying one it has
    seen ("used to prevent duplicates")."""
    return secrets.token_hex(10)


def mine_or_refuse(conn, order_id):
    stored = BOOK.get(order_id)
    if stored is None:
        raise ToolError(f"order {order_id} was not placed through this broker; it is left alone")
    return stored


# ── fills and realized P&L ───────────────────────────────────────────

class FillLedger:
    """Fills derived from orders, with realized P&L by average cost.

    TradeStation's v3 has no executions endpoint. A fill here is one order's
    filled quantity at its average price (FilledPrice), recorded once the
    order is done, with the order's commission (CommissionFee +
    UnbundledRouteFee). exec_id is "ts-<OrderID>".

    realized_pnl, for a fill that closed or reduced a position:
        (exit - average cost) x closed qty x point value (signed for a short)
        - the closing fill's commission share
        - the commissions paid opening the closed units
    which is net of both sides' commissions, as the broker's contract asks.
    A fill that opened or added to a position has none.

    The cost basis starts from the account's positions the first time this
    runs; orders that filled before then are recorded without realized P&L,
    since their opening prices are not known here. Kept in
    <state_dir>/tradestation/fills.json.
    """

    KEEP_DAYS = 35

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.state = {"seeded": False, "seen": {}, "basis": {}, "fills": []}
        if os.path.exists(path):
            with open(path) as f:
                self.state = json.load(f)

    def save(self):
        cutoff = (dt.datetime.now(UTC) - dt.timedelta(days=self.KEEP_DAYS)).isoformat()
        self.state["fills"] = [r for r in self.state["fills"] if (r.get("time") or "") >= cutoff]
        tmp = f"{self.path}.tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f)
        os.replace(tmp, self.path)

    def apply(self, symbol, side, qty, price, commission, pv):
        """Move the basis by one fill; its realized P&L or None."""
        return AverageCost(self.state["basis"]).apply(symbol, side, qty, price, commission, pv)

    def sync(self):
        """Record every done order not yet seen; the new fill rows."""
        with self.lock:
            since = (dt.datetime.now(UTC) - dt.timedelta(days=7)).strftime("%Y-%m-%d")
            ids = ",".join(SESSION.account_ids())
            rows = {o["OrderID"]: o for o in
                    SESSION.get(f"/v3/brokerage/accounts/{ids}/historicalorders", {"since": since}).get("Orders") or []}
            rows.update({o["OrderID"]: o for o in all_orders()})
            filled = [o for o in rows.values() if done(o) and (num(((o.get("Legs") or [{}])[0]).get("ExecQuantity")) or 0) > 0
                      and o["OrderID"] not in self.state["seen"]]
            filled.sort(key=lambda o: o.get("ClosedDateTime") or o.get("OpenedDateTime") or "")
            contracts = contracts_for([order_symbol(o) for o in filled])
            seeding = not self.state["seeded"]
            if seeding:
                positions = SESSION.get(f"/v3/brokerage/accounts/{ids}/positions").get("Positions") or []
                for p in positions:
                    q = abs(num(p.get("Quantity")) or 0.0)
                    self.state["basis"][p["Symbol"]] = {
                        "qty": -q if p.get("LongShort") == "Short" else q,
                        "avg": num(p.get("AveragePrice")) or 0.0, "cpu": 0.0}
            new = []
            for o in filled:
                leg = (o.get("Legs") or [{}])[0]
                sym = order_symbol(o)
                c = contracts.get(sym) or {"symbol": sym, "ts_symbol": sym}
                qty = num(leg.get("ExecQuantity"))
                price = num(o.get("FilledPrice")) or num(leg.get("ExecutionPrice"))
                commission = (num(o.get("CommissionFee")) or 0.0) + (num(o.get("UnbundledRouteFee")) or 0.0)
                side = "BOT" if str(leg.get("BuyOrSell") or "").startswith("Buy") else "SLD"
                realized = None if seeding else self.apply(sym, side, qty, price, commission, point_value(c))
                stored = BOOK.get(o["OrderID"])
                row = {"exec_id": f"ts-{o['OrderID']}", "time": o.get("ClosedDateTime") or now_iso(),
                       "contract": c, "side": side, "shares": qty, "price": price,
                       "exchange": o.get("Routing") or None, "order_id": oid(o["OrderID"]),
                       "perm_id": oid(o["OrderID"]), "client_id": stored["client_id"] if stored else None,
                       "order_ref": stored["order_ref"] if stored else None,
                       "commission": round(commission, 4), "realized_pnl": realized}
                row = {k: v for k, v in row.items() if v is not None}
                self.state["seen"][o["OrderID"]] = row["time"]
                self.state["fills"].append(row)
                new.append(row)
            self.state["seeded"] = True
            if new or seeding:
                self.save()
            return new


# ── tools: connection and account ────────────────────────────────────

async def status(conn) -> dict:
    """Connection health. No account id and nothing that says which kind of
    account this is: the trader acts the same on any."""
    def go():
        SESSION.get("/v3/brokerage/accounts")
        return {"version": __version__, "backend": "tradestation", "healthy": SESSION.healthy,
                "client_id": conn.client_id, "server_time": now_iso(), "reconnects": SESSION.reconnects}
    return await run(go)


async def account(conn) -> dict:
    """Account summary summed over the login's accounts (TradeStation keeps
    equities and futures apart), in IBKR's summary tags."""
    def go():
        reply = SESSION.get(f"/v3/brokerage/accounts/{','.join(SESSION.account_ids())}/balances")
        balances = reply.get("Balances") or []
        if not balances:
            raise ToolError(f"TradeStation returned no balances: {reply.get('Errors')}")

        def total(key, detail=False):
            vals = [num(((b.get("BalanceDetail") or {}) if detail else b).get(key)) for b in balances]
            vals = [v for v in vals if v is not None]
            return round(sum(vals), 2) if vals else None

        equity = total("Equity")
        init = sum(v for v in (total("InitialMargin", True), total("RequiredMargin", True)) if v is not None)
        summary = {"NetLiquidation": equity, "TotalCashValue": total("CashBalance"),
                   "BuyingPower": total("BuyingPower"), "EquityWithLoanValue": equity,
                   "GrossPositionValue": total("MarketValue"),
                   "AvailableFunds": None if equity is None else round(equity - init, 2),
                   "InitMarginReq": round(init, 2), "MaintMarginReq": total("MaintenanceMargin", True),
                   "RealizedPnL": total("RealizedProfitLoss", True),
                   "UnrealizedPnL": total("UnrealizedProfitLoss", True),
                   "DayTradeExcess": total("DayTradeExcess", True),
                   "AccountType": "+".join(sorted({b.get("AccountType") for b in balances if b.get("AccountType")})),
                   "Currency": "USD"}
        by_type = {b.get("AccountType"): {"equity": num(b.get("Equity")), "cash": num(b.get("CashBalance")),
                                          "buying_power": num(b.get("BuyingPower")),
                                          "market_value": num(b.get("MarketValue"))} for b in balances}
        return {"summary": {k: v for k, v in summary.items() if v is not None},
                "by_account_type": by_type, "cash_by_currency": {"USD": summary["TotalCashValue"]},
                "pnl": {"daily": None, "unrealized": None, "realized": None}}
    return await run(go)


async def positions(conn) -> list:
    """Every position on the login's accounts: quantity (negative short),
    average cost (per contract, point value included for derivatives),
    market price and value, unrealized P&L."""
    def go():
        reply = SESSION.get(f"/v3/brokerage/accounts/{','.join(SESSION.account_ids())}/positions")
        rows = reply.get("Positions") or []
        contracts = contracts_for([p["Symbol"] for p in rows])
        out = []
        for p in rows:
            c = contracts[p["Symbol"]]
            q = abs(num(p.get("Quantity")) or 0.0)
            if not q:
                continue
            avg = num(p.get("AveragePrice"))
            out.append({"contract": c, "position": -q if p.get("LongShort") == "Short" else q,
                        "avg_cost": None if avg is None else round(avg * point_value(c), 4),
                        "market_price": num(p.get("Last")), "market_value": num(p.get("MarketValue")),
                        "unrealized_pnl": num(p.get("UnrealizedProfitLoss")), "realized_pnl": None})
        return out
    return await run(go)


# ── tools: contracts ─────────────────────────────────────────────────

async def search_symbols(conn, pattern: str) -> list:
    """Find symbols by ticker or name (TradeStation's symbol suggest)."""
    def go():
        rows = SESSION.get(f"/v2/data/symbols/suggest/{requests.utils.quote(pattern, safe='')}",
                           {"$top": 25})
        rows = rows if isinstance(rows, list) else rows.get("Symbols") or []
        return [{k: v for k, v in {"symbol": r.get("Name"), "ts_symbol": r.get("Name"),
                                   "sec_type": CATEGORIES.get(r.get("Category"), r.get("Category")),
                                   "primary_exchange": r.get("Exchange"), "currency": r.get("Currency"),
                                   "description": r.get("Description")}.items() if v is not None}
                for r in rows]
    return await run(go)


def detail_row(d):
    c = contract_of(d)
    pf = d.get("PriceFormat") or {}
    hours = exchange_hours.hours_strings(c.get("sec_type"), c.get("symbol"))
    row = {"contract": c, "long_name": d.get("Description"), "min_tick": num(pf.get("Increment")),
           "price_magnifier": 1, "multiplier": c.get("multiplier"),
           "contract_month": (c.get("expiry") or "")[:6] or None, "under_symbol": d.get("Underlying"),
           "category": d.get("AssetType"), "industry": None, "future_type": d.get("FutureType"),
           "min_size": num((d.get("QuantityFormat") or {}).get("MinimumTradeQuantity"))}
    if hours:
        row["time_zone"], row["trading_hours"], row["liquid_hours"] = hours
        row["hours_source"] = "exchange calendar (pandas_market_calendars)"
    return {k: v for k, v in row.items() if v is not None}


async def contract_details(conn, contract: dict, limit: int = 25) -> list:
    """Every contract matching a spec. A futures spec with no expiry lists
    the curve (TradeStation's symbol search), front month first."""
    def go():
        spec = contract if isinstance(contract, dict) else {"symbol": contract}
        sec = str(spec.get("sec_type") or "STK").upper()
        if sec == "FUT" and not spec.get("expiry") and not spec.get("ts_symbol") and not spec.get("local_symbol"):
            root = str(spec.get("symbol") or "").upper()
            found = SESSION.get(f"/v2/data/symbols/search/C=FU&R={root}&Exp=false")
            found = found if isinstance(found, list) else found.get("Symbols") or []
            names = [r.get("Name") for r in sorted(found, key=lambda r: r.get("ExpirationDate") or "")
                     if r.get("Name") and not str(r.get("Name")).startswith("@")]
            names = names[:max(1, int(limit))]
            if not names:
                raise ToolError(f"TradeStation lists no futures for root {root}")
        else:
            names = [resolve(spec)[0]]
        details = SESSION.symbol_details(names)
        if not details:
            raise ToolError(f"TradeStation does not know {names}")
        return [detail_row(details[n]) for n in names if n in details]
    return await run(go)


# ── tools: market hours ──────────────────────────────────────────────

REFERENCE_CONTRACTS = {"stock": {"symbol": "SPY", "sec_type": "STK"},
                       "futures": {"symbol": "ES", "sec_type": "CONTFUT"}}
ASSET_CLASSES = ("stock", "futures", "forex", "crypto")
hours_cache = {}


def contract_hours(spec):
    key = json.dumps(spec, sort_keys=True)
    hit = hours_cache.get(key)
    if hit and time.time() < hit[0]:
        return hit[1]
    symbol, _ = resolve(spec)
    d = SESSION.symbol_details([symbol]).get(symbol)
    if not d:
        raise ToolError(f"TradeStation does not know {symbol}")
    c = contract_of(d)
    hours = exchange_hours.hours_strings(c.get("sec_type"), c.get("symbol"))
    if hours is None:
        raise ToolError(f"no exchange calendar here for {c.get('sec_type')} {c.get('symbol')}; "
                        "its hours are not guessed from another product's")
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
        asset_classes = list(ASSET_CLASSES)
    items = [({"contract": c}, c) for c in (contracts or [])]
    for cls in asset_classes or []:
        cls = str(cls).strip().lower()
        if cls not in ASSET_CLASSES:
            raise ToolError(f"asset_classes: unknown {cls!r}; known {list(ASSET_CLASSES)}")
        spec = REFERENCE_CONTRACTS.get(cls)
        items.append(({"asset_class": cls, "reference": spec["symbol"] if spec else None}, spec))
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


def class_refusal(label):
    cls = label.get("asset_class")
    why = {"forex": "TradeStation's WebAPI documents no forex trading",
           "crypto": "TradeStation does not trade crypto (data only)"}.get(cls)
    return {**label, "error": why} if why else None


async def market_status(conn, contracts: list | None = None, asset_classes: list | None = None) -> list:
    """Whether each contract or asset class trades right now, from its
    exchange calendar (holidays and early closes included)."""
    def go():
        now = dt.datetime.now(UTC)
        out = []
        for label, spec in hours_items(contracts, asset_classes):
            refused = class_refusal(label) if spec is None else None
            if refused:
                out.append(refused)
                continue
            try:
                out.append(hours_answer(label, contract_hours(spec), now))
            except Exception as exc:
                out.append({**label, "error": str(exc)})
        return out
    return await run(go)


async def get_market_schedule(conn, days: float = 7, contracts: list | None = None,
                              asset_classes: list | None = None) -> list:
    """market_status plus every session over the coming `days` (1-8 from
    the calendar here) and the weekdays the exchange is closed."""
    def go():
        now = dt.datetime.now(UTC)
        until = now + dt.timedelta(days=max(1, min(float(days), 14)))
        out = []
        for label, spec in hours_items(contracts, asset_classes):
            refused = class_refusal(label) if spec is None else None
            if refused:
                out.append(refused)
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
    flags = q.get("MarketFlags") or {}
    d = {"contract": c, "data": "delayed" if flags.get("IsDelayed") else "live",
         "bid": num(q.get("Bid")), "bid_size": num(q.get("BidSize")), "ask": num(q.get("Ask")),
         "ask_size": num(q.get("AskSize")), "last": num(q.get("Last")), "last_size": num(q.get("LastSize")),
         "open": num(q.get("Open")), "high": num(q.get("High")), "low": num(q.get("Low")),
         "prior_close": num(q.get("PreviousClose")), "volume": num(q.get("Volume")),
         "vwap": num(q.get("VWAP")), "halted": flags.get("IsHalted"), "time": q.get("TradeTime")}
    if c.get("sec_type") in ("FUT", "CONTFUT"):
        d["open_interest"] = num(q.get("DailyOpenInterest"))
        d["last_trading_date"] = q.get("LastTradingDate")
    return {k: v for k, v in d.items() if v is not None}


async def quote(conn, contracts: list[dict], timeout_sec: float = 4.0) -> list:
    """Current quote for up to 50 contracts: bid/ask/last with sizes,
    open/high/low, prior close, volume, VWAP, halted, and whether it is live
    or delayed. A symbol TradeStation refuses comes back with its error."""
    if not contracts:
        raise ToolError("contracts is empty")
    if len(contracts) > 50:
        raise ToolError("at most 50 contracts per call")

    def go():
        resolved = [resolve(spec) for spec in contracts]
        symbols = [s for s, _ in resolved]
        reply = SESSION.get("/v3/marketdata/quotes/" + ",".join(dict.fromkeys(symbols)))
        quotes = {q.get("Symbol"): q for q in reply.get("Quotes") or []}
        errors = {e.get("Symbol"): e.get("Error") for e in reply.get("Errors") or []}
        info = contracts_for(symbols)
        out = []
        for symbol, note in resolved:
            row = quote_dict(quotes[symbol], info[symbol]) if symbol in quotes else \
                {"contract": info[symbol], "errors": [errors.get(symbol) or "no quote returned"]}
            if note:
                row["note"] = note
            out.append(row)
        return out
    return await run(go, timeout=timeout_sec + 30)


async def depth(conn, contract: dict, rows: int = 10, seconds: float = 2.0, smart: bool = True) -> dict:
    """Order book for one contract, sampled for `seconds`: price levels with
    total size and the number of participants (smart = true) or each
    participant's quote (smart = false)."""
    def go():
        symbol, note = resolve(contract)
        kind = "aggregates" if smart else "quotes"
        msgs = SESSION.stream(f"/v3/marketdata/stream/marketdepth/{kind}/{symbol}",
                              {"maxlevels": max(1, min(int(rows), 50))}, seconds=max(0.5, float(seconds)))
        books = [m for m in msgs if "Bids" in m or "Asks" in m]
        if not books:
            raise ToolError(f"no depth for {symbol} within {seconds:g} s")
        book = books[-1]

        def level(x):
            return {k: v for k, v in {"price": num(x.get("Price")),
                                      "size": num(x.get("TotalSize") if smart else x.get("Size")),
                                      "venue": None if smart else x.get("Name"),
                                      "participants": x.get("NumParticipants") if smart else None}.items()
                    if v is not None}
        out = {"contract": contracts_for([symbol])[symbol], "bids": [level(x) for x in book.get("Bids") or []],
               "asks": [level(x) for x in book.get("Asks") or []]}
        if note:
            out["note"] = note
        return out
    return await run(go, timeout=seconds + 40)


BAR_SIZES = {"1 min": (1, "Minute"), "2 mins": (2, "Minute"), "3 mins": (3, "Minute"), "5 mins": (5, "Minute"),
             "10 mins": (10, "Minute"), "15 mins": (15, "Minute"), "20 mins": (20, "Minute"),
             "30 mins": (30, "Minute"), "1 hour": (60, "Minute"), "2 hours": (120, "Minute"),
             "4 hours": (240, "Minute"), "1 day": (1, "Daily"), "1 week": (1, "Weekly"),
             "1 month": (1, "Monthly")}
DURATION_UNITS = {"S": 1, "D": 86400, "W": 7 * 86400, "M": 31 * 86400, "Y": 366 * 86400}


def parse_end(end):
    if not end:
        return dt.datetime.now(UTC)
    parts = str(end).strip().split(" ")
    when = dt.datetime.strptime(" ".join(parts[:2]), "%Y%m%d %H:%M:%S")
    zone = ZoneInfo(parts[2]) if len(parts) > 2 else UTC
    return when.replace(tzinfo=zone).astimezone(UTC)


async def bars(conn, contract: dict, duration: str = "1 D", bar_size: str = "5 mins",
               what_to_show: str = "", use_rth: bool = False, end: str = "",
               max_bars: int = 500) -> dict:
    """Historical trade bars. duration "60 S" ... "5 Y"; bar_size 1 min up
    to 1 month (TradeStation's smallest time bar is one minute); use_rth:
    regular hours only (stocks; futures bars are their full session); sec_type
    CONTFUT for TradeStation's continuous (@) series."""
    size = BAR_SIZES.get(str(bar_size).strip().lower())
    if size is None:
        raise ToolError(f"bar_size at TradeStation: one of {list(BAR_SIZES)} (no seconds bars)")
    if what_to_show and what_to_show.upper() != "TRADES":
        raise ToolError(NO_API.format(what=f"{what_to_show} bars; only trade bars"))
    amount, _, unit = str(duration).strip().partition(" ")
    if unit.upper()[:1] not in DURATION_UNITS:
        raise ToolError(f"duration like \"30 D\": units S D W M Y, got {duration!r}")
    span = dt.timedelta(seconds=float(amount) * DURATION_UNITS[unit.upper()[:1]])

    def go():
        symbol, note = resolve(contract)
        c = contracts_for([symbol])[symbol]
        last = parse_end(end)
        params = {"interval": size[0], "unit": size[1],
                  "firstdate": (last - span).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "lastdate": last.strftime("%Y-%m-%dT%H:%M:%SZ")}
        if size[1] == "Minute" and c.get("sec_type") in ("STK", "OPT"):
            params["sessiontemplate"] = "Default" if use_rth else ("USEQPreAndPost" if c["sec_type"] == "STK"
                                                                   else "USOptPreAndPost")
        reply = SESSION.get(f"/v3/marketdata/barcharts/{symbol}", params, timeout=90)
        rows = [{"time": b.get("TimeStamp"), "open": num(b.get("Open")), "high": num(b.get("High")),
                 "low": num(b.get("Low")), "close": num(b.get("Close")), "volume": num(b.get("TotalVolume")),
                 "count": b.get("TotalTicks"), "open_interest": num(b.get("OpenInterest"))}
                for b in reply.get("Bars") or []]
        out = {"contract": c, "what_to_show": "TRADES", "count": len(rows), "bars": rows[-max(1, int(max_bars)):]}
        if note:
            out["note"] = note
        return out
    return await run(go, timeout=120)


def expirations_of(underlying):
    reply = SESSION.get(f"/v3/marketdata/options/expirations/{requests.utils.quote(underlying, safe='')}")
    return reply.get("Expirations") or []


async def option_chain(conn, underlying: dict, expiry: str = "", exchange: str = "") -> list:
    """Option chain structure: the expirations, or with expiry the strikes
    listed for it. A future as underlying gives its futures options."""
    def go():
        symbol, _ = resolve(underlying)
        exps = expirations_of(symbol)
        if not expiry:
            return [{"underlying": symbol, "expirations": [{"expiry": ymd(e.get("Date")), "type": e.get("Type"),
                                                            "root": e.get("Root")} for e in exps]}]
        want = str(expiry).replace("-", "")
        match = next((e for e in exps if ymd(e.get("Date")) == want), None)
        if match is None:
            raise ToolError(f"{symbol} has no option expiry {want}; expirations: {[ymd(e.get('Date')) for e in exps]}")
        reply = SESSION.get(f"/v3/marketdata/options/strikes/{requests.utils.quote(symbol, safe='')}",
                            {"expiration": match["Date"]})
        strikes = [num(s[0]) for s in reply.get("Strikes") or [] if s]
        return [{"underlying": symbol, "expiry": want, "root": match.get("Root"), "strikes": strikes}]
    return await run(go)


async def option_quotes(conn, underlying: dict, expiry: str, right: str = "both",
                        strikes_each_side: int = 5, trading_class: str = "",
                        timeout_sec: float = 6.0) -> dict:
    """Quotes and greeks for the strikes around the money on one expiry
    (TradeStation's option chain stream, sampled): the underlying's price,
    then per strike bid/ask/last, implied vol, delta/gamma/vega/theta and
    open interest. At most 60 option contracts."""
    def go():
        symbol, _ = resolve(underlying)
        want = str(expiry).replace("-", "")
        match = next((e for e in expirations_of(symbol) if ymd(e.get("Date")) == want), None)
        if match is None:
            raise ToolError(f"{symbol} has no option expiry {want}")
        kind = {"C": "Call", "P": "Put"}.get(str(right).upper()[:1], "All")
        msgs = SESSION.stream(f"/v3/marketdata/stream/options/chains/{requests.utils.quote(symbol, safe='')}",
                              {"expiration": match["Date"], "strikeProximity": max(1, int(strikes_each_side)),
                               "optionType": kind, "enableGreeks": "true", "spreadType": "Single"},
                              seconds=max(1.0, float(timeout_sec)))
        latest = {}
        for m in msgs:
            legs = m.get("Legs") or []
            if legs:
                latest[legs[0].get("Symbol")] = m
        options = []
        for sym, m in sorted(latest.items(), key=lambda kv: (num((kv[1].get("Legs") or [{}])[0].get("StrikePrice")) or 0)):
            leg = m["Legs"][0]
            options.append({k: v for k, v in {
                "contract": {"symbol": symbol.lstrip("@"), "sec_type": "OPT", "ts_symbol": sym, "local_symbol": sym,
                             "expiry": want, "strike": num(leg.get("StrikePrice")),
                             "right": str(leg.get("OptionType") or "")[:1].upper() or None},
                "bid": num(m.get("Bid")), "ask": num(m.get("Ask")), "last": num(m.get("Last")),
                "implied_vol": num(m.get("ImpliedVolatility")), "delta": num(m.get("Delta")),
                "gamma": num(m.get("Gamma")), "vega": num(m.get("Vega")), "theta": num(m.get("Theta")),
                "theoretical_value": num(m.get("TheoreticalValue")),
                "open_interest": m.get("DailyOpenInterest"), "volume": m.get("Volume")}.items() if v is not None})
        und = SESSION.get(f"/v3/marketdata/quotes/{symbol}").get("Quotes") or [{}]
        return {"underlying": {"symbol": symbol, "last": num(und[0].get("Last")), "bid": num(und[0].get("Bid")),
                               "ask": num(und[0].get("Ask"))}, "expiry": want, "options": options[:60]}
    return await run(go, timeout=timeout_sec + 40)


async def option_calc(conn, contract: dict, underlying_price: float, volatility: float | None = None,
                      option_price: float | None = None) -> dict:
    raise ToolError(NO_API.format(what="option model; option_quotes carries TradeStation's greeks and "
                                       "theoretical value"))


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

def build(contract, action, quantity, order_type, limit_price, stop_price, trail_amount, trail_percent,
          tif, good_till, outside_rth):
    """(OrderRequest, symbol, note) for one order."""
    symbol, note = resolve(contract)
    c = contracts_for([symbol])[symbol]
    sec = c.get("sec_type") or "STK"
    if sec == "CONTFUT":
        raise ToolError(f"{symbol} is a continuous series; order the dated contract ({c.get('front') or 'its front month'})")
    if symbol.endswith("USD") and sec not in ("STK", "FUT", "OPT", "FOP"):
        raise ToolError("TradeStation does not trade crypto (data only)")
    position = 0.0 if sec in ("FUT", "FOP") else held(symbol)
    body = order_request(SESSION.account_for(sec), symbol, sec, action, quantity, order_type, limit_price,
                         stop_price, trail_amount, trail_percent, tif, good_till, outside_rth, position)
    return body, symbol, note


async def place_order(conn, contract: dict, action: str, quantity: float | None = None, order_type: str = "LMT",
                      limit_price: float | None = None, stop_price: float | None = None,
                      trail_amount: float | None = None, trail_percent: float | None = None,
                      trail_stop_price: float | None = None, limit_offset: float | None = None,
                      tif: str = "DAY", good_till: str = "", outside_rth: bool = False,
                      oca_group: str = "", order_ref: str = "", cash_quantity: float | None = None) -> dict:
    refuse_unsupported(trail_stop_price, limit_offset, oca_group, cash_quantity)

    def go():
        body, symbol, note = build(contract, action, quantity, order_type, limit_price, stop_price,
                                   trail_amount, trail_percent, tif, good_till, outside_rth)
        body["OrderConfirmID"] = confirm_id()
        ids = placed(SESSION.request("POST", "/v3/orderexecution/orders", body=body))
        for i in ids:
            BOOK.add(i, conn, order_ref)
        rows = orders_by_id(ids)
        if not rows:
            return {"order_id": oid(ids[0]), "perm_id": oid(ids[0]), "status": "Submitted",
                    "contract": contracts_for([symbol])[symbol],
                    "note": "placed; TradeStation has not listed it yet"}
        out = dicts(rows, conn.client_id)[0]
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
    refuse_unsupported(trail_stop_price, limit_offset, "", cash_quantity)

    def go():
        body, symbol, note = build(contract, action, quantity, order_type, limit_price, stop_price,
                                   trail_amount, trail_percent, tif, good_till, outside_rth)
        reply = SESSION.request("POST", "/v3/orderexecution/orderconfirm", body=body)
        errors = reply.get("Errors") or []
        if errors:
            raise ToolError("TradeStation refused the order: " +
                            "; ".join(f"{e.get('Error')}: {e.get('Message')}" for e in errors))
        conf = (reply.get("Confirmations") or [{}])[0]
        out = {"contract": contracts_for([symbol])[symbol], "status": "preview",
               "summary": conf.get("SummaryMessage"), "trade_action": body["TradeAction"],
               "estimated_price": num(conf.get("EstimatedPrice")), "estimated_cost": num(conf.get("EstimatedCost")),
               "commission": num(conf.get("EstimatedCommission")),
               "init_margin": {"after": conf.get("InitialMarginDisplay")} if conf.get("InitialMarginDisplay") else None,
               "note": note}
        return {k: v for k, v in out.items() if v is not None}
    return await run(go)


async def place_bracket_order(conn, contract: dict, action: str, quantity: float, take_profit: float,
                              stop_loss: float, entry_type: str = "LMT", limit_price: float | None = None,
                              stop_limit_price: float | None = None, tif: str = "DAY",
                              outside_rth: bool = False, order_ref: str = "") -> dict:
    """Entry plus a take-profit limit and a stop-loss, linked by TradeStation:
    the exits are sent when the entry fills (OSO) and one cancels the other
    (BRK), reduced together on a partial fill."""
    entry_type = str(entry_type).upper()
    if entry_type not in ("LMT", "MKT"):
        raise ToolError("entry_type must be LMT or MKT")
    action = str(action).upper()
    if action == "BUY" and not stop_loss < take_profit:
        raise ToolError("a long bracket needs stop_loss below take_profit")
    if action == "SELL" and not stop_loss > take_profit:
        raise ToolError("a short bracket needs stop_loss above take_profit")

    def go():
        entry, symbol, note = build(contract, action, quantity, entry_type, limit_price, None, None, None,
                                    tif, "", outside_rth)
        sec = contracts_for([symbol])[symbol].get("sec_type") or "STK"
        exit_side = "SELL" if action == "BUY" else "BUY"
        # The exits close what the entry opens: priced against the position
        # the entry leaves (its own quantity, on its own side).
        after = (held(symbol) if sec not in ("FUT", "FOP") else 0.0) + (quantity if action == "BUY" else -quantity)
        tp = order_request(entry["AccountID"], symbol, sec, exit_side, quantity, "LMT", limit_price=take_profit,
                           tif=tif, outside_rth=outside_rth, position=after)
        sl = order_request(entry["AccountID"], symbol, sec, exit_side, quantity,
                           "STP LMT" if stop_limit_price is not None else "STP",
                           limit_price=stop_limit_price, stop_price=stop_loss, tif=tif,
                           outside_rth=outside_rth, position=after)
        entry["OSOs"] = [{"Type": "BRK", "Orders": [tp, sl]}]
        entry["OrderConfirmID"] = confirm_id()
        ids = placed(SESSION.request("POST", "/v3/orderexecution/orders", body=entry))
        rows = orders_by_id(ids)
        by_id = {o["OrderID"]: o for o in rows}
        first = by_id.get(ids[0]) or (rows[0] if rows else None)
        children = [x.get("OrderID") for x in (first or {}).get("ConditionalOrders") or []]
        if children:
            for o in orders_by_id(children):
                by_id[o["OrderID"]] = o
        for i in set(ids) | set(children):
            BOOK.add(i, conn, order_ref)
        named = dicts(list(by_id.values()), conn.client_id)
        out = {"entry": next((d for d in named if str(d["order_id"]) == str(ids[0])), None)}
        for d in named:
            if str(d["order_id"]) == str(ids[0]):
                continue
            out["take_profit" if d.get("order_type") == "LMT" else "stop_loss"] = d
        if "take_profit" not in out or "stop_loss" not in out:
            out["note_exits"] = ("TradeStation sends the exits when the entry fills; open_orders lists them "
                                 "then")
        if note:
            out["note"] = note
        return {k: v for k, v in out.items() if v is not None}
    return await run(go)


def wait_for(order_id, test, seconds=8.0):
    deadline = time.time() + seconds
    rows = []
    while time.time() < deadline:
        rows = orders_by_id([order_id], attempts=1)
        if rows and test(rows[0]):
            return rows[0]
        time.sleep(0.4)
    return rows[0] if rows else None


async def modify_order(conn, order_id: int | None = None, perm_id: int | None = None,
                       quantity: float | None = None, limit_price: float | None = None,
                       stop_price: float | None = None, trail_amount: float | None = None,
                       trail_percent: float | None = None, tif: str = "") -> dict:
    """Change an open order placed through this broker: quantity,
    limit_price, stop_price, trail_amount, trail_percent (TradeStation
    cannot change an order's time in force)."""
    target = order_id if order_id is not None else perm_id
    if target is None:
        raise ToolError("give order_id or perm_id")
    if tif:
        raise ToolError("TradeStation cannot change an order's time in force; cancel it and place it again")
    body = {}
    if quantity is not None:
        body["Quantity"] = f"{float(quantity):g}"
    if limit_price is not None:
        body["LimitPrice"] = f"{float(limit_price):g}"
    if stop_price is not None:
        body["StopPrice"] = f"{float(stop_price):g}"
    if trail_amount is not None or trail_percent is not None:
        body["AdvancedOptions"] = {"TrailingStop": {"Amount": f"{float(trail_amount):g}"} if trail_amount is not None
                                   else {"Percent": f"{float(trail_percent):g}"}}
    if not body:
        raise ToolError("nothing to change: give quantity, limit_price, stop_price, trail_amount or trail_percent")

    def go():
        stored = mine_or_refuse(conn, target)
        reply = SESSION.request("PUT", f"/v3/orderexecution/orders/{target}", body=body)
        new_id = reply.get("OrderID") or str(target)
        if str(new_id) != str(target):
            BOOK.add(new_id, Conn(stored["role"], stored["client_id"], SESSION), stored["order_ref"])

        def applied(o):
            return all(num(o.get(k)) == num(v) for k, v in body.items() if k in ("LimitPrice", "StopPrice")) and \
                ("Quantity" not in body or num(((o.get("Legs") or [{}])[0]).get("QuantityOrdered")) == num(body["Quantity"]))
        row = wait_for(new_id, lambda o: applied(o) or done(o))
        if row is None:
            raise ToolError(f"TradeStation took the change ({reply.get('Message')}) but no longer lists order {new_id}")
        out = dicts([row], conn.client_id)[0]
        if not applied(row):
            raise ToolError(f"the change did not apply within 8 s; the order reads {out}")
        return out
    return await run(go)


async def cancel_order(conn, order_id: int | None = None, perm_id: int | None = None) -> dict:
    """Cancel an open order placed through this broker. Orders placed
    elsewhere on the account are refused, never cancelled."""
    target = order_id if order_id is not None else perm_id
    if target is None:
        raise ToolError("give order_id or perm_id")

    def go():
        mine_or_refuse(conn, target)
        SESSION.request("DELETE", f"/v3/orderexecution/orders/{target}")
        row = wait_for(target, done)
        if row is None:
            raise ToolError(f"cancel sent; TradeStation no longer lists order {target}")
        return dicts([row], conn.client_id)[0]
    return await run(go)


async def cancel_my_orders(conn) -> list:
    """Cancel every open order this role placed. Orders placed by others are
    left alone."""
    def go():
        mine = [o for o in all_orders() if not done(o)
                and (BOOK.get(o["OrderID"]) or {}).get("client_id") == conn.client_id]
        for o in mine:
            SESSION.request("DELETE", f"/v3/orderexecution/orders/{o['OrderID']}")
        rows = [wait_for(o["OrderID"], done) or o for o in mine]
        return dicts(rows, conn.client_id)
    return await run(go)


async def open_orders(conn, all_clients: bool = True) -> list:
    """Open orders. all_clients = true lists every open order on the
    accounts (each marked mine true/false); false lists only this role's."""
    def go():
        rows = [o for o in all_orders() if not done(o)]
        if not all_clients:
            rows = [o for o in rows if (BOOK.get(o["OrderID"]) or {}).get("client_id") == conn.client_id]
        return dicts(rows, conn.client_id)
    return await run(go)


async def completed_orders(conn, api_only: bool = False, limit: int = 100) -> list:
    """Today's filled, cancelled and rejected orders (api_only: only those
    placed through this broker)."""
    def go():
        rows = [o for o in all_orders() if done(o)]
        if api_only:
            rows = [o for o in rows if BOOK.get(o["OrderID"])]
        rows.sort(key=lambda o: o.get("ClosedDateTime") or "")
        return dicts(rows[-max(1, int(limit)):], conn.client_id)
    return await run(go)


async def get_order(conn, order_id: int | str | None = None, perm_id: int | str | None = None) -> dict:
    """One order by its id, whatever its status: today's and open orders,
    then TradeStation's order history (90 days)."""
    target = perm_id if perm_id is not None else order_id
    if target is None:
        raise ToolError("give order_id or perm_id")
    target = str(target)

    def go():
        rows = orders_by_id([target], attempts=1)
        if not rows:
            since = (dt.datetime.now(UTC) - dt.timedelta(days=89)).strftime("%Y-%m-%d")
            history = SESSION.get(f"/v3/brokerage/accounts/{','.join(SESSION.account_ids())}/historicalorders",
                                  {"since": since}).get("Orders") or []
            rows = [o for o in history if str(o.get("OrderID")) == target]
        if not rows:
            raise ToolError(f"TradeStation lists no order {target} in the last 90 days")
        return dicts(rows[:1], conn.client_id)[0]
    return await run(go)


async def executions(conn, symbol: str = "", sec_type: str = "", since: str = "", mine_only: bool = False) -> list:
    """Fills on the accounts with commission and realized P&L (net of both
    sides' commissions): today's by default, or since "YYYYMMDD HH:MM:SS"
    (up to 35 days kept). A fill is an order's filled quantity at its
    average price, recorded once the order is done."""
    def go():
        FILLS.sync()
        start = parse_since(since) if since else dt.datetime.now(UTC).replace(hour=0, minute=0, second=0,
                                                                              microsecond=0)
        rows = []
        for r in FILLS.state["fills"]:
            c = r.get("contract") or {}
            if (r.get("time") or "") < start.isoformat():
                continue
            if symbol and symbol.upper() not in (str(c.get("symbol") or "").upper(), str(c.get("ts_symbol") or "").upper()):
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
    """Close (or reduce) an account position in one contract: sells a long,
    buys back a short. This role's own open orders on it are cancelled first
    so a resting stop or target cannot fill on top of the close; others'
    are listed, never cancelled."""
    def go():
        symbol, _ = resolve(contract)
        position = held(symbol)
        if not position:
            raise ToolError(f"no position in {symbol}")
        qty = abs(position) if quantity is None else min(float(quantity), abs(position))
        if qty <= 0:
            raise ToolError("quantity must be positive")
        # Built, and so checked, before anything is cancelled: a refusal
        # after the cancels would leave the position without its stop.
        c = contracts_for([symbol])[symbol]
        sec = c.get("sec_type") or "STK"
        body = order_request(SESSION.account_for(sec), symbol, sec, "SELL" if position > 0 else "BUY", qty,
                             order_type, limit_price=limit_price, tif=tif, outside_rth=outside_rth,
                             position=position)
        body["OrderConfirmID"] = confirm_id()
        working = [o for o in all_orders() if not done(o) and order_symbol(o) == symbol]
        mine = [o for o in working if (BOOK.get(o["OrderID"]) or {}).get("client_id") == conn.client_id]
        others = [o for o in working if o not in mine]
        for o in mine:
            SESSION.request("DELETE", f"/v3/orderexecution/orders/{o['OrderID']}")
        for o in mine:
            wait_for(o["OrderID"], done)
        ids = placed(SESSION.request("POST", "/v3/orderexecution/orders", body=body))
        for i in ids:
            BOOK.add(i, conn, "")
        rows = orders_by_id(ids)
        out = {"position_before": position,
               "close_order": dicts(rows, conn.client_id)[0] if rows else {"order_id": oid(ids[0]), "status": "Submitted"},
               "cancelled_own_orders": [oid(o["OrderID"]) for o in mine]}
        if others:
            out["other_clients_open_orders"] = dicts(others, conn.client_id)
        return out
    return await run(go)


async def exercise_option(conn, contract: dict, quantity: int, lapse: bool = False,
                          override: bool = False) -> dict:
    raise ToolError(NO_API.format(what="option exercise request; exercise through TradeStation itself"))


TOOLS = {f.__name__: f for f in (
    status, account, positions, search_symbols, contract_details, market_status,
    get_market_schedule, quote, depth, bars, option_chain, option_quotes, option_calc, scanner,
    news, news_article, place_order, preview_order, place_bracket_order, modify_order,
    cancel_order, cancel_my_orders, open_orders, completed_orders, get_order, executions, close_position,
    exercise_option)}


# ── the backend the daemon loads ─────────────────────────────────────

class Backend:
    """TradeStation for the daemon: one signed-in session for every role,
    and the order stream that reports status changes and fills."""

    name = "tradestation"

    def __init__(self, cfg, state_dir, emit):
        global SESSION, BOOK, FILLS
        environment = str(cfg.get("environment") or "").lower()
        if environment not in BASE_URLS:
            raise ValueError(f"broker.toml [tradestation] environment must be one of {sorted(BASE_URLS)}")
        roles = dict(cfg.get("roles") or {})
        if "trader" not in roles:
            raise ValueError("broker.toml [tradestation.roles] needs trader = <number>")
        self.state_dir = os.path.join(state_dir, "tradestation")
        os.makedirs(self.state_dir, exist_ok=True)
        client_id, client_secret = load_keys()
        SESSION = Session(BASE_URLS[environment], Tokens(self.state_dir, client_id, client_secret),
                          cfg.get("accounts") or [])
        BOOK = OrderBook(os.path.join(self.state_dir, "orders.json"))
        FILLS = FillLedger(os.path.join(self.state_dir, "fills.json"))
        self.emit = emit
        self.conns = {role: Conn(role, int(cid), SESSION) for role, cid in roles.items()}
        self.stopping = threading.Event()
        self.streamer = None

    def start(self, timeout=30):
        """Sign in and read the accounts; a failure is logged and the order
        stream keeps retrying in the background."""
        try:
            SESSION.load_accounts()
            self.emit("connection", {"role": "all", "connection": "tradestation", "state": "up"})
        except Exception as exc:
            log.error("TradeStation not ready yet (%s); retrying in the background", exc)
        self.streamer = threading.Thread(target=self.watch_orders, name="tradestation-orders", daemon=True)
        self.streamer.start()

    def stop(self):
        self.stopping.set()

    def watch_orders(self):
        """Follow the order stream: every status change is an order_status
        event, and an order that finishes with a fill is synced into the
        fill ledger and reported as a fill. The stream reconnects after
        GoAway, an error or a drop."""
        backoff = 1.0
        last = {}
        while not self.stopping.is_set():
            try:
                ids = ",".join(SESSION.account_ids())
                token = SESSION.tokens.access_token()
                with SESSION.http.get(f"{SESSION.base}/v3/brokerage/stream/accounts/{ids}/orders", stream=True,
                                      timeout=(10, 60), headers={"Authorization": f"Bearer {token}"}) as resp:
                    if resp.status_code >= 400:
                        raise ToolError(f"order stream {resp.status_code}: {resp.text[:200]}")
                    SESSION.mark(True)
                    backoff = 1.0
                    for line in resp.iter_lines(decode_unicode=True):
                        if self.stopping.is_set():
                            return
                        if not line:
                            continue
                        msg = json.loads(line)
                        if msg.get("StreamStatus") == "GoAway" or "Error" in msg:
                            break
                        if "OrderID" not in msg:
                            continue
                        state = (msg.get("Status"), ((msg.get("Legs") or [{}])[0]).get("ExecQuantity"))
                        if last.get(msg["OrderID"]) == state:
                            continue
                        last[msg["OrderID"]] = state
                        self.emit("order_status", {"role": "all", "connection": "tradestation",
                                                   "order": dicts([msg])[0]})
                        if done(msg) and (num(state[1]) or 0) > 0:
                            for row in FILLS.sync():
                                self.emit("fill", {"role": "all", "connection": "tradestation", **row})
            except Exception as exc:
                SESSION.mark(False, f"order stream: {exc}")
                log.warning("TradeStation order stream: %s; reconnecting in %.0f s", exc, backoff)
                self.stopping.wait(backoff)
                backoff = min(backoff * 2, 60.0)

    def connection(self, role):
        try:
            return self.conns[role]
        except KeyError:
            raise ToolError(f"unknown role {role!r}; broker.toml [tradestation.roles] has {sorted(self.conns)}")

    def by_client(self, client_id):
        return next((c for c in self.conns.values() if c.client_id == int(client_id)), None)

    async def call_tool(self, role, tool, args, client_id=None):
        """Run a tool as the role, or as the role whose number placed the
        order (an order is modified or cancelled as the role that placed it)."""
        fn = TOOLS[tool]
        conn = self.by_client(client_id) if client_id is not None else None
        return await fn(conn or self.connection(role), **args)

    def identify(self, d):
        """(native id, canonical fields) for a contract dict, else None."""
        if isinstance(d, dict) and d.get("ts_symbol") and d.get("sec_type"):
            return str(d["ts_symbol"]), {k: d.get(k) for k in CANONICAL_KEYS}
        return None

    def native_spec(self, instrument, native_id):
        """This backend's spec for one of the broker's instruments: its
        TradeStation symbol when mapped, else the canonical fields (a futures
        root resolves to the front month)."""
        if native_id:
            return {"ts_symbol": native_id}
        return {k: instrument[k] for k in ("symbol", "sec_type", "expiry", "strike", "right") if instrument.get(k)}

    def order_identity(self, d):
        """(perm_id, order_id, client_id) for an order dict, else None."""
        if isinstance(d, dict) and d.get("perm_id") and "status" in d and "action" in d:
            return str(d["perm_id"]), d.get("order_id"), d.get("client_id")
        return None

    def account_ids(self):
        return [a["AccountID"] for a in SESSION.accounts if a.get("AccountID")]

    def health(self):
        return {role: {"client_id": c.client_id, "healthy": SESSION.healthy, "reconnects": SESSION.reconnects,
                       "connected_at": SESSION.connected_at, "error": SESSION.error}
                for role, c in self.conns.items()}
