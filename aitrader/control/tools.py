"""The control plane's tool surface: every tool's name, parameters and
description, defined once. control-mcp registers these with the trader's
Claude session and forwards each call to aitrader-control, which binds the
arguments against the same signatures. The bodies are empty on purpose: what
a tool does is plane.py's.

An order's fields carry the broker tools' own names and meanings
(place_order's action, quantity, order_type, limit_price, stop_price, tif,
outside_rth; place_bracket_order's stop_loss and stop_limit_price), and are
passed to the broker as written.
"""

import inspect

COMMON_DOC = """
    contract: a contract spec or {"instrument_id": N}, as the broker tools take.
    when: conditions that must ALL hold, each "<fact> <op> <number>" with
    op one of >= <= > <. Facts: last, bid, ask, spread (ask - bid), volume
    (the session's), volume_<N>s / volume_<N>m (traded in the last N seconds
    / minutes), vwap, high, low, premarket_high, premarket_low. A fact of
    another contract is ALIAS.fact, the alias named in `others`
    (others={"SPY": {"symbol": "SPY"}} then "SPY.last >= 600"). The right
    side may be a fact too ("last > vwap"). A condition that cannot be read
    refuses the task; it is never guessed at.
    A condition whose fact is not known (no quote, halted, delayed data, a
    window with too little history) CANNOT BE EVALUATED: it never counts as
    holding, and it is reported if it lasts.
    Times: ISO-8601 (UTC when no offset is given), or "HH:MM ET" for today
    in New York.
    expires: when the task dies if it has not acted. Required: nothing here
    waits forever.
    reason: why, in at most 30 characters. It goes on the orders the task
    places, and the owner reads it in the ledger."""

EXITS_DOC = """
    Exits (each optional; they are in force from the fill, with no gap):
    stop_loss: a stop order RESTING AT THE BROKER for the whole position,
    placed the moment the entry fills and resized as the position changes;
    it protects the position even if the control plane stops.
    stop_limit_price makes it a STP LMT. exit_tif is its tif.
    Outside 09:30-16:00 ET a stop resting at the broker for a US stock may
    not trigger at all, a stop-limit with outside_rth included. So every
    stop is watched from here as well: once the contract has traded at or
    through it with the quote there too (the bid for a long, the ask for a
    short), the broker has 5 seconds to fill it. After that a stop written
    with BOTH stop_limit_price and outside_rth is sent from here, as the
    limit order it becomes: your limit, the whole position, the resting stop
    cancelled first. A fast drop can leave that limit resting unfilled. Any
    other stop is only reported (stop_unfilled) and the position stays
    open: a plain stop has no price to send, and one without outside_rth
    was written for regular hours.
    targets: [{"price": P, "quantity": Q}, ...]. Where broker.toml [control]
    says targets = "resting" (Ironbeam), each is a limit RESTING AT THE
    BROKER from the fill, beside the stop. One for the whole position is
    linked to the stop there: either filling cancels the other, with the
    control plane up or down. Otherwise the control plane holds them: when
    the market reaches P (the bid for a long, the ask for a short) it sends
    a limit at P for Q, then resizes the stop.
    protect_from, protect_stop: two prices. The moment the bid (the ask, for
    a short) has reached protect_from, the stop is moved to protect_stop, and
    it never goes back. It works beside a trail: the stop is at the better of
    the two. protect_stop at your entry price keeps a gain from becoming a
    loss, but for what the fill slips. A manage that does not give them drops
    them: one that had not been reached yet is then no longer held.
    trail: an offset. The stop is moved to (the highest bid since the fill
    - trail) for a long, (the lowest ask + trail) for a short, never back,
    at most once a second; trail_from starts the trailing only once the bid
    (the ask, for a short) has reached that price. With trail and no
    stop_loss the first stop is placed that far from the quote at the fill.
    Give trail in the contract's price increments: an off-tick stop is the
    broker's to refuse.
    flatten_at: a time. Every working order of the task is cancelled and the
    position closed: at market, or with flatten_offset as a limit that far
    through the market (bid - offset to sell, ask + offset to buy), which is
    what a close outside regular hours needs. That one order is sent once;
    it is not chased."""


async def watch(contract: dict, when: list[str], expires: str, others: dict | None = None,
                reason: str = "") -> dict:
    """Watch for conditions and report when they hold. Nothing is sent to the
    broker: this is how you are woken at a level (wait_for_report returns the
    report). The task ends when it fires or expires.
    """


watch.__doc__ += COMMON_DOC


async def enter(contract: dict, when: list[str], expires: str, action: str, quantity: float,
                order_type: str = "LMT", limit_price: float | None = None, stop_price: float | None = None,
                tif: str = "DAY", outside_rth: bool = False, not_before: str = "",
                stop_loss: float | None = None, stop_limit_price: float | None = None, exit_tif: str = "DAY",
                targets: list[dict] | None = None, trail: float | None = None,
                trail_from: float | None = None, protect_from: float | None = None,
                protect_stop: float | None = None, flatten_at: str = "", flatten_offset: float | None = None,
                others: dict | None = None, reason: str = "") -> dict:
    """Send an order when conditions hold. The first moment every condition
    holds between not_before and expires, the order below is placed, once,
    exactly as written. Nothing about it is chosen or changed for you: if the
    broker refuses it, or the conditions never hold, you are told and nothing
    else is tried.

    action, quantity, order_type, limit_price, stop_price, tif, outside_rth:
    the order, as place_order takes them (stop_price is the trigger of a STP
    or STP LMT entry). not_before: the earliest time it may fire.
    The order is placed as yours (mine: true), tagged cp:<task id>:entry.

    An entry order that is placed and not filled lives by its own tif;
    cancel_task cancels it. Filled in part, at a broker that refuses the
    stop while the rest is working (Alpaca), the rest is cancelled after a
    few seconds so the stop can rest, and a report says so.
    """


enter.__doc__ += EXITS_DOC + COMMON_DOC


async def manage(contract: dict, expires: str, stop_loss: float | None = None,
                 stop_limit_price: float | None = None, exit_tif: str = "DAY", outside_rth: bool = False,
                 targets: list[dict] | None = None, trail: float | None = None,
                 trail_from: float | None = None, protect_from: float | None = None,
                protect_stop: float | None = None, flatten_at: str = "", flatten_offset: float | None = None,
                 reason: str = "") -> dict:
    """Put exits in force for the position you hold in a contract. They
    replace, in one step, the exits any earlier task holds for it: its
    resting stop is moved to the new one, never cancelled first, so the
    position is not left without a stop. The task ends when the position is
    flat or at expires, when its held exits (targets, trail, flatten_at) stop;
    the stop resting at the broker stays until you cancel it.
    """


manage.__doc__ += EXITS_DOC.replace("the entry fills", "the task is set") + """

    contract, reason, expires and times as for enter."""


async def flatten(contract: dict, quantity: float | None = None, when: list[str] | None = None,
                  expires: str = "", limit_offset: float | None = None, tif: str = "DAY",
                  outside_rth: bool = False, others: dict | None = None, reason: str = "") -> dict:
    """Close a position, now or when conditions hold: your working orders on
    the contract are cancelled, then the position (or `quantity` of it) is
    closed. At market, or with limit_offset as a limit that far through the
    market (bid - offset to sell, ask + offset to buy), which is what a close
    outside regular hours needs. Sent once; not chased.

    With `when`, this is a stop the control plane holds ("last <= 3.95"):
    it depends on the control plane running and on a readable quote, which a
    stop resting at the broker does not. expires is required with `when`.
    """


flatten.__doc__ += COMMON_DOC


async def cancel_task(task_id: int, reason: str = "") -> dict:
    """Stop a task. An entry order it placed and that has not filled is
    cancelled. A position it holds is NOT closed and its stop resting at the
    broker is NOT cancelled: the answer lists what it leaves working, which
    is then yours to manage or cancel with the broker tools. The entry whose
    cancel was sent is listed apart, as cancelling; if the broker does not
    confirm that cancel, a report says so."""


async def tasks(state: str = "open") -> list:
    """Your tasks. state: open (default), all, or one state (armed, working,
    holding, done, expired, cancelled, refused, superseded). Each with what
    it is waiting for and the current value of every fact it tests, or why a
    fact cannot be read."""


async def reports(after: int = 0, limit: int = 50) -> list:
    """What the control plane did, oldest first after report id `after`:
    armed, fired, placed, filled, refused, cannot_evaluate, stop_moved,
    expired, superseded, cancelled, done. Each names its task and carries
    the quote at that moment."""


TOOLS = {f.__name__: f for f in (watch, enter, manage, flatten, cancel_task, tasks, reports)}

# Tools that create a task.
SETS_TASK = ("watch", "enter", "manage", "flatten")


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
