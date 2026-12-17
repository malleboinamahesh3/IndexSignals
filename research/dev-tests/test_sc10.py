"""SC10 RSI Turn: replay the app days 03..17-Dec minute by minute through the real class and compare its signals with the
17-Dec study's rsi_hook signal (research/scripts/turns/turns.py), same 5-min candles. Also own exits stay 20/30/5."""
import sys, sqlite3, pandas as pd, numpy as np
sys.path.insert(0, "/home/claude/indexsignals/app"); sys.path.insert(0, "/home/claude/indexsignals/research/scripts/turns")
from indexsignals.frame import Frame
from indexsignals.strategies.scalp import SC10
from indexsignals.strategies.base import uses_scalp_exit
import common, turns
ok = True; tot = agree = 0
for sym in ("NIFTY", "SENSEX"):
    m1 = common.B[sym].loc[:'2026-12-17 15:30']
    f = Frame(sym, m1); s = SC10(); got = set()
    for d in range(len(f.days)):
        day = str(f.days[d].date())
        if day < '2026-12-03': continue
        cc = f.minute_data(d)[3]
        for k in range(len(cc)):
            for sg in s.minute_entries(f, d, k):
                got.add((day, f"{9 + (15 + k) // 60:02d}:{(15 + k) % 60:02d}", sg.direction))
    want = set()
    for day in common.DAYS:
        kk = turns.K(sym, day); idx = np.where(kk.index.strftime('%Y-%m-%d') == day)[0]
        for i in idx:
            tc = (kk.index[i] + pd.Timedelta(minutes=5)).strftime('%H:%M')
            if '09:30' <= tc <= '14:45':
                sg = turns.rsi_hook(kk, i)
                if sg: want.add((day, tc, sg))
    both = got & want; tot += len(want); agree += len(both)
    print(f"{sym}: class {len(got)} signals, study {len(want)}, same {len(both)}")
    if want - got: print("   study only:", sorted(want - got)[:6])
    if got - want: print("   class only:", sorted(got - want)[:6])
ok &= agree >= 0.9 * tot
ok &= not uses_scalp_exit(SC10()) and SC10().exit_rule("NIFTY")[0] == 20 and SC10.trail_ladder == ((30, 30), (40, 35))
print("ALL PASSED" if ok else "FAIL")
