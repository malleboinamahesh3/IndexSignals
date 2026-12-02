from .base import Strategy, Signal


class IXBreadth(Strategy):
    """Breadth thrust (from TradeAlerts IX): between 10:01 and 10:16, if at least 65% of F&O stocks are above
    yesterday's close and the index is up 0.2%+ since 09:15 -> buy call (35% / -0.2% -> buy put). Once a day per index.
    Needs live breadth from the stock section (frame.breadth(d, k))."""
    id = "IX"; name = "Breadth thrust"
    source = "TradeAlerts IX, 5 years: SENSEX 69.6% won, NIFTY 66.5%"
    tiers = {"SENSEX": "live", "NIFTY": "live"}
    exits = {"SENSEX": (20, 8, 5), "NIFTY": (25, 10, 6)}
    uses_minutes = True
    exit_k = 360
    first_min, last_min, br_call, br_put, move = 46, 61, 65.0, 35.0, 0.2

    def minute_entries(self, f, d, k):
        if not (self.first_min <= k <= self.last_min): return []
        fn = getattr(f, "breadth", None)
        if fn is None: return []
        mem = f.memory.setdefault("ix", {})
        if mem.get(d): return []
        o, h, l, c, mins = f.minute_data(d)
        if k >= len(c): return []
        br = fn(d, k)
        if br is None: return []
        mv = (c[k] - c[0]) / f.pc[d] * 100
        if br >= self.br_call and mv >= self.move:
            mem[d] = True
            return [Signal(1, f"{br:.0f}% of F&O stocks up and {f.sym} {mv:+.2f}% since 09:15")]
        if br <= self.br_put and mv <= -self.move:
            mem[d] = True
            return [Signal(-1, f"only {br:.0f}% of F&O stocks up and {f.sym} {mv:+.2f}% since 09:15")]
        return []
