"""Stock-option strategies (decided at each minute close from the live StockBook).

S-R1A  real   09:30-10:45  2.5%+ move beyond yesterday's high/low, 4x usual volume, within 0.5% of the day's
                           extreme, breadth >= 75% (<= 25% for puts), NIFTY >= 0.3% the same way.
                           5 years, 218 stocks: 1,060 alerts, 64.5% won.
S-R1B  paper  10:15-11:00  3%+ move, 3.5x volume, breadth >= 60% (<= 40%), NIFTY >= 0.3% the same way.
S-GAP  paper  09:30-10:30  opened 2.5%+ beyond yesterday's close, held that way for 15 minutes on 3x volume,
                           then broke the first 15 minutes' range.
"""
from dataclasses import dataclass


@dataclass
class StockSignal:
    strategy: str
    sym: str
    direction: int
    reason: str
    score: float


class StockStrategy:
    id = ""; name = ""; tier = "paper"; first = 0; last = 0; cap = 4
    main_exit = (60, 22, 10, 6)          # target %, stop %, trail step %, trail gap %
    runner_exit = (None, 30, 20, 10)

    def check(self, st, minute, breadth, nifty_chg):
        return 0, ""


class R1A(StockStrategy):
    id = "S-R1A"; name = "Early momentum (R1, grade A)"; tier = "live"; first = 15; last = 90; cap = 4
    chg, rv, br, nifty, dist = 2.5, 4.0, 75, 0.3, 0.5

    def check(self, st, minute, breadth, nifty_chg):
        if breadth is None or nifty_chg is None: return 0, ""
        c, rv = st.chg(), st.rv(minute)
        if rv < self.rv: return 0, ""
        if c >= self.chg and st.last > st.prev_high and st.from_high() <= self.dist and breadth >= self.br and nifty_chg >= self.nifty:
            return 1, (f"{st.sym} up {c:+.1f}%, above yesterday's high {st.prev_high:,.2f}, volume {rv:.1f}x usual, "
                       f"near the day's high · breadth {breadth:.0f}% · NIFTY {nifty_chg:+.2f}%")
        if c <= -self.chg and st.last < st.prev_low and st.from_low() <= self.dist and breadth <= 100 - self.br and nifty_chg <= -self.nifty:
            return -1, (f"{st.sym} down {c:+.1f}%, below yesterday's low {st.prev_low:,.2f}, volume {rv:.1f}x usual, "
                        f"near the day's low · breadth {breadth:.0f}% · NIFTY {nifty_chg:+.2f}%")
        return 0, ""


class R1B(R1A):
    id = "S-R1B"; name = "Momentum (R1, grade B)"; tier = "paper"; first = 60; last = 105; cap = 4
    chg, rv, br, nifty, dist = 3.0, 3.5, 60, 0.3, 0.5


class GapGo(StockStrategy):
    id = "S-GAP"; name = "Gap and go"; tier = "paper"; first = 15; last = 75; cap = 2
    gap, rv = 2.5, 3.0

    def check(self, st, minute, breadth, nifty_chg):
        if st.open is None or st.p14 is None or st.first15_high is None: return 0, ""
        g = (st.open / st.prev_close - 1) * 100
        if st.rv(minute) < self.rv: return 0, ""
        if g >= self.gap and st.p14 > st.open and st.last > st.first15_high:
            return 1, f"{st.sym} opened {g:+.1f}% up, held it for 15 minutes on heavy volume, broke the first 15-min high {st.first15_high:,.2f}"
        if g <= -self.gap and st.p14 < st.open and st.last < st.first15_low:
            return -1, f"{st.sym} opened {g:+.1f}% down, held it for 15 minutes on heavy volume, broke the first 15-min low {st.first15_low:,.2f}"
        return 0, ""


def load_stock_strategies(settings):
    cfg = settings.get("stocks", {}).get("strategies", {})
    out = []
    for cls in (R1A, R1B, GapGo):
        s = cls()
        c = cfg.get(s.id, {})
        if c.get("enabled", True) is False: continue
        s.tier = c.get("tier", s.tier)
        out.append(s)
    return out
