"""Level filter on SC3V / SC7M: replay 07..14-Dec minute by minute in the three modes.
watch = same alerts as off, some marked 'level ahead'; on = watch minus the marked ones; SC8 untouched."""
import sys, sqlite3, pandas as pd
sys.path.insert(0, "/home/claude/indexsignals/app")
from indexsignals.frame import Frame
from indexsignals.strategies import scalp as S
c = sqlite3.connect('/tmp/is14.db'); ok = True
def replay(cls, mode, f, days):
    s = cls(); s.level_filter = mode; out = []
    for d in days:
        o, h, l, cc, mins = f.minute_data(d)
        for k in range(len(cc)):
            for sg in s.minute_entries(f, d, k):
                out.append((str(f.days[d].date()), k, sg.direction, sg.extra.get("level_ahead"), sg.reason))
    return out
tot = {}
for sym in ("NIFTY", "SENSEX"):
    m1 = pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{sym}' and ts>='2026-11-20' and ts<'2026-12-15'", c, parse_dates=['ts']).set_index('ts')
    f = Frame(sym, m1); days = [d for d in range(len(f.days)) if str(f.days[d].date()) >= '2026-12-07']
    for cls in (S.SC3V, S.SC7M):
        off, watch, on = (replay(cls, m, f, days) for m in ("off", "watch", "on"))
        marked = [x for x in watch if x[3]]
        same = [x[:3] for x in off] == [x[:3] for x in watch]
        on_ok = [x[:3] for x in on] == [x[:3] for x in watch if not x[3]]
        nomark_off = not any(x[3] for x in off) and not any(x[3] for x in on)
        print(f"{sym} {cls.id}: off {len(off)}, watch {len(watch)} ({len(marked)} marked), on {len(on)} | same-as-off {same} on=watch-marked {on_ok}")
        ok &= same and on_ok and nomark_off
        tot[cls.id] = tot.get(cls.id, 0) + len(marked)
        if marked: print("   e.g.", marked[0][0], marked[0][4][-95:])
    sc8 = S.SC8(); ok &= not hasattr(sc8, "level_filter")
ok &= all(v > 0 for v in tot.values())
print("ALL PASSED" if ok else "FAIL")
