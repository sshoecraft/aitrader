"""Evaluating the agent's own written invalidation, mechanically.

The agent writes the number. This decides nothing about whether the number was
wise, what to trade, or when — it answers one question: has the condition the
agent itself committed to become true? That is the same division as a stop
price, which the agent chooses and the broker then triggers without an opinion.

Shape is borrowed from the `intent` library (`{kind, params}`, six comparison
operators, `all`/`any` composition) so a later move onto that package is a
persistence change rather than a redesign. Three deliberate differences, each
paid for by something that has already gone wrong in this project:

1. **A missing input is `CANNOT_EVALUATE`, never a default.** intent's evaluator
   coerces an absent key to the condition default (0 for a counter), so an
   absent price would satisfy `price <= 47.80` and fabricate an invalidation out
   of a feed outage. Nothing here guesses a price.

2. **Three-valued, not boolean.** `MET` / `UNMET` / `CANNOT_EVALUATE` are
   distinct all the way through composition. "I could not tell" must never
   arrive as "your thesis is fine."

3. **A `line` kind.** A trendline's level moves with time; a wedge cannot be
   expressed as a fixed number. The level is interpolated from two points the
   agent chose and extended forward — arithmetic on its own inputs.

A type mismatch is CANNOT_EVALUATE rather than UNMET, for the same reason as
(1): a quote that arrived as a string is a broken read, not an intact thesis.
"""

import datetime
import json

MET = "met"
UNMET = "unmet"
CANNOT_EVALUATE = "cannot_evaluate"

MISSING = object()

OPERATORS = {
    ">=": lambda a, b: a >= b,
    ">": lambda a, b: a > b,
    "<=": lambda a, b: a <= b,
    "<": lambda a, b: a < b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
}

KINDS = ("counter", "flag", "line", "all", "any", "manual")


class Result:
    """Three-valued outcome plus why, and what it read to get there."""

    def __init__(self, state, detail="", evidence=None):
        self.state = state
        self.detail = detail
        self.evidence = evidence or {}

    @property
    def met(self):
        return self.state == MET

    def to_dict(self):
        return {"state": self.state, "detail": self.detail, "evidence": self.evidence}

    def __repr__(self):
        return f"Result({self.state!r}, {self.detail!r})"


def lookup(world, path):
    """Dotted-path read. Returns MISSING when absent — never a default."""
    if world is None:
        return MISSING
    current = world
    for part in str(path).split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return MISSING
    return MISSING if current is None else current


def epoch(value):
    """ISO-8601 or epoch seconds -> float seconds. Raises on anything else."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("Z", "+00:00")
    dt = datetime.datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.timestamp()


def line_level(start, end, at):
    """The line's price at time `at`, extended past `end`.

    start/end are [time, price] as the agent wrote them. A trendline IS its
    extension — that is the whole point of drawing one — so this extrapolates
    rather than clamping.
    """
    t0, p0 = epoch(start[0]), float(start[1])
    t1, p1 = epoch(end[0]), float(end[1])
    if t1 == t0:
        raise ValueError("line endpoints share a timestamp; slope undefined")
    return p0 + (p1 - p0) * (epoch(at) - t0) / (t1 - t0)


def compare(value, op, target):
    fn = OPERATORS.get(op)
    if fn is None:
        return Result(CANNOT_EVALUATE, f"unknown operator {op!r}")
    try:
        ok = fn(value, target)
    except TypeError as exc:
        return Result(CANNOT_EVALUATE,
                      f"cannot compare {value!r} {op} {target!r}: {exc}")
    return Result(MET if ok else UNMET,
                  f"{value!r} {op} {target!r} is {ok}",
                  {"value": value, "op": op, "target": target})


def evaluate(condition, world):
    """Evaluate one condition dict against a world snapshot."""
    if not isinstance(condition, dict):
        return Result(CANNOT_EVALUATE, f"condition is {type(condition).__name__}, not a dict")

    kind = (condition.get("kind") or "").strip().lower()
    params = condition.get("params") or {}

    if kind == "manual":
        # Never self-satisfies. A thesis the agent must close by hand.
        return Result(UNMET, "manual: requires an explicit close")

    if kind in ("counter", "flag"):
        key = params.get("key")
        if not key:
            return Result(CANNOT_EVALUATE, f"{kind}: no key named")
        value = lookup(world, key)
        if value is MISSING:
            # The load-bearing line in this module.
            return Result(CANNOT_EVALUATE, f"{key!r} not in the world snapshot")
        if kind == "flag":
            expected = params.get("equals", True)
            return compare(value, "==", expected)
        return compare(value, params.get("op", ">="), params.get("target"))

    if kind == "line":
        key = params.get("key")
        at_key = params.get("at_key")
        if not key or not at_key:
            return Result(CANNOT_EVALUATE, "line: needs both key and at_key")
        value = lookup(world, key)
        at = lookup(world, at_key)
        if value is MISSING:
            return Result(CANNOT_EVALUATE, f"{key!r} not in the world snapshot")
        if at is MISSING:
            return Result(CANNOT_EVALUATE, f"{at_key!r} not in the world snapshot")
        try:
            level = line_level(params["from"], params["to"], at)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            return Result(CANNOT_EVALUATE, f"line: {type(exc).__name__}: {exc}")
        out = compare(value, params.get("op", "<="), level)
        out.evidence["line_level"] = level
        out.evidence["at"] = at
        return out

    if kind in ("all", "any"):
        children = params.get("conditions") or []
        if not children:
            return Result(CANNOT_EVALUATE, f"{kind}: no child conditions")
        results = [evaluate(c, world) for c in children]
        states = [r.state for r in results]
        detail = "; ".join(r.detail for r in results)
        evidence = {"children": [r.to_dict() for r in results]}
        # Kleene three-valued logic: an unknown child can only be ignored when
        # the other children already decide the answer.
        if kind == "all":
            if any(s == UNMET for s in states):
                return Result(UNMET, detail, evidence)
            if all(s == MET for s in states):
                return Result(MET, detail, evidence)
            return Result(CANNOT_EVALUATE, detail, evidence)
        if any(s == MET for s in states):
            return Result(MET, detail, evidence)
        if all(s == UNMET for s in states):
            return Result(UNMET, detail, evidence)
        return Result(CANNOT_EVALUATE, detail, evidence)

    return Result(CANNOT_EVALUATE, f"unknown condition kind {kind!r}")


# ── agent-facing sugar ────────────────────────────────────────────────────
#
# A weak model will not reliably hand-write a nested condition dict, and the
# common case is one number. These turn what the agent actually writes into the
# canonical form. The DIRECTION comes from the order's own side — mechanical,
# not a view about the trade.

def bar_key(timeframe, field="close"):
    return f"bar.{timeframe}.{field}"


def normalize(spec, side, timeframe=None, objective=False):
    """Agent input -> a condition dict, or None.

    `spec` may be:
      * a number                    -> price through that level
      * {"level": n, ...}           -> same, with basis/timeframe
      * {"line": {"from": [...], "to": [...]}, ...}
      * a full {"kind": ..., "params": ...}  -> passed through untouched

    `side` is the order side. For a BUY, an invalidation sits below (`<=`) and
    an objective above (`>=`); for a SELL, reversed. That inversion is the only
    thing derived here and it is arithmetic, not judgement.
    """
    if spec is None or spec == "":
        return None
    if isinstance(spec, dict) and "kind" in spec:
        return spec

    long_side = str(side or "buy").strip().lower() == "buy"
    breach_down = long_side if not objective else not long_side
    op = "<=" if breach_down else ">="

    if isinstance(spec, (int, float)):
        spec = {"level": float(spec)}
    if not isinstance(spec, dict):
        return None

    basis = (spec.get("basis") or "tick").strip().lower()
    tf = spec.get("timeframe") or timeframe
    if basis == "close":
        if not tf:
            raise ValueError("basis 'close' needs a timeframe (e.g. '5Min')")
        key, at_key = bar_key(tf), bar_key(tf, "t")
    else:
        key, at_key = "price", "now"

    line = spec.get("line")
    if line:
        return {"kind": "line",
                "params": {"from": line["from"], "to": line["to"],
                           "key": key, "at_key": at_key, "op": op},
                "describe": spec.get("describe", "")}

    if "level" in spec:
        return {"kind": "counter",
                "params": {"key": key, "op": op, "target": float(spec["level"]),
                           "source": "world"},
                "describe": spec.get("describe", "")}
    return None


# ── checking open theses against a live tape ──────────────────────────────
#
# Parameterized by a broker object so the SAME code runs in two places: the
# broker MCP tool the agent calls each cycle, and the dashboard API's own
# always-on connection, which is what records a breach that happened while the
# agent was asleep. A level that broke at 03:14 should be an event waiting for
# it, not a gap.

TIMEFRAME_SECONDS = {"1min": 60, "5min": 300, "15min": 900, "30min": 1800,
                     "1hour": 3600, "4hour": 14400, "1day": 86400}


def timeframe_seconds(tf):
    return TIMEFRAME_SECONDS.get(str(tf or "").strip().lower())


def condition_keys(condition, out=None):
    """Every world key a condition reads, so only what is needed gets pulled."""
    out = out if out is not None else set()
    if not isinstance(condition, dict):
        return out
    params = condition.get("params") or {}
    for field in ("key", "at_key"):
        if params.get(field):
            out.add(params[field])
    for child in (params.get("conditions") or []):
        condition_keys(child, out)
    return out


def last_completed_bar(broker, symbol, timeframe, asset_type, now_epoch):
    """The most recent bar whose period has CLOSED.

    A still-forming bar's close is not a close. Treating it as one is the same
    fabrication as pairing a live trade with a dailyBar that had not rolled,
    which this project shipped once and had to fix.
    """
    from aitrader.asset_types import parse_asset_type

    secs = timeframe_seconds(timeframe)
    if not secs:
        return None
    data = broker.get_bars([symbol], asset_type=parse_asset_type(asset_type),
                           timeframe=timeframe, limit=5) or {}
    for bar in reversed(data.get(symbol) or []):
        try:
            opened = epoch(bar.get("t"))
        except (TypeError, ValueError):
            continue
        if opened + secs <= now_epoch:
            return bar
    return None


def world_for(broker, symbol, asset_type, keys, now):
    """Build the snapshot the agent's own conditions ask for. A value that could
    not be read is ABSENT — never zero, never a stale carry-forward."""
    from aitrader.asset_types import parse_asset_type

    world = {"now": now}
    try:
        now_epoch = epoch(now)
    except ValueError:
        return world

    if "price" in keys:
        snap = broker.get_snapshot(symbol, asset_type=parse_asset_type(asset_type)) or {}
        price = (snap.get("latestTrade") or {}).get("p")
        if price:
            world["price"] = float(price)

    for tf in {k.split(".")[1] for k in keys
               if k.startswith("bar.") and len(k.split(".")) >= 3}:
        bar = last_completed_bar(broker, symbol, tf, asset_type, now_epoch)
        if bar:
            world.setdefault("bar", {})[tf] = {
                "o": bar.get("o"), "h": bar.get("h"), "l": bar.get("l"),
                "c": bar.get("c"), "v": bar.get("v"), "t": bar.get("t"),
                "close": bar.get("c"),
            }
    return world


def check_open(broker, memory_conn, symbol=None, limit=200, now=None):
    """Evaluate every open thesis and record what was seen.

    Reports; never acts. It does not exit a position, place an order, or decide
    whether a fired level should be acted on — what it means is the agent's
    call, exactly as it was when the number was written.

    `now` decides which bars count as CLOSED, so it is a parameter rather than a
    wall-clock read: the same run must be reproducible, and a sweep catching up
    after the machine was off needs to reason about the time it is evaluating,
    not the time it happens to be running.
    """
    import json as jsonlib
    from aitrader import memory_db
    from aitrader.timeutil import utcnow_iso

    now = now or utcnow_iso()
    out = {"checked": 0, "invalidated": [], "objective_met": [], "intact": [],
           "cannot_evaluate": []}
    rows = memory_db.theses_open(memory_conn, symbol=symbol, limit=limit)
    out["checked"] = len(rows)

    for row in rows:
        keys, conds = set(), {}
        for field, name in (("invalidation_json", "invalidation"),
                            ("objective_json", "objective")):
            if row[field]:
                try:
                    conds[name] = jsonlib.loads(row[field])
                    condition_keys(conds[name], keys)
                except ValueError:
                    pass
        if not conds:
            continue

        entry = {"thesis_id": row["thesis_id"], "symbol": row["symbol"],
                 "client_tag": row["client_tag"], "setup": row["setup"]}
        try:
            world = world_for(broker, row["symbol"], row["asset_type"], keys, now)
        except Exception as exc:
            memory_db.thesis_note_eval(memory_conn, now, row["thesis_id"],
                                       CANNOT_EVALUATE, str(exc))
            out["cannot_evaluate"].append(
                {**entry, "why": f"{type(exc).__name__}: {exc}"})
            continue

        entry["price"] = world.get("price")
        bar_t = None
        for tf in (world.get("bar") or {}):
            bar_t = (world["bar"][tf] or {}).get("t")

        # Failure is checked first and decided on its own. An invalidation that
        # could not be read must NEVER come back as "intact" just because the
        # objective happened to be evaluable — an unchecked stop is the whole
        # thing this exists to prevent.
        fail = evaluate(conds["invalidation"], world) if "invalidation" in conds else None
        wrong_if = describe(conds["invalidation"]) if "invalidation" in conds else None

        if fail is not None and fail.state == MET:
            memory_db.thesis_note_eval(memory_conn, now, row["thesis_id"],
                                       fail.state, fail.detail)
            memory_db.thesis_resolve(memory_conn, now, row["thesis_id"], "invalidated",
                                     resolution=fail.detail,
                                     price=world.get("price"), bar_t=bar_t)
            out["invalidated"].append({**entry, "wrong_if": wrong_if,
                                       "detail": fail.detail})
            continue

        if fail is not None and fail.state == CANNOT_EVALUATE:
            memory_db.thesis_note_eval(memory_conn, now, row["thesis_id"],
                                       fail.state, fail.detail)
            out["cannot_evaluate"].append({**entry, "wrong_if": wrong_if,
                                           "why": fail.detail})
            continue

        win = evaluate(conds["objective"], world) if "objective" in conds else None
        if win is not None and win.state == MET:
            memory_db.thesis_note_eval(memory_conn, now, row["thesis_id"],
                                       win.state, win.detail)
            memory_db.thesis_resolve(memory_conn, now, row["thesis_id"], "objective_met",
                                     resolution=win.detail,
                                     price=world.get("price"), bar_t=bar_t)
            out["objective_met"].append({**entry, "worth": describe(conds["objective"]),
                                         "detail": win.detail})
            continue

        settled = fail or win
        memory_db.thesis_note_eval(memory_conn, now, row["thesis_id"],
                                   settled.state, settled.detail)
        if settled.state == CANNOT_EVALUATE:
            out["cannot_evaluate"].append({**entry, "wrong_if": wrong_if,
                                           "why": settled.detail})
        else:
            out["intact"].append({**entry, "wrong_if": wrong_if,
                                  "detail": settled.detail})
    return out


def check_campaigns(memory_conn, now=None):
    """Re-win every open campaign on current numbers, or retire it.

    This is the property that makes a persistent goal safe. What damaged this
    book before was a THEME that persisted and could never be shown wrong — it
    was carried in prose, so nothing ever tested it, and it ran the account into
    one complex for three weeks. A campaign carries a failure condition the
    agent wrote, and code evaluates it every cycle whether or not the agent
    thinks to. Persistent-and-falsifiable is a different object from
    inherited-and-unfalsifiable.

    Campaign conditions read `progress.*` (counters the agent maintains, plus
    ones code folds in from resolved theses) and `now`. No broker needed.
    """
    from aitrader import memory_db
    from aitrader.timeutil import utcnow_iso

    now = now or utcnow_iso()
    out = {"checked": 0, "failed": [], "succeeded": [], "expired": [],
           "open": [], "cannot_evaluate": []}

    for row in memory_db.campaigns_open(memory_conn):
        out["checked"] += 1
        try:
            progress = json.loads(row["progress_json"] or "{}")
        except ValueError:
            progress = {}
        # Counts folded in by code from the theses filed under this campaign, so
        # a condition can be written against what actually happened rather than
        # against a number the agent has to remember to update.
        counts = memory_db.campaign_thesis_counts(memory_conn, row["campaign_id"])
        # Seed EVERY status at zero before overlaying the real counts. A count of
        # things that have not happened is 0, and code knows it — unlike a price
        # that could not be read, which is genuinely unknown. Leaving these
        # absent made "no thesis has been invalidated yet" evaluate as
        # cannot_evaluate, which would strand a campaign as unreadable from the
        # moment it was filed until the first bad outcome arrived.
        for status in memory_db.THESIS_STATUSES:
            progress.setdefault(f"theses_{status}", 0)
        progress.setdefault("theses_total", sum(counts.values()))
        for status, n in counts.items():
            progress[f"theses_{status}"] = n
        world = {"progress": progress, "now": now, **progress}

        entry = {"campaign_id": row["campaign_id"], "title": row["title"],
                 "horizon": row["horizon_utc"]}

        fail = evaluate(json.loads(row["failure_json"]), world) if row["failure_json"] else None
        if fail is not None and fail.state == MET:
            memory_db.campaign_note_eval(memory_conn, now, row["campaign_id"],
                                         fail.state, fail.detail)
            memory_db.campaign_resolve(memory_conn, now, row["campaign_id"], "failed",
                                       resolution=fail.detail)
            out["failed"].append({**entry, "detail": fail.detail})
            continue

        win = evaluate(json.loads(row["success_json"]), world) if row["success_json"] else None
        if win is not None and win.state == MET:
            memory_db.campaign_note_eval(memory_conn, now, row["campaign_id"],
                                         win.state, win.detail)
            memory_db.campaign_resolve(memory_conn, now, row["campaign_id"], "succeeded",
                                       resolution=win.detail)
            out["succeeded"].append({**entry, "detail": win.detail})
            continue

        # The horizon is checked LAST so a campaign that actually succeeded or
        # failed on its own terms is recorded that way, not as merely stale.
        if row["horizon_utc"] and str(row["horizon_utc"]) <= str(now):
            memory_db.campaign_resolve(memory_conn, now, row["campaign_id"], "expired",
                                       resolution=f"past its own horizon {row['horizon_utc']}")
            out["expired"].append({**entry, "detail": "horizon passed"})
            continue

        state = (fail or win)
        if state is not None:
            memory_db.campaign_note_eval(memory_conn, now, row["campaign_id"],
                                         state.state, state.detail)
            if state.state == CANNOT_EVALUATE:
                out["cannot_evaluate"].append({**entry, "why": state.detail})
                continue
        out["open"].append({**entry, "progress": progress,
                            "fails_when": describe(json.loads(row["failure_json"]))
                            if row["failure_json"] else None})
    return out


def capture(result, symbol, side, client_tag=None, invalidation=None,
            objective=None, setup=None, timeframe=None, structure=None,
            horizon_utc=None, asset_type=None):
    """Record the thesis at dispatch and fold it onto the order's result.

    Staged deliberately. Right now this RECORDS what was given and SURFACES what
    was not — it cannot refuse an order. The constitution has asked for a
    pre-registered invalidation in prose for weeks and produced 5 rows against
    ~13,000 fills, so the field moves onto the schema; but a required argument
    has wedged the local model in a reject loop before, so nothing is made
    mandatory until compliance has been measured on both nodes.

    Never raises. This runs after the order is away.
    """
    if not isinstance(result, dict):
        return result
    conn = None
    try:
        from aitrader import memory_db
        from aitrader.timeutil import utcnow_iso

        inval = normalize(invalidation, side, timeframe=timeframe)
        obj = normalize(objective, side, timeframe=timeframe, objective=True)

        if inval is None:
            # One POSITIVE line naming the field, with a bare value — never a
            # "don't do X" example, because a weak model templates off the last
            # example it saw.
            result["thesis"] = {
                "recorded": False,
                "next": ("Pass invalidation with the price your thesis is wrong at, "
                         "e.g. invalidation = 182.10 — it is then checked every "
                         "cycle and while you sleep."),
            }
            return result

        conn = memory_db.get_db()
        now = utcnow_iso()
        row = memory_db.thesis_add(
            conn, now, symbol, client_tag=client_tag, asset_type=asset_type,
            side=side, setup=setup, timeframe=timeframe, structure=structure,
            invalidation=inval, objective=obj, horizon_utc=horizon_utc)

        out = {
            "recorded": True,
            "thesis_id": row["thesis_id"],
            "wrong_if": describe(inval),
            "worth": describe(obj) if obj else None,
            "setup": row["setup"],
        }
        # Naming a setup pays it back with your own record for that name. That
        # is the whole incentive to name one, and it costs no prompt characters.
        if row["setup"]:
            out["setup_record"] = memory_db.setup_stats(conn, row["setup"])
            # ...and with whatever you have already CONCLUDED about it. The
            # counts say how it went; a lesson says what you decided that meant.
            # `lesson_write` already accepts a `setup:<slug>` scope key — this
            # is the read side, which nothing had.
            lessons = memory_db.lessons_for_scope(conn, [f"setup:{row['setup']}"])
            if lessons:
                out["what_you_concluded"] = [
                    {"text": le["text"], "test_kind": le["test_kind"],
                     "supports": le["supports"], "contradicts": le["contradicts"],
                     "status": le["status"]}
                    for le in lessons]
        else:
            out["setup_keys_you_have_used"] = [
                dict(k) for k in memory_db.setup_keys(conn, limit=12)]
        result["thesis"] = out
    except Exception as exc:
        result["thesis"] = {"recorded": False,
                            "unavailable": f"{type(exc).__name__}: {exc}"}
    finally:
        try:
            if conn is not None:
                conn.close()
        except Exception:
            pass
    return result


def describe(condition):
    """One human line, for a tool result or a projection."""
    if not isinstance(condition, dict):
        return str(condition)
    if condition.get("describe"):
        return condition["describe"]
    kind = condition.get("kind")
    p = condition.get("params") or {}
    if kind == "counter":
        return f"{p.get('key')} {p.get('op', '>=')} {p.get('target')}"
    if kind == "flag":
        return f"{p.get('key')} == {p.get('equals', True)}"
    if kind == "line":
        return (f"{p.get('key')} {p.get('op', '<=')} the line "
                f"{list(p.get('from', []))}->{list(p.get('to', []))}")
    if kind in ("all", "any"):
        joiner = " AND " if kind == "all" else " OR "
        return joiner.join(describe(c) for c in (p.get("conditions") or []))
    return str(kind)
