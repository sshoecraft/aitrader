"""A task: what the trader wrote, checked, and the record of what became of it.

build() turns a tool call's arguments into a task body, or refuses with the
reason. Everything that can be checked without the broker is checked here,
when the task is set: a task that would fail at the moment it fires has
already missed the moment. Nothing is filled in on the trader's behalf: a
field that is needed and missing is a refusal, never a default.

A task's states:

    armed      its conditions are being tested
    firing     its order is on its way to the broker
    working    its entry order is at the broker, not yet filled
    holding    it has a position and holds the exits for it
    closing    its closing order is at the broker
  and, finished:
    done  expired  cancelled  refused  superseded
"""

import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from aitrader.control import ControlError, conditions

ET = ZoneInfo("America/New_York")
REASON_MAX = 30
# Order types whose prices can be checked here; any other is the broker's to judge.
NEEDS = {"LMT": ("limit_price",), "STP": ("stop_price",), "STP LMT": ("stop_price", "limit_price"), "MKT": ()}
# How long the broker has to fill its own resting stop once the market has
# gone through it, before the control plane sends the stop's limit order
# itself or, for a stop it has no order to send for, says so. Longer than a
# working broker stop takes (about 2.4 s measured on IBKR in regular hours),
# so the broker's stop goes first wherever it works at all. A cadence: it
# changes no price and no quantity.
STOP_GRACE_SEC = 5.0


def sendable_stop(x):
    """True for the one stop the control plane can send itself: a stop-limit
    written to work outside regular hours. It names the limit order a
    triggered stop becomes, and says that order may be sent in any session.
    A plain stop becomes a market order, for which there is no price to
    send; a stop without outside_rth was written for regular hours only."""
    return bool(x and x.get("stop_loss") is not None and x.get("stop_limit_price") is not None
                and x.get("outside_rth"))


def parse_time(text, now, what):
    """Epoch seconds for an ISO-8601 time (UTC when it names no offset) or
    "HH:MM ET" / "HH:MM:SS ET" (today in New York)."""
    s = str(text).strip()
    if s.upper().endswith(" ET"):
        clock = s[:-3].strip()
        try:
            parts = [int(p) for p in clock.split(":")]
            if len(parts) not in (2, 3):
                raise ValueError
            today = datetime.fromtimestamp(now, ET)
            when = today.replace(hour=parts[0], minute=parts[1], second=parts[2] if len(parts) == 3 else 0,
                                 microsecond=0)
        except ValueError:
            raise ControlError(f"{what}: cannot read the time {text!r}; write \"HH:MM ET\" or ISO-8601")
        return when.timestamp()
    try:
        when = datetime.fromisoformat(s)
    except ValueError:
        raise ControlError(f"{what}: cannot read the time {text!r}; write \"HH:MM ET\" or ISO-8601")
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.timestamp()


def et(epoch):
    return datetime.fromtimestamp(epoch, ET).strftime("%H:%M:%S ET").replace(":00 ET", " ET") if epoch else None


def number(value, what, positive=True, allow_zero=False):
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ControlError(f"{what} must be a number, got {value!r}")
    if not math.isfinite(v) or (positive and (v < 0 or (v == 0 and not allow_zero))):
        raise ControlError(f"{what} must be {'zero or more' if allow_zero else 'greater than zero'}, got {value!r}")
    return v


def conditions_of(args):
    """The parsed terms and the aliases they use, checked against `others`."""
    terms = conditions.parse_all(args.get("when"))
    others = args.get("others") or {}
    if not isinstance(others, dict) or not all(isinstance(v, dict) for v in others.values()):
        raise ControlError("others maps an alias to a contract spec, e.g. {\"SPY\": {\"symbol\": \"SPY\"}}")
    used = {r.alias for t in terms for r in t.refs() if r.alias}
    missing = sorted(used - set(others))
    if missing:
        raise ControlError(f"the conditions name {missing} but others does not say which contract "
                           f"{'that is' if len(missing) == 1 else 'they are'}: "
                           f"others={{\"{missing[0]}\": {{\"symbol\": \"{missing[0]}\"}}}}")
    return terms, {a: others[a] for a in sorted(used)}


def exits_of(args, now, side, quantity=None, entry_limit=None):
    """The exits a task holds, or None when it names none. `side` is +1 for
    a long position, -1 for a short, None when not known yet (manage reads
    it from the position)."""
    stop = number(args.get("stop_loss"), "stop_loss")
    stop_limit = number(args.get("stop_limit_price"), "stop_limit_price")
    trail = number(args.get("trail"), "trail")
    trail_from = number(args.get("trail_from"), "trail_from")
    protect_from = number(args.get("protect_from"), "protect_from")
    protect_stop = number(args.get("protect_stop"), "protect_stop")
    offset = number(args.get("flatten_offset"), "flatten_offset", allow_zero=True)
    if stop_limit is not None and stop is None:
        raise ControlError("stop_limit_price is the limit of the stop: give stop_loss with it")
    if trail_from is not None and trail is None:
        raise ControlError("trail_from says when trailing starts: give trail with it")
    if (protect_from is None) != (protect_stop is None):
        raise ControlError("protect_from says when the stop moves and protect_stop where to: give both")
    if protect_stop is not None and stop is None:
        raise ControlError("protect_stop is where stop_loss moves to: give stop_loss with it")
    if side and protect_stop is not None:
        if (protect_stop - stop) * side <= 0:
            raise ControlError(f"protect_stop {protect_stop:g} does not improve on stop_loss {stop:g} for a "
                               f"{'long' if side > 0 else 'short'}")
        if (protect_from - protect_stop) * side <= 0:
            raise ControlError(f"protect_from {protect_from:g} must be {'above' if side > 0 else 'below'} protect_stop "
                               f"{protect_stop:g}: moved there with the market at it, the stop would sell at once")
    if side and stop is not None and entry_limit is not None and (stop - entry_limit) * side >= 0:
        raise ControlError(f"stop_loss {stop:g} is on the wrong side of the entry at {entry_limit:g} for a "
                           f"{'long' if side > 0 else 'short'}")
    if side and stop is not None and stop_limit is not None and (stop_limit - stop) * side > 0:
        raise ControlError(f"stop_limit_price {stop_limit:g} is on the wrong side of stop_loss {stop:g}: a "
                           f"{'sell' if side > 0 else 'buy'} stop-limit's limit is at or "
                           f"{'below' if side > 0 else 'above'} its trigger")
    targets = []
    raw = args.get("targets") or []
    if not isinstance(raw, list):
        raise ControlError("targets is a list: [{\"price\": 4.40, \"quantity\": 250}]")
    for n, t in enumerate(raw, 1):
        if not isinstance(t, dict) or set(t) != {"price", "quantity"}:
            raise ControlError(f"target {n}: write {{\"price\": P, \"quantity\": Q}}, got {t!r}")
        targets.append({"price": number(t["price"], f"target {n} price"),
                        "quantity": number(t["quantity"], f"target {n} quantity"), "state": "waiting"})
    if quantity is not None and sum(t["quantity"] for t in targets) > quantity + 1e-9:
        raise ControlError(f"the targets sell {sum(t['quantity'] for t in targets):g}, more than the "
                           f"{quantity:g} the task buys")
    if side and stop is not None:
        for t in targets:
            if (t["price"] - stop) * side <= 0:
                raise ControlError(f"target {t['price']:g} is on the stop's side of stop_loss {stop:g}")
    flatten_at = None
    if args.get("flatten_at"):
        flatten_at = parse_time(args["flatten_at"], now, "flatten_at")
        if flatten_at <= now:
            raise ControlError(f"flatten_at {args['flatten_at']!r} is already past")
    elif offset is not None:
        raise ControlError("flatten_offset prices the close at flatten_at: give flatten_at with it")
    if stop is None and not targets and trail is None and flatten_at is None:
        return None
    return {"stop_loss": stop, "stop_limit_price": stop_limit, "exit_tif": str(args.get("exit_tif") or "DAY"),
            "outside_rth": bool(args.get("outside_rth")), "targets": targets, "trail": trail,
            "trail_from": trail_from, "protect_from": protect_from, "protect_stop": protect_stop, "flatten_at": flatten_at, "flatten_offset": offset}


def build(kind, args, now):
    """A task body from a tool's bound arguments, or ControlError. The
    contract is not resolved here (that asks the broker)."""
    if not isinstance(args.get("contract"), dict) or not args["contract"]:
        raise ControlError("contract is a contract spec or {\"instrument_id\": N}")
    body = {"kind": kind, "state": "armed", "reason": str(args.get("reason") or "").strip()[:REASON_MAX],
            "contract": args["contract"], "instrument_id": None, "when": [], "others": {}, "aliases": {},
            "not_before": None, "expires": None, "order": None, "exits": None, "close": None,
            "orders": {}, "position": 0.0, "fills": [], "high_water": None, "stop": None, "waiting": None,
            "through": None}
    if kind != "manage":
        terms, others = conditions_of(args)
        body["when"] = [t.text for t in terms]
        body["others"] = others
    if kind == "flatten" and not body["when"]:
        body["expires"] = None
    else:
        if not args.get("expires"):
            raise ControlError("expires is required: say when this task dies if it has not acted")
        body["expires"] = parse_time(args["expires"], now, "expires")
        if body["expires"] <= now:
            raise ControlError(f"expires {args['expires']!r} is already past")

    if kind == "watch":
        if not body["when"]:
            raise ControlError("when is empty: a watch needs at least one condition")
    elif kind == "enter":
        action = str(args.get("action") or "").upper()
        if action not in ("BUY", "SELL"):
            raise ControlError(f"action must be BUY or SELL, got {args.get('action')!r}")
        side = 1 if action == "BUY" else -1
        quantity = number(args.get("quantity"), "quantity")
        if quantity is None:
            raise ControlError("quantity is required")
        order_type = str(args.get("order_type") or "").upper().strip()
        limit, trigger = number(args.get("limit_price"), "limit_price"), number(args.get("stop_price"), "stop_price")
        for field in NEEDS.get(order_type, ()):
            if args.get(field) is None:
                raise ControlError(f"a {order_type} order needs {field}")
        if not order_type:
            raise ControlError("order_type is required")
        if args.get("not_before"):
            body["not_before"] = parse_time(args["not_before"], now, "not_before")
            if body["not_before"] >= body["expires"]:
                raise ControlError("not_before is at or after expires: the task could never fire")
        body["order"] = {"action": action, "quantity": quantity, "order_type": order_type, "limit_price": limit,
                         "stop_price": trigger, "tif": str(args.get("tif") or "DAY"),
                         "outside_rth": bool(args.get("outside_rth"))}
        body["exits"] = exits_of(args, now, side, quantity, limit if order_type == "LMT" else None)
    elif kind == "manage":
        body["exits"] = exits_of(args, now, None)
        if body["exits"] is None:
            raise ControlError("manage needs an exit to hold: stop_loss, targets, trail or flatten_at")
    elif kind == "flatten":
        body["close"] = {"quantity": number(args.get("quantity"), "quantity"),
                         "limit_offset": number(args.get("limit_offset"), "limit_offset", allow_zero=True),
                         "tif": str(args.get("tif") or "DAY"), "outside_rth": bool(args.get("outside_rth"))}
    else:
        raise ControlError(f"unknown task kind {kind!r}")
    return body


def describe_exits(x):
    if not x:
        return []
    out = []
    if x["stop_loss"] is not None:
        kind = f"STP LMT {x['stop_limit_price']:g}" if x["stop_limit_price"] is not None else "STP"
        after = (f"sent from here as its limit order if the broker has not filled it {STOP_GRACE_SEC:g} s after "
                 f"the market is through it" if sendable_stop(x)
                 else f"reported, not sent, if the broker has not filled it {STOP_GRACE_SEC:g} s after the market "
                      f"is through it")
        out.append(f"stop {x['stop_loss']:g} ({kind}, {x['exit_tif']}"
                   f"{', outside RTH' if x['outside_rth'] else ''}) resting at the broker, {after}")
    for t in x["targets"]:
        out.append(f"{t['quantity']:g} at {t['price']:g}")
    if x.get("protect_from") is not None:       # a task set before 2.33.0 has none
        out.append(f"stop moved to {x['protect_stop']:g} once the quote reaches {x['protect_from']:g}")
    if x["trail"] is not None:
        out.append(f"trail {x['trail']:g}" + (f" once the quote reaches {x['trail_from']:g}"
                                              if x["trail_from"] is not None else " from the fill"))
    if x["flatten_at"] is not None:
        how = "at market" if x["flatten_offset"] is None else f"limit {x['flatten_offset']:g} through the market"
        out.append(f"flatten at {et(x['flatten_at'])} ({how})")
    return out


def describe(body):
    """The task in plain words, as the control plane understood it: what the
    trader checks its own intent against."""
    name = (body.get("contract_shown") or {}).get("local_symbol") or (body.get("contract_shown") or {}).get("symbol") \
        or str(body["contract"])
    when = " and ".join(body["when"]) if body["when"] else None
    window = ""
    if body.get("not_before"):
        window += f" from {et(body['not_before'])}"
    if body.get("expires"):
        window += f" until {et(body['expires'])}"
    if body["kind"] == "watch":
        return f"watch {name}: report when {when}{window}"
    if body["kind"] == "enter":
        o = body["order"]
        prices = " ".join(f"{k} {o[f]:g}" for k, f in (("stop", "stop_price"), ("limit", "limit_price"))
                          if o[f] is not None)
        text = (f"{o['action']} {o['quantity']:g} {name} {o['order_type']} {prices}".strip()
                + f" ({o['tif']}{', outside RTH' if o['outside_rth'] else ''})"
                + (f" when {when}" if when else " at once") + window)
        exits = describe_exits(body["exits"])
        return text + ("; then " + "; ".join(exits) if exits else "; no exits")
    if body["kind"] == "manage":
        return f"manage {name}: " + "; ".join(describe_exits(body["exits"])) + window
    c = body["close"]
    how = f"limit {c['limit_pct']:g}% through the market" if c.get("limit_pct") is not None else \
        "at market" if c["limit_offset"] is None else f"limit {c['limit_offset']:g} through the market"
    amount = "all" if c["quantity"] is None else f"{c['quantity']:g}"
    return f"flatten {amount} of {name} {how}" + (f" when {when}{window}" if when else " now")
