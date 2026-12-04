"""Kite live price stream (WebSocket) - standard library only, nothing to install.

Kite pushes prices (about once a second per instrument) and order updates (postbacks) over one connection:
wss://ws.kite.trade?api_key=...&access_token=...   (max 3 connections per API key, 3000 instruments each; we use ~20)

Binary frames: [int16 packet count] then per packet [int16 length][packet]. Big-endian. Packet sizes:
  8 = LTP, 28/32 = index (ltp, high, low, open, close, change [, exchange time]), 44 = quote, 184 = full (with 5-level depth).
Text frames: JSON, {"type": "order", "data": {...}} for order updates, "error"/"message" for notices.
Ported from TradeAlerts (Kite/KiteTicker.cs, Kite/TickParser.cs): auto-reconnect with back-off, re-subscribe, 15 s watchdog.

Modes (settings "ticker": {"mode": ...}):
  off      - not started
  compare  - runs next to the normal price calls; the app still uses the normal prices; it measures the difference
  on       - the app uses streamed prices when fresh (< 3 s old), falls back to the normal calls otherwise; a fast loop
             manages real orders every ~0.5 s and immediately on an order update
"""
import base64
import json
import os
import socket
import ssl
import struct
import threading
import time
from urllib.parse import urlparse, quote


# ---------------------------------------------------------------------------------------------- minimal WebSocket client
class WSClosed(Exception):
    pass


class WebSocket:
    """RFC 6455 client: text/binary frames, ping/pong, close. Enough for Kite; also ws:// for tests."""

    def __init__(self, url, timeout=10):
        u = urlparse(url)
        self.secure = u.scheme == "wss"
        port = u.port or (443 if self.secure else 80)
        raw = socket.create_connection((u.hostname, port), timeout=timeout)
        if self.secure:
            raw = ssl.create_default_context().wrap_socket(raw, server_hostname=u.hostname)
        self.sock = raw
        self._buf = b""
        self._send_lock = threading.Lock()
        key = base64.b64encode(os.urandom(16)).decode()
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        req = (f"GET {path} HTTP/1.1\r\nHost: {u.hostname}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: IndexSignals\r\n\r\n")
        self.sock.sendall(req.encode())
        head = self._read_until(b"\r\n\r\n")
        status = head.split(b"\r\n", 1)[0].decode(errors="replace")
        if " 101 " not in status + " ":
            raise ConnectionError(f"WebSocket upgrade refused: {status}")

    def _read_until(self, marker):
        while marker not in self._buf:
            chunk = self.sock.recv(4096)
            if not chunk: raise WSClosed("closed during handshake")
            self._buf += chunk
        head, self._buf = self._buf.split(marker, 1)
        return head

    def _read(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk: raise WSClosed("connection closed")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def settimeout(self, t): self.sock.settimeout(t)

    def send(self, data, opcode=1):
        if isinstance(data, str): data = data.encode()
        n = len(data); mask = os.urandom(4)
        if n < 126: hdr = struct.pack("!BB", 0x80 | opcode, 0x80 | n)
        elif n < 65536: hdr = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        else: hdr = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, n)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        with self._send_lock:
            self.sock.sendall(hdr + mask + masked)

    def recv(self):
        """Next complete message: (opcode, bytes). opcode 1 text, 2 binary. Answers pings; raises WSClosed on close."""
        parts, first_op = [], None
        while True:
            b1, b2 = self._read(2)
            fin, op = b1 & 0x80, b1 & 0x0F
            n = b2 & 0x7F
            if n == 126: n = struct.unpack("!H", self._read(2))[0]
            elif n == 127: n = struct.unpack("!Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(n)
            if mask: data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 8:
                raise WSClosed(f"closed by server {struct.unpack('!H', data[:2])[0] if len(data) >= 2 else ''} {data[2:].decode(errors='replace')}")
            if op == 9: self.send(data, opcode=10); continue
            if op == 10: continue
            if op != 0: first_op = op
            parts.append(data)
            if fin: return first_op, b"".join(parts)

    def close(self):
        try: self.send(b"\x03\xe8", opcode=8)
        except Exception: pass
        try: self.sock.close()
        except Exception: pass


# ---------------------------------------------------------------------------------------------- Kite binary packets
def parse_ticks(frame, received):
    """Kite binary frame -> list of dicts {token, ltp, bid, ask, ts (exchange epoch or None), received}."""
    out = []
    if len(frame) < 4: return out                         # 1-byte heartbeat
    count = struct.unpack_from(">H", frame, 0)[0]; off = 2
    for _ in range(count):
        if off + 2 > len(frame): break
        ln = struct.unpack_from(">H", frame, off)[0]; off += 2
        if ln <= 0 or off + ln > len(frame): break
        p = frame[off:off + ln]; off += ln
        if len(p) < 8: continue
        token = struct.unpack_from(">I", p, 0)[0]
        div = {3: 10_000_000.0, 6: 10_000.0}.get(token & 0xFF, 100.0)
        t = {"token": token, "ltp": struct.unpack_from(">i", p, 4)[0] / div, "bid": 0.0, "ask": 0.0, "ts": None,
             "received": received}
        if len(p) in (28, 32):
            if len(p) == 32: t["ts"] = struct.unpack_from(">i", p, 28)[0] or None
        elif len(p) >= 184:
            t["ts"] = struct.unpack_from(">i", p, 60)[0] or None
            t["bid"] = struct.unpack_from(">i", p, 68)[0] / div
            t["ask"] = struct.unpack_from(">i", p, 128)[0] / div
        elif len(p) < 44 and len(p) != 8:
            continue
        out.append(t)
    return out


# ---------------------------------------------------------------------------------------------- the stream
class KiteTicker:
    URL = "wss://ws.kite.trade"

    def __init__(self, api_key, access_token, log=print, on_order=None, url=None):
        self.api_key, self.access_token = api_key, access_token
        self.url = url or f"{self.URL}?api_key={quote(api_key)}&access_token={quote(access_token)}"
        self.log, self.on_order = log, on_order
        self.tokens = {}            # token -> name (e.g. 'NFO:NIFTY26D0825700PE')
        self.names = {}             # name -> token
        self.last = {}              # name -> tick dict
        self.ticks = 0
        self.orders = 0
        self.reconnects = 0
        self.connected = False
        self.last_msg = 0.0
        self.started = 0.0
        self.order_event = threading.Event()
        self.last_error = ""
        self._ws = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    # -------- public
    def start(self):
        if self._thread: return self
        self.started = time.time()
        self._thread = threading.Thread(target=self._run, daemon=True, name="kite-ticker")
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        ws = self._ws
        if ws: ws.close()

    def want(self, name_tokens):
        """{name: token} to stream; new ones are subscribed at once (full mode: price + best bid/ask)."""
        new = []
        with self._lock:
            for name, tok in name_tokens.items():
                if tok and name not in self.names:
                    tok = int(tok); self.names[name] = tok; self.tokens[tok] = name; new.append(tok)
        if new and self.connected: self._subscribe(new)

    def get(self, name, max_age=3.0):
        """Latest streamed tick for name if it arrived within max_age seconds, else None."""
        t = self.last.get(name)
        if t and time.time() - t["received"] <= max_age: return t
        return None

    def price(self, name, max_age=3.0):
        t = self.get(name, max_age)
        return t["ltp"] if t else None

    def healthy(self):
        return self.connected and time.time() - self.last_msg < 5

    def status(self):
        return {"connected": self.connected, "symbols": len(self.names), "ticks": self.ticks, "order_updates": self.orders,
                "reconnects": self.reconnects, "last_msg_s": round(time.time() - self.last_msg, 1) if self.last_msg else None,
                "error": self.last_error}

    # -------- internals
    def _subscribe(self, toks):
        ws = self._ws
        if not ws: return
        try:
            for i in range(0, len(toks), 200):
                ch = toks[i:i + 200]
                ws.send(json.dumps({"a": "subscribe", "v": ch}))
                ws.send(json.dumps({"a": "mode", "v": ["full", ch]}))
        except Exception as ex:
            self.last_error = f"subscribe: {ex}"

    def _run(self):
        attempt = 0
        while not self._stop.is_set():
            try:
                ws = WebSocket(self.url, timeout=10)
                ws.settimeout(15)                              # Kite heartbeats every couple of seconds; 15 s silence = dead
                self._ws, self.connected, attempt = ws, True, 0
                self.last_msg = time.time()
                self.log("[ticker] live price stream connected")
                with self._lock: toks = list(self.tokens)
                if toks: self._subscribe(toks)
                while not self._stop.is_set():
                    op, data = ws.recv()
                    now = time.time(); self.last_msg = now
                    if op == 2:
                        for t in parse_ticks(data, now):
                            name = self.tokens.get(t["token"])
                            if name: self.last[name] = t; self.ticks += 1
                    elif op == 1:
                        self._text(data, now)
            except Exception as ex:
                if self._stop.is_set(): break
                self.last_error = f"{type(ex).__name__}: {ex}"[:200]
                self.log(f"[ticker] connection problem: {self.last_error}")
            finally:
                self.connected = False
                if self._ws:
                    try: self._ws.close()
                    except Exception: pass
                self._ws = None
            if self._stop.is_set(): break
            attempt += 1; self.reconnects += 1
            delay = min(60, 2 ** min(attempt, 6))
            if "403" in self.last_error: delay = 60                 # token not valid yet / expired: don't hammer
            self.log(f"[ticker] reconnecting in {delay}s (normal price calls continue meanwhile)")
            self._stop.wait(delay)

    def _text(self, data, now):
        try: msg = json.loads(data.decode())
        except Exception: return
        typ = msg.get("type")
        if typ == "order":
            self.orders += 1
            d = msg.get("data") or {}
            self.order_event.set()
            if self.on_order:
                try: self.on_order(d, now)
                except Exception as ex: self.log(f"[ticker] order update handler: {ex}")
        elif typ == "error":
            self.last_error = str(msg.get("data"))[:200]
            self.log(f"[ticker] Kite says: {self.last_error}")
