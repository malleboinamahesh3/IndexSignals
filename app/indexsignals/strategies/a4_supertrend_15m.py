from .base import Strategy, Signal


class A4Supertrend15(Strategy):
    """Supertrend(7,3) on 15-min candles flips -> buy in the new direction, only when the day is already
    moving that way by at least half a normal day's range. Exit when it flips back."""
    id = "A4"; name = "Supertrend 7,3 on 15-min + trend filter"
    source = "YouTube _fON8I9r7FM + own trend filter (SENSEX 69.2% win on untouched 2 years)"
    indices = ("SENSEX",)
    tiers = {"SENSEX": "paper"}       # 07-Dec: real option prices (Dhan, 3.5 yrs) -Rs79/trade, 1/4 years -> paper
    params = ("move_min",)
    move_min = 0.5

    def entries(self, f, i):
        if f.kclose[i] % 15 != 14 or not (5 <= f.kclose[i] <= 345):
            return []
        j = f.map15[i]; up, _ = f.supertrend(7, 3.0, tf=15)
        if j < 1: return []
        s = 1 if (up[j] and not up[j - 1]) else (-1 if (not up[j] and up[j - 1]) else 0)
        if s and f.move_open(i, s) > self.move_min:
            return [Signal(s, f"15-min Supertrend(7,3) turned {'up' if s > 0 else 'down'}; day already {f.move_open(i, s):.2f}x range that way")]
        return []

    def exit_now(self, f, i, pos):
        if f.kclose[i] % 15 != 14: return False
        up, _ = f.supertrend(7, 3.0, tf=15); j = f.map15[i]
        return (not up[j]) if pos.direction > 0 else bool(up[j])
