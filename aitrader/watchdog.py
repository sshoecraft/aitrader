"""aitrader-watchdog — texts and emails the owner when the stack stops working.

PURE INFRASTRUCTURE, and outside the trader entirely: it reads the broker
daemon's /health and the dashboard API's /health, decides nothing about the
account, and nothing it finds reaches the trader.

Why it exists. On 2026-11-02 the live IB Gateway's JVM ran out of heap and
stopped answering. The broker daemon still called its connections healthy
(the sockets were open), and the account summary kept "updating" from
ib_async's cache, so the dashboard showed a balance two days old while every
read of positions, orders and fills timed out. Nothing told the owner; a
$4,000 deposit that never appeared is how it was found.

What it checks, every watch_every seconds:
  - the broker daemon answers /health;
  - every backend connection reports healthy;
  - the recorder's last full read of account, positions and orders
    (`live_at`, retried every 30 s) is younger than watch_stale_after. This
    is the check that catches a hung Gateway; nothing else did;
  - the dashboard API answers /health;
  - where broker.toml has a [control] table: the control plane answers
    /health, its thread is alive, and it has the broker's stream.
A problem is sent once it has lasted watch_grace seconds, so a Gateway's
nightly restart is not an alert. It is sent again every watch_repeat seconds
while it lasts, and once more when it clears. Nothing else is ever sent —
no start message, no status: a text from this means act now. The open alerts
are kept in <state_dir>/watchdog.json, so a restart re-sends nothing.

Delivery is plain SMTP to alert_smtp (on clyde, its postfix on 127.0.0.1:25,
which relays through Gmail), one message to every address in alert_to: a
carrier's email-to-text address (T-Mobile: <number>@tmomail.net) and an
inbox. A send that fails is logged and tried again on the next check.

settings.toml:
    alert_to = ["<number>@tmomail.net", "<you>@gmail.com"]
    # alert_smtp = "127.0.0.1:25"
    # alert_from = ""             # "" -> aitrader@<hostname>
    # watch_every = 60
    # watch_stale_after = 180
    # watch_grace = 60
    # watch_repeat = 1800

Run: aitrader-watchdog
"""

__version__ = "1.0.0"

import json
import logging
import os
import smtplib
import socket
import time
import urllib.request
from email.message import EmailMessage

from aitrader.broker import BrokerError, client
from aitrader.config import settings
from aitrader.control import ControlError
from aitrader.control import client as control_client
from aitrader.control import config as control_config
from aitrader.timeutil import utcnow, parse_iso

log = logging.getLogger("aitrader.watchdog")


def ago(seconds):
    """A duration as a text-message-short string: 7m, 3h05m, 2d13h."""
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h{minutes:02d}m"
    days, hours = divmod(hours, 24)
    return f"{days}d{hours}h"


def stamp(dt):
    """A moment on the host's wall clock, e.g. 'Nov 02 21:09 CST'."""
    return dt.astimezone().strftime("%b %d %H:%M %Z")


def api_health_url(s):
    """The dashboard API's /health. The port the API actually bound (portd
    may allocate one) is in api_port_file; the configured api_port otherwise."""
    try:
        with open(s.api_port_file) as f:
            port = int(f.read().strip())
    except (OSError, ValueError):
        port = s.api_port
    return f"http://127.0.0.1:{port}/health"


def problems(s, started):
    """What is wrong right now, as ({key: text}, checked). `checked` names the
    kinds of key this pass could judge: with the daemon unreachable, nothing
    is known about its connections or recorder, and their alerts must not
    read as cleared."""
    found = {}
    checked = {"broker", "api"}
    try:
        h = client.health(timeout=15)
    except BrokerError as exc:
        found["broker"] = f"broker daemon not answering: {exc}"
        h = None
    if h is not None:
        checked |= {"connection", "recorder"}
        backend = (h.get("backend") or "broker").upper()
        for role, c in (h.get("connections") or {}).items():
            if not c.get("healthy"):
                found[f"connection:{role}"] = (f"{backend} connection '{role}' down: "
                                               f"{c.get('error') or 'not connected'}")
        rec = h.get("recorder") or {}
        last = parse_iso(rec["live_at"]) if rec.get("live_at") else None
        age = (utcnow() - (last or started)).total_seconds()
        if age > s.get("watch_stale_after"):
            since = (f"last good read {stamp(last)}, {ago(age)} ago" if last
                     else f"no good read in {ago(age)}")
            found["recorder"] = f"{backend} not answering: {since}. {rec.get('error') or ''}".strip()
    try:
        with urllib.request.urlopen(api_health_url(s), timeout=15) as resp:
            resp.read()
    except OSError as exc:
        found["api"] = f"dashboard API not answering: {getattr(exc, 'reason', exc)}"
    # The control plane, where this instance runs one (broker.toml [control]).
    # Down, it executes no task: entries do not fire and nothing it holds
    # (targets, trails, timed closes) is sent. Only orders resting at the
    # broker still work.
    try:
        control = control_config.load()["control"]
    except (OSError, ValueError) as exc:
        control = None
        log.warning("control plane settings unreadable: %s", exc)
    if control is not None:
        checked.add("control")
        try:
            ch = control_client.health(url=control_config.base_url(control), timeout=15)
            if not ch.get("thread_alive"):
                found["control"] = "control plane: its thread has stopped; no task is being executed"
            elif ch.get("broker_stream") != "up":
                if h is None:
                    # The daemon itself is down and already reported: whether
                    # the control plane would have its stream cannot be judged,
                    # and an open alert about it must not read as cleared.
                    checked.discard("control")
                else:
                    found["control"] = (f"control plane cannot read the broker's stream "
                                        f"({ch.get('broker_stream_error')}); {ch.get('open_tasks')} open "
                                        f"tasks are not being executed")
        except ControlError as exc:
            found["control"] = f"control plane not answering: {exc}"
    return found, checked


def send(s, subject, body):
    """One message to every alert_to address. True once the SMTP server has
    taken it."""
    host, _, port = s.get("alert_smtp").rpartition(":")
    msg = EmailMessage()
    msg["From"] = s.get("alert_from") or f"aitrader@{socket.gethostname()}"
    msg["To"] = ", ".join(s.get("alert_to"))
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, int(port), timeout=30) as smtp:
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        log.error("not sent (%s): %s: %s", exc, subject, body)
        print(f"not sent ({exc}): {subject}: {body}", flush=True)
        return False
    log.warning("sent: %s: %s", subject, body)
    print(f"sent: {subject}: {body}", flush=True)
    return True


def load(path):
    """The open alerts as the last run left them, or none."""
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"active": {}, "cleared": []}


def save(path, state):
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(state, f)
        os.replace(tmp, path)
    except OSError as exc:
        log.error("could not save %s: %s", path, exc)


def run():
    s = settings()
    if not s.get("alert_to"):
        raise SystemExit("aitrader-watchdog: alert_to in settings.toml is empty: there is no one to tell")
    host = socket.gethostname()
    every, grace, repeat = s.get("watch_every"), s.get("watch_grace"), s.get("watch_repeat")
    started = utcnow()
    # The open alerts survive a restart, so restarting the watchdog never
    # re-sends a problem the owner was already told about. Nothing is sent
    # for the start itself: every message is one the owner must act on.
    path = os.path.join(s.state_dir, "watchdog.json")
    state = load(path)
    # key -> {"since": epoch first seen, "sent": epoch last sent or None, "text": ...}
    active = state["active"]
    cleared = state["cleared"]
    while True:
        found, checked = problems(s, started)
        now = time.time()
        for key in list(active):
            if key not in found and key.split(":")[0] in checked:
                if active[key]["sent"] is not None:
                    cleared.append(active[key]["text"])
                del active[key]
        due = []
        for key, text in found.items():
            a = active.setdefault(key, {"since": now, "sent": None})
            a["text"] = text
            if now - a["since"] >= grace and (a["sent"] is None or now - a["sent"] >= repeat):
                due.append(key)
        if due and send(s, f"aitrader ALERT on {host}", "\n".join(active[k]["text"] for k in due)):
            for key in due:
                active[key]["sent"] = now
        if cleared and send(s, f"aitrader OK on {host}", "Cleared: " + "\n".join(cleared)):
            cleared.clear()
        save(path, state)
        time.sleep(every)


def main():
    from aitrader.logsetup import setup as setup_logging
    setup_logging("watchdog")
    run()


if __name__ == "__main__":
    main()
