from .base import Strategy, Signal


class A1Oops(Strategy):
    """Larry Williams' Oops: the market opens beyond yesterday's range, then a 1-minute candle closes back inside it.
    Buy in the direction of the return; the idea is wrong if price closes beyond the day's extreme so far."""
    id = "A1"; name = "Oops reversal"
    source = "Larry Williams (69-74% win over 5 years)"
    uses_minutes = True
    params = ("min_gap",)
    min_gap = {"NIFTY": 0.2, "SENSEX": 0.0}       # % beyond yesterday's high/low needed at the open
    exit_k = 360

    def minute_entries(self, f, d, k):
        if not (1 <= k <= 119):                   # 09:16 - 11:14
            return []
        o, h, l, c, mins = f.minute_data(d)
        if k >= len(c) or f.memory.get("oops", {}).get(d):
            return []
        g = self.min_gap[f.sym] / 100
        if o[0] < f.pl[d] * (1 - g) and c[k] > f.pl[d]:
            f.memory.setdefault("oops", {})[d] = True
            return [Signal(1, f"Opened below yesterday's low {f.pl[d]:,.0f} and closed back above it", index_stop=float(l[:k + 1].min()), stop_on_close=True)]
        if o[0] > f.ph[d] * (1 + g) and c[k] < f.ph[d]:
            f.memory.setdefault("oops", {})[d] = True
            return [Signal(-1, f"Opened above yesterday's high {f.ph[d]:,.0f} and closed back below it", index_stop=float(h[:k + 1].max()), stop_on_close=True)]
        return []
