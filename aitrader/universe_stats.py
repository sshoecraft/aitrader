"""Universe statistics — multi-horizon FACTS about every tradeable instrument.

The survey CSV describes one session: today's move, today's volume, today's
range, the gap. Nothing in it reaches further back. So the only question the
survey could ever ask was "what jumped today", and on ~13,000 names that answer
is always won by reverse-split artifacts and micro-caps — measured at an
actionable verdict in 26 of 312 survey rows (8.3%). The agent noticed, concluded
in its own notes that the survey is "not a search for the trade", and routed idea
generation to news instead. News returns what you ask it about; three weeks in one
sector followed.

This module supplies the missing horizons. Everything it computes is a RAW
MARKET FACT off daily bars, exactly as opinion-free as the 1-day move already in
the CSV: a 20-day return is no more an opinion than a 1-day return, and a realized
volatility is a statistical description, not a recommendation.

  ret1 ret5 ret20 ret63 ret252   returns over N completed sessions, %
  atr_pct                        Wilder ATR(14) as % of the last close
  pos52                          position in the 52-week range, 0=low 100=high
  dd52                           drawdown from the 52-week high, %
  sector industry                the vendor's factual classification

WHAT THIS DOES NOT DO (CLAUDE.md section 2): it does not combine these into a
score, a rank, an "opportunity", a quality grade or a confidence number, and it
never filters the universe by any of them. It emits columns. Which column matters,
which direction, what floor, and what to do about the answer are the agent's
alone — `rank_instruments` will sort by any of these the same way it already sorts
by `pct_1d`. The moment code decides which of these facts is the good one, it has
rebuilt the screener this project exists to not have.

CORPORATE ACTIONS: returns are computed from SPLIT-ADJUSTED bars. An unadjusted
series turns a 1-for-20 reverse split into a +1900% "return", which is precisely
the garbage that has been winning the single-session ranking. Adjusted is a
correctness requirement here, not a preference — see `adjustment` in the pull.

Runs from its own daily timer, OUTSIDE the agent loop: these values only change
when a session completes, and computing them is not a decision the agent makes.
"""

__version__ = "0.1.1"

import math

# Horizons in COMPLETED SESSIONS (not calendar days). 252 ~ one trading year.
HORIZONS = (1, 5, 20, 63, 252)
ATR_PERIOD = 14
WINDOW_52W = 252

# Bars needed to fill every horizon: the longest lookback, +1 for the base close,
# + the ATR warmup. Callers pull at least this many completed sessions.
MIN_BARS = max(HORIZONS) + 1 + ATR_PERIOD

STAT_COLUMNS = (["ret%d" % n for n in HORIZONS]
                + ["atr_pct", "pos52", "dd52", "bars_used", "last_bar_date"])


def _f(v):
    """Bar fields arrive as float, str or None depending on the driver."""
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def wilder_atr(bars, period=ATR_PERIOD):
    """Wilder ATR over the LAST `period` of the given bars (oldest first).

    True range needs the prior close, so the first bar seeds and is not averaged.
    Returns None when there is not enough clean data — never a partial figure
    dressed up as a full one.
    """
    trs = []
    prev_close = None
    for b in bars:
        h, l, c = _f(b.get("h")), _f(b.get("l")), _f(b.get("c"))
        if h is None or l is None or c is None:
            prev_close = c if c is not None else prev_close
            continue
        tr = h - l if prev_close is None else max(h - l, abs(h - prev_close),
                                                  abs(l - prev_close))
        trs.append(tr)
        prev_close = c
    if len(trs) < period + 1:
        return None
    # Seed with the simple mean of the first `period` true ranges, then smooth.
    atr = sum(trs[1:period + 1]) / period
    for tr in trs[period + 1:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def compute(bars):
    """Multi-horizon facts for ONE symbol from its daily bars, oldest first.

    Returns a dict of STAT_COLUMNS. Any horizon with insufficient history is None
    rather than a number computed off a shorter window — a 20-day return from 6
    bars is not a 20-day return, and quietly emitting one would be exactly the
    kind of confidently-wrong figure the survey already suffers from.
    """
    out = {k: None for k in STAT_COLUMNS}
    clean = [b for b in bars if _f(b.get("c")) is not None]
    if not clean:
        return out
    closes = [_f(b["c"]) for b in clean]
    out["bars_used"] = len(clean)
    t = clean[-1].get("t")
    out["last_bar_date"] = str(t)[:10] if t else None

    last = closes[-1]
    for n in HORIZONS:
        if len(closes) > n:
            base = closes[-n - 1]
            if base:
                out["ret%d" % n] = round((last - base) / base * 100.0, 3)

    atr = wilder_atr(clean)
    if atr is not None and last:
        out["atr_pct"] = round(atr / last * 100.0, 3)

    # 52-week range facts require a 52-week window. A newly-listed name has no
    # annual range, and reporting one computed off four months would be the same
    # error as calling a 6-bar return a 20-day return. `bars_used` shows why the
    # cell is empty.
    if len(clean) >= WINDOW_52W:
        window = clean[-WINDOW_52W:]
        highs = [h for h in (_f(b.get("h")) for b in window) if h is not None]
        lows = [l for l in (_f(b.get("l")) for b in window) if l is not None]
        if highs and lows:
            hi, lo = max(highs), min(lows)
            if hi > lo:
                out["pos52"] = round((last - lo) / (hi - lo) * 100.0, 2)
            if hi:
                out["dd52"] = round((last - hi) / hi * 100.0, 3)
    return out


def compute_many(bars_by_symbol):
    """{symbol: [bar,...]} -> {symbol: stats}. Pure arithmetic, no I/O."""
    return {sym: compute(bars) for sym, bars in bars_by_symbol.items() if bars}


# ── store ───────────────────────────────────────────────────────────────────
# A derived CACHE keyed by (asset_type, symbol): droppable and rebuildable from
# the broker at any time, which is why it lives beside journal.db rather than in
# it. Written only by the daily runner; read by the survey CSV builder.

import os          # noqa: E402 - stdlib, kept next to the storage half
import sqlite3     # noqa: E402

from aitrader.paths import UNIVERSE_DB   # noqa: E402

# Calendar days to request so ~252 completed sessions come back (weekends +
# holidays). Generous on purpose: too few bars silently empties the long
# horizons, and the failure is invisible in the CSV.
PULL_CALENDAR_DAYS = 400

# Split-adjusted. Unadjusted bars turn a 1-for-20 reverse split into a +1900%
# "return" — the exact artifact that wins the single-session ranking every day.
BAR_ADJUSTMENT = "split"

# Symbols per bars request. The vendor paginates; this bounds peak memory so a
# 13k-name universe never has to be resident at once.
BATCH_SYMBOLS = 200


def type_key(asset_type):
    """The store's asset_type column: the enum's value ("stock"), or the string
    as given. Never str(enum), which is "AssetType.STOCK"."""
    return getattr(asset_type, "value", None) or str(asset_type)


def get_db(path=None):
    if path is None:
        path = UNIVERSE_DB
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS universe_stats (
            asset_type    TEXT NOT NULL,
            symbol        TEXT NOT NULL,
            ret1 REAL, ret5 REAL, ret20 REAL, ret63 REAL, ret252 REAL,
            atr_pct REAL, pos52 REAL, dd52 REAL,
            sector        TEXT,
            industry      TEXT,
            bars_used     INTEGER,
            last_bar_date TEXT,
            computed_at   TEXT NOT NULL,
            PRIMARY KEY (asset_type, symbol)
        );
        CREATE INDEX IF NOT EXISTS idx_us_symbol ON universe_stats(symbol);
        """
    )
    return conn


def upsert(conn, asset_type, symbol, stats, computed_at, sector=None, industry=None):
    cols = ["ret1", "ret5", "ret20", "ret63", "ret252", "atr_pct", "pos52",
            "dd52", "bars_used", "last_bar_date"]
    conn.execute(
        f"""INSERT INTO universe_stats
            (asset_type, symbol, {','.join(cols)}, sector, industry, computed_at)
            VALUES (?,?,{','.join('?' * len(cols))},?,?,?)
            ON CONFLICT(asset_type, symbol) DO UPDATE SET
              {', '.join(f'{c}=excluded.{c}' for c in cols)},
              sector=COALESCE(excluded.sector, universe_stats.sector),
              industry=COALESCE(excluded.industry, universe_stats.industry),
              computed_at=excluded.computed_at""",
        [asset_type, symbol] + [stats.get(c) for c in cols]
        + [sector, industry, computed_at])


def load_for_type(conn, asset_type):
    """{symbol: {col: value}} for the survey CSV join. One query, no per-row I/O."""
    out = {}
    for r in conn.execute("SELECT * FROM universe_stats WHERE asset_type = ?",
                          (asset_type,)):
        d = dict(r)
        d.pop("asset_type", None)
        out[d.pop("symbol")] = d
    return out


def store_stats(conn):
    rows = conn.execute(
        "SELECT asset_type, COUNT(*) n, MAX(computed_at) last FROM universe_stats "
        "GROUP BY asset_type").fetchall()
    return {r["asset_type"]: {"symbols": r["n"], "computed_at": r["last"]}
            for r in rows}


# ── the daily pull ──────────────────────────────────────────────────────────

def chunks(seq, size):
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


def refresh_type(broker, conn, asset_type, computed_at, start,
                 batch=BATCH_SYMBOLS, limit=None, progress=None):
    """Pull adjusted daily bars for one asset type's universe and store its facts.

    Batched so peak memory is bounded by `batch`, not by the universe size, and
    so one failing batch cannot lose the whole run: a batch that raises is
    counted and skipped, because partial breadth beats none. Returns a stats dict.
    """
    universe = broker.get_tradeable_assets(asset_type=asset_type)
    symbols = [a["symbol"] for a in universe if a.get("symbol")]
    if limit:
        symbols = symbols[:limit]

    # The store key is the plain type name ("stock"), which is what
    # load_for_type is asked for at survey time. str(AssetType.STOCK) is
    # "AssetType.STOCK": rows written under that key are never joined, and the
    # survey reads exactly as if the job had never run.
    key = type_key(asset_type)
    st = {"asset_type": key, "universe": len(symbols),
          "stored": 0, "no_bars": 0, "failed_batches": 0}

    for group in chunks(symbols, batch):
        try:
            kw = {"asset_type": asset_type, "timeframe": "1Day", "start": start}
            try:
                bars = broker.get_bars(group, adjustment=BAR_ADJUSTMENT, **kw)
            except TypeError:
                # Driver without an `adjustment` parameter (IBKR). Its bars are
                # already corporate-action adjusted; Alpaca's are not, which is
                # why the argument is passed when it is accepted.
                bars = broker.get_bars(group, **kw)
        except Exception:      # noqa: BLE001 - one bad batch must not lose the rest
            st["failed_batches"] += 1
            continue
        for sym, series in (bars or {}).items():
            if not series:
                st["no_bars"] += 1
                continue
            upsert(conn, key, sym, compute(series), computed_at)
            st["stored"] += 1
        if progress:
            progress(st)
    return st
