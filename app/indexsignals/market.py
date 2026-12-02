"""Market data engine.

* Exact 1-minute candles come from Kite's historical API (the same data the Kite chart draws), loaded for
  the last ~45 days at start and refreshed a few seconds after every minute closes.
* A fast LTP check every few seconds gives the live price (dashboard, option tracking).
* 5 / 15-minute candles (regular and Heikin Ashi) are built from the 1-minute candles, aligned to 09:15,
  and only CLOSED candles are used for signals.
"""
import sqlite3
import threading
import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from . import config, indicators as I

OPEN_MIN = 9 * 60 + 15
CLOSE_MIN = 15 * 60 + 30


class Store:
    def __init__(self, path=None):
        self.path = path or config.DB_PATH
        con = self._con()
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE IF NOT EXISTS bars_1m (sym TEXT, ts TEXT, o REAL, h REAL, l REAL, c REAL, PRIMARY KEY (sym, ts))")
        con.execute("CREATE TABLE IF NOT EXISTS bars_day (sym TEXT, day TEXT, o REAL, h REAL, l REAL, c REAL, PRIMARY KEY (sym, day))")
        con.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)")
        con.commit(); con.close()

    def _con(self):
        return sqlite3.connect(self.path, timeout=10)

    def save(self, sym, rows):
        con = self._con()
        con.executemany("INSERT OR REPLACE INTO bars_1m VALUES (?,?,?,?,?,?)",
                        [(sym, ts.strftime("%Y-%m-%d %H:%M"), o, h, l, c) for ts, o, h, l, c, *_ in rows])
        con.commit(); con.close()

    def save_days(self, sym, rows):
        con = self._con()
        con.executemany("INSERT OR REPLACE INTO bars_day VALUES (?,?,?,?,?,?)",
                        [(sym, ts.strftime("%Y-%m-%d"), o, h, l, c) for ts, o, h, l, c, *_ in rows])
        con.commit(); con.close()

    def day_closes(self, sym):
        """Official daily closes {date: close} (from Kite day candles; includes the closing-session price)."""
        con = self._con()
        rows = con.execute("SELECT day, c FROM bars_day WHERE sym = ?", (sym,)).fetchall()
        con.close()
        return {pd.Timestamp(d).date(): float(c) for d, c in rows}

    def load(self, sym, since):
        con = self._con()
        df = pd.read_sql_query("SELECT ts, o, h, l, c FROM bars_1m WHERE sym = ? AND ts >= ? ORDER BY ts", con,
                               params=(sym, since.strftime("%Y-%m-%d")))
        con.close()
        df["ts"] = pd.to_datetime(df.ts)
        return df.set_index("ts")


def candles(m1, n):
    """n-minute candles from 1-minute candles, aligned to 09:15 each day. Returns DataFrame indexed by candle start."""
    if len(m1) == 0:
        return m1.copy()
    idx = m1.index
    mod = (idx.hour * 60 + idx.minute - OPEN_MIN) // n
    key = pd.Series(idx.normalize(), index=idx) + pd.to_timedelta(OPEN_MIN + mod * n, unit="m")
    g = m1.groupby(key.values)
    out = pd.DataFrame({"o": g.o.first(), "h": g.h.max(), "l": g.l.min(), "c": g.c.last(), "minutes": g.c.size()})
    out.index.name = "ts"
    return out


def closed_only(cdl, n, now):
    """Drop the candle still forming. A candle starting at t is closed once now >= t + n minutes
    (the 15:30 stub 15:15-15:30 for n=30 counts as closed at 15:30)."""
    end = cdl.index + pd.to_timedelta(n, unit="m")
    day_close = cdl.index.normalize() + pd.to_timedelta(CLOSE_MIN, unit="m")
    end = end.where(end <= day_close, day_close)
    return cdl[end <= pd.Timestamp(now.replace(tzinfo=None))]


def heikin(cdl):
    if len(cdl) == 0: return cdl.copy()
    o, h, l, c = I.heikin_ashi(cdl.o.values, cdl.h.values, cdl.l.values, cdl.c.values)
    return pd.DataFrame({"o": o, "h": h, "l": l, "c": c}, index=cdl.index)


class Market:
    SYMS = list(config.INDICES) + ["VIX"]

    def __init__(self, kite, settings=None, store=None, clock=None):
        self.kite = kite
        self.s = (settings or config.load_settings())["market"]
        self.store = store or Store()
        self.clock = clock or config.now_ist
        self.m1 = {}          # sym -> 1-minute DataFrame (closed minutes only)
        self.ltp = {}         # sym -> (price, time)
        self.lock = threading.Lock()
        self.listeners = []   # callables(sym, tf_minutes, closed_candle_time)
        self._last_closed = {}

    @staticmethod
    def token(sym):
        return config.VIX["token"] if sym == "VIX" else config.INDICES[sym]["token"]

    @staticmethod
    def quote_name(sym):
        return config.VIX["quote"] if sym == "VIX" else config.INDICES[sym]["quote"]

    # ---------- loading
    def _fetch(self, sym, start, end):
        rows = []
        t = start
        while t < end:                      # Kite gives up to 60 days of minute data per call
            t2 = min(end, t + timedelta(days=55))
            rows += self.kite.historical(self.token(sym), "minute", t, t2)
            t = t2
        return rows

    def warmup(self):
        now = self.clock().replace(tzinfo=None)
        start = (now - timedelta(days=self.s["warmup_days"] * 3)).replace(hour=9, minute=0, second=0, microsecond=0)
        for sym in self.SYMS:
            have = self.store.load(sym, start)
            fetch_from = start if len(have) == 0 else max(start, have.index[-1].to_pydatetime().replace(hour=0, minute=0) )
            rows = self._fetch(sym, fetch_from, now)
            self.store.save(sym, rows)
            df = self.store.load(sym, start)
            self.m1[sym] = self._clean(df, now)
            print(f"  {sym}: {len(self.m1[sym])} one-minute candles, {self.m1[sym].index.normalize().nunique()} days")
        self.load_day_closes(now)

    def load_day_closes(self, now, years=6):
        """Official daily closes from Kite day candles (stored, so backtests can use them too). Never blocks the start."""
        self.day_close = {}
        for sym in self.SYMS:
            try:
                have = self.store.day_closes(sym)
                start = now - timedelta(days=365 * years) if len(have) < 200 else now - timedelta(days=20)
                while start < now:                                  # Kite: up to 2000 days per call
                    end = min(now, start + timedelta(days=1900))
                    rows = self.kite.historical(self.token(sym), "day", start, end)
                    rows = [r for r in rows if r[0].date() < now.date()]     # only finished days
                    self.store.save_days(sym, rows)
                    start = end + timedelta(days=1)
                self.day_close[sym] = self.store.day_closes(sym)
            except Exception as ex:
                print(f"  [daily closes] {sym}: {ex}")
                self.day_close[sym] = self.store.day_closes(sym) if hasattr(self.store, "day_closes") else {}

    def prev_official_close(self, sym, day):
        dc = getattr(self, "day_close", {}).get(sym) or {}
        prev = [d for d in dc if d < day]
        return dc[max(prev)] if prev else None

    def _clean(self, df, now):
        df = df[(df.index.hour * 60 + df.index.minute >= OPEN_MIN) & (df.index.hour * 60 + df.index.minute < CLOSE_MIN)]
        return df[df.index + pd.Timedelta(minutes=1) <= pd.Timestamp(now)]       # closed minutes only

    def refresh_today(self):
        """Re-read today's 1-minute candles (exact values) for every symbol. Returns True if new closed minutes arrived."""
        now = self.clock().replace(tzinfo=None)
        day0 = now.replace(hour=9, minute=15, second=0, microsecond=0)
        new = False
        for sym in self.SYMS:
            rows = self.kite.historical(self.token(sym), "minute", day0, now)
            if not rows: continue
            self.store.save(sym, rows)
            today = pd.DataFrame([r[:5] for r in rows], columns=["ts", "o", "h", "l", "c"]).set_index("ts")
            today = self._clean(today, now)
            with self.lock:
                old = self.m1.get(sym, today.iloc[:0])
                before = len(old)
                self.m1[sym] = pd.concat([old[old.index < day0], today])
                new |= len(self.m1[sym]) > before
        return new

    def poll_ltp(self):
        names = {self.quote_name(s): s for s in self.SYMS}
        prices = self.kite.ltp(list(names))
        t = self.clock()
        for k, v in prices.items():
            self.ltp[names[k]] = (v, t)
        return prices

    # ---------- candles for strategies
    def bars(self, sym, n, ha=False, now=None):
        now = now or self.clock()
        with self.lock:
            m1 = self.m1.get(sym)
        if m1 is None or len(m1) == 0:
            return pd.DataFrame(columns=["o", "h", "l", "c"])
        c = candles(m1, n) if n > 1 else m1.assign(minutes=1)
        c = closed_only(c, n, now)
        return heikin(c) if ha else c

    # ---------- run loop
    def on_candle(self, fn):
        self.listeners.append(fn)

    def _emit_closed(self):
        now = self.clock()
        for sym in config.INDICES:
            for n in (1, 5, 15):
                b = self.bars(sym, n, now=now)
                if len(b) == 0: continue
                last = b.index[-1]
                if self._last_closed.get((sym, n)) != last:
                    first = (sym, n) not in self._last_closed
                    self._last_closed[(sym, n)] = last
                    if not first:
                        for fn in self.listeners:
                            try:
                                fn(sym, n, last)
                            except Exception as ex:      # a strategy error must never stop the data loop
                                print(f"[listener error] {ex}")

    def run(self, stop_event=None):
        poll = self.s["poll_seconds"]; delay = self.s["candle_fetch_delay_seconds"]
        last_minute = None
        while not (stop_event and stop_event.is_set()):
            now = self.clock()
            mins = now.hour * 60 + now.minute
            try:
                if OPEN_MIN <= mins <= CLOSE_MIN + 1:
                    self.poll_ltp()
                    if now.second >= delay and last_minute != (now.hour, now.minute):
                        last_minute = (now.hour, now.minute)
                        self.refresh_today()
                        self._emit_closed()
            except Exception as ex:
                print(f"[market] {type(ex).__name__}: {ex} - retrying")
                time.sleep(5)
            time.sleep(poll)
