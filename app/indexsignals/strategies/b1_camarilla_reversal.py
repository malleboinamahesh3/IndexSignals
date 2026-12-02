from .base import Strategy, Signal


class B1Camarilla(Strategy):
    """Camarilla H3/L3 reversal: a 5-min candle pokes H3 (not H4) and closes back below it as a red candle -> put
    (stop H4, target L3); mirror at L3 for calls. First set-up of the day only."""
    id = "B1"; name = "Camarilla H3/L3 reversal"
    source = "YouTube -J0jxkNZkBs (NIFTY 66.4% win, fails the harsh option model)"
    indices = ("NIFTY",)
    tiers = {"NIFTY": "paper"}

    def entries(self, f, i):
        d = f.day[i]
        if not (1 <= f.jb[i] <= 59) or f.memory.get("cam", {}).get(d): return []
        H3, H4, L3, L4 = f.cam["H3"][d], f.cam["H4"][d], f.cam["L3"][d], f.cam["L4"][d]
        o, h, l, c = f.o[i], f.h[i], f.l[i], f.c[i]
        if h >= H3 and c < H3 and c < o and h < H4:
            f.memory.setdefault("cam", {})[d] = True
            return [Signal(-1, "Rejected at Camarilla H3", index_stop=H4, index_target=L3)]
        if l <= L3 and c > L3 and c > o and l > L4:
            f.memory.setdefault("cam", {})[d] = True
            return [Signal(1, "Bounced at Camarilla L3", index_stop=L4, index_target=H3)]
        return []
