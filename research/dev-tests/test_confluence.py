"""13-Dec: CF - Confluence alert (NIFTY, paper): 2+ voters same side within 30 min, A1/N8 alone, max 2 open."""
import os, sys, types, tempfile
from datetime import datetime
os.environ["INDEXSIGNALS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import engine as E
from indexsignals.strategies.base import Signal
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
entered = []
self = types.SimpleNamespace(cf=dict(E.CF_DEFAULT), cf_seen={}, trades=[])
self._open = lambda sym=None: [t for t in self.trades if t.status == "open" and (sym is None or t.index == sym)]
def fake_enter(p, f, sig, k, i, now):
    entered.append((p.id, p.cf_trigger, sig.direction, sig.reason, p.tier("NIFTY"), p.exit_rule("NIFTY")))
    self.trades.append(types.SimpleNamespace(strategy=p, index="NIFTY", status="open", direction=sig.direction))
self._enter = fake_enter
from indexsignals.strategies.base import Strategy
class _S(Strategy):
    abstract = True
    def entries(self, f, i): return []
def strat(sid, exits=(20, 8, 5)):
    s = _S(); s.id, s.name, s.tiers, s.exits = sid, sid, {"NIFTY": "live", "SENSEX": "live"}, {"NIFTY": exits}
    return s
F = types.SimpleNamespace(sym="NIFTY"); S = types.SimpleNamespace(sym="SENSEX")
now = datetime(2026, 12, 14, 11, 0)
cf = lambda s, f, d, k: E.Engine._confluence(self, s, f, Signal(d, f"{s.id} rule"), k, None, now)
cf(strat("N4"), F, 1, 100)
check("C1 one voter alone: no CF", entered == [])
cf(strat("N9"), F, -1, 110)
check("C2 other side does not count", entered == [])
cf(strat("N2R", (25, 10, 6)), F, 1, 125)
check("C3 2nd voter same side within 30 min -> CF", len(entered) == 1 and entered[0][1] == "N2R" and entered[0][2] == 1, entered)
check("C4 CF is paper, copies the trigger's exits, reason lists voters", entered[0][4] == "paper" and entered[0][5] == (25, 10, 6)
      and "N2R + N4" in entered[0][3], entered[0][3])
cf(strat("A5"), F, 1, 200)
check("C5 voter after the window: alone -> no CF", len(entered) == 1)
cf(strat("A1"), F, -1, 210)
check("C6 specialist A1 alone -> CF (2nd open)", len(entered) == 2 and entered[1][1] == "A1")
cf(strat("N8"), F, 1, 215)
check("C7 max 2 CF open -> N8 skipped", len(entered) == 2)
self.trades[0].status = "closed"
cf(strat("N8"), F, 1, 220)
check("C8 after one closes, N8 -> CF", len(entered) == 3 and entered[2][1] == "N8")
cf(strat("N4"), S, 1, 100); cf(strat("N9"), S, 1, 105)
check("C9 SENSEX untouched", len(entered) == 3)
cf(strat("P1"), F, 1, 221)
check("C10 non-voter ignored", len(entered) == 3)
self.cf["on"] = False; self.trades[1].status = "closed"; cf(strat("A1"), F, 1, 230)
check("C11 switched off", len(entered) == 3)
print("\nALL PASSED" if ok else "\nSOME FAILED")
