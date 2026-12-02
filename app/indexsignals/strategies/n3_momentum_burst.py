from ._trend import TrendRule, side


class N3(TrendRule):
    id = "N3"; name = "Momentum burst"
    source = "Own 5-year search (RSI>60: 72.5% win, RSI>70: 73.1% on untouched 2 years)"
    params = ("rsi_min", "rsi_strong", "move_min", "vix_rise")
    rsi_min, rsi_strong, move_min, vix_rise = 60, 70, 0.75, 0.5

    def check(self, f, i, s):
        d = f.day[i]; r = f.rsi_dir(i, s)
        ok = r > self.rsi_min and f.move_open(i, s) > self.move_min and (f.vix[i] - f.vix0[d]) > self.vix_rise
        return ok, (f"RSI {f.rsi()[i]:.0f}, day move {side(s)} {f.move_open(i, s):.2f}x range, "
                    f"VIX up {f.vix[i] - f.vix0[d]:.2f} since open"), ("STRONG" if r > self.rsi_strong else "normal")
