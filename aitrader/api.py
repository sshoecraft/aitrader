"""aitrader API — the dashboard's backend (FastAPI).

PURE INFRASTRUCTURE. Everything it shows comes from the broker daemon's
database (broker.db), which the daemon's recorder keeps current — account,
positions and open orders every 30 s, executions every 5 min, an equity
snapshot every 15 min — plus the daemon's action log. Its two controls, close
a position and cancel an order, are the owner's hands on the account; they go
through the same broker daemon the trader uses, as the `dashboard` role, and
decide nothing.

Matches the contract ui/src/api.ts expects (the UI reaches the API on
api_port, default 2499).

Run: aitrader-api  (host/port from settings.toml: api_host, api_port=2499)
"""

__version__ = "1.0.0"

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import tomllib
import tomli_w
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import aitrader
from aitrader.broker import BrokerError, client
from aitrader.broker import config as broker_config
from aitrader.broker import db
from aitrader.config import settings, DEFAULTS
from aitrader.timeutil import utcnow, utcnow_iso, to_et, UTC, parse_iso, et_day_start_iso

app = FastAPI(title="aitrader API", version=__version__)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

DB = None
DB_LOCK = threading.Lock()

# The benchmark series (VTI by default) for the dashboard's relative-performance
# overlay comes from a BROKER-INDEPENDENT source, NOT the node's broker feed.
# Reasons: (1) a benchmark is one shared reference — two nodes must never disagree
# on the same VTI; sourcing it per-broker made atrader (Alpaca tape, incl.
# pre/post) and itrader (IBKR RTH feed) rebase to different bars and report
# different VTI%. (2) An IBKR-only node has no Alpaca feed at all. Yahoo's keyless
# v8 chart endpoint gives the same series everywhere. Cached per (symbol, period)
# so the polling dashboard doesn't hammer Yahoo; only successful fetches are cached
# (an empty/failed pull retries next poll).
BENCHMARK_TTL = 60.0
_benchmark_cache = {}
_benchmark_lock = threading.Lock()

# UI chart period -> Yahoo (range, interval). Keyed on the PERIOD, not the bar
# timeframe, so 1W vs 2W (both hourly) and 1M..1Y (all daily) get the right span.
YAHOO_RANGE_INTERVAL = {
    "1D": ("1d", "5m"),
    "2D": ("5d", "5m"),     # Yahoo has no 2-day range; the chart samples what it needs
    "1W": ("5d", "60m"),
    "2W": ("1mo", "60m"),
    "1M": ("1mo", "1d"),
    "3M": ("3mo", "1d"),
    "6M": ("6mo", "1d"),
    "1Y": ("1y", "1d"),
}


def fetch_benchmark_bars(symbol, period):
    """Broker-independent benchmark bars from Yahoo's keyless v8 chart endpoint,
    RTH-only, normalized to the same {t,o,h,l,c,v} shape /bars returns (t = epoch
    seconds). Cached per (symbol, period) for BENCHMARK_TTL; failures return []
    (uncached) so the overlay degrades to no line rather than erroring."""
    sym = (symbol or "VTI").upper()
    rng, interval = YAHOO_RANGE_INTERVAL.get(period, ("1d", "5m"))
    key = (sym, period)
    now = time.time()
    with _benchmark_lock:
        hit = _benchmark_cache.get(key)
        if hit and (now - hit["ts"]) < BENCHMARK_TTL:
            return hit["bars"]
    bars = []
    try:
        import requests
        r = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
            params={"range": rng, "interval": interval, "includePrePost": "false"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=8,
        )
        r.raise_for_status()
        result = (r.json().get("chart", {}).get("result") or [None])[0]
        if result:
            ts = result.get("timestamp") or []
            q = (result.get("indicators", {}).get("quote") or [{}])[0]
            opens, highs = q.get("open") or [], q.get("high") or []
            lows, closes, vols = q.get("low") or [], q.get("close") or [], q.get("volume") or []
            for i, t in enumerate(ts):
                c = closes[i] if i < len(closes) else None
                if c is None:
                    continue  # Yahoo pads non-trading slots with nulls — skip them
                bars.append({
                    # ISO-8601 UTC string (NOT bare epoch) so it's a drop-in for the
                    # broker /bars `t` format the UI's dayKey()/lastSessionBars() parse
                    # by leading YYYY-MM-DD. A bare epoch made dayKey fall through, so
                    # the off-hours "Mode B" session grouping kept only 1 bar and the
                    # VTI line vanished off-hours. See ccmemory benchmark-broker-independent-yahoo.
                    "t": datetime.fromtimestamp(int(t), tz=UTC).isoformat(),
                    "o": opens[i] if i < len(opens) and opens[i] is not None else c,
                    "h": highs[i] if i < len(highs) and highs[i] is not None else c,
                    "l": lows[i] if i < len(lows) and lows[i] is not None else c,
                    "c": c,
                    "v": vols[i] if i < len(vols) and vols[i] is not None else 0,
                })
    except Exception:
        bars = []
    if bars:
        with _benchmark_lock:
            _benchmark_cache[key] = {"ts": now, "bars": bars}
    return bars




def broker_db():
    """broker.db, read-only, opened once the daemon has created it."""
    global DB
    with DB_LOCK:
        if DB is None:
            DB = db.connect(broker_config.db_path(broker_config.load()), readonly=True)
        return DB


# ── shape helpers (match trader-ui parsers) ───────────────────────────────

# ISO-4217 codes we treat as fiat for pair detection. A factual list, not a
# judgment: it only decides whether a symbol is a currency pair, never anything
# about the trade. Crypto pairs (BTC/USD) are excluded by construction — the
# reciprocal of a crypto quote is not a thing anyone reads.
FIAT_CODES = frozenset(
    "USD EUR JPY GBP CHF AUD NZD CAD SEK NOK DKK HKD SGD CNH CNY MXN ZAR TRY "
    "PLN CZK HUF ILS KRW INR".split())


def fx_inverse(symbol, qty, price):
    """The SAME position expressed in the reciprocal pair, or None if not FX.

    IBKR reports an FX position in its own normalized quote, so a short USD/JPY
    arrives as a LONG JPY/USD 16,357,968 — true, but the reciprocal of how the
    agent traded, reasons and journals it. Both statements describe one position;
    showing only one of them means a human has to invert in their head to
    reconcile the dashboard with the journal, which is exactly the gap that hid a
    working stop.

    Pure arithmetic on broker truth — it never overrides what the broker
    reported, it adds the other way of saying it:
        qty is in the pair's BASE currency, so the reciprocal pair's base
        quantity is |qty| x price, and its price is 1/price.
    """
    parts = str(symbol or "").upper().split("/")
    if len(parts) != 2:
        return None
    base, quote = parts
    if base not in FIAT_CODES or quote not in FIAT_CODES:
        return None
    try:
        qty = float(qty or 0)
        price = float(price or 0)
    except (TypeError, ValueError):
        return None
    if price <= 0 or qty == 0:
        return None
    return {
        "symbol": f"{quote}/{base}",
        "side": "short" if qty > 0 else "long",
        "qty": abs(qty) * price,
        "price": 1.0 / price,
    }



# The heat totals per class; an options position counts in the total only.
HEAT_BUCKETS = {"us_equity": "stock", "crypto": "crypto", "forex": "forex", "futures": "futures"}

ASSET_CLASS_MAP = {"STK": "us_equity", "CRYPTO": "crypto", "CASH": "forex", "FUT": "futures",
                   "CONTFUT": "futures", "OPT": "options", "FOP": "options"}

# The broker's order types in the words the protective-order matcher and the
# UI use.
ORDER_TYPES = {"MKT": "market", "LMT": "limit", "STP": "stop", "STP LMT": "stop_limit",
               "TRAIL": "trailing_stop", "TRAIL LIMIT": "trailing_stop_limit"}


def display_symbol(contract):
    if contract.get("sec_type") == "CASH":
        return f"{contract.get('symbol')}/{contract.get('currency')}"
    return contract.get("symbol") or ""


def session_open(hours, zone, now=None):
    """Whether `now` falls inside one of the broker's published trading-hours
    segments ("20261029:1700-20261030:1600;20261031:CLOSED", in `zone`).
    None when there are no hours or the zone is unknown."""
    if not hours or not zone:
        return None
    try:
        tz = ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        return None
    now = now or utcnow()
    for seg in hours.split(";"):
        if "CLOSED" in seg or "-" not in seg:
            continue
        a, _, b = seg.partition("-")
        try:
            start = datetime.strptime(a, "%Y%m%d:%H%M").replace(tzinfo=tz)
            end = datetime.strptime(b, "%Y%m%d:%H%M").replace(tzinfo=tz)
        except ValueError:
            continue
        if start <= now < end:
            return True
    return False


def map_position(p):
    """A recorded broker position (with its contract details) -> the Position
    shape the UI expects. Prices are restated in the units the contract is
    QUOTED in, which is cents for grains, softs and livestock: IBKR's
    portfolio market price for those is dollars per unit and its average cost
    is dollars per contract (a short MZW read 6.2715 beside a 646 stop and a
    628.35 entry, and the dashboard put the stop 100x away). The quoted price
    is restated from market value, which is dollars for every contract, over
    dollars per quoted point (multiplier / price magnifier)."""
    c = p.get("contract") or {}
    info = p.get("details") or {}
    sec = c.get("sec_type") or "STK"
    qty = float(p.get("position") or 0)
    avg_cost = float(p.get("avg_cost") or 0)
    cur = float(p.get("market_price") or 0)
    mv = float(p.get("market_value") or 0)
    upl = float(p.get("unrealized_pnl") or 0)
    mult = float(c.get("multiplier") or 0) or 1.0
    if sec in ("FUT", "CONTFUT"):
        point = mult / float(info.get("price_magnifier") or 1)
        if qty and mv:
            cur = abs(mv / (qty * point))
        avg = avg_cost / point
    elif sec in ("OPT", "FOP"):
        avg = avg_cost / mult
    else:
        avg = avg_cost
    cost = qty * avg_cost
    symbol = display_symbol(c)
    return {
        "symbol": symbol,
        "instrument_id": c.get("instrument_id"),
        "inverse": fx_inverse(symbol, qty, cur),
        "qty": qty, "avg_entry_price": avg, "current_price": cur,
        "market_value": mv, "unrealized_pl": upl,
        # |cost|: a short's cost basis is negative, and the signed division
        # showed a winning short as a percentage loss.
        "unrealized_plpc": (upl / abs(cost)) if cost else 0,
        "side": "long" if qty >= 0 else "short",
        "cost_basis": cost,
        "asset_class": ASSET_CLASS_MAP.get(sec, "us_equity"),
        "expiry": c.get("expiry") or "",
        # no risk engine here:
        "stop": 0, "has_broker_stop": False, "trail": None, "limit_price": 0,
        "has_broker_limit": False, "heat": 0, "to_stp": 0, "to_lim": 0,
        "sector": info.get("category"), "industry": info.get("industry"),
        # Inside this contract's own published session right now (null when
        # the broker gave no hours).
        "open_now": session_open(info.get("trading_hours"), info.get("time_zone")),
    }


def map_order(o):
    c = o.get("contract") or {}
    ot = o.get("order_type") or ""
    trailing = ot.startswith("TRAIL")
    return {
        "id": str(o.get("perm_id") or o.get("order_id") or ""),
        "symbol": display_symbol(c),
        "side": (o.get("action") or "").lower(),
        "type": ORDER_TYPES.get(ot, ot.lower()),
        "qty": float(o.get("quantity") or 0),
        # A trailing stop's current (ratcheted) trigger is its stop price.
        "stop_price": float((o.get("trail_stop_price") if trailing else o.get("stop_price")) or 0),
        "limit_price": float(o.get("limit_price") or 0),
        "trail_percent": o.get("trail_percent"),
        "trail_amount": o.get("trail_amount"),
        "status": o.get("status", ""),
        "order_ref": o.get("order_ref") or "",
        "client_id": o.get("client_id"),
        "expiry": c.get("expiry") or "",
    }


OPEN_ORDER_STATUSES = {
    "new", "accepted", "held", "pending_new", "pending_cancel", "pendingcancel",
    "submitted", "presubmitted", "pendingsubmit", "partially_filled",
    # ib_async classes ValidationError as an ACTIVE state — IBKR warned about
    # the order, it did not refuse it ("DO NOT delete the trade object because
    # the order is STILL LIVE at the broker"). The broker layer now translates
    # it before the dashboard sees it, but this set is the second line of
    # defence: while it was missing, a resting protective stop rendered as no
    # stop at all, and a position showed unprotected when it was not.
    "validationerror",
}


def enrich_positions_with_protective_orders(positions, orders):
    """Standalone stop/limit orders aren't bracket-attached, so they don't render
    in the per-position Stop/Limit columns. Link each OPEN protective order to its
    position (same symbol, OPPOSITE side — a long is protected by a sell stop) and
    fill the position's stop/limit fields. Pure mechanical matching against broker
    truth — also confirms a stop is actually live (no match → stays '--').

    Also match on expiry when the position carries one (futures): two
    positions can share one canonical symbol after a roll (see ibkr.py
    held_contracts), and matching by symbol+side alone would attach the same
    order to both, or the wrong one, rather than leaving the unmatched leg
    correctly showing as unprotected."""
    opens = [o for o in orders if str(o.get("status", "")).lower() in OPEN_ORDER_STATUSES]
    for p in positions:
        sym = str(p.get("symbol", "")).replace("/", "").upper()
        pos_expiry = p.get("expiry") or ""
        is_long = float(p.get("qty") or 0) >= 0
        protective_side = "sell" if is_long else "buy"
        cur = float(p.get("current_price") or 0)
        for o in opens:
            osym = str(o.get("symbol", "")).replace("/", "").upper()
            # FX: IBKR reports the POSITION in its normalized quote while the
            # ORDER keeps the pair as traded — a short USD/JPY shows as a long
            # JPY/USD, protected by a BUY USD/JPY stop. Symbol-only matching left
            # a genuinely protected position rendering as naked (and, via
            # compute_heat's no-stop branch, at full notional heat). An inverted
            # pair inverts all three things together: the symbol, the protective
            # SIDE, and the quote the stop price is expressed in.
            inverted = False
            if osym != sym:
                if (len(sym) == 6 and sym.isalpha()
                        and osym == sym[3:] + sym[:3]):
                    inverted = True
                else:
                    continue
            want = protective_side
            if inverted:
                want = "buy" if protective_side == "sell" else "sell"
            if str(o.get("side", "")).lower() != want:
                continue
            if pos_expiry and o.get("expiry") and o.get("expiry") != pos_expiry:
                continue
            otype = str(o.get("type", "")).lower()
            sp = float(o.get("stop_price") or 0)
            lp = float(o.get("limit_price") or 0)
            # Re-express an inverted pair's prices in the position's own quote,
            # or every downstream number (stop vs current_price, to_stp, heat)
            # compares 165.60 against 0.0061.
            if inverted:
                sp = (1.0 / sp) if sp > 0 else 0.0
                lp = (1.0 / lp) if lp > 0 else 0.0
            if "stop" in otype and sp > 0:
                p["stop"] = sp
                p["has_broker_stop"] = True
                # A trailing stop reports its CURRENT ratcheted trigger as
                # stop_price, so everything above is already right; `trail` is
                # the distance it keeps behind the high-water mark, and it now
                # has a broker source (it did not before the order type
                # existed). Percent when that is how it was placed, else the
                # price-unit amount.
                trail = o.get("trail_percent") or o.get("trail_amount")
                if "trailing" in otype and trail:
                    p["trail"] = float(trail)
                if cur > 0:
                    # Progress toward the stop, NOT remaining distance: 100% = price
                    # is AT the stop, >100% = price has crossed PAST it (breached).
                    # Signed by side (stop/cur for a long, cur/stop for a short) so a
                    # breached stop reads as >1 instead of looking like cushion left —
                    # the old abs(cur-sp)/cur hid the sign (a stop 1% above a long's
                    # price was indistinguishable from 1% of room below it).
                    p["to_stp"] = (sp / cur) if is_long else (cur / sp)
            elif otype == "limit" and lp > 0:
                p["limit_price"] = lp
                p["has_broker_limit"] = True
                if cur > 0:
                    p["to_lim"] = abs(lp - cur) / cur


def enrich_positions_with_heat(positions, equity):
    """Risk-at-stop as a fraction of account equity — DISPLAY-ONLY observability
    for the dashboard, derived purely from broker truth. This is NOT a risk
    budget, cap, or gate: nothing here constrains a decision, and the agent never
    reads this API (it acts through MCP tools). It's a mechanical derivation in
    the same class as the existing `to_stp`/sector enrichment, so it stays on the
    infra side of the hard boundary (CLAUDE.md §2). See memory `heat-observability`.

    Dollars at risk per position:
      • no live protective stop → |market_value| (the whole position is exposed —
        market_value already embeds the futures multiplier, so this is true
        notional for every asset class; no stop = max heat).
      • a live protective stop on the CORRECT side → the loss if stopped out:
            |market_value| × distance_to_stop / current
      • a stop that has CROSSED to the wrong side (price already past it — e.g. a
        pre-market gap below a long's stop that can't trigger until the regular
        open) → |market_value|, same as unprotected. Such a stop caps nothing at a
        known level: it becomes a market order at the next open and fills wherever
        price is. Reporting 0 risk there (the old max(0, …) floor did) is backwards.
    heat = at_risk / equity. Returns the per-class + total aggregate for the
    top-level `heat` object; also writes each position's own `heat`."""
    buckets = {"stock": 0.0, "crypto": 0.0, "forex": 0.0, "futures": 0.0}
    total = 0.0
    for p in positions:
        mv = abs(float(p.get("market_value") or 0))
        cur = float(p.get("current_price") or 0)
        at_risk = mv
        if p.get("has_broker_stop") and cur > 0:
            stop = float(p.get("stop") or 0)
            is_long = str(p.get("side")) == "long" or float(p.get("qty") or 0) >= 0
            dist = (cur - stop) if is_long else (stop - cur)
            # dist > 0 → stop is on the protective side; risk is the fall to it.
            # dist <= 0 → stop has crossed to the wrong side (breached); it protects
            # at no known level, so treat as unprotected (full notional at risk)
            # rather than flooring to 0 and calling a breached position "no risk".
            at_risk = mv * (dist / cur) if dist > 0 else mv
        p["heat"] = (at_risk / equity) if equity > 0 else 0.0
        total += at_risk
        bucket = HEAT_BUCKETS.get(p.get("asset_class"))
        if bucket in buckets:
            buckets[bucket] += at_risk

    def frac(x):
        return (x / equity) if equity > 0 else 0.0

    return {
        "total_heat": frac(total),
        "stock_heat": frac(buckets["stock"]),
        "crypto_heat": frac(buckets["crypto"]),
        "forex_heat": frac(buckets["forex"]),
        "futures_heat": frac(buckets["futures"]),
        "position_count": len(positions),
    }




def market_flags():
    """Whether each asset class's market is open right now, from the exchange
    calendars (aitrader.sessions). A fact about the clock, not about any
    instrument; the trader's market_status answers from IBKR's hours."""
    from aitrader import sessions
    try:
        sched = sessions.week_schedule(utcnow(), 1, ("stock", "futures", "forex", "crypto"))
    except Exception:
        return {}
    classes = sched["classes"]
    flags = {k: bool(v.get("open_now")) for k, v in classes.items() if "open_now" in v}
    flags["options"] = flags.get("stock")
    return flags


EMPTY_HEAT = {"total_heat": 0, "stock_heat": 0, "crypto_heat": 0, "forex_heat": 0,
              "futures_heat": 0, "position_count": 0}


# ── control: close a position, cancel an order ────────────────────────────

def refresh_live():
    """Have the broker record now, so the next /status shows the action."""
    try:
        client.record()
    except BrokerError:
        pass


@app.post("/cancel/{perm_id}")
def cancel(perm_id: str):
    """Cancel one working order by perm_id. The broker sends the cancel on the
    connection that placed the order (IBKR lets only the placing client id
    cancel), so the trader's orders can be cancelled here."""
    try:
        result = client.call("cancel_order", {"perm_id": int(perm_id)}, role="dashboard")
    except (BrokerError, ValueError) as exc:
        return Response(f"{type(exc).__name__}: {exc}", status_code=502)
    refresh_live()
    return result


#: How long a Sell through the control plane is followed before it is answered.
SELL_WAIT_SEC = 15.0


def cancel_orders(orders):
    """(perm ids cancelled, [the orders that could not be, and why])."""
    cancelled, refused = [], []
    for o in orders:
        try:
            client.call("cancel_order", {"perm_id": int(o["perm_id"])}, role="dashboard")
            cancelled.append(o["perm_id"])
        except (BrokerError, KeyError, TypeError, ValueError) as exc:
            refused.append({"perm_id": o.get("perm_id"), "client_id": o.get("client_id"), "error": str(exc)})
    return cancelled, refused


def not_cancelled(cancelled, refused):
    return JSONResponse({"error": "working orders on this instrument could not be cancelled; "
                                  "the position was not closed",
                         "refused": refused, "cancelled": cancelled}, status_code=409)


def sell_by_control(instrument_id):
    """The Sell sent through the control plane, or None where it cannot be: no
    control plane here, or it is down. Asked first, not tried: after a Sell that
    got no answer, a second one straight to the broker could sell twice."""
    from aitrader.control import ControlError
    from aitrader.control import client as control
    try:
        if not control.health(timeout=3).get("healthy"):
            return None
    except (ControlError, ValueError):
        return None
    try:
        held = (db.live_read(broker_db()).get("positions") or {}).get("data") or []
    except Exception:                       # noqa: BLE001 -- the names only
        held = []
    contract = next((p["contract"] for p in held if (p.get("contract") or {}).get("instrument_id") == instrument_id),
                    {"instrument_id": instrument_id})
    # The plane's close cancels the trader's own orders and no one else's: one
    # left behind would fill after it and open a position the other way.
    try:
        rows = client.call("open_orders", {"all_clients": True}, role="trader")
    except BrokerError as exc:
        return Response(f"BrokerError: {exc}", status_code=502)
    cancelled, refused = cancel_orders([o for o in rows if not o.get("mine") and (o.get("contract") or {}).get(
        "instrument_id") == instrument_id])
    if refused:
        return not_cancelled(cancelled, refused)
    try:
        sent = control.sell(contract)
        until = time.monotonic() + SELL_WAIT_SEC
        while time.monotonic() < until:
            for r in control.reports(after=sent["alert"], wait=2.0):
                if r["task"] != sent["task"]:
                    continue
                if r["what"] == "refused":
                    return JSONResponse({"error": r["text"]}, status_code=502)
                if r["what"] in ("placed", "filled", "done"):
                    order = r.get("order") or {}
                    order = order.get("close_order") or order
                    if r["what"] == "done" and not r.get("fills"):
                        return JSONResponse({"error": r["text"]}, status_code=409)
                    return {"order_id": order.get("order_id") or f"task {sent['task']}", "perm_id": order.get("perm_id"),
                            "state": order.get("status") or r["what"], "task": sent["task"]}
            time.sleep(0.2)
    except ControlError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    return {"order_id": f"task {sent['task']}", "perm_id": None, "state": "sending", "task": sent["task"]}


@app.post("/sell")
def sell(instrument_id: int):
    """Close the whole position in one instrument at market: through the
    control plane where it runs, so that the sale is the trader's own in every
    record and it is told; else straight to the broker.

    Every working order on that instrument is cancelled first, on the
    connection that placed it: a stop left behind would fill after the close
    and open a position the other way. If any of them cannot be cancelled
    (placed by a program the broker holds no connection for), nothing is
    closed and the refusal is returned."""
    answer = sell_by_control(instrument_id)
    if answer is not None:
        refresh_live()
        return answer
    try:
        orders = client.call("open_orders", {"all_clients": True}, role="dashboard")
    except BrokerError as exc:
        return Response(f"BrokerError: {exc}", status_code=502)
    working = [o for o in orders if (o.get("contract") or {}).get("instrument_id") == instrument_id]
    cancelled, refused = cancel_orders(working)
    if refused:
        refresh_live()
        return not_cancelled(cancelled, refused)
    try:
        result = client.call("close_position", {"contract": {"instrument_id": instrument_id},
                                                "reason": "manual sell"}, role="dashboard")
    except BrokerError as exc:
        refresh_live()
        return JSONResponse({"error": str(exc), "cancelled": cancelled}, status_code=502)
    refresh_live()
    close = result.get("close_order") or {}
    return {"order_id": close.get("order_id"), "perm_id": close.get("perm_id"),
            "state": close.get("status"), "cancelled": cancelled, "close": result}


@app.get("/health")
def health():
    try:
        h = client.health()
    except BrokerError as exc:
        return {"status": "disconnected", "connected": False, "error": str(exc),
                "version": aitrader.__version__}
    return {"status": "ok" if h.get("healthy") else "degraded", "connected": bool(h.get("healthy")),
            "version": aitrader.__version__, "broker": h}


@app.get("/status")
def status():
    """The account as the broker daemon last recorded it. `as_of` is when;
    `error` is the last read's failure, if it failed (the data shown is then
    the last good read)."""
    try:
        live = db.live_read(broker_db())
    except Exception as exc:
        live = {}
        open_error = f"{type(exc).__name__}: {exc}"
    else:
        open_error = None
    acct_row = live.get("account") or {}
    summary = ((acct_row.get("data") or {}).get("summary")) or {}
    errors = [f"{k}: {r['error']}" for k, r in live.items()
              if k in ("account", "positions", "orders") and r.get("error")]
    if open_error:
        errors.append(open_error)
    if not summary:
        return {"connected": False, "error": "; ".join(errors) or "the broker has recorded no account yet",
                "positions": [], "orders": [], "account": {}, "available_types": market_flags(),
                "heat": EMPTY_HEAT, "version": aitrader.__version__, "last_sync": None, "as_of": None,
                "day_pl": 0}
    positions = [map_position(p) for p in ((live.get("positions") or {}).get("data") or [])]
    orders = [map_order(o) for o in ((live.get("orders") or {}).get("data") or [])]
    enrich_positions_with_protective_orders(positions, orders)
    equity = float(summary.get("NetLiquidation") or 0)
    cash = float(summary.get("TotalCashValue") or 0)
    # Settled cash is what's deployable today; unsettled is proceeds still in
    # settlement.
    settled_cash = float(summary.get("SettledCash") or cash)
    heat = enrich_positions_with_heat(positions, equity)
    as_of = acct_row.get("recorded_at")
    return {
        "connected": not errors,
        "error": "; ".join(errors) or None,
        "account": {
            "equity": equity, "cash": cash,
            "buying_power": float(summary.get("BuyingPower") or 0),
            "settled_cash": settled_cash,
            "unsettled_cash": round(cash - settled_cash, 2),
            "portfolio_value": equity,
        },
        "positions": positions,
        "orders": orders,
        "heat": heat,
        "available_types": market_flags(),
        "version": aitrader.__version__,
        "last_sync": as_of,
        "as_of": as_of,
        "day_pl": day_pl(equity),
    }


def day_pl(current_equity):
    """current equity minus the first equity snapshot of the current *trading
    day*, where "day" is the ET calendar day — NOT the UTC day.

    Snapshots are stored as UTC ISO strings, but the dashboard displays in ET
    (CLAUDE.md §6: all times UTC internally, display ET) and the market day is
    an ET day. A UTC-midnight boundary disagrees with the displayed day at the
    edges: a snapshot written late ET evening (already past UTC midnight) would
    be counted as the *next* day's baseline, mis-anchoring day P&L. So we take
    ET midnight of the current ET day and convert it back to a UTC instant for
    the `since` filter — the filter calendar then matches the display calendar.
    """
    first = db.equity_first_since(broker_db(), et_day_start_iso())
    return (current_equity - float(first)) if first else 0


# Rolling-window lengths (days) for portfolio_history periods that aren't a
# calendar boundary. 1A = "1 annum" — the name trader-ui's chart sends for 1Y.
PORTFOLIO_PERIOD_DAYS = {"1W": 7, "2W": 14, "1M": 30, "3M": 90, "6M": 180, "1Y": 365, "1A": 365}


def portfolio_since(period):
    """Lower-bound UTC-ISO timestamp for a portfolio_history period, or None for
    'ALL' (no bound). Ported from trader's resolve logic, ET-aware to match the
    display calendar: 1D = since ET midnight today (like day_pl, and like the UI's
    "1D = since local midnight" intent — NOT a broker 'last session'); 2D = since ET
    midnight yesterday (warrior's 2D); YTD = since ET Jan 1; everything else is a
    rolling N-day window. Snapshots are stored as
    UTC ISO strings, so calendar boundaries are computed in ET then converted to a
    UTC instant for the `ts >= ?` filter."""
    p = (period or "").upper()
    if p == "ALL":
        return None
    if p == "1D":
        start = to_et(utcnow()).replace(hour=0, minute=0, second=0, microsecond=0)
    elif p == "2D":
        start = (to_et(utcnow()) - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif p == "YTD":
        start = to_et(utcnow()).replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        start = utcnow() - timedelta(days=PORTFOLIO_PERIOD_DAYS.get(p, 30))
    return start.astimezone(UTC).isoformat()


def downsample_snapshots(rows, timeframe):
    """Reduce an oldest-first equity-snapshot list to ONE row (the bucket CLOSE)
    per `timeframe` bucket, so wide ranges aren't jagged with every ~15-min point.

    The recorder writes a snapshot every ~15 min; over a week/month that's
    hundreds of points and a saw-toothed curve. The UI already asks for a coarser
    cadence per range (1W/2W → 1H, 1M/3M/6M/1Y → 1D via PERIOD_CONFIG); this makes
    the server honor it. Sub-day timeframes (5Min/15Min/1H) bucket by fixed epoch
    windows; day-or-larger (1D/1W) bucket by ET calendar date/ISO-week (the display
    calendar, CLAUDE.md §6). The most recent row always survives (it's the last
    bucket's close). Unknown/empty timeframe or <=2 rows → returned unchanged.

    The first row is kept as is, ahead of the buckets: it is the period's opening
    equity, the base every P&L is measured from. Folded into its bucket, the base
    became that bucket's close: 1Y on weekly buckets started at the first week's
    Sunday close and read −$7,002.16 where the account was down $8,503.49."""
    if not rows or len(rows) <= 2:
        return rows
    m = re.match(r"\s*(\d+)\s*(min|h|hour|d|day|w|week)\s*$", timeframe or "", re.I)
    if not m:
        return rows
    n = int(m.group(1))
    unit = m.group(2).lower()
    secs = n * 60 if unit.startswith("min") else n * 3600 if unit in ("h", "hour") else None

    def bucket_key(r):
        dt = parse_iso(r.get("ts"))
        if secs is not None:
            return int(dt.timestamp() // secs)
        et = to_et(dt)
        if unit.startswith("w"):
            iso = et.isocalendar()
            return (iso[0], iso[1])
        return et.strftime("%Y-%m-%d")  # day bucket (ET calendar date)

    out, prev = rows[:1], object()
    for r in rows[1:]:
        try:
            k = bucket_key(r)
        except Exception:
            k = object()  # unparseable ts → keep it as its own point
        if len(out) > 1 and k == prev:
            out[-1] = r  # same bucket → keep the later (close) sample
        else:
            out.append(r)
            prev = k
    return out


@app.get("/portfolio_history")
def portfolio_history(period: str = "1M", timeframe: str = "1D"):
    """Equity curve from the broker's equity snapshots (one every ~15 min).
    Honors `period` by a date window (not a row cap), then downsamples to
    `timeframe` (one close per bucket) so wide ranges render smooth.

    The curve ends at the latest recorded account equity (every ~30 s), not
    at the last snapshot, so the period P&L is not up to 15 min stale."""
    since = portfolio_since(period)
    rows = list(reversed(db.equity_read(broker_db(), limit=200000, since=since)))
    summary = ((db.live_read(broker_db()).get("account") or {}).get("data") or {}).get("summary") or {}
    live_equity = float(summary.get("NetLiquidation") or 0)
    if live_equity > 0:
        # Before downsampling, so it becomes the last bucket's close.
        rows.append({"ts": utcnow_iso(), "equity": live_equity})
    rows = downsample_snapshots(rows, timeframe)
    equity = [float(r.get("equity") or 0) for r in rows]
    ts = [r.get("ts") for r in rows]
    base = equity[0] if equity else 0
    pl = [e - base for e in equity]
    plpc = [(e - base) / base if base else 0 for e in equity]
    return {"equity": equity, "profit_loss": pl, "profit_loss_pct": plpc,
            "timestamp": ts, "base_value": base, "period": period,
            "timeframe": timeframe, "source": "equity_snapshots", "live": live_equity > 0}


@app.get("/benchmark")
def benchmark(symbol: str = "VTI", period: str = "1D"):
    """Broker-INDEPENDENT benchmark series for the dashboard's relative-performance
    overlay (the amber VTI line). Sourced from Yahoo, NOT the node's broker, so
    every node shows the SAME benchmark regardless of broker (an IBKR-only node has
    no Alpaca feed; two nodes must never disagree on the same VTI). Needs no broker
    connection — works even when the broker is down. Returns the same
    {symbol: [bars]} shape as /bars."""
    return {(symbol or "VTI").upper(): fetch_benchmark_bars(symbol, period)}




def fill_reason(order_type, realized_pnl, from_dashboard, given):
    """The ledger's Reason for a fill. A stop that filled and closed or
    reduced a position reads as stopped out, whatever was said when it was
    placed; a stop that opened one (a stop entry) is an entry like any other.
    The dashboard's Sell reads as a manual sell. Otherwise the reason the
    trader gave with the order, and with none, what the fill was: an entry
    (it opened or added to a position: IBKR reports no realized P&L for it)
    or how the position was closed."""
    ot = order_type or ""
    if from_dashboard:
        return "manual sell"
    if realized_pnl is not None and ot in ("STP", "STP LMT"):
        return "stopped out"
    if realized_pnl is not None and ot.startswith("TRAIL"):
        return "trailing stop"
    if given:
        return given
    if realized_pnl is None:
        return "entry"
    if ot == "LMT":
        return "take profit" if realized_pnl > 0 else "limit exit"
    if ot == "MKT":
        return "market close"
    return f"{ot.lower()} close" if ot else "close"


@app.get("/trades")
def trades(period: str = "1D"):
    """The ledger: every fill on the account in the period, newest first, as
    a trade — time, buy/sell, symbol, quantity, price, total (quantity x price
    x currency per quoted point) and the currency it is in, its reason (see
    fill_reason), and the realized P&L of a fill that closed or reduced a
    position. Totals for the period: realized P&L and commissions.

    Currency per quoted point is the multiplier over the price magnifier: a
    future quoted in cents (grains, softs, livestock) has a magnifier of 100
    and its multiplier in dollars. A future whose magnifier the broker has
    not read yet has no total rather than one a hundred times too large.
    The total is in the instrument's currency (yen for USD.JPY), never
    converted: no fill carries the rate it was converted at."""
    since = portfolio_since(period)
    conn = broker_db()
    rows = db.account_fills_read(conn, since=since, limit=5000)
    orders = db.orders_by_perm(conn)
    dashboard_id = ((broker_config.load()["backend"].get("roles") or {}).get("dashboard"))
    points = {}
    currency = {}
    fills = []
    for r in rows:
        iid = r["instrument_id"]
        if iid not in points:
            inst = (db.instrument(conn, iid) if iid is not None else None) or {}
            currency[iid] = inst.get("currency")
            try:
                mult = float(inst.get("multiplier") or 1)
            except ValueError:
                mult = 1.0
            magnifier = inst.get("price_magnifier")
            if magnifier:
                points[iid] = mult / float(magnifier)
            elif (r["sec_type"] or "").upper() in ("FUT", "FOP"):
                points[iid] = None
            else:
                points[iid] = mult
        order = orders.get(r["perm_id"]) or {}
        # IBKR reports 0 for a fill that opened a position.
        pnl = r["realized_pnl"] or None
        reason = fill_reason(order.get("order_type"), pnl,
                             order.get("connection") is not None and order["connection"] == dashboard_id,
                             order.get("reason"))
        fills.append({
            "time": r["fill_time"], "side": r["side"], "symbol": r["symbol"],
            "sec_type": r["sec_type"], "qty": r["qty"], "price": r["price"],
            "total": None if points[iid] is None else r["qty"] * r["price"] * points[iid],
            "currency": currency[iid],
            "reason": reason,
            "realized_pnl": pnl,
            "commission": r["commission"],
            "exec_id": r["exec_id"],
        })
    return {"period": period, "start": since, "end": utcnow_iso(), "count": len(fills),
            "realized_pnl": sum(f["realized_pnl"] or 0 for f in fills),
            "commission": sum(f["commission"] or 0 for f in fills),
            "fills": fills}


# ── settings (settings.toml ↔ UI {default,current}) ───────────────────────

def read_settings_file():
    path = settings().path
    if os.path.exists(path):
        with open(path, "rb") as f:
            return tomllib.load(f)
    return {}


def write_settings_file(data):
    path = settings().path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        tomli_w.dump(data, f)
    settings.cache_clear()  # force reload on next settings()


@app.get("/settings")
def get_settings():
    cur = read_settings_file()
    keys = set(DEFAULTS) | set(cur)
    out = {}
    for k in sorted(keys):
        out[k] = {"default": DEFAULTS.get(k, ""), "current": cur.get(k, DEFAULTS.get(k, ""))}
    return out


@app.put("/settings")
async def put_settings(request: Request):
    changes = await request.json()
    data = read_settings_file()
    data.update(changes)
    write_settings_file(data)
    return {"settings": get_settings()}


@app.delete("/settings")
async def delete_settings(request: Request):
    body = await request.json()
    keys = body.get("keys", [])
    data = read_settings_file()
    for k in keys:
        data.pop(k, None)
    write_settings_file(data)
    return {"settings": get_settings()}


# ── log (the broker's action log) ─────────────────────────────────────────

def render_action(a):
    """One action row as a log line: what changed the account, fills, order
    status and connection events, with the time in ET."""
    when = to_et(parse_iso(a["ts"])).strftime("%m/%d %H:%M:%S")
    r = a.get("result") or {}
    if a["kind"] == "call":
        what = f"{a['role']} {a['tool']}"
        args = {k: v for k, v in (a.get("args") or {}).items() if v not in (None, "", False)}
        line = f"[{when}] → {what} {args}"
        if a.get("error"):
            return f"{line}\n           ✗ {a['error']}"
        if isinstance(r, dict) and (r.get("status") or r.get("order_id")):
            line += f"\n           ← {r.get('status')} order {r.get('order_id')} perm {r.get('perm_id')}"
        return line
    if a["kind"] == "fill":
        c = r.get("contract") or {}
        return (f"[{when}] ◆ fill {r.get('side')} {r.get('shares')} {c.get('local_symbol') or c.get('symbol')} "
                f"@ {r.get('price')} (client {r.get('client_id')}, order {r.get('order_id')})")
    if a["kind"] == "order_status":
        o = r.get("order") or {}
        c = o.get("contract") or {}
        return (f"[{when}] · order {o.get('order_id')} {o.get('action')} {o.get('quantity')} "
                f"{c.get('local_symbol') or c.get('symbol')} {o.get('order_type')} → {o.get('status')} "
                f"(filled {o.get('filled')})")
    if a["kind"] == "connection":
        return f"[{when}] ⚡ {r.get('role')} connection (client {r.get('connection')}) {r.get('state')}"
    return f"[{when}] {a['kind']} {r}"


@app.get("/log")
def log(bytes: int = 100000, include_reads: bool = False):
    """The broker's action log rendered to text, newest last: every call that
    changed the account, every fill, order status change and connection
    event (read calls too with include_reads). Tails the last `bytes`. Same
    shape the LogViewer/LogPeek panels consume."""
    try:
        rows = db.actions_tail(broker_db(), limit=2000, include_reads=include_reads)
    except Exception as exc:
        return {"path": "", "size": 0, "mtime": 0, "returned_bytes": 0, "truncated": False,
                "content": f"(broker database not readable: {type(exc).__name__}: {exc})"}
    if not rows:
        return {"path": "broker.db actions", "size": 0, "mtime": 0, "returned_bytes": 0,
                "truncated": False, "content": "(no broker actions yet)"}
    rendered = "\n".join(render_action(a) for a in rows)
    full = rendered.encode("utf-8")
    truncated = len(full) > bytes
    content = full[-bytes:].decode("utf-8", errors="replace") if truncated else rendered
    return {"path": "broker.db actions", "size": len(full), "mtime": int(parse_iso(rows[-1]["ts"]).timestamp()),
            "returned_bytes": len(content.encode()), "truncated": truncated, "content": content}


# ── tasks (the control plane's) ───────────────────────────────────────────

@app.get("/tasks")
def control_tasks(reports: int = 40):
    """What the control plane holds for the trader, read straight from
    control.db (read-only): every open task in the words the trader was
    answered with, and the newest reports, oldest first. `enabled` is false
    in an instance with no control plane (no [control] in broker.toml), and
    the dashboard then shows no tasks panel."""
    from aitrader.control import config as control_config
    from aitrader.control import store as control_store
    from aitrader.control import tasks as control_tasks_module
    try:
        control = control_config.load()["control"]
    except (OSError, ValueError) as exc:
        return {"enabled": False, "error": f"broker.toml [control] not readable: {exc}", "tasks": [], "reports": []}
    if control is None:
        return {"enabled": False, "tasks": [], "reports": []}
    path = control_config.db_path(control)
    if not os.path.exists(path):
        return {"enabled": True, "error": "the control plane has not started yet", "tasks": [], "reports": []}
    try:
        conn = control_store.connect(path, readonly=True)
        try:
            marks = ",".join("?" * len(control_store.OPEN_STATES))
            bodies = [json.loads(r["body"]) for r in conn.execute(
                f"SELECT body FROM tasks WHERE state IN ({marks}) ORDER BY id", control_store.OPEN_STATES)]
            rows = conn.execute("SELECT id, ts, task_id, kind, body FROM reports ORDER BY id DESC LIMIT ?",
                                (max(1, min(int(reports), 500)),)).fetchall()
        finally:
            conn.close()
    except Exception as exc:
        return {"enabled": True, "error": f"control.db not readable: {type(exc).__name__}: {exc}",
                "tasks": [], "reports": []}
    return {"enabled": True,
            "tasks": [{"task": b["id"], "kind": b["kind"], "state": b["state"],
                       "text": control_tasks_module.describe(b), "position": b.get("position") or 0.0,
                       "stop": b.get("stop"), "waiting": b.get("waiting"),
                       "expires": to_et(datetime.fromtimestamp(b["expires"], tz=UTC)).strftime("%m/%d %H:%M ET")
                       if b.get("expires") else None} for b in bodies],
            "reports": [{"report": r["id"], "at": to_et(parse_iso(r["ts"])).strftime("%m/%d %H:%M:%S"),
                         "task": r["task_id"], "what": r["kind"], "text": json.loads(r["body"]).get("text")}
                        for r in reversed(rows)]}


def main():
    from aitrader.logsetup import setup as setup_logging
    setup_logging("api")
    import uvicorn
    from aitrader import portd
    s = settings()
    # If portd is running, take the port it allocates us (reachable via Caddy at
    # /<portd_name>-api/); otherwise fall back to the configured api_port. The probe
    # is a hard ~1s and never hangs startup.
    PORTD_NAME = f"{s.portd_name}-api"
    allocated = portd.allocate(PORTD_NAME)
    port = allocated or s.api_port
    if allocated:
        print(f"portd: allocated port {port} as '{PORTD_NAME}'", flush=True)
    else:
        print(f"portd: not in use — binding configured api_port {port}", flush=True)
    # Publish the actually-bound port. Rewritten every start, so a portd
    # reallocation on restart self-heals. Best-effort.
    try:
        os.makedirs(s.state_dir, exist_ok=True)
        with open(s.api_port_file, "w") as f:
            f.write(str(port))
    except OSError as exc:
        print(f"warning: could not write {s.api_port_file}: {exc}", flush=True)
    uvicorn.run(app, host=s.api_host, port=port)


if __name__ == "__main__":
    main()
