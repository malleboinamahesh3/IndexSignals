"""Shared helper for the trend-day rules (N-strategies). Entries on 5-minute closes 09:20-14:30
(candles 1..62 of the day), both directions; exit by premium stop/trail or 15:15."""
from .base import Strategy, Signal


class TrendRule(Strategy):
    abstract = True
    jb_from, jb_to = 1, 62

    def check(self, f, i, s):          # return (ok, reason, label)
        raise NotImplementedError

    def entries(self, f, i):
        if not (self.jb_from <= f.jb[i] <= self.jb_to):
            return []
        out = []
        for s in (1, -1):
            ok, why, label = self.check(f, i, s)
            if ok:
                out.append(Signal(s, why, label))
        return out


def side(s):
    return "up" if s > 0 else "down"
