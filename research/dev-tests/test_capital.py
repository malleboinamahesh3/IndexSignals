"""29-Dec capital test (user): each auto book runs SHADOW orders on its own virtual capital (₹25,000) from 01-Jan to 31-Jan.
C1 2 NIFTY lots while the balance can pay; C2 a closed trade changes the balance (start + closed shadow P&L);
C3 fewer lots when the balance can't pay for all; C4 SENSEX 4 lots; C5 balance below 1 lot -> STOPPED + Telegram, later
signals skipped; C6 books separate; C7 outside the dates / in LIVE mode: normal lots; C8 day-by-day statement;
C9 end-of-day Telegram line; C10 survives a restart (balance from the database); C11 dashboard API + settings validation."""
import os, sys, tempfile, types, time
from datetime import datetime
os.environ["INDEXSIGNALS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals.autotrade import AutoTrader, SimBroker
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
PX = {"p": 180.0}; CLK = {"t": datetime(2027, 1, 4, 10, 0)}; MS = []
db = tempfile.mktemp(suffix=".db")
CAP = {"on": True, "start": 25000, "from": "2027-01-01", "to": "2027-01-31", "lots": {"NIFTY": 2, "SENSEX": 4}}
S = {"auto": {"mode": "shadow", "strategies": ["SC7M"], "entry_wait_s": 0, "exit_wait_s": 0, "capital": dict(CAP), "max_trades": 99, "max_daily_loss": 4000},
     "auto_index": {"strategies": ["B1"], "entry_wait_s": 0, "exit_wait_s": 0, "capital": dict(CAP), "max_trades": 99, "max_daily_loss": 4000}}
mk = lambda book: AutoTrader(S, lambda: CLK["t"], lambda tx, tg: MS.append((book, tx, tg)), lambda s: PX["p"],
                             lambda s: (PX["p"], PX["p"] - 0.5, PX["p"]), broker=SimBroker(lambda s: PX["p"]), db_path=db, book=book)
ix = mk("index"); sc = mk("scalp")
def trade(tid, sid, idx="NIFTY", lot=65):
    L = types.SimpleNamespace(symbol=f"{'NFO' if idx == 'NIFTY' else 'BFO'}:{idx}27J0525000CE", lot=lot, entry=PX["p"])
    st = types.SimpleNamespace(id=sid, section="index", premium_target=None, trail_ladder=None)
    return types.SimpleNamespace(id=tid, strategy=st, index=idx, legs={"ATM": L}, ref=L, stop=20, step=0, gap=0, ladder=((15, 15), (25, 20)), target=None, own_exit=True)
def run_trade(bk, t, exit_px):
    bk.on_signal(t, CLK["t"]); bk.tick(CLK["t"])
    p = [x for x in bk.positions if x.trade_id == t.id][0]
    PX["p"] = exit_px
    for _ in range(10):
        bk.tick(CLK["t"])
        if p.state == "CLOSED": break
        time.sleep(0.05)
    if p.state != "CLOSED":
        bk.manual_close(p.id)
        for _ in range(10):
            bk.tick(CLK["t"])
            if p.state == "CLOSED": break
            time.sleep(0.2)
    return p
p1 = run_trade(ix, trade(1, "B1"), 140.0)                         # 2 lots, stopped near -20%
check("C1 balance ₹25,000 -> 2 NIFTY lots (130 qty) at ₹180", p1.qty == 130, p1.qty)
st = ix.capital_state()
check("C2 closed trade changes the balance (start + closed shadow P&L)", abs(st["balance"] - (25000 + p1_rs if (p1_rs := (p1.exit_price - p1.fill) * p1.filled - 60) else 0)) < 1 and st["trades"] == 1,
      f"{st['balance']} pnl {st['pnl']}")
check("C2b daily loss limit ₹4,000 stops the book for the day after a -₹5,260 trade", ix.halted and "daily loss limit" in ix.halted, ix.halted)
ix.halted = None; ix.realised = 0
PX["p"] = 180.0; bal = st["balance"]; p2 = run_trade(ix, trade(2, "B1"), 100.0); ix.halted = None; ix.realised = 0
check("C3 balance below 2 lots' cost -> 1 lot", bal < 23400 and p2.qty == 65, f"bal {bal:.0f} qty {p2.qty}")
PX["p"] = 200.0; bal3 = ix.capital_state()["balance"]; p3 = run_trade(ix, trade(3, "B1", "SENSEX", 20), 230.0); ix.halted = None; ix.realised = 0
check("C4 SENSEX: 4 lots, or fewer if the balance can't pay (₹200 x 20 = ₹4,000 a lot)", p3.qty == 20 * min(4, int(bal3 // 4000)), f"bal {bal3:.0f} qty {p3.qty}")
bal = ix.capital_state()["balance"]; PX["p"] = 180.0
# drive the balance below 1 NIFTY lot (₹11,700)
while ix.capital_state()["balance"] >= 11700:
    PX["p"] = 180.0; pp = run_trade(ix, trade(int(time.time() * 1000) % 100000, "B1"), 60.0); ix.halted = None; ix.realised = 0
MS.clear(); PX["p"] = 180.0; n0 = len(ix.positions); ix.halted = None; ix.realised = 0
ix.on_signal(trade(99, "B1"), CLK["t"])
stopped = ix._cap().get("stopped")
check("C5 balance below 1 lot -> test STOPPED + Telegram, no order", stopped and len(ix.positions) == n0 and any("STOPPED" in tx and tg for _, tx, tg in MS), str(stopped))
MS.clear(); ix.on_signal(trade(100, "B1"), CLK["t"])
check("   ...and later signals are skipped", len(ix.positions) == n0 and any("capital test stopped" in tx for _, tx, _ in MS))
PX["p"] = 180.0; q = run_trade(sc, trade(200, "SC7M"), 200.0)
check("C6 scalp book has its own ₹25,000 (2 lots) and balance", q.qty == 130 and sc.capital_state()["trades"] == 1 and sc.capital_state()["balance"] > 25000, sc.capital_state()["balance"])
CLK["t"] = datetime(2027, 2, 2, 10, 0); PX["p"] = 180.0; sc.cfg["lots"] = 1; q2 = run_trade(sc, trade(201, "SC7M"), 190.0)
check("C7 after the test dates: normal lots (1)", q2.qty == 65 and not sc.capital_on(), q2.qty)
CLK["t"] = datetime(2027, 1, 4, 15, 20)
d = sc.capital_state()["days"]
check("C8 day-by-day statement (date, trades, won, P&L, running balance)", d and d[0]["day"] == "2027-01-04" and d[0]["trades"] == 1 and d[0]["balance"] == sc.capital_state()["balance"], str(d))
MS.clear(); sc.capital_day_report()
check("C9 end-of-day Telegram line with today and balance", any("Capital test · SCALP" in tx and "balance" in tx and tg for _, tx, tg in MS), str(MS[-1:]))
sc2 = mk("scalp")
check("C10 restart: balance comes back from the database", abs(sc2.capital_state()["balance"] - sc.capital_state()["balance"]) < 0.01)
# dashboard
from indexsignals import dashboard as D
import json
eng = types.SimpleNamespace(auto=sc2, auto_index=ix, strategies=[])
app = D.create_app(eng, []); cl = app.test_client()
r = cl.get("/api/auto?book=scalp").get_json()
check("C11 /api/auto returns the capital card data", r.get("capital", {}).get("on") and r["capital"]["balance"] == sc2.capital_state()["balance"] and r["saved"]["capital"]["start"] == 25000)
bad = cl.post("/api/auto/settings", data=json.dumps({"book": "scalp", "capital": {"on": True, "start": 25000, "from": "2027-02-01", "to": "2027-01-01", "lots_nifty": 2, "lots_sensex": 4}})).get_json()
good = cl.post("/api/auto/settings", data=json.dumps({"book": "index", "capital": {"on": True, "start": 30000, "from": "2027-01-01", "to": "2027-01-31", "lots_nifty": 2, "lots_sensex": 4, "reset": True}})).get_json()
check("    settings: bad dates refused, good ones saved (and reset clears 'stopped')", not bad["ok"] and good["ok"] and ix._cap()["start"] == 30000 and not ix._cap()["stopped"], f"{bad['msg']} | {good['msg']}")
print("\nALL PASSED" if ok else "\nSOME FAILED")
