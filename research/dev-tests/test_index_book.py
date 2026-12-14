"""13-Dec: separate automatic-orders book for INDEX strategies + index trades follow the configured stop / lock only."""
import os, sys, tempfile, types
from datetime import datetime
os.environ["INDEXSIGNALS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals.autotrade import AutoTrader, SimBroker, INDEX_DEFAULTS
from indexsignals.strategies.base import scalp_exit_plan, trail_level
from indexsignals import engine as E
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
PX = {"p": 200.0}; CLK = {"t": datetime(2026, 12, 14, 10, 0)}; MS = []
db = tempfile.mktemp(suffix=".db")
S = {"auto": {"mode": "shadow", "static_ip": "1.2.3.4", "strategies": ["SC7M"], "entry_wait_s": 0, "exit_wait_s": 0},
     "auto_index": {"strategies": ["A1", "CF"], "entry_wait_s": 0, "exit_wait_s": 0}}
mk = lambda book, src=None: AutoTrader(S, lambda: CLK["t"], lambda tx, tg: MS.append((book, tx)), lambda s: PX["p"],
                                       lambda s: (PX["p"], PX["p"] - 0.5, PX["p"] + 0.5), broker=SimBroker(lambda s: PX["p"]),
                                       db_path=db, book=book, ip_source=src)
sc = mk("scalp"); ix = mk("index", sc)
check("B1 index book: own settings + defaults (ITM line, 3 trades, ₹3,000)", ix.cfg["strategies"] == ["A1", "CF"] and ix.cfg["leg"] == "ITM"
      and ix.cfg["max_trades"] == 3 and ix.cfg["max_daily_loss"] == 3000, str({k: ix.cfg[k] for k in ("strategies", "leg", "max_trades")}))
check("B2 index book uses the scalp book's static IP", ix.allowed_ips() == ["1.2.3.4"])
check("B3 default index exits on: stop 20, lock 5, every 5", ix.cfg["index_exit"] == INDEX_DEFAULTS["index_exit"])
stop, step, gap, lad, tgt = scalp_exit_plan(ix.cfg["index_exit"])
mkleg = lambda: types.SimpleNamespace(symbol="NFO:NIFTY26D1526000CE", lot=65, entry=200.0)
def trade(tid, sid, section="index"):
    st = types.SimpleNamespace(id=sid, section=section, premium_target=None, trail_ladder=None)
    L = mkleg()
    return types.SimpleNamespace(id=tid, strategy=st, index="NIFTY", legs={"ITM": L, "ATM": L}, ref=L, stop=stop, step=step, gap=gap,
                                 ladder=lad, target=tgt, own_exit=True)
ix.on_signal(trade(1, "A1"), CLK["t"]); ix.tick(CLK["t"])
p = ix.positions[0] if ix.positions else None
check("B4 index alert A1 -> index book order with YOUR exits (ladder, no target)", p is not None and p.ladder == lad and p.target is None
      and p.stop == 20, str(p and (p.stop, p.ladder, p.target)))
sc.on_signal(trade(2, "A1"), CLK["t"])
check("B5 scalp book ignores index strategies", not sc.positions)
ix.on_signal(trade(3, "N9"), CLK["t"])
check("B6 index book ignores strategies not in its list", len(ix.positions) == 1)
PX["p"] = 211; ix.tick(CLK["t"]); PX["p"] = 216; ix.tick(CLK["t"])
check("B7 +5% crossed -> lock +5% (stop order moved)", p.level == 5, p.level)
PX["p"] = 209; ix.tick(CLK["t"]); ix.tick(CLK["t"])
check("B8 back to +5% -> sold", p.state == "CLOSED" and "trailing" in p.exit_reason, f"{p.state} {p.exit_reason}")
check("B9 index book counts its own trades only", ix._today_count() == 1 and sc._today_count() == 0, (ix._today_count(), sc._today_count()))
check("B10 messages tagged INDEX", any("INDEX" in tx for bk, tx in MS if bk == "index"))
# engine routing
eng = types.SimpleNamespace(auto=sc, auto_index=ix)
bf = lambda t: E.Engine.book_for(eng, t)
check("B11 routing: scalp alert -> scalp book, index/CF alert -> index book",
      bf(trade(9, "SC7M", "scalp")) is sc and bf(trade(9, "A1")) is ix and bf(trade(9, "CF")) is ix)
# engine: index exit config
eng2 = types.SimpleNamespace(auto_index=ix, settings={})
check("B12 engine reads the index book's exit settings", E.Engine._index_exit_cfg(eng2) == ix.cfg["index_exit"])
ix.apply({"index_exit": {"on": True, "stop": 25, "min_lock": 3, "lock_step": 4}})
check("B13 dashboard Save changes it at once", E.Engine._index_exit_cfg(eng2)["stop"] == 25)
ix.apply({"lots": 3}); check("B14 lots per auto trade configurable", ix.cfg["lots"] == 3)
# 14-Dec: shadow -> live switch closes the simulated positions first; Close button = manual_close on an auto position
PX["p"] = 200.0; ix.apply({"index_exit": {"on": True, "stop": 20, "min_lock": 5, "lock_step": 5}})
ix.on_signal(trade(20, "A1"), CLK["t"]); ix.tick(CLK["t"])
q = [x for x in ix.positions if x.trade_id == 20][0]
okc, m = ix.manual_close(q.id)
import time as _t
for _ in range(8):
    if q.state == "CLOSED": break
    ix.tick(CLK["t"]); _t.sleep(0.3)
check("B15 Close button closes an open AUTO (shadow) position", okc and q.state == "CLOSED", f"{m} {q.state}")
ix.on_signal(trade(21, "A1"), CLK["t"]); ix.tick(CLK["t"])
r = [x for x in ix.positions if x.trade_id == 21][0]
ix.kite = None
okm, msg = ix.apply({"mode": "live"})
check("B16 switching SHADOW->LIVE closes the simulated position first", r.state == "CLOSED" and "switched SHADOW" in (r.exit_reason or ""), f"{okm} {msg} {r.state} {r.exit_reason}")
print("\nALL PASSED" if ok else "\nSOME FAILED")
