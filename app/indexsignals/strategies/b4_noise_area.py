import numpy as np
from .base import Strategy, Signal


class B4NoiseArea(Strategy):
    """Noise area (Zarattini, Aziz, Barbon 2024): band = open/yesterday's close +/- 1.5 x the average move from
    the open at this time of day over the last 14 days. Checked every 30 minutes: close outside -> trade; exit
    when back inside. SENSEX only (paper)."""
    id = "B4"; name = "Noise-area momentum"
    source = "Zarattini et al. 2024 (paper)"
    indices = ("SENSEX",)
    tiers = {"SENSEX": "paper"}
    exits = {"SENSEX": (25, 10, 6)}
    vm = 1.5

    def _sig(self, f, d):
        cache = f.__dict__.setdefault("_noise", {})
        if d not in cache:
            moves = []
            for dd in range(max(0, d - 14), d):
                o, h, l, c, m = f.minute_data(dd)
                if len(c) == 375: moves.append(np.abs(c / o[0] - 1))
            cache[d] = np.mean(moves, 0) * self.vm if len(moves) == 14 else None
        return cache[d]

    def _bands(self, f, d):
        sig = self._sig(f, d)
        if sig is None: return None
        o, h, l, c, m = f.minute_data(d)
        return max(o[0], f.pc[d]) * (1 + sig), min(o[0], f.pc[d]) * (1 - sig)

    def entries(self, f, i):
        d = f.day[i]; k = f.kclose[i]
        if (k + 1) % 30 or k < 29 or k > 329: return []
        b = self._bands(f, d)
        if b is None: return []
        up, lo = b; c = f.minute_data(d)[3]; j = k + 1
        if j >= len(c): return []
        if c[j] > up[j]: return [Signal(1, "Closed above the noise band")]
        if c[j] < lo[j]: return [Signal(-1, "Closed below the noise band")]
        return []

    def exit_now(self, f, i, pos):
        d = f.day[i]; k = f.kclose[i]
        if (k + 1) % 30: return False
        b = self._bands(f, d); c = f.minute_data(d)[3]; j = k + 1
        if b is None or j >= len(c): return False
        return c[j] < b[0][j] if pos.direction > 0 else c[j] > b[1][j]
