"""The text of each memory, built from the instance's own records.

Every line is a fact: what was bought or sold, at what price, when; how a
trade ended; what the broker refused; what the control plane could not do;
when a connection was down. Times are absolute (UTC, to the minute), so a
line never ages wrong. Nothing here carries an account id or says which kind
of account it is (the daemon has scrubbed what it records), and nothing the
trader wrote (its order reasons and tags) is ever put in a line.
"""

from datetime import datetime, timezone

# IBKR's "no value" for realized P&L is ~1.8e308.
NO_VALUE = 1e100


def when(iso):
    if not iso:
        return None
    t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def stamp(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def price(x):
    text = f"{float(x):.8f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def quantity(x):
    return f"{float(x):g}"


def money(x):
    return f"{float(x):+,.2f} USD"


def realized(value):
    if value is None:
        return None
    value = float(value)
    return None if abs(value) > NO_VALUE else value


def name(symbol, root):
    """MESZ26 (MES) for a future, F for a stock."""
    return symbol if not root or root == symbol else f"{symbol} ({root})"


def bought(side):
    return str(side or "").upper() in ("BUY", "BOT", "B")


def fill_text(fill, root, nth=1):
    """One execution, to the second. aimemory keeps a line identical to a live
    one as that one row, so two 1-lot fills of an order at one price in one
    second would read as a single 1-lot fill; the second and later carry
    their place in the order."""
    verb = "Bought" if bought(fill["side"]) else "Sold"
    at = when(fill["fill_time"]).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"{verb} {quantity(fill['qty'])} {name(fill['symbol'], root)} at {price(fill['price'])} ({at})"
    return line + (f", fill {nth} of the order." if nth > 1 else ".")


# Broker messages that name the kind of account. The memory says neither
# paper nor live (the owner's ruling, 2026-10-28); the fact stays, the word goes.
ACCOUNT_WORDS = (("competing live session", "competing session"),)


def neutral(text):
    for said, kept in ACCOUNT_WORDS:
        text = text.replace(said, kept)
    return text


def duration(seconds):
    seconds = max(0, int(seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min" if minutes else f"{seconds} s"


def trade_text(trade):
    """A closed trade: a position from flat back to flat."""
    side = "long" if trade["side"] > 0 else "short"
    opened, closed = when(trade["opened_at"]), when(trade["closed_at"])
    entry = trade["entry_value"] / trade["entry_qty"]
    exit_ = trade["exit_value"] / trade["exit_qty"]
    line = (f"Closed a {side} of {quantity(trade['entry_qty'])} {name(trade['symbol'], trade['root'])}: "
            f"opened {stamp(opened)} at {price(entry)}, closed {stamp(closed)} at {price(exit_)}, "
            f"held {duration((closed - opened).total_seconds())}")
    if trade.get("realized") is not None:
        line += f"; realized {money(trade['realized'])} net of commissions"
    return line + "."


def rejected_text(order, ts):
    """An order the broker refused, in the broker's own words where it gave any."""
    c = order.get("contract") or {}
    symbol = c.get("local_symbol") or c.get("symbol") or "?"
    parts = [str(order.get("action") or "").lower(), quantity(order.get("quantity") or 0), symbol,
             str(order.get("order_type") or "")]
    for key, label in (("limit_price", "limit"), ("stop_price", "stop")):
        if order.get(key) is not None:
            parts.append(f"{label} {price(order[key])}")
    line = f"The broker rejected an order to {' '.join(p for p in parts if p)} ({stamp(when(ts))})"
    said = [str(m) for m in (order.get("messages") or order.get("errors") or []) if m]
    return neutral(line + (f": {'; '.join(said)}." if said else "."))


def report_text(body, ts):
    """A control-plane report it wrote itself: a withhold, an expiry, a
    foreign fill. Its text is the plane's, rendered from the task's fields;
    a raw order dump the plane appends to a refusal ("; the order is ...") is
    left off."""
    text = str(body.get("text") or "").strip()
    text = text.split("; the order is ", 1)[0].rstrip(".")
    return neutral(f"Control plane, {stamp(when(ts))}: {text}.")


def outage_text(what, down_ts, up_ts):
    down, up = when(down_ts), when(up_ts)
    seconds = lambda t: t.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return (f"The {what} connection was down from {seconds(down)} to {seconds(up)} "
            f"({duration((up - down).total_seconds())}).")


def record_text(root, record):
    """The running record of one contract root: counts and a sum. The trades
    that came out at $0 are said only where there are any."""
    even = f"{record['even']} with neither, " if record["even"] else ""
    return (f"{root}: {record['closed']} trades closed since {when(record['since']).strftime('%Y-%m-%d')}, "
            f"{record['gains']} with a gain, {record['losses']} with a loss, {even}"
            f"net realized {money(record['net'])}.")
