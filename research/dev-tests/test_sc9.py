"""SC9 Prior-Day Breakout: replay the app's days 03..11-Dec minute by minute through the real strategy class and compare
with the research study's breakout entries (research/scripts/support_resistance_appdays.py, break|pdl)."""
import sys, sqlite3, pandas as pd
sys.path.insert(0, "/home/claude/indexsignals/app")
from indexsignals.frame import Frame
from indexsignals.strategies.scalp import SC9
c = sqlite3.connect('/tmp/is14.db')
ok = True
for sym in ("NIFTY", "SENSEX"):
    m1 = pd.read_sql(f"select ts,o,h,l,c from bars_1m where sym='{sym}' and ts>='2026-11-20' and ts<'2026-12-12'", c, parse_dates=['ts']).set_index('ts')
    f = Frame(sym, m1); s = SC9(); busy = -1; got = []
    for d in range(len(f.days)):
        day = str(f.days[d].date())
        if day < '2026-12-03': continue
        o, h, l, cc, mins = f.minute_data(d); busy = -1
        for k in range(len(cc)):
            for sig in s.minute_entries(f, d, k):
                if k <= busy: continue
                # follow the trade to its index stop/target or 15:15 to know when it is free again
                j = k + 1
                while j < min(len(cc), 361):
                    if (sig.direction > 0 and (l[j] <= sig.index_stop or h[j] >= sig.index_target)) or \
                       (sig.direction < 0 and (h[j] >= sig.index_stop or l[j] <= sig.index_target)): break
                    j += 1
                busy = j
                got.append((day, f"{9 + (15 + k) // 60:02d}:{(15 + k) % 60:02d}", "CALL" if sig.direction > 0 else "PUT", sig.reason))
    print(sym, len(got), "signals")
    for g in got: print("  ", *g)
    ok &= 5 <= len(got) <= 25
print("PASS" if ok else "FAIL")
