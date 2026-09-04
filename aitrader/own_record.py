"""The agent's own recent record for one symbol, assembled for return INSIDE a
tool result.

Why this exists. The constitution has required a history check before any entry
for weeks — `transactions_read` then `recall`, its own sub-step, with a forced
artifact. Measured over 40 cycles: 24 `place_*` calls, ONE `transactions_read`.
The obligation does not bind, and the cost is churn — NVDA four buys and two
sells inside seven days, AMD three and two, 51 of 78 fills collapsed into one
complex. Crypto round-trips cost 25bp each.

So stop asking. A fact the agent must go and fetch is a fact it can skip; a fact
that arrives in the result of the call it is already making cannot be. This
assembles that fact.

It DECIDES NOTHING. There is no threshold here, no score, no opinion about
whether a re-entry is wise, and nothing that can refuse or resize an order. It
reports what happened: the fills, the counters, and the arithmetic difference
between a price the agent chose and a price it already traded. What that means
is the agent's call, exactly as it was before.

Never raises. An order must not fail because a history lookup did — every path
returns a dict, and a lookup that could not run says so in `unavailable` rather
than returning an empty record that would read as "no prior activity".
"""

import datetime

FILL_CAP = 12          # rows returned; the window, not the ledger
DEFAULT_DAYS = 7


def utc_iso_days_ago(days):
    when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    return when.isoformat(timespec="seconds").replace("+00:00", "Z")


def fill_line(row):
    """One fill, trimmed to what a decision turns on."""
    out = {
        "t": row.get("transaction_time"),
        "side": row.get("side"),
        "qty": row.get("qty"),
        "price": row.get("price"),
    }
    reason = (row.get("reason") or "").strip()
    if reason:
        # The ledger's `reason` holds either the sync's factual exit label or the
        # agent's own free prose, so it is never matched against here — only
        # shown, first line, so a multi-paragraph thesis cannot flood the result.
        out["reason"] = reason.splitlines()[0][:120]
    return out


def for_symbol(journal_conn, memory_conn, symbol, days=DEFAULT_DAYS,
               side=None, price=None):
    """Recent fills + settled counters for `symbol`.

    `side` and `price` are the order about to be placed, and are used only to
    put this order's own price next to the last price actually traded in the
    same name. Both optional; omit them and the comparison is simply absent.
    """
    from aitrader import journal_db, memory_db

    record = {"symbol": symbol, "window_days": days}

    try:
        since = utc_iso_days_ago(days)
        fills = journal_db.tx_read(journal_conn, symbol=symbol, since=since,
                                   limit=FILL_CAP)
    except Exception as exc:
        return {**record, "unavailable": f"fills: {type(exc).__name__}: {exc}"}

    record["fills"] = [fill_line(r) for r in fills]
    record["fill_count"] = len(fills)

    buys = [r for r in fills if (r.get("side") or "").lower() == "buy"]
    sells = [r for r in fills if (r.get("side") or "").lower() == "sell"]
    record["buys_in_window"] = len(buys)
    record["sells_in_window"] = len(sells)

    # tx_read returns newest-first, so index 0 is the most recent of each side.
    last_buy = buys[0] if buys else None
    last_sell = sells[0] if sells else None
    if last_buy:
        record["last_buy"] = {"t": last_buy.get("transaction_time"),
                              "price": last_buy.get("price")}
    if last_sell:
        record["last_sell"] = {"t": last_sell.get("transaction_time"),
                               "price": last_sell.get("price")}

    # The one arithmetic statement: this order's price against the last price
    # traded on the opposite side. No judgement attached — buying back above
    # your own exit is sometimes exactly right.
    if price is not None and side:
        prior = last_sell if side.lower() == "buy" else last_buy
        prior_price = (prior or {}).get("price")
        try:
            if prior_price:
                delta = (float(price) - float(prior_price)) / float(prior_price) * 100.0
                record["vs_last_opposite_fill"] = {
                    "prior_side": prior.get("side"),
                    "prior_price": prior_price,
                    "prior_t": prior.get("transaction_time"),
                    "this_price": float(price),
                    "pct": round(delta, 2),
                }
        except (TypeError, ValueError, ZeroDivisionError):
            pass

    # Settled counters. All-time, not windowed — labelled so it cannot be read
    # as "in the last 7 days".
    try:
        inst = memory_db.instrument_get(memory_conn, symbol)
    except Exception as exc:
        record["settled_unavailable"] = f"{type(exc).__name__}: {exc}"
        return record

    if inst:
        record["settled_all_time"] = {
            "episodes": inst.get("episodes"),
            "wins": inst.get("wins"),
            "losses": inst.get("losses"),
            "stopped_out": inst.get("stopped_out"),
            "unfilled_orders": inst.get("unfilled_orders"),
            "realized_pnl": inst.get("realized_pnl"),
        }
    else:
        record["settled_all_time"] = None

    return record


CONCLUSION_CAP = 3     # lessons, and settled decisions, each


def conclusions(memory_conn, symbol):
    """What the agent CONCLUDED about this name, not just what happened.

    `own_record` above is the ledger — fills and counters. This is the other
    half of the pre-entry check the constitution used to ask for by prose: the
    verdict on each past decision here (what was expected, how it ended) and the
    lessons written about the name, each carrying how much evidence supports and
    contradicts it, so a contradicted lesson can be weighed instead of believed.

    Capped hard and deliberately. This rides along with every bars pull for a
    traded name, so it must stay a handful of lines; `recall(symbol)` remains the
    full read when the agent wants it.
    """
    from aitrader import memory_db

    out = {}
    try:
        lessons = memory_db.lessons_for_scope(memory_conn, [f"symbol:{symbol}"])
    except Exception:
        lessons = []
    if lessons:
        out["lessons"] = [
            {"text": l["text"], "supports": l["supports"],
             "contradicts": l["contradicts"]}
            for l in lessons[:CONCLUSION_CAP]
        ]

    try:
        decisions = memory_db.decisions_for(memory_conn, symbol=symbol, limit=20)
    except Exception:
        decisions = []
    settled = [d for d in decisions if d["status"] != "open"]
    if settled:
        out["past_verdicts"] = [
            {"opened_at": d["opened_at"], "side": d["side"],
             "entry_price": d["entry_price"], "status": d["status"],
             "resolution": d["resolution"]}
            for d in settled[:CONCLUSION_CAP]
        ]
    return out


def has_activity(record):
    """True when this symbol has a record worth showing.

    A name the agent has never traded produces nothing, so the bars channel
    below stays silent instead of hanging an empty object off every symbol in
    every survey pull.
    """
    if not isinstance(record, dict) or record.get("unavailable"):
        return False
    if record.get("fill_count"):
        return True
    settled = record.get("settled_all_time") or {}
    return bool(settled.get("episodes"))


def attach_to_bars(data, symbols, days=DEFAULT_DAYS):
    """Add `own_record` to a bars result for whichever symbols have a record.

    Why here as well as on the order. `attach()` runs after an order is away,
    so it informs the NEXT decision in that name and cannot inform the one being
    made. The pre-entry history obligation therefore never migrated: it stayed
    prose, and prose measured 1 `transactions_read` against 24 `place_*` calls.

    Bars are the call that IS made first. A held position's row is filled off
    this cycle's bars, and a new name is read off its bars before the entry — so
    every symbol the prose covered pulls bars anyway, and the fact now arrives
    in a result the agent is already reading.

    EVERY requested symbol gets an entry, always, and each carries an explicit
    `status`. Never silently absent: if a never-traded name produced nothing and
    a broken lookup also produced nothing, then a pipeline regression that stops
    populating this field is indistinguishable from a genuinely fresh symbol —
    permanent, undetectable history-blindness, which is the exact failure the
    pre-entry check exists to prevent. `first-trade` is a claim; silence is not.

    Never raises: bars must not fail because a history lookup did.
    """
    if not isinstance(data, dict) or not symbols:
        return data
    journal_conn = memory_conn = None
    try:
        from aitrader import journal_db, memory_db
        from aitrader.config import settings

        journal_conn = journal_db.get_db(settings().journal_db)
        memory_conn = memory_db.get_db()
        records = {}
        for sym in symbols:
            record = for_symbol(journal_conn, memory_conn, sym, days=days)
            if record.get("unavailable"):
                records[sym] = {"status": "unavailable",
                                "why": record["unavailable"]}
            elif has_activity(record):
                record["status"] = "traded"
                record.update(conclusions(memory_conn, sym))
                records[sym] = record
            else:
                records[sym] = {"status": "first-trade"}
        data["own_record"] = records
    except Exception as exc:
        why = f"{type(exc).__name__}: {exc}"
        data["own_record"] = {sym: {"status": "unavailable", "why": why}
                              for sym in symbols}
    finally:
        for conn in (journal_conn, memory_conn):
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass
    return data


def attach(result, symbol, side=None, price=None, days=DEFAULT_DAYS):
    """Add `own_record` to a placed order's result, in place. Returns `result`.

    Opens and closes its own connections — the stdio MCP servers are
    single-threaded and the existing code in this package opens per call, so a
    cached handle would buy nothing and add thread affinity.

    Swallows everything. This runs AFTER the order is away; a failure here must
    never turn a placed order into an error the agent reads as "it didn't go".
    """
    if not isinstance(result, dict):
        return result
    journal_conn = memory_conn = None
    try:
        from aitrader import journal_db, memory_db
        from aitrader.config import settings

        journal_conn = journal_db.get_db(settings().journal_db)
        memory_conn = memory_db.get_db()   # resolves its own path, as journal_server does
        result["own_record"] = for_symbol(journal_conn, memory_conn, symbol,
                                          days=days, side=side, price=price)
    except Exception as exc:
        result["own_record"] = {"symbol": symbol,
                                "unavailable": f"{type(exc).__name__}: {exc}"}
    finally:
        for conn in (journal_conn, memory_conn):
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass
    return result
