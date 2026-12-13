"""13-Dec: your own stop-loss / minimum-profit lock for LIVE scalp trades (settings auto.scalp_exit)."""
import os, sys, types, tempfile
from datetime import datetime
os.environ["INDEXSIGNALS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals.strategies.base import scalp_exit_plan, trail_level, scalp_exit_text
from indexsignals import engine as E
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
stop, step, gap, lad, tgt = scalp_exit_plan({"stop": 15, "min_lock": 5, "lock_step": 5})
lv = lambda b: trail_level(b, stop, step, gap, lad)
check("L1 below +5%: stop -15%", lv(4.9) == -15, lv(4.9))
check("L2 crosses +5%: +5% locked", lv(5.0) == 5 and lv(8) == 5, (lv(5), lv(8)))
check("L3 +10% / +14.9%: still +5%", lv(10) == 5 and lv(14.9) == 5)
check("L4 +15% -> +10%, +20% -> +15%, +31% -> +25%", (lv(15), lv(20), lv(31)) == (10, 15, 25), (lv(15), lv(20), lv(31)))
check("L5 no fixed target", tgt is None)
check("L6 switched off -> None", scalp_exit_plan({"on": False}) is None)
s2 = scalp_exit_plan({"stop": 20, "min_lock": 3, "lock_step": 2})
lv2 = lambda b: trail_level(b, s2[0], s2[1], s2[2], s2[3])
check("L7 min 3 every 2: +3->3, +7->5, +9->7", (lv2(3), lv2(6.9), lv2(7), lv2(9)) == (3, 3, 5, 7), (lv2(3), lv2(6.9), lv2(7), lv2(9)))
print(scalp_exit_text(stop, lad, step))
# the alert itself follows it: +8% then back to +5% sells
msgs = []
self = types.SimpleNamespace(option_ltp={}, _notify=lambda t, text, live, kind: msgs.append(kind), _fib_update=lambda *a: None)
exits = []
self._exit = lambda t, now, why: (exits.append(why), setattr(t, "status", "closed"))
self._open = lambda: [t]
leg = E.Leg("ATM", "NFO:NIFTYX", 26000, 100.0, 65, last=100.0)
strat = types.SimpleNamespace(id="SC7M", name="t", trail_ladder=((5, 3),), premium_target=5)
t = E.Trade(1, strat, "NIFTY", "live", 1, "x", "y", 0, datetime(2026, 12, 14, 10), 26000, None, {"ATM": leg}, stop, step, gap,
            ladder=lad, target=tgt, own_exit=True)
t.level = -stop
for px in (103, 105.5, 108, 106, 105.0):
    self.option_ltp["NFO:NIFTYX"] = px; E.Engine._manage_premiums(self, None)
    if exits: break
check("E1 strategy's +5% target ignored, +5% locked, back to 105 sells", exits == ["trailing stop (+5% locked)"] and px == 105.0, (exits, px))
# auto order takes the alert's rule
from indexsignals import autotrade as A
print("lots default", A.DEFAULTS["lots"], "scalp_exit", A.DEFAULTS["scalp_exit"])
print("\nALL PASSED" if ok else "\nSOME FAILED")
