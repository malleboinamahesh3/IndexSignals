import numpy as np
from .base import Strategy, Signal, fresh


class A2DDNifty(Strategy):
    """DD Nifty 4-indicator system on regular 5-min candles: Supertrend(10,3) up, RSI(14) > 70, close above the
    day's pivot and above the upper Bollinger band (all four on a closed candle) -> buy call; mirror for put.
    Exit when Supertrend flips."""
    id = "A2"; name = "DD Nifty 4-indicator"
    source = "YouTube DD Nifty (SENSEX 66.9% win over 5 years); NIFTY on paper"
    tiers = {"SENSEX": "live", "NIFTY": "paper"}
    exits = {"SENSEX": (20, 8, 5), "NIFTY": (25, 10, 6)}
    first_k = 9                                    # first closed candle 09:20

    def _cond(self, f):
        if "_dd" not in f.__dict__:
            up, _ = f.supertrend(10, 3.0); r = f.rsi(); bu, _, bl = f.bollinger(); P = f.pivot[f.day]
            f._dd = (up & (r > 70) & (f.c > P) & (f.c > bu), ~up & (r < 30) & (f.c < P) & (f.c < bl))
        return f._dd

    def entries(self, f, i):
        le, se = self._cond(f)
        if fresh(le, i): return [Signal(1, f"Supertrend up, RSI {f.rsi()[i]:.0f}, above pivot and upper Bollinger band")]
        if fresh(se, i): return [Signal(-1, f"Supertrend down, RSI {f.rsi()[i]:.0f}, below pivot and lower Bollinger band")]
        return []

    def exit_now(self, f, i, pos):
        up, _ = f.supertrend(10, 3.0)
        return (not up[i]) if pos.direction > 0 else bool(up[i])
