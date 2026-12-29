"""The trader's record by situation: learning from its own closed trades.

What a situation is belongs to the app, not here: what was true when one of
its traders entered a trade is trading knowledge, and differs by market. The
app names a module in broker.toml (`[memory] situations =
"aitrader_smallcaps.situations"`) and this runs it (docs/memory.md,
"Situations"). The module provides:

    trips(fills)                         closed round trips from the trader's fills
    trader_at(datetime)                  who made the decisions at that moment
    entry_features(trip, tasks, bars)    {feature: value} known at the trip's entry
    features_now(tool, rows, datetime)   {symbol: {feature: value}} from a read's answer
    records(trips)                       {(trader, feature, value): record}
    key(trader, feature, value)          the aimemory key of one record
    line(trader, feature, value, rec)    the record as a line the trader reads
    all_line(trader, rec)                the trader's record over every trade

Every record is kept in aimemory as a keyed fact (kind "fact", attribution
"observed"): code counts it from the broker's fills, nothing generated. Its
`observed_at` is the close of the newest trade it counts, so a stale or late
recompute can never replace a newer one. Before an entry the trader reads the
stock (a quote, bars): what the read tells of the stock's situation is kept
(observe), and the records of that situation are shown when its enter call
is held at the gate (lines).

Each trip's features are computed once (bars for its entry are asked of the
broker daemon as the dashboard, never as the trader) and kept in the
service's state. The login's ~60 historical requests per 10 minutes are the
trader's too, so the bars are paced under a budget of their own, smaller in
the regular session; a trip whose bars are not yet asked for, or failed, is
counted without those features and asked again on a later pass, at most
GIVE_UP times. A first count of a long history is spread over the hours
the budget allows.
"""

import importlib
import json
import logging
import os
import threading
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aitrader.broker import client
from aitrader.memory.fills import trader_fills
from aitrader.memory.writer import readonly

log = logging.getLogger("aitrader.memory")

#: A quote's situation stands for this long for the stock's later reads.
QUOTE_FRESH = timedelta(minutes=15)
#: Historical requests this may make per 10 minutes: in the regular session
#: (09:30-16:00 ET, weekdays), when the trader reads most, and outside it.
BARS_BUDGET_RTH = 6
BARS_BUDGET = 30
#: A trip whose bars failed this many times is kept without them.
GIVE_UP = 3
#: Trips before count_from given bars in one pass: they are only recalled, and
#: a pass that read them all would keep the counted ones from the gate.
OLDER_PER_PASS = 2
#: Hindsight reads the bars from this long before a trip's entry to this long
#: after its exit, once the time after the exit has passed.
AROUND = timedelta(minutes=30)
#: Bar sizes for a hindsight window, finest first, and the most bars one
#: request should hold: a futures trip held 45 h is about 2,700 one-minute
#: bars, past the daemon's 500.
BAR_SIZES = ((1, "1 min"), (5, "5 mins"), (15, "15 mins"), (30, "30 mins"), (60, "1 hour"))
MOST_BARS = 480
#: The bars that split the entry's and the exit's own bars at the fills.
FINE, FINE_NAME = timedelta(seconds=5), "5 secs"
#: How hindsight is measured. When it changes, every trip's is measured again:
#: it is kept once got. 2: only what traded between the fills is "while held".
HINDSIGHT_VERSION = 2


def bar_size_for(start, end):
    minutes = (end - start).total_seconds() / 60
    for size, name in BAR_SIZES:
        if minutes / size <= MOST_BARS:
            return size, name
    return BAR_SIZES[-1]


def bar_start(at, size):
    """When the `size`-minute bar that holds a moment starts."""
    seconds = size * 60
    return datetime.fromtimestamp(at.timestamp() // seconds * seconds, timezone.utc)


def edge_windows(opened, closed, size):
    """The windows to read in FINE bars: the `size`-minute bars that hold the
    entry and the exit, in one request where it can hold both. None of them
    where one such bar is more than a request holds."""
    step = timedelta(minutes=size)
    first, last = bar_start(opened, size), bar_start(closed, size)
    if step / FINE > MOST_BARS:
        return []
    if (last + step - first) / FINE <= MOST_BARS:
        return [(first, last + step)]
    return [(first, first + step), (last, last + step)]


def hindsight(trip, bars, size, moment, fine=()):
    """What the price did around a closed trip, from the broker's bars
    (each with time, high, low; a bar's time is its start): the best and worst
    price while it was held, for its side; the high and low in the AROUND
    after its exit; and, from 1-minute bars only, the widest bar range in the
    AROUND before its entry, as a percentage of that bar's low. None when the
    bars do not cover the trip.

    `fine`: FINE bars, which replace the bars the entry and the exit fall in.
    A bar a fill falls in holds prices from both sides of it, which cannot be
    told apart: it counts neither as held nor as after, and "mixed_seconds"
    is how long the longest such bar is. The entry and exit prices always
    count as held."""
    opened, closed = moment(trip["opened"]), moment(trip["closed"])

    def spans(given, step):
        return [(moment(b["time"]), moment(b["time"]) + step, float(b["high"]), float(b["low"])) for b in given
                if b.get("time") and b.get("high") is not None and b.get("low") is not None]

    coarse = spans(bars, timedelta(minutes=size))
    if not any(r[0] <= closed and r[1] > opened for r in coarse):
        return None
    edges = {bar_start(opened, size), bar_start(closed, size)}
    finer = [r for r in spans(fine, FINE) if bar_start(r[0], size) in edges]
    split = {bar_start(r[0], size) for r in finer}
    rows = [r for r in coarse if bar_start(r[0], size) not in split] + finer
    # Strictly after the fill: a broker that gives its time to the second
    # leaves the rest of that second unknown.
    held = [r for r in rows if r[0] > opened and r[1] <= closed]
    highs = max([trip["entry"], trip["exit"]] + [r[2] for r in held])
    lows = min([trip["entry"], trip["exit"]] + [r[3] for r in held])
    mixed = [r[1] - r[0] for r in rows if r[0] <= opened < r[1] or r[0] <= closed < r[1]]
    long = trip["side"] == "long"
    out = {"best": highs if long else lows, "worst": lows if long else highs, "bar_minutes": size,
           "mixed_seconds": int(max(mixed, default=timedelta()).total_seconds())}
    after = [r for r in rows if closed < r[0] <= closed + AROUND]
    if after:
        out.update(after_high=max(r[2] for r in after), after_low=min(r[3] for r in after),
                   after_minutes=int(AROUND.total_seconds() // 60))
    if size == 1:
        minute = opened.replace(second=0, microsecond=0)
        before = [r for r in coarse if minute - AROUND <= r[0] < minute and r[3] > 0]
        if before:
            out["swing_pct"] = round(max((h - lo) / lo * 100 for _, _, h, lo in before), 2)
    return out
ET = ZoneInfo("America/New_York")


def dicts_of(value, wanted, found):
    """Every dict in a tool's answer that `wanted` accepts, from whatever shape
    Claude Code hands the hook (JSON text in content blocks)."""
    if isinstance(value, dict):
        if wanted(value):
            found.append(value)
        for v in value.values():
            dicts_of(v, wanted, found)
    elif isinstance(value, list):
        for v in value:
            dicts_of(v, wanted, found)
    elif isinstance(value, str) and value[:1] in "[{":
        try:
            dicts_of(json.loads(value), wanted, found)
        except ValueError:
            pass
    return found


def rows_of(value, found):
    """Every dict in a tool's answer that describes one contract's quote."""
    return dicts_of(value, lambda d: isinstance(d.get("contract"), dict) and ("last" in d or "prior_close" in d),
                    found)


def bars_answers(value):
    """Every bars answer in a tool's answer: {"contract": {...}, "bars": [...]}."""
    return dicts_of(value, lambda d: isinstance(d.get("contract"), dict) and isinstance(d.get("bars"), list)
                    and bool(d["bars"]), [])


def is_date(text):
    """A daily bar's time is its date alone ("2026-12-16")."""
    return len(str(text)) == 10


class Situations:
    def __init__(self, module, broker_db, control_db, trader_client_id, broker_url, state_path, store_path,
                 count_from=None):
        self.app = importlib.import_module(module)
        # [memory] count_from: trades opened before it are not counted.
        self.count_from = count_from
        self.broker_db = broker_db
        self.control_db = control_db
        self.trader_client_id = trader_client_id
        self.broker_url = broker_url
        self.state_path = state_path
        self.state = {"fills_seq": -1, "features": {}, "tries": {}, "written": {}, "store": None,
                      "hindsight": {}, "hindsight_tries": {}}
        if os.path.exists(state_path):
            with open(state_path, encoding="utf-8") as fh:
                self.state.update(json.load(fh))
        # What was written lives in the store: a store replaced (or new) since
        # holds none of it, so everything is written again.
        store = self.store_mark(store_path)
        if store != self.state["store"]:
            self.state.update(written={}, store=store)
        # A trip's features are computed once and kept. When the app changes
        # how one is computed (its FEATURES_VERSION), every trip's are computed
        # again: kept, a wrong value would stay in every record for good (the
        # small-cap trader's gap read the entry day's own daily bar as the
        # prior close, and filed WOLF at +28.8% as "under 10%").
        version = getattr(self.app, "FEATURES_VERSION", None)
        if version != self.state.get("features_version"):
            self.state.update(features={}, tries={}, features_version=version)
        if self.state.get("hindsight_version") != HINDSIGHT_VERSION:
            self.state.update(hindsight={}, hindsight_tries={}, hindsight_version=HINDSIGHT_VERSION)
        self.asked = []          # times of the historical requests made
        # The situations thread and a hold both count, one at a time: neither
        # may put an older count over a newer one.
        self.counting = threading.Lock()
        self.records = {}
        self.trips = []          # the closed trips last counted, each with its features and trader
        self.all_trips = []      # those and the ones before count_from: recalled, never counted
        self.quotes = {}         # symbol -> (its last quote read, when, the instrument id quoted)
        self.trip_tasks = {}     # their control-plane tasks, by id
        self.now = {}            # symbol -> (features, when)
        self.prior = {}          # symbol -> (ET date, its prior close), from the day's quotes and daily bars
        self.read_features = set()  # every feature a read's answer has told of a stock

    @staticmethod
    def store_mark(path):
        try:
            st = os.stat(path)
        except OSError:
            return None
        return str(st.st_ino)

    def budget_left(self, now=None):
        now = now or datetime.now(timezone.utc)
        self.asked = [t for t in self.asked if now - t < timedelta(minutes=10)]
        et = now.astimezone(ET)
        rth = et.weekday() < 5 and (9, 30) <= (et.hour, et.minute) < (16, 0)
        return (BARS_BUDGET_RTH if rth else BARS_BUDGET) - len(self.asked)

    def save(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.state, fh)
        os.replace(tmp, self.state_path)

    def bars(self, symbol, start, end, bar_size):
        """The broker's bars for an instrument in [start, end], asked as the
        dashboard. `symbol` is a symbol, or a contract spec the app gives
        (bars_contract)."""
        contract = dict(symbol) if isinstance(symbol, dict) else {"symbol": symbol}
        if bar_size == "1 day":
            duration = f"{max(2, (end - start).days + 1)} D"
        else:
            duration = f"{int((end - start).total_seconds()) + 60} S"
        # Counted before it is asked: IBKR counts a request that fails, a
        # pacing refusal included.
        self.asked.append(datetime.now(timezone.utc))
        rows = client.call("bars", {"contract": contract, "duration": duration, "bar_size": bar_size,
                                    # A daily bar's close is the regular session's, as a
                                    # quote's prior close is.
                                    "what_to_show": "", "use_rth": bar_size == "1 day",
                                    "end": end.astimezone(ET).strftime("%Y%m%d %H:%M:%S US/Eastern"),
                                    "max_bars": 500}, role="dashboard", url=self.broker_url, timeout=60)
        rows = rows if isinstance(rows, list) else (rows or {}).get("bars") or []
        return [b for b in rows if start <= self.app.moment(b["time"]) <= end]

    # -- the records ---------------------------------------------------------

    def refresh(self, memory):
        """Recount every record when the trader's fills have changed; write the
        records that changed into aimemory. How many it wrote."""
        with readonly(self.broker_db) as db:
            # A new fill, or a fill's P&L arriving: IBKR's comes after the fill,
            # into the row already there (with its commission report, or up to
            # five minutes later with the recorder's sync where that report was
            # missed), so the last rowid alone missed it, and TRUG's -$409.29
            # (2026-12-15 14:35 EST) stayed a $0 non-win in every record it
            # touched.
            seq = "%d:%d" % tuple(db.execute("SELECT coalesce(max(rowid), 0), coalesce(sum(realized_pnl IS NULL), 0) "
                                            "FROM account_fills").fetchone())
            if seq == self.state["fills_seq"] and self.records and not self.waiting():
                return 0
            fills = trader_fills(db, self.trader_client_id)
        trips, every, tasks = self.kept_trips(self.app.trips(fills))
        counted = {t["id"] for t in trips}
        asked_older = 0
        for t in every:
            have = self.state["features"].get(t["id"])
            tries = self.state["tries"].get(t["id"], 0)
            if (have is None or not self.complete(have)) and tries < GIVE_UP \
                    and self.budget_left() >= self.app.BARS_PER_TRIP \
                    and (t["id"] in counted or asked_older < OLDER_PER_PASS):
                asked_older += t["id"] not in counted
                # Merged over what an earlier try found: a retry whose request
                # fails must not take a feature away, or a record would lose a
                # trip and its stored fact go back in time.
                have = {**(have or {}), **self.app.entry_features(t, tasks, self.bars)}
                self.state["features"][t["id"]] = have
                self.state["tries"][t["id"]] = 0 if self.complete(have) else tries + 1
            if have is None:
                # Not asked yet (the budget): counted with what needs no bars.
                have = self.app.entry_features(t, tasks, self.no_bars)
                self.state["features"][t["id"]] = have
                self.state["tries"].setdefault(t["id"], 0)
        # After the entry features: they define the records, hindsight only
        # describes a trade, so the budget goes to them first.
        for t in every:
            if t["id"] in counted or asked_older < OLDER_PER_PASS:
                left = self.budget_left()
                self.look_back(t)
                asked_older += t["id"] not in counted and self.budget_left() < left
        # The bars can take a minute, and a hold may have counted since.
        self.recount()
        written = 0
        for (trader, feature, value), rec in self.records.items():
            key = self.app.key(trader, feature, value)
            text = (self.app.all_line(trader, rec) if feature == "all"
                    else self.app.line(trader, feature, value, rec))
            if self.state["written"].get(key) == text:
                continue
            memory.remember(text, kind="fact", key=key, attribution="observed", source="situations",
                            observed_at=self.app.moment(rec["last"]).timestamp())
            self.state["written"][key] = text
            written += 1
        self.state["fills_seq"] = seq
        self.save()
        return written

    def kept_trips(self, closed):
        """Of the closed trips: (those the record counts, those and the current
        trader's others, their control-plane tasks). Every trip of the current
        trader keeps its features and hindsight: its experience is recalled
        whether or not it is counted. Counted trips first, then the newest,
        where the bars budget is short."""
        trips = self.counted(closed)
        counted = {t["id"] for t in trips}
        current = self.app.trader_at(datetime.now(timezone.utc))
        older = [t for t in closed if t["id"] not in counted
                 and self.app.trader_at(self.app.moment(t["opened"])) == current]
        every = trips + sorted(older, key=lambda t: t["opened"], reverse=True)
        return trips, every, self.tasks({i for t in every for i in t["tasks"]})

    def recount(self):
        """Count every trade closed by now, asking the broker nothing. A hold
        does this itself: the situations thread comes every 30 s and can be
        waiting for bars. A trade whose bars are not read yet is counted
        without the features that need them. Returns the current trader's
        closed trades that are not counted, a closing fill having no P&L yet."""
        with self.counting:
            with readonly(self.broker_db) as db:
                fills = trader_fills(db, self.trader_client_id)
            closed = self.app.trips(fills)
            trips, every, tasks = self.kept_trips(closed)
            for t in every:
                t["features"] = (self.state["features"].get(t["id"])
                                 or self.app.entry_features(t, tasks, self.no_bars))
                t["trader"] = self.app.trader_at(self.app.moment(t["opened"]))
                t["hindsight"] = self.state["hindsight"].get(t["id"])
            self.records = self.app.records(trips)
            self.trips, self.all_trips, self.trip_tasks = trips, every, tasks
        # trips() leaves such a trade out: it is one of those it gives once
        # every fill has a P&L.
        settled = {t["id"] for t in closed}
        current = self.app.trader_at(datetime.now(timezone.utc))
        every = self.app.trips([dict(f, realized_pnl=0.0) if f["realized_pnl"] is None else f for f in fills])
        return [t for t in self.counted(every) if t["id"] not in settled
                and self.app.trader_at(self.app.moment(t["opened"])) == current]

    def counted(self, trips):
        """The trips the trader's record counts: those opened at or after
        [memory] count_from, every one when it is not set. Everything counted
        from them (the records, the stop-move counts, a stock's trades at the
        gate) starts there."""
        if self.count_from is None:
            return trips
        return [t for t in trips if self.app.moment(t["opened"]) >= self.count_from]

    def bars_contract(self, trip):
        """The contract a trip's bars are asked for: the app's own, where its
        trips name an instrument the broker would resolve to another (a
        future's root names the front month, not the month it traded)."""
        named = getattr(self.app, "bars_contract", None)
        return named(trip) if named is not None else {"symbol": trip["symbol"]}

    def look_back(self, trip, now=None):
        """A closed trip's hindsight, once the time after its exit has passed:
        its bars, and FINE ones where it was entered and exited, up to three
        requests under the budget, kept once got. A failure is tried again on
        a later pass, at most GIVE_UP times; the trip's experience is written
        without it meanwhile. Where the last try gets no FINE bars (Ironbeam,
        TradeStation and Alpaca have none), it is measured without them."""
        now = now or datetime.now(timezone.utc)
        tid = trip["id"]
        if tid in self.state["hindsight"] or self.state["hindsight_tries"].get(tid, 0) >= GIVE_UP:
            return
        opened, closed = self.app.moment(trip["opened"]), self.app.moment(trip["closed"])
        start, end = opened - AROUND, closed + AROUND
        size, name = bar_size_for(start, end)
        windows = edge_windows(opened, closed, size)
        if now < closed + AROUND or self.budget_left(now) < 1 + len(windows):
            return
        try:
            got, fine = self.bars(self.bars_contract(trip), start, end, name), []
            try:
                for first, last in windows if got else ():
                    fine += self.bars(self.bars_contract(trip), first, last, FINE_NAME)
            except Exception as exc:      # noqa: BLE001 -- none at this backend, or a miss: its answer does not say which
                if self.state["hindsight_tries"].get(tid, 0) + 1 < GIVE_UP:
                    raise
                log.info("hindsight for %s: measured without all its %s bars: %s", tid, FINE_NAME, exc)
            seen = hindsight(trip, got, size, self.app.moment, fine)
            if seen is None:
                # Why, or a miss is silent: futures' 15-minute reads came back
                # with high and close null (MCLF27, 148 bars, none usable).
                whole = sum(1 for b in got if b.get("high") is not None and b.get("low") is not None)
                log.info("hindsight for %s: %d %s bars in the window, %d with high and low, none over the trip",
                         tid, len(got), name, whole)
        except Exception as exc:          # noqa: BLE001 -- no bars now: asked again on a later pass
            log.info("hindsight for %s: %s", tid, exc)
            seen = None
        if seen is None:
            self.state["hindsight_tries"][tid] = self.state["hindsight_tries"].get(tid, 0) + 1
        else:
            self.state["hindsight"][tid] = seen

    def complete(self, features):
        return all(k in features for k in self.app.NEEDS_BARS)

    def waiting(self):
        """Trips still owed their bars (entry features or hindsight), within
        their tries."""
        if any(not self.complete(f) and self.state["tries"].get(i, 0) < GIVE_UP
               for i, f in self.state["features"].items()):
            return True
        return any(t["id"] not in self.state["hindsight"] and self.state["hindsight_tries"].get(t["id"], 0) < GIVE_UP
                   for t in self.all_trips)

    @staticmethod
    def no_bars(*args):
        raise LookupError("not asked yet: the historical-request budget")

    def tasks(self, ids):
        """{task id: its body}, each with "fired_quote": the quote the control
        plane reported when the task fired, where it did. How an entry was
        made is told by its order against that quote: a limit resting under
        the ask when its condition fired is a limit, not a break (OCC's 406
        and 408, WOLF's 413 were filed as breaks: their floors were already
        true when written)."""
        if not ids or not self.control_db or not os.path.exists(self.control_db):
            return {}
        ids = sorted(ids)
        marks = ",".join("?" * len(ids))
        with readonly(self.control_db) as db:
            out = {r["id"]: json.loads(r["body"]) for r in db.execute(
                f"SELECT id, body FROM tasks WHERE id IN ({marks})", ids)}
            for r in db.execute(f"SELECT task_id, body FROM reports WHERE kind = 'fired' AND task_id IN ({marks}) "
                                f"ORDER BY id", ids):
                try:
                    quote = (json.loads(r["body"]) or {}).get("quote")
                except ValueError:
                    continue
                if r["task_id"] in out and quote and "fired_quote" not in out[r["task_id"]]:
                    out[r["task_id"]]["fired_quote"] = quote
        return out

    # -- in front of the trader -------------------------------------------------

    def quotes_of_bars(self, tool_input, tool_response, at):
        """A live bars read as the quote it stands for: its last bar's close is
        the last price, and the prior close is the one the day's quotes or
        daily bars gave. A bars read named the stock and told nothing of its
        situation: FRVO read only by bars before its 14:39 ET entry
        (2026-12-16) got none of its price and gap records until a quote 15
        minutes after the fill. A read of a past window (an `end` asked) tells
        nothing of now and is left out. The prior close is the regular
        session's: a daily bar gives it only where the read asked for regular
        hours (its close is the last after-hours price otherwise: CLRB
        2026-12-28, 1.11 against 1.20), and never over the one a quote gave."""
        asked = tool_input if isinstance(tool_input, dict) else {}
        live = not asked.get("end")
        regular = str(asked.get("use_rth")).lower() == "true"     # a call's value can come as text
        today = at.astimezone(ET).date()
        out = []
        for answer in bars_answers(tool_response):
            sym = str(answer["contract"].get("symbol") or "").upper()
            bars = [b for b in answer["bars"] if isinstance(b, dict) and b.get("time") and b.get("close")]
            if not sym or not bars:
                continue
            last = bars[-1]
            if is_date(last["time"]):
                before = [b for b in bars if date.fromisoformat(str(b["time"])) < today]
                if before and regular and self.prior.get(sym, (None,))[0] != today:
                    self.prior[sym] = (today, before[-1]["close"])
                if not live or date.fromisoformat(str(last["time"])) != today:
                    continue
            elif not live:
                continue
            prior = self.prior.get(sym)
            out.append({"contract": answer["contract"], "last": last["close"],
                        "prior_close": prior[1] if prior and prior[0] == today else None})
        return out

    def observe(self, tool_input, tool_response, at=None):
        """What a read's answer tells of each stock's situation now (a quote;
        a live bars read), kept for the gate at the trader's next decision on
        it. Nothing is shown at a read."""
        at = at or datetime.now(timezone.utc)
        today = at.astimezone(ET).date()
        quotes = rows_of(tool_response, [])
        for q in quotes:
            sym = str((q.get("contract") or {}).get("symbol") or "").upper()
            if sym and q.get("prior_close"):
                self.prior[sym] = (today, q["prior_close"])
            if sym:
                self.quotes[sym] = ({k: q.get(k) for k in ("bid", "ask", "last")}, at,
                                    q["contract"].get("instrument_id"))
        quotes += self.quotes_of_bars(tool_input, tool_response, at)
        for sym, feats in self.app.features_now(None, quotes, at).items():
            # A bars read knows no prior close until a quote or a daily bar has
            # told it: what a fresh quote said of the stock stands beside it.
            have, when = self.now.get(sym, ({}, None))
            kept = have if when is not None and at - when <= QUOTE_FRESH else {}
            self.now[sym] = ({**kept, **feats}, at)
            self.read_features.update(feats)

    def lines(self, symbols, at=None):
        """The records of the situation each stock is in now, every line: at
        the decision (the gate on an enter call) the whole record is what the
        trader decides on. Beside them, its records by the features no read
        can tell of a stock (how it enters, where its stop sits, how far the
        stock had run): those are decided by the entry it writes."""
        at = at or datetime.now(timezone.utc)
        trader = self.app.trader_at(at)
        blocks = []
        for sym in dict.fromkeys(s.upper() for s in symbols if s):
            feats, when = self.now.get(sym, ({}, None))
            if when is None or at - when > QUOTE_FRESH:
                feats = {"phase": self.app.phase(at)}
            out = []
            for feature, value in [("all", "")] + sorted(feats.items()):
                rec = self.records.get((trader, feature, value))
                if not rec:
                    continue
                out.append("- " + (self.app.all_line(trader, rec) if feature == "all"
                                   else self.app.line(trader, feature, value, rec)))
            if out:
                blocks.append(f"Your record in the situation {sym} is in now (closed trades, counted from your "
                              f"fills):\n" + "\n".join(out))
        # A record of how the trader enters is in no stock's situation, so it
        # was shown at no read: "entered on a break, by a control task" stood
        # at 10 trades, 2 won, -$1,835.92 when FRVO-20261216165001 was entered
        # that way, and the trader had never seen it. Every value of each such
        # feature is shown, so it can set one way of entering against another.
        # Until a read has told which features a stock has, none is known to
        # be the entry's.
        if symbols and self.read_features:
            out = []
            for (who, feature, value), rec in sorted(self.records.items()):
                if who != trader or feature == "all" or feature in self.read_features:
                    continue
                out.append(f"- {self.app.line(trader, feature, value, rec)}")
            if out:
                blocks.append("Your record by how you entered (closed trades, counted from your fills; the entry "
                              "you write decides which of these a trade joins):\n" + "\n".join(out))
        return "\n\n".join(blocks)
