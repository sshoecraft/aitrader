"""What every report for the owner shares: its config file, read-only access
to an instance's databases, time and money formatting, and the mail.

A report answers a question about one trader's market (/src/smallcaps's movers
report, /src/futures's futures report) and belongs with that trader; this
module is the part any report uses, so it stays in the base.

Configuration: ~/.config/aitrader/report.toml

    [mail]
    address      = "you@yahoo.com"          # sent from and to this address
    app_password = "..."                    # Yahoo refuses a script the account password
    smtp         = "smtp.mail.yahoo.com:465" # SMTP over SSL (the default)

(A report may keep its own sections there too: the movers report's [alpaca].)
"""

import os
import smtplib
import sqlite3
import ssl
import tomllib
from datetime import datetime, timezone
from email.message import EmailMessage

from aitrader.config import CONFIG_DIR

REPORT_CONFIG = os.path.join(CONFIG_DIR, "report.toml")


class ReportError(Exception):
    pass


def load_report_config(path=REPORT_CONFIG):
    if not os.path.exists(path):
        raise ReportError(f"{path} is missing: it holds the report's keys and the mail account")
    with open(path, "rb") as f:
        return tomllib.load(f)


def readonly(path):
    """An instance database opened read-only: a report changes nothing."""
    if not os.path.exists(path):
        raise ReportError(f"{path} does not exist")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def iso(t):
    return t.astimezone(timezone.utc).isoformat()


def parse(ts):
    return datetime.fromisoformat(ts) if ts else None


def clock(t, tz):
    return t.astimezone(tz).strftime("%H:%M") if t else "—"


def money(x):
    return f"{'+' if x > 0 else '−' if x < 0 else ''}${abs(x):,.0f}"


def mail(subject, text, page):
    """The report as an HTML email with a plain-text part, from and to the
    [mail] address."""
    cfg = load_report_config().get("mail") or {}
    if not cfg.get("address") or not cfg.get("app_password"):
        raise ReportError(f"{REPORT_CONFIG}: [mail] needs address and app_password")
    host, _, port = str(cfg.get("smtp") or "smtp.mail.yahoo.com:465").rpartition(":")
    msg = EmailMessage()
    msg["From"] = msg["To"] = cfg["address"]
    msg["Subject"] = subject
    msg.set_content(text)
    msg.add_alternative(page, subtype="html")
    with smtplib.SMTP_SSL(host, int(port), context=ssl.create_default_context(), timeout=30) as s:
        s.login(cfg["address"], cfg["app_password"])
        s.send_message(msg)
    print(f"mailed to {cfg['address']}")
