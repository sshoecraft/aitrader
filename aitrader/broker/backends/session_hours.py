"""A contract's trading and liquid hours, parsed: the hours format every
backend speaks. It is IBKR's (a contract's details carry them as one string
each, in the contract's own time zone, timeZoneId); the backends whose broker
publishes no hours render their exchange calendars into it
(exchange_hours.py, Alpaca's calendar), so the parsing, the waits and the
dashboard read every backend's hours one way. (It was ibkr_hours.py until
2.16.0, when the IBKR backend became one extra of several.)

    20261029:1900-20261030:0745;20261030:0830-20261030:1320;20261031:CLOSED
    20260518:0930-1600,1700-2000;20260520:CLOSED

Entries are separated by ';'. An entry is a day and either CLOSED or one or
more windows separated by ','; a window's end names its own date when it
crosses midnight, and is on the entry's day when it does not. trading_hours
is every session the contract trades (a stock's pre-market and after-hours
included); liquid_hours is its regular session. The string covers about a
week ahead; holidays and early closes are in it.

Times out of here are tz-aware UTC.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
ET = ZoneInfo("America/New_York")


def stamp(day, hhmm, zone):
    """'20261029', '1900' in `zone` -> UTC. '2400' is the next midnight."""
    d = datetime.strptime(day, "%Y%m%d")
    hours, minutes = int(hhmm[:2]), int(hhmm[2:4])
    local = d.replace(tzinfo=zone) + timedelta(hours=hours, minutes=minutes)
    return local.astimezone(UTC)


def parse(hours, tz_name):
    """(windows, closed_days, covered_until): windows as [(open_utc,
    close_utc)] sorted by open; closed_days the YYYY-MM-DD dates IBKR lists
    CLOSED; covered_until the end of the last day the string speaks for."""
    zone = ZoneInfo(tz_name)
    windows, closed, last_day = [], [], None
    for entry in (hours or "").split(";"):
        entry = entry.strip()
        if not entry:
            continue
        day, _, rest = entry.partition(":")
        last_day = max(last_day or day, day)
        if rest.strip().upper() == "CLOSED":
            closed.append(f"{day[:4]}-{day[4:6]}-{day[6:8]}")
            continue
        for span in rest.split(","):
            start, _, end = span.strip().partition("-")
            end_day, _, end_hhmm = end.rpartition(":")
            windows.append((stamp(day, start, zone), stamp(end_day or day, end_hhmm, zone)))
    windows.sort()
    covered = stamp(last_day, "2400", zone) if last_day else None
    if windows and (covered is None or windows[-1][1] > covered):
        covered = windows[-1][1]
    return windows, closed, covered


def et_short(when):
    return when.astimezone(ET).strftime("%a %m/%d %H:%M ET") if when else None


def iso(when):
    return when.isoformat() if when else None


def status(windows, now):
    """Open right now, the current window's close, and the next window's
    open and close, from parsed windows."""
    current = next(((o, c) for o, c in windows if o <= now < c), None)
    upcoming = next(((o, c) for o, c in windows if o > now), None)
    return {
        "open_now": current is not None,
        "close_utc": iso(current[1] if current else None),
        "close_et": et_short(current[1] if current else None),
        "next_open_utc": iso(upcoming[0] if upcoming else None),
        "next_open_et": et_short(upcoming[0] if upcoming else None),
        "next_close_utc": iso(upcoming[1] if upcoming else None),
    }


def spans(windows, now, until):
    """The windows not yet over and starting before `until`."""
    out = []
    for o, c in windows:
        if c <= now or o >= until:
            continue
        a, b = o.astimezone(ET), c.astimezone(ET)
        et = (f"{a.strftime('%a %m/%d %H:%M')}–{b.strftime('%H:%M')} ET" if a.date() == b.date()
              else f"{a.strftime('%a %m/%d %H:%M')} → {b.strftime('%a %m/%d %H:%M')} ET")
        out.append({"open_utc": o.isoformat(), "close_utc": c.isoformat(), "et": et})
    return out
