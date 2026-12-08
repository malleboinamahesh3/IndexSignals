"""Stock-option strategies (decided at each minute close from the live StockBook).

S-R1A  real   09:30-10:45  2.5%+ move beyond yesterday's high/low, 4x usual volume, within 0.5% of the day's
                           extreme, breadth >= 75% (<= 25% for puts), NIFTY >= 0.3% the same way.
                           5 years, 218 stocks: 1,060 alerts, 64.5% won.
S-R1B  paper  10:15-11:00  3%+ move, 3.5x volume, breadth >= 60% (<= 40%), NIFTY >= 0.3% the same way.
S-GAP  paper  09:30-10:30  opened 2.5%+ beyond yesterday's close, held that way for 15 minutes on 3x volume,
                           then broke the first 15 minutes' range.
S-WLP  paper  09:24-11:04  (added 07-Dec, PUT only) evening watchlist: stock in a downtrend (close < 50-day avg < 200-day
                           avg) that closed within 3% of its 20-day low. Morning: a 5-min close below the 20-day low,
                           1.5x usual volume, stock down 1%+, breadth <= 40%, and >= 15% of F&O stocks in downtrends.
                           5 yrs (model): 348 alerts, 71% won, Rs446/lot avg; lost in 2023 (bull year) -> paper.
                           REAL Dhan option prices (288 trades): 70.5% won, Rs321/lot; with -30% stop 76%, Rs445.
S-BNC  paper  09:24-11:04  (added 07-Dec, CALL only) bounce after a selloff: yesterday the stock fell 2%+ and closed below
                           its 20-day low while < 30% of F&O stocks closed up. Morning: a 5-min close back above
                           yesterday's high on usual volume. 5 yrs (model): 181 alerts, 63.5% won, Rs298/lot, 5/5 years.
                           REAL prices (110 trades): LOST Rs407/lot with -22% stop; +Rs156 with -30% -> weak, watch.
Both are checked on 5-minute closes (as researched): the FIRST 5-min close beyond the level decides - if a filter
fails then, the stock is skipped for the day.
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
    main_exit = (60, 30, 10, 6)          # 08-Dec: -30% stop (real option prices 65% -> 72% won), user approved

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
    main_exit = (60, 22, 10, 6)          # paper; keeps the old stop (only S-R1A changed 08-Dec)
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


class _FiveMinLevel(StockStrategy):
    """First 5-minute close beyond a level (research: research/scripts/swing_final.py).
    Stop -30% (not -22%): better on both the 5-yr model and real Dhan option prices (08-Dec)."""
    first, last, cap, side = 9, 109, 4, 1
    main_exit = (60, 30, 10, 6)
    rv_min = 1.0
    book = None                              # set by the engine (market-wide context)

    def __init__(self):
        self.seen = set()                    # (date, sym): first crossing already judged today

    def setup(self, st): return False
    def level(self, st): return None
    def filters(self, st, minute, breadth): return True, ""

    def check(self, st, minute, breadth, nifty_chg):
        if (minute + 1) % 5 != 0 or st.lv is None or not self.setup(st): return 0, ""
        lv = self.level(st)
        if lv is None or st.last is None: return 0, ""
        beyond = st.last > lv if self.side > 0 else st.last < lv
        if not beyond: return 0, ""
        key = (st.updated.date() if st.updated else None, st.sym)
        if key in self.seen: return 0, ""
        self.seen.add(key)
        rv = st.rv(minute)
        ok, why = self.filters(st, minute, breadth)
        if rv < self.rv_min or not ok: return 0, ""
        return self.side, why.format(rv=rv)


class WLP(_FiveMinLevel):
    id = "S-WLP"; name = "Watchlist breakdown (put)"; tier = "paper"; side = -1; rv_min = 1.5

    def setup(self, st):
        v = st.lv
        return v["downtrend"] and v["close"] <= v["lo20"] * 1.03

    def level(self, st): return st.lv["lo20"]

    def filters(self, st, minute, breadth):
        dn = self.book.downtrend_share if self.book else None
        c = st.chg()
        if c > -1 or breadth is None or breadth > 40 or dn is None or dn < 15: return False, ""
        return True, (f"{st.sym} broke its 20-day low {st.lv['lo20']:,.2f} (5-min close {st.last:,.2f}, {c:+.1f}%), "
                      f"volume {{rv:.1f}}x usual · downtrend stock from last night's watchlist · breadth {breadth:.0f}% · "
                      f"{dn:.0f}% of F&O stocks in downtrends")


class BNC(_FiveMinLevel):
    id = "S-BNC"; name = "Bounce after selloff (call)"; tier = "paper"; side = 1; rv_min = 1.0

    def setup(self, st):
        v = st.lv; pb = self.book.prev_breadth if self.book else None
        return pb is not None and pb < 30 and v["chg"] <= -2 and v["close"] < v["lo20_y"]

    def level(self, st): return st.lv["high"]

    def filters(self, st, minute, breadth):
        v = st.lv
        return True, (f"{st.sym} back above yesterday's high {v['high']:,.2f} (5-min close {st.last:,.2f}, {st.chg():+.1f}%) "
                      f"after yesterday's {v['chg']:+.1f}% fall below its 20-day low on a selloff day "
                      f"({self.book.prev_breadth:.0f}% of stocks up) · volume {{rv:.1f}}x usual")


def load_stock_strategies(settings):
    cfg = settings.get("stocks", {}).get("strategies", {})
    out = []
    for cls in (R1A, R1B, GapGo, WLP, BNC):
        s = cls()
        c = cfg.get(s.id, {})
        if c.get("enabled", True) is False: continue
        s.tier = c.get("tier", s.tier)
        out.append(s)
    return out
