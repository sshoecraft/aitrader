"""An account at one broker, its market read at another (broker.toml [broker]
data_backend), with no broker reached.

    bash scripts/run-in-image tests/data_backend_offline.py

The daemon's own Broker, its database and its translation, over two backends
that write down what they are asked: which one each tool goes to, by what name
each is given a contract, and that nothing of the data backend's account (its
fills, its orders) gets in. Then the two real backends' own rules: IBKR read for
data runs no order tool and completes no bracket, and Alpaca is sent a stop
without extended_hours, which it takes on a limit order alone.
"""

import asyncio
import os
import sys
import tempfile

os.environ["HOME"] = tempfile.mkdtemp(prefix="data-backend-home-")

from aitrader.broker import BrokerError, backends, config, daemon, db, tools   # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}{': ' + str(detail) if detail and not ok else ''}")
    if not ok:
        FAILED.append(name)


class Recorded:
    """A backend that keeps what it was asked and answers with one contract."""

    def __init__(self, name, contract, key):
        self.name, self.contract, self.key = name, contract, key
        self.asked, self.watched, self.conns = [], [], {"trader": 1, "dashboard": 2}

    async def call_tool(self, role, tool, args, client_id=None):
        self.asked.append((tool, args))
        if tool == "status":
            return {"from": self.name}
        if tool == "place_order":
            return {"contract": dict(self.contract), "perm_id": "p1", "status": "Submitted", "action": "BUY",
                    "client_id": 31}
        return [{"contract": dict(self.contract)}]

    async def watch(self, role, specs):
        self.watched += specs
        return [{"native_id": str(self.contract[self.key])}]

    def identify(self, d):
        if d.get(self.key) and d.get("sec_type"):
            return str(d[self.key]), {k: d.get(k) for k in ("sec_type", "symbol", "exchange", "currency")}
        return None

    def native_spec(self, instrument, native_id):
        return {self.key: native_id} if native_id else {"symbol": instrument["symbol"], "sec_type": "STK"}

    def order_identity(self, d):
        return (d["perm_id"], None, d.get("client_id")) if d.get("perm_id") and "status" in d else None

    def account_ids(self):
        return [f"{self.name}-account"]


def write_config(text):
    os.makedirs(os.path.dirname(config.CONFIG_PATH), exist_ok=True)
    with open(config.CONFIG_PATH, "w", encoding="utf-8") as f:
        f.write(text)
    return config.load(config.CONFIG_PATH)


SPLIT = ('[broker]\nbackend = "alpaca"\ndata_backend = "ibkr"\n'
         '[alpaca.roles]\ntrader = 31\ndashboard = 80\n[ibkr]\nport = 4004\n[ibkr.roles]\n')


async def routing():
    cfg = write_config(SPLIT + "trader = 31\ndashboard = 32\n")
    check("the data backend's section is loaded, marked data only",
          cfg["data"]["data_only"] and cfg["data"]["port"] == 4004 and "data_only" not in cfg["backend"])
    stock = {"sec_type": "STK", "exchange": "SMART", "currency": "USD"}
    account = Recorded("alpaca", {**stock, "symbol": "BRK.B", "alpaca_symbol": "BRK.B"}, "alpaca_symbol")
    market = Recorded("ibkr", {**stock, "symbol": "BRK B", "con_id": 72063691}, "con_id")
    real, backends.load = backends.load, lambda name, *rest: {"alpaca": account, "ibkr": market}[name]
    try:
        broker = daemon.Broker(cfg)
    finally:
        backends.load = real
    broker.stream_lock = asyncio.Lock()

    [row] = await broker.call("trader", "quote", {"contracts": [{"symbol": "BRK B"}]})
    iid = row["contract"]["instrument_id"]
    check("a quote is the data backend's", [t for t, _ in market.asked] == ["quote"] and not account.asked)
    await broker.call("trader", "place_order", {"contract": {"instrument_id": iid, "con_id": 72063691},
                                                "action": "BUY", "quantity": 1, "limit_price": 1})
    tool, args = account.asked[-1]
    check("an order is the account's, by a name it knows", tool == "place_order"
          and args["contract"] == {"symbol": "BRK B", "sec_type": "STK"}, args)
    await broker.call("trader", "place_order", {"contract": {"con_id": 72063691}, "action": "BUY", "quantity": 1})
    check("an order naming IBKR's con_id finds the same stock", account.asked[-1][1]["contract"]
          == {"alpaca_symbol": "BRK.B"}, account.asked[-1][1])
    [held] = await broker.call("trader", "positions", {})
    check("a stock held at one and quoted at the other is one instrument", held["contract"]["instrument_id"] == iid)
    for tool in sorted(set(tools.TOOLS) - {"status"}):
        want = market if tool in tools.MARKET_DATA else account
        check(f"{tool} goes to {want.name}", broker.serving(tool) is want)
    check("no tool that changes the account goes to the data backend", not tools.CHANGES_ACCOUNT & tools.MARKET_DATA)
    status = await broker.call("trader", "status", {})
    check("status tells both", status["from"] == "alpaca" and status["market_data"]["from"] == "ibkr", status)

    # A stock an older record kept under its listing exchange.
    old = {"sec_type": "STK", "symbol": "F", "exchange": "NYSE", "currency": "USD"}
    first = broker.write(db.instrument_id, "ibkr", "9599491", old)
    for known in (None, broker.write(db.instrument_id, "alpaca", "F", {**old, "exchange": "SMART"})):
        got = broker.annotate({"sec_type": "STK", "symbol": "F", "exchange": "SMART", "currency": "USD",
                               "alpaca_symbol": "F"})
        check(f"F is one instrument, {'mapped apart before' if known else 'new at Alpaca'}",
              got["instrument_id"] == first, got)

    sub = broker.stream_open("trader")
    [answer] = await broker.stream_add(sub, [iid])
    check("ticks are the data backend's", answer.get("watching") and market.watched == [{"con_id": "72063691"}]
          and not account.watched, answer)

    seen = broker.write(db.live_read)
    broker.on_data_event("fill", {"exec_id": "theirs", "contract": dict(market.contract), "side": "SLD",
                                  "shares": 100, "price": 5.0, "time": "2026-12-23T15:00:00+00:00", "client_id": 11})
    broker.on_data_event("order_status", {"order": {"perm_id": 9, "status": "Filled", "action": "SELL",
                                                    "contract": dict(market.contract)}})
    check("another program's fill at the data backend is not this account's",
          not broker.write(db.account_fill_exists, "theirs") and "9" not in broker.write(db.orders_by_perm))
    check("and its live state is untouched", broker.write(db.live_read) == seen)
    check("neither account's id gets out", broker.scrub("ibkr-account alpaca-account") == "[account] [account]")

    # The account's own fills: Alpaca's carry their P&L, IBKR's do not.
    sold = {"contract": dict(account.contract), "side": "SLD", "shares": 2500, "price": 5.23, "client_id": 31,
            "time": "2026-12-24T17:15:00+00:00"}
    broker.on_event("fill", {**sold, "exec_id": "known", "realized_pnl": -75.0, "commission": 1.5, "exchange": "V"})
    broker.on_event("fill", {**sold, "exec_id": "later"})
    kept = {f["exec_id"]: (f["realized_pnl"], f["commission"], f["exchange"])
            for f in broker.write(db.account_fills_read)}
    check("a fill pushed with its P&L is recorded with it at once", kept.get("known") == (-75.0, 1.5, "V"), kept)
    check("one pushed without is recorded without", kept.get("later") == (None, None, None), kept)
    # IBKR's comes in a message of its own, a moment later: NUAI's and CRML's of
    # 2026-12-23 waited for the recorder's five-minute sync instead.
    told = [r["id"] for r in broker.read.execute("SELECT id FROM actions")]
    broker.on_event("fill_report", {**sold, "exec_id": "later", "realized_pnl": -1105.07, "commission": 17.4})
    kept = {f["exec_id"]: (f["realized_pnl"], f["commission"], f["qty"]) for f in broker.write(db.account_fills_read)}
    check("until its report comes, which gives it its P&L at once", kept.get("later") == (-1105.07, 17.4, 2500.0), kept)
    check("and tells nobody of the fill again",
          [r["id"] for r in broker.read.execute("SELECT id FROM actions")] == told)
    broker.on_data_event("fill_report", {**sold, "exec_id": "theirs", "realized_pnl": 1.0})
    check("the data backend's reports are another program's", not broker.write(db.account_fill_exists, "theirs"))

    try:
        write_config(SPLIT + "trader = 31\n[ibkr.nothing]\n")
        with_default = True             # dashboard falls back to nothing: the section replaces the default roles
    except ValueError as exc:
        with_default = "dashboard" not in str(exc)
    check("a role with no data connection is refused at the start", with_default is False)
    one = write_config('[broker]\nbackend = "ibkr"\n')
    check("one backend, as before: no data section", one["data"] is None)


async def rules():
    from aitrader.broker.backends import alpaca, ibkr
    cfg = config.load(config.CONFIG_PATH)["backend"]
    for data_only in (True, False):
        b = ibkr.Backend({**cfg, "data_only": data_only}, tempfile.mkdtemp(), lambda *a: None)
        hooked = ibkr.watch_brackets in b.conns["trader"].on_connect
        check(f"data_only {data_only}: brackets {'not ' if data_only else ''}completed", hooked is not data_only)
        if data_only:
            for tool in sorted(tools.CHANGES_ACCOUNT):
                try:
                    await b.call_tool("trader", tool, {})
                    refused = False
                except BrokerError as exc:
                    refused = "market data only" in str(exc)
                check(f"{tool} is refused at IBKR read for data", refused)

    b = alpaca.Backend.__new__(alpaca.Backend)
    b.resolve = lambda contract: {"symbol": "ABCD", "class": "us_equity"}
    conn = alpaca.Conn("trader", 31)
    for kind, prices, flagged in (("LMT", (5.0, None), True), ("STP", (None, 4.0), False),
                                  ("STP LMT", (3.9, 4.0), False), ("MKT", (None, None), True)):
        body, _ = b.order_body(conn, {}, "SELL", 100, kind, *prices, None, None, "DAY", True, "cp:1:stop", None)
        check(f"{kind} outside regular hours {'carries' if flagged else 'is sent without'} extended_hours",
              bool(body.get("extended_hours")) is flagged, body)


def held_for_the_open():
    """Alpaca refuses to replace an order it holds for the open."""
    from aitrader.broker.backends import alpaca

    class Desk:
        """Alpaca's order desk before 09:30: takes, cancels, never replaces."""
        def __init__(self, refuse=0):
            self.orders, self.refuse = {}, refuse

        def trading(self, method, path, params=None, body=None, missing_ok=False):
            oid = path.rsplit("/", 1)[-1]
            if method == "PATCH":
                raise BrokerError("Alpaca 422: cannot replace order in accepted status (code 42210000)")
            if method == "DELETE":
                self.orders[oid]["status"] = "canceled"
                return None
            if method == "POST":
                if self.refuse:
                    self.refuse -= 1
                    raise BrokerError("Alpaca 422: refused")
                oid = f"n{len(self.orders)}"
                self.orders[oid] = {"id": oid, "status": "accepted", "filled_qty": "0", **body}
                return self.orders[oid]
            if oid == "orders":
                return [o for o in self.orders.values() if o["status"] == "accepted"]
            return self.orders.get(oid)

    for refuse, stop, words in ((0, "4.5", None), (1, "4", None), (2, None, "NO LONGER WORKING")):
        b = alpaca.Backend.__new__(alpaca.Backend)
        told = []
        b.session, b.tags, b.stood_in = Desk(), {}, set()
        b.legs = alpaca.Legs(os.path.join(tempfile.mkdtemp(), "legs.json"))
        b.assets = type("Assets", (), {"get": staticmethod(lambda s: {"symbol": s, "class": "us_equity"})})
        b.emit = lambda kind, data: told.append(data["order"])
        conn = alpaca.Conn("trader", 31)
        was = b.session.trading("POST", "/orders", body={
            "symbol": "ABCD", "side": "sell", "type": "stop", "time_in_force": "day", "qty": "100",
            "stop_price": "4", "client_order_id": alpaca.tag_for(31, "cp:1:stop")})
        b.session.refuse = refuse
        error = None
        try:
            new = b.tool_modify_order(conn, perm_id=was["id"], stop_price=4.5)
        except BrokerError as exc:
            error = str(exc)
        working = [o for o in b.session.orders.values() if o["status"] == "accepted"]
        old = b.order_dict(b.session.orders[was["id"]])
        name = f"a stop moved before the open, {refuse} refusals"
        if stop:
            check(f"{name}: one stop works, at {stop}", [o["stop_price"] for o in working] == [stop]
                  and new["perm_id"] == working[0]["id"] and new["order_ref"] == "cp:1:stop", (error, working))
            check(f"{name}: the old one reads Replaced", old["status"] == "Replaced" and "order_ref" not in old, old)
        else:
            check(f"{name}: said to be gone", words in (error or "") and not working and told
                  and told[-1]["status"] == "Cancelled" and told[-1]["order_ref"] == "cp:1:stop", (error, told))


def replaced_in_a_moment():
    """Alpaca answers a replace before the old order has let go of its shares."""
    from aitrader.broker.backends import alpaca
    looks = []

    class Desk:
        def trading(self, method, path, params=None, body=None, missing_ok=False):
            if method == "PATCH":
                return {"id": "new", "status": "accepted", "symbol": "ABCD", "side": "sell", "type": "stop",
                        "qty": body["qty"], "client_order_id": body["client_order_id"]}
            looks.append(path)
            return {"id": "old", "symbol": "ABCD", "side": "sell", "type": "stop", "qty": "8000",
                    "client_order_id": "ai31:cp:1:stop:00000000",
                    "status": "replaced" if len(looks) > 3 else "pending_replace"}
    b = alpaca.Backend.__new__(alpaca.Backend)
    b.session, b.tags, b.stood_in = Desk(), {}, set()
    b.legs = alpaca.Legs(os.path.join(tempfile.mkdtemp(), "legs.json"))
    b.assets = type("Assets", (), {"get": staticmethod(lambda s: {"symbol": s, "class": "us_equity"})})
    new = b.tool_modify_order(alpaca.Conn("trader", 31), perm_id="old", quantity=4000)
    check("a replace is answered once the old order has let go", len(looks) == 4 and new["perm_id"] == "new", looks)


def every_fill_is_pushed():
    """XRX, 2026-12-24 10:33:18 ET: the trader's own executions call read a fill first."""
    from aitrader.broker.backends import alpaca
    page = []

    class Desk:
        def trading(self, method, path, params=None, body=None, missing_ok=False):
            if path == "/positions":
                return []
            if path.startswith("/orders/"):
                return {"client_order_id": "ai31:cp:27:close:00000000"}
            return list(page)

    def activity(n, qty):
        return {"id": f"a{n}", "symbol": "XRX", "side": "sell", "qty": str(qty), "price": "1.46", "order_id": "o1",
                "transaction_time": f"2099-12-24T15:33:{n:02d}Z"}
    b = alpaca.Backend.__new__(alpaca.Backend)
    told = []
    b.session, b.tags, b.stood_in = Desk(), {}, set()
    b.legs = alpaca.Legs(os.path.join(tempfile.mkdtemp(), "legs.json"))
    b.assets = type("Assets", (), {"get": staticmethod(lambda s: {"symbol": s, "class": "us_equity"})})
    b.emit = lambda kind, data: told.append((kind, data["exec_id"]))
    b.fills = alpaca.FillLedger(os.path.join(tempfile.mkdtemp(), "fills.json"), b)
    page.append(activity(1, 5))
    b.tool_executions(alpaca.Conn("trader", 31))
    check("the account's past is not pushed as new", told == [], told)
    page.append(activity(2, 370))
    b.tool_executions(alpaca.Conn("trader", 31))
    check("a fill the trader's own call read first is pushed", told == [("fill", "a2")], told)
    b.tool_executions(alpaca.Conn("trader", 31))
    check("once", len(told) == 1, told)
    rows = b.fills_for({"id": "o1", "filled_qty": "375"}, attempts=1)
    check("and the stream still gives the order's fills", [r["exec_id"] for r in rows] == ["a1", "a2"], rows)


async def whether_the_account_can_trade_it():
    """NLST, 2026-12-28: quoted at IBKR, marked not tradable at Alpaca."""
    from aitrader.broker.backends import alpaca
    rows = {"NLST": {"id": "1", "symbol": "NLST", "class": "us_equity", "tradable": False},
            "XRX": {"id": "2", "symbol": "XRX", "class": "us_equity", "tradable": True}}
    read = []

    class Desk:
        def trading(self, method, path, params=None, body=None, missing_ok=False):
            read.append(path)
            return rows.get(path.rsplit("/", 1)[-1])
    account = alpaca.Backend.__new__(alpaca.Backend)
    account.session, account.account_numbers = Desk(), []
    account.assets = alpaca.Assets(account.session)
    stock = {"sec_type": "STK", "exchange": "SMART", "currency": "USD"}
    market = Recorded("ibkr", {**stock, "symbol": "NLST", "con_id": 41}, "con_id")
    cfg = write_config(SPLIT + "trader = 31\ndashboard = 32\n")
    real, backends.load = backends.load, lambda name, *rest: {"alpaca": account, "ibkr": market}[name]
    try:
        broker = daemon.BROKER = daemon.Broker(cfg)
    finally:
        backends.load = real

    async def answer(contract):
        class Asked:
            async def json(self):
                return {"contract": contract}
        got = await daemon.tradable(Asked())
        return got if isinstance(got, dict) else got.status_code

    [row] = await broker.call("trader", "quote", {"contracts": [{"symbol": "NLST"}]})
    iid = row["contract"]["instrument_id"]
    check("a stock quoted at one and not traded at the other is told by the account's",
          await answer({"instrument_id": iid}) == {"tradable": False} and len(market.asked) == 1, (market.asked, read))
    check("by IBKR's con_id too", await answer({"con_id": 41, "symbol": "NLST"}) == {"tradable": False})
    rows["NLST"] = {**rows["NLST"], "tradable": True}
    check("and no longer once Alpaca trades it", await answer({"instrument_id": iid}) == {"tradable": True})
    read.clear()
    check("one it trades is answered from the row kept", await answer({"instrument_id": iid}) == {"tradable": True}
          and not read, read)
    check("one Alpaca does not list is an error, not an answer", await answer({"symbol": "NONE"}) == 422)
    broker.backend = market
    check("a backend that cannot say leaves it unknown", await answer({"instrument_id": iid}) == {"tradable": None})


def main():
    asyncio.run(routing())
    asyncio.run(rules())
    held_for_the_open()
    replaced_in_a_moment()
    every_fill_is_pushed()
    asyncio.run(whether_the_account_can_trade_it())
    print("FAILED: " + ", ".join(FAILED) if FAILED else "all passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
