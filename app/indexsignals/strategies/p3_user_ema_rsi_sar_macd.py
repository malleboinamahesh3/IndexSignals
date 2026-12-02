import numpy as np
from .. import indicators as I
from .base import Strategy, Signal


class P3UserCombo(Strategy):
    """The user's original set-up on Heikin Ashi 5-min: EMA 9 crosses EMA 20 (or within 2 candles after the cross),
    Parabolic SAR below candles, MACD histogram above 0, RSI above 50 and above its average -> call (mirror for put).
    Exit when SAR flips or the EMAs cross back. Paper only."""
    id = "P3"; name = "Your EMA-RSI-SAR-MACD (Heikin Ashi)"
    source = "User's chart set-up (paper; failed the 5-year test)"
    tiers = {"NIFTY": "paper", "SENSEX": "paper"}

    def _arr(self, f):
        if "_usr" not in f.__dict__:
            e9, e20 = f.ema(9, ha=True), f.ema(20, ha=True); r = f.rsi(ha=True); rm = I.ema(np.nan_to_num(r, nan=50), 20)
            _, _, hist = f.macd(ha=True); _, sb = f.psar(ha=True)
            cu, cd = I.cross_up(e9, e20), I.cross_dn(e9, e20)
            le = cu & sb & (hist > 0) & (r > 50) & (r > rm); se = cd & ~sb & (hist < 0) & (r < 50) & (r < rm)
            for lag in (1, 2):
                le |= I.shift(cu.astype(float), lag).astype(bool) & (e9 > e20) & sb & (hist > 0) & (r > 50) & (r > rm)
                se |= I.shift(cd.astype(float), lag).astype(bool) & (e9 < e20) & ~sb & (hist < 0) & (r < 50) & (r < rm)
            f._usr = (le, se, e9, e20, sb)
        return f._usr

    def entries(self, f, i):
        if not (14 <= f.kclose[i] <= 345): return []
        le, se = self._arr(f)[:2]
        return [Signal(1, "EMA 9>20, SAR below, MACD+, RSI>50")] if le[i] else ([Signal(-1, "EMA 9<20, SAR above, MACD-, RSI<50")] if se[i] else [])

    def exit_now(self, f, i, pos):
        _, _, e9, e20, sb = self._arr(f)
        return (not sb[i]) or e9[i] < e20[i] if pos.direction > 0 else sb[i] or e9[i] > e20[i]
