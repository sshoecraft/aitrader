"""What the trader turned down, and how that has gone.

A trade leaves a record; a stock turned down leaves none, so a lesson that
says "don't" is only ever tested when it is broken. The app's daily audit
judges each pass on what was known when it was made, measures afterwards what
buying there would have paid, and hands both here (service.py, /pass). This
module is the counting and the wording.

One pass that ran proves nothing, so what the trader is shown is the count
over every stock like the one in front of it, and the last such pass whole:
its own words, the review's verdict (labelled as the review's, and written
before the outcome was known), and what the price did.

What makes two stocks alike is the app's: it names the features of each pass
and asks with the same ones. Stdlib only.
"""

from datetime import datetime, timezone

FIELDS = ("id", "symbol", "at", "source", "price", "features", "words", "reasons", "verdict", "thin",
          "would_pay_pct", "rose_pct", "later", "bought")
#: A record over fewer than this says so, as the records of its trades do.
FEW = 10
WORDS_MAX = 420
#: Of the same stock, at its entry.
SAME_STOCK_SHOWN = 3


def moment(text):
    at = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def clip(text, most=WORDS_MAX):
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " ..."


def wrong_with(p):
    """Why this is no pass to keep, in words; empty when it is one."""
    if not isinstance(p, dict):
        return "not an object"
    for field in ("id", "symbol", "at"):
        if not p.get(field):
            return f"no {field}"
    if not isinstance(p.get("features"), dict):
        return "no features"
    try:
        moment(p["at"])
    except ValueError:
        return f"at {p['at']!r} is not an ISO time"
    return ""


def alike(kept, features):
    """The kept passes and buys whose features hold every one asked."""
    if not features:
        return []
    return sorted((p for p in kept if all(p["features"].get(k) == v for k, v in features.items())),
                  key=lambda p: moment(p["at"]))


def signed(x, unit="%"):
    return f"{'+' if x >= 0 else '-'}${abs(x):,.2f}" if unit == "$" else f"{x:+.1f}%"


def first_day(times):
    """" since <day>", the first of these; "" when there is none."""
    return f" since {min(moment(t) for t in times):%Y-%m-%d}" if times else ""


def buys(kept, features, trades):
    """([P&L of each buy alike], since when buys are counted). From `trades`,
    the closed trades the trader's record counts, where they carry the features
    asked; else from the audit's own buys. The audit's begin on its first day,
    and an alert said "net -$879.98" of stocks whose record, at the hold five
    seconds later, was +$501.81 (AIIO, 2026-12-23)."""
    known = [t for t in trades or [] if all(k in (t.get("features") or {}) for k in features)]
    if features and known:
        return ([t["pnl"] for t in known if all(t["features"][k] == v for k, v in features.items())],
                first_day([t["opened"] for t in trades]))
    return [p["bought"]["pnl"] for p in alike(kept, features) if p.get("bought")], first_day([p["at"] for p in kept])


def count_line(passed, bought, said, measure, passed_since="", bought_since=""):
    """The count over these passes and the P&L of these buys, each with the day
    it is counted from. `measure` is how a pass was tested, in the app's
    words."""
    tested = [p["would_pay_pct"] for p in passed if not p.get("thin") and p.get("would_pay_pct") is not None]
    thin = sum(1 for p in passed if p.get("thin"))
    line = f"you passed on {len(passed)}{passed_since}"
    if tested:
        line += (f"; bought then, {sum(x > 0 for x in tested)} of {len(tested)} would have paid, on average "
                 f"{signed(sum(tested) / len(tested))} ({measure})")
    if thin:
        line += f"; {thin} {'was' if thin == 1 else 'were'} too thin to buy"
    if bought:
        line += (f". You bought {len(bought)}{bought_since}: {sum(x > 0 for x in bought)} won, net "
                 f"{signed(sum(bought), '$')}")
    n = len(tested) + len(bought)
    few = f" (only {n}: too few to be a finding)" if n < FEW else ""
    return f"Your record with stocks like this ({said}): {line}{few}."


def pass_line(p):
    """One pass whole: whose words are whose, and what came after."""
    out = [f"{p['symbol']}, {moment(p['at']):%Y-%m-%d %H:%M} UTC"
           + (f", at {p['price']:g}" if p.get("price") else "") + "."]
    out.append(f"You wrote: \"{clip(p['words'])}\"" if p.get("words") else "You wrote nothing about it.")
    if p.get("verdict"):
        out.append(f"The review of it, written before its outcome was known (the review loop's verdict, not your "
                   f"words): {clip(p['verdict'], 600)}")
    after = []
    if p.get("rose_pct") is not None:
        after.append(f"it rose at most {signed(p['rose_pct'])} from there by the close")
    if p.get("would_pay_pct") is not None:
        after.append("it was too thin to buy" if p.get("thin") else
                     f"bought then it would have paid {signed(p['would_pay_pct'])}")
    if after:
        out.append("After it: " + ", and ".join(after) + ".")
    if p.get("later"):
        out.append(f"Later that day (the review loop's words): {clip(p['later'], 300)}")
    return " ".join(out)


def like_text(kept, symbol, features, said, measure, trades=None):
    """What the trader is shown of its record with stocks like this one; ""
    when it has none. `trades`: the closed trades its record counts, for the
    buys (see buys()). The last pass shown is one on this stock when there is
    one, else the newest like it."""
    mine = sorted((p for p in kept if p["symbol"] == symbol and not p.get("bought")), key=lambda p: moment(p["at"]))
    passed = [p for p in alike(kept, features) if not p.get("bought")]
    bought, bought_since = buys(kept, features, trades)
    parts = [count_line(passed, bought, said, measure, first_day([p["at"] for p in kept]), bought_since)] \
        if passed or bought else []
    if mine:
        parts.append(f"The last time you passed on {symbol}: {pass_line(mine[-1])}")
    elif passed:
        parts.append(f"The last one you passed on: {pass_line(passed[-1])}")
    return "\n".join(parts)


def stock_text(kept, symbol):
    """The trader's passes on this stock, newest first, for its entry."""
    mine = sorted((p for p in kept if p["symbol"] == symbol and not p.get("bought")),
                  key=lambda p: moment(p["at"]), reverse=True)
    if not mine:
        return ""
    newest = f"; the newest {SAME_STOCK_SHOWN}" if len(mine) > SAME_STOCK_SHOWN else ""
    return (f"Times you passed on {symbol} before: {len(mine)}{newest}:\n"
            + "\n".join(f"- {pass_line(p)}" for p in mine[:SAME_STOCK_SHOWN]))
