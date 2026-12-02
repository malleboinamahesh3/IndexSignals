from .base import Strategy, Signal


class B2ORB30(Strategy):
    """30-min opening range; a 30-min candle closes beyond the range by 40% of its size -> trade that way
    (stop: other side of the range), only when the day is moving that way by 0.5x range."""
    id = "B2"; name = "Opening range 30-min + 40% buffer"
    source = "YouTube TradeHull + own trend filter (paper)"
    indices = ("NIFTY",)
    tiers = {"NIFTY": "paper"}

    def entries(self, f, i):
        d = f.day[i]; k = f.kclose[i]
        if k < 59 or (k - 59) % 30 or k > 345 or f.memory.get("orb", {}).get(d): return []
        o, h, l, c, mins = f.minute_data(d)
        hi, lo = h[:30].max(), l[:30].min(); rng = hi - lo; cc = c[k]
        s = 1 if cc > hi + 0.4 * rng else (-1 if cc < lo - 0.4 * rng else 0)
        if s:
            f.memory.setdefault("orb", {})[d] = True
            if f.move_open(i, s) > 0.5:
                return [Signal(s, "30-min candle closed beyond the opening range + 40% buffer", index_stop=lo if s > 0 else hi)]
        return []
