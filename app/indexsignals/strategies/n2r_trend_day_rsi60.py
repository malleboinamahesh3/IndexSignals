from ._trend import TrendRule, side


class N2R(TrendRule):
    """Trend day: RSI > 60 that way, day moved 0.75x its normal range, yesterday closed the same way, plus a calm-trend
    filter. 13-Dec: N6 merged in - option "band_filter": "chop" (default, Choppiness < 45 = N2R), "bands" (Bollinger
    width > 0.6% = old N6), "either" (one of the two)."""
    id = "N2R"; name = "Trend day + RSI 60"
    source = "Own 5-year search + user's RSI-60 idea (72.6% win on untouched 2 years); N6 (wide bands) merged in as an option"
    params = ("rsi_min", "move_min", "chop_max", "band_filter", "bbw_min")
    rsi_min, move_min, chop_max = 60, 0.75, 45
    band_filter, bbw_min = "chop", 0.6

    def check(self, f, i, s):
        d = f.day[i]
        base = f.rsi_dir(i, s) > self.rsi_min and f.move_open(i, s) > self.move_min and f.prev_dir[d] == s
        if not base: return False, "", ""
        calm = f.chop()[i] < self.chop_max
        wide = f.bb_width_pct()[i] > self.bbw_min
        mode = str(self.band_filter).lower()
        ok = wide if mode == "bands" else (calm or wide) if mode == "either" else calm
        if not ok: return False, "", ""
        what = (f"Choppiness {f.chop()[i]:.0f}" if calm and mode != "bands" else "wide Bollinger bands")
        return True, (f"Day move {side(s)} {f.move_open(i, s):.2f}x normal range, RSI {f.rsi()[i]:.0f}, "
                      f"{what}, yesterday also {side(s)}"), ""
