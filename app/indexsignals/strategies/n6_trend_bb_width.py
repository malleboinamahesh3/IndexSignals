from ._trend import TrendRule


class N6(TrendRule):
    id = "N6"; name = "Trend day + wide Bollinger bands"
    source = "Own search (paper)"
    tiers = {"NIFTY": "live", "SENSEX": "paper"}   # 07-Dec: NIFTY positive on 5 yrs of real option prices -> live

    def check(self, f, i, s):
        d = f.day[i]
        ok = f.rsi_dir(i, s) > 60 and f.move_open(i, s) > 0.75 and f.bb_width_pct()[i] > 0.6 and f.prev_dir[d] == s
        return ok, "RSI 60+, day move 0.75x range, wide bands, yesterday same way", ""
