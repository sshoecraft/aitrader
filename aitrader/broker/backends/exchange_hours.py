"""Trading hours from exchange calendars, for the backends whose broker
publishes none (TradeStation, Ironbeam).

Neither TradeStation's WebAPI v3 nor Ironbeam's API gives session hours for
a symbol, so those backends answer market_status and get_market_schedule
from pandas_market_calendars: NYSE for US stocks and options (pre-market,
regular, after-hours), and for a future the CME Group calendar of its own
product, chosen by the contract's root. Holidays and early closes come from
the calendar.

A root not in ROOT_CALENDARS has no hours here: it is refused with that
reason, never answered with another product's hours. (The scheduler this
replaced answered every future with CME equity-index hours, which the
grains, energy and metals do not keep.)

The windows are rendered in IBKR's trading-hours string format
(`20261029:1700-20261030:1600;20261031:CLOSED`), so the parsing, the
dashboard and the trader's waits read them exactly as they read IBKR's.

For futures the calendars give one Globex session (with any daily break)
and no separate regular session: liquid hours equal trading hours.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import pandas_market_calendars as calendars

UTC = timezone.utc

# A future's root -> its product's calendar. A fact table: which exchange
# session a product trades, not an opinion about it. CME's own codes, which
# TradeStation uses for these products; TradeStation's older roots (C, S, W,
# TY, US, FV, TU) are listed beside the CME ones.
ROOT_CALENDARS = {
    # equity index
    **{r: "CME Globex Equity" for r in ("ES", "MES", "NQ", "MNQ", "RTY", "M2K", "EMD")},
    **{r: "CBOT_Equity" for r in ("YM", "MYM")},
    # energy
    **{r: "CMEGlobex_Crude" for r in ("CL", "MCL", "QM")},
    **{r: "CMEGlobex_NatGas" for r in ("NG", "QG", "MNG")},
    "RB": "CMEGlobex_RB",
    "HO": "CMEGlobex_HO",
    # metals
    **{r: "CMEGlobex_Gold" for r in ("GC", "MGC", "1OZ")},
    **{r: "CMEGlobex_Silver" for r in ("SI", "SIL")},
    **{r: "CMEGlobex_Copper" for r in ("HG", "MHG")},
    "PL": "CMEGlobex_Platinum",
    # grains and oilseeds
    **{r: "CMEGlobex_Grains" for r in ("ZC", "ZS", "ZW", "ZM", "ZL", "ZO", "KE", "XC", "XW", "XK",
                                        "MZC", "MZS", "MZW", "MZM", "MZL", "C", "S", "W", "SM", "BO")},
    # currencies
    **{r: "CMEGlobex_FX" for r in ("6E", "6J", "6B", "6A", "6C", "6S", "6N", "6M",
                                    "M6E", "M6A", "M6B", "MJY", "MCD", "MSF")},
    # interest rates
    **{r: "CBOT_InterestRate" for r in ("ZN", "ZB", "ZF", "ZT", "UB", "TN", "TY", "US", "FV", "TU")},
    # crypto futures
    **{r: "CME Globex Cryptocurrencies" for r in ("BTC", "MBT", "ETH", "MET")},
    # livestock
    **{r: "CMEGlobex_Livestock" for r in ("LE", "GF", "HE")},
}

STOCK_CALENDAR = "NYSE"
# How far the rendered hours reach, like IBKR's week of trading hours.
DAYS_AHEAD = 8


def calendar_for(sec_type, root):
    """The calendar name for a contract, or None when this module has none."""
    sec_type = (sec_type or "").upper()
    if sec_type in ("STK", "OPT"):
        return STOCK_CALENDAR
    if sec_type in ("FUT", "CONTFUT", "FOP"):
        return ROOT_CALENDARS.get((root or "").upper())
    return None


def windows(name, now=None, days=DAYS_AHEAD):
    """(time zone, trading windows, liquid windows, closed days) from a day
    back to `days` ahead: windows as [(open_utc, close_utc)], closed days
    the weekdays the calendar has no session on."""
    now = now or datetime.now(UTC)
    cal = calendars.get_calendar(name)
    start = (pd.Timestamp(now).tz_convert("UTC").normalize() - pd.Timedelta(days=1)).tz_localize(None)
    end = start + pd.Timedelta(days=days + 1)
    if name == STOCK_CALENDAR:
        sched = cal.schedule(start, end, start="pre", end="post")
    else:
        sched = cal.schedule(start, end)
    trading, liquid = [], []
    for _, row in sched.iterrows():
        opened, closed = row["market_open"].to_pydatetime(), row["market_close"].to_pydatetime()
        if name == STOCK_CALENDAR:
            trading.append((row["pre"].to_pydatetime(), row["post"].to_pydatetime()))
            liquid.append((opened, closed))
            continue
        if "break_start" in row and row["break_start"] < row["break_end"]:
            spans = [(opened, row["break_start"].to_pydatetime()), (row["break_end"].to_pydatetime(), closed)]
        else:
            spans = [(opened, closed)]
        trading.extend(spans)
        liquid.extend(spans)
    sessions = {d.date() for d in sched.index}
    closed_days = []
    day = start
    while day <= end:
        if day.weekday() < 5 and day.date() not in sessions:
            closed_days.append(day.date().isoformat())
        day += pd.Timedelta(days=1)
    return str(cal.tz), sorted(trading), sorted(liquid), closed_days


def ibkr_string(spans, closed_days, tz_name):
    """Windows in IBKR's hours-string format, in `tz_name`: each window under
    the local day it opens on, its end with its own date."""
    zone = ZoneInfo(tz_name)
    by_day = {}
    for opened, closed in spans:
        a, b = opened.astimezone(zone), closed.astimezone(zone)
        by_day.setdefault(a.strftime("%Y%m%d"), []).append(
            f"{a.strftime('%H%M')}-{b.strftime('%Y%m%d')}:{b.strftime('%H%M')}")
    for day in closed_days:
        by_day.setdefault(day.replace("-", ""), None)
    entries = []
    for day in sorted(by_day):
        entries.append(f"{day}:CLOSED" if by_day[day] is None else f"{day}:{','.join(by_day[day])}")
    return ";".join(entries)


def hours_strings(sec_type, root, now=None):
    """(time zone, trading_hours, liquid_hours) strings for a contract, or
    None when no calendar covers it."""
    name = calendar_for(sec_type, root)
    if name is None:
        return None
    tz_name, trading, liquid, closed = windows(name, now)
    return tz_name, ibkr_string(trading, closed, tz_name), ibkr_string(liquid, closed, tz_name)
