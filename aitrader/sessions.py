"""Market session facts: the NYSE regular session, CME Globex, the forex
week, crypto. When a market is open — never a view on what to do in it.

NYSE and CME come from pandas_market_calendars, which knows holidays and early
closes. A library failure is raised, not papered over with a guessed 16:00:
a wrong close is worse than no answer. Forex has no exchange calendar; its
week is the convention Sunday 17:00 ET to Friday 17:00 ET, holiday-blind, and
is reported with source "rule" so the reader can tell. Crypto never closes.

All datetimes are tz-aware UTC. ET appears only in display strings. A day is
an exchange (ET) date: at 21:00 ET Monday it is still Monday's session that
has closed, not Tuesday's that is ahead.
"""

import functools
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas_market_calendars as mcal

UTC = timezone.utc
ET = ZoneInfo("America/New_York")
ASSET_CLASSES = ("stock", "options", "futures", "forex", "crypto")
LIBRARY_CALENDARS = {"stock": "NYSE", "futures": "CME_Equity"}


@functools.cache
def exchange_calendar(name):
    return mcal.get_calendar(name)


def as_utc(ts):
    dt = ts.to_pydatetime()
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def et_date(when):
    return when.astimezone(ET).date()


def et_display(when):
    """'2026-06-15 09:30:00 EDT' — the NYSE session clock."""
    return when.astimezone(ET).strftime("%Y-%m-%d %H:%M:%S %Z")


def local_display(when):
    """The host's wall clock, '2026-06-15 08:30:00 CDT'."""
    return when.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def et_short(when):
    return when.astimezone(ET).strftime("%a %m/%d %H:%M ET")


def format_span_et(opn, close):
    """'Mon 07/13 09:30–16:00 ET', or with both days when it spans midnight."""
    o, c = opn.astimezone(ET), close.astimezone(ET)
    if o.date() == c.date():
        return f"{o.strftime('%a %m/%d %H:%M')}–{c.strftime('%H:%M')} ET"
    return f"{o.strftime('%a %m/%d %H:%M')} → {c.strftime('%a %m/%d %H:%M')} ET"


def library_sessions(name, start_d, end_d):
    """[(open_utc, close_utc)] for the exchange calendar `name` over the
    exchange dates start_d..end_d inclusive."""
    sched = exchange_calendar(name).schedule(start_date=start_d, end_date=end_d)
    return [(as_utc(row.market_open), as_utc(row.market_close)) for row in sched.itertuples()]


def regular_session(day):
    """(open_utc, close_utc) of the NYSE regular session on exchange date
    `day`, or None when the exchange does not open that day."""
    rows = library_sessions("NYSE", day, day)
    return rows[0] if rows else None


def next_regular_open(start):
    """The first NYSE regular-session open at or after `start`. Fourteen days
    clears any closure the exchange has had."""
    d = et_date(start)
    for opn, close in library_sessions("NYSE", d, d + timedelta(days=14)):
        if opn >= start:
            return opn
    raise RuntimeError(f"no NYSE open within 14 days of {start.isoformat()}")


def forex_week_sessions(start_d, end_d):
    """Each Sunday 17:00 ET → Friday 17:00 ET week touching start_d..end_d."""
    rows = []
    sunday = start_d - timedelta(days=(start_d.weekday() + 1) % 7)
    while sunday <= end_d:
        rows.append((
            datetime.combine(sunday, time(17, 0), tzinfo=ET).astimezone(UTC),
            datetime.combine(sunday + timedelta(days=5), time(17, 0), tzinfo=ET).astimezone(UTC),
        ))
        sunday += timedelta(days=7)
    return rows


def class_sessions(asset_class, start_d, end_d):
    """(rows, source) for stock, futures or forex over start_d..end_d."""
    if asset_class in LIBRARY_CALENDARS:
        return library_sessions(LIBRARY_CALENDARS[asset_class], start_d, end_d), "library"
    if asset_class == "forex":
        return forex_week_sessions(start_d, end_d), "rule"
    raise ValueError(f"no session table for {asset_class!r}")


def week_schedule(now, days, classes):
    """The schedule for the next `days` days for each class in `classes`:
    open right now, every session's open/close, the next open and close, and
    the answering source. Plus the weekdays NYSE is closed in the window."""
    start_d = et_date(now) - timedelta(days=1)   # a session already in progress
    end_d = et_date(now) + timedelta(days=days)
    payload = {
        "as_of_utc": now.isoformat(),
        "as_of_et": et_short(now),
        "days": days,
        "classes": {},
    }
    for asset_class in ("stock", "futures", "forex"):
        if asset_class not in classes:
            continue
        rows, source = class_sessions(asset_class, start_d, end_d)
        current_close = next((c for o, c in rows if o <= now < c), None)
        next_open = next((o for o, c in rows if o > now), None)
        next_close = current_close or next((c for o, c in rows if o > now), None)
        payload["classes"][asset_class] = {
            "open_now": current_close is not None,
            "sessions": [{"open_utc": o.isoformat(), "close_utc": c.isoformat(),
                          "et": format_span_et(o, c)} for o, c in rows if c > now],
            "next_open_utc": next_open.isoformat() if next_open else None,
            "next_open_et": et_short(next_open) if next_open else None,
            "next_close_utc": next_close.isoformat() if next_close else None,
            "source": source,
        }
    if "options" in classes:
        payload["classes"]["options"] = {
            "note": "equity options trade the NYSE regular session (see stock); "
                    "some index options close later"}
    if "crypto" in classes:
        payload["classes"]["crypto"] = {"open_now": True, "always_open": True, "source": "rule"}
    if "stock" in classes:
        open_days = {et_date(o) for o, c in library_sessions("NYSE", et_date(now), end_d)}
        closed, d = [], et_date(now)
        while d <= end_d:
            if d.weekday() < 5 and d not in open_days:
                closed.append(d.isoformat())
            d += timedelta(days=1)
        payload["stock_closed_weekdays_in_window"] = closed
    return payload
