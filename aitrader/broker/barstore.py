"""Bars kept: every bar the broker daemon downloads, in bars.db.

Bars are the market's, not the account's, so they are kept apart from
broker.db, in their own file (broker.toml [broker] bars_db, by default
~/.local/share/aitrader/bars.db in the instance's home). Archiving or
replacing broker.db, as a change of broker does, leaves them.

Every bars read of every client (the trader's, its scripts', the memory
service's, the dashboard's, a report's) goes through the daemon, so every
one is served from here where it can be, and a bar once complete is never
downloaded again:

- A past window (an explicit end) is answered from here when a kept span
  covers it. A backend that takes no end (Ironbeam's history loads back from
  now) has the window read up to now, kept, and answered from here.
- A live read (no end: up to now) still goes to the broker, for only the bars
  since those kept: the kept history and the fresh bars are one answer, and
  its last bar is always the broker's, so nothing trades on a kept bar.

Kept by the market, not the broker: a stock by its symbol, a future by its
exchange, root and month (MES March 2027 is FUT:CME:MES:202703 whichever
broker served it), with the bar size, what was shown, and whether the
regular session only was asked. Each bar is kept exactly as the broker gave
it, with the backend that served it.

The backends differ in what a bar's time means and what a duration counts
(SOURCES). Intraday bars are stamped at their start by every backend here. A
daily bar is IBKR's date ("2026-12-16") and Ironbeam's session end
("2026-12-16T22:00:05+00:00"); both are kept under the session's date. IBKR
counts a duration in days as sessions; Ironbeam's "N D" is N x 24 hours.
Only what is known of a backend is served: IBKR's daily bars are kept but go
to IBKR as before, and a backend not named in SOURCES has its intraday stock
and futures bars kept and served for windows in seconds only.
"""

import json
import os
import re
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

SCHEMA = """
-- Every completed bar the broker daemon was given, by market (barstore.py).
CREATE TABLE IF NOT EXISTS bars (
    market   TEXT NOT NULL,      -- STK:<symbol> | FUT:<exchange>:<root>:<YYYYMM>
    bar_size TEXT NOT NULL,      -- as asked, lower case: "1 min", "1 day"
    what     TEXT NOT NULL,      -- TRADES, MIDPOINT, ...
    rth      INTEGER NOT NULL,   -- 1: the regular session only; 0 where the backend has no such choice
    time     TEXT NOT NULL,      -- intraday: the bar's start, UTC ISO; daily: its session's date
    bar      TEXT NOT NULL,      -- the bar as the broker gave it (JSON)
    source   TEXT NOT NULL,      -- the backend that served it
    kept_at  TEXT NOT NULL,
    PRIMARY KEY (market, bar_size, what, rth, time)
) WITHOUT ROWID;
-- Spans the broker answered in full: every bar it had in [start, end) is above.
CREATE TABLE IF NOT EXISTS spans (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    market   TEXT NOT NULL,
    bar_size TEXT NOT NULL,
    what     TEXT NOT NULL,
    rth      INTEGER NOT NULL,
    start    TEXT NOT NULL,      -- intraday: UTC ISO; daily: a session date
    end      TEXT NOT NULL,      -- exclusive
    contract TEXT NOT NULL,      -- the contract as the broker reported it (JSON)
    source   TEXT NOT NULL,
    kept_at  TEXT NOT NULL,
    whole    INTEGER NOT NULL DEFAULT 0   -- 1: the broker had no bar before start (the contract's first)
);
CREATE INDEX IF NOT EXISTS idx_spans ON spans(market, bar_size, what, rth);
-- When each kind of bar of each market was last asked for, by anyone: what
-- the daemon keeps current by itself (fresh()).
CREATE TABLE IF NOT EXISTS asked (
    market   TEXT NOT NULL,
    bar_size TEXT NOT NULL,
    what     TEXT NOT NULL,
    rth      INTEGER NOT NULL,
    at       TEXT NOT NULL,
    PRIMARY KEY (market, bar_size, what, rth)
) WITHOUT ROWID;
"""

UNITS = {"sec": 1, "secs": 1, "min": 60, "mins": 60, "hour": 3600, "hours": 3600}
#: The fields a bar must have to be kept.
WHOLE = ("open", "high", "low", "close")
DAILY = "1 day"

#: What each backend's bars mean.
#:   takes_end:   it answers a window that ended in the past (an explicit end)
#:   rth:         use_rth changes its bars (else they are the whole session, kept under rth 0)
#:   daily_stamp: a daily bar's time: "date" (the session's date) or "end" (a timestamp at
#:                the session's end); None: daily bars are not kept
#:   serve_daily: daily windows are answered from here (IBKR's go to IBKR, as before)
#:   day_hours:   "N D" on an intraday bar is N x 24 hours (else sessions: not served)
SOURCES = {
    "ibkr": {"takes_end": True, "rth": True, "daily_stamp": "date", "serve_daily": False, "day_hours": False},
    "ironbeam": {"takes_end": False, "rth": False, "daily_stamp": "end", "serve_daily": True, "day_hours": True},
}
OTHER = {"takes_end": True, "rth": True, "daily_stamp": None, "serve_daily": False, "day_hours": False}

#: Bars asked again past those kept on a live read: the newest kept bar, and
#: one before it, are read again, so a bar the broker corrected after it
#: closed is replaced.
OVERLAP_BARS = 2
#: How many spans a coverage walk follows before it stops.
MAX_SPANS = 200
#: The most bars a read up to now asks for, to answer a past window on a
#: backend that takes no end.
REFILL_MOST = 30000


def rules(source):
    return SOURCES.get(str(source or "").lower(), OTHER)


def connect(path):
    """bars.db, created with its schema if it is not there."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    # Columns added after a bars.db was first created.
    if "whole" not in {r[1] for r in conn.execute("PRAGMA table_info(spans)")}:
        conn.execute("ALTER TABLE spans ADD COLUMN whole INTEGER NOT NULL DEFAULT 0")
    return conn


class Store:
    """bars.db's one write connection, serialized: the daemon serves calls
    on several threads."""

    def __init__(self, path):
        self.path = path
        self.conn = connect(path)
        self.lock = threading.Lock()

    def __call__(self, fn, *args, **kwargs):
        with self.lock:
            return fn(self.conn, *args, **kwargs)


# ── what a bar is ────────────────────────────────────────────────────

def bar_seconds(bar_size):
    """60 for "1 min"; None for a daily or longer bar."""
    m = re.fullmatch(r"\s*(\d+)\s+([a-z]+)\s*", str(bar_size or "").lower())
    if not m or m.group(2) not in UNITS:
        return None
    return int(m.group(1)) * UNITS[m.group(2)]


def size_of(bar_size):
    return " ".join(str(bar_size or "").lower().split())


def moment(text):
    t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def stamp(t):
    return t.astimezone(timezone.utc).isoformat()


def is_date(text):
    return len(str(text)) == 10


def end_of(end):
    """An explicit end as IBKR takes it: "20261216 14:09:00 US/Eastern", or
    "20261216-19:09:00" (UTC). None for "" (now) or an end with no time zone
    (TWS's own zone, which this cannot know)."""
    m = re.fullmatch(r"(\d{8})([ -])(\d{2}:\d{2}:\d{2})(?: (\S+))?", str(end or "").strip())
    if not m:
        return None
    zone = timezone.utc if m.group(2) == "-" else (ZoneInfo(m.group(4)) if m.group(4) else None)
    if zone is None:
        return None
    return datetime.strptime(m.group(1) + m.group(3), "%Y%m%d%H:%M:%S").replace(tzinfo=zone)


def duration_of(duration):
    """(number, unit letter) of a duration such as "600 S" or "40 D"; None."""
    m = re.fullmatch(r"\s*(\d+)\s+([SDWMY])\s*", str(duration or "").upper())
    return (int(m.group(1)), m.group(2)) if m else None


def market_of(contract):
    """The market a contract is, whichever broker named it: STK:<symbol> or
    FUT:<exchange>:<root>:<YYYYMM>; None for anything else."""
    c = contract or {}
    sec = str(c.get("sec_type") or "").upper()
    symbol = str(c.get("symbol") or "").upper()
    if not symbol:
        return None
    if sec in ("", "STK"):
        return f"STK:{symbol}"
    if sec == "FUT":
        exchange = str(c.get("exchange") or "").upper()
        expiry = str(c.get("expiry") or c.get("last_trade_date") or "").replace("-", "")[:6]
        if exchange and len(expiry) == 6 and expiry.isdigit():
            return f"FUT:{exchange}:{symbol}:{expiry}"
    return None


def market_for(conn, contract):
    """The market a request's contract names: from its own fields, else from
    a span kept for the same contract (a request names a future by its
    broker's id or without its exchange)."""
    c = contract or {}
    found = market_of(c)
    if found:
        return found
    tests = []
    if c.get("con_id") is not None:
        tests.append(("json_extract(contract, '$.con_id') = ?", int(c["con_id"])))
    if c.get("exch_sym"):
        tests.append(("json_extract(contract, '$.exch_sym') = ?", str(c["exch_sym"])))
    if c.get("local_symbol"):
        tests.append(("json_extract(contract, '$.local_symbol') = ?", str(c["local_symbol"])))
    if c.get("symbol") and c.get("expiry"):
        tests.append(("upper(json_extract(contract, '$.symbol')) = ? AND substr(replace("
                      "json_extract(contract, '$.expiry'), '-', ''), 1, 6) = ?",
                      (str(c["symbol"]).upper(), str(c["expiry"]).replace("-", "")[:6])))
    for where, value in tests:
        row = conn.execute(f"SELECT market FROM spans WHERE {where} ORDER BY id DESC LIMIT 1",
                           value if isinstance(value, tuple) else (value,)).fetchone()
        if row:
            return row[0]
    return None


def kind(args, source):
    """(market-less key parts, rules) of a request: (bar_size, what, rth)."""
    r = rules(source)
    what = str(args.get("what_to_show") or "TRADES").upper()
    rth = int(bool(args.get("use_rth"))) if r["rth"] else 0
    return (size_of(args.get("bar_size", "5 mins")), what, rth), r


def session_date(bar, r):
    """A daily bar's session date, by its backend's stamp; None when not known."""
    t = bar.get("time")
    if not t:
        return None
    if is_date(t):
        return str(t)
    if r["daily_stamp"] == "end":
        return moment(t).astimezone(timezone.utc).date().isoformat()
    return None


def completed(bar, secs, r, now):
    """(key, done) of one bar: its kept time, and whether it has closed."""
    t = bar.get("time")
    if not t:
        return None, False
    if secs:
        start = moment(t)
        return stamp(start), start + timedelta(seconds=secs) <= now
    day = session_date(bar, r)
    if day is None:
        return None, False
    if is_date(t):
        return day, date.fromisoformat(day) < now.astimezone(timezone.utc).date()
    return day, moment(t) <= now


# ── keeping ──────────────────────────────────────────────────────────

def keep(conn, args, result, now, source):
    """Keep a bars answer's completed bars and the span it answered. How many
    bars it kept."""
    if not isinstance(result, dict) or not result.get("bars"):
        return 0
    (size, what, rth), r = kind(args, source)
    secs = bar_seconds(size)
    if not secs and (size != DAILY or not r["daily_stamp"]):
        return 0
    if result.get("what_to_show"):
        what = str(result["what_to_show"]).upper()
    market = market_of(result.get("contract"))
    if market is None:
        return 0
    done, torn = [], 0
    for b in result["bars"]:
        key, closed = completed(b, secs, r, now)
        # Only a whole bar is kept: kept, it is served for that time from then
        # on. Ironbeam's v3 bars arrived without high or close until 2.27.2,
        # and whole reads were stored that way.
        if key and closed:
            if all(b.get(k) is not None for k in WHOLE):
                done.append((key, b))
            else:
                torn += 1
    if not done:
        return 0
    done.sort(key=lambda kb: kb[0])
    whole = 0
    if secs:
        start, end = done[0][0], stamp(moment(done[-1][0]) + timedelta(seconds=secs))
    else:
        start, end = done[0][0], (date.fromisoformat(done[-1][0]) + timedelta(days=1)).isoformat()
        dur = duration_of(args.get("duration"))
        # Fewer sessions than asked: the broker had none older, so the run
        # starts at the contract's first bar (ZF March 2027 had 181 on
        # 2026-12-17), and a longer window is complete with what is kept.
        whole = int(bool(dur and dur[1] == "D" and len(result["bars"]) < dur[0]))
    kept_at = stamp(now)
    # One transaction: a fill must not wait behind 500 single inserts.
    conn.execute("BEGIN")
    try:
        conn.executemany("INSERT OR REPLACE INTO bars (market, bar_size, what, rth, time, bar, source, kept_at) "
                         "VALUES (?,?,?,?,?,?,?,?)",
                         [(market, size, what, rth, key, json.dumps(b), source, kept_at) for key, b in done])
        # A read with a bar left out covers no span: served from here, the
        # window would come back without that bar. Its whole bars are kept,
        # and the next read of the window goes to the broker.
        if not torn:
            conn.execute("INSERT INTO spans (market, bar_size, what, rth, start, end, contract, source, kept_at, whole) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (market, size, what, rth, start, end, json.dumps(result.get("contract") or {}), source,
                          kept_at, whole))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return len(done)


# ── reading ──────────────────────────────────────────────────────────

def covered_from(conn, key, start):
    """How far kept spans run, unbroken, from `start`: the end of the last
    one in the chain, or None when no span holds `start`."""
    reach = None
    point = start
    for _ in range(MAX_SPANS):
        row = conn.execute("SELECT max(end) FROM spans WHERE market=? AND bar_size=? AND what=? AND rth=? "
                           "AND start <= ? AND end > ?", (*key, point, point)).fetchone()
        if not row or row[0] is None or (reach is not None and row[0] <= reach):
            break
        reach = point = row[0]
    return reach


def covered_back(conn, key):
    """(start, end) of the unbroken run of kept spans that ends at the newest
    one; None when nothing is kept."""
    row = conn.execute("SELECT start, end FROM spans WHERE market=? AND bar_size=? AND what=? AND rth=? "
                       "ORDER BY end DESC, start ASC LIMIT 1", key).fetchone()
    if not row:
        return None
    start, end = row
    for _ in range(MAX_SPANS):
        prev = conn.execute("SELECT min(start) FROM spans WHERE market=? AND bar_size=? AND what=? AND rth=? "
                            "AND start < ? AND end >= ?", (*key, start, start)).fetchone()
        if not prev or prev[0] is None or prev[0] >= start:
            break
        start = prev[0]
    return start, end


def from_first(conn, key, start):
    """Whether a kept run starting at `start` begins at the contract's first bar."""
    return conn.execute("SELECT 1 FROM spans WHERE market=? AND bar_size=? AND what=? AND rth=? AND start <= ? "
                        "AND whole = 1 LIMIT 1", (*key, start)).fetchone() is not None


def rows(conn, key, start, end):
    """The kept bars with start <= time < end, oldest first, as the broker gave them."""
    return [json.loads(r[0]) for r in conn.execute(
        "SELECT bar FROM bars WHERE market=? AND bar_size=? AND what=? AND rth=? AND time >= ? AND time < ? "
        "ORDER BY time", (*key, start, end)).fetchall()]


def contract_kept(conn, key):
    row = conn.execute("SELECT contract FROM spans WHERE market=? AND bar_size=? AND what=? AND rth=? "
                       "ORDER BY id DESC LIMIT 1", key).fetchone()
    return json.loads(row[0]) if row else {}


def weekend(start, end):
    """Whether every date in [start, end) is a Saturday or Sunday: days that
    hold no session's date, so a daily run kept to `start` is complete to
    `end` (on a Monday, a window ending Sunday is the run kept to Friday)."""
    d, last = date.fromisoformat(start), date.fromisoformat(end)
    while d < last:
        if d.weekday() < 5:
            return False
        d += timedelta(days=1)
    return True


def window(args, now, r):
    """(start, end, sessions) a request asks for: start and end as kept keys
    (UTC ISO for intraday, dates for daily; end exclusive), or sessions, the
    number of daily bars asked; None when this cannot say."""
    size = size_of(args.get("bar_size", "5 mins"))
    secs = bar_seconds(size)
    dur = duration_of(args.get("duration", "1 D"))
    if dur is None:
        return None
    n, unit = dur
    end = end_of(args.get("end", "")) if args.get("end") else now
    if end is None:
        return None
    if secs:
        if unit == "S":
            span = timedelta(seconds=n)
        elif unit == "D" and r["day_hours"]:
            span = timedelta(days=n)
        else:
            return None
        return stamp(end - span), stamp(end), None
    if size == DAILY and unit == "D":
        last = end.astimezone(timezone.utc).date()
        return None, (last + timedelta(days=1)).isoformat(), n
    return None


def answer(conn, args, now, source):
    """The answer to a past window from the kept bars, or None when it must
    go to the broker (a live read, or a window not kept)."""
    if not args.get("end"):
        return None
    (size, what, rth), r = kind(args, source)
    secs = bar_seconds(size)
    if not secs and not (size == DAILY and r["serve_daily"]):
        return None
    w = window(args, now, r)
    if w is None:
        return None
    market = market_for(conn, args.get("contract"))
    if market is None:
        return None
    key = (market, size, what, rth)
    start, end, sessions = w
    if secs:
        if moment(end) > now:
            return None
        reach = covered_from(conn, key, start)
        if reach is None or reach < end:
            return None
        bars = rows(conn, key, start, end)
    else:
        run = covered_back(conn, key)
        if run is None or not (run[0] < end and (end <= run[1] or weekend(run[1], end))):
            return None
        bars = rows(conn, key, run[0], min(end, run[1]))
        if len(bars) < sessions and not from_first(conn, key, run[0]):
            return None
        bars = bars[-sessions:]
    bars = bars[-max(1, int(args.get("max_bars", 500))):]
    return {"contract": contract_kept(conn, key), "what_to_show": what, "count": len(bars), "bars": bars,
            "kept": len(bars)}


def plan(conn, args, now, source):
    """How the daemon reads a bars request:
      {"answer": result}                  every bar kept: no broker call
      {"ask": args, "merge": state}       a live read: the broker asked only
                                          for the bars since those kept
      {"ask": args, "refill": True}       a past window on a backend that takes
                                          no end: read up to now, then answered
      {"ask": args}                       the broker, as asked."""
    note_asked(conn, args, now, source)
    kept = answer(conn, args, now, source)
    if kept is not None:
        return {"answer": kept}
    (size, what, rth), r = kind(args, source)
    secs = bar_seconds(size)
    if args.get("end"):
        if r["takes_end"]:
            return {"ask": args}
        w = window(args, now, r)
        if w is None:
            return {"ask": args}
        start, end, sessions = w
        live = {k: v for k, v in args.items() if k != "end"}
        if secs:
            span = int((now - moment(start)).total_seconds()) + secs
            live["duration"] = f"{span} S"
            # As many bars as reach back to the window, not the caller's cap:
            # a 1-minute window two weeks back is ~23,000 bars from now, and
            # with 500 the read stopped days short and the window came back
            # empty (memory's hindsight, 2026-12-17). Ironbeam sent 24,000
            # one-minute MGC bars in under 20 s.
            live["max_bars"] = min(REFILL_MOST, max(int(args.get("max_bars", 500)), span // secs + OVERLAP_BARS))
        else:
            after = max(0, (now.astimezone(timezone.utc).date() - date.fromisoformat(end)).days + 1)
            live["duration"] = f"{sessions + after + OVERLAP_BARS} D"
            live["max_bars"] = min(REFILL_MOST, max(int(args.get("max_bars", 500)), sessions + after + OVERLAP_BARS))
        return {"ask": live, "refill": True}
    if not secs and not (size == DAILY and r["serve_daily"]):
        return {"ask": args}
    w = window(args, now, r)
    market = market_for(conn, args.get("contract"))
    if w is None or market is None:
        return {"ask": args}
    key = (market, size, what, rth)
    start, end, sessions = w
    if secs:
        reach = covered_from(conn, key, start)
        if reach is None:
            return {"ask": args}
        since = moment(reach) - timedelta(seconds=OVERLAP_BARS * secs)
        if since <= moment(start):
            return {"ask": args}
        fresh = {**args, "duration": f"{int((now - since).total_seconds()) + secs} S"}
        return {"ask": fresh, "merge": {"key": key, "start": start, "since": stamp(since), "sessions": None}}
    run = covered_back(conn, key)
    if run is None:
        return {"ask": args}
    last = date.fromisoformat(run[1]) - timedelta(days=1)
    held = rows(conn, key, run[0], run[1])
    days = (now.astimezone(timezone.utc).date() - last).days + OVERLAP_BARS
    if days >= sessions or (len(held) + days < sessions and not from_first(conn, key, run[0])):
        return {"ask": args}
    fresh = {**args, "duration": f"{days} D"}
    return {"ask": fresh, "merge": {"key": key, "start": run[0], "since": None, "sessions": sessions,
                                     "last": last.isoformat()}}


def merge(conn, args, state, result, now, source):
    """A live read's answer: the kept bars before those the broker just sent,
    then the broker's. Its last bar is always the broker's."""
    if not isinstance(result, dict) or not result.get("bars"):
        return result
    key = tuple(state["key"])
    r = rules(source)
    secs = bar_seconds(key[1])
    fresh = []
    for b in result["bars"]:
        k, _ = completed(b, secs, r, now)
        if k:
            fresh.append((k, b))
    if not fresh:
        return result
    older = rows(conn, key, state["start"], min(k for k, _ in fresh))
    bars = older + [b for _, b in sorted(fresh, key=lambda kb: kb[0])]
    if state.get("sessions"):
        bars = bars[-state["sessions"]:]
    bars = bars[-max(1, int(args.get("max_bars", 500))):]
    return {**result, "count": len(bars), "bars": bars, "kept": len(older)}


def trim(result, args, now, source):
    """A live answer cut to the past window a request asked for, when the
    window could not be answered from the kept bars (its last bar had not
    closed when it was read)."""
    if not isinstance(result, dict) or not result.get("bars"):
        return result
    r = rules(source)
    w = window(args, now, r)
    if w is None:
        return result
    start, end, sessions = w
    secs = bar_seconds(size_of(args.get("bar_size", "5 mins")))
    picked = []
    for b in result["bars"]:
        k, _ = completed(b, secs, r, now)
        if k and k < end and (start is None or k >= start):
            picked.append(b)
    if sessions:
        picked = picked[-sessions:]
    picked = picked[-max(1, int(args.get("max_bars", 500))):]
    return {**result, "count": len(picked), "bars": picked}


# ── kept current ─────────────────────────────────────────────────────

#: A market's daily bars are kept current while someone has asked for them
#: within this long.
ASKED_DAYS = 7


def note_asked(conn, args, now, source):
    """Mark the request's market and kind of bar as asked for now."""
    market = market_for(conn, args.get("contract"))
    if market is None:
        return
    (size, what, rth), _ = kind(args, source)
    conn.execute("INSERT OR REPLACE INTO asked (market, bar_size, what, rth, at) VALUES (?,?,?,?,?)",
                 (market, size, what, rth, stamp(now)))


def last_weekday(today):
    """The weekday before `today`: the newest session that has surely closed."""
    d = today - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def stale_daily(conn, now, source):
    """[(market, contract)] whose daily bars someone asked for within
    ASKED_DAYS and whose newest kept session is older than the last closed
    weekday: what the daemon reads ahead of anyone (fresh()), so the first
    read after a session's close is answered from here. Only for a backend
    whose daily windows are served from here."""
    r = rules(source)
    if not r["serve_daily"]:
        return []
    target = last_weekday(now.astimezone(timezone.utc).date()).isoformat()
    since = stamp(now - timedelta(days=ASKED_DAYS))
    out = []
    for market, what, rth in conn.execute("SELECT market, what, rth FROM asked WHERE bar_size = ? AND at >= ? "
                                          "ORDER BY at DESC", (DAILY, since)).fetchall():
        key = (market, DAILY, what, rth)
        run = covered_back(conn, key)
        if run is None or run[1] > target:
            continue
        out.append((market, contract_kept(conn, key)))
    return out


def fresh_args(contract):
    """A live daily read of the last few sessions for a kept contract."""
    c = contract or {}
    spec = {"exch_sym": c["exch_sym"]} if c.get("exch_sym") else \
        {k: c[k] for k in ("symbol", "sec_type", "exchange", "expiry") if c.get(k)}
    return {"contract": spec, "bar_size": DAILY, "duration": "5 D", "max_bars": 10}
