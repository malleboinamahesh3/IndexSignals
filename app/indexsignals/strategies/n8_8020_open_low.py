from ._trend import TrendRule


class N8(TrendRule):
    id = "N8"; name = "80-20 day + open at the extreme"
    source = "Linda Raschke 80-20 + own search (81.0% win on 79 untouched trades)"
    params = ("rsi_min", "bbw_min")
    rsi_min, bbw_min = 60, 0.8

    def check(self, f, i, s):
        d = f.day[i]
        pos = f.pc_pos[d]
        setup = (pos < 0.2) if s > 0 else (pos > 0.8)
        open_ext = (f.day_low[i] >= f.d_open[d] * (1 - 0.0005)) if s > 0 else (f.day_high[i] <= f.d_open[d] * (1 + 0.0005))
        ok = setup and open_ext and f.rsi_dir(i, s) > self.rsi_min and f.bb_width_pct()[i] > self.bbw_min
        what = "low" if s > 0 else "high"
        return ok, (f"Yesterday closed near its {what}; today opened at its {what} and never went back; "
                    f"RSI {f.rsi()[i]:.0f}, Bollinger bands very wide"), ""
