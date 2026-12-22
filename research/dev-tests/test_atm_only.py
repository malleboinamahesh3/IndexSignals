"""22-Dec (user): NIFTY alerts carry ONE strike - ATM only: no ITM line, no 🎯 line, no 💰 budget lines. SENSEX unchanged
(its single ₹180-250 band strike + silent ATM-ref). Auto orders then use the ATM leg (autotrade: legs.get(leg) or t.ref)."""
import os, sys, types, tempfile
from datetime import datetime
os.environ["INDEXSIGNALS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import engine as E
from indexsignals.strategies.base import Signal
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
E.quote_name = lambda c: f"{c['exchange']}:{c['tradingsymbol']}"
def C(k, typ): return {"exchange": "NFO", "tradingsymbol": f"NIFTY{k}{typ}", "strike": k, "lot_size": 65}
calls = []
def mk(atm_only):
    return types.SimpleNamespace(
        _open=lambda sym: [], max_stopouts=0, stopouts=0, market=types.SimpleNamespace(ltp={"NIFTY": (26010.0,)}),
        options=types.SimpleNamespace(pick=lambda sym, spot, d, nw: ("2026-12-29", {"ATM": C(26000, "CE"), "ITM": C(25950, "CE")}), lot={"NIFTY": 65}),
        atm_only=atm_only, strike_band={}, kite=types.SimpleNamespace(quote=lambda names: {n: {"last_price": 150.0, "depth": {"buy": [{"price": 149.8}], "sell": [{"price": 150.0}]}} for n in names}),
        quote_pause=0, max_spread=3.0, _scalp_exit_cfg=lambda: {}, _index_exit_cfg=lambda: {"on": True, "stop": 15, "min_lock": 15, "lock_step": 5},
        ledger=types.SimpleNamespace(new=lambda t: 1), trades=[], option_ltp={}, sweet_on=True, budget_on=True,
        _pick_sweet=lambda t, s: calls.append("sweet"), _pick_budget=lambda t, s: calls.append("budget"), _pick_atm_ref=lambda *a: calls.append("atmref"),
        _notify=lambda t, text, live, kind: None, _entry_text=lambda t, sp: "", _auto=lambda *a: None, _confluence=lambda *a: None)
strat = types.SimpleNamespace(id="B1", name="t", section="index", tiers={"NIFTY": "live"}, tier=lambda sym: "live", one_at_a_time=True,
                              next_week_on_expiry=True, exit_rule=lambda sym: (20, 8, 5), trail_ladder=None, premium_target=None, title="B1-t")
f = types.SimpleNamespace(sym="NIFTY", c=[26010.0])
for atm_only, want_legs, want_calls in ((set(["NIFTY"]), ["ATM"], []), (set(), ["ATM", "ITM"], ["sweet", "budget"])):
    calls.clear(); self = mk(atm_only)
    E.Engine._enter(self, strat, f, Signal(1, "why"), 30, None, datetime(2026, 12, 23, 9, 45))
    t = self.trades[-1] if self.trades else None
    lab = "NIFTY ATM-only (new default)" if atm_only else "old behaviour (setting removed)"
    check(f"{lab}: legs {want_legs}", t is not None and sorted(t.legs) == sorted(want_legs), str(t and list(t.legs)))
    check(f"{lab}: extra lines {want_calls or 'none'}", calls == want_calls, str(calls))
    if atm_only: check("ATM-only: main leg (used by auto orders) is the ATM strike", t.ref.strike == 26000 and t.ref.symbol.endswith("26000CE"))
src = open(E.__file__).read()
check("default setting is NIFTY", 'self.settings.get("atm_only_indices", ["NIFTY"])' in src)
print("\nALL PASSED" if ok else "\nSOME FAILED")
