"""Live price stream tests with a fake Kite WebSocket server (no internet needed).
Run:  python research/dev-tests/test_ticker.py"""
import base64, hashlib, json, os, socket, struct, sys, threading, time, types
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import ticker as TK


def check(name, ok, info=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {info}")
    if not ok: check.failed += 1
check.failed = 0


# ------------------------------------------------------------------ fake server
def frame(op, data):
    n = len(data)
    hdr = struct.pack("!BB", 0x80 | op, n) if n < 126 else (struct.pack("!BBH", 0x80 | op, 126, n) if n < 65536 else struct.pack("!BBQ", 0x80 | op, 127, n))
    return hdr + data


def read_frame(c, buf):
    def need(n):
        nonlocal buf
        while len(buf) < n:
            ch = c.recv(65536)
            if not ch: raise EOFError
            buf += ch
        out, buf = buf[:n], buf[n:]; return out
    b1, b2 = need(2); n = b2 & 0x7F
    if n == 126: n = struct.unpack("!H", need(2))[0]
    elif n == 127: n = struct.unpack("!Q", need(8))[0]
    m = need(4); d = need(n); d = bytes(x ^ m[i % 4] for i, x in enumerate(d))
    return b1 & 0x0F, d, buf


def idx_packet(tok, ltp, ts=0):
    return struct.pack(">IiiiiiiI", tok, int(ltp * 100), 0, 0, 0, 0, 0, ts)            # 32 bytes


def full_packet(tok, ltp, bid, ask, ts=1796379000):
    p = bytearray(184)
    struct.pack_into(">Ii", p, 0, tok, int(round(ltp * 100)))
    struct.pack_into(">i", p, 60, ts)
    struct.pack_into(">ii", p, 64, 650, int(round(bid * 100)))
    struct.pack_into(">ii", p, 124, 975, int(round(ask * 100)))
    return bytes(p)


def batch(*packets):
    return struct.pack(">H", len(packets)) + b"".join(struct.pack(">H", len(p)) + p for p in packets)


class FakeKite:
    def __init__(self):
        self.srv = socket.socket(); self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0)); self.srv.listen(5); self.port = self.srv.getsockname()[1]
        self.got = []; self.conns = 0; self.script = []; self.path = None
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            c, _ = self.srv.accept(); self.conns += 1
            threading.Thread(target=self.handle, args=(c, self.conns), daemon=True).start()

    def handle(self, c, n):
        buf = b""
        while b"\r\n\r\n" not in buf: buf += c.recv(4096)
        head, buf = buf.split(b"\r\n\r\n", 1)
        lines = head.decode().split("\r\n"); self.path = lines[0].split()[1]
        key = [l.split(": ", 1)[1] for l in lines if l.lower().startswith("sec-websocket-key")][0]
        acc = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC11B65").encode()).digest()).decode()
        c.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode())
        def reader():
            nonlocal buf
            try:
                while True:
                    op, d, buf = read_frame(c, buf)
                    if op == 1: self.got.append((n, json.loads(d)))
                    if op == 10: self.got.append((n, "pong"))
            except Exception: pass
        threading.Thread(target=reader, daemon=True).start()
        for act in (self.script[n - 1] if n - 1 < len(self.script) else []):
            time.sleep(act[0])
            if act[1] == "close": c.sendall(frame(8, struct.pack("!H", 1000))); time.sleep(0.2); c.close(); return
            c.sendall(frame(act[1], act[2]))
        time.sleep(30)


# ------------------------------------------------------------------ T1-T6 stream
srv = FakeKite()
order = json.dumps({"type": "order", "data": {"order_id": "250101", "status": "COMPLETE", "tradingsymbol": "NIFTY26D0825700PE",
                                               "filled_quantity": 65, "average_price": 120.5}}).encode()
srv.script = [
    [(0.5, 2, batch(idx_packet(256265, 25712.35, 1796379001), full_packet(13311234, 120.45, 120.40, 120.55))),
     (0.1, 2, b"\x00"),                                             # heartbeat
     (0.1, 9, b"hi"),                                               # ping -> pong
     (0.1, 1, order),
     (0.3, "close")],
    [(0.5, 2, batch(full_packet(13311234, 121.10, 121.05, 121.20)))],
]
orders = []
tk = TK.KiteTicker("key", "tok", log=lambda m: None, on_order=lambda d, t: orders.append(d), url=f"ws://127.0.0.1:{srv.port}/?api_key=key&access_token=tok")
tk.want({"NSE:NIFTY 50": 256265, "NFO:NIFTY26D0825700PE": 13311234})
tk.start(); time.sleep(1.2)
n = tk.last.get("NSE:NIFTY 50"); o = tk.last.get("NFO:NIFTY26D0825700PE")
check("T1 index packet parsed", n and abs(n["ltp"] - 25712.35) < 1e-6 and n["ts"] == 1796379001, str(n))
check("T2 option full packet: price, bid, ask", o and (o["ltp"], o["bid"], o["ask"]) == (120.45, 120.40, 120.55), str(o))
subs = [m for c_, m in srv.got if c_ == 1 and isinstance(m, dict)]
check("T3 subscribed both tokens in full mode", any(m.get("a") == "subscribe" and set(m["v"]) == {256265, 13311234} for m in subs)
      and any(m.get("a") == "mode" and m["v"][0] == "full" for m in subs), str(subs))
check("T4 ping answered with pong", (1, "pong") in srv.got)
check("T5 order update delivered", orders and orders[0]["status"] == "COMPLETE" and tk.orders == 1, str(orders))
time.sleep(3.5)                                                     # server closed -> reconnect after 2 s, re-subscribe
o = tk.last.get("NFO:NIFTY26D0825700PE")
subs2 = [m for c_, m in srv.got if c_ == 2 and isinstance(m, dict) and m.get("a") == "subscribe"]
check("T6 reconnects and re-subscribes after the server closes", tk.reconnects >= 1 and subs2 and o["ltp"] == 121.10,
      f"reconnects {tk.reconnects}, price {o['ltp'] if o else None}")
check("T7 fresh price / stale price", tk.price("NFO:NIFTY26D0825700PE", 3) == 121.10 and tk.price("NSE:NIFTY 50", 0.5) is None)
tk.want({"BFO:SENSEX26D1083700CE": 99})                             # new symbol while connected -> subscribed at once
time.sleep(0.3)
check("T8 new symbol subscribed while connected", any(c_ == 2 and isinstance(m, dict) and m.get("a") == "subscribe" and m["v"] == [99]
                                                      for c_, m in srv.got))
check("T9 query string carries api key and token", srv.path == "/?api_key=key&access_token=tok", srv.path)
tk.stop()

# ------------------------------------------------------------------ T10-T13 engine wiring (no network)
from indexsignals import engine as E


class StubTicker:
    def __init__(self): self.px = {}; self.wanted = {}; self.order_event = threading.Event(); self.connected = True; self.last = {}
    def healthy(self): return True
    def price(self, n, max_age=3.0): return self.px.get(n)
    def get(self, n, max_age=3.0): return {"ltp": self.px[n], "bid": self.px[n] - 0.05, "ask": self.px[n] + 0.05} if n in self.px else None
    def want(self, d): self.wanted.update(d)


calls = []
kite = types.SimpleNamespace(tokens={"NSE:NIFTY 50": 256265, "BSE:SENSEX": 265, "NSE:INDIA VIX": 264969, "NFO:X": 7},
                             ltp=lambda names: calls.append(list(names)) or {n: 100.0 for n in names},
                             quote=lambda names: calls.append(("quote", names)) or {n: {"last_price": 99.0, "instrument_token": 8, "depth": {}} for n in names})
eng = types.SimpleNamespace(ticker=StubTicker(), ticker_mode="on", kite=kite, _t_rest=0.0, trades=[], gap_marks={}, stocks=None,
                            auto=types.SimpleNamespace(symbols=lambda: {"NFO:X"}), option_ltp={}, settings={"market": {"candle_fetch_delay_seconds": 99}},
                            market=types.SimpleNamespace(SYMS=["NIFTY", "SENSEX", "VIX"], quote_name=E.Market.quote_name, ltp={}),
                            _manage_premiums=lambda now: None, _manage_budget=lambda now: None, _gap_marking=lambda now: None, _guard=lambda name, fn, *a: fn(*a),
                            ticks=[], _health_sent=True, _last_refresh=None)
eng._auto = lambda fn, *a: eng.ticks.append(fn)
eng._books = lambda: [x for x in (eng.auto,) if x is not None]
eng._streaming = lambda: E.Engine._streaming(eng)
eng._compare_prices = lambda p, now: None
import datetime as _dt
now = _dt.datetime(2026, 12, 7, 10, 0, 5)
eng.ticker.px = {"NSE:NIFTY 50": 25700.5, "BSE:SENSEX": 83500.0, "NSE:INDIA VIX": 12.0, "NFO:X": 131.25}
E.Engine.tick(eng, now)                                              # first round: normal call (backup) + stream
check("T10 streamed prices used; orders left to the fast loop", eng.option_ltp.get("NFO:X") == 131.25 and "tick" not in eng.ticks
      and eng.market.ltp["NIFTY"][0] == 25700.5, f"{eng.option_ltp} {eng.ticks}")
n_calls = len(calls); E.Engine.tick(eng, now)
check("T11 no normal price call within 5 s while streaming", len(calls) == n_calls, str(len(calls) - n_calls))
check("T12 tokens handed to the stream", eng.ticker.wanted.get("NFO:X") == 7)
eng.ticker.healthy = lambda: False; E.Engine.tick(eng, now)
check("T13 stream down: normal calls and normal order handling", len(calls) == n_calls + 1 and "tick" in eng.ticks)
eng.ticker.healthy = lambda: True
q = E.Engine._auto_quote(eng, "NFO:X")
check("T14 entry quote from the stream (no API call)", q == (131.25, 131.2, 131.3) and len(calls) == n_calls + 1, str(q))

# T15 fast loop: orders managed ~every second, and at once on an order update
eng.ticks.clear(); eng._t_auto = 0.0; eng.clock = lambda: now
eng.auto = types.SimpleNamespace(symbols=lambda: {"NFO:X"}, active=lambda: [1])
threading.Thread(target=E.Engine._fast_loop, args=(eng,), daemon=True).start()
time.sleep(2.2); n1 = eng.ticks.count("tick")
eng._t_auto = time.time(); eng.ticker.order_event.set(); time.sleep(0.15); n2 = eng.ticks.count("tick")
check("T15 fast loop: ~1 s cadence, instant on order update", 2 <= n1 <= 4 and n2 == n1 + 1, f"{n1} then {n2}")

print(f"\n{'ALL PASSED' if not check.failed else str(check.failed) + ' FAILED'}")
sys.exit(1 if check.failed else 0)
