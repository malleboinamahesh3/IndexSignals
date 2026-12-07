"""Live state of every F&O stock: price, change, day high/low, volume vs usual for the time of day, and market breadth.
One Kite quote call covers all stocks; it is repeated every few seconds."""
import threading

import numpy as np

from . import stockdata

OPEN_M = 9 * 60 + 15


class StockState:
    __slots__ = ("sym", "token", "lot", "step", "prev_close", "prev_high", "prev_low", "atr_pct", "prof",
                 "last", "open", "high", "low", "volume", "first15_high", "first15_low", "p14", "updated", "lv")

    def __init__(self, u, p):
        self.sym, self.token, self.lot = u["symbol"], int(u["token"]), int(float(u["lot"]))
        self.step = float(u["step"]) if u.get("step") not in (None, "") else None
        self.prev_close, self.prev_high, self.prev_low = p["prev_close"], p["prev_high"], p["prev_low"]
        self.atr_pct, self.prof = p["atr_pct"], p["vol_profile"]
        self.last = self.open = self.high = self.low = None
        self.volume = 0.0
        self.first15_high = self.first15_low = None
        self.p14 = None
        self.updated = None
        self.lv = None                    # daily levels before today (stockdata.levels) for S-WLP / S-BNC

    @property
    def ok(self): return self.last is not None and self.prev_close and self.prev_close > 0

    def chg(self, price=None):
        return ((price or self.last) / self.prev_close - 1) * 100

    def rv(self, minute):
        """Volume so far today vs the usual volume by this minute."""
        m = min(max(int(minute), 0), len(self.prof) - 1)
        base = self.prof[m]
        return self.volume / base if base and base > 0 else 0.0

    def from_high(self):  # % below the day's high
        return (self.high - self.last) / self.high * 100 if self.high else 99

    def from_low(self):
        return (self.last - self.low) / self.low * 100 if self.low else 99


def _day_index(d):
    """date -> days since 1970 (the stock files' day number)"""
    from datetime import date as _date
    return (d - _date(1970, 1, 1)).days


class StockBook:
    def __init__(self, kite, clock, log=print):
        self.kite, self.clock, self.log = kite, clock, log
        self.stocks = {}
        self.breadth_now = 50.0
        self.breadth_by_minute = {}       # minute index -> breadth %, today
        self.prev_breadth = None          # % of stocks that closed up yesterday
        self.downtrend_share = None       # % of stocks in a downtrend (close < 50-day avg < 200-day avg) as of yesterday
        self.lock = threading.Lock()

    def load(self):
        if not stockdata.load_universe():     # new install: fetch the F&O list; top-up then loads the last 40 days
            try:
                stockdata.save_universe(stockdata.universe(self.kite))
                self.log("  [stocks] first run: downloading 40 days of stock candles (2-3 minutes, once)")
            except Exception as ex:
                self.log(f"  [stocks] could not get the F&O stock list ({ex})")
        n = stockdata.topup(self.kite, self.log)
        uni = stockdata.load_universe()
        if not uni:
            self.log("  [stocks] no stock history yet - run Download-StockHistory.bat once"); return self
        today = self.clock().date()
        for u in uni:
            p = stockdata.profile(u["symbol"])
            if p is None: continue
            self.stocks[u["symbol"]] = StockState(u, p)
            try:
                self.stocks[u["symbol"]].lv = stockdata.levels(u["symbol"], before_day=_day_index(today))
            except Exception as ex:
                self.log(f"  [stocks] {u['symbol']}: daily levels failed ({ex})")
        lvs = [s.lv for s in self.stocks.values() if s.lv]
        if lvs:
            self.prev_breadth = sum(1 for v in lvs if v["up"]) / len(lvs) * 100
            trend = [v for v in lvs if v["sma200"]]
            self.downtrend_share = sum(1 for v in trend if v["downtrend"]) / len(trend) * 100 if trend else None
        self.log(f"  Stocks: {len(self.stocks)} F&O stocks ready ({n} histories topped up)")
        return self

    def names(self):
        return [f"NSE:{s}" for s in self.stocks]

    def poll(self, now):
        """One quote call for all stocks. Updates prices, volume and breadth."""
        if not self.stocks: return False
        q = self.kite.quote(self.names())
        minute = now.hour * 60 + now.minute - OPEN_M
        up = tot = 0
        with self.lock:
            for sym, s in self.stocks.items():
                d = q.get(f"NSE:{sym}")
                if not d: continue
                ohlc = d.get("ohlc") or {}
                last = float(d.get("last_price") or 0)
                if last <= 0: continue
                pc = float(ohlc.get("close") or 0)
                if pc > 0: s.prev_close = pc                 # official previous close from the exchange
                s.last, s.volume = last, float(d.get("volume") or d.get("volume_traded") or 0)
                s.open = float(ohlc.get("open") or last); s.high = float(ohlc.get("high") or last); s.low = float(ohlc.get("low") or last)
                s.updated = now
                if 0 <= minute <= 14:                        # first 15 minutes' range (for gap-and-go)
                    s.first15_high = max(s.first15_high or s.high, s.high); s.first15_low = min(s.first15_low or s.low, s.low)
                    s.p14 = last
                tot += 1; up += last > s.prev_close
            if tot:
                self.breadth_now = up / tot * 100
                if minute >= 0: self.breadth_by_minute[minute] = self.breadth_now
        return True

    def breadth_at(self, minute):
        """Breadth at the close of `minute` today (the latest value at or before it)."""
        with self.lock:
            ks = [k for k in self.breadth_by_minute if k <= minute]
            return self.breadth_by_minute[max(ks)] if ks else None

    def movers(self, minute, n=12):
        rows = []
        for s in self.stocks.values():
            if not s.ok: continue
            rows.append({"sym": s.sym, "price": s.last, "chg": round(s.chg(), 2), "rv": round(s.rv(minute), 1),
                         "near_high": s.from_high() <= 0.5, "near_low": s.from_low() <= 0.5,
                         "above_prev_high": s.last > s.prev_high, "below_prev_low": s.last < s.prev_low, "lot": s.lot})
        rows.sort(key=lambda r: (-r["rv"] * (abs(r["chg"]) >= 1.5), -abs(r["chg"])))
        return rows[:n]
