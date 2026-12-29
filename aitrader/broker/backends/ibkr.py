"""The IBKR backend of the broker daemon: an Interactive Brokers account
through the local IB Gateway. Stocks, futures, options, futures options, forex,
crypto and combos. Ported from ibkr_mcp 0.2.0; the tool bodies are unchanged
except that each runs on the connection it is handed (one per role, fixed
client ids from broker.toml) instead of a module-wide leased one.

What this backend shares with anything else on the same Gateway login:
  - The ACCOUNT. Positions, cash and margin are account-wide; other programs
    trading the account see these positions and this backend sees theirs.
    Orders are per client id: a connection can modify and cancel only the
    orders placed on it, and it never sends a global cancel. The daemon
    routes a modify or cancel by perm_id to the connection that placed the
    order when it holds that connection.
  - The login's MARKET DATA allowance: about 100 quote lines, 3 depth books, 5
    tick-by-tick streams, and about 60 historical requests per 10 minutes.
    Quotes and depth here are taken and released within seconds and never
    left streaming, but a request made while another program holds every
    depth book is refused (error 309).
"""

import asyncio
import copy
import datetime as dt
import json
import logging
import math
import os
import time
import weakref
from zoneinfo import ZoneInfo

from ib_async import (ComboLeg, Contract, ExecutionFilter, Order, RequestError,
                      ScannerSubscription, TagValue)
from ib_async.order import OrderStatus

from aitrader import __version__
from aitrader.broker import BrokerError as ToolError
from aitrader.broker.backends import session_hours
from aitrader.broker.tools import CHANGES_ACCOUNT
from aitrader.broker.backends.ibkr_connection import ClientIdInUse, IBKRConnection
from aitrader.broker.backends.ibkr_contracts import (DEFAULT_EXCHANGE, SpecError, cache_until, clean,
                                                     contract_dict, last_trade_at, to_contract)

log = logging.getLogger("aitrader.broker.ibkr")

# The [ibkr] section of broker.toml (see Backend), plus state_dir.
CFG = {}
# The trader's connection: stock-bracket plans live under its client id.
BRACKET_CONN = None

DATA_TYPES = {1: "live", 2: "frozen", 3: "delayed", 4: "delayed-frozen"}
LIVE_STATES = (OrderStatus.PendingSubmit, OrderStatus.ApiPending)
# What submit() waits through for IBKR's answer. ib_async marks an order
# ValidationError on a warning such as 2109 ("Outside Regular Trading Hours is
# ignored ... PlaceOrder is now being processed"), before IBKR's own status
# and the perm_id arrive: returning there reported a filled order as unplaced.
AWAITING = LIVE_STATES + (OrderStatus.ValidationError,)
WORKING =("PreSubmitted", "Submitted", "PendingSubmit", "ApiPending", "PendingCancel")
# Codes that end a market-data request for one contract.
DATA_ERRORS = {200, 354, 10089, 10090, 10091, 10168, 10186, 10197, 309, 101, 316, 317, 322}
ORDER_REF = "aitrader"
RESOLVE_TTL_SEC = 3600
RESOLVED = {}


def set_data_type(ib):
    ib.reqMarketDataType(CFG["market_data_type"])


# ── plumbing ─────────────────────────────────────────────────────────

async def ensure_connected(conn):
    if conn.healthy and conn.alive():
        return
    # The supervisor is reconnecting (a Gateway restart); give it time.
    for _ in range(60):
        if conn.healthy:
            return
        await asyncio.sleep(0.5)
    raise ToolError("the Gateway connection is down and has not come back within 30 s "
                    f"({CFG['host']}:{CFG['port']}, client id {conn.client_id})")


async def call(conn, fn, timeout=60):
    """fn(ib) on the connection's loop; its result. IBKR errors become ToolError."""
    await ensure_connected(conn)
    try:
        return await asyncio.wait_for(asyncio.wrap_future(conn.submit(fn)), timeout)
    except ToolError:
        raise
    except RequestError as exc:
        raise ToolError(f"IBKR error {exc.code}: {exc.message}")
    except SpecError as exc:
        raise ToolError(str(exc))
    except asyncio.TimeoutError:
        raise ToolError(f"IBKR did not answer within {timeout:.0f} s")
    except ConnectionError as exc:
        raise ToolError(f"Gateway connection: {exc}")


def num(x, digits=None):
    x = clean(x)
    if x is None or isinstance(x, bool):
        return x
    if isinstance(x, float) and digits is not None:
        return round(x, digits)
    return x


def account_id(ib):
    accounts = [a for a in ib.managedAccounts() if a]
    return accounts[0] if accounts else ""


def iso(t):
    if t is None:
        return None
    if isinstance(t, dt.datetime):
        return t.isoformat()
    return str(t)


class ErrorTrap:
    """Collects IBKR errors per request id / contract while a request runs."""

    def __init__(self, ib):
        self.ib = ib
        self.by_con = {}
        self.by_req = {}

    def __enter__(self):
        self.ib.errorEvent += self.on_error
        return self

    def __exit__(self, *exc):
        self.ib.errorEvent -= self.on_error

    def on_error(self, req_id, code, text, contract):
        if 2100 <= code < 2200 or code in (2104, 2106, 2158, 10167):
            return
        entry = {"code": code, "message": text}
        self.by_req.setdefault(req_id, []).append(entry)
        if contract is not None and contract.conId:
            self.by_con.setdefault(contract.conId, []).append(entry)


# ── contract resolution ──────────────────────────────────────────────

def detail_sort_key(d):
    c = d.contract
    return (c.lastTradeDateOrContractMonth or "", c.strike or 0, c.right or "")


def still_trading(d, now):
    """True when a contract's last trade, in its exchange's zone, is still
    ahead. A contract with no last trade date is not taken as trading."""
    at = last_trade_at(d.contract.lastTradeDateOrContractMonth or d.realExpirationDate,
                       d.lastTradeTime, d.timeZoneId)
    return at is not None and at > now


async def resolve(ib, spec):
    """(Contract, note) for a spec: exactly one tradeable contract, or a
    ToolError listing the candidates."""
    if isinstance(spec, dict) and str(spec.get("sec_type", "")).upper() == "BAG":
        return await resolve_bag(ib, spec), None
    key = repr(sorted(spec.items())) if isinstance(spec, dict) else repr(spec)
    hit = RESOLVED.get(key)
    if hit and time.time() < hit[2]:
        return hit[0], hit[1]
    c = to_contract(spec)
    try:
        details = await ib.reqContractDetailsAsync(c)
    except RequestError as exc:
        raise ToolError(f"no contract for {contract_dict(c)}: IBKR {exc.code} {exc.message}")
    if not details:
        raise ToolError(f"no contract matches {contract_dict(c)}")
    note = None
    if len(details) > 1 and c.secType == "FUT" and not c.lastTradeDateOrContractMonth:
        live = sorted((d for d in details if still_trading(d, time.time())), key=detail_sort_key)
        if live:
            details = [live[0]]
            note = (f"no expiry given: front month {live[0].contract.localSymbol} "
                    f"({live[0].contract.lastTradeDateOrContractMonth}) chosen of {len(live)}")
    if len(details) > 1 and c.secType in ("STK", "") and not c.primaryExchange:
        usd = [d for d in details if d.contract.currency == (c.currency or "USD")]
        if len(usd) == 1:
            details = usd
    if len(details) > 1:
        shown = [contract_dict(d.contract) for d in sorted(details, key=detail_sort_key)[:20]]
        raise ToolError(f"{len(details)} contracts match; name one by con_id or add fields "
                        f"(expiry, strike, right, exchange, trading_class, primary_exchange). "
                        f"Candidates: {shown}")
    contract = details[0].contract
    if c.secType in ("STK", "OPT") and not (isinstance(spec, dict) and spec.get("exchange")):
        contract.exchange = "SMART"
    if c.secType == "CONTFUT" or (isinstance(spec, dict) and spec.get("sec_type", "").upper() == "CONTFUT"):
        contract.secType = "CONTFUT"
    dates = [x[:8] for x in (details[0].realExpirationDate, contract.lastTradeDateOrContractMonth)
             if x and len(x) >= 8]
    until = cache_until(min(dates) if dates else "", time.time(), RESOLVE_TTL_SEC)
    if until > time.time():
        RESOLVED[key] = (contract, note, until)
    else:
        RESOLVED.pop(key, None)
    return contract, note


async def resolve_bag(ib, spec):
    legs = spec.get("legs") or []
    resolved = []
    for leg in legs:
        leg_spec = leg.get("contract") or {k: v for k, v in leg.items()
                                           if k not in ("ratio", "action")}
        lc, _ = await resolve(ib, leg_spec)
        resolved.append({"con_id": lc.conId, "ratio": int(leg.get("ratio", 1)),
                         "action": str(leg.get("action", "BUY")).upper(),
                         "exchange": leg.get("exchange") or ("SMART" if lc.secType in ("STK", "OPT")
                                                             else lc.exchange)})
    bag = dict(spec)
    bag["legs"] = resolved
    if not bag.get("exchange"):
        bag["exchange"] = resolved[0]["exchange"] if resolved else "SMART"
    if not bag.get("currency"):
        bag["currency"] = "USD"
    return to_contract(bag)


# ── market data helpers ──────────────────────────────────────────────

def generic_ticks(c):
    if c.secType in ("OPT", "FOP"):
        return "101,106"
    if c.secType in ("FUT", "CONTFUT"):
        return "588"
    return ""


def ticker_ready(t):
    have_quote = clean(t.bid) is not None and clean(t.ask) is not None
    have_last = clean(t.last) is not None or clean(t.close) is not None
    if not (have_quote or have_last):
        return False
    if t.contract.secType in ("OPT", "FOP") and t.modelGreeks is None:
        return False
    return True


def ticker_whole(t):
    """Whether everything a quote is asked for has come: for what trades on an
    exchange, its last price and volume too."""
    if t.contract.secType not in ("STK", "FUT", "CONTFUT"):
        return ticker_ready(t)
    return all(clean(x) is not None for x in (t.bid, t.ask, t.last, t.volume, t.close))


def price(x, c):
    """IBKR sends -1 for "no bid / no ask" (an index has neither). Only a
    combo's net price can really be negative."""
    x = num(x)
    return None if x == -1 and c.secType != "BAG" else x


def ticker_dict(t, errors):
    c = t.contract
    d = {"contract": contract_dict(c),
         "data": DATA_TYPES.get(t.marketDataType, t.marketDataType),
         "bid": price(t.bid, c), "bid_size": num(t.bidSize), "ask": price(t.ask, c), "ask_size": num(t.askSize),
         "last": price(t.last, c), "last_size": num(t.lastSize), "open": num(t.open), "high": num(t.high),
         "low": num(t.low), "prior_close": num(t.close),
         "volume": None if clean(t.volume) is None else round(t.volume),
         "halted": None if clean(t.halted) is None else bool(t.halted), "time": iso(t.time)}
    if c.secType in ("FUT", "CONTFUT"):
        d["open_interest"] = num(t.futuresOpenInterest)
    if c.secType in ("OPT", "FOP"):
        g = t.modelGreeks
        d["implied_vol"] = num(t.impliedVolatility, 6)
        oi = t.callOpenInterest if c.right == "C" else t.putOpenInterest
        d["open_interest"] = num(oi)
        if g is not None:
            d["greeks"] = {"iv": num(g.impliedVol, 6), "delta": num(g.delta, 6), "gamma": num(g.gamma, 6),
                           "vega": num(g.vega, 6), "theta": num(g.theta, 6),
                           "model_price": num(g.optPrice, 6), "underlying": num(g.undPrice, 6)}
    if errors:
        d["errors"] = errors
    return {k: v for k, v in d.items() if v is not None}


#: How long a quote waits, once every contract has some price, for the rest
#: of its first ticks: the bid comes before the last and the volume. Of 40
#: stocks asked again, 18 to 27 had both when the first price ended the wait
#: (2026-12-18). One that has not traded never has them.
WHOLE_SEC = 1.0


def subscribe(ib, c, ticks):
    """A market data subscription whose Ticker holds nothing yet. ib_async
    keeps a Ticker per contract after its cancel, prices and all, and hands it
    to the next request: JUNS was quoted at 08:45 with its price of 08:37,
    marked live, in 1 ms (2026-12-18)."""
    ib.wrapper.tickers.pop(hash(c), None)
    return ib.reqMktData(c, ticks, False, False)


async def sample(ib, contracts, timeout):
    """One pass: subscribe all, wait until each has a price (and greeks for an
    option) or an error, or timeout; cancel all. [(ticker, errors)]. A
    contract this connection holds a subscription to (watch) is read from
    that subscription and never cancelled here."""
    held = WATCHES.get(ib.client.clientId) or {}
    with ErrorTrap(ib) as trap:
        tickers, fresh = [], []
        for c in contracts:
            watched = held.get(c.conId)
            if watched is not None and watched["ticker"] is not None:
                tickers.append(watched["ticker"])
                continue
            t = subscribe(ib, c, generic_ticks(c))
            # This call's alone: another request for the contract meanwhile
            # gets a Ticker of its own, and each cancels its own line.
            ib.wrapper.tickers.pop(hash(c), None)
            tickers.append(t)
            fresh.append(t)
        deadline = time.time() + timeout
        while time.time() < deadline:
            pending = [t for t in tickers
                       if not ticker_ready(t)
                       and not any(e["code"] in DATA_ERRORS for e in trap.by_con.get(t.contract.conId, []))]
            if not pending:
                break
            await asyncio.sleep(0.1)
        deadline = min(deadline, time.time() + WHOLE_SEC)
        while time.time() < deadline and any(ticker_ready(t) and not ticker_whole(t) for t in fresh):
            await asyncio.sleep(0.05)
        out = [(t, trap.by_con.get(t.contract.conId)) for t in tickers]
    for t in fresh:
        try:
            line = ib.wrapper.endTicker(t, "mktData")
            if line:
                ib.client.cancelMktData(line)
        except Exception:
            pass
    return out


async def snapshot(ib, contracts, timeout):
    """Quotes for contracts. The login's ~100 quote lines are shared with
    every other program on it; a contract refused for want of a line (101)
    is asked again on its own once this call's other lines are released."""
    results = await sample(ib, contracts, timeout)
    for i, (t, errors) in enumerate(results):
        if errors and any(e["code"] == 101 for e in errors):
            [results[i]] = await sample(ib, [t.contract], timeout)
    out = []
    for t, errors in results:
        d = ticker_dict(t, errors)
        if not ticker_ready(t) and not errors:
            d["note"] = f"no price arrived within {timeout:g} s"
        out.append(d)
    return out


# ── held subscriptions: the daemon's push stream ─────────────────────
#
# quote() takes a line and gives it back within seconds. A watch keeps the
# line and pushes every update as a `tick` event, for a consumer that must
# react to a price rather than ask for one. Each counts against the login's
# quote lines for as long as it is held.

# client id -> {con_id: {"contract": Contract, "ticker": Ticker or None}}
WATCHES = {}


def watch_ticks(c):
    """Generic ticks for a held subscription: quote()'s, plus 233 (RTVolume),
    which carries IBKR's own VWAP for the day. Options take no RTVolume."""
    base = generic_ticks(c)
    if c.secType in ("OPT", "FOP", "BAG", "IND"):
        return base
    return f"{base},233" if base else "233"


def tick_dict(t):
    """One update of a held subscription. Facts as IBKR publishes them; the
    daemon adds its own receipt time, because Ticker.time is not an exchange
    time and an idle contract is not a stale one."""
    c = t.contract
    d = {"native_id": str(c.conId), "data": DATA_TYPES.get(t.marketDataType, t.marketDataType),
         "bid": price(t.bid, c), "bid_size": num(t.bidSize), "ask": price(t.ask, c), "ask_size": num(t.askSize),
         "last": price(t.last, c), "last_size": num(t.lastSize), "high": num(t.high), "low": num(t.low),
         "prior_close": num(t.close), "vwap": num(t.vwap),
         "volume": None if clean(t.volume) is None else round(t.volume),
         "halted": None if clean(t.halted) is None else bool(t.halted)}
    return {k: v for k, v in d.items() if v is not None}


def hold(ib, entry):
    """Subscribe one watched contract on this IB(); its Ticker is kept."""
    entry["ticker"] = subscribe(ib, entry["contract"], watch_ticks(entry["contract"]))


async def watch(conn, specs):
    """Hold a subscription to each contract spec on this connection. Per
    spec: {"native_id", "contract"}, or {"error"} for one IBKR cannot
    resolve. A contract already held is answered without a second line."""
    async def go(ib):
        held = WATCHES.setdefault(conn.client_id, {})
        out = []
        for spec in specs:
            try:
                c, _ = await resolve(ib, spec)
            except (ToolError, SpecError) as exc:
                out.append({"error": str(exc)})
                continue
            if c.conId not in held:
                # A copy: quote() cancels by contract object, and resolve()
                # hands the same object to every caller.
                held[c.conId] = {"contract": copy.copy(c), "ticker": None}
                hold(ib, held[c.conId])
            out.append({"native_id": str(c.conId), "contract": contract_dict(c)})
        return out
    return await call(conn, go)


async def unwatch(conn, native_ids):
    """Give back the lines of these contracts."""
    async def go(ib):
        held = WATCHES.get(conn.client_id) or {}
        for nid in native_ids:
            entry = held.pop(int(nid), None)
            if entry is not None:
                try:
                    ib.cancelMktData(entry["contract"])
                except Exception:
                    pass
        return len(held)
    return await call(conn, go)


# ── order helpers ────────────────────────────────────────────────────

def trade_dict(trade, mine_id=None, errors=None):
    o, s, c = trade.order, trade.orderStatus, trade.contract
    ot = o.orderType or ""
    stop_like = ot.startswith(("STP", "MIT", "LIT")) or ot in ("REL",)
    trail = ot.startswith("TRAIL")
    # Completed orders come back with client id 0 and order id 0 (IBKR does not
    # say who placed them) and their fill in the order, not the status.
    known_client = bool(o.clientId)
    d = {"order_id": o.orderId or None, "perm_id": o.permId or s.permId or None,
         "client_id": o.clientId if known_client else None,
         "contract": contract_dict(c), "action": o.action, "quantity": num(o.totalQuantity),
         "cash_quantity": num(o.cashQty),
         "order_type": ot, "limit_price": num(o.lmtPrice) if ot not in ("MKT", "STP", "MIT", "TRAIL") else None,
         "stop_price": num(o.auxPrice) if stop_like else None,
         "trail_amount": num(o.auxPrice) if trail and not clean(o.trailingPercent) else None,
         "trail_percent": num(o.trailingPercent) if trail else None,
         "trail_stop_price": num(o.trailStopPrice) if trail else None,
         "tif": o.tif, "good_till": o.goodTillDate or None, "outside_rth": o.outsideRth or None,
         "parent_id": o.parentId or None, "oca_group": o.ocaGroup or None, "order_ref": o.orderRef or None,
         "status": s.status, "filled": num(s.filled) or num(o.filledQuantity) or 0.0,
         "remaining": num(s.remaining), "avg_fill_price": num(s.avgFillPrice) or None}
    if mine_id is not None and known_client:
        d["mine"] = o.clientId == mine_id
    messages = [f"{e['code']}: {e['message']}" for e in (errors or [])]
    messages += [f"{e.errorCode}: {e.message}" for e in trade.log
                 if e.errorCode and f"{e.errorCode}: " not in " ".join(messages)]
    if messages:
        d["messages"] = messages[-5:]
    if trade.fills:
        d["fills"] = [{"time": iso(f.execution.time), "shares": num(f.execution.shares),
                       "price": num(f.execution.price), "exchange": f.execution.exchange,
                       "commission": num(f.commissionReport.commission) if f.commissionReport else None}
                      for f in trade.fills[-20:]]
    return {k: v for k, v in d.items() if v is not None}


def build_order(action, quantity, order_type, limit_price=None, stop_price=None, trail_amount=None,
                trail_percent=None, trail_stop_price=None, limit_offset=None, tif="DAY",
                good_till=None, outside_rth=False, order_ref=None, oca_group=None, cash_quantity=None):
    action = str(action).upper()
    if action not in ("BUY", "SELL"):
        raise ToolError(f"action must be BUY or SELL, got {action!r}")
    # An order is sized in units (quantity) or, where IBKR asks for it (a
    # crypto market buy: error 10289), in cash to spend (cash_quantity).
    if cash_quantity is not None:
        if float(cash_quantity) <= 0:
            raise ToolError("cash_quantity must be positive")
        if quantity is not None:
            raise ToolError("give quantity or cash_quantity, not both")
    elif quantity is None or float(quantity) <= 0:
        raise ToolError("quantity must be positive (or give cash_quantity)")
    ot = str(order_type).upper().replace("_", " ")
    needs_limit = ot in ("LMT", "STP LMT", "LIT", "LOC")
    needs_stop = ot in ("STP", "STP LMT", "MIT", "LIT")
    if needs_limit and limit_price is None:
        raise ToolError(f"{ot} needs limit_price")
    if needs_stop and stop_price is None:
        raise ToolError(f"{ot} needs stop_price (the trigger)")
    if ot in ("TRAIL", "TRAIL LIMIT") and trail_amount is None and trail_percent is None:
        raise ToolError(f"{ot} needs trail_amount or trail_percent")
    if ot == "TRAIL LIMIT" and limit_offset is None and limit_price is None:
        raise ToolError("TRAIL LIMIT needs limit_offset (or limit_price)")
    o = Order(action=action, totalQuantity=float(quantity or 0), orderType=ot,
              tif=str(tif or "DAY").upper(), outsideRth=bool(outside_rth),
              orderRef=order_ref or ORDER_REF)
    if cash_quantity is not None:
        o.cashQty = float(cash_quantity)
    if limit_price is not None:
        o.lmtPrice = float(limit_price)
    if stop_price is not None:
        o.auxPrice = float(stop_price)
    if trail_amount is not None:
        o.auxPrice = float(trail_amount)
    if trail_percent is not None:
        o.trailingPercent = float(trail_percent)
    if trail_stop_price is not None:
        o.trailStopPrice = float(trail_stop_price)
    if limit_offset is not None:
        o.lmtPriceOffset = float(limit_offset)
    if good_till:
        o.goodTillDate = str(good_till)
        if o.tif == "DAY":
            o.tif = "GTD"
    if oca_group:
        o.ocaGroup = str(oca_group)
        o.ocaType = 1
    return o


DEAD = ("Cancelled", "ApiCancelled", "Inactive")
# Notices IBKR sends with an accepted order; not reasons for a rejection.
NOTICES = {10349, 399, 404, 2109, 2161}


async def submit(ib, pairs, wait=8):
    """Place [(contract, order)]; wait until IBKR has answered each. Returns
    (trades, {order_id: [errors]}). The errors come from the error stream, not
    trade.log: IBKR sends a rejection's reason (201 ...) after the Inactive
    status, and ib_async logs nothing to a trade it already counts as done."""
    with ErrorTrap(ib) as trap:
        trades = [ib.placeOrder(c, o) for c, o in pairs]
        deadline = time.time() + wait
        while time.time() < deadline:
            if all(t.orderStatus.status not in AWAITING for t in trades):
                break
            await asyncio.sleep(0.1)
        if any(t.orderStatus.status in DEAD for t in trades):
            await asyncio.sleep(1.0)
    return trades, {t.order.orderId: trap.by_req.get(t.order.orderId, []) for t in trades}


def rejection(trade, errors):
    """IBKR's reason when it refused the order, else None."""
    reasons = [e for e in errors if e["code"] not in NOTICES]
    if trade.orderStatus.status in DEAD or (reasons and trade.orderStatus.status in LIVE_STATES):
        if reasons:
            return "; ".join(f"{e['code']}: {e['message']}" for e in reasons[-3:])
        return f"order {trade.orderStatus.status} with no reason given by IBKR"
    return None


# One lock for each IB(): a reconnect is a fresh one, with no request running.
ASKING = weakref.WeakKeyDictionary()
# IBKR lists the open orders in about a second. A request never answered must not
# hold up the next one, and a change waits for its echo (8 s), for a request
# already running and for its own inside call()'s 60 s.
ALL_ORDERS_SEC = 20
# What ib_async copies from IBKR's echo of an order it already holds. Any other
# field keeps what was set here, and says nothing about IBKR.
ECHOED = {"totalQuantity", "lmtPrice", "auxPrice"}


async def all_open_orders(ib):
    """Every client's open orders as IBKR lists them now, each once.

    One request at a time: ib_async keeps one open-orders answer per
    connection, so a second request sent while one is running takes that one's
    answer, and the first never ends. An order is in an answer twice when an
    echo of it arrives meanwhile: ib_async adds the echo to the answer."""
    async with ASKING.setdefault(ib, asyncio.Lock()):
        try:
            trades = await asyncio.wait_for(ib.reqAllOpenOrdersAsync(), ALL_ORDERS_SEC)
        except asyncio.TimeoutError:
            raise ToolError(f"IBKR did not list the open orders within {ALL_ORDERS_SEC:g} s")
    return list({id(t): t for t in trades}.values())


async def find_order(ib, conn, order_id=None, perm_id=None):
    """(trade, None) for an open order this server placed, or (None, reason)."""
    if order_id is None and perm_id is None:
        raise ToolError("give order_id or perm_id")
    mine = conn.client_id
    for t in ib.openTrades():
        if (order_id is not None and t.order.orderId == int(order_id) and t.order.clientId == mine) or \
                (perm_id is not None and t.order.permId == int(perm_id)):
            if t.order.clientId != mine:
                return None, (f"order perm_id {t.order.permId} belongs to client id {t.order.clientId}; "
                              f"this server is client id {mine} and IBKR lets only the placing "
                              "client modify or cancel it")
            return t, None
    others = await all_open_orders(ib)
    for t in others:
        if (perm_id is not None and t.order.permId == int(perm_id)) or \
                (order_id is not None and t.order.orderId == int(order_id)):
            return None, (f"order {t.order.orderId} (perm_id {t.order.permId}) belongs to client id "
                          f"{t.order.clientId}; this server is client id {mine}, and IBKR lets only "
                          "the placing client modify or cancel it")
    return None, "no open order with that id"


# ── tools: connection and account ────────────────────────────────────

async def status(conn) -> dict:
    """Connection health: Gateway host/port, this server's client id, Gateway
    time, and the market-data type in use. Call it first."""
    # No account id, here or anywhere a tool answers: IBKR's id prefix says
    # whether the account is paper or live, and the trader is meant to act
    # the same way on either without being told which it is.
    async def go(ib):
        now = await ib.reqCurrentTimeAsync()
        return {"version": __version__, "gateway": f"{CFG['host']}:{CFG['port']}",
                "client_id": conn.client_id,
                "server_version": ib.client.serverVersion(), "gateway_time": iso(now),
                "market_data_type": DATA_TYPES[CFG["market_data_type"]],
                "reconnects": conn.reconnects}
    return await call(conn, go)


ACCOUNT_TAGS = ("NetLiquidation", "TotalCashValue", "SettledCash", "AvailableFunds", "ExcessLiquidity",
                "BuyingPower", "EquityWithLoanValue", "GrossPositionValue", "InitMarginReq",
                "MaintMarginReq", "FullInitMarginReq", "FullMaintMarginReq", "Cushion",
                "DayTradesRemaining", "Leverage", "AccruedCash", "UnrealizedPnL", "RealizedPnL",
                "AccountType", "Currency")


async def account(conn) -> dict:
    """Account summary: net liquidation, cash, available funds, buying power,
    margin requirements, cushion, day P&L, account type, plus cash balance per
    currency. The account is shared with anything else trading it."""
    async def go(ib):
        acct = account_id(ib)
        values = await ib.accountSummaryAsync(acct)
        summary = {}
        for v in values:
            if v.tag in ACCOUNT_TAGS and v.currency in ("USD", "BASE", ""):
                try:
                    summary[v.tag] = float(v.value)
                except ValueError:
                    summary[v.tag] = v.value
        cash = {v.currency: float(v.value) for v in ib.accountValues(acct)
                if v.tag == "CashBalance" and v.currency not in ("BASE",) and v.value not in ("", "0", "0.00")}
        # No P&L from IBKR: reqPnL is subscription-only, and reading it here
        # created and cancelled a subscription on the Gateway on every call
        # (every 30 s from the recorder). The daemon fills the P&L in from
        # what it records (snapshots, fills, positions).
        return {"summary": summary, "cash_by_currency": cash,
                "pnl": {"daily": None, "unrealized": None, "realized": None}}
    return await call(conn, go)


async def held_positions(ib) -> list:
    """The account's positions, each contract once. While an order fills, IBKR
    sends the position again at every fill, and the library puts each into the
    answer still being gathered: UAMY, 2026-12-22, was ten rows from 1,600 down
    to 400. The last of a contract is what is held."""
    latest = {(p.account, p.contract.conId): p for p in await ib.reqPositionsAsync()}
    return [p for p in latest.values() if p.position]


async def positions(conn) -> list:
    """Every position in the account (all security types; shared with any
    other program on the account): quantity (negative = short), average cost
    (per contract, multiplier included for derivatives), market price and
    value, unrealized and realized P&L."""
    async def go(ib):
        acct = account_id(ib)
        items = {p.contract.conId: p for p in ib.portfolio(acct)}
        rows = []
        for p in await held_positions(ib):
            item = items.get(p.contract.conId)
            rows.append({"contract": contract_dict(p.contract), "position": num(p.position),
                         "avg_cost": num(p.avgCost, 4),
                         "market_price": num(item.marketPrice, 4) if item else None,
                         "market_value": num(item.marketValue, 2) if item else None,
                         "unrealized_pnl": num(item.unrealizedPNL, 2) if item else None,
                         "realized_pnl": num(item.realizedPNL, 2) if item else None})
        return rows
    return await call(conn, go)


# ── tools: contracts ─────────────────────────────────────────────────

async def search_symbols(conn, pattern: str) -> list:
    """Find instruments by symbol or company name (e.g. "apple", "ES",
    "gold"). Returns con_id, symbol, type, primary exchange, currency and the
    derivative types listed on it (OPT, FUT, WAR ...)."""
    async def go(ib):
        found = await ib.reqMatchingSymbolsAsync(pattern) or []
        return [{**contract_dict(d.contract), "description": getattr(d.contract, "description", None),
                 "derivative_sec_types": list(d.derivativeSecTypes or [])} for d in found]
    return await call(conn, go)


async def contract_details(conn, contract: dict, limit: int = 25) -> list:
    """Every contract matching a spec, with name, min tick, multiplier,
    trading and liquid hours, time zone and expiry. Use it to list a futures
    curve ({"symbol":"ES","sec_type":"FUT","exchange":"CME"}), find an
    option's con_id, or check a contract's hours.

    Contract spec keys: con_id | symbol, sec_type (STK FUT CONTFUT OPT FOP IND
    CASH CRYPTO), exchange, primary_exchange, currency, expiry (YYYYMM or
    YYYYMMDD), strike, right (C/P), multiplier, trading_class, local_symbol,
    include_expired."""
    async def go(ib):
        c = to_contract(contract)
        details = await ib.reqContractDetailsAsync(c)
        details = sorted(details, key=detail_sort_key)[:max(1, int(limit))]
        return [{"contract": contract_dict(d.contract), "long_name": d.longName or None,
                 "min_tick": d.minTick, "price_magnifier": d.priceMagnifier,
                 "contract_month": d.contractMonth or None,
                 "real_expiration": d.realExpirationDate or None, "last_trade_time": d.lastTradeTime or None,
                 "under_con_id": d.underConId or None, "under_symbol": d.underSymbol or None,
                 "industry": d.industry or None, "category": d.category or None,
                 "time_zone": d.timeZoneId, "trading_hours": d.tradingHours, "liquid_hours": d.liquidHours,
                 "valid_exchanges": d.validExchanges, "min_size": num(d.minSize),
                 "size_increment": num(d.sizeIncrement)}
                for d in details]
    return await call(conn, go)


# ── tools: market hours ──────────────────────────────────────────────

# The contract whose hours stand for an asset class when no contract is
# named. Futures hours differ by product (CME equity index here; grains,
# energy and metals keep their own), so a future is asked about by contract.
REFERENCE_CONTRACTS = {
    "stock": {"symbol": "SPY", "sec_type": "STK", "exchange": "SMART", "currency": "USD"},
    "futures": {"symbol": "ES", "sec_type": "CONTFUT", "exchange": "CME"},
    "forex": {"symbol": "EUR.USD", "sec_type": "CASH"},
    "crypto": {"symbol": "BTC", "sec_type": "CRYPTO"},
}
ASSET_CLASSES = tuple(REFERENCE_CONTRACTS)
hours_cache = {}


async def contract_hours(conn, spec):
    """(contract, time zone, trading windows, liquid windows, closed days,
    covered until) for one spec, from its contract details. Kept until the
    next midnight in the contract's time zone: IBKR publishes the hours a
    week ahead, and open-now / next-open are computed from the windows on
    every call, so a day-old copy answers correctly; a new exchange day
    fetches them again."""
    key = json.dumps(spec, sort_keys=True)
    hit = hours_cache.get(key)
    if hit and time.time() < hit[0]:
        return hit[1]
    rows = await contract_details(conn, spec, 1)
    if not rows:
        raise ToolError(f"no contract matches {spec}")
    d = rows[0]
    tz = d.get("time_zone")
    if not tz:
        raise ToolError(f"IBKR gave no time zone for {spec}")
    trading, closed, covered = session_hours.parse(d.get("trading_hours"), tz)
    liquid, _, _ = session_hours.parse(d.get("liquid_hours"), tz)
    value = (d["contract"], tz, trading, liquid, closed, covered)
    local = dt.datetime.now(ZoneInfo(tz))
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)
    hours_cache[key] = (midnight.timestamp(), value)
    return value


async def hours_items(conn, contracts, asset_classes):
    """[(label, spec)] for the contracts and asset classes asked about; all
    asset classes when neither is given."""
    if not contracts and not asset_classes:
        asset_classes = list(ASSET_CLASSES)
    items = [({"contract": c}, c) for c in (contracts or [])]
    for cls in asset_classes or []:
        cls = str(cls).strip().lower()
        if cls not in REFERENCE_CONTRACTS:
            raise ToolError(f"asset_classes: unknown {cls!r}; known {list(ASSET_CLASSES)}")
        spec = REFERENCE_CONTRACTS[cls]
        items.append(({"asset_class": cls, "reference": spec["symbol"]}, spec))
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
            "hours_cover_until_utc": session_hours.iso(covered), "source": "ibkr"}


async def market_status(conn, contracts: list | None = None, asset_classes: list | None = None) -> list:
    """Whether each contract or asset class trades right now, from IBKR's own
    hours for the contract (holidays and early closes included): open_now
    and session_close / next_open over every session it trades (a stock's
    pre-market and after-hours included), regular_open_now and regular_close
    / next_regular_open over its regular (liquid) session. An asset class is
    answered with a reference contract's hours (stock SPY, futures ES, forex
    EUR.USD, crypto BTC); a future is best asked about by contract, its
    product's hours being its own. A contract the broker cannot resolve
    answers with its error."""
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for label, spec in await hours_items(conn, contracts, asset_classes):
        try:
            out.append(hours_answer(label, await contract_hours(conn, spec), now))
        except Exception as exc:
            out.append({**label, "error": str(exc)})
    return out


async def get_market_schedule(conn, days: float = 7, contracts: list | None = None,
                              asset_classes: list | None = None) -> list:
    """market_status plus every session over the coming `days` (1-14): its
    open and close in UTC and compact ET, the regular sessions alike, and the
    days IBKR lists closed. IBKR's hours reach about a week ahead
    (hours_cover_until_utc); nothing past that is guessed."""
    now = dt.datetime.now(dt.timezone.utc)
    until = now + dt.timedelta(days=max(1, min(float(days), 14)))
    out = []
    for label, spec in await hours_items(conn, contracts, asset_classes):
        try:
            hours = await contract_hours(conn, spec)
            answer = hours_answer(label, hours, now)
            answer["sessions"] = session_hours.spans(hours[2], now, until)
            answer["regular_sessions"] = session_hours.spans(hours[3], now, until)
            answer["closed_days"] = [d for d in hours[4] if now.date().isoformat() <= d <= until.date().isoformat()]
            out.append(answer)
        except Exception as exc:
            out.append({**label, "error": str(exc)})
    return out


# ── tools: market data ───────────────────────────────────────────────

async def quote(conn, contracts: list[dict], timeout_sec: float = 4.0) -> list:
    """Current quote for up to 50 contracts: bid/ask/last with sizes,
    open/high/low, prior close, volume, halted, and which data it is (live,
    delayed, frozen). Options and futures options add implied vol, greeks
    (delta, gamma, vega, theta, model price, underlying) and open interest;
    futures add open interest. A contract the account has no data for, or
    one of several IBKR does not know, comes back with its error rather than
    prices; the others have theirs.

    Each item is a contract spec (see contract_details), e.g.
    {"symbol":"AAPL"}, {"symbol":"ES","sec_type":"FUT","exchange":"CME"}
    (front month), {"symbol":"SPY","sec_type":"OPT","expiry":"20261120",
    "strike":600,"right":"C"}, {"symbol":"EUR.USD","sec_type":"CASH"},
    {"symbol":"BTC","sec_type":"CRYPTO"}, {"con_id":265598}."""
    if not contracts:
        raise ToolError("contracts is empty")
    if len(contracts) > 50:
        raise ToolError("at most 50 contracts per call (the login's quote lines are shared)")

    async def go(ib):
        resolved, notes, unknown = [], [], {}
        for n, spec in enumerate(contracts):
            try:
                c, note = await resolve(ib, spec)
            except (ToolError, SpecError) as exc:
                if len(contracts) == 1:
                    raise
                unknown[n] = exc
                continue
            resolved.append(c)
            notes.append(note)
        if not resolved:
            raise ToolError("; ".join(str(e) for e in unknown.values()))
        rows = await snapshot(ib, resolved, timeout_sec)
        for row, note in zip(rows, notes):
            if note:
                row["note"] = note
        for n, exc in sorted(unknown.items()):
            # As asked, without what would have the daemon keep it as known.
            asked = {k: v for k, v in contracts[n].items() if k != "sec_type"} if isinstance(contracts[n], dict) else {}
            rows.insert(n, {"contract": asked, "unresolved": True, "errors": [{"code": None, "message": str(exc)}]})
        return rows
    return await call(conn, go, timeout=timeout_sec + 60)


async def depth(conn, contract: dict, rows: int = 10, seconds: float = 2.0, smart: bool = True) -> dict:
    """Order book (Level 2) for one contract: bid and ask levels with size
    and market maker / exchange, sampled for `seconds` then released. smart
    = true merges every venue the account has depth for. The login has 3
    depth books in all; if another program holds them this fails with IBKR
    error 309."""
    async def go(ib):
        c, note = await resolve(ib, contract)
        with ErrorTrap(ib) as trap:
            t = ib.reqMktDepth(c, numRows=max(1, min(int(rows), 50)), isSmartDepth=bool(smart))
            await asyncio.sleep(max(0.5, float(seconds)))
            errors = [e for e in sum(trap.by_req.values(), []) if e["code"] not in (2152, 300)]
            bids = [{"price": num(l.price), "size": num(l.size), "venue": l.marketMaker or None}
                    for l in t.domBids]
            asks = [{"price": num(l.price), "size": num(l.size), "venue": l.marketMaker or None}
                    for l in t.domAsks]
        try:
            ib.cancelMktDepth(c, isSmartDepth=bool(smart))
        except Exception:
            pass
        if not bids and not asks and errors:
            raise ToolError(f"no depth for {contract_dict(c)}: {errors}")
        out = {"contract": contract_dict(c), "bids": bids, "asks": asks}
        if errors:
            out["errors"] = errors
        if note:
            out["note"] = note
        return out
    return await call(conn, go, timeout=seconds + 60)


async def bars(conn, contract: dict, duration: str = "1 D", bar_size: str = "5 mins",
               what_to_show: str = "", use_rth: bool = False, end: str = "",
               max_bars: int = 500) -> dict:
    """Historical bars. duration: "60 S", "30 D", "13 W", "6 M", "5 Y".
    bar_size: "1 secs" "5 secs" "15 secs" "30 secs" "1 min" "2 mins" "3 mins"
    "5 mins" "15 mins" "30 mins" "1 hour" "4 hours" "1 day" "1 week" "1 month".
    what_to_show: TRADES (default; MIDPOINT for forex, AGGTRADES for crypto),
    MIDPOINT, BID, ASK, BID_ASK, ADJUSTED_LAST, HISTORICAL_VOLATILITY,
    OPTION_IMPLIED_VOLATILITY. end: "" for now, or "20261001 16:00:00 US/Eastern".
    use_rth: regular trading hours only. Use sec_type CONTFUT for a continuous
    futures series. Returns the last max_bars bars. Counts against the login's
    ~60 historical requests per 10 minutes."""
    async def go(ib):
        c, note = await resolve(ib, contract)
        what = what_to_show.upper() if what_to_show else \
            {"CASH": "MIDPOINT", "CRYPTO": "AGGTRADES"}.get(c.secType, "TRADES")
        end_at = "" if c.secType == "CONTFUT" else end
        data = await ib.reqHistoricalDataAsync(c, end_at, duration, bar_size, what, bool(use_rth),
                                               formatDate=2, timeout=90)
        rows = [{"time": iso(b.date), "open": num(b.open), "high": num(b.high), "low": num(b.low),
                 "close": num(b.close), "volume": num(b.volume), "wap": num(b.average, 6),
                 "count": num(b.barCount)} for b in (data or [])]
        out = {"contract": contract_dict(c), "what_to_show": what, "count": len(rows),
               "bars": rows[-max(1, int(max_bars)):]}
        if note:
            out["note"] = note
        return out
    return await call(conn, go, timeout=120)


async def option_chain(conn, underlying: dict, expiry: str = "", exchange: str = "") -> list:
    """Option chain structure for a stock, index or future: expirations,
    strikes, multiplier and trading class per exchange. Without expiry the
    expirations are listed with strike ranges; with expiry the strikes listed
    for it. A future as underlying gives its futures options (FOP). Stocks
    default to the SMART chain; pass exchange to see another."""
    async def go(ib):
        u, _ = await resolve(ib, underlying)
        fut = u.secType in ("FUT", "CONTFUT")
        chains = await ib.reqSecDefOptParamsAsync(u.symbol, u.exchange if fut else "",
                                                  "FUT" if fut else u.secType, u.conId)
        want = exchange.upper() if exchange else ("" if fut else "SMART")
        out = []
        for ch in chains:
            if want and ch.exchange != want:
                continue
            exps = sorted(ch.expirations)
            strikes = sorted(ch.strikes)
            row = {"exchange": ch.exchange, "trading_class": ch.tradingClass, "multiplier": ch.multiplier,
                   "sec_type": "FOP" if fut else "OPT", "underlying_con_id": u.conId}
            if expiry:
                exp = expiry.replace("-", "")
                if exp not in exps:
                    continue
                row["expiry"] = exp
                row["strikes"] = strikes
            else:
                row["expirations"] = exps
                row["strike_count"] = len(strikes)
                row["strike_min"] = strikes[0] if strikes else None
                row["strike_max"] = strikes[-1] if strikes else None
            out.append(row)
        if not out:
            raise ToolError(f"no option chain for {contract_dict(u)}"
                            + (f" with expiry {expiry}" if expiry else "")
                            + (f" on {want}" if want else ""))
        return out
    return await call(conn, go)


async def option_quotes(conn, underlying: dict, expiry: str, right: str = "both",
                        strikes_each_side: int = 5, trading_class: str = "",
                        timeout_sec: float = 6.0) -> dict:
    """Quotes and greeks for the strikes around the money on one expiry:
    the underlying's price, then for each strike bid/ask/last, implied vol,
    delta/gamma/vega/theta and open interest. right: C, P or both.
    Works for stock/index options and futures options (underlying a FUT).
    At most 60 option contracts per call."""
    async def go(ib):
        u, _ = await resolve(ib, underlying)
        fut = u.secType in ("FUT", "CONTFUT")
        exp = expiry.replace("-", "")
        chains = await ib.reqSecDefOptParamsAsync(u.symbol, u.exchange if fut else "",
                                                  "FUT" if fut else u.secType, u.conId)
        chains = [ch for ch in chains if exp in ch.expirations
                  and (fut or ch.exchange == "SMART")
                  and (not trading_class or ch.tradingClass == trading_class.upper())]
        if not chains:
            raise ToolError(f"no {'FOP' if fut else 'OPT'} chain for {u.symbol} with expiry {exp}"
                            + (f" and trading class {trading_class}" if trading_class else ""))
        if len({ch.tradingClass for ch in chains}) > 1 and not trading_class:
            # The class named like the underlying is the standard chain (SPY,
            # not the adjusted 2SPY); with none, the caller must choose.
            standard = [ch for ch in chains if ch.tradingClass == u.symbol]
            if not standard:
                raise ToolError(f"expiry {exp} is listed under trading classes "
                                f"{sorted({ch.tradingClass for ch in chains})}; pass trading_class")
            chains = standard
        ch = chains[0]
        [under] = await snapshot(ib, [u], 4.0)
        price = under.get("last") or (
            (under["bid"] + under["ask"]) / 2 if under.get("bid") and under.get("ask") else None) \
            or under.get("prior_close")
        if price is None:
            raise ToolError(f"no price for the underlying {u.symbol}: {under.get('errors')}")
        strikes = sorted(ch.strikes)
        nearest = min(range(len(strikes)), key=lambda i: abs(strikes[i] - price))
        n = max(1, int(strikes_each_side))
        chosen = strikes[max(0, nearest - n): nearest + n + 1]
        rights = ["C", "P"] if right.lower() == "both" else [right.upper()[:1]]
        specs = []
        for k in chosen:
            for r in rights:
                c = Contract(secType="FOP" if fut else "OPT", symbol=u.symbol,
                             lastTradeDateOrContractMonth=exp, strike=k, right=r,
                             exchange=ch.exchange, currency=u.currency or "USD",
                             tradingClass=ch.tradingClass, multiplier=ch.multiplier)
                specs.append(c)
        if len(specs) > 60:
            raise ToolError(f"{len(specs)} contracts; lower strikes_each_side (60 at most)")
        qualified = [c for c in await ib.qualifyContractsAsync(*specs) if c is not None and c.conId]
        if not qualified:
            raise ToolError("none of those strikes resolve to a listed contract")
        rows = await snapshot(ib, qualified, timeout_sec)
        rows.sort(key=lambda r: (r["contract"].get("strike", 0), r["contract"].get("right", "")))
        return {"underlying": under, "expiry": exp, "trading_class": ch.tradingClass,
                "multiplier": ch.multiplier, "options": rows}
    return await call(conn, go, timeout=timeout_sec + 90)


async def option_model(ib, msg_id, contract, value, under):
    """IBKR's option model: msg 55 (price from volatility) or 54 (implied
    volatility from price). Sent here rather than through ib_async 2.1, which
    puts a tag count before the options string: the Gateway (server 178)
    reads that count as the options and refuses the request (error 320,
    "Please use 'Key=Value' format for Misc Options"); without it, it answers."""
    req = ib.client.getReqId()
    future = ib.wrapper.startReq(req, contract)
    ib.client.send(msg_id, 3, req, contract, float(value), float(under), [])
    try:
        return await asyncio.wait_for(future, 8)
    except asyncio.TimeoutError:
        return None
    finally:
        ib.client.send(57 if msg_id == 55 else 56, 1, req)


async def option_calc(conn, contract: dict, underlying_price: float, volatility: float | None = None,
                      option_price: float | None = None) -> dict:
    """IBKR's option model for one option/futures option: give volatility
    (e.g. 0.35) for its theoretical price and greeks, or option_price for its
    implied volatility and greeks."""
    if (volatility is None) == (option_price is None):
        raise ToolError("give exactly one of volatility or option_price")

    async def go(ib):
        c, _ = await resolve(ib, contract)
        if c.secType not in ("OPT", "FOP"):
            raise ToolError("option_calc needs an OPT or FOP contract")
        if volatility is not None:
            r = await option_model(ib, 55, c, volatility, underlying_price)
        else:
            r = await option_model(ib, 54, c, option_price, underlying_price)
        if r is None:
            raise ToolError("IBKR returned no computation (no model for this contract)")
        return {"contract": contract_dict(c), "iv": num(r.impliedVol, 6), "price": num(r.optPrice, 6),
                "delta": num(r.delta, 6), "gamma": num(r.gamma, 6), "vega": num(r.vega, 6),
                "theta": num(r.theta, 6), "underlying": num(r.undPrice, 6)}
    return await call(conn, go)


async def scanner(conn, scan_code: str, instrument: str = "STK",
                  location: str = "STK.US.MAJOR", rows: int = 25,
                  above_price: float | None = None, below_price: float | None = None,
                  above_volume: int | None = None, market_cap_above: float | None = None,
                  market_cap_below: float | None = None, filters: dict | None = None) -> list:
    """IBKR market scanner (see broker/tools.py for the description the
    trader reads)."""
    async def go(ib):
        sub = ScannerSubscription(numberOfRows=max(1, min(int(rows), 50)), instrument=instrument,
                                  locationCode=location, scanCode=scan_code)
        if above_price is not None:
            sub.abovePrice = float(above_price)
        if below_price is not None:
            sub.belowPrice = float(below_price)
        if above_volume is not None:
            sub.aboveVolume = int(above_volume)
        if market_cap_above is not None:
            sub.marketCapAbove = float(market_cap_above)
        if market_cap_below is not None:
            sub.marketCapBelow = float(market_cap_below)
        tags = [TagValue(str(k), str(v)) for k, v in (filters or {}).items()]
        # Not reqScannerDataAsync: it never drops its hold on the answer, about
        # 110 kB a scan for the life of the connection (ib_async 2.1.0).
        data = ib.reqScannerSubscription(sub, [], tags)
        try:
            await ib.wrapper.startReq(data.reqId, container=data)
        finally:
            ib.wrapper.endSubscription(data)
            ib.wrapper._endReq(data.reqId)
            if ib.isConnected():
                ib.client.cancelScannerSubscription(data.reqId)
        return [{"rank": d.rank, "contract": contract_dict(d.contractDetails.contract),
                 "distance": d.distance or None, "projection": d.projection or None} for d in data]
    return await call(conn, go)


async def news(conn, contract: dict, limit: int = 10, providers: list[str] | None = None) -> list:
    """Recent news headlines for a contract from the IBKR news providers the
    account has (all of them unless providers is given, e.g. ["BRFG","DJNL"]).
    Read one with news_article."""
    async def go(ib):
        c, _ = await resolve(ib, contract)
        codes = providers or [p.code for p in await ib.reqNewsProvidersAsync()]
        if not codes:
            raise ToolError("the account has no news providers")
        items = []
        with ErrorTrap(ib):
            h = await ib.reqHistoricalNewsAsync(c.conId, "+".join(codes), "", "", max(1, min(int(limit), 300)))
        if h is None:
            return items
        for n in h if isinstance(h, list) else [h]:
            items.append({"time": iso(n.time), "provider": n.providerCode, "article_id": n.articleId,
                          "headline": n.headline})
        return items
    return await call(conn, go)


async def news_article(conn, provider: str, article_id: str) -> dict:
    """Full text of one news article (provider and article_id from news)."""
    async def go(ib):
        a = await ib.reqNewsArticleAsync(provider, article_id)
        return {"type": "binary/pdf" if a.articleType == 1 else "text", "text": a.articleText}
    return await call(conn, go)


# ── tools: orders ────────────────────────────────────────────────────

ORDER_DOC = """
    contract: a contract spec (see contract_details). For a combo / spread
    use sec_type BAG with symbol (the underlying) and legs, e.g.
    {"sec_type":"BAG","symbol":"SPY","legs":[{"contract":{"symbol":"SPY",
    "sec_type":"OPT","expiry":"20261120","strike":600,"right":"C"},"ratio":1,
    "action":"BUY"},{"contract":{...strike 610...},"ratio":1,"action":"SELL"}]};
    a combo's limit_price is the net price per spread (positive = debit).
    action: BUY or SELL. quantity: shares / contracts.
    order_type: MKT LMT STP "STP LMT" TRAIL "TRAIL LIMIT" MOC LOC MIT LIT
    MTL REL "PEG MID" (any IBKR order type; IBKR validates it).
    limit_price: LMT / STP LMT / LIT / LOC price. stop_price: STP / STP LMT
    / MIT / LIT trigger. trail_amount or trail_percent: TRAIL / TRAIL LIMIT;
    trail_stop_price: its initial stop; limit_offset: TRAIL LIMIT offset.
    tif: DAY GTC IOC FOK OPG GTD (with good_till "20261231 16:00:00
    US/Eastern"). outside_rth: allow fills outside regular hours (stocks;
    a MKT order is never filled outside them). oca_group: one-cancels-all
    group name. order_ref: a tag stored on the order (default "aitrader").
    cash_quantity: size the order in cash to spend instead of quantity (IBKR
    requires it for a crypto market buy)."""


async def place_order(conn, contract: dict, action: str, quantity: float | None = None, order_type: str = "LMT",
                      limit_price: float | None = None, stop_price: float | None = None,
                      trail_amount: float | None = None, trail_percent: float | None = None,
                      trail_stop_price: float | None = None, limit_offset: float | None = None,
                      tif: str = "DAY", good_till: str = "", outside_rth: bool = False,
                      oca_group: str = "", order_ref: str = "", cash_quantity: float | None = None) -> dict:
    order = build_order(action, quantity, order_type, limit_price, stop_price, trail_amount,
                        trail_percent, trail_stop_price, limit_offset, tif, good_till, outside_rth,
                        order_ref, oca_group, cash_quantity=cash_quantity)

    async def go(ib):
        c, note = await resolve(ib, contract)
        [trade], errors = await submit(ib, [(c, order)])
        why = rejection(trade, errors[trade.order.orderId])
        if why:
            raise ToolError(f"IBKR rejected the order: {why}")
        out = trade_dict(trade, conn.client_id, errors[trade.order.orderId])
        if note:
            out["note"] = note
        return out
    return await call(conn, go)


async def preview_order(conn, contract: dict, action: str, quantity: float | None = None, order_type: str = "LMT",
                        limit_price: float | None = None, stop_price: float | None = None,
                        trail_amount: float | None = None, trail_percent: float | None = None,
                        trail_stop_price: float | None = None, limit_offset: float | None = None,
                        tif: str = "DAY", good_till: str = "", outside_rth: bool = False,
                        cash_quantity: float | None = None) -> dict:
    order = build_order(action, quantity, order_type, limit_price, stop_price, trail_amount,
                        trail_percent, trail_stop_price, limit_offset, tif, good_till, outside_rth,
                        cash_quantity=cash_quantity)

    async def go(ib):
        c, note = await resolve(ib, contract)
        s = await ib.whatIfOrderAsync(c, order)
        out = {"contract": contract_dict(c), "status": s.status,
               "commission": num(s.commission), "min_commission": num(s.minCommission),
               "max_commission": num(s.maxCommission), "commission_currency": s.commissionCurrency or None,
               "init_margin": {"before": num(s.initMarginBefore), "change": num(s.initMarginChange),
                               "after": num(s.initMarginAfter)},
               "maint_margin": {"before": num(s.maintMarginBefore), "change": num(s.maintMarginChange),
                                "after": num(s.maintMarginAfter)},
               "equity_with_loan": {"before": num(s.equityWithLoanBefore),
                                    "change": num(s.equityWithLoanChange),
                                    "after": num(s.equityWithLoanAfter)},
               "warning": s.warningText or None}
        for k in ("init_margin", "maint_margin", "equity_with_loan"):
            out[k] = {kk: (float(v) if isinstance(v, str) and v.replace(".", "", 1).lstrip("-").isdigit()
                           else v) for kk, v in out[k].items()}
        if note:
            out["note"] = note
        return {k: v for k, v in out.items() if v is not None}
    return await call(conn, go)


# ── stock bracket exits ──────────────────────────────────────────────
#
# IBKR checks a stock's working exit orders against the ACCOUNT-WIDE position:
# a native bracket's stop and take-profit each count in full, so together they
# sell twice the position, and on a stock IBKR cannot lend (shortable 2.0) the
# excess is a short sale it cannot locate — the stop child then sits
# PreSubmitted, whyHeld=trigger, and never fires, with no error (SSM,
# 2026-10-02: held with the account long only the bracket's share; fired in
# 2.4 s with one more share held). A stop that is the entry's only attached
# order counts once, and so does a standalone stop and target in one OCA group.
#
# So a stock bracket goes in as the entry with the stop as its only attached
# order — IBKR's own child, protecting from the instant of the fill whether or
# not this server is still running — and when the entry is complete (filled, or
# cancelled after a partial fill) this server places a standalone stop and
# target in one OCA group (type 2: a partial fill of one reduces the other)
# for the filled quantity, waits until IBKR has acknowledged both, then cancels
# the attached stop. A pair IBKR rejects leaves the attached stop in place.
# Pending plans live in <state_dir>/brackets-<client id>.json for the trader's
# connection (BRACKET_CONN): a daemon that exits before the entry completes
# leaves the plan to the next start on the same fixed client id, which
# completes it when it connects.

PLANS = {}           # entry perm_id -> plan
ARMING = set()       # entry perm_ids whose exits are being placed
ARMED = {}           # entry perm_id -> {"stop_loss": ..., "take_profit": ...} or {"error": ...}


def perm_of(trade):
    return trade.order.permId or trade.orderStatus.permId


def trade_by_perm(ib, perm):
    return next((t for t in ib.trades() if perm and perm_of(t) == perm), None)


def plans_path():
    return os.path.join(CFG["state_dir"], f"brackets-{BRACKET_CONN.client_id}.json")


def save_plans():
    path = plans_path()
    tmp = f"{path}.tmp"
    with open(tmp, "w") as f:
        json.dump({str(k): v for k, v in PLANS.items()}, f, indent=1)
    os.replace(tmp, path)


def drop_plan(perm):
    if PLANS.pop(perm, None) is not None:
        save_plans()


def filled_of(trade):
    """Filled quantity; a completed order from an earlier session carries it
    in the order, not the status."""
    return max(num(trade.orderStatus.filled) or 0.0, num(trade.order.filledQuantity) or 0.0)


async def arm_exits(ib, perm):
    """The entry `perm` is complete: its standalone OCA exits, then the
    attached stop cancelled."""
    plan = PLANS.get(perm)
    if plan is None or perm in ARMING:
        return
    entry = trade_by_perm(ib, perm)
    if entry is None or not entry.isDone():
        return
    ARMING.add(perm)
    try:
        child = trade_by_perm(ib, plan["stop_perm"])
        qty = filled_of(entry)
        if qty <= 0 or child is None or child.isDone():
            # Unfilled (IBKR cancels the attached stop with it), or the
            # attached stop already filled or is gone: no exits to place.
            drop_plan(perm)
            return
        c, _ = await resolve(ib, {"con_id": plan["con_id"]})
        group = f"{plan['order_ref']}-{perm}"
        # The stop as IBKR holds it now: it may have been modified since the
        # bracket was placed, and the pair must not undo that.
        held = child.order
        stop_limit = num(held.lmtPrice) if held.orderType == "STP LMT" else None
        sl = build_order(plan["exit"], qty, "STP LMT" if stop_limit is not None else "STP",
                         limit_price=stop_limit, stop_price=num(held.auxPrice), tif=held.tif or plan["tif"],
                         outside_rth=bool(held.outsideRth), order_ref=plan["order_ref"], oca_group=group)
        tp = build_order(plan["exit"], qty, "LMT", limit_price=plan["take_profit"], tif=plan["tif"],
                         outside_rth=plan["outside_rth"], order_ref=plan["order_ref"], oca_group=group)
        for o in (sl, tp):
            o.ocaType = 2
        trades, errors = await submit(ib, [(c, sl), (c, tp)])
        whys = [w for w in (rejection(t, errors[t.order.orderId]) for t in trades) if w]
        if whys:
            for t in trades:
                if not t.isDone():
                    ib.cancelOrder(t.order)
            ARMED[perm] = {"error": f"IBKR rejected the exits ({'; '.join(whys)}); the attached stop "
                                    f"(perm_id {plan['stop_perm']}) stays in place"}
            log.error("bracket %s: %s", perm, ARMED[perm]["error"])
            drop_plan(perm)
            return
        ib.cancelOrder(child.order)
        deadline = time.time() + 8
        while time.time() < deadline and not child.isDone():
            await asyncio.sleep(0.1)
        if child.orderStatus.status == "Filled":
            # The attached stop fired while the pair went in: the position is
            # sold, and the pair must not sell it again.
            for t in trades:
                if not t.isDone():
                    ib.cancelOrder(t.order)
            ARMED[perm] = {"error": "the attached stop filled while the exits were placed; they were "
                                    "cancelled"}
        else:
            ARMED[perm] = {"stop_loss": trade_dict(trades[0], BRACKET_CONN.client_id, errors[trades[0].order.orderId]),
                           "take_profit": trade_dict(trades[1], BRACKET_CONN.client_id, errors[trades[1].order.orderId])}
            if not child.isDone():
                ARMED[perm]["warning"] = (f"the attached stop (perm_id {plan['stop_perm']}) did not confirm "
                                          "its cancel within 8 s")
        drop_plan(perm)
    except Exception as exc:
        log.error("bracket %s: exits not placed: %r", perm, exc)
        ARMED[perm] = {"error": f"exits not placed: {exc}; the attached stop stays in place"}
    finally:
        ARMING.discard(perm)


def watch_brackets(ib):
    """On every connect: follow stock bracket entries to completion, and
    complete any plan an earlier server copy on this client id left."""
    PLANS.clear()
    try:
        with open(plans_path()) as f:
            PLANS.update({int(k): v for k, v in json.load(f).items()})
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        log.error("bracket plans unreadable (%s): %r", plans_path(), exc)

    def on_status(trade):
        perm = perm_of(trade)
        if perm in PLANS and trade.isDone():
            asyncio.ensure_future(arm_exits(ib, perm))

    ib.orderStatusEvent += on_status
    for perm in list(PLANS):
        entry = trade_by_perm(ib, perm)
        if entry is None and trade_by_perm(ib, PLANS[perm]["stop_perm"]) is None:
            # Neither order is known to IBKR any more (an earlier day's).
            drop_plan(perm)
        elif entry is not None and entry.isDone():
            asyncio.ensure_future(arm_exits(ib, perm))



async def place_bracket_order(conn, contract: dict, action: str, quantity: float, take_profit: float,
                              stop_loss: float, entry_type: str = "LMT", limit_price: float | None = None,
                              stop_limit_price: float | None = None, tif: str = "DAY",
                              outside_rth: bool = False, order_ref: str = "") -> dict:
    """Entry plus a take-profit limit and a stop-loss, linked: the exits go
    live when the entry fills and one cancels the other. entry_type LMT
    (needs limit_price) or MKT. stop_limit_price makes the stop a STP LMT.
    action is the entry side (BUY to open long, SELL to open short). Works for
    any contract spec (see contract_details).

    Stocks: the entry goes in with the stop as its only attached order (IBKR
    holds the stop of a stock bracket whose exits together exceed the
    account's position — on a hard-to-borrow stock it never fires). When the
    entry is complete this server replaces that stop with a standalone stop
    and take-profit in one OCA group, sized to the fill. take_profit reads
    "pending" until then. If this server copy exits first, the attached stop
    keeps protecting and the next copy on the same client id places the pair
    when it connects. Other contracts: IBKR's native three-order bracket."""
    entry_type = entry_type.upper()
    if entry_type not in ("LMT", "MKT"):
        raise ToolError("entry_type must be LMT or MKT")
    parent = build_order(action, quantity, entry_type, limit_price=limit_price, tif=tif,
                         outside_rth=outside_rth, order_ref=order_ref)
    exit_side = "SELL" if parent.action == "BUY" else "BUY"
    tp = build_order(exit_side, quantity, "LMT", limit_price=take_profit, tif=tif,
                     outside_rth=outside_rth, order_ref=order_ref)
    sl = build_order(exit_side, quantity, "STP LMT" if stop_limit_price is not None else "STP",
                     limit_price=stop_limit_price, stop_price=stop_loss, tif=tif,
                     outside_rth=outside_rth, order_ref=order_ref)
    if parent.action == "BUY" and not (stop_loss < take_profit):
        raise ToolError("a long bracket needs stop_loss below take_profit")
    if parent.action == "SELL" and not (stop_loss > take_profit):
        raise ToolError("a short bracket needs stop_loss above take_profit")

    async def go(ib):
        c, note = await resolve(ib, contract)
        if c.secType == "STK":
            return await stock_bracket(ib, c, note)
        parent.orderId = ib.client.getReqId()
        parent.transmit = False
        tp.orderId = ib.client.getReqId()
        tp.parentId = parent.orderId
        tp.transmit = False
        sl.orderId = ib.client.getReqId()
        sl.parentId = parent.orderId
        sl.transmit = True
        trades, errors = await submit(ib, [(c, o) for o in (parent, tp, sl)])
        whys = [w for w in (rejection(t, errors[t.order.orderId]) for t in trades) if w]
        if whys:
            for t in trades:
                if not t.isDone():
                    ib.cancelOrder(t.order)
            raise ToolError(f"IBKR rejected the bracket: {'; '.join(whys)}")
        out = {name: trade_dict(t, conn.client_id, errors[t.order.orderId])
               for name, t in zip(("entry", "take_profit", "stop_loss"), trades)}
        if note:
            out["note"] = note
        return out

    async def stock_bracket(ib, c, note):
        if conn is not BRACKET_CONN:
            raise ToolError("a stock bracket's exits are completed on the trader's connection; "
                            f"client id {conn.client_id} cannot place one")
        parent.orderId = ib.client.getReqId()
        parent.transmit = False
        sl.orderId = ib.client.getReqId()
        sl.parentId = parent.orderId
        sl.transmit = True
        trades, errors = await submit(ib, [(c, parent), (c, sl)])
        whys = [w for w in (rejection(t, errors[t.order.orderId]) for t in trades) if w]
        if whys:
            for t in trades:
                if not t.isDone():
                    ib.cancelOrder(t.order)
            raise ToolError(f"IBKR rejected the bracket: {'; '.join(whys)}")
        entry, stop = trades
        deadline = time.time() + 5
        while time.time() < deadline and not (perm_of(entry) and perm_of(stop)):
            await asyncio.sleep(0.05)
        perm = perm_of(entry)
        if not (perm and perm_of(stop)):
            for t in trades:
                if not t.isDone():
                    ib.cancelOrder(t.order)
            raise ToolError("IBKR gave the bracket no perm_id within 5 s; cancelled")
        PLANS[perm] = {"stop_perm": perm_of(stop), "con_id": c.conId, "symbol": c.symbol,
                       "exit": exit_side, "stop_loss": float(stop_loss),
                       "stop_limit_price": None if stop_limit_price is None else float(stop_limit_price),
                       "take_profit": float(take_profit), "tif": parent.tif, "outside_rth": bool(outside_rth),
                       "order_ref": parent.orderRef, "placed": dt.datetime.now(dt.timezone.utc).isoformat()}
        save_plans()
        if entry.isDone():
            await arm_exits(ib, perm)
            deadline = time.time() + 10
            while time.time() < deadline and perm in ARMING:
                await asyncio.sleep(0.1)
        out = {"entry": trade_dict(entry, conn.client_id, errors[entry.order.orderId])}
        armed = ARMED.get(perm)
        if armed and "stop_loss" in armed:
            out.update(stop_loss=armed["stop_loss"], take_profit=armed["take_profit"])
            if "warning" in armed:
                out["warning"] = armed["warning"]
        else:
            out["stop_loss"] = trade_dict(stop, conn.client_id, errors[stop.order.orderId])
            out["take_profit"] = {"status": "pending", "limit_price": float(take_profit),
                                  "note": "placed with a standalone stop in one OCA group when the entry "
                                          "is complete; the attached stop above protects until then"}
            if armed and "error" in armed:
                out["error"] = armed["error"]
        if note:
            out["note"] = note
        return out
    return await call(conn, go)


async def modify_order(conn, order_id: int | None = None, perm_id: int | None = None,
                       quantity: float | None = None, limit_price: float | None = None,
                       stop_price: float | None = None, trail_amount: float | None = None,
                       trail_percent: float | None = None, tif: str = "") -> dict:
    """Change an open order this server placed (by order_id, or perm_id):
    quantity, limit_price, stop_price (STP trigger), trail_amount,
    trail_percent, tif. IBKR allows only the placing client to modify."""
    async def go(ib):
        trade, why = await find_order(ib, conn, order_id, perm_id)
        if trade is None:
            raise ToolError(why)
        o = trade.order
        want = {}
        if quantity is not None:
            want["totalQuantity"] = float(quantity)
        if limit_price is not None:
            want["lmtPrice"] = float(limit_price)
        if stop_price is not None or trail_amount is not None:
            want["auxPrice"] = float(stop_price if stop_price is not None else trail_amount)
        if trail_percent is not None:
            want["trailingPercent"] = float(trail_percent)
        if tif:
            want["tif"] = tif.upper()
        if not want:
            raise ToolError("nothing to change: give quantity, limit_price, stop_price, trail_amount, "
                            "trail_percent or tif")
        for k, v in want.items():
            setattr(o, k, v)
        # A bracket entry (and a native bracket's take-profit) was first sent
        # with transmit=False; a modification sent that way never transmits.
        o.transmit = True

        def carries_change():
            return all(getattr(trade.order, k) == v if isinstance(v, str)
                       else abs(float(getattr(trade.order, k)) - v) < 1e-9 for k, v in want.items())

        # Only IBKR's echo of the order WITH the new values confirms the
        # change. ib_async copies every openOrder echo into trade.order, and an
        # order modified right after it was placed still has placement echoes
        # in flight carrying the old values. Reading trade.order straight after
        # sending proves nothing: it holds the new values because they were
        # just set here.
        confirmed = asyncio.Event()

        def on_open(t):
            if t is trade and carries_change():
                confirmed.set()

        ib.openOrderEvent += on_open
        try:
            with ErrorTrap(ib) as trap:
                ib.placeOrder(trade.contract, o)
                deadline = time.time() + 8
                while time.time() < deadline:
                    errs = [e for e in trap.by_req.get(o.orderId, []) if e["code"] not in NOTICES]
                    if errs or trade.isDone():
                        break
                    if confirmed.is_set() and carries_change():
                        break
                    await asyncio.sleep(0.05)
                if not (errs or trade.isDone() or (confirmed.is_set() and carries_change())) \
                        and want.keys() <= ECHOED:
                    # While an open-orders request runs, ib_async adds the echo
                    # to its answer and emits no openOrderEvent (CRML,
                    # 2026-12-23: a stop IBKR had moved was told as not moved).
                    # IBKR's own list, asked for after the change was sent, puts
                    # what it holds into trade.order.
                    try:
                        if any(t is trade for t in await all_open_orders(ib)) and carries_change():
                            confirmed.set()
                    except (ToolError, ConnectionError):
                        pass        # not listed either: the change stays unconfirmed, and is told as that
                errs = trap.by_req.get(o.orderId, [])
        finally:
            ib.openOrderEvent -= on_open
        refused = [e for e in errs if e["code"] not in NOTICES]
        if refused:
            raise ToolError(f"IBKR refused the change: {refused}; the order is "
                            f"{trade.orderStatus.status} as {trade_dict(trade)}")
        if trade.isDone() and not confirmed.is_set():
            raise ToolError(f"the order is {trade.orderStatus.status}; the change did not apply: "
                            f"{trade_dict(trade)}")
        if not (confirmed.is_set() and carries_change()):
            raise ToolError(f"IBKR has not confirmed the change within 8 s; the order reads "
                            f"{trade_dict(trade)}")
        return trade_dict(trade, conn.client_id, errs)
    return await call(conn, go)


async def cancel_order(conn, order_id: int | None = None, perm_id: int | None = None) -> dict:
    """Cancel an open order this server placed (by order_id, or perm_id).
    Orders placed by other programs on the account are refused, never
    cancelled."""
    async def go(ib):
        trade, why = await find_order(ib, conn, order_id, perm_id)
        if trade is None:
            raise ToolError(why)
        ib.cancelOrder(trade.order)
        deadline = time.time() + 8
        while time.time() < deadline and not trade.isDone():
            await asyncio.sleep(0.1)
        return trade_dict(trade, conn.client_id)
    return await call(conn, go)


async def cancel_my_orders(conn) -> list:
    """Cancel every open order this server's client id placed. Orders placed
    by other programs on the account are left alone."""
    async def go(ib):
        mine = [t for t in ib.openTrades() if t.order.clientId == conn.client_id]
        for t in mine:
            ib.cancelOrder(t.order)
        deadline = time.time() + 8
        while time.time() < deadline and not all(t.isDone() for t in mine):
            await asyncio.sleep(0.1)
        return [trade_dict(t, conn.client_id) for t in mine]
    return await call(conn, go)


async def open_orders(conn, all_clients: bool = True) -> list:
    """Open orders. all_clients = true lists every client's open orders on
    the account (each marked mine true/false); false lists only this
    server's."""
    async def go(ib):
        if all_clients:
            trades = await all_open_orders(ib)
            seen = {(t.order.clientId, t.order.orderId, t.order.permId) for t in trades}
            # Only this connection's own orders are added from its cache: it is
            # sent status for those alone, so another client's order it once saw
            # stays "open" in the cache after it is cancelled or filled.
            trades += [t for t in ib.openTrades() if t.order.clientId == conn.client_id
                       and (t.order.clientId, t.order.orderId, t.order.permId) not in seen]
        else:
            trades = [t for t in ib.openTrades() if t.order.clientId == conn.client_id]
        return [trade_dict(t, conn.client_id) for t in trades if t.orderStatus.status in WORKING
                or not t.isDone()]
    return await call(conn, go)


async def completed_orders(conn, api_only: bool = False, limit: int = 100) -> list:
    """Today's filled, cancelled and rejected orders on the account (all
    clients; api_only leaves out orders entered in TWS / the web portal)."""
    async def go(ib):
        trades = await ib.reqCompletedOrdersAsync(bool(api_only))
        return [trade_dict(t, conn.client_id) for t in trades[-max(1, int(limit)):]]
    return await call(conn, go)


async def get_order(conn, order_id: int | str | None = None, perm_id: int | str | None = None) -> dict:
    """One order by perm_id (any client's) or order_id (this connection's),
    whatever its status: this session's orders, then every client's open
    orders, then those completed today. IBKR lists nothing older."""
    if order_id is None and perm_id is None:
        raise ToolError("give order_id or perm_id")
    try:
        perm = None if perm_id is None else int(perm_id)
        oid = None if order_id is None else int(order_id)
    except (TypeError, ValueError):
        raise ToolError(f"IBKR order ids are numbers, got {perm_id if perm_id is not None else order_id!r}")

    def match(t):
        if perm is not None:
            return t.order.permId == perm
        return t.order.orderId == oid and t.order.clientId == conn.client_id

    async def go(ib):
        for t in ib.trades():
            if match(t):
                return trade_dict(t, conn.client_id)
        for t in await all_open_orders(ib):
            if match(t):
                return trade_dict(t, conn.client_id)
        for t in await ib.reqCompletedOrdersAsync(False):
            if match(t):
                return trade_dict(t, conn.client_id)
        raise ToolError(f"IBKR lists no order {perm if perm is not None else oid}: it lists open orders and "
                        "those completed today")
    return await call(conn, go)


async def executions(conn, symbol: str = "", sec_type: str = "", since: str = "", mine_only: bool = False) -> list:
    """Executions (fills) on the account, with commission and realized P&L:
    today's by default, or since "YYYYMMDD HH:MM:SS" (IBKR keeps up to 7
    days). Filter by symbol / sec_type; mine_only keeps this server's."""
    async def go(ib):
        f = ExecutionFilter(symbol=symbol.upper(), secType=sec_type.upper(), time=since)
        if mine_only:
            f.clientId = conn.client_id
        fills = await ib.reqExecutionsAsync(f)
        # IBKR sends each execution's commission report once per connection,
        # and ib_async keeps it on the session's own Fill (ib.fills()), not on
        # the copies reqExecutions returns. A report can trail its execution.
        def reports():
            return {f.execution.execId: f.commissionReport for f in ib.fills()
                    if f.commissionReport and f.commissionReport.execId}
        deadline = time.time() + 3
        while time.time() < deadline and any(fl.execution.execId not in reports() for fl in fills):
            await asyncio.sleep(0.1)
        by_exec = reports()
        rows = []
        for fl in fills:
            e = fl.execution
            cr = by_exec.get(e.execId)
            rows.append({k: v for k, v in {
                "time": iso(fl.time or e.time), "contract": contract_dict(fl.contract), "side": e.side,
                "shares": num(e.shares), "price": num(e.price), "exchange": e.exchange,
                "order_id": e.orderId, "perm_id": e.permId, "client_id": e.clientId,
                "order_ref": e.orderRef or None, "exec_id": e.execId,
                "commission": num(cr.commission) if cr else None,
                "realized_pnl": num(cr.realizedPNL, 2) if cr else None,
                "mine": e.clientId == conn.client_id}.items() if v is not None})
        rows.sort(key=lambda r: r.get("time") or "")
        return rows
    return await call(conn, go)


async def close_position(conn, contract: dict, quantity: float | None = None, order_type: str = "MKT",
                         limit_price: float | None = None, tif: str = "DAY",
                         outside_rth: bool = False) -> dict:
    """Close (or reduce) an account position in one contract: sells a long,
    buys back a short. quantity defaults to the whole account position and is
    capped at it. This server's own open orders on the contract are cancelled
    first so a resting stop or target cannot fill on top of the close; other
    programs' orders are listed in the result, never cancelled. Outside
    regular hours use order_type LMT with limit_price and outside_rth."""
    async def go(ib):
        c, _ = await resolve(ib, contract)
        held = sum(p.position for p in await held_positions(ib) if p.contract.conId == c.conId)
        if not held:
            raise ToolError(f"no position in {contract_dict(c)}")
        qty = abs(held) if quantity is None else min(float(quantity), abs(held))
        if qty <= 0:
            raise ToolError("quantity must be positive")
        # Built, and so checked, before anything is cancelled: a refusal
        # after the cancels would leave the position without its stop.
        order = build_order("SELL" if held > 0 else "BUY", qty, order_type, limit_price=limit_price,
                            tif=tif, outside_rth=outside_rth)
        mine = [t for t in ib.openTrades()
                if t.contract.conId == c.conId and t.order.clientId == conn.client_id]
        for t in mine:
            ib.cancelOrder(t.order)
        deadline = time.time() + 8
        while time.time() < deadline and not all(t.isDone() for t in mine):
            await asyncio.sleep(0.1)
        if not all(t.isDone() for t in mine):
            # Sent beside one still working, the two could sell twice what is held.
            raise ToolError(f"{sum(not t.isDone() for t in mine)} of your own orders on {contract_dict(c)} were still "
                            f"working 8 s after their cancel was sent; the close was not sent")
        others = [t for t in await all_open_orders(ib)
                  if t.contract.conId == c.conId and t.order.clientId != conn.client_id
                  and not t.isDone()]
        # Read again: what was cancelled, or another program's order, can have
        # filled since, and selling the first count would open a short.
        left = sum(p.position for p in await held_positions(ib) if p.contract.conId == c.conId)
        if left * held <= 0:
            raise ToolError(f"the position in {contract_dict(c)} closed while this was being sent; nothing was sent")
        order.totalQuantity = min(qty, abs(left))
        if c.secType in ("STK", "OPT"):
            c.exchange = "SMART"
        [trade], errors = await submit(ib, [(c, order)])
        why = rejection(trade, errors[trade.order.orderId])
        if why:
            raise ToolError(f"IBKR rejected the close: {why}")
        out = {"position_before": held,
               "close_order": trade_dict(trade, conn.client_id, errors[trade.order.orderId]),
               "cancelled_own_orders": [t.order.orderId for t in mine]}
        if others:
            out["other_clients_open_orders"] = [trade_dict(t, conn.client_id) for t in others]
        return out
    return await call(conn, go)


async def exercise_option(conn, contract: dict, quantity: int, lapse: bool = False,
                          override: bool = False) -> dict:
    """Exercise (or, lapse = true, let lapse) long option / futures option
    contracts held in the account. override = true exercises even when IBKR's
    rules would not (e.g. out of the money)."""
    async def go(ib):
        c, _ = await resolve(ib, contract)
        if c.secType not in ("OPT", "FOP"):
            raise ToolError("exercise_option needs an OPT or FOP contract")
        held = sum(p.position for p in await held_positions(ib) if p.contract.conId == c.conId)
        if held <= 0:
            raise ToolError(f"no long position in {contract_dict(c)} (held {held})")
        if int(quantity) > held:
            raise ToolError(f"quantity {quantity} exceeds the {held:g} held")
        if c.exchange in ("", "SMART"):
            details = await ib.reqContractDetailsAsync(Contract(conId=c.conId))
            listing = details[0].contract.exchange if details else ""
            c.exchange = listing if listing and listing != "SMART" else (c.exchange or "SMART")
        with ErrorTrap(ib) as trap:
            ib.exerciseOptions(c, 2 if lapse else 1, int(quantity), account_id(ib), 1 if override else 0)
            await asyncio.sleep(3)
            errors = sum(trap.by_req.values(), [])
        if errors:
            raise ToolError(f"IBKR refused the exercise: {errors}")
        return {"contract": contract_dict(c), "action": "lapse" if lapse else "exercise",
                "quantity": int(quantity), "submitted": True}
    return await call(conn, go)



# ── the backend the daemon loads ─────────────────────────────────────

TOOLS = {f.__name__: f for f in (
    status, account, positions, search_symbols, contract_details, market_status,
    get_market_schedule, quote, depth, bars, option_chain, option_quotes, option_calc, scanner,
    news, news_article, place_order, preview_order, place_bracket_order, modify_order,
    cancel_order, cancel_my_orders, open_orders, completed_orders, get_order, executions, close_position,
    exercise_option)}

CANONICAL_KEYS = ("sec_type", "symbol", "exchange", "currency", "expiry", "strike", "right",
                  "multiplier", "local_symbol", "trading_class")


class Backend:
    """IBKR for the daemon: one connection per role, each on the fixed client
    id broker.toml gives it under [ibkr.roles]."""

    name = "ibkr"

    def __init__(self, cfg, state_dir, emit):
        global BRACKET_CONN
        roles = dict(cfg.get("roles") or {})
        if "trader" not in roles:
            raise ValueError("broker.toml [ibkr.roles] needs trader = <client id>")
        CFG.clear()
        CFG.update(cfg)
        CFG["state_dir"] = os.path.join(state_dir, "ibkr")
        # The crypto venue this account is permitted on (PAXOS or ZEROHASH:
        # IBKR lists a coin at each under a different con_id), used when a
        # spec names no exchange.
        DEFAULT_EXCHANGE["CRYPTO"] = str(cfg.get("crypto_exchange") or "PAXOS").upper()
        os.makedirs(CFG["state_dir"], exist_ok=True)
        self.emit = emit
        self.conns = {}
        held = {}
        for role, cid in roles.items():
            cid = int(cid)
            if cid in held:
                raise ValueError(f"broker.toml [ibkr.roles]: {role} and {held[cid]} share client id {cid}")
            held[cid] = role
            conn = IBKRConnection(cfg["host"], cfg["port"], cid, jts_ini=cfg["jts_ini"])
            conn.on_connect.append(set_data_type)
            conn.on_connect.append(self.watcher(role, conn))
            conn.on_connect.append(self.ticker(role, conn))
            conn.on_drop.append(self.dropper(role, conn))
            self.conns[role] = conn
        BRACKET_CONN = self.conns["trader"]
        # Read for its market data alone (broker.toml [broker] data_backend),
        # the account behind this Gateway is not this instance's: no bracket
        # is completed on it and no order tool runs.
        self.data_only = bool(cfg.get("data_only"))
        if not self.data_only:
            BRACKET_CONN.on_connect.append(watch_brackets)

    def watcher(self, role, conn):
        """Runs on every (re)connect: report the link up and forward order
        status changes, executions, and each execution's commission report (a
        message of its own after it, with the P&L) as events. A reconnect is a
        fresh IB(), so the handlers are attached each time."""
        def on_connect(ib):
            self.emit("connection", {"role": role, "connection": conn.client_id, "state": "up",
                                     "reconnects": conn.reconnects})

            def on_status(trade):
                self.emit("order_status", {"role": role, "connection": conn.client_id,
                                           "order": trade_dict(trade, conn.client_id)})

            def fill_row(fill):
                e = fill.execution
                return {"role": role, "connection": conn.client_id, "exec_id": e.execId,
                        "time": iso(fill.time or e.time), "contract": contract_dict(fill.contract),
                        "side": e.side, "shares": num(e.shares), "price": num(e.price),
                        "order_id": e.orderId, "perm_id": e.permId, "client_id": e.clientId,
                        "order_ref": e.orderRef or None}

            def on_exec(trade, fill):
                self.emit("fill", fill_row(fill))

            def on_report(trade, fill, report):
                self.emit("fill_report", {**fill_row(fill), "commission": num(report.commission),
                                          "realized_pnl": num(report.realizedPNL, 2)})

            ib.orderStatusEvent += on_status
            ib.execDetailsEvent += on_exec
            ib.commissionReportEvent += on_report
        return on_connect

    def ticker(self, role, conn):
        """Runs on every (re)connect: the contracts this connection watches
        are subscribed again (a reconnect is a fresh IB(), which holds
        nothing), and each update is pushed as a `tick` event. An IBKR error
        that ends a watched contract's data is pushed as `tick_error`."""
        def on_connect(ib):
            held = WATCHES.setdefault(conn.client_id, {})

            def on_pending(tickers):
                for t in tickers:
                    entry = held.get(t.contract.conId)
                    if entry is not None and entry["ticker"] is t:
                        self.emit("tick", {"role": role, **tick_dict(t)})

            def on_error(req_id, code, text, contract):
                if code in DATA_ERRORS and contract is not None and contract.conId in held:
                    self.emit("tick_error", {"role": role, "native_id": str(contract.conId),
                                             "error": f"IBKR error {code}: {text}"})

            ib.pendingTickersEvent += on_pending
            ib.errorEvent += on_error
            for entry in held.values():
                hold(ib, entry)
        return on_connect

    def dropper(self, role, conn):
        def on_drop():
            self.emit("connection", {"role": role, "connection": conn.client_id, "state": "down"})
        return on_drop

    async def watch(self, role, specs):
        """Hold a market-data subscription to each native spec on the role's
        connection; its updates arrive as `tick` events."""
        return await watch(self.connection(role), specs)

    async def unwatch(self, role, native_ids):
        return await unwatch(self.connection(role), native_ids)

    def start(self, timeout=30):
        """Connect every role. A refused client id raises (the daemon does not
        start on someone else's id); any other failure is logged and the
        connection keeps retrying on its own thread."""
        for conn in self.conns.values():
            try:
                conn.start(timeout)
            except ClientIdInUse:
                raise
            except Exception as exc:
                log.error("[%s] not connected yet (%r); retrying in the background", conn.name, exc)

    def stop(self):
        for conn in self.conns.values():
            conn.stop()

    def connection(self, role):
        try:
            return self.conns[role]
        except KeyError:
            raise ToolError(f"unknown role {role!r}; broker.toml [ibkr.roles] has {sorted(self.conns)}")

    def by_client(self, client_id):
        return next((c for c in self.conns.values() if c.client_id == int(client_id)), None)

    async def call_tool(self, role, tool, args, client_id=None):
        """Run a tool on the role's connection, or on the connection holding
        client_id when this backend holds it (an order is modified or
        cancelled on the connection that placed it)."""
        if self.data_only and tool in CHANGES_ACCOUNT:
            raise ToolError(f"{tool}: IBKR is this instance's market data only; no order is sent there")
        fn = TOOLS[tool]
        conn = self.by_client(client_id) if client_id is not None else None
        return await fn(conn or self.connection(role), **args)

    def identify(self, d):
        """(native id, canonical fields) for a contract dict, else None."""
        if isinstance(d, dict) and d.get("con_id") and d.get("sec_type"):
            return str(d["con_id"]), {k: d.get(k) for k in CANONICAL_KEYS}
        return None

    def native_spec(self, instrument, native_id):
        """The contract spec this backend takes for one of the broker's
        instruments: its con_id when mapped, else the canonical fields (a
        futures root, resolved to the front month as a symbol is)."""
        if native_id:
            return {"con_id": int(native_id)}
        return {k: instrument[k] for k in ("symbol", "sec_type", "exchange", "currency") if instrument.get(k)}

    def order_identity(self, d):
        """(perm_id, order_id, client_id) for a trade dict, else None."""
        if isinstance(d, dict) and d.get("perm_id") and "status" in d and "action" in d:
            return str(d["perm_id"]), d.get("order_id"), d.get("client_id")
        return None

    def account_ids(self):
        for conn in self.conns.values():
            ib = conn.ib
            if ib is not None:
                try:
                    ids = [a for a in ib.managedAccounts() if a]
                except Exception:
                    continue
                if ids:
                    return ids
        return []

    def health(self):
        return {role: {"client_id": c.client_id, "healthy": bool(c.healthy and c.alive()),
                       "reconnects": c.reconnects, "connected_at": c.connected_at,
                       "error": repr(c.connect_error) if c.connect_error else None}
                for role, c in self.conns.items()}
