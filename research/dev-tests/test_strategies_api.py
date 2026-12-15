"""15-Dec: /api/strategies returned 500 ("bool is not JSON serializable") once a paper strategy had closed trades:
the promote flag was a numpy bool. Rebuild that case and check the page data loads."""
import os, sys, tempfile, sqlite3
home = tempfile.mkdtemp(); os.environ["INDEXSIGNALS_HOME"] = home
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import dashboard as D
from indexsignals.strategies import load_all
con = sqlite3.connect(os.path.join(home, "indexsignals.db"))
con.execute("CREATE TABLE trades (strategy TEXT, idx TEXT, tier TEXT, itm_pnl REAL, itm_rs REAL, status TEXT)")
rows = [("SC9", "NIFTY", "paper", p, p * 100, "closed") for p in [15] * 40 + [-10] * 5]
rows += [("SC5", "SENSEX", "paper", None, None, "closed")]
con.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?)", rows); con.commit(); con.close()
r = D.create_app(None, load_all()).test_client().get("/api/strategies")
j = r.get_json() or {}
ok = r.status_code == 200 and len(j.get("rows", [])) > 30 and any("promote" in x for x in j["rows"])
print("status", r.status_code, "rows", len(j.get("rows", [])))
print("ALL PASSED" if ok else "FAIL")
