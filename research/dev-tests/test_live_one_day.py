"""14-Dec: LIVE lasts one day - after the close (finish) both books go back to SHADOW, and a LIVE saved on an earlier day
starts as SHADOW; a real open position keeps LIVE."""
import os, sys, json, tempfile, types
from datetime import datetime
H = tempfile.mkdtemp(); os.environ["INDEXSIGNALS_HOME"] = H
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals import config
from indexsignals import autotrade as A
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
CLK = {"t": datetime(2026, 12, 15, 10, 0)}; MS = []
def saved(): return json.load(open(config.SETTINGS_PATH))
json.dump({"auto": {"mode": "live", "live_day": "2026-12-14", "static_ip": "1.2.3.4"}}, open(config.SETTINGS_PATH, "w"))
class FK:
    def orders(self): return []
    def positions(self): return {"net": []}
mk = lambda: A.AutoTrader(config.load_settings(), lambda: CLK["t"], lambda tx, tg: MS.append(tx), lambda s: 100.0,
                          lambda s: (100.0, 99.5, 100.5), db_path=tempfile.mktemp(suffix=".db"), kite=FK())
a = mk()
check("L1 LIVE from an earlier day starts as SHADOW", a.mode == "shadow" and saved()["auto"]["mode"] == "shadow", (a.mode, saved()["auto"]))
okm, msg = a.apply({"mode": "live"}); config.SETTINGS_PATH and json.dump({**saved(), "auto": {**saved()["auto"], "mode": "live"}}, open(config.SETTINGS_PATH, "w"))
check("L2 switching to LIVE stores today's date", a.mode == "live" and saved()["auto"].get("live_day") == "2026-12-15", (msg, saved()["auto"]))
b = mk()
check("L3 restart the same day stays LIVE", b.mode == "live", b.mode)
a.finish(max_s=1)
check("L4 after the close -> SHADOW, saved, message", a.mode == "shadow" and saved()["auto"]["mode"] == "shadow" and any("back to SHADOW" in m for m in MS), MS[-1:])
b.positions.append(types.SimpleNamespace(state="OPEN", id=1))
check("L5 a real open position keeps LIVE", b.back_to_shadow() is False and b.mode == "live")
print("\nALL PASSED" if ok else "\nSOME FAILED")
