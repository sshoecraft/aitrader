"""Asset type definitions for the trader package."""

__version__ = "0.12.0"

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
