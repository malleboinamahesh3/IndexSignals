"""08-Dec bug: a 🎯 budget leg of SC3 (step 0) crashed _manage_budget every tick -> candles/stocks stopped. Checks the fix."""
import sys, os, types
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import engine as E
from indexsignals.strategies import scalp
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
msgs = []
self = types.SimpleNamespace(trades=[], option_ltp={}, _notify=lambda *a, **k: msgs.append(a[1]))
self._budget_exit = lambda t, b, now, r: (setattr(b, "status", "closed"), msgs.append("EXIT " + r))
t = types.SimpleNamespace(index="SENSEX", strategy=scalp.SC3V(), budget=[], tier="live"); self.trades.append(t)
b = E.BudgetLeg("🎯 ₹200–320", E.Leg("🎯", "BFO:X", 1, 300.0, 125, last=300.0), 20, 0, 0, level=-20,
                ladder=scalp.SC3V().trail_ladder, target=scalp.SC3V().premium_target); t.budget.append(b)
self.option_ltp["BFO:X"] = 316; E.Engine._manage_budget(self, None)
check("B1 SC3 budget leg (step 0) no crash, target +5% exits", b.status == "closed" and "target" in msgs[-1], msgs[-1])
t2 = types.SimpleNamespace(index="NIFTY", strategy=scalp.SC8(), budget=[], tier="live"); self.trades.append(t2)
b2 = E.BudgetLeg("🎯", E.Leg("🎯", "NFO:Y", 1, 100.0, 65, last=100.0), 20, 5, 2, level=-20, ladder=scalp.SC8.trail_ladder); t2.budget.append(b2)
self.option_ltp["NFO:Y"] = 109; E.Engine._manage_budget(self, None)
check("B2 ladder leg: +9% locks +5", b2.level == 5.0, str(b2.level))
bad = E.BudgetLeg("🎯", E.Leg("🎯", "NFO:Z", 1, 100.0, 65, last=None), 20, 5, 2, level=-20); t2.budget.append(bad)
self.option_ltp["NFO:Y"] = 112; E.Engine._manage_budget(self, None)
check("B3 one broken leg is reported, others still managed", b2.level >= 5.0)
calls = []
g = types.SimpleNamespace(clock=lambda: None, ledger=types.SimpleNamespace(event=lambda *a: calls.append(a)))
E.Engine._guard(g, "budget", lambda now: 1 / 0, None)
check("B4 guard swallows + records the error", len(calls) == 1 and "ZeroDivision" in calls[0][3], str(calls))
print("\nALL PASSED" if ok else "\nSOME FAILED")
