"""Contract specs in, plain dicts out (IBKR backend).

A tool names an instrument with a contract spec, a dict with any of:

    instrument_id     the broker's own id (replaced by the daemon with the
                      IBKR identity before a spec reaches this module)
    con_id            IBKR contract id: the exact contract, nothing else needed
    symbol            AAPL, ES, SPX, EUR, BTC
    sec_type          STK FUT CONTFUT OPT FOP IND CASH CRYPTO BAG (default STK)
    exchange          SMART, CME, CBOE, IDEALPRO, PAXOS, ZEROHASH ... (defaults
                      below; crypto's is broker.toml [ibkr] crypto_exchange)
    primary_exchange  NASDAQ, NYSE ... (disambiguates a SMART stock)
    currency          default USD
    expiry            YYYYMM or YYYYMMDD (futures, options)
    strike, right     option strike and C/P
    multiplier        e.g. 100, 50
    trading_class     e.g. SPXW, ES
    local_symbol      exchange symbol, e.g. ESZ6, "AAPL  261218C00200000"
    include_expired   true to find expired futures/options (historical bars)
    legs              BAG only: [{"contract": spec, "ratio": 1, "action": "BUY"}]

"EUR.USD" as a CASH symbol is split into symbol EUR, currency USD.
"""

import datetime as dt
import math
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ib_async import ComboLeg, Contract

SEC_TYPES = ("STK", "FUT", "CONTFUT", "OPT", "FOP", "IND", "CASH", "CRYPTO", "BAG")

DEFAULT_EXCHANGE = {"STK": "SMART", "OPT": "SMART", "CASH": "IDEALPRO", "CRYPTO": "PAXOS",
                    "BAG": "SMART"}

UNSET_DOUBLE = 1.7976931348623157e308
UNSET_INTEGER = 2 ** 31 - 1

SPEC_KEYS = {"con_id", "symbol", "sec_type", "exchange", "primary_exchange", "currency",
             "expiry", "strike", "right", "multiplier", "trading_class", "local_symbol",
             "include_expired", "legs"}


class SpecError(ValueError):
    """A contract spec that cannot name an instrument."""


def clean(value):
    """IBKR's unset markers and NaN as None; other values unchanged."""
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value) or value == UNSET_DOUBLE:
            return None
        return value
    if isinstance(value, int) and not isinstance(value, bool) and value == UNSET_INTEGER:
        return None
    return value


def to_contract(spec):
    """An ib_async Contract from a spec (not yet qualified). BAG legs must
    carry con_ids by then; the server resolves leg specs first."""
    if isinstance(spec, str):
        spec = {"symbol": spec}
    if not isinstance(spec, dict):
        raise SpecError(f"contract must be an object, got {type(spec).__name__}")
    unknown = set(spec) - SPEC_KEYS
    if unknown:
        raise SpecError(f"unknown contract keys {sorted(unknown)}; allowed: {sorted(SPEC_KEYS)}")
    sec_type = str(spec.get("sec_type") or ("" if spec.get("con_id") else "STK")).upper()
    if sec_type and sec_type not in SEC_TYPES:
        raise SpecError(f"sec_type must be one of {SEC_TYPES}, got {sec_type!r}")
    symbol = str(spec.get("symbol") or "").upper().strip()
    currency = str(spec.get("currency") or "").upper()
    if sec_type == "CASH" and "." in symbol:
        symbol, _, quote = symbol.partition(".")
        currency = currency or quote
    c = Contract()
    if spec.get("con_id"):
        c.conId = int(spec["con_id"])
    c.secType = sec_type
    c.symbol = symbol
    c.exchange = str(spec.get("exchange") or DEFAULT_EXCHANGE.get(sec_type, "")).upper()
    c.primaryExchange = str(spec.get("primary_exchange") or "").upper()
    c.currency = currency or ("" if spec.get("con_id") else "USD")
    if spec.get("expiry"):
        c.lastTradeDateOrContractMonth = str(spec["expiry"]).replace("-", "")
    if spec.get("strike") not in (None, ""):
        c.strike = float(spec["strike"])
    if spec.get("right"):
        right = str(spec["right"]).upper()[:1]
        if right not in ("C", "P"):
            raise SpecError(f"right must be C or P, got {spec['right']!r}")
        c.right = right
    if spec.get("multiplier") not in (None, ""):
        m = float(spec["multiplier"])
        c.multiplier = str(int(m)) if m.is_integer() else str(m)
    if spec.get("trading_class"):
        c.tradingClass = str(spec["trading_class"]).upper()
    if spec.get("local_symbol"):
        c.localSymbol = str(spec["local_symbol"])
    if spec.get("include_expired"):
        c.includeExpired = True
    if sec_type == "BAG":
        legs = spec.get("legs") or []
        if len(legs) < 2:
            raise SpecError("a BAG needs at least two legs")
        combo = []
        for leg in legs:
            con_id = leg.get("con_id") or (leg.get("contract") or {}).get("con_id")
            if not con_id:
                raise SpecError(f"BAG leg without a resolved con_id: {leg!r}")
            action = str(leg.get("action", "BUY")).upper()
            if action not in ("BUY", "SELL"):
                raise SpecError(f"leg action must be BUY or SELL, got {action!r}")
            combo.append(ComboLeg(conId=int(con_id), ratio=int(leg.get("ratio", 1)),
                                  action=action, exchange=leg.get("exchange") or c.exchange))
        c.comboLegs = combo
        if not c.symbol:
            raise SpecError("a BAG needs the underlying symbol")
    elif not c.conId and not c.symbol and not c.localSymbol:
        raise SpecError("contract needs con_id, symbol or local_symbol")
    return c


def contract_dict(c):
    """The fields a caller needs to name the contract again (con_id) and to
    read it."""
    if c is None:
        return None
    d = {"con_id": c.conId or None, "symbol": c.symbol, "sec_type": c.secType,
         "local_symbol": c.localSymbol or None, "exchange": c.exchange or None,
         "primary_exchange": c.primaryExchange or None, "currency": c.currency or None}
    if c.secType in ("FUT", "CONTFUT", "OPT", "FOP"):
        d["expiry"] = c.lastTradeDateOrContractMonth or None
        d["multiplier"] = c.multiplier or None
        d["trading_class"] = c.tradingClass or None
    if c.secType in ("OPT", "FOP"):
        d["strike"] = clean(c.strike)
        d["right"] = c.right or None
    if c.secType == "BAG":
        d["legs"] = [{"con_id": leg.conId, "ratio": leg.ratio, "action": leg.action,
                      "exchange": leg.exchange} for leg in (c.comboLegs or [])]
    return {k: v for k, v in d.items() if v is not None}


def cache_until(expiry, now, ttl):
    """Epoch time a resolved contract may be served from cache until: now + ttl,
    cut off at 00:00 UTC+14 on its expiry date (the first moment that date has
    begun in any time zone). A contract on or past its expiry date is not
    cached at all. expiry is YYYYMMDD, possibly with a time after it; YYYYMM or
    empty means no date to cut at."""
    day = str(expiry or "").strip()[:8]
    deadline = now + ttl
    if len(day) == 8 and day.isdigit():
        start = dt.datetime.strptime(day, "%Y%m%d").replace(tzinfo=dt.timezone.utc)
        deadline = min(deadline, (start - dt.timedelta(hours=14)).timestamp())
    return deadline


def last_trade_at(day, time_of_day, zone):
    """Epoch time of a contract's last trade: its last trade date (YYYYMMDD)
    at IBKR's lastTradeTime in IBKR's timeZoneId. With no time the start of
    that date is used, and with an unknown zone UTC+14, so a contract is never
    taken as tradable after it may have stopped. None for no date (a contract
    month only)."""
    day = str(day or "").strip()[:8]
    if len(day) != 8 or not day.isdigit():
        return None
    when = dt.datetime.strptime(day, "%Y%m%d")
    hms = str(time_of_day or "").strip()
    if hms:
        fmt = "%H:%M:%S" if hms.count(":") == 2 else "%H:%M"
        when = dt.datetime.combine(when.date(), dt.datetime.strptime(hms, fmt).time())
    try:
        tz = ZoneInfo(zone) if zone else None
    except (ZoneInfoNotFoundError, ValueError):
        tz = None
    tz = tz or dt.timezone(dt.timedelta(hours=14))
    return when.replace(tzinfo=tz).timestamp()


def multiplier_of(c):
    try:
        return float(c.multiplier) if c.multiplier else 1.0
    except ValueError:
        return 1.0
