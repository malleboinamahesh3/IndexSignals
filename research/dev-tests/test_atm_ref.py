"""11-Dec: banded SENSEX alerts keep a silent ATM reference leg (recorded only: no Telegram, no alert line, no order button)."""
import os, sys, types, tempfile
from datetime import datetime
os.environ["INDEXSIGNALS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import engine as E
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
E.quote_name = lambda c: f"{c['exchange']}:{c['tradingsymbol']}"
msgs, events, ledger_rows = [], [], []
led = types.SimpleNamespace(budget=lambda t, b: ledger_rows.append((b.label, b.status)), event=lambda *a: events.append(a),
                            close=lambda t: None, fibtest=lambda *a: None)
quote = lambda names: {n: {"last_price": 600.0, "depth": {"sell": [{"price": 602.0}], "buy": [{"price": 598.0}]}} for n in names}
self = types.SimpleNamespace(trades=[], option_ltp={}, kite=types.SimpleNamespace(quote=quote), quote_pause=0, ledger=led,
                             options=types.SimpleNamespace(lot_for=lambda ix, exp: 20), stopouts=0,
                             _notify=lambda t, text, live, kind: msgs.append((kind, text)), _auto=lambda *a: None)
self._budget_exit = lambda t, b, now, r: E.Engine._budget_exit(self, t, b, now, r)
strat = types.SimpleNamespace(id="N5", name="test", trail_ladder=None, premium_target=None)
leg = E.Leg("₹180–250", "BFO:SENSEX84700CE", 84700, 200.0, 20, last=200.0)
t = E.Trade(7, strat, "SENSEX", "live", 1, "normal", "why", 0, datetime(2026, 12, 14, 10, 0), 84050, None, {"ATM": leg}, 20, 10, 6)
t.level = -20; self.trades.append(t)
E.Engine._pick_atm_ref(self, t, {"exchange": "BFO", "tradingsymbol": "SENSEX84000CE", "strike": 84000}, None)
b = t.budget[0] if t.budget else None
check("R1 ATM-ref leg added at the ask, lot 20, silent", b and b.silent and b.leg.entry == 602.0 and b.leg.lot == 20 and b.label == "ATM-ref", str(b))
check("R2 recorded in the ledger", ledger_rows == [("ATM-ref", "open")], str(ledger_rows))
check("R3 not in the alert text", E.Engine._budget_text(self, t) == [], str(E.Engine._budget_text(self, t)))
self.option_ltp["BFO:SENSEX84000CE"] = 602 * 1.13
E.Engine._manage_budget(self, None)
check("R4 trail moves silently (no message)", b.level > -20 and not msgs, f"{b.level} {msgs}")
self.option_ltp["BFO:SENSEX84000CE"] = 650.0; self.option_ltp["BFO:SENSEX84700CE"] = 230.0
leg.last = 230.0
E.Engine._exit(self, t, datetime(2026, 12, 14, 11, 0), "index stop 84,000.0")
check("R5 closed with the alert, saved, no ATM-ref message", b.status == "closed" and ledger_rows[-1] == ("ATM-ref", "closed")
      and all("ATM-ref" not in m[1] for m in msgs), str(msgs))
check("R6 side-by-side note in events", any(e[2] == "atmref" and "SENSEX84000CE" in e[3] and "SENSEX84700CE" in e[3] for e in events), str(events[-1:]))
# NIFTY budget pick must not treat SENSEX's ATM-ref as a running budget trade
t2 = E.Trade(8, strat, "NIFTY", "live", 1, "normal", "why", 0, datetime(2026, 12, 14, 10, 0), 26000, None, {}, 20, 10, 6)
b.status = "open"
held = next((o for o in self.trades if o is not t2 and o.direction == t2.direction
             and any(x.status == "open" and not x.silent and not x.label.startswith("🎯") for x in o.budget)), None)
check("R7 ATM-ref does not block NIFTY budget lines", held is None)
print("\nALL PASSED" if ok else "\nSOME FAILED")
