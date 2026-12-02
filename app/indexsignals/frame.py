"""Everything a strategy can look at, for one index, at any closed 5-minute candle.

A Frame is built from 1-minute candles (many days; the last day may be partial). All indicators are
causal - a value at candle t uses only candles up to t - so the SAME Frame serves the live app (evaluated
at the latest closed candle) and the backtester (evaluated at every candle). Definitions are identical to
the 5-year study.
"""
from functools import lru_cache

import numpy as np
import pandas as pd

from . import indicators as I
from .market import candles

OPEN_MIN = 9 * 60 + 15


def m2k(h, m):
    """Clock time -> minute of the trading day (0 = 09:15)."""
    return (h - 9) * 60 + m - 15


class Frame:
    def __init__(self, sym, m1, vix_m1=None, other=None, day_close=None):
        self.sym = sym
        m1 = m1.sort_index()
        self.m1 = m1
        mins = (m1.index.hour * 60 + m1.index.minute - OPEN_MIN).to_numpy()
        days = m1.index.normalize()
        self.days = days.unique()
        day_id_1m = np.searchsorted(self.days.values, days.values)
        self.m1_day, self.m1_k = day_id_1m, mins
        # ---- 1-minute arrays per day (dict of day -> arrays) for intraday exits / events
        O, H, L, C = (m1[k].to_numpy(float) for k in "ohlc")
        bounds = np.r_[0, np.flatnonzero(np.diff(day_id_1m)) + 1, len(day_id_1m)]
        self._m1 = {int(day_id_1m[a]): (O[a:b], H[a:b], L[a:b], C[a:b], mins[a:b]) for a, b in zip(bounds[:-1], bounds[1:])}
        # ---- 5-minute candles
        b5 = candles(m1, 5)
        self.t = b5.index
        self.o, self.h, self.l, self.c = (b5[k].to_numpy(float) for k in "ohlc")
        self.day = np.searchsorted(self.days.values, b5.index.normalize().values)
        self.jb = ((b5.index.hour * 60 + b5.index.minute - OPEN_MIN) // 5).to_numpy()
        self.kclose = self.jb * 5 + 4                       # minute of the day at which the candle closes
        # ---- 15-minute candles and the last completed one for every 5-minute candle
        b15 = candles(m1, 15)
        self.t15 = b15.index
        self.o15, self.h15, self.l15, self.c15 = (b15[k].to_numpy(float) for k in "ohlc")
        day15 = np.searchsorted(self.days.values, b15.index.normalize().values)
        j15 = ((b15.index.hour * 60 + b15.index.minute - OPEN_MIN) // 15).to_numpy()
        pos = {(d, j): i for i, (d, j) in enumerate(zip(day15, j15))}
        last = (5 * self.jb + 5) // 15 - 1
        self.map15 = np.array([pos.get((d, q), -1) if q >= 0 else -1 for d, q in zip(self.day, last)])
        # first candles of a day use the previous day's last 15-min candle
        for i in np.flatnonzero(self.map15 < 0):
            prev = np.flatnonzero(day15 < self.day[i])
            self.map15[i] = prev[-1] if len(prev) else -1
        # ---- day context (per day)
        dd = m1.groupby(day_id_1m).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"))
        nd = len(self.days)
        self.d_open = dd.o.to_numpy(float); dh, dl, dc = dd.h.to_numpy(float), dd.l.to_numpy(float), dd.c.to_numpy(float)
        if day_close:     # optional: official close (closing session) instead of the last 1-minute candle
            dc = np.array([day_close.get(pd.Timestamp(x).date(), v) for x, v in zip(self.days, dc)], float)
        rng = dh - dl
        sh = lambda a: np.r_[np.nan, a[:-1]]
        self.pc, self.ph, self.pl, self.po = sh(dc), sh(dh), sh(dl), sh(self.d_open)
        self.gap = (self.d_open / self.pc - 1) * 100
        self.drng = pd.Series(rng).rolling(20).mean().shift(1).to_numpy()
        self.nr4 = np.r_[False, (pd.Series(rng).rolling(4).min().to_numpy() == rng)[:-1]]
        self.prev_dir = np.sign(self.pc - self.po)
        self.pc_pos = sh((dc - dl) / np.where(rng == 0, np.nan, rng))
        self.close5 = pd.Series(dc).rolling(5).mean().shift(1).to_numpy()
        P = (self.ph + self.pl + self.pc) / 3; R = self.ph - self.pl
        self.pivot = P; self.R = R
        BC = (self.ph + self.pl) / 2; TC = 2 * P - BC
        self.cpr_top, self.cpr_bot = np.maximum(TC, BC), np.minimum(TC, BC)
        self.cam = {"H4": self.pc + R * 1.1 / 2, "H3": self.pc + R * 1.1 / 4, "L3": self.pc - R * 1.1 / 4, "L4": self.pc - R * 1.1 / 2}
        # ---- intraday per-5m-candle values
        tp = (m1.h + m1.l + m1.c).to_numpy(float) / 3
        cum = pd.Series(tp).groupby(day_id_1m).cumsum().to_numpy() / (pd.Series(tp).groupby(day_id_1m).cumcount().to_numpy() + 1)
        vw_at = {(d, k): v for d, k, v in zip(day_id_1m, mins, cum)}
        self.vwap = np.array([vw_at.get((d, k), np.nan) for d, k in zip(self.day, self.kclose)])
        g = pd.DataFrame({"d": self.day, "h": self.h, "l": self.l})
        self.day_high = g.groupby("d").h.cummax().to_numpy(); self.day_low = g.groupby("d").l.cummin().to_numpy()
        self.day_open_b = self.d_open[self.day]
        # VIX at each candle close and at the open
        self.vix = np.full(len(self.c), np.nan); self.vix0 = np.full(nd, np.nan); self._vix_dk = {}
        if vix_m1 is not None and len(vix_m1):
            v = vix_m1.c.reindex(m1.index).ffill().bfill().to_numpy(float)
            v_at = {(d, k): x for d, k, x in zip(day_id_1m, mins, v)}
            self._vix_dk = v_at
            self.vix = np.array([v_at.get((d, k), np.nan) for d, k in zip(self.day, self.kclose)])
            for d in range(nd):
                self.vix0[d] = v_at.get((d, 0), np.nan)
        self.other = other
        self.memory = {}          # strategy state that must survive a rebuild (live rebuilds the Frame every minute)

    # ------------------------------------------------------------------ cached indicators
    @lru_cache(maxsize=None)
    def ha(self, tf=5):
        if tf == 5: return I.heikin_ashi(self.o, self.h, self.l, self.c)
        return I.heikin_ashi(self.o15, self.h15, self.l15, self.c15)

    def ohlc(self, tf=5, ha=False):
        if ha: return self.ha(tf)
        return (self.o, self.h, self.l, self.c) if tf == 5 else (self.o15, self.h15, self.l15, self.c15)

    @lru_cache(maxsize=None)
    def ema(self, n, tf=5, ha=False):
        return I.ema(self.ohlc(tf, ha)[3], n)

    @lru_cache(maxsize=None)
    def rsi(self, n=14, tf=5, ha=False):
        return I.rsi(self.ohlc(tf, ha)[3], n)

    @lru_cache(maxsize=None)
    def atr(self, n=14, tf=5, ha=False):
        o, h, l, c = self.ohlc(tf, ha); return I.atr(h, l, c, n)

    @lru_cache(maxsize=None)
    def supertrend(self, n=10, mult=3.0, tf=5, ha=False):
        o, h, l, c = self.ohlc(tf, ha); return I.supertrend(h, l, c, n, mult)

    @lru_cache(maxsize=None)
    def chop(self, n=14, tf=5, ha=False):
        o, h, l, c = self.ohlc(tf, ha); return I.chop(h, l, c, n)

    @lru_cache(maxsize=None)
    def bollinger(self, n=20, k=2.0, tf=5, ha=False):
        return I.bollinger(self.ohlc(tf, ha)[3], n, k)

    @lru_cache(maxsize=None)
    def bb_width_pct(self):
        up, m, lo = self.bollinger(); return I.rolling_pct_rank((up - lo) / m, 300, 50)

    @lru_cache(maxsize=None)
    def macd(self, tf=5, ha=False):
        return I.macd(self.ohlc(tf, ha)[3])

    @lru_cache(maxsize=None)
    def psar(self, tf=5, ha=False):
        o, h, l, c = self.ohlc(tf, ha); return I.psar(h, l, c)

    @lru_cache(maxsize=None)
    def adx(self, n=14, tf=5, ha=False):
        o, h, l, c = self.ohlc(tf, ha); return I.adx(h, l, c, n)

    def on5(self, arr15, default=np.nan):
        """Value of a 15-minute series at the last completed 15-minute candle, for every 5-minute candle."""
        a = np.asarray(arr15)
        out = np.where(self.map15 >= 0, a[np.maximum(self.map15, 0)], default)
        return out

    # ------------------------------------------------------------------ study features (direction-normalised: s = +1 call, -1 put)
    def move_open(self, i, s):
        return s * (self.c[i] - self.day_open_b[i]) / self.drng[self.day[i]]

    def move_close(self, i, s):
        return s * (self.c[i] - self.pc[self.day[i]]) / self.drng[self.day[i]]

    def from_extreme(self, i, s):
        d = self.day[i]
        return (self.day_high[i] - self.c[i]) / self.drng[d] if s > 0 else (self.c[i] - self.day_low[i]) / self.drng[d]

    def vwap_atr(self, i, s):
        return s * (self.c[i] - self.vwap[i]) / self.atr()[i]

    @lru_cache(maxsize=None)
    def rsi15_on5(self):
        return self.on5(self.rsi(tf=15), 50.0)

    def rsi_dir(self, i, s, tf=5):
        r = self.rsi()[i] if tf == 5 else self.rsi15_on5()[i]
        return 50 + s * (r - 50)

    def vix_at(self, d, k, default=15.0):
        v = self._vix_dk.get((d, k))
        return v if v is not None and np.isfinite(v) else default

    def minute_data(self, d):
        return self._m1[d]
