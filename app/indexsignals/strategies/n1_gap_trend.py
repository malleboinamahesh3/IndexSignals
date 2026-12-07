from ._trend import TrendRule, side


class N1(TrendRule):
    id = "N1"; name = "Gap-and-go trend day"
    source = "Own 5-year search (paper: one losing year)"
    tiers = {"NIFTY": "live", "SENSEX": "paper"}   # 07-Dec: NIFTY positive on 5 yrs of real option prices -> live

    def check(self, f, i, s):
        d = f.day[i]
        ok = f.move_open(i, s) > 1.0 and s * f.gap[d] > 0.1
        return ok, f"Gapped {side(s)} {abs(f.gap[d]):.2f}% and moved {f.move_open(i, s):.2f}x range further", ""
