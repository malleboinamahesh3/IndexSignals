"""Minimal Kite Connect v3 REST client (no extra package needed): profile, LTP, quotes, historical candles, instruments,
and order calls (place / modify / cancel / order book / positions) used only by autotrade.py."""
import csv
import hashlib
import io
import threading
import time
from datetime import datetime

import socket

import requests
import urllib3.util.connection as _u3

# Kite checks the static IP of every order. This PC also has an IPv6 address (it changes); if a request went out over IPv6
# it would not match the whitelisted IPv4 and the order would be rejected - so all requests from this app use IPv4.
_u3.allowed_gai_family = lambda: socket.AF_INET

BASE = "https://api.kite.trade"


class KiteError(Exception):
    def __init__(self, status, error_type, message):
        super().__init__(f"Kite {status} {error_type}: {message}")
        self.status, self.error_type, self.message = status, error_type, message

    @property
    def is_token_error(self):
        return self.error_type == "TokenException" or self.status == 403


class KiteClient:
    def __init__(self, api_key, access_token=None, timeout=10):
        self.api_key = api_key
        self.access_token = access_token
        self.timeout = timeout
        self.http = requests.Session()
        self._hist_lock = threading.Lock()
        self._hist_last = 0.0
        self.tokens = {}            # 'NFO:NIFTY26D0825700PE' -> instrument token (from price replies; used by the live stream)

    # ---------- plumbing
    def _headers(self):
        h = {"X-Kite-Version": "3"}
        if self.access_token:
            h["Authorization"] = f"token {self.api_key}:{self.access_token}"
        return h

    def _get(self, path, params=None, raw=False, retries=3):
        last = None
        for attempt in range(retries):
            try:
                r = self.http.get(f"{BASE}/{path}", params=params, headers=self._headers(), timeout=self.timeout)
            except requests.RequestException as ex:      # network hiccup -> retry
                last = ex; time.sleep(1 + attempt); continue
            if r.status_code == 429:                      # rate limited -> back off
                time.sleep(1 + attempt); continue
            if raw and r.ok:
                return r.text
            try:
                body = r.json()
            except ValueError:
                raise KiteError(r.status_code, "BadResponse", r.text[:200])
            if r.ok and body.get("status") == "success":
                return body["data"]
            raise KiteError(r.status_code, body.get("error_type", "Error"), body.get("message", ""))
        raise KiteError(0, "NetworkException", str(last))

    # ---------- session
    def generate_session(self, request_token, api_secret):
        checksum = hashlib.sha256((self.api_key + request_token + api_secret).encode()).hexdigest()
        r = self.http.post(f"{BASE}/session/token", data={"api_key": self.api_key, "request_token": request_token, "checksum": checksum},
                           headers={"X-Kite-Version": "3"}, timeout=self.timeout)
        body = r.json()
        if not (r.ok and body.get("status") == "success"):
            raise KiteError(r.status_code, body.get("error_type", "Error"), body.get("message", ""))
        self.access_token = body["data"]["access_token"]
        return body["data"]

    def profile(self):
        return self._get("user/profile")

    # ---------- market data
    def ltp(self, instruments):
        """instruments: list like ['NSE:NIFTY 50', 'BSE:SENSEX'] -> {name: last_price}"""
        data = self._get("quote/ltp", params=[("i", i) for i in instruments])
        for k, v in data.items():
            if v.get("instrument_token"): self.tokens[k] = v["instrument_token"]
        return {k: v["last_price"] for k, v in data.items()}

    def quote(self, instruments):
        """Full quotes (bid/ask depth, OI) - used for option prices."""
        data = self._get("quote", params=[("i", i) for i in instruments])
        for k, v in (data or {}).items():
            if isinstance(v, dict) and v.get("instrument_token"): self.tokens[k] = v["instrument_token"]
        return data

    def historical(self, token, interval, start, end, oi=False):
        """Candles [(datetime, o, h, l, c, v)]; interval 'minute', '5minute', 'day' ... Kite allows ~3 calls/sec."""
        with self._hist_lock:
            wait = 0.35 - (time.time() - self._hist_last)
            if wait > 0: time.sleep(wait)
            self._hist_last = time.time()
        fmt = "%Y-%m-%d %H:%M:%S"
        data = self._get(f"instruments/historical/{token}/{interval}",
                         params={"from": start.strftime(fmt), "to": end.strftime(fmt), "oi": int(oi)})
        out = []
        for row in data.get("candles", []):
            ts = datetime.strptime(row[0][:19], "%Y-%m-%dT%H:%M:%S")
            out.append((ts, float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5]) if len(row) > 5 else 0.0))
        return out

    def instruments(self, exchange):
        text = self._get(f"instruments/{exchange}", raw=True)
        return list(csv.DictReader(io.StringIO(text)))

    # ---------- orders (used only by autotrade.py). No automatic retry: a repeated POST could place a second order.
    def _send(self, method, path, data=None):
        try:
            r = self.http.request(method, f"{BASE}/{path}", data=data, headers=self._headers(), timeout=self.timeout)
        except requests.RequestException as ex:
            raise KiteError(0, "NetworkException", str(ex))
        try:
            body = r.json()
        except ValueError:
            raise KiteError(r.status_code, "BadResponse", r.text[:200])
        if r.ok and body.get("status") == "success":
            return body["data"]
        raise KiteError(r.status_code, body.get("error_type", "Error"), body.get("message", ""))

    def place_order(self, variety="regular", **params):
        return self._send("POST", f"orders/{variety}", {k: v for k, v in params.items() if v is not None})["order_id"]

    def modify_order(self, order_id, variety="regular", **params):
        return self._send("PUT", f"orders/{variety}/{order_id}", {k: v for k, v in params.items() if v is not None})["order_id"]

    def cancel_order(self, order_id, variety="regular"):
        return self._send("DELETE", f"orders/{variety}/{order_id}")["order_id"]

    def orders(self):
        return self._get("orders")

    def positions(self):
        return self._get("portfolio/positions")

    def margins(self, segment="equity"):
        return self._get(f"user/margins/{segment}")
