"""Realized P&L by average cost, for backends whose broker reports none
(TradeStation, Ironbeam).

The broker's contract asks every backend for an execution's realized_pnl,
net of commissions, on a fill that closed or reduced a position, and None
on one that opened or added to it. IBKR's commission report carries it.
TradeStation's and Ironbeam's fills do not, so it is computed here from the
fills themselves:

    (exit - average cost) x closed qty x point value   (sign flipped for a short)
    - the closing fill's commission share
    - the commission paid opening the closed units

Arithmetic on the fills the broker reported, and nothing else. It decides
nothing.
"""


class AverageCost:
    """Per-symbol cost basis: {"qty" (negative short), "avg", "cpu"
    (commission paid per open unit)}. `basis` is the caller's dict, so it can
    be kept in the caller's state file."""

    def __init__(self, basis):
        self.basis = basis

    def seed(self, symbol, qty, avg):
        """Start a symbol from a broker position whose fills are not known."""
        self.basis[symbol] = {"qty": float(qty), "avg": float(avg or 0.0), "cpu": 0.0}

    def apply(self, symbol, side, qty, price, commission, point_value):
        """Move the basis by one fill (side "BOT" or "SLD"); its realized
        P&L, or None for a fill that opened or added."""
        b = self.basis.setdefault(symbol, {"qty": 0.0, "avg": 0.0, "cpu": 0.0})
        commission = float(commission or 0.0)
        sign = 1.0 if side == "BOT" else -1.0
        q = b["qty"]
        if q == 0 or (q > 0) == (sign > 0):
            new = q + sign * qty
            b["avg"] = (abs(q) * b["avg"] + qty * price) / abs(new)
            b["cpu"] = (abs(q) * b["cpu"] + commission) / abs(new)
            b["qty"] = new
            return None
        closed = min(qty, abs(q))
        direction = 1.0 if q > 0 else -1.0
        realized = ((price - b["avg"]) * closed * direction * point_value
                    - commission * (closed / qty) - b["cpu"] * closed)
        rest = qty - closed
        b["qty"] = q + sign * closed
        if rest > 0:
            # The units that open the new side carry this fill's commission
            # per unit.
            b.update(qty=sign * rest, avg=price, cpu=commission / qty)
        elif b["qty"] == 0:
            b.update(avg=0.0, cpu=0.0)
        return round(realized, 2)
