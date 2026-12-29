"""The trader's fills, and those that closed its positions for it.

A position the trader opened can be closed by another program of the account:
the dashboard's Sell, the owner at the broker. Read by the trader's client id
alone, such a trade never closed, and every later trade in that stock was
added to it (UAMY, 2026-12-22, +$459.87).
"""

#: The reason the dashboard's Sell puts on its order, whichever way it is sent.
MANUAL_SELL = "manual sell"


def signed(fill):
    return fill["qty"] if str(fill["side"]).lower() in ("buy", "bot") else -fill["qty"]


def with_other_closes(fills, trader):
    """The trader's fills, and of the other clients' the part that reduces a
    position it holds, marked "closed_elsewhere". `fills`: every client's,
    oldest first. What is beyond the position, and any position another client
    opened, is not the trader's."""
    held, out = {}, []
    for f in fills:
        key = f.get("instrument_id") or str(f["symbol"]).upper()
        amount, have = signed(f), held.get(key, 0.0)
        if f["client_id"] == trader:
            if str(f.get("reason") or "").startswith(MANUAL_SELL):
                f = dict(f, closed_elsewhere=True)
            out.append(f)
            held[key] = round(have + amount, 8)
            continue
        if have * amount >= 0:
            continue
        taken = min(abs(amount), abs(have))
        part = taken / f["qty"]
        out.append(dict(f, qty=taken, closed_elsewhere=True,
                        **{k: None if f.get(k) is None else f[k] * part for k in ("realized_pnl", "commission")}))
        held[key] = round(have + (taken if amount > 0 else -taken), 8)
    return out


def trader_fills(conn, trader, since="", until="9999"):
    """with_other_closes() over the fills of broker.db in [since, until)."""
    if trader is None:
        return []
    return with_other_closes([dict(r) for r in conn.execute(
        "SELECT f.*, (SELECT o.reason FROM orders o WHERE o.perm_id = f.perm_id ORDER BY o.id DESC LIMIT 1) AS reason "
        "FROM account_fills f WHERE f.fill_time >= ? AND f.fill_time < ? ORDER BY f.fill_time, f.exec_id",
        (since, until))], trader)
