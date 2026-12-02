import numpy as np
from .. import indicators as I
from .base import Strategy, Signal


class A5HAKeltner(Strategy):
    """Heikin Ashi 5-min close crosses above the Keltner band (EMA20 + 2 x ATR) while the 15-min Heikin Ashi
    Supertrend(10,3) is up -> call (mirror for put). NIFTY also needs the day moving that way by 0.5x range.
    Exit when the Heikin Ashi close falls back below EMA20."""
    id = "A5"; name = "Heikin Ashi Keltner + 15-min Supertrend"
    source = "Own 2-year study, confirmed on 5 years (61-71% win)"
    params = ("mult",)
    mult = 2.0
    move_min = {"NIFTY": 0.5, "SENSEX": None}
    first_k = 14                                   # 09:30 close

    def _arr(self, f):
        if "_kel" not in f.__dict__:
            ho, hh, hl, hc = f.ha(5); e20 = f.ema(20, ha=True); a = f.atr(ha=True)
            st15, _ = f.supertrend(10, 3.0, tf=15, ha=True)
            s15 = f.on5(st15.astype(float), 1.0) > 0.5
            f._kel = (I.cross_up(hc, e20 + self.mult * a) & s15, I.cross_dn(hc, e20 - self.mult * a) & ~s15, hc, e20)
        return f._kel

    def entries(self, f, i):
        if not (14 <= f.kclose[i] <= 345): return []
        le, se, hc, e20 = self._arr(f)
        s = 1 if le[i] else (-1 if se[i] else 0)
        mm = self.move_min.get(f.sym)
        if s and (mm is None or f.move_open(i, s) > mm):
            return [Signal(s, f"Heikin Ashi close broke the Keltner band {'up' if s > 0 else 'down'}, 15-min Supertrend agrees")]
        return []

    def exit_now(self, f, i, pos):
        _, _, hc, e20 = self._arr(f)
        return hc[i] < e20[i] if pos.direction > 0 else hc[i] > e20[i]
