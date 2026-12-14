"""The conditions a task tests: flat `fact op value` terms, all of which must
hold.

    last >= 4.10
    spread <= 0.03
    volume_60s >= 200000
    last > vwap
    SPY.last >= 600          a fact of another contract, named by its alias

Every number is the trader's. A fact is a published market value or plain
arithmetic on one (facts.py); nothing here ranks, scores or picks.

A term is one of three things, never two: it holds (True), it does not
(False), or it CANNOT BE EVALUATED (None) because a fact it reads is not
known: no quote yet, a halted name, delayed data, a window with too little
history. An unknown fact is never taken as 0 or as the last value seen: an
absent price would otherwise satisfy `last <= 3.95` and sell a position on a
feed outage. Terms combine as Kleene's AND: one False decides it, whatever
else is unknown; otherwise one unknown leaves it unknown.
"""

import re

from aitrader.control import ControlError

FACTS = ("last", "bid", "ask", "spread", "volume", "vwap", "high", "low", "premarket_high", "premarket_low")
OPS = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, "<": lambda a, b: a < b}
TERM = re.compile(r"^\s*(?P<left>[^\s<>=]+)\s*(?P<op>>=|<=|>|<)\s*(?P<right>[^\s<>=]+)\s*$")
WINDOW = re.compile(r"^volume_(\d+)(s|m)$")
MAX_WINDOW_SEC = 3600


class Ref:
    """One fact of one contract: `alias` names another contract (None is the
    task's own); `window` is the seconds of a volume_<N>s fact."""

    def __init__(self, alias, fact, window=None):
        self.alias = alias
        self.fact = fact
        self.window = window

    def __repr__(self):
        return f"{self.alias}.{self.name}" if self.alias else self.name

    @property
    def name(self):
        return self.fact if self.window is None else f"volume_{self.window}s"


class Term:
    def __init__(self, text, left, op, right):
        self.text = text
        self.left = left
        self.op = op
        self.right = right            # a Ref or a float

    def refs(self):
        return [r for r in (self.left, self.right) if isinstance(r, Ref)]


def ref(text):
    """A Ref for `fact` or `ALIAS.fact`, or None when the text names no
    fact. The alias is everything before the last dot, so BRK.B.last reads
    as last of BRK.B."""
    alias, dot, fact = text.rpartition(".")
    if not dot:
        alias, fact = None, text
    m = WINDOW.match(fact)
    if m:
        seconds = int(m.group(1)) * (60 if m.group(2) == "m" else 1)
        if not 1 <= seconds <= MAX_WINDOW_SEC:
            raise ControlError(f"{text}: a volume window is 1 second to {MAX_WINDOW_SEC // 60} minutes")
        return Ref(alias or None, "volume_window", seconds)
    if fact in FACTS:
        return Ref(alias or None, fact)
    return None


def parse(text):
    """A Term from one condition's text. Refuses, naming what is wrong,
    anything it does not read exactly: a guess here would be this code
    choosing what the trader meant."""
    if not isinstance(text, str):
        raise ControlError(f"a condition is text like \"last >= 4.10\", got {text!r}")
    m = TERM.match(text)
    if not m:
        raise ControlError(f"cannot read the condition {text!r}: write <fact> <op> <number>, e.g. "
                           f"\"last >= 4.10\"; the operators are >= <= > <")
    left = ref(m.group("left"))
    if left is None:
        raise ControlError(f"{text!r}: {m.group('left')!r} is not a fact. Facts: {', '.join(FACTS)}, "
                           f"volume_<N>s, volume_<N>m; another contract's as ALIAS.fact")
    right = ref(m.group("right"))
    if right is None:
        try:
            right = float(m.group("right"))
        except ValueError:
            raise ControlError(f"{text!r}: {m.group('right')!r} is neither a number nor a fact")
        if right != right or right in (float("inf"), float("-inf")):
            raise ControlError(f"{text!r}: {m.group('right')!r} is not a number")
    return Term(text.strip(), left, m.group("op"), right)


def parse_all(texts):
    if texts is None:
        return []
    if isinstance(texts, str) or not isinstance(texts, (list, tuple)):
        raise ControlError("when is a list of conditions, e.g. [\"last >= 4.10\", \"spread <= 0.03\"]")
    return [parse(t) for t in texts]


def evaluate(term, read):
    """(verdict, detail) for one term. `read(ref)` gives (value, reason):
    the fact's value, or None with why it is not known. The verdict is True,
    False, or None when a fact it needs is not known."""
    left, why = read(term.left)
    if left is None:
        return None, f"{term.text}: {term.left!r} is not known ({why})"
    if isinstance(term.right, Ref):
        right, why = read(term.right)
        if right is None:
            return None, f"{term.text}: {term.right!r} is not known ({why})"
        shown = f"{term.left!r} {left:g}, {term.right!r} {right:g}"
    else:
        right = term.right
        shown = f"now {left:g}"
    return OPS[term.op](left, right), f"{term.text} ({shown})"


def all_hold(terms, read):
    """(verdict, details) for a task's conditions together: True when every
    one holds, False when any does not, None when none fails but one cannot
    be evaluated. No conditions at all hold."""
    verdicts = [evaluate(t, read) for t in terms]
    details = [d for _, d in verdicts]
    if any(v is False for v, _ in verdicts):
        return False, details
    if any(v is None for v, _ in verdicts):
        return None, details
    return True, details
