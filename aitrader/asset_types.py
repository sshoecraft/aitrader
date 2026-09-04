"""Asset type definitions for the trader package."""

__version__ = "0.13.0"

import re
from enum import Enum


class AssetType(Enum):
    """Supported asset types for trading."""
    STOCK = "stock"
    CRYPTO = "crypto"
    FOREX = "forex"
    FUTURES = "futures"
    OPTIONS = "options"


# ISO 4217 currency codes for major traded currencies.
# Used to disambiguate forex pairs (EUR/USD) from crypto pairs (BTC/USD)
# when only the symbol string is available (no broker asset_class).
FOREX_BASES = frozenset({
    "EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY",
    "SEK", "NOK", "DKK", "HKD", "SGD", "MXN", "ZAR", "TRY",
    "PLN", "CZK", "HUF", "ILS", "CNH",
})


def clean_symbol(s):
    """Strip stray wrapper chars a mangled tool-call arg can leave on a symbol —
    backticks, quotes, whitespace. The local vLLM gemma parser appends a trailing
    backtick to the LAST string argument of a tool call, so a value like
    'BNB/USD`' reaches a tool and the venue's `^[A-Z]+x?/[A-Z]+$` validator
    rejects it (wedging the agent in a retry loop it CANNOT escape — the backtick
    is added downstream of the model, not in its output), or a symbol FILTER
    silently matches zero rows. A backtick or quote is never part of a real
    symbol, so stripping is pure lenience, not a guess. Non-strings pass through.
    See memory `mcp-tools-tolerate-comma-strings` / `vllm-gemma4-quotefix-patch`."""
    if not isinstance(s, str):
        return s
    return s.strip().strip("`'\"").strip()


def parse_asset_type(s):
    """Convert a string asset type to AssetType, or None. Accepts the enum
    values: stock, crypto, forex, futures, options.

    Lives here rather than on the broker MCP because more than one caller needs
    it now — the thesis evaluator runs the same code from the MCP server and
    from the dashboard API's own connection.
    """
    if s is None:
        return None
    if isinstance(s, AssetType):
        return s
    return AssetType(clean_symbol(str(s)).lower())


def normalize_pair_symbol(symbol):
    """Normalize a currency-pair separator from dot to slash.

    IBKR's TWS displays forex pairs with a dot (EUR.USD); the canonical form
    used throughout aitrader is slash (EUR/USD). Convert XXX.YYY -> XXX/YYY
    only when BOTH sides are ISO currency codes, so equity share classes like
    BRK.B (B is not a currency) are left untouched.
    """
    if "." in symbol and "/" not in symbol:
        parts = symbol.upper().split(".")
        if len(parts) == 2 and parts[0] in FOREX_BASES and parts[1] in FOREX_BASES:
            return f"{parts[0]}/{parts[1]}"
    return symbol


def normalize_crypto_symbol(symbol):
    """Normalize crypto symbols to canonical slash format.

    BTCUSD → BTC/USD, DOGEUSD → DOGE/USD, PAXGUSD → PAXG/USD.
    Forex symbols (EURUSD), stock tickers, and already-slashed symbols
    are returned unchanged.
    """
    if "/" in symbol:
        return symbol
    s = symbol.upper()
    if not (s.endswith("USD") and len(s) >= 6):
        return symbol
    base = s[:-3]
    if base in FOREX_BASES:
        return symbol  # forex, not crypto
    return base + "/USD"


EQUITY_KINDS = ("stock", "warrant", "right", "unit")

# Dot suffixes the vendor uses for the derivative-like listings that share the
# us_equity asset class with common stock: NYSE-style ".WS" warrants (and the
# tranche variants), ".RT" rights, ".U" SPAC units. A share-class dot suffix
# (BRK.B, ".PRA" preferreds) is NOT in here and stays a stock.
WARRANT_SUFFIXES = frozenset({"WS", "WSA", "WSB", "WSC", "WSD", "WT"})
RIGHT_SUFFIXES = frozenset({"RT"})
UNIT_SUFFIXES = frozenset({"U"})

_WARRANT_WORD = re.compile(r"\bwarrants?\b")
# "Rights", "Series B Right", "Rights (expiring ...)" — the instrument. NOT the
# depositary-share boilerplate "each representing the right to receive N
# ordinary shares" (AMX, RLX, WDH), which is a stock describing itself.
_RIGHT_WORD = re.compile(r"\brights?\b(?!\s+to\b)")
_UNIT_WORD = re.compile(r"\bunits?\b")
# What makes "unit" a SPAC unit rather than an ordinary share: the listing is a
# bundle ("each consisting of one share and one-half of one warrant") or it is
# an acquisition vehicle. Energy Transfer's "Common Units representing limited
# partner interests" and Brookfield's "Preferred Units" are neither — they are
# the company's ordinary traded security and stay stocks.
_UNIT_BUNDLE = re.compile(r"each consisting of|\bacquisition\b|\bspac\b")


def equity_kind(symbol, name=""):
    """Which KIND of us_equity listing this is: 'stock', 'warrant', 'right' or
    'unit'. A fact about the instrument, read off the vendor's own name and
    the exchange's symbol-suffix convention — not an opinion about it.

    Why this exists. Alpaca files warrants, rights and SPAC units under the same
    `us_equity` asset class as common stock, so the enumerated STOCK universe
    carried ~1,000 of them, and a floorless %-move ranking over it surfaced
    warrant tickers trading a few thousand dollars a day (EVLVW, QTEXW, ACONW)
    as the day's top movers cycle after cycle. A warrant is not a stock; the
    survey should never have been handed one as a stock.

    The NAME is the primary signal (it is how the vendor itself labels the
    listing); the symbol suffix is the backstop for names that do not say it
    (PSNYW is "Class C-1 ADS (ADW)" — an American depositary WARRANT). Units
    are tested first because a unit's name lists the warrant and right it
    bundles. Anything unrecognised is a stock — the conservative direction,
    since the cost of a wrong 'stock' is one junk row the agent's own floor
    still sees, while a wrong 'warrant' hides a real company entirely.
    """
    s = clean_symbol(str(symbol or "")).upper()
    nm = str(name or "").lower()
    root, _, suffix = s.partition(".")
    fifth = root[-1] if len(root) == 5 and not suffix else ""

    if suffix in UNIT_SUFFIXES or fifth == "U":
        return "unit"
    if _UNIT_WORD.search(nm) and _UNIT_BUNDLE.search(nm):
        return "unit"
    if suffix in RIGHT_SUFFIXES or _RIGHT_WORD.search(nm):
        return "right"
    if suffix in WARRANT_SUFFIXES or _WARRANT_WORD.search(nm):
        return "warrant"
    if fifth == "W":
        return "warrant"
    if fifth == "R" and not nm:
        # Nasdaq's fifth-letter R is a right, but with no name to confirm it
        # the letter alone is not enough — a real name always accompanies a
        # vendor asset row, so this branch only fires on a bare symbol.
        return "right"
    return "stock"


def partition_equities(assets):
    """Split a list of us_equity asset dicts (symbol, name, ...) into the ones
    that are stocks and a per-kind count of the ones that are not. Each kept
    dict gains `kind="stock"`; the caller decides what to log or return."""
    kept, dropped = [], {}
    for a in assets:
        kind = equity_kind(a.get("symbol", ""), a.get("name", ""))
        if kind == "stock":
            a["kind"] = kind
            kept.append(a)
        else:
            dropped[kind] = dropped.get(kind, 0) + 1
    return kept, dropped


def classify_symbol(symbol, asset_class=None):
    """Return the AssetType for a symbol.

    Uses asset_class from broker data when available (both Alpaca and IBKR
    provide this). Falls back to symbol heuristics.

    IBKR secType values: STK, CRYPTO, CASH (forex), FUT (futures).
    Alpaca asset_class values: us_equity, crypto.
    """
    # Accept TWS dot notation (EUR.USD) by canonicalizing to slash form first.
    symbol = normalize_pair_symbol(symbol)
    # Broker-provided asset_class takes priority for definitive types
    if asset_class in ("crypto",):
        return AssetType.CRYPTO
    if asset_class in ("forex", "CASH"):
        return AssetType.FOREX
    if asset_class in ("futures", "FUT"):
        return AssetType.FUTURES
    if asset_class in ("options", "OPT"):
        return AssetType.OPTIONS

    # For us_equity: trust it unless symbol looks like a pair (X/Y)
    # Alpaca may return us_equity for some crypto pairs in certain contexts
    if asset_class in ("us_equity",):
        if "/" in symbol:
            parts = symbol.split("/")
            if len(parts) == 2 and parts[0] in FOREX_BASES:
                return AssetType.FOREX
            return AssetType.CRYPTO
        return AssetType.STOCK

    # Fallback: symbol-based heuristics
    if "/" in symbol:
        parts = symbol.split("/")
        if len(parts) == 2 and parts[0] in FOREX_BASES:
            return AssetType.FOREX
        return AssetType.CRYPTO

    return AssetType.STOCK
