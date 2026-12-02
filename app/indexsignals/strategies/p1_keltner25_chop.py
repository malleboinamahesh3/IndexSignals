from .. import indicators as I
from .base import Strategy, Signal


class P1Keltner25(Strategy):
    """Regular 5-min close crosses the Keltner band (EMA20 +/- 2.5 ATR) with Choppiness < 50; exit back across EMA20."""
    id = "P1"; name = "Keltner 2.5 + Choppiness"
    source = "Own 2-year study (paper, 59% win)"
    tiers = {"NIFTY": "paper", "SENSEX": "paper"}

    def _arr(self, f):
        if "_k25" not in f.__dict__:
            e20 = f.ema(20); a = f.atr(); ok = f.chop() < 50
            f._k25 = (I.cross_up(f.c, e20 + 2.5 * a) & ok, I.cross_dn(f.c, e20 - 2.5 * a) & ok, e20)
        return f._k25

    def entries(self, f, i):
        if not (14 <= f.kclose[i] <= 345): return []
        le, se, _ = self._arr(f)
        return [Signal(1, "Keltner 2.5 breakout up")] if le[i] else ([Signal(-1, "Keltner 2.5 breakout down")] if se[i] else [])

    def exit_now(self, f, i, pos):
        e20 = self._arr(f)[2]
        return f.c[i] < e20[i] if pos.direction > 0 else f.c[i] > e20[i]
