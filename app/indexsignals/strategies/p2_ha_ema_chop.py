from .. import indicators as I
from .base import Strategy, Signal


class P2HAEma(Strategy):
    """Heikin Ashi EMA 9/21 cross with Choppiness < 50 (paper)."""
    id = "P2"; name = "Heikin Ashi EMA 9/21 + Choppiness"
    source = "Own 2-year study (paper, 57-60% win)"
    indices = ("NIFTY",)
    tiers = {"NIFTY": "paper"}

    def _arr(self, f):
        if "_hae" not in f.__dict__:
            e9, e21 = f.ema(9, ha=True), f.ema(21, ha=True); ok = f.chop(ha=True) < 50
            f._hae = (I.cross_up(e9, e21) & ok, I.cross_dn(e9, e21) & ok, e9, e21)
        return f._hae

    def entries(self, f, i):
        if not (14 <= f.kclose[i] <= 345): return []
        le, se, _, _ = self._arr(f)
        return [Signal(1, "HA EMA 9 crossed above 21")] if le[i] else ([Signal(-1, "HA EMA 9 crossed below 21")] if se[i] else [])

    def exit_now(self, f, i, pos):
        _, _, e9, e21 = self._arr(f)
        return e9[i] < e21[i] if pos.direction > 0 else e9[i] > e21[i]
