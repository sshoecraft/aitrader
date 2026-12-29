"""What is known of one instrument, from the broker daemon's ticks.

Every fact is a value the market published or plain arithmetic on one:

  last, bid, ask     the tick's
  spread             ask - bid
  volume             the session's traded volume, as the feed counts it
  volume_<N>s        volume now minus volume N seconds ago, to the tick
  vwap               the broker's own VWAP for the day, where its feed carries
                     one (IBKR does; Ironbeam does not)
  high, low          the session's, as the feed publishes them
  premarket_high,    the highest and lowest trade before the regular session
  premarket_low      opened: today's 1-minute bars up to the open, and every
                     tick since the subscription began

A fact that is not known has a reason and no value. It is never guessed, and
never the last value seen before the feed was lost: read() answers (None,
why) and the condition that asked cannot be evaluated.

A quiet contract is not a stale one. What makes an instrument unreadable is
the daemon saying so (a tick_error, a connection down, the stream gone), a
halt, or delayed data. A control plane acting on a 15-minute-old price would
be sending the trader's order on a market that no longer exists.
"""

from collections import deque

from aitrader.control.conditions import MAX_WINDOW_SEC
from aitrader.control.tasks import et


class Book:
    """One instrument's facts."""

    def __init__(self, instrument_id):
        self.instrument_id = instrument_id
        self.tick = {}
        self.at = None                  # the daemon's clock at the last tick
        self.unreadable = "no quote yet"
        # (daemon clock, session volume) at every change of the volume, kept
        # for as long as the longest window a task reads of this instrument.
        self.volumes = deque()
        self.horizon = 0
        # {"high", "low", "until"}: the premarket range and the regular open
        # (epoch) that ends it; None until today's bars have been read.
        self.premarket = None
        self.premarket_why = "not read yet"
        self.seeding = False            # today's bars are being read for it

    def on_tick(self, event):
        """One `tick` event of the daemon's stream."""
        self.tick.update({k: v for k, v in event.items() if k not in ("kind", "instrument_id", "received")})
        self.at = event.get("received")
        data = str(self.tick.get("data") or "live")
        if self.tick.get("halted"):
            self.unreadable = "halted"
        elif data != "live":
            # delayed, delayed-frozen, frozen: IBKR's names for a quote that
            # is not the market's now. A feed that names no kind is live.
            self.unreadable = f"the broker is sending {data} data for it"
        else:
            self.unreadable = None
        volume = self.tick.get("volume")
        if volume is not None and self.at is not None:
            # Every change is kept, a step backwards too. IBKR's count does
            # step back now and then by a round lot (two of its tick types
            # disagreeing: 420,187 then 420,019 on SPRC, 2026-11-27), and it
            # restarts with a new session; read() answers for both.
            if not self.volumes or volume != self.volumes[-1][1]:
                self.volumes.append((self.at, volume))
            # Keep the one sample at or before the window's far edge: it is
            # the volume "N seconds ago".
            edge = self.at - self.horizon
            while len(self.volumes) > 1 and self.volumes[1][0] <= edge:
                self.volumes.popleft()
        last = self.tick.get("last")
        if last is not None and self.premarket is not None and self.at is not None \
                and self.at < self.premarket["until"] and "last" in event:
            self.premarket["high"] = last if self.premarket["high"] is None else max(self.premarket["high"], last)
            self.premarket["low"] = last if self.premarket["low"] is None else min(self.premarket["low"], last)

    def need_window(self, seconds):
        """A task reads volume over this many seconds of this instrument:
        keep at least that much."""
        self.horizon = max(self.horizon, min(int(seconds), MAX_WINDOW_SEC))

    def lose(self, why):
        """The feed for this instrument is gone or wrong. Nothing of it is
        readable until a tick arrives again."""
        self.unreadable = why

    def seed_premarket(self, high, low, until):
        """The premarket range from today's bars, and when the regular
        session opens. Ticks before then extend it."""
        self.premarket = {"high": high, "low": low, "until": until}

    def no_premarket(self, why):
        self.premarket = None
        self.premarket_why = why

    def read(self, fact, window=None, now=None):
        """(value, None), or (None, why it is not known)."""
        if self.unreadable:
            return None, self.unreadable
        t = self.tick
        if fact in ("last", "bid", "ask", "volume", "vwap", "high", "low"):
            value = t.get(fact)
            if value is None:
                if fact == "vwap":
                    return None, "this broker's feed carries no VWAP"
                return None, f"the feed has sent no {fact}"
            return value, None
        if fact == "spread":
            if t.get("bid") is None or t.get("ask") is None:
                return None, "the feed has sent no bid and ask"
            return round(t["ask"] - t["bid"], 10), None
        if fact == "volume_window":
            if not self.volumes or now is None:
                return None, "the feed has sent no volume"
            if window > self.horizon:
                return None, f"no task asked for {window} s of this contract's volume to be kept"
            cutoff = now - window
            if self.volumes[0][0] > cutoff:
                # When the history begins, not how long it is: the plane tells
                # the trader a reason again when its text changes, and a
                # running count would change it every second.
                return None, f"volume seen only since {et(self.volumes[0][0])}, {window} s needed"
            then = next(v for at, v in reversed(self.volumes) if at <= cutoff)
            traded = self.volumes[-1][1] - then
            if traded < 0:
                return None, "the feed's volume count went backwards inside the window"
            return traded, None
        if fact in ("premarket_high", "premarket_low"):
            if self.premarket is None:
                return None, f"the premarket range is not known: {self.premarket_why}"
            value = self.premarket["high" if fact == "premarket_high" else "low"]
            if value is None:
                return None, "nothing traded before the regular session opened"
            return value, None
        return None, f"{fact} is not a fact"

    def snapshot(self):
        """What a report records of this instrument at one moment."""
        if self.unreadable:
            return {"unreadable": self.unreadable}
        keep = ("bid", "ask", "last", "volume", "vwap")
        return {k: self.tick[k] for k in keep if self.tick.get(k) is not None}


def premarket_range(bars, session_open, regular_open):
    """(high, low) of the bars whose time lies in [session_open,
    regular_open); (None, None) when there are none. Times are epoch
    seconds; a bar is the daemon's {"time", "high", "low"}."""
    highs, lows = [], []
    for b in bars:
        at = b.get("epoch")
        if at is None or not session_open <= at < regular_open:
            continue
        if b.get("high") is not None:
            highs.append(b["high"])
        if b.get("low") is not None:
            lows.append(b["low"])
    return (max(highs) if highs else None, min(lows) if lows else None)
