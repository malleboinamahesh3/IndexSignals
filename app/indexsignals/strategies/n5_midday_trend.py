from ._trend import TrendRule, side


class N5(TrendRule):
    id = "N5"; name = "Mid-day trend"
    source = "Own 5-year search (77.1% win on untouched 2 years)"
    jb_from, jb_to = 13, 36          # 10:15-12:15 closes
    params = ("move_min", "near_ext")
    move_min, near_ext = 1.0, 0.15

    def check(self, f, i, s):
        ok = f.move_open(i, s) > self.move_min and f.from_extreme(i, s) < self.near_ext
        return ok, f"Mid-day: day move {side(s)} {f.move_open(i, s):.2f}x range and price at the day's {'high' if s > 0 else 'low'}", ""
