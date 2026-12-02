from ._trend import TrendRule, side


class N9(TrendRule):
    id = "N9"; name = "Extended trend"
    source = "Own 5-year search (74.8% win on untouched 2 years)"
    params = ("vwap_atr", "move_min", "near_ext", "bbw_min")
    vwap_atr, move_min, near_ext, bbw_min = 3.0, 1.0, 0.15, 0.8

    def check(self, f, i, s):
        ok = (f.vwap_atr(i, s) > self.vwap_atr and f.move_close(i, s) > self.move_min and f.from_extreme(i, s) < self.near_ext
              and f.bb_width_pct()[i] > self.bbw_min)
        return ok, (f"{f.vwap_atr(i, s):.1f} ATR {'above' if s > 0 else 'below'} VWAP, {f.move_close(i, s):.2f}x range from "
                    f"yesterday's close, at the day's {'high' if s > 0 else 'low'}"), ""
