"""29-Dec fixes. R1-R3: alert rows left 'open' by an earlier copy - today's closed at the current price, older ones without a
price, nothing else touched. R4-R5: SHADOW auto positions likewise (live ones never). R6: the Kite login wait gives up at
15:30 / next day (SystemExit) so a stuck holiday copy can't block the next day's start."""
import os, sys, types, tempfile, sqlite3, threading, time
from datetime import datetime
os.environ["INDEXSIGNALS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import engine as E, autotrade as A, auth, config
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
db = os.path.join(tempfile.mkdtemp(), "t.db"); L = E.Ledger(db); con = sqlite3.connect(db)
ins = "INSERT INTO trades (day,strategy,idx,atm_symbol,atm_entry,itm_symbol,itm_entry,status,lot) VALUES (?,?,?,?,?,?,?,?,?)"
con.execute(ins, ("2026-12-29", "B1", "NIFTY", "NFO:X26000CE", 100.0, None, None, "open", 65))
con.execute(ins, ("2026-12-04", "P3", "NIFTY", "NFO:OLD", 138.0, "NFO:OLD2", 140.0, "open", 65))
con.execute(ins, ("2026-12-29", "A3", "NIFTY", "NFO:Y", 90.0, None, None, "closed", 65)); con.commit()
now = datetime(2026, 12, 30, 9, 0, tzinfo=config.IST) if False else datetime(2026, 12, 29, 9, 51, tzinfo=config.IST)
self = types.SimpleNamespace(ledger=L, clock=lambda: now, kite=types.SimpleNamespace(quote=lambda names: {n: {"last_price": 110.0} for n in names}))
E.Engine._close_orphans(self)
r = {row[0]: row for row in con.execute("SELECT id,status,atm_exit,atm_pnl,atm_rs,exit_reason FROM trades")}
check("R1 today's open alert closed at the restart price", r[1][1] == "closed" and r[1][2] == 110.0 and r[1][3] == 10.0 and r[1][4] == round(10 * 65 - 60, 2) and "restarted" in r[1][5], str(r[1]))
check("R2 older open alert closed without a price", r[2][1] == "closed" and r[2][2] is None and "no exit price" in r[2][5], str(r[2]))
check("R3 an already closed alert untouched", r[3][5] is None)
a_db = os.path.join(tempfile.mkdtemp(), "a.db"); ac = sqlite3.connect(a_db)
ac.execute("""CREATE TABLE auto_positions (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, mode TEXT, trade_id INTEGER, strategy TEXT, idx TEXT,
    symbol TEXT, qty INTEGER, entry REAL, exit REAL, pnl_pct REAL, pnl_rs REAL, status TEXT, reason TEXT, entry_time TEXT, exit_time TEXT, source TEXT, leg TEXT, book TEXT)""")
q = "INSERT INTO auto_positions (day,mode,strategy,symbol,qty,entry,status,book) VALUES (?,?,?,?,?,?,?,?)"
ac.execute(q, ("2026-12-29", "shadow", "SC7M", "NFO:S", 65, 176.4, "open", "scalp")); ac.execute(q, ("2026-12-29", "shadow", "B1", "NFO:B", 65, 185.4, "open", "index"))
ac.execute(q, ("2026-12-29", "live", "SC7M", "NFO:L", 65, 170.0, "open", "scalp")); ac.execute(q, ("2026-12-20", "shadow", "SC4", "NFO:O", 65, 120.0, "open", "scalp")); ac.commit()
me = types.SimpleNamespace(book="scalp", clock=lambda: now, broker=types.SimpleNamespace(price=lambda s: 200.0), _con=lambda: sqlite3.connect(a_db))
A.AutoTrader._close_shadow_orphans(me)
p = {row[0]: row for row in ac.execute("SELECT id,status,exit,pnl_rs,reason FROM auto_positions")}
check("R4 today's shadow scalp position closed at the price; other book untouched", p[1][1] == "closed" and p[1][2] == 200.0 and p[2][1] == "open", str(p[1]))
check("R5 live position never touched; older shadow closed without price", p[3][1] == "open" and p[4][1] == "closed" and p[4][2] is None)
auth.LOGIN_POLL_S = 0.05; auth.input = lambda *_: (time.sleep(5), "")[1]
config_now = config.now_ist; clock = {"t": datetime(2026, 12, 25, 15, 29, tzinfo=config.IST)}; config.now_ist = lambda: clock["t"]
auth._telegram_login = lambda *a: None
res = {}
def run():
    try: auth._wait_for_request_token(5199, None); res["r"] = "returned"
    except SystemExit: res["r"] = "exit"
th = threading.Thread(target=run, daemon=True); th.start(); time.sleep(0.4)
still = th.is_alive(); clock["t"] = datetime(2026, 12, 25, 15, 31, tzinfo=config.IST); th.join(3)
check("R6 login wait keeps waiting before 15:30, gives up after (stuck holiday copy exits)", still and res.get("r") == "exit", str(res))
print("\nALL PASSED" if ok else "\nSOME FAILED")
