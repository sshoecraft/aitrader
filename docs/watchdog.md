# aitrader-watchdog

`aitrader/watchdog.py`, run as `aitrader-watchdog`. It tells the owner, by
text message and email, when the stack stops answering. It is infrastructure
outside the trader. It reads two `/health` endpoints, decides nothing about
the account, and nothing it finds reaches the trader. So it cannot tell the
trader which account it is on, and it changes nothing the trader does.

## Why it exists

A hung IB Gateway looks healthy from every place the stack used to look:

- **The broker daemon's `/health`** reports a connection `healthy` while its
  socket is open. A Gateway JVM thrashing in GC keeps the socket open and
  answers nothing.
- **The account summary keeps updating.** ib_async's `accountSummaryAsync`
  sends a request only when its cache is empty; after that it returns the
  cache, which only IBKR's subscription updates. The recorder re-records
  that cache every 30 s with a fresh time, so the dashboard shows an old
  balance as current.

Both happened on 2026-11-02 to the live Gateway, for two days. That is why
the watchdog judges the recorder's **`live_at`**: the time of the last pass
in which account, positions **and** orders all came back. A hung Gateway
cannot fake that.

## What it checks

Every `watch_every` seconds:

| key | problem when |
|---|---|
| `broker` | the daemon's `/health` does not answer |
| `connection:<role>` | a backend connection reports not healthy (Gateway down, logged out) |
| `recorder` | `live_at` is older than `watch_stale_after` (or missing that long after start) |
| `api` | the dashboard API's `/health` does not answer |
| `control` | only where `broker.toml` has a `[control]` table: the control plane's `/health` does not answer, its thread has stopped, or it has lost the broker's stream while the daemon itself answers. Down, it executes no task: entries do not fire, and targets, trails and timed closes are not sent. Only orders resting at the broker still work |

The recorder retries a live read every 30 s, so a 180 s threshold means
several failed reads in a row.

When the daemon can't be reached, its connections and recorder can't be
judged. Their open alerts stay open instead of reading as cleared.

## When it sends

- A problem must last `watch_grace` seconds before it is sent, so a
  Gateway's nightly restart (seconds long) is not an alert.
- While it lasts, it is sent again every `watch_repeat` seconds.
- When it clears, one "OK" message names what cleared.
- Nothing else is ever sent: no start message, no status. A text that beeps
  must mean "act now". A routine message trains the owner to ignore the one
  that matters, and the owner said so the first time it beeped.
- The open alerts are kept in `<state_dir>/watchdog.json`, so restarting the
  watchdog re-sends nothing the owner was already told. A problem that
  cleared while the watchdog was down is reported cleared on its first pass.
- A send that the SMTP server refuses or never takes is logged and tried
  again on the next check. Nothing is dropped as if it had been sent.

Messages are short, because the carrier's email-to-text turns them into SMS.

## Delivery

Plain SMTP to `alert_smtp`, one message to every address in `alert_to`. On
clyde that is postfix on `127.0.0.1:25`, which relays through
`smtp.gmail.com:587`. The watchdog container is on the host network, so it
reaches it as a host process would.

Carrier email-to-text gateways are being shut down:

- AT&T's ended in June 2025.
- Verizon's ends by 2027-03-31.
- T-Mobile's (`<number>@tmomail.net`) delivered a test on 2026-11-04.

`alert_to` therefore always carries an inbox beside the text address. If the
carrier gateway goes, the email still arrives. The replacement is an SMS
API, which needs only a different `send()`.

## What it does not cover

- **The host itself.** If clyde, Docker or postfix is down, nothing on clyde
  can say so. That needs a dead man's switch somewhere else.
- **The trader's own liveness.** A trader session that is wedged but whose
  broker is fine is not detected here.

## Settings (`settings.toml`)

| key | default | meaning |
|---|---|---|
| `alert_to` | `[]` | addresses to tell; empty and the watchdog will not start |
| `alert_smtp` | `127.0.0.1:25` | SMTP server, `host:port` |
| `alert_from` | `""` | sender; empty means `aitrader@<hostname>` |
| `watch_every` | 60 | seconds between checks |
| `watch_stale_after` | 180 | `live_at` age that counts as not answering |
| `watch_grace` | 60 | how long a problem lasts before it is sent |
| `watch_repeat` | 1800 | resend interval while it lasts |
