"""TradeStation's OAuth for the broker daemon, and the one-time login.

TradeStation's WebAPI v3 signs in through Auth0 (signin.tradestation.com)
with the authorization-code flow only: no client-credentials or password
grant, so a server needs one interactive browser login. What that login
yields is kept and reused:

  access token    20 minutes; refreshed shortly before it expires
  refresh token   by default never expires and is not rotated; if the API
                  key is set to rotating tokens, each refresh returns a new
                  one (24-hour absolute lifetime) and it is saved at once

The API key and secret are in ~/.config/aitrader/secrets.toml:

    [tradestation]
    client_id     = "..."
    client_secret = "..."

secrets.toml is mounted into the broker only. broker.toml, which the trader
also reads, holds no secret.

The tokens are kept in <broker state_dir>/tradestation/tokens.json (mode
600), written atomically: a rotated refresh token that was used but not saved
would leave the daemon unable to sign in again.

Login, run once by hand (the browser can be on any machine):

    aitrader-tradestation-login

prints the sign-in URL. TradeStation sends the browser to
http://localhost:<port>/?code=...; on a machine where nothing listens there
the page fails to load, and the address bar holds the code. Paste that whole
address back into the prompt.
"""

import json
import os
import secrets as tokens_random
import sys
import threading
import time
import tomllib
import urllib.parse

import requests

from aitrader.broker import BrokerError

AUTHORIZE_URL = "https://signin.tradestation.com/authorize"
TOKEN_URL = "https://signin.tradestation.com/oauth/token"
AUDIENCE = "https://api.tradestation.com"
# offline_access is what returns a refresh token; Matrix is market depth.
SCOPES = "openid offline_access profile MarketData ReadAccount Trade OptionSpreads Matrix"
# One of the callback URLs every API key allows by default.
REDIRECT_URI = "http://localhost:3000"
SECRETS_PATH = os.path.expanduser("~/.config/aitrader/secrets.toml")
# Refresh this long before the access token expires.
REFRESH_EARLY_SEC = 120


def load_keys(path=SECRETS_PATH):
    """(client_id, client_secret) from secrets.toml [tradestation]."""
    try:
        with open(path, "rb") as f:
            section = tomllib.load(f).get("tradestation") or {}
    except FileNotFoundError:
        raise BrokerError(f"{path} is missing: it needs [tradestation] client_id and client_secret")
    cid, secret = section.get("client_id"), section.get("client_secret")
    if not cid or not secret:
        raise BrokerError(f"{path} [tradestation] needs client_id and client_secret")
    return str(cid), str(secret)


class Tokens:
    """The access and refresh tokens, refreshed under a lock: the recorder
    and the trader call at the same time, and two refreshes of a rotating
    token would leave one of them holding a token already spent."""

    def __init__(self, state_dir, client_id, client_secret):
        self.path = os.path.join(state_dir, "tokens.json")
        self.client_id = client_id
        self.client_secret = client_secret
        self.lock = threading.Lock()
        self.data = {}
        if os.path.exists(self.path):
            with open(self.path) as f:
                self.data = json.load(f)

    def save(self):
        tmp = f"{self.path}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f)
        os.replace(tmp, self.path)

    def take(self, reply):
        """Keep a token endpoint reply. A refresh reply carries no
        refresh_token unless the key rotates them; the old one stays."""
        self.data["access_token"] = reply["access_token"]
        self.data["expires_at"] = time.time() + float(reply.get("expires_in") or 1200)
        if reply.get("refresh_token"):
            self.data["refresh_token"] = reply["refresh_token"]
        self.data["scope"] = reply.get("scope") or self.data.get("scope")
        self.save()

    def access_token(self):
        with self.lock:
            if self.data.get("access_token") and time.time() < self.data.get("expires_at", 0) - REFRESH_EARLY_SEC:
                return self.data["access_token"]
            refresh = self.data.get("refresh_token")
            if not refresh:
                raise BrokerError("TradeStation is not signed in: run aitrader-tradestation-login")
            resp = requests.post(TOKEN_URL, timeout=30, data={
                "grant_type": "refresh_token", "client_id": self.client_id,
                "client_secret": self.client_secret, "refresh_token": refresh})
            if resp.status_code != 200:
                raise BrokerError(f"TradeStation refused the token refresh ({resp.status_code}): {resp.text[:300]}; "
                                  "if the refresh token was revoked, run aitrader-tradestation-login")
            self.take(resp.json())
            return self.data["access_token"]


def authorize_url(client_id, state):
    return AUTHORIZE_URL + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT_URI,
        "audience": AUDIENCE, "scope": SCOPES, "state": state, "prompt": "login"})


def code_from(pasted, state):
    """The authorization code from the address the browser was sent to."""
    query = urllib.parse.parse_qs(urllib.parse.urlparse(pasted.strip()).query)
    if "error" in query:
        raise SystemExit(f"TradeStation refused the sign-in: {query['error'][0]} "
                         f"{(query.get('error_description') or [''])[0]}")
    if (query.get("state") or [""])[0] != state:
        raise SystemExit("that address belongs to a different sign-in (state does not match); run the login again")
    code = (query.get("code") or [""])[0]
    if not code:
        raise SystemExit("no code= in that address; paste the whole address the browser ended on")
    return code


def main():
    from aitrader.broker import config
    cfg = config.load()
    state_dir = os.path.join(cfg["broker"]["state_dir"], "tradestation")
    os.makedirs(state_dir, exist_ok=True)
    client_id, client_secret = load_keys()
    state = tokens_random.token_urlsafe(24)
    print("1. Open this address in a browser and sign in to TradeStation:\n")
    print(authorize_url(client_id, state))
    print("\n2. The browser then goes to http://localhost:3000/?code=... . If that page")
    print("   does not load, that is expected: copy the whole address from the address bar.\n")
    pasted = input("Paste the address here: ")
    code = code_from(pasted, state)
    resp = requests.post(TOKEN_URL, timeout=30, data={
        "grant_type": "authorization_code", "client_id": client_id, "client_secret": client_secret,
        "code": code, "redirect_uri": REDIRECT_URI})
    if resp.status_code != 200:
        raise SystemExit(f"TradeStation refused the code ({resp.status_code}): {resp.text[:500]}")
    reply = resp.json()
    if not reply.get("refresh_token"):
        raise SystemExit("TradeStation returned no refresh token (offline_access not granted); "
                         "the daemon could not stay signed in")
    tokens = Tokens(state_dir, client_id, client_secret)
    tokens.take(reply)
    print(f"Signed in. Tokens saved to {tokens.path}; restart aitrader-broker to use them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
