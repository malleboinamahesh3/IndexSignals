from ._trend import TrendRule


class N4(TrendRule):
    id = "N4"; name = "Extension at the day's extreme (15-min RSI)"
    source = "Own 5-year search (paper: weaker years)"
    tiers = {"NIFTY": "live", "SENSEX": "paper"}   # 07-Dec: NIFTY positive on 5 yrs of real option prices -> live

    def check(self, f, i, s):
        ok = f.rsi_dir(i, s, tf=15) > 70 and f.move_open(i, s) > 1.0 and f.from_extreme(i, s) < 0.15
        return ok, "15-min RSI beyond 70/30, day move over 1x range, at the day's extreme", ""
