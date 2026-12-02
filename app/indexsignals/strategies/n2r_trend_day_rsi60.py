from ._trend import TrendRule, side


class N2R(TrendRule):
    id = "N2R"; name = "Trend day + RSI 60"
    source = "Own 5-year search + user's RSI-60 idea (72.6% win on untouched 2 years)"
    params = ("rsi_min", "move_min", "chop_max")
    rsi_min, move_min, chop_max = 60, 0.75, 45

    def check(self, f, i, s):
        d = f.day[i]
        ok = (f.rsi_dir(i, s) > self.rsi_min and f.move_open(i, s) > self.move_min and f.chop()[i] < self.chop_max
              and f.prev_dir[d] == s)
        return ok, (f"Day move {side(s)} {f.move_open(i, s):.2f}x normal range, RSI {f.rsi()[i]:.0f}, "
                    f"Choppiness {f.chop()[i]:.0f}, yesterday also {side(s)}"), ""
