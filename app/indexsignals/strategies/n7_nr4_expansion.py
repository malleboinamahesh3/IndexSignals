from ._trend import TrendRule, side


class N7(TrendRule):
    id = "N7"; name = "NR4 expansion"
    source = "Toby Crabel NR4 + own search (77.1% win on untouched 2 years)"
    params = ("move_min",)
    move_min = 0.75

    def check(self, f, i, s):
        d = f.day[i]
        ok = bool(f.nr4[d]) and f.prev_dir[d] == s and f.move_open(i, s) > self.move_min
        return ok, f"Yesterday was the narrowest of 4 days and closed {side(s)}; today moving {side(s)} {f.move_open(i, s):.2f}x range", ""
