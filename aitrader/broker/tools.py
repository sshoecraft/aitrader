"""The broker's tool surface: every tool's name, parameters and description,
defined once. broker-mcp registers these with the trader's Claude session and
forwards each call to the daemon; the daemon binds incoming arguments against
the same signatures (filling defaults) before the backend runs them. The
bodies are empty on purpose: what a tool does is the backend's.

Tool behaviour is ibkr_mcp 0.2.0's, with one addition: anywhere a contract
spec is taken, {"instrument_id": N} names one of the broker's own instruments,
and every contract in a result carries its instrument_id.
"""

import inspect

REASON_DOC = """
    reason: why, in your own words, in at most 30 characters. The broker
    keeps it with the order (it is not
    sent to IBKR; longer text is cut at 30) and the owner reads it in the
    dashboard's ledger beside the fill."""

SPEC_DOC = """Contract spec keys: instrument_id (the broker's own id, from any
    earlier result) | con_id | symbol, sec_type (STK FUT CONTFUT OPT FOP IND
    CASH CRYPTO), exchange, primary_exchange, currency, expiry (YYYYMM or
    YYYYMMDD), strike, right (C/P), multiplier, trading_class, local_symbol,
    include_expired."""

ORDER_DOC = """
    contract: a contract spec (see contract_details), or {"instrument_id": N}.
    For a combo / spread use sec_type BAG with symbol (the underlying) and
    legs, e.g. {"sec_type":"BAG","symbol":"SPY","legs":[{"contract":{"symbol":
    "SPY","sec_type":"OPT","expiry":"20261120","strike":600,"right":"C"},
    "ratio":1,"action":"BUY"},{"contract":{...strike 610...},"ratio":1,
    "action":"SELL"}]}; a combo's limit_price is the net price per spread
    (positive = debit).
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
    cash_quantity: size the order in cash to spend instead of quantity (give
    one or the other); IBKR requires it for a crypto market buy."""

# Tools that change the account. Their calls are shown in the dashboard's log
# by default; every other call is a read.
# Arguments the daemon keeps for itself instead of passing to the backend.
DAEMON_ARGS = ("reason",)
REASON_MAX = 30

CHANGES_ACCOUNT = {"place_order", "place_bracket_order", "modify_order", "cancel_order",
                   "cancel_my_orders", "close_position", "exercise_option"}

# Tools that read the market, not the account: answered by [broker]
# data_backend where the instance names one.
MARKET_DATA = {"search_symbols", "contract_details", "market_status", "get_market_schedule", "quote", "depth",
               "bars", "option_chain", "option_quotes", "option_calc", "scanner", "news", "news_article"}


# ── connection and account ───────────────────────────────────────────

async def status() -> dict:
    """Connection health: Gateway host/port, the client id this session's
    orders are placed on, Gateway time, and the market-data type in use. Call
    it first."""


async def account() -> dict:
    """Account summary: net liquidation, cash, available funds, buying power,
    margin requirements, cushion, P&L since ET midnight (the day's: net
    liquidation now minus the day's first equity snapshot, so a deposit
    counts in it; realized: the day's fills; unrealized: the open positions,
    as read at most 30 s ago), account type, plus cash balance per currency.
    The account is shared with anything else trading it."""


async def positions() -> list:
    """Every position in the account (all security types; shared with any
    other program on the account): quantity (negative = short), average cost
    (per contract, multiplier included for derivatives), market price and
    value, unrealized and realized P&L. On Ironbeam each row also has
    position_id and date_opened, and one contract can come as several rows:
    the position is their sum."""


# ── contracts ────────────────────────────────────────────────────────

async def search_symbols(pattern: str) -> list:
    """Find instruments by symbol or company name (e.g. "apple", "ES",
    "gold"). Returns con_id, symbol, type, primary exchange, currency and the
    derivative types listed on it (OPT, FUT, WAR ...)."""


async def contract_details(contract: dict, limit: int = 25) -> list:
    """Every contract matching a spec, with name, min tick, multiplier,
    trading and liquid hours, time zone and expiry. Use it to list a futures
    curve ({"symbol":"ES","sec_type":"FUT","exchange":"CME"}), find an
    option's con_id, or check a contract's hours.

    """


contract_details.__doc__ += SPEC_DOC


# ── market hours ─────────────────────────────────────────────────────

async def market_status(contracts: list[dict] | None = None, asset_classes: list[str] | None = None) -> list:
    """Whether each contract or asset class trades right now, from IBKR's own
    hours for the contract (holidays and early closes included).

    open_now, session_close_utc, next_open_utc: over every session the
    contract trades (a stock's pre-market and after-hours included).
    regular_open_now, regular_close_utc, next_regular_open_utc: its regular
    (liquid) session. Times are UTC with an ET display beside the opens.

    contracts: contract specs (see contract_details) or {"instrument_id": N}.
    asset_classes: any of stock, futures, forex, crypto, answered with a
    reference contract's hours (SPY, ES, EUR.USD, BTC). Futures hours differ
    by product, so ask about a future by its contract. Neither given: all
    four classes. A contract the broker cannot resolve answers with its
    error. Equity options trade their underlying's regular session."""


async def get_market_schedule(days: float = 7, contracts: list[dict] | None = None,
                              asset_classes: list[str] | None = None) -> list:
    """market_status plus each session over the coming `days` (1-14): open
    and close in UTC and compact ET (sessions, and regular_sessions alike),
    and the days IBKR lists closed (holidays). Futures and forex reopen
    Sunday evening ET. IBKR's hours reach about a week ahead
    (hours_cover_until_utc); nothing past that is guessed. contracts and
    asset_classes as for market_status."""


# ── market data ──────────────────────────────────────────────────────

async def quote(contracts: list[dict], timeout_sec: float = 4.0) -> list:
    """Current quote for up to 50 contracts: bid/ask/last with sizes,
    open/high/low, prior close, volume, halted, and which data it is (live,
    delayed, frozen). Options and futures options add implied vol, greeks
    (delta, gamma, vega, theta, model price, underlying) and open interest;
    futures add open interest. A contract the account has no data for, or
    one of several the broker does not know, comes back with its error rather
    than prices; the others have theirs.

    Each item is a contract spec (see contract_details), e.g.
    {"symbol":"AAPL"}, {"symbol":"ES","sec_type":"FUT","exchange":"CME"}
    (front month), {"symbol":"SPY","sec_type":"OPT","expiry":"20261120",
    "strike":600,"right":"C"}, {"symbol":"EUR.USD","sec_type":"CASH"},
    {"symbol":"BTC","sec_type":"CRYPTO"}, {"con_id":265598},
    {"instrument_id":12}."""


async def depth(contract: dict, rows: int = 10, seconds: float = 2.0, smart: bool = True) -> dict:
    """Order book (Level 2) for one contract: bid and ask levels with size
    and market maker / exchange, sampled for `seconds` then released. smart
    = true merges every venue the account has depth for. The login has 3
    depth books in all; if another program holds them this fails with IBKR
    error 309."""


async def bars(contract: dict, duration: str = "1 D", bar_size: str = "5 mins",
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


async def option_chain(underlying: dict, expiry: str = "", exchange: str = "") -> list:
    """Option chain structure for a stock, index or future: expirations,
    strikes, multiplier and trading class per exchange. Without expiry the
    expirations are listed with strike ranges; with expiry the strikes listed
    for it. A future as underlying gives its futures options (FOP). Stocks
    default to the SMART chain; pass exchange to see another."""


async def option_quotes(underlying: dict, expiry: str, right: str = "both",
                        strikes_each_side: int = 5, trading_class: str = "",
                        timeout_sec: float = 6.0) -> dict:
    """Quotes and greeks for the strikes around the money on one expiry:
    the underlying's price, then for each strike bid/ask/last, implied vol,
    delta/gamma/vega/theta and open interest. right: C, P or both.
    Works for stock/index options and futures options (underlying a FUT).
    At most 60 option contracts per call."""


async def option_calc(contract: dict, underlying_price: float, volatility: float | None = None,
                      option_price: float | None = None) -> dict:
    """IBKR's option model for one option/futures option: give volatility
    (e.g. 0.35) for its theoretical price and greeks, or option_price for its
    implied volatility and greeks."""


async def scanner(scan_code: str, instrument: str = "STK",
                  location: str = "STK.US.MAJOR", rows: int = 25,
                  above_price: float | None = None, below_price: float | None = None,
                  above_volume: int | None = None, market_cap_above: float | None = None,
                  market_cap_below: float | None = None, filters: dict | None = None) -> list:
    """IBKR market scanner: the rows IBKR ranks by the scan_code you name.
    scan_code has no default. IBKR's codes include (alphabetical) HALTED,
    HIGH_OPEN_GAP, HIGH_OPT_IMP_VOLAT, HOT_BY_PRICE, HOT_BY_VOLUME,
    LOW_OPEN_GAP, MOST_ACTIVE, MOST_ACTIVE_USD, OPT_VOLUME_MOST_ACTIVE,
    TOP_OPEN_PERC_GAIN, TOP_OPEN_PERC_LOSE, TOP_PERC_GAIN, TOP_PERC_LOSE,
    TOP_TRADE_COUNT. instrument: STK, FUT.US, IND.US, ETF.EQ.US ... location:
    STK.US.MAJOR, STK.US, STK.NASDAQ, STK.NYSE, FUT.US ... filters: extra IBKR
    filter tags as {"tag": "value"} strings.

    IBKR scans the whole market; what comes back is only what the filters
    leave and the rows hold. A stock the filters drop is not in the answer
    at all, so nothing here says it is moving:
      above_volume: shares traded so far today, as of the scan. A stock at
        the start of a move has traded little yet, so a floor leaves it out
        until its volume catches up, however far it has moved.
      above_price / below_price: the current price. A stock that moves
        through a bound leaves or enters the answer.
      market_cap_above / market_cap_below: in millions of USD.
      rows: at most 50; anything ranked lower is cut off.
    Each row is a rank and a contract only: no price, change or volume (ask
    quote or bars for those)."""


async def news(contract: dict, limit: int = 10, providers: list[str] | None = None) -> list:
    """Recent news headlines for a contract from the IBKR news providers the
    account has (all of them unless providers is given, e.g. ["BRFG","DJNL"]).
    Read one with news_article."""


async def news_article(provider: str, article_id: str) -> dict:
    """Full text of one news article (provider and article_id from news)."""


# ── orders ───────────────────────────────────────────────────────────

async def place_order(contract: dict, action: str, quantity: float | None = None, order_type: str = "LMT",
                      limit_price: float | None = None, stop_price: float | None = None,
                      trail_amount: float | None = None, trail_percent: float | None = None,
                      trail_stop_price: float | None = None, limit_offset: float | None = None,
                      tif: str = "DAY", good_till: str = "", outside_rth: bool = False,
                      oca_group: str = "", order_ref: str = "", cash_quantity: float | None = None,
                      reason: str = "") -> dict:
    """Place an order. Returns its order_id, perm_id and status once IBKR
    acknowledges it (or IBKR's rejection)."""


place_order.__doc__ += ORDER_DOC[:-3] + REASON_DOC


async def preview_order(contract: dict, action: str, quantity: float | None = None, order_type: str = "LMT",
                        limit_price: float | None = None, stop_price: float | None = None,
                        trail_amount: float | None = None, trail_percent: float | None = None,
                        trail_stop_price: float | None = None, limit_offset: float | None = None,
                        tif: str = "DAY", good_till: str = "", outside_rth: bool = False,
                        cash_quantity: float | None = None) -> dict:
    """Preview an order without placing it (IBKR what-if): commission and
    the change to initial / maintenance margin and equity with loan, plus any
    warning. A permission or price problem comes back as IBKR's error."""


preview_order.__doc__ += ORDER_DOC


async def place_bracket_order(contract: dict, action: str, quantity: float, take_profit: float,
                              stop_loss: float, entry_type: str = "LMT", limit_price: float | None = None,
                              stop_limit_price: float | None = None, tif: str = "DAY",
                              outside_rth: bool = False, order_ref: str = "", reason: str = "") -> dict:
    """Entry plus a take-profit limit and a stop-loss, linked: the exits go
    live when the entry fills and one cancels the other. entry_type LMT
    (needs limit_price) or MKT. stop_limit_price makes the stop a STP LMT.
    action is the entry side (BUY to open long, SELL to open short). Works for
    any contract spec (see contract_details).

    Stocks: the entry goes in with the stop as its only attached order (IBKR
    holds the stop of a stock bracket whose exits together exceed the
    account's position — on a hard-to-borrow stock it never fires). When the
    entry is complete the broker replaces that stop with a standalone stop
    and take-profit in one OCA group, sized to the fill. take_profit reads
    "pending" until then. The attached stop protects throughout, even if the
    broker restarts. Other contracts: IBKR's native three-order bracket.
    reason: why, in your own words, in at most 30 characters. The broker
    keeps it with the order (it is not sent to IBKR; longer text is cut at
    30) and the owner reads it in the dashboard's ledger beside the fill. A bracket's reason goes on its entry: its stop and target read as what they did (stopped out, take profit)."""


async def modify_order(order_id: int | str | None = None, perm_id: int | str | None = None,
                       quantity: float | None = None, limit_price: float | None = None,
                       stop_price: float | None = None, trail_amount: float | None = None,
                       trail_percent: float | None = None, tif: str = "") -> dict:
    """Change an open order you placed (by order_id, or perm_id): quantity,
    limit_price, stop_price (STP trigger), trail_amount, trail_percent, tif.
    IBKR allows only the placing connection to modify."""


async def cancel_order(order_id: int | str | None = None, perm_id: int | str | None = None) -> dict:
    """Cancel an open order you placed (by order_id, or perm_id). Orders
    placed by other programs on the account are refused, never cancelled."""


async def cancel_my_orders() -> list:
    """Cancel every open order you placed. Orders placed by other programs on
    the account are left alone."""


async def open_orders(all_clients: bool = True) -> list:
    """Open orders. all_clients = true lists every client's open orders on
    the account (each marked mine true/false); false lists only yours."""


async def completed_orders(api_only: bool = False, limit: int = 100) -> list:
    """Today's filled, cancelled and rejected orders on the account (all
    clients; api_only leaves out orders entered in TWS / the web portal)."""


async def get_order(order_id: int | str | None = None, perm_id: int | str | None = None) -> dict:
    """One order by perm_id (or order_id), whoever placed it and whatever
    its status: working, filled, cancelled, rejected. How far back the
    broker can look one up is the broker's: IBKR, open orders and those
    completed today; Ironbeam, the current session's; TradeStation, 90
    days; Alpaca, any order of the account. An order the broker no longer
    lists is refused, saying so."""


async def executions(symbol: str = "", sec_type: str = "", since: str = "", mine_only: bool = False) -> list:
    """Executions (fills) on the account, with commission and realized P&L:
    today's by default, or since "YYYYMMDD HH:MM:SS" (IBKR keeps up to 7
    days). Filter by symbol / sec_type; mine_only keeps yours."""


async def close_position(contract: dict, quantity: float | None = None, order_type: str = "MKT",
                         limit_price: float | None = None, tif: str = "DAY",
                         outside_rth: bool = False, reason: str = "") -> dict:
    """Close (or reduce) an account position in one contract: sells a long,
    buys back a short. quantity defaults to the whole account position and is
    capped at it. Your own open orders on the contract are cancelled first so
    a resting stop or target cannot fill on top of the close; other programs'
    orders are listed in the result, never cancelled. Outside regular hours
    use order_type LMT with limit_price and outside_rth.
    reason: why, in your own words, in at most 30 characters. The broker
    keeps it with the order (it is not sent to IBKR; longer text is cut at
    30) and the owner reads it in the dashboard's ledger beside the fill."""


async def exercise_option(contract: dict, quantity: int, lapse: bool = False,
                          override: bool = False) -> dict:
    """Exercise (or, lapse = true, let lapse) long option / futures option
    contracts held in the account. override = true exercises even when IBKR's
    rules would not (e.g. out of the money)."""


TOOLS = {f.__name__: f for f in (
    status, account, positions, search_symbols, contract_details, market_status,
    get_market_schedule, quote, depth, bars, option_chain, option_quotes, option_calc, scanner,
    news, news_article, place_order, preview_order, place_bracket_order, modify_order,
    cancel_order, cancel_my_orders, open_orders, completed_orders, get_order, executions, close_position,
    exercise_option)}


def bind(name, args):
    """A tool's arguments checked against its signature, defaults filled.
    Raises TypeError naming what is wrong."""
    try:
        stub = TOOLS[name]
    except KeyError:
        raise TypeError(f"unknown tool {name!r}")
    bound = inspect.signature(stub).bind(**(args or {}))
    bound.apply_defaults()
    return dict(bound.arguments)
