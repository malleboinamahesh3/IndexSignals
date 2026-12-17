"""14-Dec night: ALL scalps (live + paper + auto orders) follow the user's scalp exits, except SC9 and EX1."""
import os, sys, inspect
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
from indexsignals.strategies import load_all
from indexsignals.strategies.base import uses_scalp_exit
from indexsignals import engine, dashboard
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n, info)
from indexsignals.strategies.scalp import SC9
S = {s.id: s for s in load_all()}; S.setdefault("SC9", SC9())    # SC9 is switched off by default since 17-Dec
mine = sorted(i for i, s in S.items() if uses_scalp_exit(s))
check("E1 every SC scalp but SC9 / SC10 follows your exits (paper ones too)",
      mine == sorted(i for i, s in S.items() if i.startswith("SC") and i not in ("SC9", "SC10")), mine)
check("E7 SC9 off by default, settings can switch it back on", "SC9" not in [x.id for x in load_all()] and
      "SC9" in [x.id for x in load_all({"strategies": {"SC9": {"enabled": True}}})])
from indexsignals.strategies.scalp import SC3V as _3, SC7M as _7
check("E8 level filter ON by default for SC3V / SC7M, settings can set watch", _3().level_filter == "on" and _7().level_filter == "on" and
      [x for x in load_all({"strategies": {"SC3V": {"level_filter": "watch"}}}) if x.id == "SC3V"][0].level_filter == "watch")
check("E2 SC4 / SC5 (paper) included", uses_scalp_exit(S["SC4"]) and uses_scalp_exit(S["SC5"]) and S["SC4"].tier("NIFTY") == "paper")
check("E3 SC9 and EX1 keep their own", not uses_scalp_exit(S["SC9"]) and not uses_scalp_exit(S["EX1"]))
check("E4 index strategies not affected", not any(uses_scalp_exit(s) for s in S.values() if s.section != "scalp"))
src = inspect.getsource(engine.Engine._enter)
check("E5 engine entry uses the shared rule (no live/auto-only condition)", "if uses_scalp_exit(s):" in src and "_scalp_auto_ids()):" not in src)
check("E6 Strategies page uses the same rule", "uses_scalp_exit(s)" in inspect.getsource(dashboard))
print("\nALL PASSED" if ok else "\nSOME FAILED")
